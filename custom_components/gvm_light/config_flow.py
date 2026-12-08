"""Adding a GVM light: pick one Home Assistant has seen, or enter its address."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import callback

from . import protocol
from .const import (
    CONF_DEVICE_TYPE,
    CONF_KEEP_CONNECTED,
    CONF_READ_STATE,
    CONF_REFRESH_MINUTES,
    DEFAULT_KEEP_CONNECTED,
    DEFAULT_READ_STATE,
    DEFAULT_REFRESH_MINUTES,
    DOMAIN,
)

MANUAL = "manual"


class GvmLightConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, str] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input[CONF_ADDRESS] == MANUAL:
                return await self.async_step_manual()
            return await self._create(user_input[CONF_ADDRESS], user_input.get(CONF_NAME) or "GVM light")

        configured = self._async_current_ids(include_ignore=False)
        self._found = {}
        for info in bluetooth.async_discovered_service_info(self.hass, connectable=True):
            if info.address in configured or not protocol.looks_like_gvm(info.address, info.manufacturer_data):
                continue
            self._found[info.address] = f"{info.address} ({info.rssi} dBm)"
        if not self._found:
            return await self.async_step_manual()

        choices = {**self._found, MANUAL: "✎"}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(choices),
                    vol.Optional(CONF_NAME, default="GVM light"): str,
                }
            ),
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                address = protocol.normalize_address(user_input[CONF_ADDRESS])
            except ValueError:
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                return await self._create(address, user_input.get(CONF_NAME) or "GVM light")
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): str,
                    vol.Optional(CONF_NAME, default="GVM light"): str,
                }
            ),
            errors=errors,
        )

    async def _create(self, address: str, name: str) -> ConfigFlowResult:
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=name.strip() or "GVM light",
            data={CONF_ADDRESS: address},
            options={CONF_DEVICE_TYPE: f"{protocol.DEFAULT_DEVICE_TYPE:02x}"},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GvmLightOptionsFlow()


class GvmLightOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        options = self.config_entry.options
        current = options.get(CONF_DEVICE_TYPE, f"{protocol.DEFAULT_DEVICE_TYPE:02x}")
        minutes = int(options.get(CONF_REFRESH_MINUTES, DEFAULT_REFRESH_MINUTES))
        if user_input is not None:
            try:
                value = protocol.parse_device_type(user_input[CONF_DEVICE_TYPE])
            except ValueError:
                errors[CONF_DEVICE_TYPE] = "invalid_device_type"
            else:
                return self.async_create_entry(
                    data={
                        CONF_KEEP_CONNECTED: bool(user_input[CONF_KEEP_CONNECTED]),
                        CONF_READ_STATE: bool(user_input[CONF_READ_STATE]),
                        CONF_DEVICE_TYPE: f"{value:02x}",
                        CONF_REFRESH_MINUTES: int(user_input[CONF_REFRESH_MINUTES]),
                    }
                )
        keep = bool(options.get(CONF_KEEP_CONNECTED, DEFAULT_KEEP_CONNECTED))
        read = bool(options.get(CONF_READ_STATE, DEFAULT_READ_STATE))
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_KEEP_CONNECTED, default=keep): bool,
                    vol.Required(CONF_READ_STATE, default=read): bool,
                    vol.Required(CONF_REFRESH_MINUTES, default=minutes): vol.All(
                        vol.Coerce(int), vol.Range(min=0, max=1440)
                    ),
                    vol.Required(CONF_DEVICE_TYPE, default=current): str,
                }
            ),
            errors=errors,
        )
