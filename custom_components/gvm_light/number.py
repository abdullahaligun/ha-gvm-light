"""The effect speed."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode, RestoreNumber
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GvmConfigEntry
from . import protocol
from .const import DOMAIN
from .device import GvmLightError, track_presence


async def async_setup_entry(
    hass: HomeAssistant, entry: GvmConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([GvmEffectSpeed(entry)])


class GvmEffectSpeed(RestoreNumber, NumberEntity):
    """Time between the steps of the light's built-in effects."""

    _attr_has_entity_name = True
    _attr_translation_key = "effect_speed"
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_native_min_value = protocol.EFFECT_SPEED_MIN / 10
    _attr_native_max_value = protocol.EFFECT_SPEED_MAX / 10
    _attr_native_step = 0.1
    _attr_mode = NumberMode.SLIDER
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: GvmConfigEntry) -> None:
        self._device = entry.runtime_data
        self._attr_unique_id = f"{self._device.address}-effect_speed"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self._device.address)})
        self._attr_native_value = 1.0
        self._applied: protocol.LightState | None = None
        self._available = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) is not None and last.native_value is not None:
            self._attr_native_value = float(last.native_value)
        self._available = self._device.available
        for cancel in track_presence(self.hass, self._device.address, self._presence_changed):
            self.async_on_remove(cancel)
        self.async_on_remove(self._device.add_availability_listener(self._presence_changed))
        self.async_on_remove(self._device.add_listener(self._reported))
        self._reported_quietly()

    @callback
    def _presence_changed(self) -> None:
        available = self._device.available
        if available != self._available:
            self._available = available
            self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._available

    def _reported_quietly(self) -> bool:
        state = self._device.state
        if state is None or state is self._applied:
            return False
        self._applied = state
        if state.effect_speed:
            self._attr_native_value = state.effect_speed / 10
        return True

    @callback
    def _reported(self) -> None:
        if self._reported_quietly():
            self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self._device.async_send([protocol.effect_speed(value * 10, self._device.device_type)])
        except GvmLightError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_reached", translation_placeholders={"error": str(err)}
            ) from err
        self._attr_native_value = round(value, 1)
        self.async_write_ha_state()
