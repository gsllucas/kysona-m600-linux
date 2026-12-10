#!/usr/bin/env bash
# Installs Kysona M600 for the current user.
#   ./install.sh          app, menu entry and icon under ~/.local, started with the session by systemd
#   ./install.sh --udev   also installs the udev rule (asks for sudo)
set -euo pipefail

project_dir="$(cd "$(dirname "$0")" && pwd)"
bin_dir="$HOME/.local/bin"
applications_dir="$HOME/.local/share/applications"
icon_dir="$HOME/.local/share/icons/hicolor/256x256/apps"

"$project_dir/build.sh"

install -Dm755 "$project_dir/dist/kysona-m600.pyz" "$bin_dir/kysona-m600"
mkdir -p "$applications_dir" "$icon_dir"
sed "s|^Exec=.*|Exec=\"$bin_dir/kysona-m600\"|" "$project_dir/packaging/kysona-m600.desktop" > "$applications_dir/kysona-m600.desktop"
# The .ico loader is optional on some distributions; the menu entry still works without the icon.
python3 - "$project_dir/kysona/resources/images/logo.ico" "$icon_dir/kysona-m600.png" <<'PYTHON' || echo "Skipped icon: no .ico loader available"
import sys
import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]).scale_simple(256, 256, GdkPixbuf.InterpType.BILINEAR).savev(sys.argv[2], "png", [], [])
PYTHON
update-desktop-database "$applications_dir" >/dev/null 2>&1 || true
"$bin_dir/kysona-m600" --enable-autostart || echo "Could not enable the systemd user service"

if [[ "${1:-}" == "--udev" ]]; then
    sudo install -Dm644 "$project_dir/packaging/70-kysona.rules" /etc/udev/rules.d/70-kysona.rules
    sudo udevadm control --reload-rules
    sudo udevadm trigger --subsystem-match=hidraw
fi

echo "Installed: $bin_dir/kysona-m600 (systemd user service: kysona-m600.service)"
