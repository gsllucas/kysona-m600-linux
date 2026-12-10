"""hidraw discovery and the request/response engine of the vendor protocol."""

from __future__ import annotations

import errno
import os
import select
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .protocol import Command, Packet

SYSFS_HIDRAW = Path("/sys/class/hidraw")

# Report ID 0x08 declared on the vendor usage page 0xFF02 marks the command interface.
_VENDOR_USAGE_PAGE = bytes([0x06, 0x02, 0xFF])
_VENDOR_REPORT_ID = bytes([0x85, 0x08])

RESPONSE_TIMEOUT_S = 1.0
MAX_ATTEMPTS = 5
INTER_PACKET_DELAY_S = 0.008


class DeviceDisconnected(Exception):
    pass


@dataclass(frozen=True)
class HidrawNode:
    path: str
    vendor_id: int
    product_id: int
    name: str
    physical_path: str


def _read_uevent(device_dir: Path) -> dict[str, str]:
    lines = (device_dir / "uevent").read_text(errors="replace").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def _declares_vendor_report(descriptor: bytes) -> bool:
    page = descriptor.find(_VENDOR_USAGE_PAGE)
    return page >= 0 and descriptor.find(_VENDOR_REPORT_ID, page) >= 0


def find_command_nodes(vendor_id: int, product_ids: Iterable[int]) -> list[HidrawNode]:
    wanted = set(product_ids)
    nodes: list[HidrawNode] = []
    if not SYSFS_HIDRAW.exists():
        return nodes
    for entry in sorted(SYSFS_HIDRAW.iterdir()):
        device_dir = entry / "device"
        try:
            fields = _read_uevent(device_dir)
            _, vid, pid = fields["HID_ID"].split(":")
            descriptor = (device_dir / "report_descriptor").read_bytes()
        except (OSError, KeyError, ValueError):
            continue
        if int(vid, 16) != vendor_id or int(pid, 16) not in wanted:
            continue
        if not _declares_vendor_report(descriptor):
            continue
        nodes.append(
            HidrawNode(
                path=f"/dev/{entry.name}",
                vendor_id=int(vid, 16),
                product_id=int(pid, 16),
                name=fields.get("HID_NAME", entry.name),
                physical_path=fields.get("HID_PHYS", ""),
            )
        )
    return nodes


def usb_release_number(node: HidrawNode) -> int | None:
    """bcdDevice of the USB device behind a hidraw node (the receiver firmware version)."""
    directory = (SYSFS_HIDRAW / Path(node.path).name / "device").resolve()
    for candidate in (directory, *directory.parents):
        release = candidate / "bcdDevice"
        if release.exists():
            try:
                return int(release.read_text().strip(), 16)
            except (OSError, ValueError):
                return None
    return None


class HidrawChannel:
    def __init__(self, path: str):
        self.path = path
        self._fd: int | None = None

    def open(self) -> None:
        self._fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def write(self, frame: bytes) -> None:
        try:
            os.write(self._require_fd(), frame)
        except OSError as error:
            raise DeviceDisconnected(str(error)) from error

    def read(self, timeout_s: float) -> bytes | None:
        fd = self._require_fd()
        ready, _, _ = select.select([fd], [], [], timeout_s)
        if not ready:
            return None
        try:
            return os.read(fd, 64)
        except BlockingIOError:
            return None
        except OSError as error:
            if error.errno == errno.EAGAIN:
                return None
            raise DeviceDisconnected(str(error)) from error

    def _require_fd(self) -> int:
        if self._fd is None:
            raise DeviceDisconnected("channel is closed")
        return self._fd


def _is_response_to(request: Packet, response: Packet) -> bool:
    if response.command != request.command:
        return False
    if request.command in (Command.READ_FLASH, Command.WRITE_FLASH):
        return response.address == request.address
    return True


class _PendingRequest:
    def __init__(self, request: Packet):
        self.request = request
        self.response: Packet | None = None
        self._done = threading.Event()

    def offer(self, packet: Packet) -> bool:
        if self._done.is_set() or not _is_response_to(self.request, packet):
            return False
        self.response = packet
        self._done.set()
        return True

    def wait(self, timeout_s: float) -> bool:
        return self._done.wait(timeout_s)


class ProtocolSession:
    """Serializes requests like the vendor DLL: one in flight, 1 s timeout, 5 attempts."""

    def __init__(
        self,
        channel: HidrawChannel,
        on_unsolicited: Callable[[Packet], None],
        on_disconnect: Callable[[], None],
    ):
        self._channel = channel
        self._on_unsolicited = on_unsolicited
        self._on_disconnect = on_disconnect
        self._request_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: _PendingRequest | None = None
        self._running = False
        self._reader: threading.Thread | None = None

    def start(self) -> None:
        self._channel.open()
        self._running = True
        self._reader = threading.Thread(target=self._read_loop, name="kysona-hid-reader", daemon=True)
        self._reader.start()

    def stop(self) -> None:
        self._running = False
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        self._channel.close()

    @property
    def running(self) -> bool:
        return self._running

    def request(self, packet: Packet, attempts: int = MAX_ATTEMPTS) -> Packet | None:
        with self._request_lock:
            for _ in range(attempts):
                pending = _PendingRequest(packet)
                with self._pending_lock:
                    self._pending = pending
                time.sleep(INTER_PACKET_DELAY_S)
                self._channel.write(packet.encode())
                answered = pending.wait(RESPONSE_TIMEOUT_S)
                with self._pending_lock:
                    self._pending = None
                if not self._running:
                    raise DeviceDisconnected("session stopped")
                if answered:
                    return pending.response
            return None

    def _read_loop(self) -> None:
        while self._running:
            try:
                frame = self._channel.read(0.1)
            except DeviceDisconnected:
                self._running = False
                self._on_disconnect()
                return
            except (OSError, ValueError):
                self._running = False
                return
            if not frame:
                continue
            packet = Packet.decode(frame)
            if packet is not None:
                self._dispatch(packet)

    def _dispatch(self, packet: Packet) -> None:
        with self._pending_lock:
            pending = self._pending
        if pending is not None and pending.offer(packet):
            return
        self._on_unsolicited(packet)
