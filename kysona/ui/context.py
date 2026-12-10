"""State shared by every page: device status, editable flash map and services."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import GLib

from ..bindings import MacroDefinition
from ..controller import DeviceStatus, LinkState, MouseController
from ..devices import DeviceProfile, DriverCatalog
from ..flashmap import FlashMap
from ..i18n import Language
from ..storage import Preferences, load_macros, store_macros
from .widgets import set_dialog_labels

APPLY_DELAY_MS = 250


class AppContext:
    def __init__(self, catalog: DriverCatalog, language: Language, preferences: Preferences):
        self.catalog = catalog
        self.language = language
        self.preferences = preferences
        self.controller: MouseController | None = None
        self.status = DeviceStatus()
        self.flash: FlashMap | None = None
        self.macros: list[MacroDefinition] = load_macros(preferences)
        set_dialog_labels(language.text("Cancel", "Cancel").split("(")[0], language.text("OK", "OK").split("(")[0])
        self.toast: Callable[[str], None] = lambda message: None
        self._apply_source: int | None = None
        self._flash_listeners: list[Callable[[], None]] = []
        self._status_listeners: list[Callable[[], None]] = []
        self._macro_listeners: list[Callable[[], None]] = []

    def t(self, key: str, fallback: str | None = None) -> str:
        return self.language.text(key, fallback)

    @property
    def device(self) -> DeviceProfile:
        return self.status.device or self.catalog.devices[0]

    @property
    def ready(self) -> bool:
        return self.status.link == LinkState.READY and self.flash is not None

    def on_flash_changed(self, listener: Callable[[], None]) -> None:
        self._flash_listeners.append(listener)

    def on_status_changed(self, listener: Callable[[], None]) -> None:
        self._status_listeners.append(listener)

    def on_macros_changed(self, listener: Callable[[], None]) -> None:
        self._macro_listeners.append(listener)

    def receive_flash(self, flash: FlashMap) -> None:
        self.flash = flash
        for listener in self._flash_listeners:
            listener()

    def receive_status(self, status: DeviceStatus) -> None:
        self.status = status
        if status.link == LinkState.NO_RECEIVER:
            self.flash = None
        for listener in self._status_listeners:
            listener()

    def commit(self, refresh_pages: bool = False) -> None:
        """Queue the edited flash map for writing, coalescing bursts of changes."""
        if self._apply_source is not None:
            GLib.source_remove(self._apply_source)
        self._apply_source = GLib.timeout_add(APPLY_DELAY_MS, self._flush)
        if refresh_pages:
            GLib.idle_add(self._notify_flash_listeners)

    def _notify_flash_listeners(self) -> bool:
        for listener in self._flash_listeners:
            listener()
        return GLib.SOURCE_REMOVE

    def _flush(self) -> bool:
        self._apply_source = None
        if self.controller is not None and self.flash is not None:
            self.controller.apply(self.flash)
        return GLib.SOURCE_REMOVE

    def save_macros(self) -> None:
        store_macros(self.preferences, self.macros)
        for listener in self._macro_listeners:
            listener()
