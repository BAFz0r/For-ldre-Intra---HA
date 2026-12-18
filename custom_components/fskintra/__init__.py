"""ForældreIntra Home Assistant integration."""
from pathlib import Path
import logging
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from .const import DOMAIN, PLATFORMS
from .coordinator import FskintraCoordinator
from .storage import MessageStore
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)
_CARD_URL = "/fskintra/foraeldreintra-news-card.js"
_CARD_FILE = Path(__file__).parent / "frontend" / "foraeldreintra-news-card.js"

async def _async_register_card(hass: HomeAssistant) -> None:
    if not _CARD_FILE.is_file():
        _LOGGER.warning("ForældreIntra frontend card file is missing")
        return
    await hass.http.async_register_static_paths([StaticPathConfig(_CARD_URL, str(_CARD_FILE), False)])
    lovelace = hass.data.get("lovelace")
    if lovelace is None:
        return
    resources = lovelace.resources
    if resources is None or not hasattr(resources, "async_create_item"):
        _LOGGER.info("Lovelace resources are not UI-managed; skipping automatic registration")
        return
    if not resources.loaded:
        await resources.async_load()
    for item in resources.async_items():
        if item.get("url", "").split("?")[0] == _CARD_URL:
            return
    await resources.async_create_item({"url": _CARD_URL, "res_type": "module"})

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = MessageStore(hass, entry.entry_id)
    await store.async_load()
    coordinator = FskintraCoordinator(hass, entry, store)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if not hass.data.get(f"{DOMAIN}_websocket_registered"):
        async_register_websocket(hass)
        hass.data[f"{DOMAIN}_websocket_registered"] = True
    if not hass.data.get(f"{DOMAIN}_card_registered"):
        try:
            await _async_register_card(hass)
            hass.data[f"{DOMAIN}_card_registered"] = True
        except Exception:
            _LOGGER.exception("Could not register ForældreIntra card")
    async def clear_messages(call: ServiceCall) -> None:
        await store.async_clear()
        coordinator.async_set_updated_data({**(coordinator.data or {}), "messages": []})
    if not hass.services.has_service(DOMAIN, "clear_messages"):
        hass.services.async_register(DOMAIN, "clear_messages", clear_messages)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded
