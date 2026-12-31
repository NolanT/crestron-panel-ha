"""Diagnostic sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import CrestronConfigEntry, CrestronCoordinator
from .entity import CrestronEntity
from .panel import PanelState

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class CrestronSensorDescription(SensorEntityDescription):
    value: Callable[[PanelState], int | datetime | None]


def _started(state: PanelState) -> datetime | None:
    """The console prints local time without a zone. Assume Home Assistant's."""
    if state.started is None:
        return None
    return state.started.replace(tzinfo=dt_util.get_default_time_zone())


SENSORS = (
    CrestronSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda s: s.temperature,
    ),
    CrestronSensorDescription(key="started", device_class=SensorDeviceClass.TIMESTAMP, value=_started),
    CrestronSensorDescription(
        key="ambient_light",
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda s: s.ambient,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CrestronConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(CrestronSensor(entry.runtime_data, d) for d in SENSORS)


class CrestronSensor(CrestronEntity, SensorEntity):
    entity_description: CrestronSensorDescription
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: CrestronCoordinator, description: CrestronSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int | datetime | None:
        return self.entity_description.value(self.panel.state)
