"""Clean-room L2CAP SDP (PSM 1) client & Data Element parser for RFCOMM channel resolution."""

from __future__ import annotations

import socket
import struct
import uuid as uuid_lib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SdpServiceInfo:
    uuid: str
    channel: int
    service_name: str | None = None


def _parse_data_element(buf: bytes, offset: int) -> tuple[Any, int]:
    """Parse one Bluetooth SDP Data Element starting at offset. Returns (value, next_offset)."""
    if offset >= len(buf):
        raise ValueError("Unexpected end of SDP buffer")

    header = buf[offset]
    de_type = (header >> 3) & 0x1F
    size_desc = header & 0x07
    pos = offset + 1

    if de_type == 0:  # Nil
        return None, pos

    if size_desc == 0:
        size = 1
    elif size_desc == 1:
        size = 2
    elif size_desc == 2:
        size = 4
    elif size_desc == 3:
        size = 8
    elif size_desc == 4:
        size = 16
    elif size_desc == 5:
        if pos + 1 > len(buf):
            raise ValueError("Truncated SDP 1-byte length")
        size = buf[pos]
        pos += 1
    elif size_desc == 6:
        if pos + 2 > len(buf):
            raise ValueError("Truncated SDP 2-byte length")
        size = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
    else:  # size_desc == 7
        if pos + 4 > len(buf):
            raise ValueError("Truncated SDP 4-byte length")
        size = struct.unpack_from(">I", buf, pos)[0]
        pos += 4

    end = pos + size
    if end > len(buf):
        raise ValueError(f"Truncated SDP payload: need {end}, have {len(buf)}")

    raw = buf[pos:end]
    if de_type == 1:  # Unsigned int
        return int.from_bytes(raw, "big", signed=False), end
    if de_type == 2:  # Signed int
        return int.from_bytes(raw, "big", signed=True), end
    if de_type == 3:  # UUID
        if len(raw) == 2:
            val16 = int.from_bytes(raw, "big")
            return f"0000{val16:04x}-0000-1000-8000-00805f9b34fb", end
        if len(raw) == 4:
            val32 = int.from_bytes(raw, "big")
            return f"{val32:08x}-0000-1000-8000-00805f9b34fb", end
        if len(raw) == 16:
            return str(uuid_lib.UUID(bytes=raw)), end
        return raw.hex(), end
    if de_type == 4:  # Text string
        return raw.decode("utf-8", errors="replace").rstrip("\x00"), end
    if de_type == 5:  # Boolean
        return bool(raw[0]) if raw else False, end
    if de_type in (6, 7):  # Data Element Sequence / Alternative
        items: list[Any] = []
        cur = pos
        while cur < end:
            item, cur = _parse_data_element(buf, cur)
            items.append(item)
        return items, end
    if de_type == 8:  # URL
        return raw.decode("utf-8", errors="replace"), end
    return raw, end


def parse_sdp_records_for_rfcomm(attr_lists_bytes: bytes) -> list[tuple[int, str | None]]:
    """Parse an SDP AttributeLists byte blob and return [(rfcomm_channel, service_name), ...]."""
    if not attr_lists_bytes:
        return []
    root, _ = _parse_data_element(attr_lists_bytes, 0)
    if not isinstance(root, list):
        return []

    found: list[tuple[int, str | None]] = []
    for record in root:
        if not isinstance(record, list):
            continue
        channel: int | None = None
        service_name: str | None = None

        i = 0
        while i + 1 < len(record):
            attr_id = record[i]
            attr_val = record[i + 1]
            i += 2

            if attr_id == 0x0004 and isinstance(attr_val, list):  # ProtocolDescriptorList
                for proto in attr_val:
                    if isinstance(proto, list) and len(proto) >= 2:
                        proto_uuid = str(proto[0]).lower()
                        if proto_uuid.startswith("00000003-") and isinstance(proto[1], int):
                            channel = proto[1]
            elif attr_id == 0x0100 and isinstance(attr_val, str):  # ServiceName
                service_name = attr_val

        if channel is not None and 1 <= channel <= 30:
            found.append((channel, service_name))
    return found


def query_sdp_rfcomm(mac: str, service_uuid: str, timeout: float = 3.5) -> SdpServiceInfo | None:
    """Query a paired/connected Bluetooth Classic device via L2CAP PSM 1 for an RFCOMM channel."""
    af_bt = getattr(socket, "AF_BLUETOOTH", None)
    bt_l2cap = getattr(socket, "BTPROTO_L2CAP", None)
    if af_bt is None or bt_l2cap is None:
        return None

    uid = uuid_lib.UUID(service_uuid)
    search_pat = b"\x35\x11\x1c" + uid.bytes  # Sequence(UUID128)
    attr_id_list = b"\x35\x05\x0a\x00\x00\xff\xff"  # Sequence(uint32 range 0x0000..0xFFFF)

    sock = socket.socket(af_bt, socket.SOCK_SEQPACKET, bt_l2cap)
    sock.settimeout(timeout)
    try:
        sock.connect((mac, 1))
        attr_blob = bytearray()
        cont_state = b"\x00"
        tx_id = 1

        for _ in range(8):  # guard against infinite continuation loops
            params = search_pat + struct.pack(">H", 0x0800) + attr_id_list + cont_state
            pdu = struct.pack(">BHH", 0x06, tx_id, len(params)) + params
            tx_id += 1
            sock.send(pdu)

            resp = sock.recv(4096)
            if len(resp) < 7 or resp[0] != 0x07:
                break
            byte_count = struct.unpack_from(">H", resp, 5)[0]
            list_start = 7
            list_end = list_start + byte_count
            if list_end >= len(resp):
                break
            attr_blob.extend(resp[list_start:list_end])
            cont_len = resp[list_end]
            if cont_len == 0 or list_end + 1 + cont_len > len(resp):
                break
            cont_state = bytes([cont_len]) + resp[list_end + 1 : list_end + 1 + cont_len]

        records = parse_sdp_records_for_rfcomm(bytes(attr_blob))
        if records:
            chan, name = records[0]
            return SdpServiceInfo(uuid=str(uid), channel=chan, service_name=name)
        return None
    finally:
        try:
            sock.close()
        except OSError:
            pass


def resolve_rfcomm_channel(mac: str, uuid_candidates: tuple[str, ...]) -> SdpServiceInfo | None:
    """Resolve the first matching vendor SPP RFCOMM channel via L2CAP SDP."""
    for uid in uuid_candidates:
        try:
            info = query_sdp_rfcomm(mac, uid)
            if info is not None:
                return info
        except OSError:
            continue
    return None
