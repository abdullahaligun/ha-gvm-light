"""The GVM light Bluetooth protocol, without any Home Assistant code.

A command is one packet written to a single GATT characteristic. The packet is
hex text turned into bytes:

    4C 54 09 00 <device type> 57 00 <command> 01 <value> <CRC16-XMODEM, 2 bytes> FF

The CRC covers everything before it. The device type differs per model; the
880RS answers with 0x31. The values and ranges below were checked on an 880RS.
"""

from __future__ import annotations

import colorsys
from collections.abc import Mapping
from dataclasses import dataclass

CHARACTERISTIC = "00010203-0405-0607-0809-0a0b0c0d2b10"

DEFAULT_DEVICE_TYPE = 0x31  # GVM 880RS

CMD_POWER = 0x00
CMD_BRIGHTNESS = 0x02
CMD_TEMPERATURE = 0x03
CMD_HUE = 0x04
CMD_SATURATION = 0x05
CMD_MODE = 0x06
CMD_EFFECT = 0x07
CMD_EFFECT_SPEED = 0x08

MODE_CCT = 1
MODE_HSI = 2
MODE_EFFECT = 3

# The built-in effects, by the number the light takes (from the GVM app's effect
# grid for this light family).
EFFECTS = {
    "lightning": 1,  # Lightning
    "cop_car": 2,  # Cop car
    "candle": 3,  # Candle
    "tv": 4,  # TV
    "bad_bulb": 5,  # Bad bulb
    "party": 6,  # Party
    "disco": 7,  # Disco
    "paparazzi": 8,  # Paparazzi
}

# Effect speed is the time between steps, in tenths of a second (0.1 s to 5.0 s).
EFFECT_SPEED_MIN = 1
EFFECT_SPEED_MAX = 50

KELVIN_MIN = 3200
KELVIN_MAX = 5600


def crc16_xmodem(data: bytes) -> int:
    """CRC-16/XMODEM (polynomial 0x1021, start 0)."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def packet(command: int, value: int, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    """One command packet."""
    for name, number in (("command", command), ("value", value), ("device_type", device_type)):
        if not 0 <= number <= 0xFF:
            raise ValueError(f"{name} must fit in one byte, got {number}")
    body = bytes([0x4C, 0x54, 0x09, 0x00, device_type, 0x57, 0x00, command, 0x01, value])
    return body + crc16_xmodem(body).to_bytes(2, "big") + b"\xff"


def _clamp(value: float, low: int, high: int) -> int:
    return int(max(low, min(high, value)))


def power(on: bool, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    return packet(CMD_POWER, 1 if on else 0, device_type)


def brightness(percent: float, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    """Brightness in percent, 0 to 100."""
    return packet(CMD_BRIGHTNESS, _clamp(round(percent), 0, 100), device_type)


def temperature(
    kelvin: float,
    device_type: int = DEFAULT_DEVICE_TYPE,
    kelvin_range: tuple[int, int] = (KELVIN_MIN, KELVIN_MAX),
) -> bytes:
    """Colour temperature; the light takes it in steps of 100 K."""
    return packet(CMD_TEMPERATURE, _clamp(kelvin, *kelvin_range) // 100, device_type)


def hue(degrees: float, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    """Hue in degrees; the light takes it in steps of 5 degrees."""
    return packet(CMD_HUE, _clamp(degrees, 0, 360) // 5, device_type)


def saturation(percent: float, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    return packet(CMD_SATURATION, _clamp(round(percent), 0, 100), device_type)


def mode(value: int, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    if value not in (MODE_CCT, MODE_HSI, MODE_EFFECT):
        raise ValueError(f"unknown mode {value}")
    return packet(CMD_MODE, value, device_type)


def effect(name: str, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    """Start one of the built-in effects (the light must be in effect mode)."""
    if name not in EFFECTS:
        raise ValueError(f"unknown effect {name!r}")
    return packet(CMD_EFFECT, EFFECTS[name], device_type)


def effect_speed(tenths: float, device_type: int = DEFAULT_DEVICE_TYPE) -> bytes:
    """Time between effect steps, in tenths of a second."""
    return packet(CMD_EFFECT_SPEED, _clamp(round(tenths), EFFECT_SPEED_MIN, EFFECT_SPEED_MAX), device_type)


def ha_brightness_to_percent(value: int) -> int:
    """Home Assistant brightness (0-255) to the light's percent, never 0 for a light that is on."""
    if value <= 0:
        return 0
    return max(1, round(value / 255 * 100))


def rgb_to_hs(red: int, green: int, blue: int) -> tuple[float, float]:
    """RGB (0-255) to hue in degrees and saturation in percent."""
    h, s, _ = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
    return h * 360, s * 100


def turn_on_packets(
    *,
    hs_color: tuple[float, float] | None = None,
    kelvin: float | None = None,
    brightness_255: int | None = None,
    effect_name: str | None = None,
    device_type: int = DEFAULT_DEVICE_TYPE,
    kelvin_range: tuple[int, int] = (KELVIN_MIN, KELVIN_MAX),
) -> list[bytes]:
    """The packets for a turn-on request, in the order the light needs them.

    An effect wins over a colour; a colour or colour temperature ends an effect.
    """
    out = [power(True, device_type)]
    if effect_name is not None:
        out += [mode(MODE_EFFECT, device_type), effect(effect_name, device_type)]
    elif hs_color is not None:
        out += [mode(MODE_HSI, device_type), hue(hs_color[0], device_type), saturation(hs_color[1], device_type)]
    elif kelvin is not None:
        out += [mode(MODE_CCT, device_type), temperature(kelvin, device_type, kelvin_range)]
    if brightness_255 is not None:
        out.append(brightness(ha_brightness_to_percent(brightness_255), device_type))
    return out


# Asking the light who it is and what it is doing. GVM's app sends exactly these
# bytes (device id and type 0, no trailing FF) right after connecting.
QUERY = bytes.fromhex("4C5409000053000001009474")

REPLY_INFO = 0x53
REPLY_STATE = (0x4C, 0x03)


@dataclass(frozen=True)
class LightInfo:
    """What the light says about itself when asked."""

    device_type: int
    kelvin_min: int
    kelvin_max: int


@dataclass(frozen=True)
class LightState:
    """What the light says it is doing.

    Lights without colour report only the first four values; the rest are None.
    """

    on: bool
    channel: int
    brightness: int  # percent
    kelvin: int
    hue: int | None = None  # degrees
    saturation: int | None = None  # percent
    mode: int | None = None
    effect: str | None = None
    effect_speed: int | None = None  # tenths of a second

    @property
    def effect_active(self) -> bool:
        return self.mode == MODE_EFFECT and self.effect is not None


def effect_name(number: int) -> str | None:
    for name, value in EFFECTS.items():
        if value == number:
            return name
    return None


def parse_reply(data: bytes) -> LightInfo | LightState | None:
    """A notification from the light, or None for anything not understood.

    Layout, as GVM's app reads it: 4C 54, two bytes, the device id, the reply kind,
    the payload, and a two-byte CRC-16/XMODEM (sometimes followed by FF).
    """
    data = bytes(data)
    if data == QUERY:  # some firmware echoes the question
        return None
    if data.endswith(b"\xff") and len(data) > 8 and crc16_xmodem(data[:-3]) == int.from_bytes(data[-3:-1], "big"):
        data = data[:-1]
    if len(data) < 9 or data[:2] != b"LT" or crc16_xmodem(data[:-2]) != int.from_bytes(data[-2:], "big"):
        return None
    kind, payload = data[5], data[6:-2]
    if kind == REPLY_INFO and len(data) >= 11:
        low, high = data[9] * 100, data[10] * 100
        if not 1000 <= low < high <= 20000:
            low, high = KELVIN_MIN, KELVIN_MAX
        return LightInfo(device_type=data[4], kelvin_min=low, kelvin_max=high)
    if kind in REPLY_STATE and len(payload) >= 4:
        common = {
            "on": payload[0] == 1,
            "channel": payload[1],
            "brightness": min(payload[2], 100),
            "kelvin": payload[3] * 100,
        }
        if len(payload) >= 9:
            return LightState(
                **common,
                hue=min(payload[4] * 5, 360),
                saturation=min(payload[5], 100),
                mode=payload[6],
                effect=effect_name(payload[7]),
                effect_speed=payload[8],
            )
        return LightState(**common)
    return None


def normalize_address(address: str) -> str:
    """AA:BB:CC:DD:EE:FF in upper case; raises ValueError for anything else."""
    text = address.strip().upper().replace("-", ":")
    parts = text.split(":")
    if len(parts) != 6 or not all(len(p) == 2 and all(c in "0123456789ABCDEF" for c in p) for p in parts):
        raise ValueError("not a Bluetooth address")
    return text


def looks_like_gvm(address: str, manufacturer_data: Mapping[int, bytes]) -> bool:
    """Whether an advertisement has the GVM signature.

    GVM lights advertise no name. Their manufacturer data carries the device's own
    address in reverse byte order: the company id is the last two bytes, the payload
    the first four. Example: 02:11:22:33:44:55 gives {0x4455: 33 22 11 02}.
    """
    try:
        raw = bytes.fromhex(normalize_address(address).replace(":", ""))
    except ValueError:
        return False
    company = int.from_bytes(raw[4:6], "big")
    expected = bytes(reversed(raw[0:4]))
    return bytes(manufacturer_data.get(company, b"")) == expected


def parse_device_type(text: str) -> int:
    """A device type given as hex text, for example "31" or "0x31"."""
    value = text.strip().lower()
    if value.startswith("0x"):
        value = value[2:]
    if not value or len(value) > 2 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("device type must be one hex byte")
    return int(value, 16)
