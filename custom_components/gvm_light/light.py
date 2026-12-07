"""The light entity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import GvmConfigEntry
from . import protocol
from .const import DOMAIN
from .device import GvmLightError, track_presence


async def async_setup_entry(
    hass: HomeAssistant, entry: GvmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([GvmLight(entry)])


class GvmLight(RestoreEntity, LightEntity):
    """A GVM light.

    The state shown is what the light last reported; it is asked after connecting
    and every few minutes (see the options). Until it has answered, the state shown
    is the last one Home Assistant sent successfully (assumed state).
    """

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.HS}
    _attr_translation_key = "light"
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = [EFFECT_OFF, *protocol.EFFECTS]

    def __init__(self, entry: GvmConfigEntry) -> None:
        self._device = entry.runtime_data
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
        self._attr_effect = EFFECT_OFF
        self._applied: protocol.LightState | None = None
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
            if attrs.get(ATTR_EFFECT) in protocol.EFFECTS:
                self._attr_effect = attrs[ATTR_EFFECT]
        self._available = self._device.available
        for cancel in track_presence(self.hass, self._device.address, self._presence_changed):
            self.async_on_remove(cancel)
        self.async_on_remove(self._device.add_availability_listener(self._presence_changed))
        self.async_on_remove(self._device.add_listener(self._reported))
        if self._device.state is not None:
            self._apply(self._device.state)

    @property
    def assumed_state(self) -> bool:
        return self._device.state is None

    @property
    def min_color_temp_kelvin(self) -> int:
        return self._device.kelvin_range[0]

    @property
    def max_color_temp_kelvin(self) -> int:
        return self._device.kelvin_range[1]

    @callback
    def _reported(self) -> None:
        # Listeners are also called for the light's self-description (new colour
        # temperature range); re-apply the state only when it is a new report, so
        # an old report never undoes a command sent since.
        if self._device.state is not None and self._device.state is not self._applied:
            self._apply(self._device.state)
        self.async_write_ha_state()

    def _apply(self, state: protocol.LightState) -> None:
        """Show what the light reported."""
        self._applied = state
        self._attr_is_on = state.on
        if state.brightness > 0:
            self._attr_brightness = max(1, round(state.brightness * 255 / 100))
        low, high = self._device.kelvin_range
        if low <= state.kelvin <= high:
            self._attr_color_temp_kelvin = state.kelvin
        if state.hue is not None and state.saturation is not None:
            self._attr_hs_color = (float(state.hue), float(state.saturation))
        if state.mode == protocol.MODE_HSI:
            self._attr_color_mode = ColorMode.HS
        elif state.mode == protocol.MODE_CCT or state.mode is None:
            self._attr_color_mode = ColorMode.COLOR_TEMP
        self._attr_effect = state.effect if state.effect_active else EFFECT_OFF

    @callback
    def _presence_changed(self) -> None:
        available = self._device.available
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
        effect = kwargs.get(ATTR_EFFECT)
        if effect == EFFECT_OFF:
            # Leaving the effect: back to the last colour or colour temperature.
            effect = None
            if hs is None and kelvin is None:
                if self._attr_color_mode == ColorMode.HS:
                    hs = self._attr_hs_color
                else:
                    kelvin = self._attr_color_temp_kelvin
        elif effect is not None and effect not in protocol.EFFECTS:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="unknown_effect", translation_placeholders={"effect": str(effect)}
            )
        if not self._attr_is_on and hs is None and kelvin is None and brightness is None and effect is None:
            # Turning on with no settings: restore the last ones, the light may have forgotten them.
            if self._attr_effect in protocol.EFFECTS:
                effect = self._attr_effect
            elif self._attr_color_mode == ColorMode.HS:
                hs = self._attr_hs_color
            else:
                kelvin = self._attr_color_temp_kelvin
            brightness = self._attr_brightness
        await self._send(
            protocol.turn_on_packets(
                hs_color=hs,
                kelvin=kelvin,
                brightness_255=brightness,
                effect_name=effect,
                device_type=self._device.device_type,
                kelvin_range=self._device.kelvin_range,
            )
        )
        # Only now, after the light took the command, does the shown state change.
        self._attr_is_on = True
        if effect is not None:
            self._attr_effect = effect
        elif hs is not None or kelvin is not None:
            self._attr_effect = EFFECT_OFF
        if effect is None and hs is not None:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = (float(hs[0]), float(hs[1]))
        elif effect is None and kelvin is not None:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            low, high = self._device.kelvin_range
            self._attr_color_temp_kelvin = max(low, min(high, int(kelvin)))
        if brightness is not None:
            self._attr_brightness = int(brightness)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send([protocol.power(False, self._device.device_type)])
        self._attr_is_on = False
        self.async_write_ha_state()
