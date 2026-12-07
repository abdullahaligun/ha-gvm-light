"""The light entity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import GvmConfigEntry
from . import protocol
from .const import CONF_DEVICE_TYPE, DOMAIN
from .device import GvmLightError, present, track_presence


async def async_setup_entry(
    hass: HomeAssistant, entry: GvmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([GvmLight(entry)])


class GvmLight(RestoreEntity, LightEntity):
    """A GVM light.

    The light does not report its state, so the state shown is the last one Home
    Assistant sent successfully (assumed state). Changes made with the buttons on
    the light are not seen.
    """

    _attr_has_entity_name = True
    _attr_name = None
    _attr_assumed_state = True
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.HS}
    _attr_min_color_temp_kelvin = protocol.KELVIN_MIN
    _attr_max_color_temp_kelvin = protocol.KELVIN_MAX
    _attr_translation_key = "light"

    def __init__(self, entry: GvmConfigEntry) -> None:
        self._device = entry.runtime_data
        self._device_type = protocol.parse_device_type(
            entry.options.get(CONF_DEVICE_TYPE, f"{protocol.DEFAULT_DEVICE_TYPE:02x}")
        )
        address = self._device.address
        self._attr_unique_id = address
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            connections={(CONNECTION_BLUETOOTH, address)},
            manufacturer="GVM",
            name=entry.title,
        )
        self._attr_is_on = False
        self._attr_brightness = 255
        self._attr_color_mode = ColorMode.COLOR_TEMP
        self._attr_color_temp_kelvin = 4400
        self._attr_hs_color = (0.0, 0.0)
        self._available = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._attr_is_on = last.state == STATE_ON
            attrs = last.attributes
            if attrs.get(ATTR_BRIGHTNESS) is not None:
                self._attr_brightness = int(attrs[ATTR_BRIGHTNESS])
            if attrs.get(ATTR_COLOR_TEMP_KELVIN) is not None:
                self._attr_color_temp_kelvin = int(attrs[ATTR_COLOR_TEMP_KELVIN])
            if attrs.get(ATTR_HS_COLOR) is not None:
                self._attr_hs_color = tuple(attrs[ATTR_HS_COLOR])
            if attrs.get("color_mode") in (ColorMode.HS, ColorMode.COLOR_TEMP):
                self._attr_color_mode = ColorMode(attrs["color_mode"])
        self._available = present(self.hass, self._device.address)
        for cancel in track_presence(self.hass, self._device.address, self._presence_changed):
            self.async_on_remove(cancel)

    @callback
    def _presence_changed(self) -> None:
        available = present(self.hass, self._device.address)
        if available != self._available:  # advertisements arrive often; write only on a change
            self._available = available
            self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._available

    async def _send(self, packets: list[bytes]) -> None:
        try:
            await self._device.async_send(packets)
        except GvmLightError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_reached", translation_placeholders={"error": str(err)}
            ) from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        hs = kwargs.get(ATTR_HS_COLOR)
        kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if not self._attr_is_on and hs is None and kelvin is None and brightness is None:
            # Turning on with no settings: restore the last ones, the light may have forgotten them.
            if self._attr_color_mode == ColorMode.HS:
                hs = self._attr_hs_color
            else:
                kelvin = self._attr_color_temp_kelvin
            brightness = self._attr_brightness
        await self._send(
            protocol.turn_on_packets(
                hs_color=hs, kelvin=kelvin, brightness_255=brightness, device_type=self._device_type
            )
        )
        # Only now, after the light took the command, does the shown state change.
        self._attr_is_on = True
        if hs is not None:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = (float(hs[0]), float(hs[1]))
        elif kelvin is not None:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = max(protocol.KELVIN_MIN, min(protocol.KELVIN_MAX, int(kelvin)))
        if brightness is not None:
            self._attr_brightness = int(brightness)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send([protocol.power(False, self._device_type)])
        self._attr_is_on = False
        self.async_write_ha_state()
