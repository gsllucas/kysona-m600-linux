"""Dialog that assigns a function to one mouse button."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from .. import bindings, keycodes
from ..flashmap import KeyType, fit_macro_name
from ..i18n import KeyFunctionEntry
from .context import AppContext
from .widgets import inform

_CYCLE_MODES = (
    ("label_CycleTimes", "Times of cycles", None),
    ("label_UntilThisKeyPressed", "Cycle Until This Key Pressed", bindings.CYCLE_UNTIL_THIS_KEY_PRESSED),
    ("label_UntilKeyPressed", "Cycle Until Key Pressed", bindings.CYCLE_UNTIL_ANY_KEY_PRESSED),
    ("label_UntilKeyReleased", "Cycle Until Key Released", bindings.CYCLE_UNTIL_RELEASED),
)


def _is_combo(entry: KeyFunctionEntry) -> bool:
    return entry.type == KeyType.SHORTCUT and not entry.has_submenu


def _is_media(entry: KeyFunctionEntry) -> bool:
    return entry.type == KeyType.SHORTCUT and entry.has_submenu


class BindingDialog(Adw.Dialog):
    def __init__(self, context: AppContext, key_index: int, on_applied):
        super().__init__(title=f"{context.t('label_KeyList', 'Keys List')} — {key_index + 1}", content_width=460)
        self.context = context
        self.key_index = key_index
        self.on_applied = on_applied
        self.entries = context.language.key_functions
        self.combo_keys: list[keycodes.KeyCode] = []

        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=context.t("Cancel", "Cancel").split("(")[0])
        cancel.connect("clicked", lambda _button: self.close())
        apply = Gtk.Button(label=context.t("OK", "OK").split("(")[0], css_classes=["suggested-action"])
        apply.connect("clicked", lambda _button: self._apply())
        header.pack_start(cancel)
        header.pack_end(apply)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        page = Adw.PreferencesPage()
        toolbar.set_content(page)
        self.set_child(toolbar)

        group = Adw.PreferencesGroup()
        self.function_row = Adw.ComboRow(title=context.t("App_Function", "Function"), model=Gtk.StringList.new([e.name for e in self.entries]))
        self.function_row.connect("notify::selected", lambda *_args: self._show_details())
        group.add(self.function_row)
        page.add(group)

        self.details = Adw.PreferencesGroup()
        page.add(self.details)
        self._build_detail_rows()
        self._capture = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self._capture.connect("key-pressed", self._on_key_pressed)
        self.add_controller(self._capture)
        self._preselect()

    def _build_detail_rows(self) -> None:
        t = self.context.t
        self.sub_row = Adw.ComboRow(title=t("App_Option", "Option"))
        self.fire_interval = Adw.SpinRow.new_with_range(*bindings.FIRE_INTERVAL_RANGE, 1)
        self.fire_interval.set_title(t("FireKeyInterval", "Interval (10-255)"))
        self.fire_times = Adw.SpinRow.new_with_range(*bindings.FIRE_TIMES_RANGE, 1)
        self.fire_times.set_title(t("FireKeyTimes", "Times (0-3)"))
        self.fire_times.set_subtitle(t("FireKeyTips", ""))
        self.combo_row = Adw.ActionRow(title=t("InputComboKey", "Please enter keystroke"), subtitle="—")
        clear = Gtk.Button(icon_name="edit-clear-symbolic", valign=Gtk.Align.CENTER, tooltip_text=t("App_Clear", "Clear"))
        clear.connect("clicked", lambda _button: self._set_combo([]))
        self.combo_row.add_suffix(clear)
        self.macro_row = Adw.ComboRow(title=t("label_MacroList", "Macros List"))
        self.cycle_row = Adw.ComboRow(
            title=t("label_CycleTimes", "Times of cycles"),
            model=Gtk.StringList.new([t(key, fallback) for key, fallback, _ in _CYCLE_MODES]),
        )
        self.cycle_row.connect("notify::selected", lambda *_args: self.cycle_count.set_sensitive(self.cycle_row.get_selected() == 0))
        self.cycle_count = Adw.SpinRow.new_with_range(1, bindings.MAX_CYCLE_COUNT, 1)
        self.cycle_count.set_title(t("label_CycleTimes", "Times of cycles"))
        for row in (self.sub_row, self.fire_interval, self.fire_times, self.combo_row, self.macro_row, self.cycle_row, self.cycle_count):
            self.details.add(row)

    @property
    def selected_entry(self) -> KeyFunctionEntry:
        return self.entries[self.function_row.get_selected()]

    def _sub_entries(self) -> list[KeyFunctionEntry]:
        entry = self.selected_entry
        return self.context.language.sub_key_functions.get(entry.type, []) if entry.has_submenu else []

    def _show_details(self) -> None:
        entry = self.selected_entry
        is_macro = entry.type == KeyType.MACRO
        is_fire = entry.type == KeyType.FIRE
        self.sub_row.set_visible(entry.has_submenu and not is_macro)
        if entry.has_submenu and not is_macro:
            self.sub_row.set_model(Gtk.StringList.new([sub.name for sub in self._sub_entries()]))
        self.fire_interval.set_visible(is_fire)
        self.fire_times.set_visible(is_fire)
        self.combo_row.set_visible(_is_combo(entry))
        self.macro_row.set_visible(is_macro)
        self.cycle_row.set_visible(is_macro)
        self.cycle_count.set_visible(is_macro)
        if is_macro:
            self.macro_row.set_model(Gtk.StringList.new([macro.name for macro in self.context.macros]))
        self.details.set_visible(entry.has_submenu or is_fire or _is_combo(entry))

    def _preselect(self) -> None:
        flash = self.context.flash
        function = flash.keys[self.key_index]
        index = self._entry_index_for(function)
        self.function_row.set_selected(index)
        self._show_details()
        entry = self.entries[index]
        if entry.has_submenu and entry.type != KeyType.MACRO:
            subs = self._sub_entries()
            match = next((i for i, sub in enumerate(subs) if (sub.param1, sub.param2) == (function.param1, function.param2)), 0)
            self.sub_row.set_selected(match)
        if entry.type == KeyType.FIRE:
            self.fire_interval.set_value(max(function.param1, bindings.FIRE_INTERVAL_RANGE[0]))
            self.fire_times.set_value(function.param2)
        if _is_combo(entry):
            names = bindings.combo_keys(flash.shortcuts[self.key_index])
            self._set_combo([key for key in map(keycodes.by_name, names) if key is not None])
        if entry.type == KeyType.MACRO:
            name = flash.macros[self.key_index].name
            position = next((i for i, macro in enumerate(self.context.macros) if fit_macro_name(macro.name) == name), 0)
            self.macro_row.set_selected(position)
            self._preselect_cycle(function.param2)

    def _preselect_cycle(self, cycle: int) -> None:
        modes = [value for _, _, value in _CYCLE_MODES]
        if cycle in modes:
            self.cycle_row.set_selected(modes.index(cycle))
        else:
            self.cycle_row.set_selected(0)
            self.cycle_count.set_value(max(1, cycle))

    def _entry_index_for(self, function) -> int:
        for index, entry in enumerate(self.entries):
            if entry.type != function.type:
                continue
            if entry.type == KeyType.SHORTCUT:
                is_media = (function.param1, function.param2) != (0, 0)
                if is_media == entry.has_submenu:
                    return index
            elif entry.has_submenu or (entry.param1, entry.param2) == (function.param1, function.param2):
                return index
        return 0

    def _on_key_pressed(self, _controller, _keyval, keycode, _state) -> bool:
        if not self.combo_row.get_visible():
            return False
        key = keycodes.from_hardware_keycode(keycode)
        if key is None:
            return True
        if key in self.combo_keys:
            return True
        if len(self.combo_keys) >= bindings.MAX_COMBO_KEYS:
            inform(self, self.context.t("MaxComboKey", "A key combination can have a maximum of three keys"))
            return True
        self._set_combo(self.combo_keys + [key])
        return True

    def _set_combo(self, keys: list[keycodes.KeyCode]) -> None:
        self.combo_keys = keys
        self.combo_row.set_subtitle(" + ".join(key.name for key in keys) or "—")

    def _cycle_value(self) -> int:
        mode = _CYCLE_MODES[self.cycle_row.get_selected()][2]
        return mode if mode is not None else int(self.cycle_count.get_value())

    def _apply(self) -> None:
        flash = self.context.flash.clone()
        visible = self.context.device.visible_keys
        if bindings.would_remove_last_left_click(flash, self.key_index, visible):
            entry = self.selected_entry
            if (entry.type, entry.param1, entry.param2) != bindings.LEFT_CLICK.as_tuple():
                inform(self, self.context.t("ReserveLeftKey", "Must keep Left key"))
                return
        if not self._assign(flash):
            return
        self.context.flash.keys = flash.keys
        self.context.flash.shortcuts = flash.shortcuts
        self.context.flash.macros = flash.macros
        self.context.commit(refresh_pages=True)
        self.on_applied()
        self.close()

    def _assign(self, flash) -> bool:
        entry, index, t = self.selected_entry, self.key_index, self.context.t
        if entry.type == KeyType.FIRE:
            bindings.assign_fire(flash, index, int(self.fire_interval.get_value()), int(self.fire_times.get_value()))
        elif _is_combo(entry):
            if not self.combo_keys:
                inform(self, t("InsertKey", "Please enter a key"))
                return False
            bindings.assign_combo(flash, index, self.combo_keys)
        elif entry.type == KeyType.MACRO:
            if not self.context.macros:
                inform(self, t("CreateMacro", "Please first create new macro"))
                return False
            macro = self.context.macros[self.macro_row.get_selected()]
            if len(macro.actions) < 2:
                inform(self, t("SelectMacro", "Please select a macro"), t("App_MacroNeedsTwoActions", "The macro needs at least two actions."))
                return False
            bindings.assign_macro(flash, index, bindings.MacroDefinition(macro.name, macro.actions, self._cycle_value()))
        elif entry.has_submenu:
            subs = self._sub_entries()
            sub = subs[self.sub_row.get_selected()] if subs else entry
            if _is_media(entry):
                bindings.assign_media(flash, index, sub.value)
            else:
                bindings.assign_simple(flash, index, sub.type, sub.param1, sub.param2)
        else:
            bindings.assign_simple(flash, index, entry.type, entry.param1, entry.param2)
        return True
