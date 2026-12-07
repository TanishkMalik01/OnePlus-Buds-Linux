"""Per-application Left/Right ear audio routing via PipeWire / PulseAudio (pactl)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from dataclasses import asdict, dataclass
from typing import Any

LEFT_CHANNELS = {
    "front-left",
    "rear-left",
    "side-left",
    "front-left-of-center",
    "top-front-left",
    "top-rear-left",
    "left",
    "aux0",
}

RIGHT_CHANNELS = {
    "front-right",
    "rear-right",
    "side-right",
    "front-right-of-center",
    "top-front-right",
    "top-rear-right",
    "right",
    "aux1",
}

FRIENDLY_PROCESS_NAMES: dict[str, str] = {
    "firefox": "Mozilla Firefox",
    "firefox-esr": "Mozilla Firefox",
    "zen": "Zen Browser",
    "zen-bin": "Zen Browser",
    "chrome": "Google Chrome",
    "google-chrome": "Google Chrome",
    "chromium": "Chromium",
    "brave": "Brave Browser",
    "vivaldi-bin": "Vivaldi",
    "opera": "Opera Browser",
    "msedge": "Microsoft Edge",
    "spotify": "Spotify",
    "vlc": "VLC Media Player",
    "mpv": "mpv Media Player",
    "scrcpy": "scrcpy (Phone Audio)",
    "discord": "Discord",
    "vesktop": "Vesktop (Discord)",
    "teams": "Microsoft Teams",
    "zoom": "Zoom",
    "obs": "OBS Studio",
    "audacity": "Audacity",
    "rhythmbox": "Rhythmbox",
    "elisa": "Elisa",
    "clementine": "Clementine",
    "strawberry": "Strawberry",
}


@dataclass(slots=True)
class AudioAppSessionDto:
    key: str
    process_id: int
    process_name: str
    display_title: str
    state: str
    channel_mode: str
    left_volume: float
    right_volume: float
    channel_count: int
    session_count: int
    media_title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "processId": self.process_id,
            "processName": self.process_name,
            "displayTitle": self.display_title,
            "state": self.state,
            "channelMode": self.channel_mode,
            "leftVolume": round(self.left_volume, 2),
            "rightVolume": round(self.right_volume, 2),
            "channelCount": self.channel_count,
            "sessionCount": self.session_count,
            "mediaTitle": self.media_title,
        }


@dataclass(slots=True)
class AudioSessionsResponse:
    supported: bool
    device_name: str
    error: str | None
    sessions: list[AudioAppSessionDto]

    def to_dict(self) -> dict[str, Any]:
        return {
            "supported": self.supported,
            "deviceName": self.device_name,
            "error": self.error,
            "sessions": [s.to_dict() for s in self.sessions],
        }


@dataclass(slots=True)
class _RawSinkInput:
    index: int
    pid: int
    process_name: str
    app_name: str
    media_name: str
    corked: bool
    channels: list[str]
    channel_pcts: dict[str, int]


class PerAppAudioSplitter:
    """Controls per-application Left/Right stereo balance via PipeWire/PulseAudio pactl."""

    _lock = threading.Lock()
    _sticky_routes: dict[str, str] = {}

    @classmethod
    def get_active_sessions(cls) -> AudioSessionsResponse:
        if not shutil.which("pactl"):
            return AudioSessionsResponse(
                supported=False,
                device_name="Unavailable",
                error="pactl not found. Install pipewire-pulse or pulseaudio-utils.",
                sessions=[],
            )
        try:
            endpoint_name = cls._resolve_default_sink_name()
            inputs = cls._list_sink_inputs()
            cls._apply_sticky_routes_locked(inputs)
            if inputs:
                inputs = cls._list_sink_inputs()
            sessions = cls._group_inputs(inputs)
            return AudioSessionsResponse(
                supported=True,
                device_name=endpoint_name,
                error=None,
                sessions=sessions,
            )
        except Exception as ex:
            return AudioSessionsResponse(
                supported=False,
                device_name="PipeWire / PulseAudio",
                error=str(ex),
                sessions=[],
            )

    @classmethod
    def set_app_channel_mode(
        cls,
        key: str | None,
        process_id: int,
        process_name: str | None,
        mode: str,
    ) -> tuple[bool, str, AudioSessionsResponse]:
        norm_mode = (mode or "both").strip().lower()
        if norm_mode not in ("left", "both", "right"):
            return False, f"Invalid channel mode '{mode}'. Expected left, both, or right.", cls.get_active_sessions()

        if not shutil.which("pactl"):
            snap = cls.get_active_sessions()
            return False, "pactl not found. Install pipewire-pulse or pulseaudio-utils.", snap

        try:
            inputs = cls._list_sink_inputs()
            matched = [
                si
                for si in inputs
                if cls._matches_target(si, key, process_id, process_name)
            ]
            if not matched:
                snap = cls.get_active_sessions()
                return (
                    False,
                    "No matching active audio stream found. Start audio playback in that app and click Refresh Apps.",
                    snap,
                )

            stereo_candidates = [si for si in matched if len(si.channels) >= 2]
            if not stereo_candidates:
                snap = cls.get_active_sessions()
                return (
                    False,
                    "This stream is mono (1 channel) and cannot be panned per-channel via sink-input volume.",
                    snap,
                )

            updated = 0
            for si in stereo_candidates:
                if cls._apply_mode_to_sink_input(si, norm_mode):
                    updated += 1

            route_key = (key or process_name or matched[0].process_name or "").strip().lower()
            with cls._lock:
                if route_key:
                    if norm_mode == "both":
                        cls._sticky_routes.pop(route_key, None)
                    else:
                        cls._sticky_routes[route_key] = norm_mode

            snap = cls.get_active_sessions()
            if updated == 0:
                return False, "Failed to update channel volumes via pactl.", snap

            label = {
                "left": "Left Ear only",
                "right": "Right Ear only",
                "both": "Both Ears (Stereo)",
            }[norm_mode]
            app_label = process_name or key or matched[0].app_name or "app"
            return True, f"Routed {app_label} to {label}.", snap
        except Exception as ex:
            return False, f"Audio routing error: {ex}", cls.get_active_sessions()

    @classmethod
    def reset_all_to_both(cls) -> tuple[bool, str, AudioSessionsResponse]:
        with cls._lock:
            cls._sticky_routes.clear()

        if not shutil.which("pactl"):
            snap = cls.get_active_sessions()
            return False, "pactl not found.", snap

        try:
            inputs = cls._list_sink_inputs()
            updated = 0
            for si in inputs:
                if len(si.channels) >= 2 and cls._apply_mode_to_sink_input(si, "both"):
                    updated += 1
            snap = cls.get_active_sessions()
            return True, f"Restored {updated} audio stream(s) to balanced stereo (Both Ears).", snap
        except Exception as ex:
            return False, f"Reset failed: {ex}", cls.get_active_sessions()

    @classmethod
    def _apply_sticky_routes_locked(cls, inputs: list[_RawSinkInput]) -> None:
        with cls._lock:
            sticky = dict(cls._sticky_routes)
        if not sticky:
            return
        for si in inputs:
            if len(si.channels) < 2:
                continue
            target_mode = sticky.get(si.process_name.lower())
            if not target_mode:
                continue
            l_vol, r_vol = cls._extract_lr_ratios(si)
            if cls._classify_channel_mode(l_vol, r_vol) != target_mode:
                cls._apply_mode_to_sink_input(si, target_mode)

    @staticmethod
    def _matches_target(
        si: _RawSinkInput, key: str | None, process_id: int, process_name: str | None
    ) -> bool:
        if process_name and si.process_name.lower() == process_name.strip().lower():
            return True
        if key and si.process_name.lower() == key.strip().lower():
            return True
        if process_id > 0 and si.pid == process_id:
            return True
        return False

    @staticmethod
    def _apply_mode_to_sink_input(si: _RawSinkInput, mode: str) -> bool:
        if not si.channels:
            return False
        existing_nonzero = [pct for pct in si.channel_pcts.values() if pct > 0]
        target_pct = max(existing_nonzero) if existing_nonzero else 100
        target_pct = max(10, min(150, target_pct))

        vols: list[str] = []
        for idx, ch in enumerate(si.channels):
            ch_low = ch.lower()
            is_left = ch_low in LEFT_CHANNELS or (ch_low not in RIGHT_CHANNELS and idx == 0)
            is_right = ch_low in RIGHT_CHANNELS or (ch_low not in LEFT_CHANNELS and idx == 1)

            if mode == "both":
                vols.append(f"{target_pct}%")
            elif mode == "left":
                vols.append(f"{target_pct}%" if is_left else "0%")
            else:  # right
                vols.append(f"{target_pct}%" if is_right else "0%")

        res = subprocess.run(
            ["pactl", "set-sink-input-volume", str(si.index), *vols],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        return res.returncode == 0

    @classmethod
    def _group_inputs(cls, inputs: list[_RawSinkInput]) -> list[AudioAppSessionDto]:
        grouped: dict[str, AudioAppSessionDto] = {}
        for si in inputs:
            l_vol, r_vol = cls._extract_lr_ratios(si)
            state = "Idle" if si.corked else "Active"
            proc_key = si.process_name.lower()
            friendly = FRIENDLY_PROCESS_NAMES.get(proc_key, si.app_name or si.process_name)

            existing = grouped.get(proc_key)
            if existing is None:
                grouped[proc_key] = AudioAppSessionDto(
                    key=proc_key,
                    process_id=si.pid,
                    process_name=si.process_name,
                    display_title=friendly,
                    state=state,
                    channel_mode=cls._classify_channel_mode(l_vol, r_vol),
                    left_volume=l_vol,
                    right_volume=r_vol,
                    channel_count=len(si.channels),
                    session_count=1,
                    media_title=si.media_name,
                )
            else:
                existing.session_count += 1
                if state == "Active" and existing.state != "Active":
                    existing.state = "Active"
                    existing.process_id = si.pid
                    existing.left_volume = l_vol
                    existing.right_volume = r_vol
                    existing.channel_count = len(si.channels)
                    existing.channel_mode = cls._classify_channel_mode(l_vol, r_vol)
                    if si.media_name:
                        existing.media_title = si.media_name

        out = list(grouped.values())
        out.sort(key=lambda s: (0 if s.state == "Active" else 1, s.display_title.lower()))
        return out

    @staticmethod
    def _extract_lr_ratios(si: _RawSinkInput) -> tuple[float, float]:
        left_vals = [si.channel_pcts[c] for c in si.channels if c.lower() in LEFT_CHANNELS and c in si.channel_pcts]
        right_vals = [si.channel_pcts[c] for c in si.channels if c.lower() in RIGHT_CHANNELS and c in si.channel_pcts]
        if not left_vals and len(si.channels) >= 1 and si.channels[0] in si.channel_pcts:
            left_vals = [si.channel_pcts[si.channels[0]]]
        if not right_vals and len(si.channels) >= 2 and si.channels[1] in si.channel_pcts:
            right_vals = [si.channel_pcts[si.channels[1]]]
        l_pct = (max(left_vals) / 100.0) if left_vals else 1.0
        r_pct = (max(right_vals) / 100.0) if right_vals else l_pct
        return l_pct, r_pct

    @staticmethod
    def _classify_channel_mode(left: float, right: float) -> str:
        if left > 0.1 and right <= 0.05:
            return "left"
        if right > 0.1 and left <= 0.05:
            return "right"
        return "both"

    @staticmethod
    def _resolve_default_sink_name() -> str:
        try:
            info = subprocess.run(
                ["pactl", "--format=json", "info"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            default_sink = ""
            if info.returncode == 0 and info.stdout.strip():
                default_sink = json.loads(info.stdout).get("default_sink_name", "")
            sinks_res = subprocess.run(
                ["pactl", "--format=json", "list", "sinks"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if sinks_res.returncode == 0 and sinks_res.stdout.strip():
                sinks = json.loads(sinks_res.stdout)
                for s in sinks:
                    if s.get("name") == default_sink:
                        return str(s.get("description") or default_sink)
                if sinks:
                    return str(sinks[0].get("description") or sinks[0].get("name") or "Default PipeWire Output")
        except Exception:
            pass
        return "Default Linux Audio Output"

    @classmethod
    def _list_sink_inputs(cls) -> list[_RawSinkInput]:
        res = subprocess.run(
            ["pactl", "--format=json", "list", "sink-inputs"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip().startswith("["):
            return cls.parse_pactl_json(res.stdout)

        # Fallback to plain-text pactl output for older PulseAudio versions
        res_txt = subprocess.run(
            ["pactl", "list", "sink-inputs"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if res_txt.returncode != 0:
            raise RuntimeError(res_txt.stderr.strip() or "pactl list sink-inputs failed")
        return cls.parse_pactl_text(res_txt.stdout)

    @classmethod
    def parse_pactl_json(cls, raw_json: str) -> list[_RawSinkInput]:
        items = json.loads(raw_json or "[]")
        out: list[_RawSinkInput] = []
        for item in items:
            idx = int(item.get("index", -1))
            if idx < 0:
                continue
            props = item.get("properties") or {}
            pid_str = str(props.get("application.process.id") or "0").strip()
            pid = int(pid_str) if pid_str.isdigit() else 0
            proc_bin = str(props.get("application.process.binary") or "").strip()
            app_name = str(props.get("application.name") or "").strip()
            node_name = str(props.get("node.name") or "").strip()
            media_name = str(props.get("media.name") or "").strip()
            proc_name = proc_bin or app_name or node_name or media_name or f"stream-{idx}"

            cmap_str = str(item.get("channel_map") or "front-left,front-right")
            channels = [c.strip() for c in cmap_str.split(",") if c.strip()]
            vol_obj = item.get("volume") or {}
            channel_pcts: dict[str, int] = {}
            for ch in channels:
                entry = vol_obj.get(ch)
                if isinstance(entry, dict):
                    vp = str(entry.get("value_percent") or "100%").rstrip("%").strip()
                    try:
                        channel_pcts[ch] = int(float(vp))
                    except ValueError:
                        channel_pcts[ch] = 100

            out.append(
                _RawSinkInput(
                    index=idx,
                    pid=pid,
                    process_name=proc_name,
                    app_name=app_name or node_name or proc_name,
                    media_name=media_name,
                    corked=bool(item.get("corked", False)),
                    channels=channels,
                    channel_pcts=channel_pcts,
                )
            )
        return out

    @classmethod
    def parse_pactl_text(cls, text: str) -> list[_RawSinkInput]:
        out: list[_RawSinkInput] = []
        blocks = re.split(r"(?=^Sink Input #\d+)", text, flags=re.MULTILINE)
        for blk in blocks:
            m_idx = re.match(r"^Sink Input #(\d+)", blk.strip())
            if not m_idx:
                continue
            idx = int(m_idx.group(1))
            corked = bool(re.search(r"^\s*Corked:\s*yes", blk, re.MULTILINE | re.IGNORECASE))
            m_cmap = re.search(r"^\s*Channel Map:\s*(.+)$", blk, re.MULTILINE)
            channels = [c.strip() for c in m_cmap.group(1).split(",")] if m_cmap else ["front-left", "front-right"]
            channel_pcts: dict[str, int] = {}
            m_vol = re.search(r"^\s*Volume:\s*(.+)$", blk, re.MULTILINE)
            if m_vol:
                for ch_m in re.finditer(r"([a-z0-9-]+):\s*\d+\s*/\s*(\d+)%", m_vol.group(1)):
                    channel_pcts[ch_m.group(1)] = int(ch_m.group(2))

            m_pid = re.search(r'application\.process\.id\s*=\s*"([^"]+)"', blk)
            pid = int(m_pid.group(1)) if m_pid and m_pid.group(1).isdigit() else 0
            m_bin = re.search(r'application\.process\.binary\s*=\s*"([^"]+)"', blk)
            m_app = re.search(r'application\.name\s*=\s*"([^"]+)"', blk)
            m_node = re.search(r'node\.name\s*=\s*"([^"]+)"', blk)
            m_med = re.search(r'media\.name\s*=\s*"([^"]+)"', blk)
            proc_bin = m_bin.group(1) if m_bin else ""
            app_name = m_app.group(1) if m_app else ""
            node_name = m_node.group(1) if m_node else ""
            media_name = m_med.group(1) if m_med else ""
            proc_name = proc_bin or app_name or node_name or media_name or f"stream-{idx}"

            out.append(
                _RawSinkInput(
                    index=idx,
                    pid=pid,
                    process_name=proc_name,
                    app_name=app_name or node_name or proc_name,
                    media_name=media_name,
                    corked=corked,
                    channels=channels,
                    channel_pcts=channel_pcts,
                )
            )
        return out
