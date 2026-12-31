"""Reload the panel's app, or reboot the panel."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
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
    async_add_entities([Reload(entry.runtime_data), Reboot(entry.runtime_data)])


class Reload(CrestronEntity, ButtonEntity):
    def __init__(self, coordinator: CrestronCoordinator) -> None:
        super().__init__(coordinator, "reload")

    async def async_press(self) -> None:
        await self._run(self.panel.reload())
        self.coordinator.recheck_led()


class Reboot(CrestronEntity, ButtonEntity):
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: CrestronCoordinator) -> None:
        super().__init__(coordinator, "reboot")

    async def async_press(self) -> None:
        await self._run(self.panel.reboot())
