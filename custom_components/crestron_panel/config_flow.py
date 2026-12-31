"""UI set-up, one entry per panel."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_USERNAME
import voluptuous as vol

from .console import PanelAuthError, PanelError, fetch_host_key, fingerprint
from .const import CONF_HOST_KEY, CONF_KEY_FILE, DEFAULT_KEY_FILE, DEFAULT_USERNAME, DOMAIN
from .coordinator import async_make_panel
from .panel import Panel


def _schema(defaults: Mapping[str, Any], *, with_name: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, vol.UNDEFINED))] = str
    fields[vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED))] = str
    fields[vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME))] = str
    fields[vol.Required(CONF_KEY_FILE, default=defaults.get(CONF_KEY_FILE, DEFAULT_KEY_FILE))] = str
    return vol.Schema(fields)


class CrestronConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._title = ""
        self._data: dict[str, Any] = {}
        self._panel: Panel | None = None

    async def _check(self, user_input: Mapping[str, Any]) -> dict[str, str]:
        """Fetch the host key, then log in and read the version."""
        data = {k: user_input[k] for k in (CONF_HOST, CONF_USERNAME, CONF_KEY_FILE)}
        panel: Panel | None = None
        try:
            data[CONF_HOST_KEY] = await fetch_host_key(data[CONF_HOST])
            panel = await async_make_panel(self.hass, data)
            await panel.identify()
        except PanelAuthError:
            return {"base": "invalid_auth"}
        except PanelError:
            return {"base": "cannot_connect"}
        finally:
            if panel:
                await panel.console.close()
        if panel.mac is None:
            return {"base": "not_a_panel"}
        self._data, self._panel = data, panel
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await self._check(user_input)):
            assert self._panel is not None
            await self.async_set_unique_id(self._panel.mac)
            self._abort_if_unique_id_configured(updates=self._data)
            self._title = user_input[CONF_NAME]
            return await self.async_step_confirm()
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or {}, with_name=True), errors=errors
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """New address or key."""
        return await self._change("reconfigure", self._get_reconfigure_entry().data, user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The key was refused, or the panel's own identity changed."""
        return await self._change("reauth_confirm", self._get_reauth_entry().data, user_input)

    async def _change(
        self, step_id: str, current: Mapping[str, Any], user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await self._check(user_input)):
            assert self._panel is not None
            await self.async_set_unique_id(self._panel.mac)
            self._abort_if_unique_id_mismatch()
            return await self.async_step_confirm()
        return self.async_show_form(
            step_id=step_id, data_schema=_schema(user_input or current, with_name=False), errors=errors
        )

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show whose key is about to be trusted."""
        assert self._panel is not None
        if user_input is not None:
            if self.source == "user":
                return self.async_create_entry(title=self._title, data=self._data)
            entry = (
                self._get_reauth_entry() if self.source == SOURCE_REAUTH else self._get_reconfigure_entry()
            )
            return self.async_update_reload_and_abort(entry, data=self._data)
        return self.async_show_form(
            step_id="confirm",
            description_placeholders={
                "model": str(self._panel.model),
                "firmware": str(self._panel.firmware),
                "fingerprint": fingerprint(self._data[CONF_HOST_KEY]),
            },
        )
