"""Manages a persistent Linux AF_BLUETOOTH RFCOMM stream connection to an earbud device."""

from __future__ import annotations

import socket
import threading
from typing import Callable

from ..protocol.codec import OpoCodec
from ..protocol.wire import OpoMessage, OpoPacketFramer
from .sdp import resolve_rfcomm_channel


class BtRfcommClient:
    """Manages an AF_BLUETOOTH / BTPROTO_RFCOMM stream socket and reader thread."""

    def __init__(self) -> None:
        self._socket: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._reader_thread: threading.Thread | None = None

        self.connected_uuid: str | None = None
        self.connected_channel: int | None = None
        self.on_message: Callable[[OpoMessage, bytes], None] | None = None
        self.on_disconnected: Callable[[str], None] | None = None

    @property
    def is_connected(self) -> bool:
        return self._socket is not None and not self._stop_event.is_set()

    def connect(self, mac: str) -> None:
        self.close()
        af_bt = getattr(socket, "AF_BLUETOOTH", None)
        bt_rfcomm = getattr(socket, "BTPROTO_RFCOMM", None)
        if af_bt is None or bt_rfcomm is None:
            raise RuntimeError("Python socket module was built without Linux AF_BLUETOOTH RFCOMM support.")

        norm_mac = mac.strip().upper()
        candidates: list[tuple[str, int]] = []

        sdp_info = resolve_rfcomm_channel(norm_mac, OpoCodec.CONNECT_UUID_CANDIDATES)
        if sdp_info is not None:
            candidates.append((sdp_info.uuid, sdp_info.channel))

        # Common OPOv1 fallback RFCOMM channels if SDP query failed or timed out
        for fallback_ch in (12, 11, 1, 2, 10, 15):
            if not any(ch == fallback_ch for _, ch in candidates):
                candidates.append((OpoCodec.SPP_UUID_FALLBACK, fallback_ch))

        last_err: Exception | None = None
        for uid, channel in candidates:
            sock: socket.socket | None = None
            try:
                sock = socket.socket(af_bt, socket.SOCK_STREAM, bt_rfcomm)
                sock.settimeout(4.0)
                sock.connect((norm_mac, channel))
                sock.settimeout(None)
                self._socket = sock
                self.connected_uuid = uid
                self.connected_channel = channel
                self._stop_event.clear()
                self._reader_thread = threading.Thread(
                    target=self._reader_loop,
                    args=(sock,),
                    name=f"rfcomm-rx-{norm_mac}",
                    daemon=True,
                )
                self._reader_thread.start()
                return
            except OSError as ex:
                last_err = ex
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

        raise RuntimeError(f"Unable to open RFCOMM socket to {norm_mac}: {last_err}")

    def send_raw(self, data: bytes) -> None:
        with self._send_lock:
            sock = self._socket
            if sock is None or self._stop_event.is_set():
                raise RuntimeError("Bluetooth RFCOMM socket is not connected.")
            sock.sendall(data)

    def _reader_loop(self, sock: socket.socket) -> None:
        framer = OpoPacketFramer()
        reason = "Connection closed by earbuds"

        try:
            while not self._stop_event.is_set():
                chunk = sock.recv(4096)
                if not chunk:
                    break
                for frame in framer.push(chunk):
                    cb = self.on_message
                    if cb is not None:
                        cb(frame.message, frame.raw_frame)
        except OSError as ex:
            if not self._stop_event.is_set():
                reason = str(ex)
        except Exception as ex:
            if not self._stop_event.is_set():
                reason = str(ex)

        if not self._stop_event.is_set():
            self._stop_event.set()
            cb = self.on_disconnected
            if cb is not None:
                cb(reason)

    def close(self) -> None:
        self._stop_event.set()
        sock = self._socket
        self._socket = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self.connected_uuid = None
        self.connected_channel = None
