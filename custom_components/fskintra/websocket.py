"""Read-only ForældreIntra news WebSocket API."""
from __future__ import annotations
from typing import Any
import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from .const import DOMAIN

@websocket_api.websocket_command({
    vol.Required("type"): "fskintra/get_news",
    vol.Optional("entry_id"): str,
    vol.Optional("limit", default=3): vol.All(vol.Coerce(int), vol.Range(min=1, max=20)),
    vol.Optional("content_type", default="frp"): vol.In(["frp", "msg", "doc", "hwk", "pht", "pln", "all"]),
})
@callback
def websocket_get_news(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    coordinators = hass.data.get(DOMAIN, {})
    entry_id = msg.get("entry_id")
    coordinator = coordinators.get(entry_id) if entry_id else next(iter(coordinators.values()), None)
    if coordinator is None:
        connection.send_error(msg["id"], "not_found", "ForældreIntra is not configured")
        return
    result = []
    for item in (coordinator.data or {}).get("messages", []):
        if msg["content_type"] != "all" and item.get("type") != msg["content_type"]:
            continue
        result.append({
            "id": str(item.get("id") or ""), "title": str(item.get("title") or ""),
            "sender": str(item.get("sender") or ""),
            "date": str(item.get("date_string") or item.get("date") or ""),
            "type": str(item.get("type") or ""), "text": str(item.get("text") or ""),
            "children": item.get("children") or [],
        })
        if len(result) >= msg["limit"]:
            break
    connection.send_result(msg["id"], {"messages": result})

def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, websocket_get_news)
