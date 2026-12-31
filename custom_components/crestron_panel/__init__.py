"""Crestron touch panels over their SSH console."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed

from .console import PanelAuthError
from .coordinator import CrestronConfigEntry, CrestronCoordinator, async_make_panel

PLATFORMS = [Platform.BUTTON, Platform.LIGHT, Platform.NUMBER, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: CrestronConfigEntry) -> bool:
    try:
        panel = await async_make_panel(hass, dict(entry.data))
    except PanelAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    coordinator = CrestronCoordinator(hass, entry, panel)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await panel.console.close()
        raise
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CrestronConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.panel.console.close()
    return unloaded
