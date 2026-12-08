from __future__ import annotations
from datetime import timedelta
import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from .client import FskintraClient, FskintraAuthenticationError, FskintraError
from .const import CONF_LOGIN_TYPE, CONF_RETENTION_DAYS, CONF_SCAN_INTERVAL, DEFAULT_RETENTION_DAYS, DEFAULT_SCAN_INTERVAL, DOMAIN
from .storage import MessageStore

_LOGGER = logging.getLogger(__name__)

class FskintraCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, store: MessageStore) -> None:
        self.entry = entry
        self.store = store
        self.client = FskintraClient(
            entry.data["host"],
            entry.data["username"],
            entry.data["password"],
            entry.data[CONF_LOGIN_TYPE]
        )
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(minutes=interval))

    async def _async_update_data(self) -> dict:
        try:
            result = await self.hass.async_add_executor_job(self.client.fetch, self.store.messages)
            added = await self.store.async_add(result["new_messages"], self.entry.options.get(CONF_RETENTION_DAYS, DEFAULT_RETENTION_DAYS))
            return {"messages": self.store.messages, "children": result["children"], "errors": result["errors"], "new_count": added}
        except FskintraAuthenticationError as error:
            raise UpdateFailed(f"Login mislykkedes: {error}") from error
        except FskintraError as error:
            raise UpdateFailed(str(error)) from error
