"""Model of the mouse configuration flash (6912 bytes) and its field codec.

Every stored field is followed by a checksum byte (0x55 - sum of the field).
Decoding mirrors the vendor parser: a field with a bad checksum falls back
to the firmware default. Encoding produces one entry per field, keyed by
flash address, so that only changed fields are written back.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from .protocol import checksum

FLASH_SIZE = 0x1B00
CONFIG_REGION_SIZE = 0xC0
KEY_COUNT = 16
DPI_STAGE_COUNT = 8
MAX_SHORTCUT_ACTIONS = 6
MIN_SHORTCUT_ACTIONS = 2
MAX_MACRO_ACTIONS = 70
MIN_MACRO_ACTIONS = 2
MAX_MACRO_NAME = 30
MAX_MACRO_DELAY_MS = 0xFFFF

ADDR_DPI_STAGES = 0x0C
ADDR_DPI_COLORS = 0x2C
ADDR_DPI_LED = 0x4C
ADDR_DPI_LED_SIZE = 8
ADDR_KEYS = 0x60
ADDR_LED_BAR = 0xA0
ADDR_LED_BAR_SIZE = 9
ADDR_SHORTCUTS = 0x100
SHORTCUT_SLOT_SIZE = 0x20
ADDR_MACROS = 0x300
MACRO_SLOT_SIZE = 0x180
MACRO_ACTIONS_OFFSET = 0x20
MACRO_COUNT_OFFSET = 0x1F

ADDR_REPORT_RATE = 0x00
ADDR_CURRENT_DPI = 0x04


class KeyState:
    DOWN = 0
    UP = 1
    NONE = 2


class KeyType:
    DISABLED = 0x00
    MOUSE = 0x01
    DPI = 0x02
    HORIZONTAL_SCROLL = 0x03
    FIRE = 0x04
    SHORTCUT = 0x05
    MACRO = 0x06
    REPORT_RATE = 0x07
    LIGHT = 0x08
    PROFILE = 0x09
    DPI_LOCK = 0x0A
    VERTICAL_SCROLL = 0x0B


class ActionType:
    MODIFIER = 0
    KEYBOARD = 1
    MEDIA = 2
    POWER = 3
    MOUSE = 4
    MOVE_XY = 5


@dataclass(frozen=True)
class _ByteField:
    attribute: str
    address: int
    default: int
    boolean: bool = False


_MOUSE_CONFIG_FIELDS = (
    _ByteField("report_rate", 0x00, 1),
    _ByteField("stage_count", 0x02, 6),
    _ByteField("current_stage", 0x04, 2),
    _ByteField("x_spindown", 0x06, 0),
    _ByteField("y_spindown", 0x08, 0),
    _ByteField("lift_off_distance", 0x0A, 0),
    _ByteField("debounce_ms", 0xA9, 8),
    _ByteField("motion_sync", 0xAB, 1, boolean=True),
    _ByteField("led_off_time", 0xAD, 6),
    _ByteField("angle_snapping", 0xAF, 0, boolean=True),
    _ByteField("ripple_control", 0xB1, 0, boolean=True),
    _ByteField("led_off_when_moving", 0xB3, 0, boolean=True),
    _ByteField("peak_performance", 0xB5, 0, boolean=True),
    _ByteField("peak_performance_time", 0xB7, 6),
    _ByteField("sensor_mode", 0xB9, 0),
)

_DPI_LED_FIELDS = (
    _ByteField("mode", 0x4C, 2),
    _ByteField("brightness", 0x4E, 0x80),
    _ByteField("speed", 0x50, 3),
    _ByteField("enabled", 0x52, 1),
)


@dataclass
class MouseConfig:
    report_rate: int = 1
    stage_count: int = 6
    current_stage: int = 2
    x_spindown: int = 0
    y_spindown: int = 0
    lift_off_distance: int = 0
    debounce_ms: int = 8
    motion_sync: bool = True
    led_off_time: int = 6
    angle_snapping: bool = False
    ripple_control: bool = False
    led_off_when_moving: bool = False
    peak_performance: bool = False
    peak_performance_time: int = 6
    sensor_mode: int = 0


@dataclass
class DpiStage:
    raw: int = 0xFF
    raw_y: int = 0xFF
    extension: int = 0
    color: tuple[int, int, int] = (0xFF, 0xFF, 0xFF)


@dataclass
class DpiLed:
    mode: int = 2
    brightness: int = 0x80
    speed: int = 3
    enabled: int = 1


@dataclass
class LedBar:
    mode: int = 1
    color: tuple[int, int, int] = (0xFF, 0xFF, 0xFF)
    speed: int = 8
    brightness: int = 9
    enabled: int = 1


@dataclass
class KeyFunction:
    type: int = KeyType.DISABLED
    param1: int = 0
    param2: int = 0

    def as_tuple(self) -> tuple[int, int, int]:
        return (self.type, self.param1, self.param2)


@dataclass
class Action:
    state: int = KeyState.DOWN
    type: int = ActionType.KEYBOARD
    value: tuple[int, int] = (0, 0)
    delay_ms: int = 0


@dataclass
class Shortcut:
    actions: list[Action] = field(default_factory=list)


@dataclass
class Macro:
    name: str = ""
    actions: list[Action] = field(default_factory=list)


@dataclass
class FlashMap:
    config: MouseConfig = field(default_factory=MouseConfig)
    dpi_stages: list[DpiStage] = field(default_factory=lambda: [DpiStage() for _ in range(DPI_STAGE_COUNT)])
    dpi_led: DpiLed = field(default_factory=DpiLed)
    led_bar: LedBar = field(default_factory=LedBar)
    keys: list[KeyFunction] = field(default_factory=lambda: [KeyFunction() for _ in range(KEY_COUNT)])
    shortcuts: list[Shortcut] = field(default_factory=lambda: [Shortcut() for _ in range(KEY_COUNT)])
    macros: list[Macro] = field(default_factory=lambda: [Macro() for _ in range(KEY_COUNT)])

    def clone(self) -> FlashMap:
        return copy.deepcopy(self)


def shortcut_address(index: int) -> int:
    return ADDR_SHORTCUTS + index * SHORTCUT_SLOT_SIZE


def macro_address(index: int) -> int:
    return ADDR_MACROS + index * MACRO_SLOT_SIZE


def _valid(image: bytes, start: int, end: int) -> bool:
    return image[end] == checksum(image[start:end])


def _read_byte_field(image: bytes, spec: _ByteField) -> int:
    if not _valid(image, spec.address, spec.address + 1):
        return spec.default
    value = image[spec.address]
    return int(value > 0) if spec.boolean else value


def _decode_state(encoded: int) -> int:
    flags = encoded & 0xC0
    if flags == 0x80:
        return KeyState.DOWN
    if flags == 0x40:
        return KeyState.UP
    return KeyState.NONE


def _encode_state(state: int) -> int:
    if state == KeyState.DOWN:
        return 0x80
    if state == KeyState.UP:
        return 0x40
    return 0x00


def _decode_mouse_config(image: bytes) -> MouseConfig:
    config = MouseConfig(**{spec.attribute: _read_byte_field(image, spec) for spec in _MOUSE_CONFIG_FIELDS})
    config.motion_sync = bool(config.motion_sync)
    for name in ("angle_snapping", "ripple_control", "led_off_when_moving", "peak_performance"):
        setattr(config, name, bool(getattr(config, name)))
    if config.current_stage >= config.stage_count:
        config.current_stage = 2
    return config


def _decode_dpi_stage(image: bytes, index: int) -> DpiStage:
    stage = DpiStage()
    values = ADDR_DPI_STAGES + index * 4
    if _valid(image, values, values + 3):
        stage.raw, stage.raw_y, stage.extension = image[values : values + 3]
    colors = ADDR_DPI_COLORS + index * 4
    if _valid(image, colors, colors + 3):
        stage.color = tuple(image[colors : colors + 3])
    return stage


def _decode_dpi_led(image: bytes) -> DpiLed:
    return DpiLed(**{spec.attribute: _read_byte_field(image, spec) for spec in _DPI_LED_FIELDS})


def _decode_led_bar(image: bytes) -> LedBar:
    bar = LedBar()
    if _valid(image, ADDR_LED_BAR, ADDR_LED_BAR + 6):
        mode, red, green, blue, speed, brightness = image[ADDR_LED_BAR : ADDR_LED_BAR + 6]
        bar.mode, bar.color, bar.speed, bar.brightness = mode, (red, green, blue), speed, brightness
    if _valid(image, ADDR_LED_BAR + 7, ADDR_LED_BAR + 8):
        bar.enabled = image[ADDR_LED_BAR + 7]
    return bar


def _decode_key(image: bytes, index: int) -> KeyFunction:
    start = ADDR_KEYS + index * 4
    if not _valid(image, start, start + 3):
        return KeyFunction()
    return KeyFunction(*image[start : start + 3])


def decode_shortcut(slot: bytes) -> Shortcut:
    count = slot[0]
    if count > MAX_SHORTCUT_ACTIONS or not _valid(slot, 0, 1 + 3 * count):
        return Shortcut()
    actions = []
    for position in range(count):
        encoded, first, second = slot[1 + 3 * position : 4 + 3 * position]
        actions.append(Action(_decode_state(encoded), encoded & 0x0F, (first, second), 0))
    return Shortcut(actions)


def decode_macro(slot: bytes) -> Macro:
    name_length = slot[0]
    name = ""
    if name_length <= MAX_MACRO_NAME:
        name = bytes(slot[1 : 1 + name_length]).decode("utf-8", errors="replace")
    count = slot[MACRO_COUNT_OFFSET]
    if not MIN_MACRO_ACTIONS <= count <= MAX_MACRO_ACTIONS:
        return Macro(name=name)
    end = MACRO_ACTIONS_OFFSET + 5 * count
    if not _valid(slot, MACRO_COUNT_OFFSET, end):
        return Macro(name=name)
    actions = []
    for position in range(count):
        start = MACRO_ACTIONS_OFFSET + 5 * position
        encoded, first, second, delay_high, delay_low = slot[start : start + 5]
        actions.append(Action(_decode_state(encoded), encoded & 0x0F, (first, second), (delay_high << 8) | delay_low))
    return Macro(name=name, actions=actions)


def fit_macro_name(name: str, limit: int = MAX_MACRO_NAME) -> str:
    """Cut a name to `limit` UTF-8 bytes without splitting a character, as the device stores it."""
    return name.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def decode_flash(image: bytes) -> FlashMap:
    if len(image) < FLASH_SIZE:
        image = bytes(image) + bytes(FLASH_SIZE - len(image))
    flash = FlashMap()
    flash.config = _decode_mouse_config(image)
    flash.dpi_stages = [_decode_dpi_stage(image, index) for index in range(DPI_STAGE_COUNT)]
    flash.dpi_led = _decode_dpi_led(image)
    flash.led_bar = _decode_led_bar(image)
    flash.keys = [_decode_key(image, index) for index in range(KEY_COUNT)]
    flash.shortcuts = [
        decode_shortcut(image[shortcut_address(index) : shortcut_address(index) + SHORTCUT_SLOT_SIZE])
        for index in range(KEY_COUNT)
    ]
    flash.macros = [
        decode_macro(image[macro_address(index) : macro_address(index) + MACRO_SLOT_SIZE]) for index in range(KEY_COUNT)
    ]
    return flash


def _with_checksum(data: bytes | list[int]) -> bytes:
    payload = bytes(data)
    return payload + bytes([checksum(payload)])


def encode_shortcut(shortcut: Shortcut) -> bytes:
    actions = shortcut.actions[:MAX_SHORTCUT_ACTIONS]
    body = bytearray([len(actions)])
    for action in actions:
        body += bytes([_encode_state(action.state) | (action.type & 0x0F), action.value[0] & 0xFF, action.value[1] & 0xFF])
    return _with_checksum(body)


def encode_macro(macro: Macro) -> bytes:
    name = fit_macro_name(macro.name).encode("utf-8")
    header = bytearray(MACRO_COUNT_OFFSET)
    header[0] = len(name)
    header[1 : 1 + len(name)] = name
    actions = macro.actions[:MAX_MACRO_ACTIONS]
    covered = bytearray([len(actions)])
    for action in actions:
        delay = max(0, min(MAX_MACRO_DELAY_MS, action.delay_ms))
        covered += bytes(
            [
                _encode_state(action.state) | (action.type & 0x0F),
                action.value[0] & 0xFF,
                action.value[1] & 0xFF,
                delay >> 8,
                delay & 0xFF,
            ]
        )
    return bytes(header) + _with_checksum(covered)


def encode_fields(flash: FlashMap) -> dict[int, bytes]:
    """Return every flash field (value bytes followed by checksum) keyed by address."""
    fields: dict[int, bytes] = {}
    for spec in _MOUSE_CONFIG_FIELDS:
        fields[spec.address] = _with_checksum([int(getattr(flash.config, spec.attribute)) & 0xFF])
    for index, stage in enumerate(flash.dpi_stages):
        fields[ADDR_DPI_STAGES + index * 4] = _with_checksum([stage.raw & 0xFF, stage.raw_y & 0xFF, stage.extension & 0xFF])
        fields[ADDR_DPI_COLORS + index * 4] = _with_checksum([channel & 0xFF for channel in stage.color])
    for spec in _DPI_LED_FIELDS:
        fields[spec.address] = _with_checksum([int(getattr(flash.dpi_led, spec.attribute)) & 0xFF])
    bar = flash.led_bar
    fields[ADDR_LED_BAR] = _with_checksum([bar.mode, *bar.color, bar.speed, bar.brightness])
    fields[ADDR_LED_BAR + 7] = _with_checksum([bar.enabled & 0xFF])
    for index, shortcut in enumerate(flash.shortcuts):
        fields[shortcut_address(index)] = encode_shortcut(shortcut)
    for index, macro in enumerate(flash.macros):
        fields[macro_address(index)] = encode_macro(macro)
    for index, key in enumerate(flash.keys):
        fields[ADDR_KEYS + index * 4] = _with_checksum(list(key.as_tuple()))
    return fields


def changed_fields(previous: FlashMap | None, current: FlashMap) -> list[tuple[int, bytes]]:
    """Fields to write, ordered so key bindings land after the slots they reference."""
    new_fields = encode_fields(current)
    old_fields = encode_fields(previous) if previous is not None else {}
    changes = [(address, data) for address, data in new_fields.items() if old_fields.get(address) != data]
    key_region = range(ADDR_KEYS, ADDR_KEYS + KEY_COUNT * 4)
    return sorted(changes, key=lambda change: (change[0] in key_region, change[0]))


def encode_image(flash: FlashMap) -> bytes:
    image = bytearray(FLASH_SIZE)
    for address, data in encode_fields(flash).items():
        image[address : address + len(data)] = data
    return bytes(image)
