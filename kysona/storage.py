"""User data on disk: preferences, macro library, configuration files, systemd autostart."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .bindings import MacroDefinition, is_left_click
from .devices import DeviceProfile
from .flashmap import (
    FLASH_SIZE,
    MAX_MACRO_ACTIONS,
    MAX_MACRO_DELAY_MS,
    Action,
    ActionType,
    FlashMap,
    KeyFunction,
    KeyState,
    KeyType,
    decode_flash,
    encode_image,
    fit_macro_name,
)

APP_ID = "kysona-m600"
CONFIG_FILE_FORMAT = "kysona-linux-config"
CONFIG_FILE_VERSION = 1
MAX_CYCLE_VALUE = 255


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def app_directory() -> Path:
    directory = _config_home() / APP_ID
    directory.mkdir(parents=True, exist_ok=True)
    return directory


@dataclass
class Preferences:
    language_file: str = "0-English.xml"
    macros: list[dict] = field(default_factory=list)


def load_preferences() -> Preferences:
    path = app_directory() / "settings.json"
    if not path.exists():
        return Preferences()
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return Preferences()
    if not isinstance(data, dict):
        return Preferences()
    macros = data.get("macros")
    return Preferences(
        language_file=str(data.get("language_file", "0-English.xml")),
        macros=macros if isinstance(macros, list) else [],
    )


def save_preferences(preferences: Preferences) -> None:
    path = app_directory() / "settings.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(preferences), indent=2, ensure_ascii=False))
    temporary.replace(path)


def macro_to_dict(macro: MacroDefinition) -> dict:
    return {
        "name": macro.name,
        "cycle": macro.cycle,
        "actions": [
            {"state": action.state, "type": action.type, "value": list(action.value), "delay": action.delay_ms}
            for action in macro.actions
        ],
    }


def _constants(namespace: type) -> set[int]:
    return {value for name, value in vars(namespace).items() if name.isupper() and isinstance(value, int)}


def _action_from_dict(item: dict) -> Action:
    state, kind = int(item["state"]), int(item["type"])
    if state not in _constants(KeyState) or kind not in _constants(ActionType):
        raise ValueError("unknown macro action")
    value = (int(item["value"][0]) & 0xFF, int(item["value"][1]) & 0xFF)
    return Action(state, kind, value, max(0, min(MAX_MACRO_DELAY_MS, int(item["delay"]))))


def macro_from_dict(data: dict) -> MacroDefinition:
    items = data.get("actions", [])
    if not isinstance(items, list) or len(items) > MAX_MACRO_ACTIONS:
        raise ValueError("invalid macro actions")
    cycle = max(1, min(MAX_CYCLE_VALUE, int(data.get("cycle", 1))))
    return MacroDefinition(
        name=fit_macro_name(str(data.get("name", ""))),
        actions=[_action_from_dict(item) for item in items],
        cycle=cycle,
    )


def load_macros(preferences: Preferences) -> list[MacroDefinition]:
    macros = []
    for item in preferences.macros:
        try:
            macros.append(macro_from_dict(item))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            continue
    return macros


def store_macros(preferences: Preferences, macros: list[MacroDefinition]) -> None:
    preferences.macros = [macro_to_dict(macro) for macro in macros]
    save_preferences(preferences)


def export_macro(path: Path, macro: MacroDefinition) -> None:
    path.write_text(json.dumps(macro_to_dict(macro), indent=2, ensure_ascii=False))


def import_macro(path: Path) -> MacroDefinition:
    return macro_from_dict(json.loads(path.read_text()))


class ConfigFileError(Exception):
    pass


def export_config(path: Path, flash: FlashMap, model_id: int, sensor: str) -> None:
    payload = {
        "format": CONFIG_FILE_FORMAT,
        "version": CONFIG_FILE_VERSION,
        "model_id": model_id,
        "sensor": sensor,
        "flash": encode_image(flash).hex(),
    }
    path.write_text(json.dumps(payload, indent=2))


def import_config(path: Path, device: DeviceProfile) -> FlashMap:
    try:
        payload = json.loads(path.read_text())
        image = bytes.fromhex(payload["flash"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ConfigFileError(str(error)) from error
    if payload.get("format") != CONFIG_FILE_FORMAT or len(image) != FLASH_SIZE:
        raise ConfigFileError("unrecognized configuration file")
    if payload.get("sensor") != device.sensor.model or payload.get("model_id") != device.model_id:
        raise ConfigFileError("configuration belongs to another device")
    return _sanitized(decode_flash(image), device)


def _sanitized(flash: FlashMap, device: DeviceProfile) -> FlashMap:
    flash.config.stage_count = max(1, min(device.max_stages, flash.config.stage_count))
    flash.config.current_stage = max(0, min(flash.config.stage_count - 1, flash.config.current_stage))
    valid_types = _constants(KeyType)
    for index, key in enumerate(flash.keys):
        if key.type not in valid_types:
            flash.keys[index] = KeyFunction()
    if not any(is_left_click(flash.keys[index]) for index in range(device.visible_keys)):
        raise ConfigFileError("configuration has no left click button")
    return flash


SERVICE_NAME = f"{APP_ID}.service"


def service_path() -> Path:
    return _config_home() / "systemd" / "user" / SERVICE_NAME


def _systemd_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{escaped}"'


def _launch_environment_and_command() -> tuple[list[str], list[str]]:
    entry = Path(sys.argv[0]).resolve()
    if entry.suffix == ".pyz" or (entry.name != "__main__.py" and os.access(entry, os.X_OK)):
        return [], [str(entry)]
    source_root = Path(__file__).resolve().parent.parent
    return [f"PYTHONPATH={source_root}"], [sys.executable, "-m", "kysona"]


def _service_unit() -> str:
    environment, command = _launch_environment_and_command()
    environment_lines = "".join(f"Environment={_systemd_quote(item)}\n" for item in environment)
    exec_start = " ".join(_systemd_quote(part) for part in [*command, "--minimized"])
    # Bound to the graphical session: the app needs the user's Wayland/X11 display.
    return (
        "[Unit]\n"
        "Description=Kysona M600 mouse configuration\n"
        "PartOf=graphical-session.target\n"
        "After=graphical-session.target\n"
        "\n"
        "[Service]\n"
        f"{environment_lines}"
        f"ExecStart={exec_start}\n"
        "Restart=on-failure\n"
        "RestartSec=5\n"
        "\n"
        "[Install]\n"
        "WantedBy=graphical-session.target\n"
    )


def _systemctl(*arguments: str) -> bool:
    try:
        result = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, check=False)
    except FileNotFoundError:
        return False
    return result.returncode == 0


def is_autostart_enabled() -> bool:
    return _systemctl("is-enabled", "--quiet", SERVICE_NAME)


def set_autostart(enabled: bool) -> bool:
    if not enabled:
        return _systemctl("disable", SERVICE_NAME)
    path = service_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_service_unit())
    except OSError:
        return False
    return _systemctl("daemon-reload") and _systemctl("enable", SERVICE_NAME)
