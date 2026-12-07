"""Deterministic unit tests for OPOv1 wire framing and codec parsing."""

from __future__ import annotations

import unittest

from oneminus_buds.protocol import (
    AncPacketKind,
    CustomEqPreset,
    DeviceProfile,
    EqBand,
    OpoCodec,
    OpoMessage,
    OpoPacketFramer,
    OpoWire,
)
from oneminus_buds.services import BudsSessionService


def _feed_single(dash_hex: str) -> OpoMessage:
    raw = bytes(int(tok, 16) for tok in dash_hex.split("-"))
    framer = OpoPacketFramer()
    frames = framer.push(raw)
    assert len(frames) == 1
    return frames[0].message


class ProtocolTests(unittest.TestCase):
    def test_decode_product_id_064414_and_065014(self) -> None:
        m1 = _feed_single("AA-0B-00-00-03-81-02-04-00-00-14-44-06")
        self.assertEqual(m1.cmd, 0x8103)
        self.assertEqual(OpoCodec.parse_product_id(m1.payload), "064414")

        m2 = _feed_single("AA-0B-00-00-03-81-02-04-00-00-14-50-06")
        self.assertEqual(OpoCodec.parse_product_id(m2.payload), "065014")

    def test_decode_firmware(self) -> None:
        msg = _feed_single(
            "AA-50-00-00-05-81-03-49-00-00-09-31-2C-31-2C-31-31-31-2C-31-2C-32-2C-31-35-35-2C-31-2C-33-2C-31-35-35-"
            "2C-32-2C-31-2C-31-31-31-2C-32-2C-32-2C-31-35-35-2C-32-2C-33-2C-31-35-35-2C-33-2C-31-2C-31-31-31-2C-33-"
            "2C-32-2C-31-30-31-2C-33-2C-33-2C-31-30-31"
        )
        self.assertEqual(msg.cmd, 0x8105)
        self.assertEqual(OpoCodec.parse_firmware(msg.payload), "155.155.101")

    def test_decode_battery_and_push(self) -> None:
        msg = _feed_single("AA-0F-00-00-06-81-F0-08-00-00-03-01-64-02-64-03-00")
        bat = OpoCodec.parse_battery_payload(msg.payload, False)
        self.assertIsNotNone(bat)
        self.assertEqual(bat.left.level, 100)
        self.assertEqual(bat.right.level, 100)
        self.assertIsNone(bat.case)

        push = _feed_single("AA-0F-00-00-04-02-18-08-00-01-03-01-64-02-64-03-00")
        pbat = OpoCodec.parse_battery_payload(push.payload, True)
        self.assertIsNotNone(pbat)
        self.assertEqual(pbat.left.level, 100)
        self.assertEqual(pbat.right.level, 100)

    def test_decode_wearing(self) -> None:
        msg = _feed_single("AA-0F-00-00-09-81-F2-08-00-00-03-01-01-02-01-03-04")
        wear = OpoCodec.parse_wearing_payload(msg.payload, False)
        self.assertIsNotNone(wear)
        self.assertEqual((wear.left, wear.right, wear.case), (1, 1, 4))

    def test_decode_anc_and_build(self) -> None:
        m1 = _feed_single("AA-0B-00-00-0C-81-04-04-00-00-01-01-01")
        anc1 = OpoCodec.parse_anc_data(m1.payload, 1)
        self.assertIsNotNone(anc1)
        self.assertEqual(anc1.kind, AncPacketKind.MODE)
        self.assertEqual(DeviceProfile.resolve_anc_mode_key(anc1.mask), "off")

        m2 = _feed_single("AA-0B-00-00-0C-81-05-04-00-00-02-01-06")
        anc2 = OpoCodec.parse_anc_data(m2.payload, 1)
        self.assertIsNotNone(anc2)
        self.assertEqual(anc2.kind, AncPacketKind.HOLD_CYCLE)
        self.assertEqual(anc2.mask, 0x06)

        self.assertEqual(OpoCodec.build_anc_set_payload(4), bytes([0x01, 0x01, 0x10]))

    def test_decode_features(self) -> None:
        msg = _feed_single("AA-1B-00-00-0D-81-06-14-00-00-09-04-01-0B-00-0C-01-11-01-18-00-06-00-1B-00-1D-01-00-00")
        feat = OpoCodec.parse_features(msg.payload, True)
        self.assertIsNotNone(feat)
        self.assertEqual((feat[0x04], feat[0x11], feat[0x1D], feat[0x06]), (1, 1, 1, 0))
        self.assertNotIn(0x00, feat)

    def test_decode_basswave(self) -> None:
        msg = _feed_single("AA-0B-00-00-24-81-09-04-00-00-F6-0A-00")
        bw = OpoCodec.parse_bass_wave(msg.payload)
        self.assertIsNotNone(bw)
        self.assertEqual((bw.min, bw.max, bw.level), (-10, 10, 0))

    def test_decode_gestures(self) -> None:
        msg = _feed_single(
            "AA-31-00-00-08-81-0A-2A-00-00-0A-02-01-01-01-02-01-02-06-02-01-03-03-02-01-04-08-02-01-06-0C-"
            "01-01-01-01-01-01-02-05-01-01-03-11-01-01-04-08-01-01-06-0B"
        )
        keys = OpoCodec.parse_key_functions(msg.payload)
        self.assertIsNotNone(keys)
        self.assertEqual(len(keys), 10)
        self.assertTrue(any(k.dev == 1 and k.act == 3 and k.func == 0x11 for k in keys))
        self.assertTrue(any(k.dev == 2 and k.act == 2 and k.func == 0x06 for k in keys))

    def test_leb128_paired_devices(self) -> None:
        payload = bytearray([0x00, 0x04])
        dummy = [
            (0x01, 0x02, 0x01, "Workstation-PC\x00"),
            (0x02, 0x02, 0x00, "Android-Smartphone-Primary\x00"),
            (0x03, 0x00, 0x00, "Tablet-Media-Workspace\x00"),
            (0x04, 0x00, 0x00, "Smart-Watch-Wearable-Demo\x00"),
        ]
        for last_b, conn, flags, name in dummy:
            payload.extend([last_b, 0x00, 0x00, 0x00, 0x00, 0x02, 0x11, conn, flags])
            nb = name.encode("utf-8")
            payload.append(len(nb))
            payload.extend(nb)

        frames = OpoWire.encode(OpoMessage(0x8112, 0x0B, bytes(payload)), budget=600)
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertNotEqual(frame[1] & 0x80, 0)

        framer = OpoPacketFramer()
        msgs = framer.push(frame)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].message.cmd, 0x8112)
        devs = OpoCodec.parse_devices(msgs[0].message.payload, 1)
        self.assertIsNotNone(devs)
        self.assertEqual(len(devs), 4)
        self.assertEqual(devs[0].name, "Workstation-PC")
        self.assertEqual(devs[0].mac, "02:00:00:00:00:01")
        self.assertTrue(devs[0].connected and devs[0].this_host)

    def test_decode_bitmap(self) -> None:
        msg = _feed_single("AA-0E-00-00-00-81-01-07-00-00-FF-27-52-EE-C7-14")
        bmp = OpoCodec.parse_bitmap(msg.payload)
        self.assertIsNotNone(bmp)
        self.assertIn(OpoCodec.CMD_SET_ANC, bmp)
        self.assertIn(OpoCodec.CMD_SAVE_CUSTOM_EQ, bmp)

    def test_slice_reassembly_and_byte_trickle(self) -> None:
        big_payload = bytes(i & 0xFF for i in range(800))
        frames = OpoWire.encode(OpoMessage(0x0418, 0x2A, big_payload), budget=200)
        self.assertGreater(len(frames), 1)

        framer = OpoPacketFramer()
        out: list[OpoMessage] = []
        joined = b"".join(frames)
        for idx in range(0, len(joined), 7):
            for dec in framer.push(joined[idx : idx + 7]):
                out.append(dec.message)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0].cmd, out[0].seq), (0x0418, 0x2A))
        self.assertEqual(out[0].payload, big_payload)

    def test_custom_eq_round_trip(self) -> None:
        bands = [EqBand(62, 3), EqBand(250, -1), EqBand(1000, 0), EqBand(4000, 2), EqBand(8000, 4), EqBand(16000, -2)]
        preset = CustomEqPreset(4, "Work Studio", True, -6, 6, bands)
        encoded = OpoCodec.build_custom_eq_payload(0x02, preset)
        reply = bytes([0x00, 0x01, 0x01]) + encoded[1:]

        parsed = OpoCodec.parse_custom_eq_list(reply, True)
        self.assertIsNotNone(parsed)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].name, "Work Studio")
        self.assertEqual([b.gain for b in parsed[0].bands], [3, -1, 0, 2, 4, -2])

    def test_time_sync_reply(self) -> None:
        req = OpoMessage(0x0500, 0x1C, bytes([0, 0, 0, 0]))
        ans = OpoCodec.build_answer_for_buds_request(req, 1700000000)
        self.assertIsNotNone(ans)
        self.assertEqual((ans.cmd, ans.seq, len(ans.payload), ans.payload[0]), (0x8500, 0x1C, 5, 0x00))


class SessionSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_ota_guardrail_blocks_03xx(self) -> None:
        svc = BudsSessionService()
        ok, msg = await svc.send_custom_raw_async(0x0302, b"\x00\x01")
        self.assertFalse(ok)
        self.assertIn("0x03xx", msg)
