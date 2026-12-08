"""Compact Home Assistant sensors for ForældreIntra."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

TYPE_NAMES = {
    "frp": "Forside",
    "msg": "Besked",
    "doc": "Dokument",
    "hwk": "Lektier",
    "pht": "Billeder",
    "pln": "Ugeplan",
    "con": "Bekræftelse",
}

MAX_RECENT_MESSAGES = 3
MAX_MESSAGE_TEXT_LENGTH = 1500


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        MessageCountSensor(coordinator, entry),
        LatestMessageSensor(coordinator, entry),
        StatusSensor(coordinator, entry),
    ])


class BaseSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key: str, name: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "ForældreIntra",
            "manufacturer": "fskintra",
        }


class MessageCountSensor(BaseSensor):
    _attr_icon = "mdi:email-multiple"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "messages", "Gemte beskeder")

    @property
    def native_value(self) -> int:
        data = self.coordinator.data or {}
        return len(data.get("messages", []))

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data or {}
        recent = []

        for message in data.get("messages", [])[:MAX_RECENT_MESSAGES]:
            text = str(message.get("text") or "")
            if len(text) > MAX_MESSAGE_TEXT_LENGTH:
                text = text[:MAX_MESSAGE_TEXT_LENGTH] + "..."

            recent.append({
                "title": str(message.get("title") or "")[:200],
                "sender": str(message.get("sender") or "")[:200],
                "date": str(message.get("date_string") or message.get("date") or "")[:100],
                "type": TYPE_NAMES.get(message.get("type"), message.get("type")),
                "text": text,
            })

        return {
            "recent_messages": recent,
            "children": data.get("children", []),
            "section_errors": {
                key: str(value)[:300]
                for key, value in data.get("errors", {}).items()
            },
        }


class LatestMessageSensor(BaseSensor):
    _attr_icon = "mdi:email"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "latest", "Seneste besked")

    @property
    def native_value(self) -> str:
        messages = (self.coordinator.data or {}).get("messages", [])
        if not messages:
            return "Ingen beskeder"
        return str(messages[0].get("title") or "Ingen beskeder")[:255]

    @property
    def extra_state_attributes(self) -> dict:
        messages = (self.coordinator.data or {}).get("messages", [])
        if not messages:
            return {}
        message = messages[0]
        text = str(message.get("text") or "")
        if len(text) > MAX_MESSAGE_TEXT_LENGTH:
            text = text[:MAX_MESSAGE_TEXT_LENGTH] + "..."

        return {
            "sender": str(message.get("sender") or "")[:200],
            "date": str(message.get("date_string") or message.get("date") or "")[:100],
            "type": TYPE_NAMES.get(message.get("type"), message.get("type")),
            "children": message.get("children", []),
            "text": text,
        }


class StatusSensor(BaseSensor):
    _attr_icon = "mdi:cloud-check"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "status", "Status")

    @property
    def native_value(self) -> str:
        return "Forbundet" if self.coordinator.last_update_success else "Fejl"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data or {}
        last_exception = self.coordinator.last_exception
        return {
            "last_update_success": self.coordinator.last_update_success,
            "last_exception": str(last_exception)[:500] if last_exception else "",
            "new_messages": data.get("new_count", 0),
        }
