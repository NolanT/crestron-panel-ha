"""Polling, and putting the light bar colour back after a panel restart."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

import asyncssh
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .console import Console, PanelAuthError, PanelError, PanelHostKeyError
from .const import CONF_HOST_KEY, CONF_KEY_FILE, DOMAIN, SCAN_INTERVAL_SECONDS
from .panel import Panel, PanelState, Rgb

_LOGGER = logging.getLogger(__name__)

type CrestronConfigEntry = ConfigEntry[CrestronCoordinator]


async def async_load_key(hass: HomeAssistant, path: str) -> asyncssh.SSHKey:
    """Read the private key where it is. It is never copied or logged."""
    try:
        return await hass.async_add_executor_job(asyncssh.read_private_key, path)
    except (OSError, asyncssh.KeyImportError) as err:
        raise PanelAuthError(f"Cannot use the key file {path}: {type(err).__name__}") from err


async def async_make_panel(hass: HomeAssistant, data: dict) -> Panel:
    key = await async_load_key(hass, data[CONF_KEY_FILE])
    return Panel(Console(data[CONF_HOST], data[CONF_USERNAME], key, data[CONF_HOST_KEY]))


class CrestronCoordinator(DataUpdateCoordinator[PanelState]):
    config_entry: CrestronConfigEntry

    def __init__(self, hass: HomeAssistant, entry: CrestronConfigEntry, panel: Panel) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.panel = panel
        # The colour Home Assistant last asked for, and when the panel had
        # started at that time. A panel forgets its colour when it restarts.
        self.wanted_led: Rgb | None = None
        self.wanted_since: datetime | None = None
        self._recheck = 0

    def want_led(self, rgb: Rgb) -> None:
        self.wanted_led = rgb
        self.wanted_since = self.panel.state.started

    def recheck_led(self) -> None:
        """An app reload may clear the colour too: check the next two polls."""
        self._recheck = 2

    async def _async_update_data(self) -> PanelState:
        try:
            if self.panel.mac is None:
                await self.panel.identify()
            state = await self.panel.update()
            await self._restore_led(state)
        except (PanelAuthError, PanelHostKeyError) as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PanelError as err:
            raise UpdateFailed(str(err)) from err
        return state

    async def _restore_led(self, state: PanelState) -> None:
        if self.wanted_led is None:
            return
        restarted = state.started is not None and state.started != self.wanted_since
        if (restarted or self._recheck) and state.led != self.wanted_led:
            _LOGGER.debug("Putting the light bar colour back")
            await self.panel.set_led(self.wanted_led)
        self.wanted_since = state.started
        self._recheck = max(0, self._recheck - 1)
