"""The GVM packet format."""

from __future__ import annotations

import unittest

from _load import module

p = module("protocol")

# Packets produced by the earlier MQTT bridge add-on, which drove a real 880RS.
REFERENCE = {
    ("power", True): "4C540900315700000101677FFF",
    ("power", False): "4C540900315700000100775EFF",
    ("brightness", 0): "4C540900315700020100193EFF",
    ("brightness", 55): "4C5409003157000201375F8AFF",
    ("brightness", 100): "4C540900315700020164351CFF",
    ("temperature", 3200): "4C5409003157000301200A6CFF",
    ("temperature", 4321): "4C54090031570003012BBB07FF",
    ("temperature", 5600): "4C5409003157000301389955FF",
    ("hue", 0): "4C540900315700040100AB9EFF",
    ("hue", 123): "4C54090031570004011838A7FF",
    ("hue", 360): "4C5409003157000401486252FF",
    ("saturation", 0): "4C5409003157000501009CAEFF",
    ("saturation", 77): "4C54090031570005014D05C7FF",
    ("saturation", 100): "4C540900315700050164B08CFF",
    ("mode", 1): "4C540900315700060101D5DFFF",
    ("mode", 2): "4C540900315700060102E5BCFF",
}


class PacketTests(unittest.TestCase):
    def test_crc_check_value(self) -> None:
        self.assertEqual(p.crc16_xmodem(b"123456789"), 0x31C3)  # the published CRC-16/XMODEM check value

    def test_same_bytes_as_the_working_bridge(self) -> None:
        for (name, value), expected in REFERENCE.items():
            with self.subTest(name=name, value=value):
                self.assertEqual(getattr(p, name)(value).hex().upper(), expected)

    def test_values_are_clamped(self) -> None:
        self.assertEqual(p.brightness(150), p.brightness(100))
        self.assertEqual(p.brightness(-5), p.brightness(0))
        self.assertEqual(p.temperature(2000), p.temperature(3200))
        self.assertEqual(p.temperature(9000), p.temperature(5600))
        self.assertEqual(p.hue(400), p.hue(360))

    def test_other_device_type(self) -> None:
        self.assertEqual(p.power(True, 0x30)[4], 0x30)
        self.assertNotEqual(p.power(True, 0x30)[-3:-1], p.power(True, 0x31)[-3:-1])

    def test_bad_input(self) -> None:
        with self.assertRaises(ValueError):
            p.packet(0x100, 0)
        with self.assertRaises(ValueError):
            p.mode(4)


class TurnOnTests(unittest.TestCase):
    def test_colour(self) -> None:
        out = p.turn_on_packets(hs_color=(120.0, 50.0), brightness_255=255)
        self.assertEqual(out, [p.power(True), p.mode(p.MODE_HSI), p.hue(120), p.saturation(50), p.brightness(100)])

    def test_temperature(self) -> None:
        out = p.turn_on_packets(kelvin=4000)
        self.assertEqual(out, [p.power(True), p.mode(p.MODE_CCT), p.temperature(4000)])

    def test_plain_on(self) -> None:
        self.assertEqual(p.turn_on_packets(), [p.power(True)])

    def test_low_brightness_never_rounds_to_off(self) -> None:
        self.assertEqual(p.ha_brightness_to_percent(1), 1)
        self.assertEqual(p.ha_brightness_to_percent(0), 0)
        self.assertEqual(p.ha_brightness_to_percent(128), 50)


class EffectTests(unittest.TestCase):
    def test_effect_packets(self) -> None:
        # Command 07 with the effect number, as the GVM app sends it.
        self.assertEqual(p.effect("lightning")[:10], bytes.fromhex("4C540900315700070101"))
        self.assertEqual(p.effect("cop_car")[7:10], bytes.fromhex("070102"))
        self.assertEqual(p.effect("paparazzi")[7:10], bytes.fromhex("070108"))
        self.assertEqual(sorted(p.EFFECTS.values()), list(range(1, 9)))
        with self.assertRaises(ValueError):
            p.effect("fireworks")

    def test_effect_speed(self) -> None:
        self.assertEqual(p.effect_speed(10)[7:10], bytes.fromhex("08010a"))
        self.assertEqual(p.effect_speed(0)[9], 1)
        self.assertEqual(p.effect_speed(99)[9], 50)

    def test_turn_on_with_effect(self) -> None:
        out = p.turn_on_packets(effect_name="cop_car", hs_color=(0, 100), brightness_255=255)
        self.assertEqual(out, [p.power(True), p.mode(p.MODE_EFFECT), p.effect("cop_car"), p.brightness(100)])


class DiscoveryTests(unittest.TestCase):
    # Not a real device address: a locally administered one made up for the test.
    ADDR = "02:11:22:33:44:55"

    def test_signature(self) -> None:
        self.assertTrue(p.looks_like_gvm(self.ADDR, {0x4455: bytes.fromhex("33221102")}))
        self.assertTrue(p.looks_like_gvm(self.ADDR.lower(), {0x4455: bytes.fromhex("33221102"), 76: b"x"}))

    def test_other_devices(self) -> None:
        self.assertFalse(p.looks_like_gvm(self.ADDR, {}))
        self.assertFalse(p.looks_like_gvm(self.ADDR, {0x4455: bytes.fromhex("02112233")}))
        self.assertFalse(p.looks_like_gvm(self.ADDR, {76: bytes.fromhex("33221102")}))
        self.assertFalse(p.looks_like_gvm("not an address", {0x4455: b"\x00"}))

    def test_address_and_type_parsing(self) -> None:
        self.assertEqual(p.normalize_address(" 02-11-22-33-44-55 "), self.ADDR)
        for bad in ("", "02:11:22:33:44", "02:11:22:33:44:5G", "0211:22:33:44:55"):
            with self.assertRaises(ValueError, msg=bad):
                p.normalize_address(bad)
        self.assertEqual(p.parse_device_type("31"), 0x31)
        self.assertEqual(p.parse_device_type("0x30"), 0x30)
        for bad in ("", "0x", "123", "zz"):
            with self.assertRaises(ValueError, msg=bad):
                p.parse_device_type(bad)


if __name__ == "__main__":
    unittest.main()
