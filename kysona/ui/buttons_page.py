"""Mouse picture with numbered buttons, their functions and debounce time."""

from __future__ import annotations

from gi.repository import Adw, Gdk, GLib, Gtk

from .. import bindings, resources
from .binding_dialog import BindingDialog
from .context import AppContext
from .widgets import SignalGuard, combo_row

IMAGE_WIDTH = 432
IMAGE_HEIGHT = 356
SIDE_KEY_INDICES = (14, 15)


def visible_key_indices(context: AppContext) -> list[int]:
    device = context.device
    indices = list(range(device.visible_keys))
    if device.side_keys_visible:
        indices += list(SIDE_KEY_INDICES)
    return indices


class ButtonsPage(Gtk.Box):
    def __init__(self, context: AppContext):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.context = context
        self.guard = SignalGuard()
        self.fixed = Gtk.Fixed(margin_start=24, margin_top=24, valign=Gtk.Align.START)
        self.picture = Gtk.Picture(can_shrink=False)
        self.picture.set_size_request(IMAGE_WIDTH, IMAGE_HEIGHT)
        self.fixed.put(self.picture, 0, 0)
        self.append(self.fixed)

        scroller = Gtk.ScrolledWindow(hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        page = Adw.PreferencesPage()
        scroller.set_child(page)
        self.append(scroller)
        self.keys_group = Adw.PreferencesGroup(title=context.t("label_KeyList", "Keys List"))
        page.add(self.keys_group)
        debounce_group = Adw.PreferencesGroup()
        self.debounce_values = context.language.debounce_times
        self.debounce = combo_row(
            context.t("label_KeyDebounce", "Debounce Time"), [text for _, text in self.debounce_values], self._change_debounce, self.guard
        )
        self.debounce.set_subtitle(context.t("DebounceTips", ""))
        debounce_group.add(self.debounce)
        page.add(debounce_group)

        self.key_rows: dict[int, Adw.ActionRow] = {}
        self.hotspots: list[Gtk.Button] = []
        self._layout_device = None
        context.on_flash_changed(self.refresh)
        context.on_status_changed(self.refresh)
        context.on_macros_changed(self.refresh)
        self.refresh()

    def _rebuild_layout(self) -> None:
        device = self.context.device
        self._layout_device = device.model_id
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(resources.read_bytes(f"images/dev{device.image_index}.png")))
        self.picture.set_paintable(texture)
        for hotspot in self.hotspots:
            self.fixed.remove(hotspot)
        self.hotspots.clear()
        for row in self.key_rows.values():
            self.keys_group.remove(row)
        self.key_rows.clear()
        for index in visible_key_indices(self.context):
            layout = device.key_layout[index]
            hotspot = Gtk.Button(label=str(index + 1), css_classes=["circular", "suggested-action"])
            hotspot.set_size_request(30, 30)
            hotspot.connect("clicked", lambda _button, key=index: self._edit_key(key))
            self.fixed.put(hotspot, layout.x, layout.y)
            self.hotspots.append(hotspot)
            row = Adw.ActionRow(title=f"{index + 1}", activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _row, key=index: self._edit_key(key))
            self.keys_group.add(row)
            self.key_rows[index] = row

    def refresh(self) -> None:
        if self._layout_device != self.context.device.model_id:
            self._rebuild_layout()
        self.set_sensitive(self.context.ready)
        flash = self.context.flash
        if flash is None:
            return
        for index, row in self.key_rows.items():
            row.set_subtitle(bindings.describe_binding(flash, index, self.context.language, self.context.device.sensor))
        with self.guard():
            values = [value for value, _ in self.debounce_values]
            current = flash.config.debounce_ms
            self.debounce.set_selected(values.index(current) if current in values else 0)

    def _edit_key(self, index: int) -> None:
        if self.context.ready:
            BindingDialog(self.context, index, self.refresh).present(self)

    def _change_debounce(self, selected: int) -> None:
        if self.context.flash is not None and selected < len(self.debounce_values):
            self.context.flash.config.debounce_ms = self.debounce_values[selected][0]
            self.context.commit()
