"""Keyboard/media codes understood by the mouse firmware.

The firmware stores keyboard actions as HID usages: modifiers as a bit mask
(type 0), ordinary keys as keyboard-page usages (type 1) and media keys as
consumer-page usages split in two bytes (type 2). Linux delivers evdev key
codes, which are translated here when recording macros or combo keys.
"""

from __future__ import annotations

from dataclasses import dataclass

from .flashmap import ActionType


@dataclass(frozen=True)
class KeyCode:
    name: str
    type: int
    code: int

    @property
    def value(self) -> tuple[int, int]:
        return (self.code & 0xFF, (self.code >> 8) & 0xFF)


def _key(name: str, code: int) -> KeyCode:
    return KeyCode(name, ActionType.KEYBOARD, code)


def _modifier(name: str, mask: int) -> KeyCode:
    return KeyCode(name, ActionType.MODIFIER, mask)


def _media(name: str, usage: int) -> KeyCode:
    return KeyCode(name, ActionType.MEDIA, usage)


_LETTERS = [_key(chr(ord("A") + offset), 0x04 + offset) for offset in range(26)]
_DIGITS = [_key(str((offset + 1) % 10), 0x1E + offset) for offset in range(10)]
_FUNCTION_KEYS = [_key(f"F{number}", 0x3A + number - 1) for number in range(1, 13)]

KEYS: list[KeyCode] = [
    _key("Esc", 0x29),
    *_FUNCTION_KEYS,
    _key("`", 0x35),
    *_DIGITS,
    _key("-", 0x2D),
    _key("=", 0x2E),
    _key("Backspace", 0x2A),
    _key("Tab", 0x2B),
    *_LETTERS,
    _key("[", 0x2F),
    _key("]", 0x30),
    _key("\\", 0x31),
    _key("CapsLock", 0x39),
    _key(";", 0x33),
    _key("'", 0x34),
    _key("Enter", 0x28),
    _key(",", 0x36),
    _key(".", 0x37),
    _key("/", 0x38),
    _key("Space", 0x2C),
    _key("Apps", 0x65),
    _key("PrintScreen", 0x46),
    _key("ScrollLock", 0x47),
    _key("Pause", 0x48),
    _key("Insert", 0x49),
    _key("Home", 0x4A),
    _key("PageUp", 0x4B),
    _key("Del", 0x4C),
    _key("End", 0x4D),
    _key("PageDn", 0x4E),
    _key("→", 0x4F),
    _key("←", 0x50),
    _key("↓", 0x51),
    _key("↑", 0x52),
    _key("NumLock", 0x53),
    _key("Num/", 0x54),
    _key("Num*", 0x55),
    _key("Num-", 0x56),
    _key("Num+", 0x57),
    _key("NumEnter", 0x58),
    *[_key(f"Num{(offset + 1) % 10}", 0x59 + offset) for offset in range(10)],
    _key("Num.", 0x63),
    _key("Num=", 0x67),
    _key("K45 (<>)", 0x64),
    _key("K42 (#)", 0x32),
    _key("K107", 0x85),
    _key("K56 (ろ)", 0x87),
    _key("Kana", 0x88),
    _key("Yen", 0x89),
    _key("Henkan", 0x8A),
    _key("Muhenkan", 0x8B),
    _key("Hangul", 0x90),
    _key("Hanja", 0x91),
    _modifier("LCtrl", 0x01),
    _modifier("LShift", 0x02),
    _modifier("LAlt", 0x04),
    _modifier("LWin", 0x08),
    _modifier("RCtrl", 0x10),
    _modifier("RShift", 0x20),
    _modifier("RAlt", 0x40),
    _modifier("RWin", 0x80),
    _media("BrowserHome", 0x223),
    _media("BrowserSearch", 0x221),
    _media("Calc", 0x192),
    _media("Email", 0x18A),
    _media("Media", 0x183),
    _media("Computer", 0x194),
    _media("Favorite", 0x22A),
    _media("BrowserBack", 0x224),
    _media("BrowserForward", 0x225),
    _media("BrowserRefresh", 0x227),
    _media("BrowserStop", 0x226),
    _media("Mute", 0xE2),
    _media("Vol-", 0xEA),
    _media("Vol+", 0xE9),
    _media("Stop", 0xB7),
    _media("Play", 0xCD),
    _media("Prev", 0xB6),
    _media("Next", 0xB5),
]

_BY_CODE = {(key.type, key.code): key for key in KEYS}
_BY_NAME = {key.name: key for key in KEYS}

_EVDEV_TO_NAME = {
    1: "Esc", 2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "-", 13: "=", 14: "Backspace", 15: "Tab", 16: "Q", 17: "W", 18: "E", 19: "R", 20: "T",
    21: "Y", 22: "U", 23: "I", 24: "O", 25: "P", 26: "[", 27: "]", 28: "Enter", 29: "LCtrl",
    30: "A", 31: "S", 32: "D", 33: "F", 34: "G", 35: "H", 36: "J", 37: "K", 38: "L", 39: ";",
    40: "'", 41: "`", 42: "LShift", 43: "\\", 44: "Z", 45: "X", 46: "C", 47: "V", 48: "B",
    49: "N", 50: "M", 51: ",", 52: ".", 53: "/", 54: "RShift", 55: "Num*", 56: "LAlt",
    57: "Space", 58: "CapsLock", 59: "F1", 60: "F2", 61: "F3", 62: "F4", 63: "F5", 64: "F6",
    65: "F7", 66: "F8", 67: "F9", 68: "F10", 69: "NumLock", 70: "ScrollLock", 71: "Num7",
    72: "Num8", 73: "Num9", 74: "Num-", 75: "Num4", 76: "Num5", 77: "Num6", 78: "Num+",
    79: "Num1", 80: "Num2", 81: "Num3", 82: "Num0", 83: "Num.", 86: "K45 (<>)", 87: "F11",
    88: "F12", 89: "K56 (ろ)", 92: "Henkan", 93: "Kana", 94: "Muhenkan", 96: "NumEnter",
    97: "RCtrl", 98: "Num/", 99: "PrintScreen", 100: "RAlt", 102: "Home", 103: "↑",
    104: "PageUp", 105: "←", 106: "→", 107: "End", 108: "↓", 109: "PageDn", 110: "Insert",
    111: "Del", 113: "Mute", 114: "Vol-", 115: "Vol+", 117: "Num=", 119: "Pause", 122: "Hangul",
    123: "Hanja", 124: "Yen", 125: "LWin", 126: "RWin", 127: "Apps", 128: "BrowserStop",
    140: "Calc", 155: "Email", 156: "Favorite", 157: "Computer", 158: "BrowserBack",
    159: "BrowserForward", 163: "Next", 164: "Play", 165: "Prev", 166: "Stop",
    172: "BrowserHome", 173: "BrowserRefresh", 217: "BrowserSearch", 226: "Media",
}

# X11/Wayland hardware keycodes are evdev codes shifted by 8.
_XKB_OFFSET = 8

MOUSE_BUTTONS = {"Left": 0x01, "Right": 0x02, "Middle": 0x04, "Back": 0x08, "Forward": 0x10}
_GDK_BUTTON_TO_MASK = {1: 0x01, 3: 0x02, 2: 0x04, 8: 0x08, 9: 0x10}


def by_name(name: str) -> KeyCode | None:
    return _BY_NAME.get(name)


def by_code(action_type: int, code: int) -> KeyCode | None:
    return _BY_CODE.get((action_type, code))


def from_hardware_keycode(hardware_keycode: int) -> KeyCode | None:
    name = _EVDEV_TO_NAME.get(hardware_keycode - _XKB_OFFSET)
    return _BY_NAME.get(name) if name else None


def mouse_mask_from_gdk_button(button: int) -> int | None:
    return _GDK_BUTTON_TO_MASK.get(button)


def mouse_button_name(mask: int) -> str:
    return next((name for name, value in MOUSE_BUTTONS.items() if value == mask), f"Mouse 0x{mask:02X}")


def describe(action_type: int, value: tuple[int, int]) -> str:
    if action_type == ActionType.MOUSE:
        return mouse_button_name(value[0])
    if action_type == ActionType.MOVE_XY:
        return f"Move X:{_signed(value[0])} Y:{_signed(value[1])}"
    code = value[0] | (value[1] << 8) if action_type == ActionType.MEDIA else value[0]
    key = by_code(action_type, code)
    return key.name if key else f"0x{code:02X}"


def _signed(byte: int) -> int:
    return byte - 0x100 if byte >= 0x80 else byte
