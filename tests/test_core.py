import unittest

from kysona import bindings, dpi, flashmap, keycodes, protocol
from kysona.devices import load_catalog, report_rate_options
from kysona.flashmap import Action, ActionType, KeyState, KeyType
from kysona.i18n import available_languages, language_for_locale, load_language
from kysona.protocol import Command, Packet

# Frames captured from a real KYSONA M600 receiver.
VERSION_RESPONSE = bytes.fromhex("0812000000020115000000000000000023")
BATTERY_RESPONSE = bytes.fromhex("08040000000264001020000000000000b3")
FLASH_RESPONSE = bytes.fromhex("08080000000a084d025301540055005592")


class ProtocolTest(unittest.TestCase):
    def test_request_matches_vendor_dll_layout(self):
        self.assertEqual(Packet(Command.READ_VERSION).encode().hex(), "081200000000000000000000000000003b")

    def test_read_flash_request(self):
        frame = protocol.read_flash_packets(0x60, 10)[0].encode()
        self.assertEqual(frame[:6], bytes([0x08, 0x08, 0x00, 0x00, 0x60, 0x0A]))
        self.assertEqual(frame[16], protocol.checksum(frame[:16]))

    def test_decodes_captured_responses(self):
        version = Packet.decode(VERSION_RESPONSE)
        self.assertEqual(version.data, b"\x01\x15")
        battery = Packet.decode(BATTERY_RESPONSE)
        self.assertEqual(battery.data[0], 100)
        self.assertEqual((battery.payload[2] << 8) | battery.payload[3], 4128)

    def test_rejects_corrupted_frame(self):
        corrupted = bytearray(VERSION_RESPONSE)
        corrupted[7] ^= 0xFF
        self.assertIsNone(Packet.decode(bytes(corrupted)))

    def test_write_flash_splits_in_ten_byte_chunks(self):
        packets = protocol.write_flash_packets(0x300, bytes(range(23)))
        self.assertEqual([packet.address for packet in packets], [0x300, 0x30A, 0x314])
        self.assertEqual(packets[-1].declared_length, 3)

    def test_pair_only_cid_layout(self):
        frame = protocol.enter_pair_only_cid(0x22).encode()
        self.assertEqual(frame[:9], bytes([0x08, 0x05, 0, 0, 0, 0x02, 0, 0, 0x22]))


class FlashMapTest(unittest.TestCase):
    def test_parses_captured_config_head(self):
        response = Packet.decode(FLASH_RESPONSE)
        image = bytearray(flashmap.FLASH_SIZE)
        image[0:10] = response.data
        flash = flashmap.decode_flash(bytes(image))
        self.assertEqual(flash.config.report_rate, 8)
        self.assertEqual(flash.config.stage_count, 2)
        self.assertEqual(flash.config.current_stage, 1)

    def test_round_trip(self):
        flash = flashmap.FlashMap()
        flash.config.report_rate = 2
        flash.config.debounce_ms = 4
        flash.dpi_stages[3] = flashmap.DpiStage(raw=31, raw_y=31, extension=0, color=(1, 2, 3))
        flash.keys[4] = flashmap.KeyFunction(KeyType.MACRO, 4, bindings.CYCLE_UNTIL_RELEASED)
        flash.macros[4] = flashmap.Macro(
            name="Test",
            actions=[
                Action(KeyState.DOWN, ActionType.KEYBOARD, (0x04, 0), 25),
                Action(KeyState.UP, ActionType.KEYBOARD, (0x04, 0), 300),
            ],
        )
        flash.shortcuts[2] = flashmap.Shortcut(
            [Action(KeyState.DOWN, ActionType.MEDIA, (0xE9, 0)), Action(KeyState.UP, ActionType.MEDIA, (0xE9, 0))]
        )
        decoded = flashmap.decode_flash(flashmap.encode_image(flash))
        self.assertEqual(decoded, flash)

    def test_only_changed_fields_are_written(self):
        before = flashmap.FlashMap()
        after = before.clone()
        after.config.motion_sync = False
        self.assertEqual(flashmap.changed_fields(before, after), [(0xAB, bytes([0, 0x55]))])

    def test_keys_are_written_after_their_slots(self):
        before = flashmap.FlashMap()
        after = before.clone()
        bindings.assign_media(after, 3, 0xE2)
        addresses = [address for address, _ in flashmap.changed_fields(before, after)]
        self.assertEqual(addresses, [flashmap.shortcut_address(3), flashmap.ADDR_KEYS + 12])

    def test_bad_checksum_falls_back_to_defaults(self):
        flash = flashmap.decode_flash(bytes(flashmap.FLASH_SIZE))
        self.assertEqual(flash.config.debounce_ms, 8)
        self.assertTrue(flash.config.motion_sync)


class DpiTest(unittest.TestCase):
    def setUp(self):
        self.sensor = load_catalog().device_by_model(1).sensor

    def test_round_trip_over_whole_range(self):
        for value in dpi.step_values(self.sensor):
            raw, extension = dpi.encode(self.sensor, value)
            self.assertEqual(dpi.decode(self.sensor, raw, extension), value, value)

    def test_high_range_uses_multiplier(self):
        raw, extension = dpi.encode(self.sensor, 32000)
        self.assertTrue(extension & 0x11)

    def test_snap(self):
        self.assertEqual(dpi.snap(self.sensor, 26040), 26000)
        self.assertEqual(dpi.snap(self.sensor, 26140), 26100)
        self.assertEqual(dpi.snap(self.sensor, 10), 50)


class CatalogTest(unittest.TestCase):
    def test_portuguese_covers_every_english_text(self):
        english, portuguese = load_language("0-English.xml"), load_language("3-Português (Brasil).xml")
        self.assertEqual(portuguese.display_name, "Português (Brasil)")
        self.assertEqual(set(portuguese.texts), set(english.texts))
        self.assertEqual(
            {name: [value for value, _ in items] for name, items in portuguese.combo_boxes.items()},
            {name: [value for value, _ in items] for name, items in english.combo_boxes.items()},
        )
        self.assertEqual(
            [(e.type, e.value, e.has_submenu) for e in portuguese.key_functions],
            [(e.type, e.value, e.has_submenu) for e in english.key_functions],
        )
        self.assertEqual(
            {kind: [(e.type, e.value) for e in entries] for kind, entries in portuguese.sub_key_functions.items()},
            {kind: [(e.type, e.value) for e in entries] for kind, entries in english.sub_key_functions.items()},
        )
        self.assertEqual(portuguese.debounce_times, english.debounce_times)
        self.assertEqual(portuguese.text("App_TabSettings"), "Configurações")

    def test_language_follows_system_locale(self):
        self.assertEqual(language_for_locale("pt_BR.UTF-8"), "3-Português (Brasil).xml")
        self.assertEqual(language_for_locale("pt_PT"), "3-Português (Brasil).xml")
        self.assertEqual(language_for_locale("ko_KR.UTF-8"), "1-한국어.xml")
        self.assertEqual(language_for_locale("en_US.UTF-8"), "0-English.xml")
        self.assertEqual(language_for_locale(None), "0-English.xml")

    def test_m600_profile(self):
        catalog = load_catalog()
        self.assertEqual(catalog.vendor_id, 0x3554)
        self.assertIn(0xF57C, catalog.dongle_product_ids)
        self.assertEqual(catalog.company_id, 0x22)
        device = catalog.device_by_model(1)
        self.assertEqual(device.name, "M600")
        self.assertEqual(device.visible_keys, 6)
        self.assertEqual(device.sensor.model, "3395")
        self.assertTrue(device.sensor.supports("MOTION_SYNC"))
        self.assertTrue(device.supports_long_range)
        self.assertFalse(device.supports_dongle_led)
        self.assertEqual(report_rate_options(device, 0), [125, 250, 500, 1000])

    def test_languages_load(self):
        for file_name in available_languages():
            language = load_language(file_name)
            self.assertTrue(language.key_functions)
            self.assertIn("customComboBox_LOD", language.combo_boxes)


class BindingTest(unittest.TestCase):
    def test_combo_presses_then_releases_in_reverse(self):
        flash = flashmap.FlashMap()
        keys = [keycodes.by_name("LCtrl"), keycodes.by_name("C")]
        bindings.assign_combo(flash, 0, keys)
        states = [(action.state, action.type, action.value[0]) for action in flash.shortcuts[0].actions]
        self.assertEqual(states, [(0, 0, 1), (0, 1, 6), (1, 1, 6), (1, 0, 1)])

    def test_last_left_click_is_protected(self):
        flash = flashmap.FlashMap()
        flash.keys[0] = bindings.LEFT_CLICK
        self.assertTrue(bindings.would_remove_last_left_click(flash, 0, 6))
        flash.keys[5] = bindings.LEFT_CLICK
        self.assertFalse(bindings.would_remove_last_left_click(flash, 0, 6))

    def test_hardware_keycode_translation(self):
        self.assertEqual(keycodes.from_hardware_keycode(38).name, "A")
        self.assertEqual(keycodes.from_hardware_keycode(50).type, ActionType.MODIFIER)


if __name__ == "__main__":
    unittest.main()
