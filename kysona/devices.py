"""Device catalog loaded from the vendor Config.ini and driver_sensor.h."""

from __future__ import annotations

import base64
import configparser
import re
from dataclasses import dataclass, field

from . import resources

DPI_DISCRETE_PATTERN = re.compile(r"#define\s+SENSOR_(\w+?)_DPI_(\d+)\s+(0x[0-9A-Fa-f]+|\d+)")


@dataclass(frozen=True)
class KeyLayout:
    x: int
    y: int
    type: int
    param1: int
    param2: int


@dataclass(frozen=True)
class DpiRange:
    minimum: int
    maximum: int
    step: int


@dataclass
class SensorSpec:
    model: str
    ranges: list[DpiRange]
    extension_flag: int
    discrete_table: dict[int, int] = field(default_factory=dict)
    capabilities: set[str] = field(default_factory=set)

    @property
    def minimum(self) -> int:
        return self.ranges[0].minimum

    @property
    def maximum(self) -> int:
        return self.ranges[-1].maximum

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities


@dataclass
class DeviceProfile:
    model_id: int
    name: str
    image_index: int
    xin1: int
    visible_keys: int
    side_keys_visible: bool
    default_stage: int
    max_stages: int
    sensor: SensorSpec
    default_dpi: list[int]
    default_colors: list[tuple[int, int, int]]
    default_debounce: int
    key_layout: list[KeyLayout]
    sensor_defaults: list[int]
    light_defaults: list[int]
    has_light_bar: bool
    advanced: list[int]
    battery_curve: list[int]

    @property
    def supports_long_range(self) -> bool:
        return bool(self.advanced) and self.advanced[0] >= 0

    @property
    def default_long_range(self) -> bool:
        return self.supports_long_range and self.advanced[0] > 0

    @property
    def supports_dongle_led(self) -> bool:
        return len(self.advanced) > 1 and self.advanced[1] >= 0


@dataclass
class DriverCatalog:
    brand: str
    version: str
    vendor_id: int
    wired_product_ids: list[int]
    dongle_product_ids: list[int]
    company_id: int
    devices: list[DeviceProfile]

    @property
    def product_ids(self) -> list[int]:
        return self.dongle_product_ids + self.wired_product_ids

    def device_by_model(self, model_id: int) -> DeviceProfile | None:
        return next((device for device in self.devices if device.model_id == model_id), None)


RECEIVER_TYPE_NAMES = {0: "Wireless1K", 1: "Wireless4K", 2: "Wired1K", 3: "Wired8K", 4: "Wireless2K"}

REPORT_RATE_VALUES = {125: 8, 250: 4, 500: 2, 1000: 1, 2000: 16, 4000: 32, 8000: 64}
_HIGH_SPEED_RATES = (2000, 4000, 8000)


def receiver_type_name(receiver_type: int) -> str:
    return RECEIVER_TYPE_NAMES.get(receiver_type, "Wireless1K")


def is_wired_receiver(receiver_type: int) -> bool:
    return "Wireless" not in receiver_type_name(receiver_type)


def report_rate_options(device: DeviceProfile, receiver_type: int) -> list[int]:
    """Polling rates (Hz) offered by the vendor UI for this receiver, as in _3In1.UpdateUI."""
    name = receiver_type_name(receiver_type)
    rate_slots = device.sensor_defaults[0] if device.sensor_defaults else 4
    supports = {
        2000: any(tag in name for tag in ("2K", "4K", "8K")) and rate_slots > 4,
        4000: any(tag in name for tag in ("4K", "8K")) and rate_slots > 5,
        8000: "8K" in name and rate_slots > 6,
    }
    return [125, 250, 500, 1000] + [rate for rate in _HIGH_SPEED_RATES if supports[rate]]


def _decode_secret(value: str, prefix: str = "") -> str:
    return base64.b64decode(value).decode("utf-8").removeprefix(prefix)


def _ints(value: str) -> list[int]:
    return [int(item.strip(), 0) for item in value.split(",") if item.strip()]


def _colors(value: str) -> list[tuple[int, int, int]]:
    channels = _ints(value)
    return [tuple(channels[index : index + 3]) for index in range(0, len(channels) - 2, 3)]


def _sensor_capabilities(header: str, model: str) -> set[str]:
    capabilities = set()
    for line in header.splitlines():
        match = re.match(r"#define\s+SUPPORT_(\w+)\s+([\d,\s]+)", line)
        if match and model in [item.strip() for item in match.group(2).split(",")]:
            capabilities.add(match.group(1))
    return capabilities


def _discrete_table(header: str, model: str) -> dict[int, int]:
    return {
        int(dpi): int(raw, 0)
        for sensor, dpi, raw in DPI_DISCRETE_PATTERN.findall(header)
        if sensor == model
    }


def _sensor(section: configparser.SectionProxy, header: str) -> SensorSpec:
    model = _decode_secret(section["Sensor"])
    values = [item.strip() for item in section["DPIRange"].split(",")]
    ranges = [
        DpiRange(int(values[index]), int(values[index + 1]), int(values[index + 2]))
        for index in range(0, len(values) - 2, 3)
    ]
    return SensorSpec(
        model=model,
        ranges=ranges,
        extension_flag=int(values[-1], 0),
        discrete_table=_discrete_table(header, model),
        capabilities=_sensor_capabilities(header, model),
    )


def _device(section: configparser.SectionProxy, header: str) -> DeviceProfile:
    keys = []
    for index in range(1, 17):
        x, y, key_type, param1, param2 = _ints(section[f"KeyParam{index}"])[:5]
        keys.append(KeyLayout(x, y, key_type, param1, param2))
    key_number = int(section["KeyNumber"])
    model_id = int(section["MID"])
    return DeviceProfile(
        model_id=model_id,
        name=section["DeviceName"],
        image_index=model_id,
        xin1=int(section["XIn1"]),
        visible_keys=key_number // 10,
        side_keys_visible=key_number % 10 == 1,
        default_stage=int(section["DefaultDPI"]) - 1,
        max_stages=int(section["DPIMaxGrade"]),
        sensor=_sensor(section, header),
        default_dpi=_ints(section["DPIGrade"]),
        default_colors=_colors(section["DPIColor"]),
        default_debounce=int(section["KeyDebounceTime"]),
        key_layout=keys,
        sensor_defaults=_ints(section["SensorUI"]),
        light_defaults=_ints(section["LightUI"]),
        has_light_bar=int(section.get("DisplayLight", "0")) > 0,
        advanced=_ints(section.get("Advanced", "-1,-1")),
        battery_curve=_ints(section.get("BatteryParam", "")),
    )


def load_catalog() -> DriverCatalog:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read_string(resources.read_text("Config.ini"))
    header = resources.read_text("driver_sensor.h")
    option = parser["Option"]
    brand = option["Company"]
    device_sections = sorted(
        (name for name in parser.sections() if name.startswith("Device")),
        key=lambda name: int(name.removeprefix("Device")),
    )
    return DriverCatalog(
        brand=brand,
        version=option["Version"],
        vendor_id=int(_decode_secret(option["VID"], brand), 16),
        wired_product_ids=[int(pid, 16) for pid in _decode_secret(option["M_PID"], brand).split(",")],
        dongle_product_ids=[int(pid, 16) for pid in _decode_secret(option["D_PID"], brand).split(",")],
        company_id=int(_decode_secret(option["CID"], option["DriveName"])),
        devices=[_device(parser[name], header) for name in device_sections],
    )
