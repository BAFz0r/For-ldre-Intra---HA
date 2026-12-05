from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from .const import DOMAIN, PLATFORMS
from .coordinator import FskintraCoordinator
from .storage import MessageStore

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = MessageStore(hass, entry.entry_id)
    await store.async_load()
    coordinator = FskintraCoordinator(hass, entry, store)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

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
