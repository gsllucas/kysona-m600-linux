# Kysona M600 for Linux

Native Linux port (Python + GTK4/libadwaita) of the Windows **"KYSOAN Gaming Mouse"** configuration
tool (v1.0.0.4) for the **Kysona M600** and the other models in the same package (Aztec, M511, M600 V2).
It talks to the 2.4 GHz receiver (or to the mouse over the cable) through `hidraw`, using the same
protocol as the vendor's `HIDUsb.dll`. No kernel driver is needed.

[Leia em português](README.pt-BR.md)

| Buttons | DPI / Sensor |
|---|---|
| ![Buttons](docs/screenshots/buttons.png) | ![DPI and sensor](docs/screenshots/performance.png) |

> Unofficial project, not affiliated with or endorsed by Kysona/Compx. Tested with a Kysona M600
> (`3554:f57c`, firmware v1.15, receiver v1.11) on Ubuntu with GNOME/Wayland. Use at your own risk:
> the app writes to the mouse's flash memory.

## Features

| Windows software | This port |
|---|---|
| Remap the 6 buttons (clicks, DPI loop/+/−, scrolling, media, combos of up to 3 keys, fire key, polling switch, DPI lock, macros, disabled) | ✅ |
| "Keep at least one left click" protection, debounce time | ✅ |
| DPI: 1–8 stages, 50–26000 (step 50) and 26100–32000 (step 100), color per stage | ✅ |
| Polling rate according to receiver type (M600 1K: 125–1000 Hz) | ✅ |
| Sensor: LOD, LP/HP mode, motion sync, angle snapping, ripple control, peak performance | ✅ |
| DPI indicator light: effect, brightness, speed | ✅ |
| Macros: record keyboard/mouse, auto/default delay, edit, cycle modes, import/export | ✅ |
| Profiles 1–4, long-distance mode, pairing, factory reset | ✅ |
| Battery, online status, mouse and receiver firmware versions | ✅ |
| English / 한국어 / 简体中文 (original language files) | ✅ |
| Português (Brasil) | ✅ new in this port, complete (all vendor texts plus the port's own) |
| Start with the session | ✅ systemd user service (no tray icon) |
| Export/import configuration | ✅ own JSON format (does not read the encrypted Windows file) |
| Light bar tab | ✅ hidden on the M600, like the original (`DisplayLight=0`) |
| Mousepad surface calibration | ✅ cosmetic, as in the original (a 3 s animation, no command is sent) |
| Firmware update | ❌ the Windows package ships no firmware images, so there is nothing to flash |

## Requirements

Python ≥ 3.10, PyGObject, GTK ≥ 4.10 and libadwaita ≥ 1.5 (present by default on Ubuntu 24.04 with GNOME).
On Debian/Ubuntu: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`.

## Install and run

```bash
git clone https://github.com/gsllucas/kysona-m600-linux.git
cd kysona-m600-linux

./build.sh                 # builds dist/kysona-m600.pyz (a single executable file)
./dist/kysona-m600.pyz     # run without installing

./install.sh               # installs to ~/.local/bin, adds the menu entry and the systemd user service
./install.sh --udev        # same, plus the udev rule (asks for sudo)
```

If you get "Permission denied" on `/dev/hidrawN`, install the rule in `packaging/70-kysona.rules`
(`./install.sh --udev`) and replug the receiver.

### Start with the session (systemd)

The app runs as a systemd **user** service (`~/.config/systemd/user/kysona-m600.service`), bound to
`graphical-session.target`: it starts in the background (no window) when you log in and restarts on failure. Open the window from the app menu. It can also be
toggled in Settings → "Run On System Boot".

```bash
systemctl --user status kysona-m600
journalctl --user -u kysona-m600
kysona-m600 --disable-autostart
```

The mouse falls asleep quickly. While it is asleep the app shows "Device Offline, Please move mouse" and
reloads on its own when the mouse wakes up.

## Languages

The interface language follows the system locale on first run (`pt_BR` opens in Portuguese, `ko` in Korean,
`zh` in Chinese, anything else in English) and can be changed in Settings → Language; the choice is saved.

Language files are XML files in `kysona/resources/Language/` (`<number>-<name>.xml`; the name is shown in the
selector). The vendor's texts live in the `Control`, `Dialog`, `ComboBox`, `KeyFunction`… sections, and the
texts that only exist in this port (tab names, connection state, error messages) live in the `App` section.
Missing keys fall back to English, so the Korean and Chinese files work without the `App` section. To add a
language, copy `0-English.xml`, translate the texts (keep all `value`/`type` attributes), and run the tests.

## How it works

```
kysona/
  protocol.py     17-byte frame (report 0x08), commands, checksum (0x55 − sum)
  transport.py    sysfs discovery + request/response session (1 s timeout, 5 attempts)
  flashmap.py     6912-byte flash map: parser, encoder and write diff
  dpi.py          DPI ↔ PAW3395 registers
  bindings.py     button function assignment rules
  keycodes.py     HID / evdev tables
  devices.py      catalog read from the original Config.ini and driver_sensor.h
  i18n.py         language files (EN/KO/ZH from the vendor, PT-BR added) and locale selection
  storage.py      preferences, macro library, import/export, systemd service
  controller.py   device lifecycle (I/O thread)
  ui/             GTK4/libadwaita pages
```

The protocol and flash layout were reverse engineered from the Windows application
(.NET assembly decompiled with ILSpy, native `HIDUsb.dll` analyzed statically) and validated against a
real device.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Protocol, flash map, DPI and binding logic are covered without hardware; the UI tests need a graphical
session and are skipped without one.

## License

The source code is MIT-licensed (see [LICENSE](LICENSE)). The files in `kysona/resources/` come from the
vendor's Windows software and belong to their owners; they are included for interoperability only.
