"""Macro library: recording, editing, cycle mode, import/export."""

from __future__ import annotations

import time
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from .. import bindings, keycodes, storage
from ..bindings import MacroDefinition
from ..flashmap import MAX_MACRO_ACTIONS, MAX_MACRO_DELAY_MS, MAX_MACRO_NAME, Action, ActionType, KeyState, KeyType, fit_macro_name
from .context import AppContext
from .widgets import cancel_label, confirm, inform, ok_label

DEFAULT_DELAY_MS = 50
MIN_DEFAULT_DELAY_MS = 10
_STATE_SYMBOL = {KeyState.DOWN: "↓", KeyState.UP: "↑", KeyState.NONE: "•"}
_CYCLE_CHOICES = (
    ("label_CycleTimes", "Times of cycles", None),
    ("label_UntilThisKeyPressed", "Cycle Until This Key Pressed", bindings.CYCLE_UNTIL_THIS_KEY_PRESSED),
    ("label_UntilKeyPressed", "Cycle Until Key Pressed", bindings.CYCLE_UNTIL_ANY_KEY_PRESSED),
    ("label_UntilKeyReleased", "Cycle Until Key Released", bindings.CYCLE_UNTIL_RELEASED),
)


class _NameDialog(Adw.AlertDialog):
    def __init__(self, heading: str, initial: str, on_accept):
        super().__init__(heading=heading)
        self.entry = Gtk.Entry(text=initial, max_length=MAX_MACRO_NAME, activates_default=True)
        self.set_extra_child(self.entry)
        self.add_response("cancel", cancel_label())
        self.add_response("ok", ok_label())
        self.set_default_response("ok")
        self.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        self.connect("response", lambda _dialog, response: on_accept(self.entry.get_text().strip()) if response == "ok" else None)


class MacrosPage(Gtk.Paned):
    def __init__(self, context: AppContext):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, position=280, shrink_start_child=False)
        self.context = context
        self.selected: int | None = None
        self._reloading = False
        self.draft: list[Action] = []
        self.recording = False
        self._last_event_time: float | None = None
        self._key_capture: Gtk.EventControllerKey | None = None
        self.set_start_child(self._build_library())
        self.set_end_child(self._build_editor())
        context.on_macros_changed(self._reload_library)
        self._reload_library()

    def _build_library(self) -> Gtk.Widget:
        t = self.context.t
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=12, margin_end=6, margin_top=12, margin_bottom=12)
        box.append(Gtk.Label(label=t("label_MacroList", "Macros List"), xalign=0, css_classes=["heading"]))
        self.library = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.SINGLE)
        self.library.connect("row-selected", lambda _box, row: None if self._reloading else self._select(row.get_index() if row else None))
        scroller = Gtk.ScrolledWindow(vexpand=True, child=self.library)
        box.append(scroller)
        actions = Gtk.Box(spacing=6, homogeneous=True)
        for label_key, fallback, handler in (
            ("customButton_NewMacro", "New Macro", self._new_macro),
            ("ToolStripMenuItem_Rename", "Rename", self._rename_macro),
            ("customButton_DeleteMacro", "Delete", self._delete_macro),
        ):
            button = Gtk.Button(label=t(label_key, fallback))
            button.connect("clicked", lambda _button, action=handler: action())
            actions.append(button)
        box.append(actions)
        transfer = Gtk.Box(spacing=6, homogeneous=True)
        for label_key, fallback, handler in (
            ("ToolStripMenuItem_ImportMacro", "Import", self._import_macro),
            ("ToolStripMenuItem_ExportMacro", "Export", self._export_macro),
        ):
            button = Gtk.Button(label=t(label_key, fallback))
            button.connect("clicked", lambda _button, action=handler: action())
            transfer.append(button)
        box.append(transfer)
        return box

    def _build_editor(self) -> Gtk.Widget:
        t = self.context.t
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=6, margin_end=12, margin_top=12, margin_bottom=12)
        toolbar = Gtk.Box(spacing=6)
        self.record_button = Gtk.ToggleButton(label=t("customRecordMacro1_start", "Start Recording"))
        self.record_button.connect("toggled", lambda button: self._set_recording(button.get_active()))
        toolbar.append(self.record_button)
        self.auto_delay = Gtk.CheckButton(label=t("label_AutoDelay", "Automatic Insertion Delay"), active=True)
        toolbar.append(self.auto_delay)
        toolbar.append(Gtk.Label(label=t("label_DefaultDelay", "Default Time Delay")))
        self.default_delay = Gtk.SpinButton.new_with_range(MIN_DEFAULT_DELAY_MS, MAX_MACRO_DELAY_MS, 1)
        self.default_delay.set_value(DEFAULT_DELAY_MS)
        toolbar.append(self.default_delay)
        box.append(toolbar)

        self.actions_list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.SINGLE)
        self.actions_list.set_placeholder(Gtk.Label(label=t("label_KeyList", "Keys List"), css_classes=["dim-label"], margin_top=24, margin_bottom=24))
        recorder = Gtk.GestureClick(button=0)
        recorder.connect("pressed", lambda gesture, *_args: self._record_mouse(gesture.get_current_button(), KeyState.DOWN))
        recorder.connect("released", lambda gesture, *_args: self._record_mouse(gesture.get_current_button(), KeyState.UP))
        self.record_area = Gtk.ScrolledWindow(vexpand=True, child=self.actions_list)
        self.record_area.add_controller(recorder)
        box.append(self.record_area)

        edit = Gtk.Box(spacing=6)
        insert_values = self.context.language.combo("customComboBox_InsertEvent")
        self.insert_values = [value for value, _ in insert_values]
        self.insert_choice = Gtk.DropDown.new_from_strings([text for _, text in insert_values])
        edit.append(Gtk.Label(label=t("label_InsertEvent", "Insert Action")))
        edit.append(self.insert_choice)
        insert = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=t("label_InsertEvent", "Insert Action"))
        insert.connect("clicked", lambda _button: self._insert_action())
        edit.append(insert)
        for icon, tip, handler in (
            ("go-up-symbolic", t("MoveUp", "Move Up"), lambda: self._move(-1)),
            ("go-down-symbolic", t("MoveDown", "Move Down"), lambda: self._move(1)),
            ("document-edit-symbolic", t("customButton_ModifyButton", "Modify"), self._modify_action),
            ("user-trash-symbolic", t("customButton_DeleteButton", "Delete"), self._delete_action),
        ):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip)
            button.connect("clicked", lambda _button, action=handler: action())
            edit.append(button)
        box.append(edit)

        cycle = Gtk.Box(spacing=6)
        self.cycle_choice = Gtk.DropDown.new_from_strings([t(key, fallback) for key, fallback, _ in _CYCLE_CHOICES])
        self.cycle_choice.connect("notify::selected", lambda *_args: self.cycle_count.set_sensitive(self.cycle_choice.get_selected() == 0))
        self.cycle_count = Gtk.SpinButton.new_with_range(1, bindings.MAX_CYCLE_COUNT, 1)
        cycle.append(self.cycle_choice)
        cycle.append(self.cycle_count)
        spacer = Gtk.Box(hexpand=True)
        cycle.append(spacer)
        self.save_button = Gtk.Button(label=t("customButton_Save", "Save"), css_classes=["suggested-action"])
        self.save_button.connect("clicked", lambda _button: self._save())
        cycle.append(self.save_button)
        box.append(cycle)
        self.editor = box
        self.editor.set_sensitive(False)
        return box

    def _reload_library(self) -> None:
        selected = self.selected
        self._reloading = True
        self.library.remove_all()
        for macro in self.context.macros:
            self.library.append(Adw.ActionRow(title=macro.name, subtitle=f"{len(macro.actions)} / {MAX_MACRO_ACTIONS}"))
        if selected is not None and selected < len(self.context.macros):
            self.library.select_row(self.library.get_row_at_index(selected))
        self._reloading = False

    def _select(self, index: int | None) -> None:
        if self.recording:
            self.record_button.set_active(False)
        self.selected = index
        self.editor.set_sensitive(index is not None)
        if index is None:
            self.draft = []
        else:
            macro = self.context.macros[index]
            self.draft = [Action(a.state, a.type, a.value, a.delay_ms) for a in macro.actions]
            self._show_cycle(macro.cycle)
        self._render_actions()

    def _show_cycle(self, cycle: int) -> None:
        values = [value for _, _, value in _CYCLE_CHOICES]
        if cycle in values:
            self.cycle_choice.set_selected(values.index(cycle))
        else:
            self.cycle_choice.set_selected(0)
            self.cycle_count.set_value(max(1, cycle))

    def _cycle_value(self) -> int:
        value = _CYCLE_CHOICES[self.cycle_choice.get_selected()][2]
        return value if value is not None else int(self.cycle_count.get_value())

    def _render_actions(self, select: int | None = None) -> None:
        self.actions_list.remove_all()
        for action in self.draft:
            label = f"{_STATE_SYMBOL.get(action.state, '•')} {keycodes.describe(action.type, action.value)}"
            row = Adw.ActionRow(title=label, subtitle=f"{action.delay_ms} ms")
            self.actions_list.append(row)
        if select is not None and 0 <= select < len(self.draft):
            self.actions_list.select_row(self.actions_list.get_row_at_index(select))

    def _selected_action(self) -> int | None:
        row = self.actions_list.get_selected_row()
        return row.get_index() if row else None

    def _unique_name(self, name: str, ignore: int | None = None) -> bool:
        return all(macro.name != name for index, macro in enumerate(self.context.macros) if index != ignore)

    def _free_name(self, name: str) -> str:
        base, candidate, counter = fit_macro_name(name), fit_macro_name(name), 1
        while not self._unique_name(candidate):
            suffix = f"_{counter}"
            candidate = fit_macro_name(base, MAX_MACRO_NAME - len(suffix)) + suffix
            counter += 1
        return candidate

    def _new_macro(self) -> None:
        def accept(name: str) -> None:
            name = fit_macro_name(name)
            if not name:
                inform(self, self.context.t("EditMacroName", "Please enter the macro name"))
            elif not self._unique_name(name):
                inform(self, self.context.t("SameMacro", "This macro name is already used"))
            else:
                self.context.macros.append(MacroDefinition(name=name, actions=[], cycle=1))
                self.selected = len(self.context.macros) - 1
                self.context.save_macros()
                self._select(self.selected)

        default = f"{self.context.t('Macro', 'Macro')} {len(self.context.macros) + 1}"
        _NameDialog(self.context.t("EditMacroName", "Please enter the macro name"), default, accept).present(self)

    def _rename_macro(self) -> None:
        if self.selected is None:
            return
        index = self.selected

        def accept(name: str) -> None:
            name = fit_macro_name(name)
            if name and self._unique_name(name, ignore=index):
                old_name = self.context.macros[index].name
                self.context.macros[index].name = name
                self._update_assigned_keys(old_name, self.context.macros[index])
                self.context.save_macros()

        _NameDialog(self.context.t("EditMacroName", "Please enter the macro name"), self.context.macros[index].name, accept).present(self)

    def _delete_macro(self) -> None:
        if self.selected is None:
            return
        index = self.selected

        def remove() -> None:
            del self.context.macros[index]
            self.selected = None
            self.context.save_macros()
            self._select(None)

        confirm(self, self.context.t("Delete", "Are you sure you want to delete?"), self.context.macros[index].name, remove)

    def _import_macro(self) -> None:
        dialog = Gtk.FileDialog(title=self.context.t("ToolStripMenuItem_ImportMacro", "Import"))
        dialog.open(self.get_root(), None, self._finish_import)

    def _finish_import(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            path = Path(dialog.open_finish(result).get_path())
            macro = storage.import_macro(path)
        except Exception:
            inform(self, self.context.t("ErrorMacroFile", "Import File Is Error"))
            return
        macro.name = self._free_name(macro.name)
        self.context.macros.append(macro)
        self.context.save_macros()

    def _export_macro(self) -> None:
        if self.selected is None:
            return
        macro = self.context.macros[self.selected]
        dialog = Gtk.FileDialog(title=self.context.t("ToolStripMenuItem_ExportMacro", "Export"), initial_name=f"{macro.name}.json")
        dialog.save(self.get_root(), None, lambda d, result: self._finish_export(d, result, macro))

    def _finish_export(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, macro: MacroDefinition) -> None:
        try:
            storage.export_macro(Path(dialog.save_finish(result).get_path()), macro)
        except GLib.Error:
            return
        except (OSError, TypeError) as error:
            inform(self, self.context.t("App_ExportMacroFailed", "Could not export the macro"), str(error))

    def _set_recording(self, active: bool) -> None:
        t = self.context.t
        self.recording = active
        self._last_event_time = None
        self.record_button.set_label(t("customRecordMacro1_stop", "Stop Recording") if active else t("customRecordMacro1_start", "Start Recording"))
        window = self.get_root()
        if active and isinstance(window, Gtk.Window):
            self._key_capture = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
            self._key_capture.connect("key-pressed", lambda _c, _v, code, _s: self._record_key(code, KeyState.DOWN))
            self._key_capture.connect("key-released", lambda _c, _v, code, _s: self._record_key(code, KeyState.UP))
            window.add_controller(self._key_capture)
        elif self._key_capture is not None and isinstance(window, Gtk.Window):
            window.remove_controller(self._key_capture)
            self._key_capture = None

    def _elapsed_delay(self) -> int:
        now = time.monotonic()
        previous, self._last_event_time = self._last_event_time, now
        if not self.auto_delay.get_active() or previous is None:
            return int(self.default_delay.get_value())
        return max(1, min(MAX_MACRO_DELAY_MS, int((now - previous) * 1000)))

    def _append_recorded(self, action: Action) -> None:
        if len(self.draft) >= MAX_MACRO_ACTIONS:
            self.record_button.set_active(False)
            inform(self, self.context.t("MaxMacroKey", "Macro Key reached the Max limit"))
            return
        delay = self._elapsed_delay()
        if self.draft:
            self.draft[-1].delay_ms = delay
        action.delay_ms = int(self.default_delay.get_value())
        self.draft.append(action)
        self._render_actions(select=len(self.draft) - 1)

    def _record_key(self, hardware_keycode: int, state: int) -> bool:
        if not self.recording:
            return False
        key = keycodes.from_hardware_keycode(hardware_keycode)
        if key is not None:
            if state == KeyState.DOWN and self.draft and self.draft[-1].state == KeyState.DOWN and self.draft[-1].value == key.value:
                return True
            self._append_recorded(Action(state, key.type, key.value))
        return True

    def _record_mouse(self, button: int, state: int) -> None:
        if not self.recording:
            return
        mask = keycodes.mouse_mask_from_gdk_button(button)
        if mask is not None:
            self._append_recorded(Action(state, ActionType.MOUSE, (mask, 0)))

    def _insert_position(self) -> int:
        selected = self._selected_action()
        return len(self.draft) if selected is None else selected + 1

    def _insert_action(self) -> None:
        choice = self.insert_values[self.insert_choice.get_selected()]
        kind = choice >> 16
        if kind == 0xFF:
            self._modify_delay()
            return
        if kind == ActionType.MOUSE:
            self._insert_actions([Action(KeyState.DOWN, ActionType.MOUSE, ((choice >> 8) & 0xFF, 0)), Action(KeyState.UP, ActionType.MOUSE, ((choice >> 8) & 0xFF, 0))])
            return
        state = KeyState.DOWN if kind == 0x40 else KeyState.UP
        self._ask_key(lambda key: self._insert_actions([Action(state, key.type, key.value)]))

    def _insert_actions(self, actions: list[Action]) -> None:
        if len(self.draft) + len(actions) > MAX_MACRO_ACTIONS:
            inform(self, self.context.t("MaxMacroKey", "Macro Key reached the Max limit"))
            return
        position = self._insert_position()
        for offset, action in enumerate(actions):
            action.delay_ms = int(self.default_delay.get_value())
            self.draft.insert(position + offset, action)
        self._render_actions(select=position + len(actions) - 1)

    def _ask_key(self, on_key) -> None:
        dialog = Adw.AlertDialog(heading=self.context.t("InsertKey", "Please enter a key"), body="…")
        dialog.add_response("cancel", cancel_label())
        capture = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)

        def pressed(_controller, _keyval, keycode, _state) -> bool:
            key = keycodes.from_hardware_keycode(keycode)
            if key is not None:
                dialog.close()
                on_key(key)
            return True

        capture.connect("key-pressed", pressed)
        dialog.add_controller(capture)
        dialog.present(self)

    def _modify_action(self) -> None:
        index = self._selected_action()
        if index is None:
            return
        action = self.draft[index]
        if action.type in (ActionType.KEYBOARD, ActionType.MODIFIER, ActionType.MEDIA):
            def replace(key: keycodes.KeyCode) -> None:
                self.draft[index] = Action(action.state, key.type, key.value, action.delay_ms)
                self._render_actions(select=index)

            self._ask_key(replace)
        elif action.type == ActionType.MOVE_XY:
            self._ask_move(index)
        else:
            self._modify_delay()

    def _ask_move(self, index: int) -> None:
        action = self.draft[index]
        dialog = Adw.AlertDialog(heading="X / Y")
        box = Gtk.Box(spacing=6)
        spins = []
        for byte in action.value:
            spin = Gtk.SpinButton.new_with_range(-128, 127, 1)
            spin.set_value(byte - 0x100 if byte >= 0x80 else byte)
            spins.append(spin)
            box.append(spin)
        dialog.set_extra_child(box)
        dialog.add_response("cancel", cancel_label())
        dialog.add_response("ok", ok_label())

        def respond(_dialog, response) -> None:
            if response == "ok":
                x, y = (int(spin.get_value()) & 0xFF for spin in spins)
                self.draft[index] = Action(action.state, action.type, (x, y), action.delay_ms)
                self._render_actions(select=index)

        dialog.connect("response", respond)
        dialog.present(self)

    def _modify_delay(self) -> None:
        index = self._selected_action()
        if index is None:
            return
        dialog = Adw.AlertDialog(heading=self.context.t("InsertDelay", "Please enter delay time (ms)"))
        spin = Gtk.SpinButton.new_with_range(0, MAX_MACRO_DELAY_MS, 1)
        spin.set_value(self.draft[index].delay_ms)
        dialog.set_extra_child(spin)
        dialog.add_response("cancel", cancel_label())
        dialog.add_response("ok", ok_label())

        def respond(_dialog, response) -> None:
            if response == "ok":
                self.draft[index].delay_ms = int(spin.get_value())
                self._render_actions(select=index)

        dialog.connect("response", respond)
        dialog.present(self)

    def _move(self, direction: int) -> None:
        index = self._selected_action()
        if index is None or not 0 <= index + direction < len(self.draft):
            return
        self.draft[index], self.draft[index + direction] = self.draft[index + direction], self.draft[index]
        self._render_actions(select=index + direction)

    def _delete_action(self) -> None:
        index = self._selected_action()
        if index is not None:
            del self.draft[index]
            self._render_actions(select=min(index, len(self.draft) - 1))

    def _save(self) -> None:
        if self.recording:
            inform(self, self.context.t("StopMacro", "Please first stop recording macro"))
            return
        if self.selected is None:
            inform(self, self.context.t("SelectMacro", "Please select a macro"))
            return
        macro = self.context.macros[self.selected]
        macro.actions = [Action(a.state, a.type, a.value, a.delay_ms) for a in self.draft]
        macro.cycle = self._cycle_value()
        self._update_assigned_keys(macro.name, macro)
        self.context.save_macros()
        self.context.toast(self.context.t("customButton_Save", "Save") + " ✓")

    def _update_assigned_keys(self, stored_name: str, macro: MacroDefinition) -> None:
        flash = self.context.flash
        if flash is None:
            return
        changed = False
        for index, key in enumerate(flash.keys):
            if key.type == KeyType.MACRO and flash.macros[index].name == fit_macro_name(stored_name) and len(macro.actions) >= 2:
                bindings.assign_macro(flash, index, macro)
                changed = True
        if changed:
            self.context.commit(refresh_pages=True)
