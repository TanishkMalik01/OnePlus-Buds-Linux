"""Device capability metadata and live state snapshot models for OPOv1 buds."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True, slots=True)
class AncModeOption:
    key: str
    label: str
    bit: int
    category: str


@dataclass(frozen=True, slots=True)
class EqPresetOption:
    id: int
    name: str


@dataclass(frozen=True, slots=True)
class FeatureMeta:
    id: int
    key: str
    title: str
    description: str
    experimental: bool = False


@dataclass(frozen=True, slots=True)
class GestureActionMeta:
    func: int
    label: str


@dataclass(frozen=True, slots=True)
class GestureRowMeta:
    act: int
    key: str
    label: str
    options: list[GestureActionMeta]


class AncPacketKind(str, Enum):
    MODE = "Mode"
    HOLD_CYCLE = "HoldCycle"
    SMART_LEVEL = "SmartLevel"


@dataclass(frozen=True, slots=True)
class AncPacketInfo:
    kind: AncPacketKind
    arg: int
    mask: int


@dataclass(frozen=True, slots=True)
class BatteryCell:
    level: int
    charging: bool


@dataclass(frozen=True, slots=True)
class BatteryState:
    left: BatteryCell | None = None
    right: BatteryCell | None = None
    case: BatteryCell | None = None


@dataclass(frozen=True, slots=True)
class WearState:
    left: int | None = None
    right: int | None = None
    case: int | None = None


@dataclass(frozen=True, slots=True)
class EqBand:
    freq: int
    gain: int


@dataclass(frozen=True, slots=True)
class CustomEqPreset:
    id: int
    name: str
    selected: bool
    min_db: int
    max_db: int
    bands: list[EqBand]


@dataclass(frozen=True, slots=True)
class BassWaveState:
    min: int
    max: int
    level: int


@dataclass(frozen=True, slots=True)
class GestureBinding:
    dev: int
    button: int
    act: int
    func: int


@dataclass(frozen=True, slots=True)
class PairedDeviceInfo:
    mac: str
    name: str
    connected: bool
    this_host: bool
    primary_audio: bool
    playing: bool
    raw_flags: int


@dataclass(frozen=True, slots=True)
class PacketLogEntry:
    id: int
    timestamp: str
    dir: str
    command: str
    length: int
    hex: str
    summary: str


class DeviceProfile:
    """Device capability profile metadata for OPOv1 RFCOMM compatible buds."""

    DEFAULT_PRODUCT_ID = "064414"

    STATUS_QUERY_IDS = bytes([0x05, 0x04, 0x0B, 0x0C, 0x11, 0x18, 0x06, 0x1B, 0x1D])

    DEFAULT_CUSTOM_EQ_FREQS = [62, 250, 1000, 4000, 8000, 16000]

    ANC_OPTIONS: list[AncModeOption] = [
        AncModeOption("off", "Off", 0, "top"),
        AncModeOption("transparency", "Transparency", 2, "top"),
        AncModeOption("anc_smart", "Auto / Smart", 7, "anc"),
        AncModeOption("anc_deep", "Deep (High)", 4, "anc"),
        AncModeOption("anc_medium", "Moderate", 5, "anc"),
        AncModeOption("anc_light", "Mild (Low)", 6, "anc"),
    ]

    ANC_BIT_TO_MODE: dict[int, str] = {
        0: "off",
        3: "off",
        2: "transparency",
        8: "transparency",
        1: "anc_deep",
        4: "anc_deep",
        5: "anc_medium",
        6: "anc_light",
        7: "anc_smart",
    }

    HOLD_CYCLE_OPTIONS: list[AncModeOption] = [
        AncModeOption("off", "Off", 0, "hold"),
        AncModeOption("anc", "Noise Cancellation", 1, "hold"),
        AncModeOption("transparency", "Transparency", 2, "hold"),
    ]

    BUILT_IN_EQ_PRESETS: list[EqPresetOption] = [
        EqPresetOption(3, "Balanced"),
        EqPresetOption(4, "Clear Vocals"),
        EqPresetOption(5, "Bass"),
    ]

    FEATURES: list[FeatureMeta] = [
        FeatureMeta(0x04, "wearDetection", "In-Ear Wear Detection", "Automatically pause/resume audio when earbuds are removed or inserted."),
        FeatureMeta(0x06, "gameMode", "Game Mode (Low Latency)", "Reduces Bluetooth audio latency during gaming or video playback."),
        FeatureMeta(0x11, "dualConnection", "Dual Connection", "Stay connected to two Bluetooth devices simultaneously (e.g., laptop + phone)."),
        FeatureMeta(0x1D, "bassWave", "BassWave Enhancement", "Dynamic low-frequency enhancement (-10 to +10 intensity)."),
        FeatureMeta(0x0C, "personalAnc", "Personalized Noise Cancellation", "Apply your saved ear-canal acoustic ANC calibration."),
        FeatureMeta(0x0B, "goldenSound", "Golden Sound", "Enable personalized hearing compensation profile."),
        FeatureMeta(0x18, "hiRes", "Hi-Res Audio Mode", "Switches higher bitrate flag (Linux PipeWire uses AAC/SBC/LDAC depending on adapter & buds).", True),
        FeatureMeta(0x1B, "spatial", "3D Spatial Audio", "Hardware spatial flag (some models restrict spatial rendering to proprietary companion phones).", True),
    ]

    GESTURE_FUNC_NAMES: dict[int, str] = {
        0x00: "None",
        0x01: "Play / Pause",
        0x03: "Voice Assistant",
        0x05: "Previous Track",
        0x06: "Next Track",
        0x08: "Noise Control Cycle",
        0x0B: "Volume Up",
        0x0C: "Volume Down",
        0x0D: "Switch Device",
        0x11: "Game Mode",
        0x1C: "Decline Call",
        0x1D: "Answer / End Call",
    }

    PRIMARY_GESTURES: list[GestureRowMeta] = [
        GestureRowMeta(1, "single", "Single Tap", [
            GestureActionMeta(0x00, "None"),
            GestureActionMeta(0x01, "Play / Pause"),
        ]),
        GestureRowMeta(2, "double", "Double Tap", [
            GestureActionMeta(0x00, "None"),
            GestureActionMeta(0x01, "Play / Pause"),
            GestureActionMeta(0x05, "Previous Track"),
            GestureActionMeta(0x06, "Next Track"),
            GestureActionMeta(0x03, "Voice Assistant"),
            GestureActionMeta(0x11, "Game Mode"),
        ]),
        GestureRowMeta(3, "triple", "Triple Tap", [
            GestureActionMeta(0x00, "None"),
            GestureActionMeta(0x05, "Previous Track"),
            GestureActionMeta(0x06, "Next Track"),
            GestureActionMeta(0x03, "Voice Assistant"),
            GestureActionMeta(0x11, "Game Mode"),
        ]),
        GestureRowMeta(4, "hold", "Touch & Hold", [
            GestureActionMeta(0x08, "Noise Control Cycle"),
        ]),
        GestureRowMeta(6, "extra_long", "Long Hold (3s)", [
            GestureActionMeta(0x00, "None"),
            GestureActionMeta(0x0B, "Volume Up"),
            GestureActionMeta(0x0C, "Volume Down"),
        ]),
    ]

    @classmethod
    def resolve_anc_mode_key(cls, mask: int) -> str | None:
        if mask == 0:
            return None
        bit = (mask & -mask).bit_length() - 1
        return cls.ANC_BIT_TO_MODE.get(bit, f"unknown_0x{mask:X}")

    @staticmethod
    def describe_wear_state(st: int | None) -> str:
        if st is None:
            return "Unknown"
        if st == 0:
            return "In Case (Closed)"
        if st in (1, 5):
            return "Out of Case"
        if st in (3, 7):
            return "In Ear"
        if st == 4:
            return "In Case"
        return f"State {st}"

    @classmethod
    def build_profile_meta(cls) -> dict[str, Any]:
        return {
            "modelName": "OneMinus + Buds",
            "productId": cls.DEFAULT_PRODUCT_ID,
            "ancOptions": [asdict(o) for o in cls.ANC_OPTIONS],
            "holdCycleOptions": [asdict(o) for o in cls.HOLD_CYCLE_OPTIONS],
            "builtInEqPresets": [asdict(o) for o in cls.BUILT_IN_EQ_PRESETS],
            "eqFreqs": list(cls.DEFAULT_CUSTOM_EQ_FREQS),
            "customEqMin": -6,
            "customEqMax": 6,
            "customEqLimit": 3,
            "features": [
                {
                    "id": f"0x{f.id:02X}",
                    "idNum": f.id,
                    "key": f.key,
                    "title": f.title,
                    "description": f.description,
                    "experimental": f.experimental,
                }
                for f in cls.FEATURES
            ],
            "primaryGestures": [
                {
                    "act": g.act,
                    "key": g.key,
                    "label": g.label,
                    "options": [{"func": o.func, "label": o.label} for o in g.options],
                }
                for g in cls.PRIMARY_GESTURES
            ],
            "gestureFuncNames": {str(k): v for k, v in cls.GESTURE_FUNC_NAMES.items()},
        }


@dataclass
class BudsSnapshot:
    connected: bool = False
    connecting: bool = False
    status_text: str = "Waiting for earbuds"
    error_text: str | None = None
    device_name: str = "OneMinus + Buds"
    device_mac: str = ""
    product_id: str | None = None
    firmware: str | None = None
    bitmap_hex: str | None = None
    supported_commands: list[str] = field(default_factory=list)
    rfcomm_channel: int | None = None
    rfcomm_uuid: str | None = None

    battery: BatteryState | None = None
    last_known_case_percent: int | None = None
    wear: WearState | None = None
    left_wear_label: str = "Unknown"
    right_wear_label: str = "Unknown"
    case_wear_label: str = "Unknown"

    anc_mode: str | None = None
    anc_hold_mask: int | None = None
    anc_hold_modes: list[str] = field(default_factory=list)
    anc_smart_level: str | None = None

    active_eq_id: int | None = None
    custom_eqs: list[CustomEqPreset] = field(default_factory=list)
    bass_wave: BassWaveState = field(default_factory=lambda: BassWaveState(-10, 10, 0))

    features: dict[str, bool] = field(default_factory=dict)
    gestures: list[GestureBinding] = field(default_factory=list)
    paired_devices: list[PairedDeviceInfo] = field(default_factory=list)
    fit_test_summary: str | None = None
    find_ring_active: bool = False

    recent_packets: list[PacketLogEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize snapshot into camelCase JSON compatible with the dashboard UI."""
        def _cell(c: BatteryCell | None) -> dict[str, Any] | None:
            return {"level": c.level, "charging": c.charging} if c is not None else None

        battery_dict = None
        if self.battery is not None:
            battery_dict = {
                "left": _cell(self.battery.left),
                "right": _cell(self.battery.right),
                "case": _cell(self.battery.case),
            }

        wear_dict = None
        if self.wear is not None:
            wear_dict = {
                "left": self.wear.left,
                "right": self.wear.right,
                "case": self.wear.case,
            }

        return {
            "connected": self.connected,
            "connecting": self.connecting,
            "statusText": self.status_text,
            "errorText": self.error_text,
            "deviceName": self.device_name,
            "deviceMac": self.device_mac,
            "productId": self.product_id,
            "firmware": self.firmware,
            "bitmapHex": self.bitmap_hex,
            "supportedCommands": list(self.supported_commands),
            "rfcommChannel": self.rfcomm_channel,
            "rfcommUuid": self.rfcomm_uuid,
            "battery": battery_dict,
            "lastKnownCasePercent": self.last_known_case_percent,
            "wear": wear_dict,
            "leftWearLabel": self.left_wear_label,
            "rightWearLabel": self.right_wear_label,
            "caseWearLabel": self.case_wear_label,
            "ancMode": self.anc_mode,
            "ancHoldMask": self.anc_hold_mask,
            "ancHoldModes": list(self.anc_hold_modes),
            "ancSmartLevel": self.anc_smart_level,
            "activeEqId": self.active_eq_id,
            "customEqs": [
                {
                    "id": eq.id,
                    "name": eq.name,
                    "selected": eq.selected,
                    "minDb": eq.min_db,
                    "maxDb": eq.max_db,
                    "bands": [{"freq": b.freq, "gain": b.gain} for b in eq.bands],
                }
                for eq in self.custom_eqs
            ],
            "bassWave": {
                "min": self.bass_wave.min,
                "max": self.bass_wave.max,
                "level": self.bass_wave.level,
            },
            "features": dict(self.features),
            "gestures": [
                {"dev": g.dev, "button": g.button, "act": g.act, "func": g.func}
                for g in self.gestures
            ],
            "pairedDevices": [
                {
                    "mac": d.mac,
                    "name": d.name,
                    "connected": d.connected,
                    "thisHost": d.this_host,
                    "primaryAudio": d.primary_audio,
                    "playing": d.playing,
                    "rawFlags": d.raw_flags,
                }
                for d in self.paired_devices
            ],
            "fitTestSummary": self.fit_test_summary,
            "findRingActive": self.find_ring_active,
            "recentPackets": [
                {
                    "id": p.id,
                    "timestamp": p.timestamp,
                    "dir": p.dir,
                    "command": p.command,
                    "length": p.length,
                    "hex": p.hex,
                    "summary": p.summary,
                }
                for p in self.recent_packets
            ],
            "profileMeta": DeviceProfile.build_profile_meta(),
        }
