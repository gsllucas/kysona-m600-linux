"""Conversion between DPI values and the sensor registers stored per DPI stage."""

from __future__ import annotations

from .devices import SensorSpec

_BASE_STEP = 50
_DOUBLE_RESOLUTION = 0x22
_DOUBLE_MULTIPLIER = 0x11
_QUAD_RANGE = 0x33
_HIGH_BITS_SENSOR = "3395"


def snap(spec: SensorSpec, dpi: int) -> int:
    return min(step_values(spec), key=lambda candidate: (abs(candidate - dpi), candidate))


def step_values(spec: SensorSpec) -> list[int]:
    values: list[int] = []
    for dpi_range in spec.ranges:
        values.extend(range(dpi_range.minimum, dpi_range.maximum + 1, dpi_range.step))
    return values


def _extension_for(spec: SensorSpec, dpi: int) -> tuple[int, int]:
    if spec.extension_flag == _QUAD_RANGE:
        range_index = max(
            (index for index, dpi_range in enumerate(spec.ranges) if dpi >= dpi_range.minimum), default=0
        )
        return {3: (_QUAD_RANGE, 4), 2: (_DOUBLE_MULTIPLIER, 2), 1: (_DOUBLE_RESOLUTION, 2)}.get(range_index, (0, 1))
    if spec.extension_flag in (_DOUBLE_RESOLUTION, _DOUBLE_MULTIPLIER) and dpi > spec.ranges[0].maximum:
        return spec.extension_flag, 2
    return 0, 1


def encode(spec: SensorSpec, dpi: int) -> tuple[int, int]:
    """Return (register value, extension flags) for a DPI value."""
    dpi = snap(spec, dpi)
    extension, multiplier = _extension_for(spec, dpi)
    if spec.discrete_table:
        return spec.discrete_table.get(dpi // multiplier, 0), extension
    raw = dpi // (_BASE_STEP * multiplier) - 1
    if spec.model == _HIGH_BITS_SENSOR:
        high = raw >> 8
        extension |= (high << 2) | (high << 6)
    return raw & 0xFF, extension


def decode(spec: SensorSpec, raw: int, extension: int) -> int:
    if spec.discrete_table:
        reverse = {value: dpi for dpi, value in spec.discrete_table.items()}
        dpi = reverse.get(raw, 0)
        if extension & _DOUBLE_RESOLUTION:
            dpi *= 2
    else:
        if spec.model == _HIGH_BITS_SENSOR:
            raw |= (extension >> 6) << 8
        unit = _BASE_STEP * 2 if extension & _DOUBLE_RESOLUTION else _BASE_STEP
        dpi = (raw + 1) * unit
    if extension & _DOUBLE_MULTIPLIER:
        dpi *= 2
    return dpi


def lock_value_to_dpi(param: int) -> int:
    return (param + 1) * _BASE_STEP


def dpi_to_lock_value(dpi: int) -> int:
    return max(0, min(0xFF, dpi // _BASE_STEP - 1))
