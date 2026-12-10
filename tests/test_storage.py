import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kysona import storage
from kysona.devices import load_catalog
from kysona.flashmap import MAX_MACRO_NAME, FlashMap, encode_image, fit_macro_name


class MacroNameTest(unittest.TestCase):
    def test_name_is_cut_by_utf8_bytes_without_splitting_characters(self):
        name = fit_macro_name("日本語のマクロ名前テスト" * 3)
        self.assertLessEqual(len(name.encode("utf-8")), MAX_MACRO_NAME)
        self.assertEqual(name, "日本語のマクロ名前テスト"[:10])

    def test_short_name_is_untouched(self):
        self.assertEqual(fit_macro_name("Macro 1"), "Macro 1")


class MacroFileTest(unittest.TestCase):
    def valid_action(self):
        return {"state": 0, "type": 1, "value": [4, 0], "delay": 20}

    def test_round_trip(self):
        data = {"name": "m", "cycle": 3, "actions": [self.valid_action()]}
        macro = storage.macro_from_dict(data)
        self.assertEqual(storage.macro_to_dict(macro)["actions"], data["actions"])

    def test_rejects_too_many_actions(self):
        data = {"name": "m", "actions": [self.valid_action()] * 71}
        with self.assertRaises(ValueError):
            storage.macro_from_dict(data)

    def test_rejects_unknown_action_type(self):
        data = {"name": "m", "actions": [{"state": 0, "type": 9, "value": [0, 0], "delay": 0}]}
        with self.assertRaises(ValueError):
            storage.macro_from_dict(data)

    def test_clamps_cycle_and_delay(self):
        data = {"name": "m", "cycle": 99999, "actions": [{"state": 0, "type": 1, "value": [4, 0], "delay": 10**9}]}
        macro = storage.macro_from_dict(data)
        self.assertEqual(macro.cycle, 255)
        self.assertEqual(macro.actions[0].delay_ms, 0xFFFF)

    def test_invalid_stored_macros_are_skipped(self):
        preferences = storage.Preferences(macros=[{"name": "ok", "actions": []}, "garbage", {"actions": [{"state": 7}]}])
        self.assertEqual([macro.name for macro in storage.load_macros(preferences)], ["ok"])


class PreferencesTest(unittest.TestCase):
    def test_non_object_settings_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": directory}):
            (storage.app_directory() / "settings.json").write_text("[1, 2]")
            self.assertEqual(storage.load_preferences(), storage.Preferences())


class ConfigImportTest(unittest.TestCase):
    def setUp(self):
        self.device = load_catalog().device_by_model(1)

    def write(self, directory, flash, **overrides):
        payload = {
            "format": storage.CONFIG_FILE_FORMAT,
            "version": storage.CONFIG_FILE_VERSION,
            "model_id": self.device.model_id,
            "sensor": self.device.sensor.model,
            "flash": encode_image(flash).hex(),
        }
        payload.update(overrides)
        path = Path(directory) / "config.json"
        path.write_text(json.dumps(payload))
        return path

    def default_flash(self):
        flash = FlashMap()
        for index, layout in enumerate(self.device.key_layout):
            key = flash.keys[index]
            key.type, key.param1, key.param2 = layout.type, layout.param1, layout.param2
        return flash

    def test_valid_file_is_imported(self):
        with tempfile.TemporaryDirectory() as directory:
            imported = storage.import_config(self.write(directory, self.default_flash()), self.device)
        self.assertGreaterEqual(imported.config.stage_count, 1)

    def test_rejects_file_from_another_model(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory, self.default_flash(), model_id=99)
            with self.assertRaises(storage.ConfigFileError):
                storage.import_config(path, self.device)

    def test_rejects_file_without_left_click(self):
        flash = self.default_flash()
        for key in flash.keys:
            key.type, key.param1, key.param2 = 0, 0, 0
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(storage.ConfigFileError):
                storage.import_config(self.write(directory, flash), self.device)

    def test_rejects_non_object_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("[]")
            with self.assertRaises(storage.ConfigFileError):
                storage.import_config(path, self.device)


class ServiceUnitTest(unittest.TestCase):
    def test_exec_start_escapes_systemd_specifiers(self):
        with mock.patch.object(storage, "_launch_environment_and_command", return_value=([], ["/opt/my %h/$app", "x"])):
            unit = storage._service_unit()
        self.assertIn('ExecStart="/opt/my %%h/$$app" "x" "--minimized"', unit)


if __name__ == "__main__":
    unittest.main()
