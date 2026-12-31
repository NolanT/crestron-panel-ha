"""Panel settings with a number."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import CrestronConfigEntry, CrestronCoordinator
from .entity import CrestronEntity
from .panel import Panel, PanelState

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class CrestronNumberDescription(NumberEntityDescription):
    value: Callable[[PanelState], int | None]
    set: Callable[[Panel, int], Awaitable[None]]


NUMBERS = (
    CrestronNumberDescription(
        key="standby_timeout",
        native_max_value=120,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        mode=NumberMode.BOX,
        value=lambda s: s.standby_timeout,
        set=lambda p, v: p.set_standby_timeout(v),
    ),
    CrestronNumberDescription(
        key="volume",
        native_max_value=100,
        native_unit_of_measurement=PERCENTAGE,
        value=lambda s: s.volume,
        set=lambda p, v: p.set_volume(v),
    ),
    CrestronNumberDescription(
        key="key_backlight",
        native_max_value=100,
        native_unit_of_measurement=PERCENTAGE,
        entity_registry_enabled_default=False,
        value=lambda s: s.key_backlight,
        set=lambda p, v: p.set_key_backlight(v),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CrestronConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(CrestronNumber(entry.runtime_data, d) for d in NUMBERS)


class CrestronNumber(CrestronEntity, NumberEntity):
    entity_description: CrestronNumberDescription
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_step = 1

    def __init__(self, coordinator: CrestronCoordinator, description: CrestronNumberDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int | None:
        return self.entity_description.value(self.panel.state)

    async def async_set_native_value(self, value: float) -> None:
        await self._run(self.entity_description.set(self.panel, int(value)))
