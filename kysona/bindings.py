"""Button function assignment rules, as implemented by the vendor key editor."""

from __future__ import annotations

from dataclasses import dataclass

from . import dpi, keycodes
from .devices import SensorSpec
from .flashmap import Action, ActionType, FlashMap, KeyFunction, KeyState, KeyType, Macro, Shortcut
from .i18n import Language

MAX_COMBO_KEYS = 3
FIRE_INTERVAL_RANGE = (10, 255)
FIRE_TIMES_RANGE = (0, 3)

CYCLE_UNTIL_THIS_KEY_PRESSED = 253
CYCLE_UNTIL_RELEASED = 254
CYCLE_UNTIL_ANY_KEY_PRESSED = 255
MAX_CYCLE_COUNT = 250

LEFT_CLICK = KeyFunction(KeyType.MOUSE, 0x01, 0x00)


@dataclass
class MacroDefinition:
    name: str
    actions: list[Action]
    cycle: int = 1


def is_left_click(function: KeyFunction) -> bool:
    return function.as_tuple() == LEFT_CLICK.as_tuple()


def would_remove_last_left_click(flash: FlashMap, index: int, visible_keys: int) -> bool:
    if not is_left_click(flash.keys[index]):
        return False
    return not any(is_left_click(flash.keys[other]) for other in range(visible_keys) if other != index)


def assign_simple(flash: FlashMap, index: int, key_type: int, param1: int, param2: int) -> None:
    flash.keys[index] = KeyFunction(key_type, param1, param2)


def assign_fire(flash: FlashMap, index: int, interval_ms: int, times: int) -> None:
    interval = max(FIRE_INTERVAL_RANGE[0], min(FIRE_INTERVAL_RANGE[1], interval_ms))
    repeat = max(FIRE_TIMES_RANGE[0], min(FIRE_TIMES_RANGE[1], times))
    flash.keys[index] = KeyFunction(KeyType.FIRE, interval, repeat)


def assign_media(flash: FlashMap, index: int, usage: int) -> None:
    value = (usage & 0xFF, (usage >> 8) & 0xFF)
    flash.keys[index] = KeyFunction(KeyType.SHORTCUT, *value)
    flash.shortcuts[index] = Shortcut(
        [Action(KeyState.DOWN, ActionType.MEDIA, value), Action(KeyState.UP, ActionType.MEDIA, value)]
    )


def assign_combo(flash: FlashMap, index: int, keys: list[keycodes.KeyCode]) -> None:
    if not 1 <= len(keys) <= MAX_COMBO_KEYS:
        raise ValueError(f"a key combination needs 1 to {MAX_COMBO_KEYS} keys")
    presses = [Action(KeyState.DOWN, key.type, key.value) for key in keys]
    releases = [Action(KeyState.UP, key.type, key.value) for key in reversed(keys)]
    flash.keys[index] = KeyFunction(KeyType.SHORTCUT, 0, 0)
    flash.shortcuts[index] = Shortcut(presses + releases)


def assign_macro(flash: FlashMap, index: int, macro: MacroDefinition) -> None:
    flash.keys[index] = KeyFunction(KeyType.MACRO, index, macro.cycle & 0xFF)
    flash.macros[index] = Macro(name=macro.name, actions=list(macro.actions))


def assign_dpi_lock(flash: FlashMap, index: int, sensor: SensorSpec, dpi_value: int) -> None:
    if sensor.discrete_table:
        raw = sensor.discrete_table.get(dpi_value, 0)
    else:
        raw = dpi.dpi_to_lock_value(dpi_value)
    flash.keys[index] = KeyFunction(KeyType.DPI_LOCK, raw, 0)


def combo_keys(shortcut: Shortcut) -> list[str]:
    return [
        keycodes.describe(action.type, action.value) for action in shortcut.actions if action.state == KeyState.DOWN
    ]


def cycle_description(language: Language, cycle: int) -> str:
    if cycle == CYCLE_UNTIL_THIS_KEY_PRESSED:
        return language.text("label_UntilThisKeyPressed", "Cycle until this key pressed")
    if cycle == CYCLE_UNTIL_RELEASED:
        return language.text("label_UntilKeyReleased", "Cycle until key released")
    if cycle == CYCLE_UNTIL_ANY_KEY_PRESSED:
        return language.text("label_UntilKeyPressed", "Cycle until key pressed")
    return f"×{max(1, cycle)}"


def _top_level_name(language: Language, function: KeyFunction) -> str | None:
    for entry in language.key_functions:
        if entry.type == function.type and not entry.has_submenu:
            if (entry.param1, entry.param2) == (function.param1, function.param2):
                return entry.name
    return None


def _submenu_parent(language: Language, key_type: int, prefer_media: bool = False) -> str:
    candidates = [entry for entry in language.key_functions if entry.type == key_type and entry.has_submenu]
    if not candidates:
        return ""
    return candidates[-1].name if prefer_media else candidates[0].name


def describe_binding(flash: FlashMap, index: int, language: Language, sensor: SensorSpec) -> str:
    function = flash.keys[index]
    name = _top_level_name(language, function)
    if function.type == KeyType.SHORTCUT:
        if (function.param1, function.param2) == (0, 0):
            keys = combo_keys(flash.shortcuts[index])
            return " + ".join(keys) if keys else (name or "Combo Key")
        media = next(
            (
                entry.name
                for entry in language.sub_key_functions.get(KeyType.SHORTCUT, [])
                if (entry.param1, entry.param2) == (function.param1, function.param2)
            ),
            keycodes.describe(ActionType.MEDIA, (function.param1, function.param2)),
        )
        return media
    if function.type == KeyType.FIRE:
        return f"{name or 'Fire key'} ({function.param1} ms, ×{function.param2})"
    if function.type == KeyType.MACRO:
        macro = flash.macros[index]
        title = macro.name or language.text("Macro", "Macro")
        return f"{_submenu_parent(language, KeyType.MACRO)}: {title} ({cycle_description(language, function.param2)})"
    if function.type == KeyType.DPI_LOCK:
        if sensor.discrete_table:
            reverse = {raw: value for value, raw in sensor.discrete_table.items()}
            value = reverse.get(function.param1, 0)
        else:
            value = dpi.lock_value_to_dpi(function.param1)
        return f"{_submenu_parent(language, KeyType.DPI_LOCK)}-{value}"
    if name:
        return name
    for entry in language.sub_key_functions.get(function.type, []):
        if (entry.param1, entry.param2) == (function.param1, function.param2):
            return entry.name
    return f"0x{function.type:02X}/{function.param1:02X}/{function.param2:02X}"
