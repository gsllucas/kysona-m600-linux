"""Small builders for the Adwaita rows used across pages."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager

from gi.repository import Adw, Gdk, Gtk


_dialog_labels = {"cancel": "Cancel", "ok": "OK"}


def set_dialog_labels(cancel: str, ok: str) -> None:
    _dialog_labels.update(cancel=cancel, ok=ok)


def cancel_label() -> str:
    return _dialog_labels["cancel"]


def ok_label() -> str:
    return _dialog_labels["ok"]


class SignalGuard:
    """Suppresses change handlers while a page is being filled from the device state."""

    def __init__(self) -> None:
        self.active = False

    @contextmanager
    def __call__(self):
        previous, self.active = self.active, True
        try:
            yield
        finally:
            self.active = previous


def combo_row(title: str, items: list[str], on_selected: Callable[[int], None], guard: SignalGuard) -> Adw.ComboRow:
    row = Adw.ComboRow(title=title, model=Gtk.StringList.new(items))
    row.connect("notify::selected", lambda widget, _param: None if guard.active else on_selected(widget.get_selected()))
    return row


def set_combo_items(row: Adw.ComboRow, items: list[str]) -> None:
    model = row.get_model()
    current = [model.get_string(index) for index in range(model.get_n_items())] if model is not None else []
    if current != items:
        row.set_model(Gtk.StringList.new(items))


def switch_row(title: str, subtitle: str, on_toggled: Callable[[bool], None], guard: SignalGuard) -> Adw.SwitchRow:
    row = Adw.SwitchRow(title=title, subtitle=subtitle)
    row.connect("notify::active", lambda widget, _param: None if guard.active else on_toggled(widget.get_active()))
    return row


def scale_row(
    title: str, minimum: int, maximum: int, on_changed: Callable[[int], None], guard: SignalGuard
) -> tuple[Adw.ActionRow, Gtk.Scale]:
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum, 1)
    scale.set_hexpand(True)
    scale.set_size_request(220, -1)
    scale.set_draw_value(True)
    scale.set_digits(0)
    scale.set_valign(Gtk.Align.CENTER)
    scale.connect("value-changed", lambda widget: None if guard.active else on_changed(int(widget.get_value())))
    row = Adw.ActionRow(title=title)
    row.add_suffix(scale)
    return row, scale


def rgba(color: tuple[int, int, int]) -> Gdk.RGBA:
    value = Gdk.RGBA()
    value.red, value.green, value.blue, value.alpha = color[0] / 255, color[1] / 255, color[2] / 255, 1.0
    return value


def rgb(value: Gdk.RGBA) -> tuple[int, int, int]:
    return (round(value.red * 255), round(value.green * 255), round(value.blue * 255))


def color_button(on_changed: Callable[[tuple[int, int, int]], None], guard: SignalGuard) -> Gtk.ColorDialogButton:
    button = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False))
    button.set_valign(Gtk.Align.CENTER)
    button.connect("notify::rgba", lambda widget, _param: None if guard.active else on_changed(rgb(widget.get_rgba())))
    return button


def confirm(parent: Gtk.Widget, heading: str, body: str, on_confirmed: Callable[[], None], confirm_label: str | None = None) -> None:
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", cancel_label())
    dialog.add_response("confirm", confirm_label or ok_label())
    dialog.set_response_appearance("confirm", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.connect("response", lambda _dialog, response: on_confirmed() if response == "confirm" else None)
    dialog.present(parent)


def inform(parent: Gtk.Widget, heading: str, body: str = "") -> None:
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("ok", ok_label())
    dialog.present(parent)
