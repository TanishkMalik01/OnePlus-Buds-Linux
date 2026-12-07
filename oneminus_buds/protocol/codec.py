"""Pure protocol constants, packet builders, and payload parsers for OPOv1 RFCOMM earbuds."""

from __future__ import annotations

from .models import (
    AncPacketInfo,
    AncPacketKind,
    BassWaveState,
    BatteryCell,
    BatteryState,
    CustomEqPreset,
    EqBand,
    GestureBinding,
    PairedDeviceInfo,
    WearState,
)
from .wire import OpoMessage


def _s8(b: int) -> int:
    return b - 256 if b >= 128 else b


def _u8(v: int) -> int:
    return v & 0xFF


class OpoCodec:
    """Constants, parsers, and payload builders for OPOv1 RFCOMM framing."""

    SPP_UUID_FALLBACK = "0000079a-d102-11e1-9b23-00025b00a5a5"
    SPP_UUID_PRIMARY = "00001107-d102-11e1-9b23-00025b00a5a5"
    SPP_UUID_PLAIN = "00001101-0000-1000-8000-00805f9b34fb"

    VENDOR_UUIDS = (SPP_UUID_FALLBACK, SPP_UUID_PRIMARY)
    CONNECT_UUID_CANDIDATES = (SPP_UUID_FALLBACK, SPP_UUID_PRIMARY, SPP_UUID_PLAIN)

    # Queries
    CMD_HANDSHAKE = 0x0100
    CMD_QUERY_PRODUCT_ID = 0x0103
    CMD_QUERY_FIRMWARE = 0x0105
    CMD_QUERY_BATTERY = 0x0106
    CMD_QUERY_KEY_FUNCTION = 0x0108
    CMD_QUERY_WEARING = 0x0109
    CMD_QUERY_ANC = 0x010C
    CMD_QUERY_STATUS = 0x010D
    CMD_QUERY_EQ = 0x010F
    CMD_QUERY_DEVICES = 0x0112
    CMD_QUERY_CODEC = 0x0114
    CMD_QUERY_PERSONAL_NOISE = 0x011A
    CMD_QUERY_EQ_ALL = 0x0122
    CMD_QUERY_CODEC_LIST = 0x0123
    CMD_QUERY_BASS_WAVE = 0x0124
    CMD_QUERY_SPATIAL_TYPE = 0x012A
    CMD_QUERY_GAME_SOUND = 0x012B
    CMD_QUERY_ALERT_VOLUME = 0x0130
    CMD_QUERY_PREFERRED = 0x0132
    CMD_QUERY_TAP_LEVEL = 0x0133

    # Events & registrations
    CMD_QUERY_BROADCAST = 0x0200
    CMD_REGISTER_ONE = 0x0201
    CMD_ACTIVE_REPORT = 0x0204
    CMD_REGISTER_NOTIFY = 0x0205

    # Writes
    CMD_FIND_BUDS = 0x0400
    CMD_SET_KEY_FUNCTION = 0x0401
    CMD_SET_FEATURE = 0x0403
    CMD_SET_ANC = 0x0404
    CMD_FIT_TEST = 0x0405
    CMD_SET_EQ = 0x0406
    CMD_PERSONAL_NOISE = 0x0412
    CMD_DUAL_FOLLOWUP = 0x0413
    CMD_SAVE_CUSTOM_EQ = 0x0418
    CMD_SET_BASS_WAVE = 0x041B
    CMD_SET_SPATIAL_TYPE = 0x0422
    CMD_SET_ALERT_VOLUME = 0x0427
    CMD_MULTI_CONNECT = 0x0429
    CMD_SET_TAP_LEVEL = 0x042D

    # Buds-originated requests / pushes
    REQ_TIME = 0x0500
    PUSH_FEATURE = 0x0503
    PUSH_EQ = 0x0504
    PUSH_CUSTOM_EQ = 0x0506
    REQ_APP_LIST = 0x050C
    PUSH_SPATIAL = 0x0510
    REQ_CAPABILITIES = 0x051C
    REQ_SPATIAL_MODE = 0x051D

    # Fixed sequences for battery and wear
    SEQ_BATTERY = 0xF0
    SEQ_WEARING = 0xF2

    # 0x0204 push subtypes
    EVT_BATTERY = 0x01
    EVT_WEARING = 0x02
    EVT_ANC = 0x03
    EVT_FIT_TEST = 0x04
    EVT_GAME_MODE = 0x05
    EVT_DEVICES = 0x06
    EVT_PERSONAL_NOISE = 0x0B
    EVT_PUBLIC = 0x0F
    EVT_GESTURE = 0xF1

    BITMAP_BITS: tuple[tuple[int, ...], ...] = (
        (0x0105,),
        (0x0106,),
        (0x0107,),
        (0x0108, 0x0401, 0x0416),
        (0x0109,),
        (0x0400,),
        (0x0402,),
        (0x0403,),
        (0x010C, 0x0404),
        (0x0405,),
        (0x0406, 0x010F),
        (0x0407,),
        (),
        (0x0408,),
        (0x0409,),
        (),
        (),
        (0x0114,),
        (),
        (0x040E, 0x040D, 0x0115, 0x0116),
        (0x040F,),
        (0x0410, 0x0119),
        (0x0205,),
        (0x0F00,),
        (),
        (0x0118, 0x0411),
        (0x011A, 0x0412),
        (0x011C, 0x0413),
        (),
        (0x0112, 0x040B),
        (0x011E, 0x011F, 0x0415),
        (0x040D,),
        (),
        (0x0121, 0x0417),
        (0x0122, 0x0418),
        (0x0419,),
        (0x011D, 0x0414),
        (0x0123, 0x041A),
        (0x0124, 0x041B),
        (0x0125, 0x041C, 0x0127, 0x041D, 0x041F),
        (0x0421, 0x0023, 0x0024, 0x0022, 0x0126, 0x0129),
        (0xEF01,),
        (0xEF02,),
        (0xEF03, 0x041E),
        (0x0420,),
        (0x001C,),
        (),
        (0x0422, 0x012A),
        (0xEF04,),
        (0x0423, 0x012B),
        (),
        (0x0424,),
        (0xEF06,),
        (),
        (0x012C,),
        (0x0425, 0x012E, 0x0426),
        (0x012F,),
        (0x0427, 0x0130),
        (0x0131, 0x0428),
        (0x0429, 0x0132),
        (0x0014,),
        (0x042D, 0x0133),
        (0x042E,),
        (0xEF07,),
        (0xEF08, 0x0136, 0x0433),
        (0xEF09,),
        (0x0431, 0x0134),
        (0x0432, 0x0135, 0x0435),
        (0x0117,),
    )

    ALWAYS_SUPPORTED_COMMANDS: tuple[int, ...] = (
        0x0100, 0x0101, 0x0102, 0x0103, 0x0104, 0x0106, 0x010B, 0x010D, 0x0F00, 0x0F03, 0x0F04
    )

    COMMAND_DESCRIPTIONS: dict[int, str] = {
        0x0100: "Handshake / Bitmap",
        0x8100: "Handshake / Bitmap",
        0x0103: "Product ID",
        0x8103: "Product ID",
        0x0105: "Firmware Version",
        0x8105: "Firmware Version",
        0x0106: "Battery Query",
        0x8106: "Battery Query",
        0x0108: "Key Functions Read",
        0x8108: "Key Functions Read",
        0x0109: "Wearing / Case Status",
        0x8109: "Wearing / Case Status",
        0x010C: "ANC Mode / Hold Cycle",
        0x810C: "ANC Mode / Hold Cycle",
        0x010D: "Feature Switches",
        0x810D: "Feature Switches",
        0x010F: "Active EQ Preset",
        0x810F: "Active EQ Preset",
        0x0112: "Paired Devices",
        0x8112: "Paired Devices",
        0x011A: "Personalized ANC Stored",
        0x811A: "Personalized ANC Stored",
        0x0122: "Custom EQ List",
        0x8122: "Custom EQ List",
        0x0124: "BassWave Level",
        0x8124: "BassWave Level",
        0x0200: "Broadcast Event Codes",
        0x8200: "Broadcast Event Codes",
        0x0204: "Buds Push Event",
        0x0205: "Subscribe Notifications",
        0x8205: "Subscribe Notifications",
        0x0400: "Find My Earbuds",
        0x8400: "Find My Earbuds",
        0x0401: "Set Key Functions",
        0x8401: "Set Key Functions",
        0x0403: "Set Feature Switch",
        0x8403: "Set Feature Switch",
        0x0404: "Set ANC / Hold Cycle",
        0x8404: "Set ANC / Hold Cycle",
        0x0405: "Earbud Fit Test",
        0x8405: "Earbud Fit Test",
        0x0406: "Select Built-in EQ",
        0x8406: "Select Built-in EQ",
        0x0412: "Personalized ANC Action",
        0x8412: "Personalized ANC Action",
        0x0413: "Dual Connection Follow-up",
        0x8413: "Dual Connection Follow-up",
        0x0418: "Save/Create/Delete Custom EQ",
        0x8418: "Save/Create/Delete Custom EQ",
        0x041B: "Set BassWave Level",
        0x841B: "Set BassWave Level",
        0x0429: "Dual Device Action",
        0x8429: "Dual Device Action",
        0x0500: "Time Sync",
        0x8500: "Time Sync",
        0x0503: "Feature Switch Push",
        0x0504: "EQ Preset Push",
        0x0506: "Custom EQ List Push",
        0x051C: "Capabilities Request",
        0x051D: "Spatial Mode Request",
    }

    @classmethod
    def parse_bitmap(cls, payload: bytes) -> set[int] | None:
        if len(payload) < 2 or payload[0] != 0x00:
            return None
        supported = set(cls.ALWAYS_SUPPORTED_COMMANDS)
        for bit, cmds in enumerate(cls.BITMAP_BITS):
            idx = 1 + bit // 8
            if idx < len(payload) and ((payload[idx] >> (bit % 8)) & 1) == 1:
                supported.update(cmds)
        return supported

    @staticmethod
    def parse_product_id(payload: bytes) -> str | None:
        if len(payload) < 4 or payload[0] != 0x00:
            return None
        pid = payload[1] | (payload[2] << 8) | (payload[3] << 16)
        if 0x100100 <= pid <= 0x100102:
            folded = 0x060414
        elif 0x100200 <= pid <= 0x100202:
            folded = 0x060814
        elif 0x108100 <= pid <= 0x108102:
            folded = 0x068414
        elif 0x108200 <= pid <= 0x108202:
            folded = 0x068814
        else:
            folded = pid
        return f"{folded:06X}"

    @staticmethod
    def parse_firmware(payload: bytes) -> str | None:
        if len(payload) < 2 or payload[0] != 0x00:
            return None
        raw = payload[2:].decode("utf-8", errors="replace")
        parts = [p.strip() for p in raw.split(",")]
        versions: list[str] = []
        i = 0
        while i + 2 < len(parts):
            try:
                if int(parts[i + 1]) == 2:
                    versions.append(parts[i + 2])
            except ValueError:
                pass
            i += 3
        return ".".join(versions) if versions else raw

    @classmethod
    def parse_battery_payload(cls, payload: bytes, is_active_push: bool) -> BatteryState | None:
        if len(payload) < 2:
            return None
        if is_active_push:
            if payload[0] != cls.EVT_BATTERY:
                return None
        elif payload[0] != 0x00:
            return None

        count = payload[1]
        if count == 0 or len(payload) < 2 + count * 2:
            return None

        left = right = case_cell = None
        for i in range(count):
            part = payload[2 + i * 2]
            raw = payload[3 + i * 2]
            level = raw & 0x7F
            charging = (raw & 0x80) != 0
            cell = None if level == 0 else BatteryCell(level, charging)
            if part == 1:
                left = cell
            elif part == 2:
                right = cell
            elif part == 3:
                case_cell = cell
        return BatteryState(left, right, case_cell)

    @classmethod
    def parse_wearing_payload(cls, payload: bytes, is_active_push: bool) -> WearState | None:
        if is_active_push:
            if len(payload) < 2 or payload[0] != cls.EVT_WEARING:
                return None
            return cls._try_parse_wear_pairs(payload, 1)
        res = cls._try_parse_wear_pairs(payload, 0)
        return res if res is not None else cls._try_parse_wear_pairs(payload, 1)

    @staticmethod
    def _try_parse_wear_pairs(payload: bytes, offset: int) -> WearState | None:
        if len(payload) < offset + 3:
            return None
        count = payload[offset]
        if count <= 0 or count > 8 or len(payload) < offset + 1 + count * 2:
            return None

        left = right = box = None
        for i in range(count):
            comp = payload[offset + 1 + i * 2]
            raw = payload[offset + 2 + i * 2]
            if not (1 <= comp <= 3) or raw > 15:
                return None
            st = raw & 0x07
            if comp == 1:
                left = st
            elif comp == 2:
                right = st
            elif comp == 3:
                box = st
        if left is None and right is None and box is None:
            return None
        return WearState(left, right, box)

    @classmethod
    def parse_anc_data(cls, payload: bytes, offset: int) -> AncPacketInfo | None:
        if len(payload) - offset < 3:
            return None
        b0, b1 = payload[offset], payload[offset + 1]
        val = cls._read_le_n(payload, offset + 2)
        if b0 == 0x01 and b1 == 0x01:
            return AncPacketInfo(AncPacketKind.MODE, 0, val)
        if b0 == 0x02:
            return AncPacketInfo(AncPacketKind.HOLD_CYCLE, b1, val)
        if b0 == 0x04 and b1 == 0x01:
            return AncPacketInfo(AncPacketKind.SMART_LEVEL, 0, val)
        return None

    @staticmethod
    def parse_features(payload: bytes, has_status_byte: bool) -> dict[int, int] | None:
        start = 1 if has_status_byte else 0
        if has_status_byte and (len(payload) == 0 or payload[0] != 0x00):
            return None
        if len(payload) <= start:
            return None
        count = payload[start]
        out: dict[int, int] = {}
        for i in range(count):
            o = start + 1 + i * 2
            if o + 1 >= len(payload):
                break
            fid = payload[o]
            val = payload[o + 1]
            if fid != 0x00:
                out[fid] = val
        return out

    @staticmethod
    def parse_custom_eq_list(payload: bytes, has_status_byte: bool) -> list[CustomEqPreset] | None:
        o = 0
        if has_status_byte:
            if len(payload) < 2 or payload[0] != 0x00:
                return None
            o = 1
        if o >= len(payload):
            return None
        count = payload[o]
        o += 1
        out: list[CustomEqPreset] = []
        for _ in range(count):
            if o + 5 > len(payload):
                return None
            selected = payload[o] == 0x01
            min_db = _s8(payload[o + 1])
            max_db = _s8(payload[o + 2])
            eq_id = payload[o + 3]
            name_len = payload[o + 4]
            o += 5
            if o + name_len + 1 > len(payload):
                return None
            name = payload[o : o + name_len].decode("utf-8", errors="replace")
            o += name_len
            band_count = payload[o]
            o += 1
            if o + band_count * 3 > len(payload):
                return None
            bands: list[EqBand] = []
            for _b in range(band_count):
                freq = payload[o] | (payload[o + 1] << 8)
                gain = _s8(payload[o + 2])
                bands.append(EqBand(freq, gain))
                o += 3
            out.append(CustomEqPreset(eq_id, name, selected, min_db, max_db, bands))
        return out

    @staticmethod
    def parse_bass_wave(payload: bytes) -> BassWaveState | None:
        if len(payload) < 4 or payload[0] != 0x00:
            return None
        return BassWaveState(_s8(payload[1]), _s8(payload[2]), _s8(payload[3]))

    @staticmethod
    def parse_key_functions(payload: bytes) -> list[GestureBinding] | None:
        if len(payload) < 2 or payload[0] != 0x00:
            return None
        count = payload[1]
        out: list[GestureBinding] = []
        o = 2
        for _ in range(count):
            if o + 4 > len(payload):
                break
            out.append(GestureBinding(payload[o], payload[o + 1], payload[o + 2], payload[o + 3]))
            o += 4
        return out

    @staticmethod
    def parse_devices(payload: bytes, offset: int) -> list[PairedDeviceInfo] | None:
        if offset >= len(payload):
            return None
        count = payload[offset]
        i = offset + 1
        out: list[PairedDeviceInfo] = []
        for _ in range(count):
            if i + 10 > len(payload):
                return None
            mac_bytes = [payload[i + (5 - b)] for b in range(6)]
            mac_str = ":".join(f"{x:02X}" for x in mac_bytes)
            connected = payload[i + 7] == 0x02
            flags = payload[i + 8]
            name_len = payload[i + 9]
            if i + 10 + name_len > len(payload):
                return None
            name = payload[i + 10 : i + 10 + name_len].decode("utf-8", errors="replace").rstrip("\x00")
            out.append(
                PairedDeviceInfo(
                    mac=mac_str,
                    name=name,
                    connected=connected,
                    this_host=(flags & 0x01) != 0,
                    primary_audio=(flags & 0x02) != 0,
                    playing=(flags & 0x04) != 0,
                    raw_flags=flags,
                )
            )
            i += 10 + name_len
        return out

    @staticmethod
    def build_anc_set_payload(bit: int) -> bytes:
        arr = bytearray(2 + bit // 8 + 1)
        arr[0] = 0x01
        arr[1] = 0x01
        arr[2 + bit // 8] = 1 << (bit % 8)
        return bytes(arr)

    @staticmethod
    def build_hold_cycle_payload(mask: int, kind: int = 0x01) -> bytes:
        length = 4
        while length > 1 and ((mask >> ((length - 1) * 8)) & 0xFF) == 0:
            length -= 1
        arr = bytearray(2 + length)
        arr[0] = 0x02
        arr[1] = kind & 0xFF
        for i in range(length):
            arr[2 + i] = (mask >> (i * 8)) & 0xFF
        return bytes(arr)

    @staticmethod
    def build_custom_eq_payload(action: int, preset: CustomEqPreset) -> bytes:
        name_bytes = (preset.name or "Custom").encode("utf-8")[:32]
        out = bytearray([
            action & 0xFF,
            _u8(preset.min_db),
            _u8(preset.max_db),
            preset.id & 0xFF,
            len(name_bytes),
        ])
        out.extend(name_bytes)
        out.append(len(preset.bands) & 0xFF)
        for band in preset.bands:
            out.append(band.freq & 0xFF)
            out.append((band.freq >> 8) & 0xFF)
            gain = max(preset.min_db, min(preset.max_db, band.gain))
            out.append(_u8(gain))
        return bytes(out)

    @staticmethod
    def build_key_function_payload(entries: list[GestureBinding]) -> bytes:
        arr = bytearray(1 + len(entries) * 4)
        arr[0] = len(entries) & 0xFF
        for i, entry in enumerate(entries):
            o = 1 + i * 4
            arr[o] = entry.dev & 0xFF
            arr[o + 1] = entry.button & 0xFF
            arr[o + 2] = entry.act & 0xFF
            arr[o + 3] = entry.func & 0xFF
        return bytes(arr)

    @classmethod
    def build_answer_for_buds_request(cls, msg: OpoMessage, unix_seconds: int) -> OpoMessage | None:
        if (msg.cmd & 0x8000) != 0:
            return None
        body: bytes | None = None
        if msg.cmd == cls.REQ_TIME:
            body = bytes([
                0x00,
                unix_seconds & 0xFF,
                (unix_seconds >> 8) & 0xFF,
                (unix_seconds >> 16) & 0xFF,
                (unix_seconds >> 24) & 0xFF,
            ])
        elif msg.cmd == cls.REQ_APP_LIST:
            body = bytes([0x00, 0x01, 0x00])
        elif msg.cmd == cls.REQ_CAPABILITIES:
            body = bytes([0x00, 0x00, 0x00])
        elif msg.cmd == cls.REQ_SPATIAL_MODE:
            body = bytes([0x01])
        elif msg.cmd == cls.CMD_ACTIVE_REPORT and len(msg.payload) > 0 and msg.payload[0] == 0xF2:
            body = bytes([0x00, 0xF2])
        elif not cls._is_known_group((msg.cmd >> 8) & 0xFF):
            body = bytes([0x01])

        return None if body is None else OpoMessage(msg.cmd | 0x8000, msg.seq, body)

    @staticmethod
    def _is_known_group(hi: int) -> bool:
        return hi in (0x01, 0x02, 0x03, 0x04, 0x05, 0x0F)

    @staticmethod
    def _read_le_n(data: bytes, offset: int) -> int:
        val = 0
        end = min(len(data), offset + 4)
        for i in range(end - 1, offset - 1, -1):
            val = (val << 8) | data[i]
        return val

    @classmethod
    def describe_command(cls, cmd: int) -> str:
        return cls.COMMAND_DESCRIPTIONS.get(cmd, f"0x{cmd:04X}")
