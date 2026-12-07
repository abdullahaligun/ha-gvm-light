"""GVM Light: GVM video lights over Bluetooth, without an add-on or MQTT."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .device import GvmDevice

PLATFORMS = [Platform.LIGHT]

type GvmConfigEntry = ConfigEntry[GvmDevice]


async def async_setup_entry(hass: HomeAssistant, entry: GvmConfigEntry) -> bool:
    # The light does not have to be in range now. Setup never waits for it: the
    # entity is unavailable until an adapter sees the light, then it recovers by itself.
    entry.runtime_data = GvmDevice(hass, entry.data[CONF_ADDRESS], entry.title)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_change))
    return True


async def _reload_on_change(hass: HomeAssistant, entry: GvmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GvmConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_disconnect()
    return unloaded
