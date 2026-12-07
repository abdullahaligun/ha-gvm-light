# GVM Light

A Home Assistant integration for GVM video lights that are controlled over Bluetooth. Install it from HACS, add the light, use it. There is no add-on, no MQTT broker and no second install step: it uses Home Assistant's own Bluetooth, so ESPHome Bluetooth proxies work too.

*Türkçe özet: Bluetooth ile kontrol edilen GVM video ışıkları için Home Assistant entegrasyonu. HACS'ten kur, ışığı ekle, kullan. Add-on ya da MQTT gerekmez; Home Assistant'ın kendi Bluetooth'unu kullanır, ESPHome Bluetooth proxy'leri de çalışır.*

> **Status: early development, no release yet.** Turning a GVM 880RS on has been verified through this integration; the other commands are byte-identical to an earlier bridge that drove the same light. The table at the bottom lists exactly what has been verified.

## What it does

- One light entity per GVM light: on/off, brightness, colour temperature (3200–5600 K) and colour (hue and saturation).
- The light's built-in effects: Lightning, Cop car, Candle, TV, Bad bulb, Party, Disco and Paparazzi. Choosing a colour or colour temperature, or the effect "Off", ends the effect.
- Finds GVM lights by itself: they advertise no name, but their Bluetooth data carries their own address in a known pattern, and only devices that match it are offered.
- The light is shown as unavailable while no Bluetooth adapter can see it, and becomes available again by itself. Setup never waits for the light.
- A command that does not reach the light gives an error and does not change the state shown.
- It connects only while sending and lets the connection go after a minute without commands, so other Bluetooth devices can use the adapter.

## Limits

- **The light does not report its state.** Home Assistant shows the last state it sent (an "assumed state"). Changes made with the knob on the light or with the GVM app are not seen.
- On a Raspberry Pi the built-in adapter does not support passive scanning: turn passive scanning off in the Bluetooth integration's options, or Home Assistant never sees the light. Connecting can take up to half a minute there, because Wi-Fi and Bluetooth share one radio.
- The light takes only one Bluetooth connection. Close the GVM phone app, and stop any other bridge (for example an MQTT bridge add-on) that talks to the same light.
- Colour temperature is set in steps of 100 K and hue in steps of 5 degrees; that is what the light accepts.

## Installation

1. Add this repository to HACS as a custom repository (category: Integration) and install it.
2. Restart Home Assistant.
3. Settings, Devices & services, Add integration, "GVM Light". Pick the light from the list, or enter its Bluetooth address.

Home Assistant needs a working Bluetooth adapter or an ESPHome Bluetooth proxy near the light.

### Settings

"Configure" on the integration has one setting, the device type. It is part of every command; the 880RS uses `31`. Change it only if your model does not react. If you find the value for your model, please open an issue so it can be added to the table.

## Tested lights

This table lists what has actually been verified, not what is expected to work.

| Light | Device type | Commands | This integration | Notes |
|---|---|---|---|---|
| GVM 880RS | `31` | on/off, brightness, colour temperature, hue and saturation worked from an earlier MQTT bridge with the same packets (the unit tests check the bytes are identical) | verified in Home Assistant 2026.11.3 on a Raspberry Pi: setup by address, the light shown as unavailable when out of reach and recovering by itself, turning on. Brightness, colour temperature, colour and effects not yet tried through this integration | Advertises no name; Bluetooth address pattern in its manufacturer data |

To add your light, open an issue with the model and what worked. Please do not post your light's Bluetooth address.

## How it works

Every command is one packet written to one Bluetooth characteristic: a fixed header, the device type, the command and its value, and a CRC-16/XMODEM. See [`protocol.py`](custom_components/gvm_light/protocol.py); it has no Home Assistant code and is fully unit-tested. Effects are mode 3 followed by command 7 with the effect number (1 to 8), as GVM's app sends them.

## Requirements

- Home Assistant with Bluetooth (a local adapter or an ESPHome Bluetooth proxy).
- A GVM light that is controlled over Bluetooth.

## Languages

English and Turkish (Türkçe). Adding a language is a single text file; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Trademarks

GVM and product names are trademarks of their respective owners. This project is not affiliated with, endorsed by or sponsored by GVM. Product names appear only to state compatibility.

## License

MIT, see [LICENSE](LICENSE).
