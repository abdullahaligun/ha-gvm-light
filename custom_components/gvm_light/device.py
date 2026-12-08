"""The Bluetooth connection to one GVM light."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from . import protocol
from .const import (
    COMMAND_TIMEOUT_SECONDS,
    IDLE_DISCONNECT_SECONDS,
    PACKET_GAP_SECONDS,
    REPLY_TIMEOUT_SECONDS,
)
from .protocol import CHARACTERISTIC

_LOGGER = logging.getLogger(__name__)

PRESENCE_CHECK_INTERVAL = timedelta(seconds=30)

# Keeping the connection: how often to look at it, and the pauses between
# reconnect attempts (doubling from the first to the last).
KEEPALIVE_CHECK_SECONDS = 30
RECONNECT_MIN_SECONDS = 10
RECONNECT_MAX_SECONDS = 300


class GvmLightError(Exception):
    """A command did not reach the light."""


class GvmDevice:
    """Sends packets to the light; connects when needed and lets go when idle.

    Commands are sent one at a time. A command that cannot reach the light raises
    GvmLightError, so the caller never reports a state the light did not get.

    Right after connecting the light is asked who it is and what it is doing, as
    GVM's app does, unless read_state is off. Its answers update `info` and
    `state`, and every listener is called. While connected, any later report from
    the light does the same.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        device_type: int,
        keep_connected: bool = True,
        read_state: bool = True,
    ) -> None:
        self.hass = hass
        self.address = address
        self.name = name
        self._configured_type = device_type
        self.keep_connected = keep_connected
        self.read_state = read_state
        self.info: protocol.LightInfo | None = None
        self.state: protocol.LightState | None = None
        self._listeners: list[Callable[[], None]] = []
        self._availability_listeners: list[Callable[[], None]] = []
        self._state_seen = asyncio.Event()
        self._client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._idle: asyncio.TimerHandle | None = None
        # The last Bluetooth device record seen for the light. The Pi's shared radio
        # hears the light's advertisements only now and then, and Home Assistant
        # forgets a device it has not heard for a while; connecting can still work.
        self._last_ble: BLEDevice | None = None
        self._wake = asyncio.Event()
        self._stopping = False

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    @property
    def available(self) -> bool:
        """Connected, or heard recently. A connected light does not advertise."""
        return self.connected or present(self.hass, self.address)

    def add_availability_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener when the connection opens or closes; returns the remove function."""
        self._availability_listeners.append(listener)
        return lambda: self._availability_listeners.remove(listener)

    def _availability_changed(self) -> None:
        for listener in list(self._availability_listeners):
            listener()

    def wake(self) -> None:
        """The light was heard again: try to connect now instead of waiting."""
        self._wake.set()

    async def async_keep_connected(self) -> None:
        """Hold the connection open, reconnecting with growing pauses when it drops.

        Commands then go out at once instead of waiting for a new connection.
        """
        pause = 0
        while not self._stopping:
            if not self.connected and self._ble_device() is not None:
                try:
                    await self.async_send([])
                    pause = 0
                except GvmLightError as err:
                    pause = min(max(pause * 2, RECONNECT_MIN_SECONDS), RECONNECT_MAX_SECONDS)
                    _LOGGER.debug("%s: reconnect failed, next try in %s s: %s", self.name, pause, err)
            self._wake.clear()
            try:
                # Connected: look again now and then. Not connected: wait the pause,
                # or less if the light is heard again.
                async with asyncio.timeout(pause or KEEPALIVE_CHECK_SECONDS):
                    await self._wake.wait()
            except TimeoutError:
                pass

    @property
    def device_type(self) -> int:
        """The type the light reported, or the configured one until it has."""
        return self.info.device_type if self.info is not None else self._configured_type

    @property
    def kelvin_range(self) -> tuple[int, int]:
        if self.info is not None:
            return self.info.kelvin_min, self.info.kelvin_max
        return protocol.KELVIN_MIN, protocol.KELVIN_MAX

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener when the light reports something; returns the remove function."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _on_notify(self, _handle: object, data: bytearray) -> None:
        reply = protocol.parse_reply(bytes(data))
        if reply is None:
            if bytes(data) != protocol.QUERY:
                _LOGGER.debug("%s: reply not understood: %s", self.name, bytes(data).hex())
            return
        _LOGGER.debug("%s: %s", self.name, reply)
        if isinstance(reply, protocol.LightInfo):
            self.info = reply
        else:
            self.state = reply
            self._state_seen.set()
        for listener in list(self._listeners):
            listener()

    def _ble_device(self) -> BLEDevice | None:
        device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
        if device is not None:
            self._last_ble = device
        return device or self._last_ble

    async def _connect(self) -> BleakClientWithServiceCache:
        if self.connected:
            return self._client
        device = self._ble_device()
        if device is None:
            raise GvmLightError("the light is not in range of any Bluetooth adapter")
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.name,
            disconnected_callback=self._on_disconnect,
            max_attempts=4,
            ble_device_callback=self._ble_device,
        )
        try:
            # The light answers on the same characteristic it is written to.
            await client.start_notify(CHARACTERISTIC, self._on_notify)
        except (BleakError, ValueError) as err:
            _LOGGER.debug("%s: no notifications: %s", self.name, err)
        self._client = client
        _LOGGER.debug("%s: connected", self.name)
        self._availability_changed()
        if self.read_state:
            try:
                await client.write_gatt_char(CHARACTERISTIC, protocol.QUERY, response=False)
            except BleakError as err:
                _LOGGER.debug("%s: could not ask for the state: %s", self.name, err)
        return client

    def _on_disconnect(self, _client: object) -> None:
        if self._client is None:  # dropped on purpose; _drop tells the listeners
            return
        _LOGGER.debug("%s: disconnected", self.name)
        self._client = None
        self._availability_changed()
        self.wake()  # the light let go: reconnect soon if the connection is to be kept

    def _schedule_idle_disconnect(self) -> None:
        if self.keep_connected:
            return
        if self._idle is not None:
            self._idle.cancel()
        self._idle = self.hass.loop.call_later(
            IDLE_DISCONNECT_SECONDS, lambda: self.hass.async_create_task(self.async_disconnect())
        )

    async def async_send(self, packets: Sequence[bytes]) -> None:
        """Write the packets in order; raise GvmLightError if they did not all go out."""
        async with self._lock:
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT_SECONDS):
                    for attempt in (1, 2):
                        try:
                            client = await self._connect()
                            for index, data in enumerate(packets):
                                if index:
                                    await asyncio.sleep(PACKET_GAP_SECONDS)
                                await client.write_gatt_char(CHARACTERISTIC, data, response=False)
                            break
                        except (BleakError, EOFError) as err:
                            # A stale connection fails on the first write; reconnect once.
                            _LOGGER.warning("%s: attempt %s failed: %s", self.name, attempt, err)
                            await self._drop()
                            if attempt == 2:
                                raise GvmLightError(f"could not write to the light: {err}") from err
            except TimeoutError as err:
                _LOGGER.warning("%s: connecting or writing took longer than %s s", self.name, COMMAND_TIMEOUT_SECONDS)
                await self._drop()
                raise GvmLightError("the light did not answer in time") from err
            self._schedule_idle_disconnect()

    async def async_refresh(self) -> bool:
        """Ask the light for its state. True if it answered in time.

        Raises GvmLightError if the light cannot be reached at all.
        """
        self._state_seen.clear()
        # Connecting asks by itself; on an open connection ask again.
        await self.async_send([protocol.QUERY] if self.connected else [])
        try:
            async with asyncio.timeout(REPLY_TIMEOUT_SECONDS):
                await self._state_seen.wait()
        except TimeoutError:
            _LOGGER.debug("%s: no state reply", self.name)
            return False
        return True

    async def _drop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:
                pass
            self._availability_changed()

    async def async_disconnect(self) -> None:
        self._stopping = True
        self._wake.set()
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None
        async with self._lock:
            await self._drop()


def present(hass: HomeAssistant, address: str) -> bool:
    """Whether a connectable adapter has seen the light recently."""
    return bluetooth.async_address_present(hass, address, connectable=True)


def track_presence(
    hass: HomeAssistant, address: str, on_change: Callable[[], None]
) -> list[Callable[[], None]]:
    """Call on_change when the light is seen again or goes out of range. Returns the cancel functions."""

    def _seen(_info: bluetooth.BluetoothServiceInfoBleak, _change: bluetooth.BluetoothChange) -> None:
        on_change()

    def _gone(_info: bluetooth.BluetoothServiceInfoBleak) -> None:
        on_change()

    @callback
    def _check(_now: datetime) -> None:
        on_change()

    return [
        # The callbacks alone missed a light that came back after being switched
        # off and on (it stayed unavailable for hours until a reload), so check
        # every half minute as well. on_change only acts on a real change.
        async_track_time_interval(hass, _check, PRESENCE_CHECK_INTERVAL),
        bluetooth.async_register_callback(
            hass,
            _seen,
            bluetooth.BluetoothCallbackMatcher(address=address, connectable=True),
            bluetooth.BluetoothScanningMode.PASSIVE,
        ),
        bluetooth.async_track_unavailable(hass, _gone, address, connectable=True),
    ]
