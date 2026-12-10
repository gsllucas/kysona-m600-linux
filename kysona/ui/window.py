"""Main window: header with tabs and battery, status banner and pages."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gtk

from ..controller import LinkState
from .buttons_page import ButtonsPage
from .context import AppContext
from .lighting_page import LightingPage
from .macros_page import MacrosPage
from .performance_page import PerformancePage
from .settings_page import SettingsPage


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, context: AppContext, on_language_changed: Callable[[str], None]):
        super().__init__(application=application, default_width=1120, default_height=760, title="Kysona M600")
        self.context = context
        self.toasts = Adw.ToastOverlay()
        context.toast = self.show_toast

        self.stack = Adw.ViewStack()
        self.stack.add_titled_with_icon(ButtonsPage(context), "buttons", context.t("App_TabButtons", "Buttons"), "input-mouse-symbolic")
        self.stack.add_titled_with_icon(PerformancePage(context), "performance", context.t("App_TabPerformance", "DPI / Sensor"), "speedometer-symbolic")
        self.stack.add_titled_with_icon(MacrosPage(context), "macros", context.t("Macro", "Macro"), "media-record-symbolic")
        self.lighting = LightingPage(context)
        self.lighting_page = self.stack.add_titled_with_icon(self.lighting, "lighting", context.t("App_TabLighting", "Lighting"), "weather-clear-symbolic")
        self.settings = SettingsPage(context, on_language_changed)
        self.stack.add_titled_with_icon(self.settings, "settings", context.t("App_TabSettings", "Settings"), "emblem-system-symbolic")

        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        self.battery = Gtk.Label(css_classes=["dim-label"])
        self.battery_icon = Gtk.Image()
        battery_box = Gtk.Box(spacing=4)
        battery_box.append(self.battery_icon)
        battery_box.append(self.battery)
        header.pack_end(battery_box)
        self.device_label = Gtk.Label(css_classes=["heading"])
        header.pack_start(self.device_label)

        self.banner = Adw.Banner(button_label=context.t("Retry", "Retry"))
        self.banner.connect("button-clicked", lambda _banner: context.controller and context.controller.refresh())
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self.banner)
        self.stack.set_vexpand(True)
        content.append(self.stack)
        self.toasts.set_child(content)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.toasts)
        self.set_content(toolbar)
        context.on_status_changed(self.refresh)
        self.refresh()

    def show_toast(self, message: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=message, timeout=3))

    def refresh(self) -> None:
        context, status = self.context, self.context.status
        self.device_label.set_label(context.device.name if status.node else "")
        self.lighting_page.set_visible(context.device.has_light_bar)
        banner_texts = {
            LinkState.NO_RECEIVER: context.t("ConnectDevice", "Please Connect Your Gaming Device"),
            LinkState.OFFLINE: context.t("Offline", "Device Offline, Please move mouse"),
            LinkState.LOADING: context.t("DeviceConnecting", "Please wait, update happening"),
        }
        self.banner.set_title(banner_texts.get(status.link, ""))
        self.banner.set_revealed(status.link != LinkState.READY)
        self.banner.set_button_label(context.t("Retry", "Retry") if status.link == LinkState.OFFLINE else None)
        if status.battery_level is None or status.link == LinkState.NO_RECEIVER:
            self.battery.set_label("")
            self.battery_icon.set_visible(False)
            return
        level = status.battery_level
        bucket = "full" if level > 80 else "good" if level > 40 else "low" if level > 15 else "caution"
        suffix = "-charging" if status.charging else ""
        self.battery_icon.set_from_icon_name(f"battery-{bucket}{suffix}-symbolic")
        self.battery_icon.set_visible(True)
        self.battery.set_label(f"{level}%")
