"""GTK application wiring the controller to the window."""

from __future__ import annotations

import locale
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib  # noqa: E402

from .controller import ControllerListener, DeviceStatus, MouseController  # noqa: E402
from .devices import load_catalog  # noqa: E402
from .flashmap import FlashMap  # noqa: E402
from .i18n import available_languages, language_for_locale, load_language  # noqa: E402
from .storage import load_preferences, save_preferences, set_autostart  # noqa: E402
from .ui.context import AppContext  # noqa: E402
from .ui.window import MainWindow  # noqa: E402

APPLICATION_ID = "io.github.kysona_linux.M600"
MINIMIZED_FLAG = "--minimized"
AUTOSTART_FLAGS = {"--enable-autostart": True, "--disable-autostart": False}


def _on_main_thread(callback, *args) -> None:
    def run() -> bool:
        callback(*args)
        return GLib.SOURCE_REMOVE

    GLib.idle_add(run)


class KysonaApplication(Adw.Application):
    def __init__(self, start_minimized: bool):
        super().__init__(application_id=APPLICATION_ID)
        self.start_minimized = start_minimized
        self.catalog = load_catalog()
        self.preferences = load_preferences()
        self.context: AppContext | None = None
        self.window: MainWindow | None = None
        self.controller = MouseController(
            self.catalog,
            ControllerListener(self._on_status, self._on_flash, self._on_pair_state, self._on_error),
            dispatch=_on_main_thread,
        )

    def do_activate(self) -> None:
        if self.window is None:
            self._build_window()
            self.controller.start()
            if self.start_minimized:
                self.hold()
                return
        self.window.present()

    def do_shutdown(self) -> None:
        self.controller.stop()
        Adw.Application.do_shutdown(self)

    def _language_file(self) -> str:
        if self.preferences.language_file in available_languages():
            return self.preferences.language_file
        return language_for_locale(locale.getlocale()[0])

    def _build_window(self) -> None:
        previous = self.context
        context = AppContext(self.catalog, load_language(self._language_file()), self.preferences)
        context.controller = self.controller
        if previous is not None:
            context.status, context.flash = previous.status, previous.flash
        self.context = context
        old_window, self.window = self.window, MainWindow(self, context, self._change_language)
        context.receive_status(context.status)
        if context.flash is not None:
            context.receive_flash(context.flash)
        if old_window is not None:
            self.window.present()
            old_window.destroy()

    def _change_language(self, file_name: str) -> None:
        if file_name == self.preferences.language_file:
            return
        self.preferences.language_file = file_name
        save_preferences(self.preferences)
        GLib.idle_add(lambda: self._build_window() or GLib.SOURCE_REMOVE)

    def _on_status(self, status: DeviceStatus) -> None:
        if self.context is not None:
            self.context.receive_status(status)

    def _on_flash(self, flash: FlashMap) -> None:
        if self.context is not None:
            self.context.receive_flash(flash)

    def _on_pair_state(self, state: int) -> None:
        if self.window is not None:
            self.window.settings.show_pair_state(state)

    def _on_error(self, message: str) -> None:
        if self.context is not None:
            self.context.toast(message)


def main() -> int:
    for flag, enabled in AUTOSTART_FLAGS.items():
        if flag in sys.argv:
            return 0 if set_autostart(enabled) else 1
    arguments = [argument for argument in sys.argv if argument != MINIMIZED_FLAG]
    application = KysonaApplication(start_minimized=MINIMIZED_FLAG in sys.argv)
    return application.run(arguments)
