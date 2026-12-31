"""Diagnostics download. Leaves out the address, user name and key details."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import CrestronConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CrestronConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    panel = coordinator.panel
    return {
        "model": panel.model,
        "firmware": panel.firmware,
        "connected": panel.console.connected,
        "sessions_opened": panel.console.sessions,
        "last_exit_status": panel.console.last_exit,
        "last_update_success": coordinator.last_update_success,
        "state": asdict(panel.state),
    }
