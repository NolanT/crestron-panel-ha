"""The light bar as an RGB light, and the screen as a dimmable light."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_RGB_COLOR, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoredExtraData, RestoreEntity

from .coordinator import CrestronConfigEntry, CrestronCoordinator
from .entity import CrestronEntity
from .panel import Rgb

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CrestronConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([LightBar(entry.runtime_data), Screen(entry.runtime_data)])


def to_levels(rgb: Rgb, brightness: int) -> Rgb:
    """0-255 colour and brightness to the panel's 0-100 per channel."""
    r, g, b = (round(c * brightness / 255 / 255 * 100) for c in rgb)
    return (r, g, b)


class LightBar(CrestronEntity, LightEntity, RestoreEntity):
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, coordinator: CrestronCoordinator) -> None:
        super().__init__(coordinator, "light_bar")
        self._rgb: Rgb = (255, 255, 255)
        self._level = 255

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (stored := await self.async_get_last_extra_data()) is None:
            return
        data = stored.as_dict()
        self._rgb = tuple(data["rgb"])
        self._level = data["level"]
        if data["wanted"] is not None:
            # If the panel restarted while Home Assistant was down, the next
            # poll sees the new start time and puts the colour back.
            self.coordinator.wanted_led = tuple(data["wanted"])
            since = data["since"]
            self.coordinator.wanted_since = datetime.fromisoformat(since) if since else None

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        c = self.coordinator
        return RestoredExtraData(
            {
                "rgb": list(self._rgb),
                "level": self._level,
                "wanted": list(c.wanted_led) if c.wanted_led is not None else None,
                "since": c.wanted_since.isoformat() if c.wanted_since else None,
            }
        )

    @property
    def is_on(self) -> bool | None:
        led = self.panel.state.led
        return None if led is None else any(led)

    @property
    def _shown(self) -> tuple[Rgb, int]:
        """Prefer the exact request over the rounded values read back."""
        led = self.panel.state.led
        if not led or not any(led) or led == to_levels(self._rgb, self._level):
            return self._rgb, self._level
        top = max(led)
        r, g, b = (round(c / top * 255) for c in led)
        return (r, g, b), round(top / 100 * 255)

    @property
    def rgb_color(self) -> Rgb:
        return self._shown[0]

    @property
    def brightness(self) -> int:
        return self._shown[1]

    async def _apply(self, levels: Rgb) -> None:
        await self._run(self.panel.set_led(levels))
        self.coordinator.want_led(levels)

    async def async_turn_on(self, **kwargs: Any) -> None:
        rgb, level = self._shown
        rgb = tuple(kwargs.get(ATTR_RGB_COLOR, rgb))
        level = kwargs.get(ATTR_BRIGHTNESS, level) or 255
        if not any(rgb):
            rgb = (255, 255, 255)
        levels = to_levels(rgb, level)
        if not any(levels):  # too dim for the panel's 1 % steps
            levels = tuple(1 if c == max(rgb) else 0 for c in rgb)
        self._rgb, self._level = rgb, level
        await self._apply(levels)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._rgb, self._level = self._shown
        await self._apply((0, 0, 0))


class Screen(CrestronEntity, LightEntity):
    """On means awake, off means standby."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator: CrestronCoordinator) -> None:
        super().__init__(coordinator, "screen")

    @property
    def is_on(self) -> bool | None:
        return self.panel.state.awake

    @property
    def brightness(self) -> int | None:
        percent = self.panel.state.brightness
        return None if percent is None else round(percent * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_BRIGHTNESS in kwargs:
            percent = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
            await self._run(self.panel.set_brightness(percent))
        if not self.is_on:
            await self._run(self.panel.set_awake(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._run(self.panel.set_awake(False))
