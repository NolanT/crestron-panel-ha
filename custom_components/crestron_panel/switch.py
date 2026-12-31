"""Automatic screen brightness."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CrestronConfigEntry, CrestronCoordinator
from .entity import CrestronEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CrestronConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AutoBrightness(entry.runtime_data)])


class AutoBrightness(CrestronEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CrestronCoordinator) -> None:
        super().__init__(coordinator, "auto_brightness")

    @property
    def is_on(self) -> bool | None:
        return self.panel.state.auto_brightness

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._run(self.panel.set_auto_brightness(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._run(self.panel.set_auto_brightness(False))
