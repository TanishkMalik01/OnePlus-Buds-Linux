"""0xAA wire framing, LEB128 length encoding/decoding, and multi-slice reassembly."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OpoMessage:
    """Represents a single decoded or outbound OPOv1 protocol message."""

    cmd: int
    seq: int
    payload: bytes = b""


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    """A decoded OPOv1 message paired with its raw normalized frame bytes."""

    message: OpoMessage
    raw_frame: bytes


class OpoWire:
    """Builds and slices 0xAA frames with LEB128 TotalLen headers."""

    START_BYTE = 0xAA
    DEFAULT_BUDGET = 660
    MAX_FRAME_BYTES = 4096

    @classmethod
    def build_packet(cls, cmd: int, seq: int, payload: bytes = b"") -> bytes:
        """Build a single unsliced 0xAA frame with LEB128 TotalLen."""
        pay_len = len(payload)
        total_len = 7 + pay_len
        buf = bytearray([cls.START_BYTE])
        cls._write_leb128(buf, total_len)
        buf.append(0x00)  # slice: whole message
        buf.append(0x00)
        buf.append(cmd & 0xFF)
        buf.append((cmd >> 8) & 0xFF)
        buf.append(seq & 0xFF)
        buf.append(pay_len & 0xFF)
        buf.append((pay_len >> 8) & 0xFF)
        buf.extend(payload)
        return bytes(buf)

    @classmethod
    def encode(cls, message: OpoMessage, budget: int = DEFAULT_BUDGET) -> list[bytes]:
        """Encode a message into one whole frame or multiple slices if it exceeds budget."""
        pay_len = len(message.payload)
        msg = bytearray(5 + pay_len)
        msg[0] = message.cmd & 0xFF
        msg[1] = (message.cmd >> 8) & 0xFF
        msg[2] = message.seq & 0xFF
        msg[3] = pay_len & 0xFF
        msg[4] = (pay_len >> 8) & 0xFF
        msg[5:] = message.payload

        if cls._whole_frame_size(len(msg)) <= budget:
            return [cls._build_slice_frame(0, None, msg, 0, len(msg))]

        per_slice = 1
        for s in range(budget, 0, -1):
            if cls._slice_frame_size(s) <= budget:
                per_slice = s
                break

        count = (len(msg) + per_slice - 1) // per_slice
        frames: list[bytes] = []
        for i in range(count):
            start = i * per_slice
            end = min(len(msg), start + per_slice)
            slice_type = 1 if i == 0 else (3 if i == count - 1 else 2)
            frames.append(cls._build_slice_frame(slice_type, i & 0xFF, msg, start, end))
        return frames

    @staticmethod
    def _leb128_size(length: int) -> int:
        if length < (1 << 7):
            return 1
        if length < (1 << 14):
            return 2
        return 3

    @classmethod
    def _whole_frame_size(cls, msg_len: int) -> int:
        return 1 + cls._leb128_size(2 + msg_len) + 2 + msg_len

    @classmethod
    def _slice_frame_size(cls, slice_len: int) -> int:
        return 1 + cls._leb128_size(3 + slice_len) + 3 + slice_len

    @staticmethod
    def _write_leb128(dst: bytearray, value: int) -> None:
        v = value
        while True:
            b = v & 0x7F
            v >>= 7
            dst.append((b | 0x80) if v else b)
            if v == 0:
                break

    @classmethod
    def _build_slice_frame(
        cls, slice_flag: int, fsn: int | None, data: bytes | bytearray, start: int, end: int
    ) -> bytes:
        length = 2 + (1 if fsn is not None else 0) + (end - start)
        buf = bytearray([cls.START_BYTE])
        cls._write_leb128(buf, length)
        buf.append(slice_flag & 0xFF)
        buf.append(0x00)
        if fsn is not None:
            buf.append(fsn & 0xFF)
        buf.extend(data[start:end])
        return bytes(buf)


class OpoPacketFramer:
    """Stream reassembler that accumulates RFCOMM byte chunks into complete OpoMessages."""

    def __init__(self) -> None:
        self._pending = bytearray()
        self._slice_accum: bytearray | None = None

    def push(self, chunk: bytes | bytearray | memoryview) -> list[DecodedFrame]:
        self._pending.extend(chunk)
        output: list[DecodedFrame] = []

        while self._pending:
            start = self._pending.find(OpoWire.START_BYTE)
            if start < 0:
                self._pending.clear()
                break
            if start > 0:
                del self._pending[:start]

            parsed_len = self.try_read_leb128(self._pending)
            if parsed_len is None:
                if len(self._pending) >= 4:
                    del self._pending[0]
                    continue
                break

            total_len, len_bytes = parsed_len
            frame_len = 1 + len_bytes + total_len
            if total_len < 4 or frame_len > OpoWire.MAX_FRAME_BYTES:
                del self._pending[0]
                continue

            if len(self._pending) < frame_len:
                break

            raw_frame = bytes(self._pending[:frame_len])
            del self._pending[:frame_len]

            body_offset = 1 + len_bytes
            slice_flag = raw_frame[body_offset]
            slice_kind = slice_flag & 0x03

            if slice_kind == 0:
                if total_len < 7:
                    continue
                msg = self._parse_body(raw_frame[body_offset + 2 :])
                if msg is not None:
                    output.append(DecodedFrame(msg, raw_frame))
            else:
                if total_len < 3:
                    continue
                part = raw_frame[body_offset + 3 :]
                if slice_kind == 1:
                    self._slice_accum = bytearray(part)
                elif self._slice_accum is not None:
                    self._slice_accum.extend(part)
                    if slice_kind == 3:
                        joined = bytes(self._slice_accum)
                        self._slice_accum = None
                        msg = self._parse_body(joined)
                        if msg is not None:
                            output.append(DecodedFrame(msg, raw_frame))

        return output

    @staticmethod
    def try_read_leb128(buf: bytes | bytearray) -> tuple[int, int] | None:
        value = 0
        limit = min(len(buf), 4)
        for i in range(1, limit):
            b = buf[i]
            value |= (b & 0x7F) << (7 * (i - 1))
            if (b & 0x80) == 0:
                return value, i
        return None

    @staticmethod
    def _parse_body(body: bytes) -> OpoMessage | None:
        if len(body) < 5:
            return None
        cmd = body[0] | (body[1] << 8)
        seq = body[2]
        declared_len = body[3] | (body[4] << 8)
        available = len(body) - 5
        take = min(declared_len, available)
        payload = bytes(body[5 : 5 + take])
        return OpoMessage(cmd, seq, payload)
