"""GVM Light: GVM video lights over Bluetooth, without an add-on or MQTT."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from . import protocol
from .const import (
    CONF_DEVICE_TYPE,
    CONF_KEEP_CONNECTED,
    CONF_READ_STATE,
    CONF_REFRESH_MINUTES,
    DEFAULT_KEEP_CONNECTED,
    DEFAULT_READ_STATE,
    DEFAULT_REFRESH_MINUTES,
)
from .device import GvmDevice, GvmLightError, present, track_presence

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.LIGHT, Platform.NUMBER]

# Give the Bluetooth adapters time to hear the light after a restart.
FIRST_REFRESH_SECONDS = 30

type GvmConfigEntry = ConfigEntry[GvmDevice]


async def async_setup_entry(hass: HomeAssistant, entry: GvmConfigEntry) -> bool:
    # The light does not have to be in range now. Setup never waits for it: the
    # entities are unavailable until an adapter sees the light, then recover by themselves.
    device_type = protocol.parse_device_type(
        entry.options.get(CONF_DEVICE_TYPE, f"{protocol.DEFAULT_DEVICE_TYPE:02x}")
    )
    keep_connected = bool(entry.options.get(CONF_KEEP_CONNECTED, DEFAULT_KEEP_CONNECTED))
    read_state = bool(entry.options.get(CONF_READ_STATE, DEFAULT_READ_STATE))
    device = GvmDevice(hass, entry.data[CONF_ADDRESS], entry.title, device_type, keep_connected, read_state)
    entry.runtime_data = device
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_change))

    async def refresh(_now: datetime | None = None) -> None:
        if not device.available:
            return
        try:
            await device.async_refresh()
        except GvmLightError as err:
            _LOGGER.debug("%s: refresh failed: %s", device.name, err)

    @callback  # timers must run it in the event loop, not in a worker thread
    def start_refresh(_now: datetime | None = None) -> None:
        entry.async_create_background_task(hass, refresh(), f"{entry.title} refresh")

    was_present = present(hass, device.address)

    @callback
    def presence_changed() -> None:
        nonlocal was_present
        now_present = present(hass, device.address)
        if now_present != was_present:
            _LOGGER.info("%s: %s", device.name, "in range again" if now_present else "out of range")
        if now_present and not was_present:
            if keep_connected:
                device.wake()  # connecting asks the light what it is doing
            elif read_state:
                start_refresh()  # back in range: read what it is doing now
        was_present = now_present

    for cancel in track_presence(hass, device.address, presence_changed):
        entry.async_on_unload(cancel)
    if keep_connected:
        entry.async_create_background_task(hass, device.async_keep_connected(), f"{entry.title} connection")
    elif read_state:
        entry.async_on_unload(async_call_later(hass, FIRST_REFRESH_SECONDS, start_refresh))
    minutes = int(entry.options.get(CONF_REFRESH_MINUTES, DEFAULT_REFRESH_MINUTES))
    if read_state and minutes > 0:
        entry.async_on_unload(async_track_time_interval(hass, start_refresh, timedelta(minutes=minutes)))
    return True


async def _reload_on_change(hass: HomeAssistant, entry: GvmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GvmConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_disconnect()
    return unloaded
