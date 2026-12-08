"""Persistent message archive, date sorting and plain-text extraction."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bs4 import BeautifulSoup
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORE_KEY, STORE_VERSION

DANISH_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dec": 12,
}


def extract_message_text(html: Any) -> str:
    """Extract readable text without ForældreIntra's expiry/footer metadata."""
    if not html:
        return ""
    soup = BeautifulSoup(str(html), "html.parser")
    for element in soup.select("script, style, .sk-news-item-footer"):
        element.decompose()
    for element in soup.find_all("br"):
        element.replace_with("\n")
    for element in soup.find_all(["p", "li", "div", "h1", "h2", "h3", "h4"]):
        element.insert_after("\n")
    text = soup.get_text(separator=" ", strip=False).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def parse_message_date(value: Any) -> datetime:
    if not value:
        return datetime.min
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    value = str(value).strip()
    match = re.search(
        r"(\d{1,2})\.\s*([a-zA-ZæøåÆØÅ]+)\.?\s+(\d{4})\s+(\d{1,2}):(\d{2})",
        value,
    )
    if match:
        day = int(match.group(1))
        month = DANISH_MONTHS.get(match.group(2).lower()[:3])
        if month is not None:
            try:
                return datetime(int(match.group(3)), month, day, int(match.group(4)), int(match.group(5)))
            except ValueError:
                pass
    try:
        return datetime.fromisoformat(value).replace(tzinfo=None)
    except ValueError:
        return datetime.min


def message_sort_key(item: dict[str, Any]) -> tuple[datetime, str]:
    original_date = item.get("date_string") or item.get("date")
    return (parse_message_date(original_date), item.get("stored_at") or "")


def _stored_after(item: dict[str, Any], cutoff: datetime) -> bool:
    try:
        stored_at = item.get("stored_at")
        if not stored_at:
            return True
        stored_date = datetime.fromisoformat(stored_at)
        if stored_date.tzinfo is None:
            stored_date = stored_date.replace(tzinfo=timezone.utc)
        return stored_date >= cutoff
    except (TypeError, ValueError):
        return True


class MessageStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = Store(hass, STORE_VERSION, f"{STORE_KEY}.{entry_id}")
        self.messages: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.messages = data.get("messages", [])
        changed = False
        for message in self.messages:
            # Backfill text for existing records, without touching original HTML.
            if "text" not in message:
                message["text"] = extract_message_text(message.get("html"))
                changed = True
        self.messages.sort(key=message_sort_key, reverse=True)
        if changed:
            await self._store.async_save({"messages": self.messages})

    async def async_add(self, messages: list[dict[str, Any]], retention_days: int) -> int:
        existing = {item.get("id") for item in self.messages}
        added = 0
        for message in messages:
            message_id = message.get("id")
            if message_id in existing:
                continue
            message["text"] = extract_message_text(message.get("html"))
            message["stored_at"] = datetime.now(timezone.utc).isoformat()
            self.messages.append(message)
            existing.add(message_id)
            added += 1
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        self.messages = [item for item in self.messages if _stored_after(item, cutoff)]
        self.messages.sort(key=message_sort_key, reverse=True)
        await self._store.async_save({"messages": self.messages})
        return added

    async def async_clear(self) -> None:
        self.messages = []
        await self._store.async_save({"messages": []})
