"""Device lifecycle: discovery, configuration sync, events and maintenance commands.

All device I/O runs on one worker thread. Results are handed to the listener
through ``dispatch`` (the UI passes a GLib.idle_add wrapper), so listener
callbacks always run on the caller's thread of choice.
"""

from __future__ import annotations

import copy
import os
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from . import flashmap, protocol
from .devices import DeviceProfile, DriverCatalog, is_wired_receiver
from .flashmap import FlashMap, KeyType
from .protocol import Command, Packet, PairState
from .transport import DeviceDisconnected, HidrawChannel, HidrawNode, ProtocolSession, find_command_nodes, usb_release_number

POLL_INTERVAL_S = 2.0
BATTERY_INTERVAL_S = 30.0
PAIRING_TIMEOUT_S = 60.0
PAIR_POLL_INTERVAL_S = 1.0

_STATUS_DPI = 0x01
_STATUS_REPORT_RATE = 0x02
_STATUS_PROFILE = 0x04
_STATUS_DPI_LED = 0x08
_STATUS_LED_BAR = 0x20
_STATUS_BATTERY = 0x40


class LinkState(Enum):
    NO_RECEIVER = "no_receiver"
    OFFLINE = "offline"
    LOADING = "loading"
    READY = "ready"


@dataclass
class DeviceStatus:
    link: LinkState = LinkState.NO_RECEIVER
    node: HidrawNode | None = None
    device: DeviceProfile | None = None
    receiver_type: int = 0
    wired: bool = False
    battery_level: int | None = None
    charging: bool = False
    voltage_mv: int | None = None
    mouse_version: str = ""
    receiver_version: str = ""
    profile_index: int | None = None
    long_range: bool | None = None


@dataclass
class ControllerListener:
    on_status: Callable[[DeviceStatus], None]
    on_flash: Callable[[FlashMap], None]
    on_pair_state: Callable[[int], None]
    on_error: Callable[[str], None]


def format_version(version: int) -> str:
    return f"v{version >> 8:x}.{version & 0xFF:02x}"


class _Offline(Exception):
    """The receiver answered nothing: the mouse is asleep or out of range."""


class MouseController:
    def __init__(
        self,
        catalog: DriverCatalog,
        listener: ControllerListener,
        dispatch: Callable[..., None] = lambda callback, *args: callback(*args),
    ):
        self._catalog = catalog
        self._listener = listener
        self._dispatch = dispatch
        self._jobs: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._session: ProtocolSession | None = None
        self._status = DeviceStatus()
        self._device_flash: FlashMap | None = None
        self._last_battery_poll = 0.0
        self._last_connect_error = ""
        self._running = False
        self._worker: threading.Thread | None = None
        self._ticker: threading.Thread | None = None

    def start(self) -> None:
        self._running = True
        self._worker = threading.Thread(target=self._work_loop, name="kysona-worker", daemon=True)
        self._ticker = threading.Thread(target=self._tick_loop, name="kysona-ticker", daemon=True)
        self._worker.start()
        self._ticker.start()

    def stop(self) -> None:
        self._enqueue(self._shutdown_session)
        self._running = False
        self._jobs.put(None)
        if self._worker is not None:
            self._worker.join(timeout=3.0)

    def apply(self, flash: FlashMap) -> None:
        snapshot = flash.clone()
        self._enqueue(lambda: self._write_flash(snapshot))

    def refresh(self) -> None:
        self._enqueue(self._load_everything)

    def set_profile(self, index: int) -> None:
        self._enqueue(lambda: self._switch_profile(index))

    def set_long_range(self, enabled: bool) -> None:
        self._enqueue(lambda: self._apply_long_range(enabled))

    def restore_defaults(self) -> None:
        self._enqueue(self._restore_defaults)

    def start_pairing(self) -> None:
        self._enqueue(self._pair)

    def _enqueue(self, job: Callable[[], None]) -> None:
        self._jobs.put(job)

    def _work_loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            try:
                job()
            except DeviceDisconnected:
                self._drop_session()
            except _Offline:
                self._set_link(LinkState.OFFLINE)
            except Exception as error:  # surfaced to the user instead of killing the worker
                self._dispatch(self._listener.on_error, str(error))

    def _tick_loop(self) -> None:
        while self._running:
            time.sleep(POLL_INTERVAL_S)
            if self._jobs.empty():
                self._enqueue(self._tick)

    def _tick(self) -> None:
        if not self._running:
            return
        if self._session is None or not self._session.running:
            self._connect()
            return
        if self._status.link == LinkState.OFFLINE:
            if self._query_online(attempts=1):
                self._load_everything()
            return
        if self._status.link == LinkState.READY and time.monotonic() - self._last_battery_poll > BATTERY_INTERVAL_S:
            self._refresh_battery()

    def _connect(self) -> None:
        nodes = find_command_nodes(self._catalog.vendor_id, self._catalog.product_ids)
        if not nodes:
            self._set_link(LinkState.NO_RECEIVER)
            return
        node = nodes[0]
        session = ProtocolSession(HidrawChannel(node.path), self._on_unsolicited, self._on_disconnect)
        try:
            session.start()
        except OSError as error:
            message = f"{node.path}: {error.strerror}"
            if message != self._last_connect_error:
                self._last_connect_error = message
                self._dispatch(self._listener.on_error, message)
            return
        self._last_connect_error = ""
        self._session = session
        self._device_flash = None
        release = usb_release_number(node)
        self._status = DeviceStatus(
            link=LinkState.LOADING,
            node=node,
            wired=node.product_id in self._catalog.wired_product_ids,
            receiver_version=format_version(release) if release is not None else "",
        )
        self._request(protocol.set_pc_driver_status(True), attempts=1)
        self._identify()
        self._publish_status()
        self._load_everything()

    def _shutdown_session(self) -> None:
        if self._session is None:
            return
        try:
            self._request(protocol.set_pc_driver_status(False), attempts=1)
        except DeviceDisconnected:
            pass
        self._session.stop()
        self._session = None

    def _on_disconnect(self) -> None:
        self._enqueue(self._drop_session)

    def _drop_session(self) -> None:
        if self._session is not None:
            self._session.stop()
        self._session = None
        self._device_flash = None
        self._status = DeviceStatus()
        self._publish_status()

    def _request(self, packet: Packet, attempts: int = 5) -> Packet | None:
        if self._session is None:
            raise DeviceDisconnected("no receiver")
        return self._session.request(packet, attempts)

    def _require(self, packet: Packet) -> Packet:
        response = self._request(packet)
        if response is None:
            raise _Offline()
        if not response.ok:
            raise RuntimeError(f"command {packet.command:#04x} was rejected by the device")
        return response

    def _identify(self) -> None:
        response = self._request(Packet(Command.ENCRYPTION, payload=os.urandom(4), length=8), attempts=2)
        if response is not None and response.ok and len(response.data) >= 7:
            company_id, model_id, receiver_type = response.data[4:7]
        else:
            fallback = self._request(Packet(Command.READ_CID_MID), attempts=2)
            if fallback is None or not fallback.ok:
                company_id, model_id, receiver_type = self._catalog.company_id, self._catalog.devices[0].model_id, 0
            else:
                company_id, model_id = fallback.data[0], fallback.data[1]
                receiver_type = 2 if self._status.wired else 0
        device = self._catalog.device_by_model(model_id) or self._catalog.devices[0]
        if company_id != self._catalog.company_id:
            self._dispatch(self._listener.on_error, f"unexpected company id {company_id}")
        self._status.device = device
        self._status.receiver_type = receiver_type
        self._status.wired = self._status.wired or is_wired_receiver(receiver_type)

    def _query_online(self, attempts: int = 5) -> bool:
        response = self._request(Packet(Command.DEVICE_ONLINE), attempts=attempts)
        return response is not None and bool(response.data) and response.data[0] > 0

    def _load_everything(self) -> None:
        if self._status.device is None:
            self._identify()
        self._set_link(LinkState.LOADING)
        if not self._query_online():
            raise _Offline()
        flash = self._read_flash_map()
        self._device_flash = flash.clone()
        self._read_versions_and_modes()
        self._refresh_battery()
        self._set_link(LinkState.READY)
        self._dispatch(self._listener.on_flash, flash.clone())

    def _read_range(self, address: int, length: int) -> bytes:
        data = bytearray()
        for packet in protocol.read_flash_packets(address, length):
            response = self._require(packet)
            data += response.data[: packet.declared_length].ljust(packet.declared_length, b"\x00")
        return bytes(data)

    def _read_flash_map(self) -> FlashMap:
        image = bytearray(flashmap.FLASH_SIZE)
        image[: flashmap.CONFIG_REGION_SIZE] = self._read_range(0, flashmap.CONFIG_REGION_SIZE)
        keys = flashmap.decode_flash(bytes(image)).keys
        for index, key in enumerate(keys):
            if key.type == KeyType.SHORTCUT:
                start = flashmap.shortcut_address(index)
                image[start : start + flashmap.SHORTCUT_SLOT_SIZE] = self._read_range(start, flashmap.SHORTCUT_SLOT_SIZE)
            elif key.type == KeyType.MACRO:
                self._read_macro_slot(image, index)
        return flashmap.decode_flash(bytes(image))

    def _read_macro_slot(self, image: bytearray, index: int) -> None:
        start = flashmap.macro_address(index)
        header = self._read_range(start, flashmap.MACRO_ACTIONS_OFFSET)
        image[start : start + len(header)] = header
        count = min(header[flashmap.MACRO_COUNT_OFFSET], flashmap.MAX_MACRO_ACTIONS)
        body_start = start + flashmap.MACRO_ACTIONS_OFFSET
        body = self._read_range(body_start, 5 * count + 1)
        image[body_start : body_start + len(body)] = body

    def _read_versions_and_modes(self) -> None:
        version = self._request(Packet(Command.READ_VERSION), attempts=2)
        if version is not None and version.ok and len(version.data) >= 2:
            self._status.mouse_version = format_version((version.data[0] << 8) | version.data[1])
        profile = self._request(Packet(Command.GET_CURRENT_CONFIG), attempts=2)
        self._status.profile_index = profile.data[0] if profile is not None and profile.ok and profile.data else None
        self._status.long_range = None
        device = self._status.device
        if device is not None and device.supports_long_range and not self._status.wired:
            long_range = self._request(Packet(Command.GET_LONG_RANGE), attempts=2)
            if long_range is not None and long_range.ok and len(long_range.data) == protocol.MAX_PAYLOAD:
                self._status.long_range = long_range.data[0] > 0

    def _refresh_battery(self) -> None:
        self._last_battery_poll = time.monotonic()
        response = self._request(Packet(Command.BATTERY_LEVEL), attempts=2)
        if response is not None:
            self._update_battery(response)

    def _update_battery(self, packet: Packet) -> None:
        # The receiver declares 2 bytes but also sends the voltage; the vendor DLL reads all four.
        if not packet.ok or not packet.data:
            return
        level, charging, voltage_high, voltage_low = packet.payload[:4]
        self._status.battery_level = level
        self._status.charging = charging > 0
        self._status.voltage_mv = (voltage_high << 8) | voltage_low or None
        self._publish_status()

    def _write_flash(self, flash: FlashMap) -> None:
        if self._status.link != LinkState.READY:
            self._dispatch(self._listener.on_error, "offline")
            return
        for address, data in flashmap.changed_fields(self._device_flash, flash):
            for packet in protocol.write_flash_packets(address, data):
                self._require(packet)
        self._device_flash = flash.clone()

    def _switch_profile(self, index: int) -> None:
        self._require(protocol.set_current_config(index))
        self._load_everything()

    def _apply_long_range(self, enabled: bool) -> None:
        self._require(protocol.set_long_range(enabled))
        self._status.long_range = enabled
        self._publish_status()

    def _restore_defaults(self) -> None:
        self._require(Packet(Command.CLEAR_SETTING))
        device = self._status.device
        if device is not None and device.supports_long_range and not self._status.wired:
            self._request(protocol.set_long_range(device.default_long_range))
        self._load_everything()
        if device is None or self._device_flash is None:
            return
        cleaned = self._device_flash.clone()
        for index, layout in enumerate(device.key_layout):
            if layout.type != KeyType.SHORTCUT:
                cleaned.shortcuts[index] = flashmap.Shortcut()
            cleaned.macros[index] = flashmap.Macro()
        self._write_flash(cleaned)
        self._dispatch(self._listener.on_flash, cleaned.clone())

    def _pair(self) -> None:
        self._require(protocol.enter_pair_only_cid(self._catalog.company_id))
        self._dispatch(self._listener.on_pair_state, PairState.PAIRING)
        deadline = time.monotonic() + PAIRING_TIMEOUT_S
        while time.monotonic() < deadline:
            time.sleep(PAIR_POLL_INTERVAL_S)
            response = self._request(Packet(Command.GET_PAIR_STATE), attempts=1)
            state = response.data[0] if response is not None and response.data else 0
            if state in (PairState.FAILED, PairState.SUCCESS):
                self._dispatch(self._listener.on_pair_state, state)
                if state == PairState.SUCCESS:
                    self._load_everything()
                return
        self._dispatch(self._listener.on_pair_state, PairState.FAILED)

    def _on_unsolicited(self, packet: Packet) -> None:
        if packet.command == Command.DEVICE_ONLINE and packet.data:
            self._enqueue(lambda: self._handle_online_event(packet.data[0] > 0))
        elif packet.command == Command.BATTERY_LEVEL:
            self._enqueue(lambda: self._update_battery(packet))
        elif packet.command == Command.STATUS_CHANGED and packet.data:
            self._enqueue(lambda: self._handle_status_changed(packet.data[0]))

    def _handle_online_event(self, online: bool) -> None:
        if online and self._status.link == LinkState.OFFLINE:
            self._load_everything()
        elif not online and self._status.link == LinkState.READY:
            self._set_link(LinkState.OFFLINE)

    def _handle_status_changed(self, flags: int) -> None:
        if self._status.link != LinkState.READY or self._device_flash is None:
            return
        if flags & _STATUS_PROFILE:
            self._load_everything()
            return
        flash = self._device_flash.clone()
        if flags & (_STATUS_DPI | _STATUS_REPORT_RATE | _STATUS_DPI_LED | _STATUS_LED_BAR):
            image = bytearray(flashmap.encode_image(flash))
            if flags & _STATUS_REPORT_RATE:
                image[0:2] = self._read_range(flashmap.ADDR_REPORT_RATE, 2)
            if flags & _STATUS_DPI:
                image[4:6] = self._read_range(flashmap.ADDR_CURRENT_DPI, 2)
            if flags & _STATUS_DPI_LED:
                start = flashmap.ADDR_DPI_LED
                image[start : start + flashmap.ADDR_DPI_LED_SIZE] = self._read_range(start, flashmap.ADDR_DPI_LED_SIZE)
            if flags & _STATUS_LED_BAR:
                start = flashmap.ADDR_LED_BAR
                image[start : start + flashmap.ADDR_LED_BAR_SIZE] = self._read_range(start, flashmap.ADDR_LED_BAR_SIZE)
            updated = flashmap.decode_flash(bytes(image))
            flash.config.report_rate = updated.config.report_rate
            flash.config.current_stage = updated.config.current_stage
            flash.dpi_led = updated.dpi_led
            flash.led_bar = updated.led_bar
            self._device_flash = flash.clone()
            self._dispatch(self._listener.on_flash, flash)
        if flags & _STATUS_BATTERY:
            self._refresh_battery()

    def _set_link(self, link: LinkState) -> None:
        if self._status.link != link:
            self._status.link = link
            self._publish_status()

    def _publish_status(self) -> None:
        self._dispatch(self._listener.on_status, copy.copy(self._status))
