"""DPI stages, polling rate, sensor options and DPI indicator light."""

from __future__ import annotations

from gi.repository import Adw, Gtk

from .. import dpi
from ..devices import REPORT_RATE_VALUES, report_rate_options
from ..flashmap import DPI_STAGE_COUNT
from .context import AppContext
from .widgets import SignalGuard, color_button, combo_row, rgba, scale_row, set_combo_items, switch_row

CORDED_MODE = 10
HIGH_SPEED_RATE_VALUES = (16, 32, 64)

_BRIGHTNESS_BY_LEVEL = {1: 16, 2: 30, 3: 60, 4: 90, 5: 128, 6: 150, 7: 180, 8: 210, 9: 230, 10: 255}


def brightness_from_level(level: int) -> int:
    return _BRIGHTNESS_BY_LEVEL.get(level, 128)


def level_from_brightness(value: int) -> int:
    if value % 30 == 0:
        return value // 30 + 1
    return {16: 1, 128: 5, 230: 9, 255: 10}.get(value, 5)


class _StageRow:
    def __init__(self, page: PerformancePage, index: int, group: Gtk.CheckButton | None):
        self.index = index
        self.row = Adw.ActionRow(title=f"DPI {index + 1}")
        self.selector = Gtk.CheckButton()
        if group is not None:
            self.selector.set_group(group)
        self.selector.connect("toggled", lambda button: page.select_stage(index) if button.get_active() else None)
        self.row.add_prefix(self.selector)
        self.row.set_activatable_widget(self.selector)
        spec = page.context.device.sensor
        adjustment = Gtk.Adjustment(lower=spec.minimum, upper=spec.maximum, step_increment=spec.ranges[0].step, page_increment=500)
        self.spin = Gtk.SpinButton(adjustment=adjustment, numeric=True, valign=Gtk.Align.CENTER)
        self.spin.connect("value-changed", lambda widget: page.change_stage_dpi(index, int(widget.get_value())))
        self.color = color_button(lambda color: page.change_stage_color(index, color), page.guard)
        self.row.add_suffix(self.spin)
        self.row.add_suffix(self.color)


class PerformancePage(Gtk.ScrolledWindow):
    def __init__(self, context: AppContext):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.context = context
        self.guard = SignalGuard()
        page = Adw.PreferencesPage()
        self.set_child(page)
        page.add(self._build_dpi_group())
        page.add(self._build_report_group())
        page.add(self._build_sensor_group())
        page.add(self._build_light_group())
        context.on_flash_changed(self.refresh)
        context.on_status_changed(self.refresh)
        self.refresh()

    def _build_dpi_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup(title=t("label_DPISetting", "DPI Setting"))
        self.stage_count = Adw.SpinRow.new_with_range(1, self.context.device.max_stages, 1)
        self.stage_count.set_title(t("label_DPIGrade", "DPI Stages"))
        self.stage_count.connect("notify::value", lambda row, _param: self.change_stage_count(int(row.get_value())))
        group.add(self.stage_count)
        self.stages: list[_StageRow] = []
        first: Gtk.CheckButton | None = None
        for index in range(DPI_STAGE_COUNT):
            stage = _StageRow(self, index, first)
            first = first or stage.selector
            self.stages.append(stage)
            group.add(stage.row)
        return group

    def _build_report_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=self.context.t("label_Report", "Report Rate"))
        self.rates: list[int] = []
        self.report_rate = combo_row(self.context.t("label_Report", "Report Rate"), [], self.change_report_rate, self.guard)
        group.add(self.report_rate)
        return group

    def _combo_values(self, name: str) -> list[tuple[int, str]]:
        return self.context.language.combo(name)

    def _build_sensor_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup(title=t("label_SensorSetting", "Sensor Setting"))
        self.lod_values = self._combo_values("customComboBox_LOD")
        self.lod = combo_row(t("label_LOD", "LOD"), [text for _, text in self.lod_values], self.change_lod, self.guard)
        self.lod.set_subtitle(t("LODDes", ""))
        self.mode_values = self._combo_values("customComboBox_ModeSelect")
        self.mode = combo_row(t("label_ModeSelect", "Mode Select"), [], self.change_mode, self.guard)
        self.mode.set_subtitle(t("ModeSelectDes", ""))
        self.motion_sync = switch_row(t("label_MotionSync", "Motion sync"), "", self.change_motion_sync, self.guard)
        self.angle_snapping = switch_row(t("label_FixLine", "Angle snapping"), "", self.change_angle_snapping, self.guard)
        self.ripple = switch_row(t("label_Ripple", "Ripple control"), "", self.change_ripple, self.guard)
        self.peak = switch_row(t("label_FullPerformance", "Peak Performance"), t("FullPerformanceDes", ""), self.change_peak, self.guard)
        self.peak_values = self._combo_values("customComboBox_FullPerformance")
        self.peak_time = combo_row(
            t("label_FullPerformance", "Peak Performance"), [text for _, text in self.peak_values], self.change_peak_time, self.guard
        )
        for row in (self.lod, self.mode, self.motion_sync, self.angle_snapping, self.ripple, self.peak, self.peak_time):
            group.add(row)
        return group

    def _build_light_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup(title=t("label_DPIEffect", "DPI Light Effects"))
        effects = [text for _, text in self._combo_values("customComboBox_DPIEffect")]
        self.effect = combo_row(t("label_DPIEffect", "DPI Light Effects"), effects, self.change_effect, self.guard)
        self.brightness_row, self.brightness = scale_row(t("label_DPIBrightness", "Brightness"), 1, 10, self.change_brightness, self.guard)
        self.speed_row, self.speed = scale_row(t("label_DPISpeed", "Speed"), 1, 5, self.change_speed, self.guard)
        for row in (self.effect, self.brightness_row, self.speed_row):
            group.add(row)
        return group

    def refresh(self) -> None:
        context = self.context
        self.set_sensitive(context.ready)
        if context.flash is None:
            return
        with self.guard():
            self._refresh_dpi()
            self._refresh_report_rate()
            self._refresh_sensor()
            self._refresh_light()

    def _refresh_dpi(self) -> None:
        flash, spec = self.context.flash, self.context.device.sensor
        count = max(1, min(self.context.device.max_stages, flash.config.stage_count))
        self.stage_count.set_value(count)
        for stage in self.stages:
            visible = stage.index < count
            stage.row.set_visible(visible)
            data = flash.dpi_stages[stage.index]
            stage.spin.set_value(dpi.decode(spec, data.raw, data.extension) or spec.minimum)
            stage.color.set_rgba(rgba(data.color))
            stage.selector.set_active(stage.index == flash.config.current_stage)

    def _refresh_report_rate(self) -> None:
        status = self.context.status
        self.rates = report_rate_options(self.context.device, status.receiver_type)
        set_combo_items(self.report_rate, [f"{rate} Hz" for rate in self.rates])
        current = self.context.flash.config.report_rate
        values = [REPORT_RATE_VALUES[rate] for rate in self.rates]
        self.report_rate.set_selected(values.index(current) if current in values else values.index(1))

    def _corded_mode(self) -> bool:
        return self.context.status.wired or self.context.flash.config.report_rate in HIGH_SPEED_RATE_VALUES

    def _visible_modes(self) -> list[tuple[int, str]]:
        if self._corded_mode():
            return self.mode_values
        return [(value, text) for value, text in self.mode_values if value != CORDED_MODE]

    def _refresh_sensor(self) -> None:
        config, spec = self.context.flash.config, self.context.device.sensor
        self.lod.set_sensitive(spec.supports("LOD_CAL"))
        self.lod.set_selected(self._index_of(self.lod_values, config.lift_off_distance))
        modes = self._visible_modes()
        set_combo_items(self.mode, [text for _, text in modes])
        corded = self._corded_mode()
        self.mode.set_selected(len(modes) - 1 if corded else self._index_of(modes, config.sensor_mode))
        self.mode.set_sensitive(not corded and spec.supports("SENSOR_MODE_SEL"))
        self.motion_sync.set_visible(spec.supports("MOTION_SYNC"))
        self.motion_sync.set_active(config.motion_sync)
        self.angle_snapping.set_visible(spec.supports("FIXLINE"))
        self.angle_snapping.set_active(config.angle_snapping)
        self.ripple.set_visible(spec.supports("RIPPLE"))
        self.ripple.set_active(config.ripple_control)
        self.peak.set_active(config.peak_performance)
        self.peak_time.set_sensitive(config.peak_performance)
        self.peak_time.set_selected(self._index_of(self.peak_values, config.peak_performance_time))

    def _refresh_light(self) -> None:
        led = self.context.flash.dpi_led
        effect = led.mode if led.enabled else 0
        self.effect.set_selected(min(effect, 2))
        self.brightness.set_value(level_from_brightness(led.brightness))
        self.speed.set_value(led.speed)
        self._update_light_sensitivity(effect)

    def _update_light_sensitivity(self, effect: int) -> None:
        self.brightness_row.set_sensitive(effect == 1)
        self.speed_row.set_sensitive(effect == 2)

    @staticmethod
    def _index_of(options: list[tuple[int, str]], value: int) -> int:
        return next((index for index, (option, _) in enumerate(options) if option == value), 0)

    def _edit(self) -> bool:
        return not self.guard.active and self.context.flash is not None

    def change_stage_count(self, count: int) -> None:
        if not self._edit():
            return
        config = self.context.flash.config
        config.stage_count = count
        config.current_stage = min(config.current_stage, count - 1)
        self.context.commit(refresh_pages=True)

    def select_stage(self, index: int) -> None:
        if self._edit():
            self.context.flash.config.current_stage = index
            self.context.commit()

    def change_stage_dpi(self, index: int, value: int) -> None:
        if not self._edit():
            return
        spec = self.context.device.sensor
        snapped = dpi.snap(spec, value)
        if snapped != value:
            with self.guard():
                self.stages[index].spin.set_value(snapped)
        stage = self.context.flash.dpi_stages[index]
        stage.raw, stage.extension = dpi.encode(spec, snapped)
        stage.raw_y = stage.raw
        self.context.commit()

    def change_stage_color(self, index: int, color: tuple[int, int, int]) -> None:
        if self._edit():
            self.context.flash.dpi_stages[index].color = color
            self.context.commit()

    def change_report_rate(self, selected: int) -> None:
        if self._edit() and 0 <= selected < len(self.rates):
            self.context.flash.config.report_rate = REPORT_RATE_VALUES[self.rates[selected]]
            self.context.commit(refresh_pages=True)

    def change_lod(self, selected: int) -> None:
        if self._edit() and selected < len(self.lod_values):
            self.context.flash.config.lift_off_distance = self.lod_values[selected][0]
            self.context.commit()

    def change_mode(self, selected: int) -> None:
        modes = self._visible_modes() if self.context.flash else []
        if self._edit() and selected < len(modes) and modes[selected][0] != CORDED_MODE:
            self.context.flash.config.sensor_mode = modes[selected][0]
            self.context.commit()

    def change_motion_sync(self, active: bool) -> None:
        self._set_config("motion_sync", active)

    def change_angle_snapping(self, active: bool) -> None:
        self._set_config("angle_snapping", active)

    def change_ripple(self, active: bool) -> None:
        self._set_config("ripple_control", active)

    def change_peak(self, active: bool) -> None:
        self.peak_time.set_sensitive(active)
        self._set_config("peak_performance", active)

    def change_peak_time(self, selected: int) -> None:
        if selected < len(self.peak_values):
            self._set_config("peak_performance_time", self.peak_values[selected][0])

    def _set_config(self, attribute: str, value) -> None:
        if self._edit():
            setattr(self.context.flash.config, attribute, value)
            self.context.commit()

    def change_effect(self, selected: int) -> None:
        if not self._edit():
            return
        led = self.context.flash.dpi_led
        led.enabled = int(selected > 0)
        if selected > 0:
            led.mode = selected
        self._update_light_sensitivity(selected)
        self.context.commit()

    def change_brightness(self, level: int) -> None:
        if self._edit():
            self.context.flash.dpi_led.brightness = brightness_from_level(level)
            self.context.commit()

    def change_speed(self, speed: int) -> None:
        if self._edit():
            self.context.flash.dpi_led.speed = speed
            self.context.commit()
