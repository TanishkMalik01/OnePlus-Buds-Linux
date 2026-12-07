"""Integration tests for the localhost HTTP & WebSocket server API."""

from __future__ import annotations

import unittest

from aiohttp.test_utils import TestClient, TestServer

from oneminus_buds.server import create_web_app, parse_hex_bytes
from oneminus_buds.services import BudsSessionService, UpdateService


class ServerApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_web_routes_and_safety_guards(self) -> None:
        session = BudsSessionService()
        updater = UpdateService()
        app = create_web_app(session, updater)

        async with TestClient(TestServer(app)) as client:
            r_index = await client.get("/")
            self.assertEqual(r_index.status, 200)
            html = await r_index.text()
            self.assertIn("OneMinus + Buds", html)

            r_css = await client.get("/styles.css")
            self.assertEqual(r_css.status, 200)

            r_three = await client.get("/vendor/three/three.module.js")
            self.assertEqual(r_three.status, 200)

            r_state = await client.get("/api/state")
            self.assertEqual(r_state.status, 200)
            snap = await r_state.json()
            self.assertFalse(snap["connected"])
            self.assertIn("profileMeta", snap)

            r_waybar = await client.get("/api/waybar")
            self.assertEqual(r_waybar.status, 200)
            wb = await r_waybar.json()
            self.assertEqual(wb["class"], "disconnected")

            r_audio = await client.get("/api/audio/sessions")
            self.assertEqual(r_audio.status, 200)
            audio = await r_audio.json()
            self.assertIn("sessions", audio)

            r_ota = await client.post("/api/raw", json={"cmd": "0302", "payloadHex": "00 01"})
            self.assertEqual(r_ota.status, 400)
            ota_body = await r_ota.json()
            self.assertFalse(ota_body["ok"])
            self.assertIn("0x03xx", ota_body["message"])

            r_bad_cmd = await client.post("/api/raw", json={"cmd": "ZZZZ", "payloadHex": ""})
            self.assertEqual(r_bad_cmd.status, 400)

            async with client.ws_connect("/ws") as ws:
                msg = await ws.receive_json()
                self.assertEqual(msg["type"], "state")
                msg2 = await ws.receive_json()
                self.assertEqual(msg2["type"], "update")

    def test_parse_hex_bytes_variants(self) -> None:
        self.assertEqual(parse_hex_bytes("01 02-0A,0xFF"), b"\x01\x02\x0A\xFF")
        self.assertEqual(parse_hex_bytes("01020aff"), b"\x01\x02\x0A\xFF")
        self.assertEqual(parse_hex_bytes(""), b"")
