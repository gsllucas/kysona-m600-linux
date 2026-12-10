"""Wire format of the Compx vendor HID protocol spoken by Kysona receivers and mice.

Every frame is an output/input report with ID 0x08 and 17 bytes:

    [0] report id  [1] command  [2] status  [3..4] address (big endian)
    [5] length     [6..15] payload (10 bytes)  [16] checksum

The checksum (also used for every field stored in flash) is 0x55 minus the
byte sum of the covered bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

REPORT_ID = 0x08
PACKET_SIZE = 17
MAX_PAYLOAD = 10
STATUS_OK = 0x00
_CHECKSUM_SEED = 0x55


class Command(IntEnum):
    ENCRYPTION = 0x01
    PC_DRIVER_STATUS = 0x02
    DEVICE_ONLINE = 0x03
    BATTERY_LEVEL = 0x04
    DONGLE_ENTER_PAIR = 0x05
    GET_PAIR_STATE = 0x06
    WRITE_FLASH = 0x07
    READ_FLASH = 0x08
    CLEAR_SETTING = 0x09
    STATUS_CHANGED = 0x0A
    GET_CURRENT_CONFIG = 0x0E
    SET_CURRENT_CONFIG = 0x0F
    READ_CID_MID = 0x10
    READ_VERSION = 0x12
    SET_DONGLE_RGB = 0x14
    GET_DONGLE_RGB = 0x15
    SET_LONG_RANGE = 0x16
    GET_LONG_RANGE = 0x17
    GET_SLAVE_VERSION = 0xB3


class PairState(IntEnum):
    PAIRING = 1
    FAILED = 2
    SUCCESS = 3


def checksum(data: bytes | bytearray) -> int:
    return (_CHECKSUM_SEED - sum(data)) & 0xFF


@dataclass(frozen=True)
class Packet:
    command: int
    payload: bytes = b""
    address: int = 0
    length: int | None = None
    status: int = STATUS_OK

    @property
    def declared_length(self) -> int:
        return len(self.payload) if self.length is None else self.length

    @property
    def data(self) -> bytes:
        return self.payload[: self.declared_length]

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    def encode(self) -> bytes:
        if len(self.payload) > MAX_PAYLOAD:
            raise ValueError(f"payload exceeds {MAX_PAYLOAD} bytes")
        frame = bytearray(PACKET_SIZE)
        frame[0] = REPORT_ID
        frame[1] = self.command & 0xFF
        frame[2] = self.status & 0xFF
        frame[3] = (self.address >> 8) & 0xFF
        frame[4] = self.address & 0xFF
        frame[5] = self.declared_length & 0xFF
        frame[6 : 6 + len(self.payload)] = self.payload
        frame[16] = checksum(frame[:16])
        return bytes(frame)

    @classmethod
    def decode(cls, frame: bytes) -> Packet | None:
        if len(frame) < PACKET_SIZE or frame[0] != REPORT_ID:
            return None
        if checksum(frame[:16]) != frame[16]:
            return None
        return cls(
            command=frame[1],
            status=frame[2],
            address=(frame[3] << 8) | frame[4],
            length=frame[5],
            payload=bytes(frame[6 : 6 + MAX_PAYLOAD]),
        )


def read_flash_packets(address: int, length: int) -> list[Packet]:
    return [
        Packet(Command.READ_FLASH, address=offset, length=min(MAX_PAYLOAD, address + length - offset))
        for offset in range(address, address + length, MAX_PAYLOAD)
    ]


def write_flash_packets(address: int, data: bytes) -> list[Packet]:
    return [
        Packet(Command.WRITE_FLASH, payload=bytes(data[start : start + MAX_PAYLOAD]), address=address + start)
        for start in range(0, len(data), MAX_PAYLOAD)
    ]


def set_pc_driver_status(active: bool) -> Packet:
    return Packet(Command.PC_DRIVER_STATUS, payload=bytes([int(active)]))


def device_info_request() -> Packet:
    return Packet(Command.ENCRYPTION, length=8)


def enter_pair_only_cid(cid: int) -> Packet:
    # The vendor DLL declares length 2 but places the CID in the third payload byte.
    return Packet(Command.DONGLE_ENTER_PAIR, payload=bytes([0, 0, cid & 0xFF]), length=2)


def set_current_config(profile_index: int) -> Packet:
    return Packet(Command.SET_CURRENT_CONFIG, payload=bytes([profile_index & 0xFF]))


def set_long_range(enabled: bool) -> Packet:
    return Packet(Command.SET_LONG_RANGE, payload=bytes([int(enabled)]), length=MAX_PAYLOAD)
