from __future__ import annotations
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

TYPE_NAMES = {"frp": "Forside", "ctc": "Kontakt", "msg": "Besked", "doc": "Dokument", "hwk": "Lektier", "pht": "Billeder", "sgn": "Tilmelding", "pln": "Ugeplan", "con": "Bekræftelse"}

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MessageCountSensor(coordinator, entry), LatestMessageSensor(coordinator, entry), StatusSensor(coordinator, entry)])

class BaseSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    def __init__(self, coordinator, entry, key, name):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": "ForældreIntra", "manufacturer": "fskintra"}

class MessageCountSensor(BaseSensor):
    _attr_icon = "mdi:email-multiple"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "messages", "Gemte beskeder")
    @property
    def native_value(self): return len(self.coordinator.data.get("messages", []))
    @property
    def extra_state_attributes(self):
        items = []
        for msg in self.coordinator.data.get("messages", [])[:10]:
            items.append({"title": msg.get("title"), "sender": msg.get("sender"), "date": msg.get("date_string") or msg.get("date"), "type": TYPE_NAMES.get(msg.get("type"), msg.get("type")), "children": msg.get("children", []), "html": msg.get("html", "")[:4000], "attachments": msg.get("attachments", [])})
        return {"messages": items, "children": self.coordinator.data.get("children", []), "section_errors": self.coordinator.data.get("errors", {})}

class LatestMessageSensor(BaseSensor):
    _attr_icon = "mdi:email"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "latest", "Seneste besked")
    @property
    def native_value(self):
        messages = self.coordinator.data.get("messages", [])
        return messages[0].get("title", "Ingen beskeder") if messages else "Ingen beskeder"
    @property
    def extra_state_attributes(self):
        messages = self.coordinator.data.get("messages", [])
        if not messages: return {}
        msg = messages[0]
        return {"sender": msg.get("sender"), "date": msg.get("date_string") or msg.get("date"), "type": TYPE_NAMES.get(msg.get("type"), msg.get("type")), "children": msg.get("children", []), "html": msg.get("html", ""), "attachments": msg.get("attachments", [])}

class StatusSensor(BaseSensor):
    _attr_icon = "mdi:cloud-check"
    def __init__(self, coordinator, entry): super().__init__(coordinator, entry, "status", "Status")
    @property
    def native_value(self): return "Forbundet" if self.coordinator.last_update_success else "Fejl"
    @property
    def extra_state_attributes(self): return {"last_update_success": self.coordinator.last_update_success, "last_exception": str(self.coordinator.last_exception or ""), "new_messages": self.coordinator.data.get("new_count", 0) if self.coordinator.data else 0}
