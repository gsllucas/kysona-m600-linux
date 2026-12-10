"""Light bar settings, shown only for models whose config enables DisplayLight."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from .context import AppContext
from .widgets import SignalGuard, color_button, combo_row, rgba, scale_row, switch_row

# (brightness, speed, color) editable per light mode, as in ValueConvert.SetLEDMode.
_MODE_CONTROLS = {
    0: (False, False, False),
    1: (True, True, False),
    2: (True, True, True),
    3: (True, False, True),
    4: (True, True, False),
    5: (True, True, False),
    6: (True, False, False),
}


class LightingPage(Gtk.ScrolledWindow):
    def __init__(self, context: AppContext):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.context = context
        self.guard = SignalGuard()
        t = context.t
        page = Adw.PreferencesPage()
        self.set_child(page)
        group = Adw.PreferencesGroup(title=t("label_LightMode", "Lighting Mode"))
        self.modes = context.language.combo("customComboBox_LEDMode")
        self.mode = combo_row(t("label_LightMode", "Lighting Mode"), [text for _, text in self.modes], self._change_mode, self.guard)
        self.color_row = Adw.ActionRow(title=t("label_LEDColor", "Light Color"))
        self.color = color_button(self._change_color, self.guard)
        self.color_row.add_suffix(self.color)
        self.brightness_row, self.brightness = scale_row(t("label_LightBrightness", "Brightness"), 1, 10, self._change_brightness, self.guard)
        self.speed_row, self.speed = scale_row(t("label_LightSpeed", "Speed"), 1, 10, self._change_speed, self.guard)
        for row in (self.mode, self.color_row, self.brightness_row, self.speed_row):
            group.add(row)
        page.add(group)

        power = Adw.PreferencesGroup()
        self.off_when_moving = switch_row(t("label_MovingCloseLight", "Lights off when moving"), "", self._change_off_when_moving, self.guard)
        self.off_times = context.language.combo("customComboBox_PowerSaveTime")
        self.off_time = combo_row(
            t("label_PowerSaveTime", "Time until lights off after not moving"), [text for _, text in self.off_times], self._change_off_time, self.guard
        )
        power.add(self.off_when_moving)
        power.add(self.off_time)
        page.add(power)
        context.on_flash_changed(self.refresh)
        context.on_status_changed(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.set_sensitive(self.context.ready)
        flash = self.context.flash
        if flash is None:
            return
        bar = flash.led_bar
        mode = bar.mode if bar.enabled else 0
        with self.guard():
            values = [value for value, _ in self.modes]
            self.mode.set_selected(values.index(mode) if mode in values else 0)
            self.color.set_rgba(rgba(bar.color))
            self.brightness.set_value(bar.brightness + 1)
            self.speed.set_value(bar.speed + 1)
            self.off_when_moving.set_active(flash.config.led_off_when_moving)
            times = [value for value, _ in self.off_times]
            self.off_time.set_selected(times.index(flash.config.led_off_time) if flash.config.led_off_time in times else 0)
        self._update_controls(mode)

    def _update_controls(self, mode: int) -> None:
        brightness, speed, color = _MODE_CONTROLS.get(mode, (True, True, True))
        self.brightness_row.set_sensitive(brightness)
        self.speed_row.set_sensitive(speed)
        self.color_row.set_visible(color)

    def _edit(self) -> bool:
        return self.context.flash is not None

    def _change_mode(self, selected: int) -> None:
        if not self._edit() or selected >= len(self.modes):
            return
        value = self.modes[selected][0]
        bar = self.context.flash.led_bar
        bar.enabled = int(value > 0)
        if value > 0:
            bar.mode = value
        self._update_controls(value)
        self.context.commit()

    def _change_color(self, color: tuple[int, int, int]) -> None:
        if self._edit():
            self.context.flash.led_bar.color = color
            self.context.commit()

    def _change_brightness(self, level: int) -> None:
        if self._edit():
            self.context.flash.led_bar.brightness = level - 1
            self.context.commit()

    def _change_speed(self, level: int) -> None:
        if self._edit():
            self.context.flash.led_bar.speed = level - 1
            self.context.commit()

    def _change_off_when_moving(self, active: bool) -> None:
        if self._edit():
            self.context.flash.config.led_off_when_moving = active
            self.context.commit()

    def _change_off_time(self, selected: int) -> None:
        if self._edit() and selected < len(self.off_times):
            self.context.flash.config.led_off_time = self.off_times[selected][0]
            self.context.commit()
