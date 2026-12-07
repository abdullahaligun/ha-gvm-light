"""The Bluetooth connection to one GVM light."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import COMMAND_TIMEOUT_SECONDS, IDLE_DISCONNECT_SECONDS, PACKET_GAP_SECONDS
from .protocol import CHARACTERISTIC

_LOGGER = logging.getLogger(__name__)


class GvmLightError(Exception):
    """A command did not reach the light."""


class GvmDevice:
    """Sends packets to the light; connects when needed and lets go when idle.

    Commands are sent one at a time. A command that cannot reach the light raises
    GvmLightError, so the caller never reports a state the light did not get.
    """

    def __init__(self, hass: HomeAssistant, address: str, name: str) -> None:
        self.hass = hass
        self.address = address
        self.name = name
        self._client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._idle: asyncio.TimerHandle | None = None

    def _ble_device(self) -> BLEDevice | None:
        return bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)

    async def _connect(self) -> BleakClientWithServiceCache:
        if self._client is not None and self._client.is_connected:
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
            # The 880RS answers on the same characteristic; listening is harmless and
            # some firmware only takes writes from a client that subscribed.
            await client.start_notify(CHARACTERISTIC, lambda _h, _d: None)
        except (BleakError, ValueError) as err:
            _LOGGER.debug("%s: no notifications: %s", self.name, err)
        self._client = client
        _LOGGER.debug("%s: connected", self.name)
        return client

    def _on_disconnect(self, _client: object) -> None:
        _LOGGER.debug("%s: disconnected", self.name)
        self._client = None

    def _schedule_idle_disconnect(self) -> None:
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
                _LOGGER.warning("%s: no answer within %s s", self.name, COMMAND_TIMEOUT_SECONDS)
                await self._drop()
                raise GvmLightError("the light did not answer in time") from err
            self._schedule_idle_disconnect()

    async def _drop(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:
                pass

    async def async_disconnect(self) -> None:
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

    return [
        bluetooth.async_register_callback(
            hass,
            _seen,
            bluetooth.BluetoothCallbackMatcher(address=address, connectable=True),
            bluetooth.BluetoothScanningMode.PASSIVE,
        ),
        bluetooth.async_track_unavailable(hass, _gone, address, connectable=True),
    ]
