import faulthandler
import unittest

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from kysona import keycodes  # noqa: E402
from kysona.bindings import MacroDefinition, assign_macro, describe_binding  # noqa: E402
from kysona.controller import DeviceStatus, LinkState  # noqa: E402
from kysona.devices import load_catalog  # noqa: E402
from kysona.flashmap import Action, ActionType, FlashMap, KeyState  # noqa: E402
from kysona.i18n import available_languages, load_language  # noqa: E402
from kysona.storage import Preferences  # noqa: E402
from kysona.ui.binding_dialog import BindingDialog  # noqa: E402
from kysona.ui.context import AppContext  # noqa: E402
from kysona.ui.macros_page import MacrosPage  # noqa: E402
from kysona.ui.window import MainWindow  # noqa: E402

DEADLOCK_SECONDS = 20
DISPLAY_AVAILABLE = Gtk.init_check()


def pump_events(milliseconds: int = 300) -> None:
    loop = GLib.MainLoop()
    GLib.timeout_add(milliseconds, loop.quit)
    loop.run()


def build_context(language_file: str = "0-English.xml") -> AppContext:
    catalog = load_catalog()
    context = AppContext(catalog, load_language(language_file), Preferences())
    context.save_macros = lambda: [listener() for listener in context._macro_listeners]
    context.status = DeviceStatus(link=LinkState.READY, device=catalog.device_by_model(1))
    context.flash = FlashMap()
    for index, layout in enumerate(context.device.key_layout):
        key = context.flash.keys[index]
        key.type, key.param1, key.param2 = layout.type, layout.param1, layout.param2
    return context


@unittest.skipUnless(DISPLAY_AVAILABLE, "no graphical display")
class UiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Adw.init()
        cls.application = Adw.Application(application_id="test.kysona.ui")
        cls.application.register(None)

    def setUp(self):
        faulthandler.dump_traceback_later(DEADLOCK_SECONDS, exit=True)

    def tearDown(self):
        faulthandler.cancel_dump_traceback_later()

    def test_changing_report_rate_does_not_freeze(self):
        context = build_context()
        window = MainWindow(self.application, context, lambda language: None)
        context.receive_status(context.status)
        context.receive_flash(context.flash)
        page = window.stack.get_child_by_name("performance")
        for selected, expected in ((1, 4), (2, 2), (3, 1), (0, 8)):
            page.report_rate.set_selected(selected)
            pump_events()
            self.assertEqual(context.flash.config.report_rate, expected)
        window.destroy()

    def test_report_rate_options_follow_flash_after_refresh(self):
        context = build_context()
        window = MainWindow(self.application, context, lambda language: None)
        context.receive_flash(context.flash)
        page = window.stack.get_child_by_name("performance")
        context.flash.config.report_rate = 2
        context.receive_flash(context.flash)
        self.assertEqual(page.rates[page.report_rate.get_selected()], 500)
        window.destroy()

    def test_every_key_function_can_be_assigned_in_every_language(self):
        for language_file in available_languages():
            context = build_context(language_file)
            context.macros = [MacroDefinition("m1", [Action(KeyState.DOWN, ActionType.KEYBOARD, (4, 0), 20), Action(KeyState.UP, ActionType.KEYBOARD, (4, 0), 20)], 3)]
            for key_index in range(context.device.visible_keys):
                dialog = BindingDialog(context, key_index, lambda: None)
                for selected in range(len(context.language.key_functions)):
                    dialog.function_row.set_selected(selected)
                    if dialog.combo_row.get_visible():
                        dialog._set_combo([keycodes.by_name("LCtrl"), keycodes.by_name("C")])
                    flash = context.flash.clone()
                    dialog._assign(flash)
                    describe_binding(flash, key_index, context.language, context.device.sensor)

    def test_macro_editor_records_inserts_moves_and_saves(self):
        context = build_context()
        context.macros = [MacroDefinition("m1", [], 1)]
        assign_macro(context.flash, 3, context.macros[0])
        window = Adw.ApplicationWindow(application=self.application)
        page = MacrosPage(context)
        window.set_content(page)
        page.library.select_row(page.library.get_row_at_index(0))
        page.insert_choice.set_selected(3)
        page._insert_action()
        page.recording = True
        page._record_key(38, KeyState.DOWN)
        page._record_key(38, KeyState.UP)
        page.recording = False
        page.actions_list.select_row(page.actions_list.get_row_at_index(0))
        page._move(1)
        page.cycle_choice.set_selected(2)
        page._save()
        saved = context.macros[0]
        self.assertEqual(len(saved.actions), 4)
        self.assertEqual(saved.cycle, 255)
        self.assertEqual(len(context.flash.macros[3].actions), 4)
        window.destroy()

    def test_import_name_collision_terminates_and_fits_device_limit(self):
        context = build_context()
        long_name = "x" * 40
        window = Adw.ApplicationWindow(application=self.application)
        page = MacrosPage(context)
        window.set_content(page)
        for _ in range(4):
            context.macros.append(MacroDefinition(page._free_name(long_name), [], 1))
        names = [macro.name for macro in context.macros]
        self.assertEqual(len(set(names)), 4)
        self.assertTrue(all(len(name.encode("utf-8")) <= 30 for name in names))
        window.destroy()

    def test_renaming_keeps_unsaved_action_edits(self):
        context = build_context()
        context.macros = [MacroDefinition("m1", [], 1)]
        window = Adw.ApplicationWindow(application=self.application)
        page = MacrosPage(context)
        window.set_content(page)
        page.library.select_row(page.library.get_row_at_index(0))
        page.insert_choice.set_selected(3)
        page._insert_action()
        context.macros[0].name = "renamed"
        context.save_macros()
        self.assertEqual(len(page.draft), 2)
        self.assertEqual(page.selected, 0)
        window.destroy()


if __name__ == "__main__":
    unittest.main()
