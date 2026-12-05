from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from .const import STORE_KEY, STORE_VERSION

class MessageStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = Store(hass, STORE_VERSION, f"{STORE_KEY}.{entry_id}")
        self.messages: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.messages = data.get("messages", [])

    async def async_add(self, messages: list[dict[str, Any]], retention_days: int) -> int:
        existing = {item.get("id") for item in self.messages}
        added = 0
        for message in messages:
            if message.get("id") not in existing:
                message["stored_at"] = datetime.now(timezone.utc).isoformat()
                self.messages.append(message)
                existing.add(message.get("id"))
                added += 1
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        self.messages = [item for item in self.messages if _stored_after(item, cutoff)]
        self.messages.sort(key=lambda item: item.get("stored_at", ""), reverse=True)
        await self._store.async_save({"messages": self.messages})
        return added

    async def async_clear(self) -> None:
        self.messages = []
        await self._store.async_save({"messages": []})

def _stored_after(item: dict[str, Any], cutoff: datetime) -> bool:
    try:
        return datetime.fromisoformat(item.get("stored_at", "")) >= cutoff
    except (TypeError, ValueError):
        return True
