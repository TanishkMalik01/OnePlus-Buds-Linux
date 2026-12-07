"""Localhost-only (127.0.0.1) aiohttp HTTP + WebSocket bridge for OneMinus + Buds."""

from __future__ import annotations

import asyncio
import json
import os
import socket
from pathlib import Path
from typing import Any

from aiohttp import WSCloseCode, WSMsgType, web

from .audio.splitter import PerAppAudioSplitter
from .services.session import BudsSessionService
from .services.updater import UpdateService

WEB_ROOT = Path(__file__).resolve().parent / "web"


def resolve_free_port(preferred: int = 5188) -> int:
    """Resolve an available localhost TCP port starting from preferred or ONEMINUS_BUDS_PORT."""
    env_port = os.environ.get("ONEMINUS_BUDS_PORT") or os.environ.get("NORD_BUDS_PORT")
    if env_port:
        try:
            forced = int(env_port)
            if 1024 <= forced <= 65535:
                return forced
        except ValueError:
            pass

    for p in range(preferred, preferred + 51):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", p))
            return p
        except OSError:
            pass
        finally:
            sock.close()
    return preferred


def parse_hex_bytes(text: str) -> bytes:
    """Parse hex byte sequence separated by spaces/dashes/commas or packed hex string."""
    raw = (text or "").strip()
    if not raw:
        return b""
    tokens = [t for t in raw.replace(",", " ").replace("-", " ").split() if t]
    if len(tokens) == 1 and len(tokens[0]) > 2 and len(tokens[0]) % 2 == 0 and not tokens[0].lower().startswith("0x"):
        return bytes.fromhex(tokens[0])
    out = bytearray()
    for tok in tokens:
        clean = tok[2:] if tok.lower().startswith("0x") else tok
        out.append(int(clean, 16))
    return bytes(out)


def _format_waybar_payload(snap: dict[str, Any]) -> dict[str, Any]:
    if not snap.get("connected"):
        return {
            "text": "󰂲 Buds",
            "tooltip": snap.get("statusText") or "OneMinus + Buds offline",
            "class": "disconnected",
            "percentage": 0,
        }
    bat = snap.get("battery") or {}
    l_lvl = (bat.get("left") or {}).get("level")
    r_lvl = (bat.get("right") or {}).get("level")
    c_lvl = (bat.get("case") or {}).get("level") or snap.get("lastKnownCasePercent")
    vals = [v for v in (l_lvl, r_lvl) if isinstance(v, int)]
    avg = min(vals) if vals else 0
    anc_map = {
        "anc_deep": "ANC Deep",
        "anc_medium": "ANC Mod",
        "anc_light": "ANC Mild",
        "anc_smart": "ANC Auto",
        "transparency": "Transp",
        "off": "Off",
    }
    anc_txt = anc_map.get(snap.get("ancMode") or "", "?")
    l_str = f"{l_lvl}%" if l_lvl is not None else "--"
    r_str = f"{r_lvl}%" if r_lvl is not None else "--"
    c_str = f"{c_lvl}%" if c_lvl is not None else "--"
    return {
        "text": f"󰥰 {l_str}/{r_str}",
        "tooltip": (
            f"{snap.get('deviceName', 'OneMinus + Buds')} ({snap.get('productId') or 'OPOv1'})\n"
            f"Left: {l_str} ({snap.get('leftWearLabel')})\n"
            f"Right: {r_str} ({snap.get('rightWearLabel')})\n"
            f"Case: {c_str} · ANC: {anc_txt}"
        ),
        "class": ["connected", f"anc-{snap.get('ancMode') or 'off'}"],
        "percentage": avg,
    }


@web.middleware
async def _no_cache_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
    resp = await handler(request)
    if not request.path.startswith("/ws"):
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


def create_web_app(
    session: BudsSessionService,
    updater: UpdateService,
    on_activate: Any = None,
) -> web.Application:
    """Build and wire the aiohttp Application with REST & WebSocket endpoints."""
    app = web.Application(middlewares=[_no_cache_middleware])
    sockets: set[web.WebSocketResponse] = set()

    async def broadcast_json(msg_type: str, data: Any) -> None:
        if not sockets:
            return
        payload = json.dumps({"type": msg_type, "data": data})
        dead: list[web.WebSocketResponse] = []
        for ws in list(sockets):
            if ws.closed:
                dead.append(ws)
                continue
            try:
                await ws.send_str(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            sockets.discard(ws)

    session.add_state_listener(lambda snap: broadcast_json("state", snap))
    session.add_packet_listener(lambda pkt: broadcast_json("packet", pkt))
    updater.add_listener(lambda up: broadcast_json("update", up))

    async def _on_shutdown(_app: web.Application) -> None:
        for ws in list(sockets):
            try:
                await ws.close(code=WSCloseCode.GOING_AWAY, message=b"Server shutdown")
            except Exception:
                pass
        sockets.clear()

    app.on_shutdown.append(_on_shutdown)

    async def _read_json(request: web.Request) -> dict[str, Any]:
        if not request.can_read_body:
            return {}
        try:
            body = await request.json()
            return body if isinstance(body, dict) else {}
        except Exception:
            return {}

    async def handle_index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_ROOT / "index.html")

    async def handle_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        sockets.add(ws)
        try:
            await ws.send_str(json.dumps({"type": "state", "data": session.get_snapshot()}))
            await ws.send_str(json.dumps({"type": "update", "data": updater.get_status()}))
            async for msg in ws:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
        finally:
            sockets.discard(ws)
        return ws

    async def handle_state(_request: web.Request) -> web.Response:
        return web.json_response(session.get_snapshot())

    async def handle_waybar(_request: web.Request) -> web.Response:
        return web.json_response(_format_waybar_payload(session.get_snapshot()))

    async def handle_devices(_request: web.Request) -> web.Response:
        devs = await session.get_paired_devices_async()
        return web.json_response([d.to_dict() for d in devs])

    async def handle_update(_request: web.Request) -> web.Response:
        return web.json_response(updater.get_status())

    async def handle_update_check(_request: web.Request) -> web.Response:
        return web.json_response(await updater.check_for_updates_async())

    async def handle_activate(_request: web.Request) -> web.Response:
        if on_activate is not None:
            on_activate()
        return web.json_response({"ok": True})

    async def handle_connect(request: web.Request) -> web.Response:
        body = await _read_json(request)
        session.request_connect(body.get("mac"))
        return web.json_response({"ok": True, "message": "Connecting..."})

    async def handle_disconnect(_request: web.Request) -> web.Response:
        session.request_disconnect()
        return web.json_response({"ok": True, "message": "Disconnected."})

    async def handle_refresh(_request: web.Request) -> web.Response:
        await session.refresh_all_async()
        return web.json_response({"ok": True, "message": "State refresh requested."})

    async def handle_anc(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg = await session.set_anc_mode_async(str(body.get("mode") or ""))
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_anc_hold(request: web.Request) -> web.Response:
        body = await _read_json(request)
        modes = body.get("modes") or []
        ok, msg = await session.set_anc_hold_cycle_async([str(m) for m in modes])
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_eq_preset(request: web.Request) -> web.Response:
        body = await _read_json(request)
        try:
            eq_id = int(body.get("id", 3))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "message": "Invalid EQ preset id."}, status=400)
        ok, msg = await session.select_built_in_eq_async(eq_id)
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_eq_custom(request: web.Request) -> web.Response:
        body = await _read_json(request)
        action = str(body.get("action") or "save")
        eq_id = int(body.get("id") or 0)
        name = str(body.get("name") or "Custom")
        gains = [int(g) for g in (body.get("gains") or [])]
        ok, msg = await session.save_custom_eq_async(action, eq_id, name, gains)
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_basswave(request: web.Request) -> web.Response:
        body = await _read_json(request)
        try:
            level = int(body.get("level", 0))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "message": "Invalid BassWave level."}, status=400)
        ok, msg = await session.set_bass_wave_async(level)
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_feature(request: web.Request) -> web.Response:
        body = await _read_json(request)
        try:
            fid = int(body.get("id", 0))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "message": "Invalid feature id."}, status=400)
        ok, msg = await session.set_feature_async(fid, bool(body.get("on", False)))
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_gestures(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg = await session.update_gesture_async(
            int(body.get("dev", 1)),
            int(body.get("act", 1)),
            int(body.get("func", 0)),
        )
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_find(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg = await session.find_buds_async(bool(body.get("on", False)))
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_fit_test(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg = await session.run_fit_test_async(bool(body.get("on", False)))
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_dual_connect(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg = await session.connect_paired_device_async(
            str(body.get("mac") or ""),
            bool(body.get("connect", True)),
        )
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    async def handle_audio_sessions(_request: web.Request) -> web.Response:
        snap = await asyncio.to_thread(PerAppAudioSplitter.get_active_sessions)
        return web.json_response(snap.to_dict())

    async def handle_audio_split(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ok, msg, snap = await asyncio.to_thread(
            PerAppAudioSplitter.set_app_channel_mode,
            body.get("key"),
            int(body.get("pid") or 0),
            body.get("processName"),
            str(body.get("mode") or "both"),
        )
        return web.json_response(
            {"ok": ok, "message": msg, "data": snap.to_dict()},
            status=200 if ok else 400,
        )

    async def handle_audio_reset(_request: web.Request) -> web.Response:
        ok, msg, snap = await asyncio.to_thread(PerAppAudioSplitter.reset_all_to_both)
        return web.json_response({"ok": ok, "message": msg, "data": snap.to_dict()})

    async def handle_raw(request: web.Request) -> web.Response:
        body = await _read_json(request)
        cmd_clean = str(body.get("cmd") or "").replace("0x", "").replace("0X", "").strip()
        try:
            cmd = int(cmd_clean, 16)
            if not (0 <= cmd <= 0xFFFF):
                raise ValueError("Out of range")
        except ValueError:
            return web.json_response(
                {"ok": False, "message": "Invalid hex command (expected e.g. 0106)."},
                status=400,
            )
        try:
            payload = parse_hex_bytes(str(body.get("payloadHex") or ""))
        except ValueError as ex:
            return web.json_response({"ok": False, "message": f"Invalid hex payload: {ex}"}, status=400)

        ok, msg = await session.send_custom_raw_async(cmd, payload)
        return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 400)

    app.router.add_get("/", handle_index)
    app.router.add_get("/ws", handle_ws)
    app.router.add_get("/api/state", handle_state)
    app.router.add_get("/api/waybar", handle_waybar)
    app.router.add_get("/api/devices", handle_devices)
    app.router.add_get("/api/update", handle_update)
    app.router.add_post("/api/update/check", handle_update_check)
    app.router.add_post("/api/activate", handle_activate)
    app.router.add_post("/api/connect", handle_connect)
    app.router.add_post("/api/disconnect", handle_disconnect)
    app.router.add_post("/api/refresh", handle_refresh)
    app.router.add_post("/api/anc", handle_anc)
    app.router.add_post("/api/anc-hold", handle_anc_hold)
    app.router.add_post("/api/eq/preset", handle_eq_preset)
    app.router.add_post("/api/eq/custom", handle_eq_custom)
    app.router.add_post("/api/basswave", handle_basswave)
    app.router.add_post("/api/feature", handle_feature)
    app.router.add_post("/api/gestures", handle_gestures)
    app.router.add_post("/api/find", handle_find)
    app.router.add_post("/api/fit-test", handle_fit_test)
    app.router.add_post("/api/dual/connect", handle_dual_connect)
    app.router.add_get("/api/audio/sessions", handle_audio_sessions)
    app.router.add_post("/api/audio/split", handle_audio_split)
    app.router.add_post("/api/audio/reset", handle_audio_reset)
    app.router.add_post("/api/raw", handle_raw)
    app.router.add_static("/", WEB_ROOT, show_index=False)
    return app
