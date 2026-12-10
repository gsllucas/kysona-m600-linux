"""Device information, profiles, advanced options, pairing and maintenance."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from .. import storage
from ..controller import LinkState
from ..devices import REPORT_RATE_VALUES, receiver_type_name, report_rate_options
from ..i18n import available_languages, load_language
from ..protocol import PairState
from .context import AppContext
from .widgets import SignalGuard, cancel_label, combo_row, confirm, inform, switch_row

CALIBRATION_DURATION_MS = 3000
LINK_STATE_KEYS = {
    LinkState.READY: "App_LinkReady",
    LinkState.LOADING: "App_LinkLoading",
    LinkState.OFFLINE: "App_LinkOffline",
    LinkState.NO_RECEIVER: "App_LinkNoReceiver",
}


class SettingsPage(Gtk.ScrolledWindow):
    def __init__(self, context: AppContext, on_language_changed: Callable[[str], None]):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.context = context
        self.on_language_changed = on_language_changed
        self.guard = SignalGuard()
        page = Adw.PreferencesPage()
        self.set_child(page)
        page.add(self._build_info_group())
        page.add(self._build_profile_group())
        page.add(self._build_advanced_group())
        page.add(self._build_maintenance_group())
        page.add(self._build_general_group())
        context.on_status_changed(self.refresh)
        context.on_flash_changed(self.refresh)
        self.refresh()

    def _info_row(self, title: str) -> Adw.ActionRow:
        row = Adw.ActionRow(title=title, subtitle="—", subtitle_selectable=True)
        self.info_group.add(row)
        return row

    def _build_info_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        self.info_group = Adw.PreferencesGroup(title=t("DeviceInfo", "Device Information"))
        self.device_row = self._info_row(t("App_InfoDevice", "Device"))
        self.connection_row = self._info_row(t("App_InfoConnection", "Connection"))
        self.battery_row = self._info_row(t("App_InfoBattery", "Battery"))
        self.mouse_version_row = self._info_row(t("MouseVersion", "Mouse Firmware ver：").rstrip("：:"))
        self.receiver_version_row = self._info_row(t("DongleVersion", "Receiver Firmware ver：").rstrip("：:"))
        self.driver_version_row = self._info_row(t("DriveVersion", "Drive ver：").rstrip("：:"))
        self.firmware_row = self._info_row(t("CheckUpdate", "Check Update"))
        return self.info_group

    def _build_profile_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup()
        self.profiles = self.context.language.combo("customComboBox_Config")
        self.profile = combo_row(t("App_Profile", "Profile"), [text for _, text in self.profiles], self._change_profile, self.guard)
        group.add(self.profile)
        return group

    def _build_advanced_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup(title=t("AdvancedSetting", "Advanced Setting"))
        self.long_range = switch_row(t("PowerBetterMode", "Long distance"), t("PowerModeSelectTips", ""), self._change_long_range, self.guard)
        self.long_range.set_subtitle_lines(4)
        group.add(self.long_range)
        self.calibration = Adw.ActionRow(title=t("MousepadSurfaceCal", "Mousepad Surface Calibration"), subtitle=t("MousepadSurfaceCalTips", ""))
        calibrate = Gtk.Button(label=t("ManualCal", "Manual"), valign=Gtk.Align.CENTER)
        calibrate.connect("clicked", lambda _button: self._calibrate())
        self.calibration.add_suffix(calibrate)
        group.add(self.calibration)
        system = Adw.ActionRow(title=t("App_SystemMouseSettings", "System mouse settings"), activatable=True)
        system.add_suffix(Gtk.Image(icon_name="external-link-symbolic"))
        system.connect("activated", lambda _row: self._open_system_settings())
        group.add(system)
        return group

    def _build_maintenance_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup(title=t("Other", "Other"))
        for title, subtitle, label, handler in (
            (t("PairingTool", "Pairing Tool"), t("PairTips", ""), t("Pair", "Pair").split("(")[0], self._pair),
            (t("ResetConfig", "Restore config"), "", t("customButton_Reset", "Restore"), self._restore),
            (t("customButton_Export", "Export"), "", t("customButton_Export", "Export"), self._export_config),
            (t("customButton_Import", "Import"), "", t("customButton_Import", "Import"), self._import_config),
        ):
            row = Adw.ActionRow(title=title, subtitle=subtitle, subtitle_lines=5)
            button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _button, action=handler: action())
            row.add_suffix(button)
            group.add(row)
        return group

    def _build_general_group(self) -> Adw.PreferencesGroup:
        t = self.context.t
        group = Adw.PreferencesGroup()
        self.language_files = available_languages()
        names = [load_language(name).display_name for name in self.language_files]
        self.language = combo_row(t("Language", "Language"), names, self._change_language, self.guard)
        with self.guard():
            if self.context.language.file_name in self.language_files:
                self.language.set_selected(self.language_files.index(self.context.language.file_name))
        group.add(self.language)
        self.autostart = switch_row(t("RunOnBoot", "Run On System Boot"), "", self._change_autostart, self.guard)
        with self.guard():
            self.autostart.set_active(storage.is_autostart_enabled())
        group.add(self.autostart)
        return group

    def _change_autostart(self, enabled: bool) -> None:
        if storage.set_autostart(enabled):
            return
        with self.guard():
            self.autostart.set_active(not enabled)
        inform(self, self.context.t("App_AutostartFailed", "Could not change the systemd user service. Is systemd available in this session?"))

    def refresh(self) -> None:
        context, status = self.context, self.context.status
        device = context.device
        self.device_row.set_subtitle(f"{device.name} — {status.node.name} ({status.node.path})" if status.node else "—")
        if status.node:
            mode = context.t("App_Wired", "Wired") if status.wired else "2.4 GHz"
            self.connection_row.set_subtitle(f"{mode} · {receiver_type_name(status.receiver_type)} · {context.t(LINK_STATE_KEYS[status.link], status.link.value)}")
        else:
            self.connection_row.set_subtitle(context.t("ConnectDevice", "Please Connect Your Gaming Device"))
        if status.battery_level is not None:
            charging = " ⚡" if status.charging else ""
            voltage = f" · {status.voltage_mv} mV" if status.voltage_mv else ""
            self.battery_row.set_subtitle(f"{status.battery_level}%{charging}{voltage}")
        self.mouse_version_row.set_subtitle(status.mouse_version or "—")
        self.receiver_version_row.set_subtitle(status.receiver_version or "—")
        self.driver_version_row.set_subtitle(f"{context.catalog.version} (Linux)")
        self.firmware_row.set_subtitle(context.t("App_FirmwareUnavailable", "The Windows package ships no firmware images (bin folder), so there is nothing to flash."))
        ready = context.ready
        with self.guard():
            self.profile.set_sensitive(ready and status.profile_index is not None)
            self.profile.set_subtitle("" if status.profile_index is not None else context.t("ConfigSelect", "Switch config is not supported"))
            if status.profile_index is not None and status.profile_index < len(self.profiles):
                self.profile.set_selected(status.profile_index)
            self.long_range.set_visible(device.supports_long_range)
            self.long_range.set_sensitive(ready and not status.wired and status.long_range is not None)
            self.long_range.set_active(bool(status.long_range))
        self.calibration.set_visible(device.sensor.supports("MOUSEPAD_CAL"))

    def _change_profile(self, selected: int) -> None:
        if self.context.controller and selected < len(self.profiles):
            self.context.controller.set_profile(self.profiles[selected][0])

    def _change_long_range(self, enabled: bool) -> None:
        if self.context.status.wired:
            inform(self, self.context.t("CantSet", "Must be in wireless mode to set"))
            return
        if self.context.controller:
            self.context.controller.set_long_range(enabled)

    def _calibrate(self) -> None:
        # The vendor tool only shows an animation for a few seconds; it sends no command.
        t = self.context.t
        dialog = Adw.AlertDialog(heading=t("MousepadSurfaceCal", "Mousepad Surface Calibration"), body=t("BeingCal", "Calibrating..."))
        dialog.add_response("close", t("Back", "Back"))
        dialog.set_response_enabled("close", False)
        dialog.present(self)

        def finish() -> bool:
            dialog.set_body(t("CalPass", "Cal Pass"))
            dialog.set_response_enabled("close", True)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(CALIBRATION_DURATION_MS, finish)

    def _open_system_settings(self) -> None:
        for command in (["gnome-control-center", "mouse"], ["systemsettings", "kcm_mouse"], ["xfce4-mouse-settings"]):
            if shutil.which(command[0]):
                subprocess.Popen(command, start_new_session=True)
                return
        inform(self, self.context.t("App_NoMouseSettingsApp", "No desktop mouse settings application found."))

    def _pair(self) -> None:
        t = self.context.t
        if self.context.status.wired:
            inform(self, t("CantPair", "Must be in wireless mode to pair"))
            return
        if self.context.controller is None or self.context.status.node is None:
            inform(self, t("NoPairDevice", "No receiver is detected"))
            return
        dialog = Adw.AlertDialog(heading=t("PairingTool", "Pairing Tool"), body=t("PairTips", ""))
        dialog.add_response("cancel", cancel_label())
        dialog.add_response("start", t("StartPair", "Start Pair").split("(")[0])
        dialog.set_response_appearance("start", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _dialog, response: self.context.controller.start_pairing() if response == "start" else None)
        dialog.present(self)

    def show_pair_state(self, state: int) -> None:
        t = self.context.t
        messages = {
            PairState.PAIRING: t("DevicePairing", "Pairing"),
            PairState.SUCCESS: t("PairSuccess", "Pair Success"),
            PairState.FAILED: t("PairFail", "Pair Fail"),
        }
        self.context.toast(messages.get(state, str(state)))

    def _restore(self) -> None:
        if not self.context.ready or self.context.controller is None:
            inform(self, self.context.t("Offline", "Device Offline, Please move mouse"))
            return
        confirm(
            self,
            self.context.t("ResetConfig", "Are you sure you want to restore config?"),
            "",
            self.context.controller.restore_defaults,
            self.context.t("customButton_Reset", "Restore"),
        )

    def _export_config(self) -> None:
        if self.context.flash is None:
            return
        dialog = Gtk.FileDialog(initial_name=f"{self.context.device.name}.kysona.json")
        dialog.save(self.get_root(), None, self._finish_export)

    def _finish_export(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            path = Path(dialog.save_finish(result).get_path())
            device = self.context.device
            storage.export_config(path, self.context.flash, device.model_id, device.sensor.model)
        except GLib.Error:
            return
        except (OSError, TypeError) as error:
            inform(self, self.context.t("App_ExportConfigFailed", "Could not export the configuration"), str(error))

    def _import_config(self) -> None:
        if not self.context.ready:
            inform(self, self.context.t("Offline", "Device Offline, Please move mouse"))
            return
        Gtk.FileDialog().open(self.get_root(), None, self._finish_import)

    def _finish_import(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        t = self.context.t
        try:
            path = Path(dialog.open_finish(result).get_path())
        except (GLib.Error, TypeError):
            return
        try:
            imported = storage.import_config(path, self.context.device)
        except storage.ConfigFileError as error:
            inform(self, t("ErrorConfig", "Importing config Error"), str(error))
            return
        supported_rates = [REPORT_RATE_VALUES[rate] for rate in report_rate_options(self.context.device, self.context.status.receiver_type)]
        if imported.config.report_rate not in supported_rates:
            imported.config.report_rate = REPORT_RATE_VALUES[1000]
        self.context.flash = imported
        self.context.commit(refresh_pages=True)
        self.context.toast(t("ImportConfig", "Importing config"))

    def _change_language(self, selected: int) -> None:
        if selected < len(self.language_files):
            self.on_language_changed(self.language_files[selected])
