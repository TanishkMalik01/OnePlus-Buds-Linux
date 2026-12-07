"""Unit tests for clean-room Bluetooth SDP Data Element parsing."""

from __future__ import annotations

import unittest

from oneminus_buds.bluetooth.sdp import parse_sdp_records_for_rfcomm


class SdpTests(unittest.TestCase):
    def test_parse_real_079a_sdp_attribute_lists(self) -> None:
        attr_lists = bytes.fromhex(
            "3600573600540900000a0001000809000135111c0000079ad10211e19b2300025b00a5a5"
            "090004350c35031901003505190003080c090009350835061911010901020901002513"
            "4f50504f20456e636f20416972342050726f00"
        )
        records = parse_sdp_records_for_rfcomm(attr_lists)
        self.assertEqual(len(records), 1)
        channel, name = records[0]
        self.assertEqual(channel, 12)
        self.assertEqual(name, "OPPO Enco Air4 Pro")

    def test_parse_empty_sdp_blob(self) -> None:
        self.assertEqual(parse_sdp_records_for_rfcomm(b""), [])
        self.assertEqual(parse_sdp_records_for_rfcomm(bytes.fromhex("3500")), [])
