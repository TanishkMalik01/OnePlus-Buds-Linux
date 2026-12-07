"""Command-line entry point for OneMinus + Buds (Linux)."""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
import urllib.error
import urllib.request
from typing import Any

from aiohttp import web

from . import __version__
from .desktop.tray_app import get_running_daemon_url, run_desktop_app
from .server import _format_waybar_payload, create_web_app, resolve_free_port
from .services.session import BudsSessionService
from .services.updater import UpdateService


def _http_json(url: str, method: str = "GET", body: dict[str, Any] | None = None) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def _run_headless_server(preferred_port: int = 5188) -> int:
    port = resolve_free_port(preferred_port)
    session = BudsSessionService()
    updater = UpdateService()
    app = create_web_app(session, updater)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    await session.start()

    stop_ev = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_ev.set)
        except NotImplementedError:
            pass

    print(f"OneMinus + Buds Linux headless bridge listening on http://127.0.0.1:{port}")
    try:
        await stop_ev.wait()
    finally:
        await session.stop()
        await runner.cleanup()
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    url = get_running_daemon_url() or f"http://127.0.0.1:{args.port}"
    try:
        snap = _http_json(f"{url}/api/state")
    except (urllib.error.URLError, TimeoutError, OSError):
        if args.waybar:
            print(json.dumps({"text": "󰂲 Buds", "tooltip": "OneMinus + Buds daemon not running", "class": "disconnected", "percentage": 0}))
            return 0
        if args.json:
            print(json.dumps({"connected": False, "error": "Daemon not running"}))
            return 1
        print("OneMinus + Buds daemon is not running. Start it with: oneminus-buds --headless")
        return 1

    if args.waybar:
        print(json.dumps(_format_waybar_payload(snap)))
        return 0
    if args.json:
        print(json.dumps(snap, indent=2))
        return 0

    bat = snap.get("battery") or {}
    l_lvl = (bat.get("left") or {}).get("level")
    r_lvl = (bat.get("right") or {}).get("level")
    c_lvl = (bat.get("case") or {}).get("level") or snap.get("lastKnownCasePercent")
    print(f"Device:   {snap.get('deviceName')} ({snap.get('deviceMac') or '--'})")
    print(f"Status:   {snap.get('statusText')}")
    print(f"Battery:  L={l_lvl if l_lvl is not None else '--'}%  R={r_lvl if r_lvl is not None else '--'}%  Case={c_lvl if c_lvl is not None else '--'}%")
    print(f"Wear:     L={snap.get('leftWearLabel')} | R={snap.get('rightWearLabel')} | Case={snap.get('caseWearLabel')}")
    print(f"ANC:      {snap.get('ancMode') or '--'}")
    print(f"Firmware: {snap.get('firmware') or '--'} | Product ID: {snap.get('productId') or '--'}")
    return 0


def _cmd_remote_post(port: int, path: str, body: dict[str, Any]) -> int:
    url = get_running_daemon_url() or f"http://127.0.0.1:{port}"
    try:
        res = _http_json(f"{url}{path}", method="POST", body=body)
        print(res.get("message") or json.dumps(res))
        return 0 if res.get("ok", True) else 1
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        print(f"Request failed ({err.code}): {detail}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError):
        print("OneMinus + Buds daemon is not running.", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="oneminus-buds",
        description="OneMinus + Buds for Linux — Bluetooth RFCOMM control studio & PipeWire ear splitter",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--port", type=int, default=5188, help="Preferred localhost port (default: 5188)")
    p.add_argument("--headless", "--server", action="store_true", help="Run headless HTTP/WebSocket bridge on 127.0.0.1")
    p.add_argument("--tray-only", action="store_true", help="Start minimized in system tray")
    p.add_argument("--browser", action="store_true", help="Open UI in system browser instead of Qt WebEngine")
    p.add_argument("--test", action="store_true", help="Run deterministic protocol, SDP & audio self-tests")

    sub = p.add_subparsers(dest="command")

    st = sub.add_parser("status", help="Query live earbud telemetry from running daemon")
    st.add_argument("--json", action="store_true", help="Output raw JSON snapshot")
    st.add_argument("--waybar", action="store_true", help="Output Waybar custom module JSON")

    anc = sub.add_parser("anc", help="Set Noise Control mode on connected earbuds")
    anc.add_argument("mode", choices=["deep", "moderate", "mild", "smart", "transparency", "off"])

    eq = sub.add_parser("eq", help="Select built-in EQ preset")
    eq.add_argument("preset", choices=["balanced", "vocals", "bass"])

    find_p = sub.add_parser("find", help="Ring or stop Find My Earbuds chime")
    find_p.add_argument("state", choices=["on", "off"])

    game_p = sub.add_parser("game", help="Toggle Low-Latency Game Mode")
    game_p.add_argument("state", choices=["on", "off"])
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.test:
        from pathlib import Path
        import unittest

        tests_dir = Path(__file__).resolve().parent.parent / "tests"
        try:
            import pytest  # type: ignore[import-not-found]
            return int(pytest.main([str(tests_dir), "-v"]))
        except ImportError:
            suite = unittest.defaultTestLoader.discover(str(tests_dir))
            res = unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if res.wasSuccessful() else 1

    if args.command == "status":
        return _cmd_status(args)
    if args.command == "anc":
        anc_map = {
            "deep": "anc_deep",
            "moderate": "anc_medium",
            "mild": "anc_light",
            "smart": "anc_smart",
            "transparency": "transparency",
            "off": "off",
        }
        return _cmd_remote_post(args.port, "/api/anc", {"mode": anc_map[args.mode]})
    if args.command == "eq":
        eq_map = {"balanced": 3, "vocals": 4, "bass": 5}
        return _cmd_remote_post(args.port, "/api/eq/preset", {"id": eq_map[args.preset]})
    if args.command == "find":
        return _cmd_remote_post(args.port, "/api/find", {"on": args.state == "on"})
    if args.command == "game":
        return _cmd_remote_post(args.port, "/api/feature", {"id": 0x06, "on": args.state == "on"})

    if args.headless:
        return asyncio.run(_run_headless_server(args.port))

    return run_desktop_app(
        preferred_port=args.port,
        tray_only=args.tray_only,
        browser_mode=args.browser,
    )
