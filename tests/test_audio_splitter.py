"""Unit tests for Linux PipeWire/PulseAudio PerAppAudioSplitter."""

from __future__ import annotations

import json
import unittest

from oneminus_buds.audio.splitter import PerAppAudioSplitter

SAMPLE_PACTL_JSON = json.dumps(
    [
        {
            "index": 41,
            "corked": False,
            "channel_map": "front-left,front-right",
            "volume": {
                "front-left": {"value": 65536, "value_percent": "100%"},
                "front-right": {"value": 0, "value_percent": "0%"},
            },
            "properties": {
                "application.process.id": "1234",
                "application.process.binary": "firefox",
                "application.name": "Firefox",
                "media.name": "Lo-Fi Study Stream",
            },
        },
        {
            "index": 42,
            "corked": True,
            "channel_map": "front-left,front-right",
            "volume": {
                "front-left": {"value": 0, "value_percent": "0%"},
                "front-right": {"value": 52428, "value_percent": "80%"},
            },
            "properties": {
                "application.process.id": "5678",
                "application.process.binary": "scrcpy",
                "application.name": "scrcpy",
                "media.name": "Phone Audio",
            },
        },
    ]
)

SAMPLE_PACTL_TEXT = """Sink Input #77
\tDriver: PipeWire
\tCorked: no
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB,   front-right: 65536 / 100% / 0.00 dB
\tChannel Map: front-left,front-right
\tProperties:
\t\tapplication.name = "mpv"
\t\tapplication.process.id = "9999"
\t\tapplication.process.binary = "mpv"
\t\tmedia.name = "Demo Track.flac"
"""


class AudioSplitterTests(unittest.TestCase):
    def test_parse_pactl_json_and_group(self) -> None:
        raw = PerAppAudioSplitter.parse_pactl_json(SAMPLE_PACTL_JSON)
        self.assertEqual(len(raw), 2)
        grouped = PerAppAudioSplitter._group_inputs(raw)
        self.assertEqual(len(grouped), 2)

        ff = next(s for s in grouped if s.key == "firefox")
        self.assertEqual(ff.channel_mode, "left")
        self.assertEqual(ff.state, "Active")
        self.assertEqual(ff.display_title, "Mozilla Firefox")

        sc = next(s for s in grouped if s.key == "scrcpy")
        self.assertEqual(sc.channel_mode, "right")
        self.assertEqual(sc.state, "Idle")
        self.assertLess(abs(sc.right_volume - 0.80), 0.02)

    def test_parse_pactl_text_fallback(self) -> None:
        raw = PerAppAudioSplitter.parse_pactl_text(SAMPLE_PACTL_TEXT)
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0].index, 77)
        self.assertEqual(raw[0].process_name, "mpv")
        self.assertEqual(raw[0].media_name, "Demo Track.flac")
        self.assertEqual(raw[0].channel_pcts, {"front-left": 100, "front-right": 100})

    def test_reject_invalid_channel_mode(self) -> None:
        ok, msg, snap = PerAppAudioSplitter.set_app_channel_mode("firefox", 0, "firefox", "center_only")
        self.assertFalse(ok)
        self.assertIn("Invalid channel mode", msg)
        self.assertIsNotNone(snap)

    def test_live_audio_enumeration_returns_valid_response(self) -> None:
        resp = PerAppAudioSplitter.get_active_sessions()
        self.assertIsInstance(resp.sessions, list)
        self.assertTrue(bool(resp.device_name))

    def test_pipewire_node_name_fallback(self) -> None:
        raw_json = json.dumps([
            {
                "index": 3711,
                "corked": False,
                "channel_map": "front-left,front-right",
                "volume": {"front-left": {"value_percent": "100%"}, "front-right": {"value_percent": "100%"}},
                "properties": {"node.name": "quickshell", "media.name": "quickshell"},
            }
        ])
        raw = PerAppAudioSplitter.parse_pactl_json(raw_json)
        grouped = PerAppAudioSplitter._group_inputs(raw)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(grouped[0].process_name, "quickshell")
        self.assertEqual(grouped[0].display_title, "quickshell")
