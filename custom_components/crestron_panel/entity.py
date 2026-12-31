"""Base entity."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .console import PanelError
from .const import DOMAIN
from .coordinator import CrestronCoordinator


class CrestronEntity(CoordinatorEntity[CrestronCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: CrestronCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry, self.panel = coordinator.config_entry, coordinator.panel
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            connections={(CONNECTION_NETWORK_MAC, format_mac(str(entry.unique_id)))},
            name=entry.title,
            manufacturer="Crestron",
            model=self.panel.model,
            sw_version=self.panel.firmware,
        )

    async def _run(self, action: Awaitable[None]) -> None:
        try:
            await action
        except PanelError as err:
            raise HomeAssistantError(str(err)) from err
        self.coordinator.async_update_listeners()
