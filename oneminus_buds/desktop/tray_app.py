"""Linux native PyQt6-WebEngine studio window, SNI system tray, and single-instance guard."""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

from aiohttp import web

from .. import __version__
from ..server import create_web_app, resolve_free_port
from ..services.session import BudsSessionService
from ..services.updater import UpdateService

ICON_SVG_PATH = Path(__file__).resolve().parent.parent.parent / "assets" / "icon.svg"


def runtime_dir() -> Path:
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg and os.path.isdir(xdg):
        return Path(xdg)
    return Path("/tmp")


def instance_socket_path() -> Path:
    return runtime_dir() / f"oneminus-buds-{os.getuid()}.sock"


def instance_url_path() -> Path:
    return runtime_dir() / f"oneminus-buds-{os.getuid()}.url"


def get_running_daemon_url() -> str | None:
    p = instance_url_path()
    if not p.exists():
        return None
    try:
        url = p.read_text(encoding="utf-8").strip()
        if url.startswith("http://127.0.0.1:"):
            return url
    except OSError:
        pass
    return None


def try_activate_existing_instance() -> bool:
    sock_path = instance_socket_path()
    if not sock_path.exists():
        return False
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(1.5)
    try:
        sock.connect(str(sock_path))
        sock.sendall(b"ACTIVATE\n")
        return True
    except OSError:
        try:
            sock_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False
    finally:
        sock.close()


class _BridgeThread(threading.Thread):
    """Runs the asyncio BudsSessionService + aiohttp localhost server on a worker thread."""

    def __init__(self, preferred_port: int = 5188) -> None:
        super().__init__(name="oneminus-bridge", daemon=True)
        self.preferred_port = preferred_port
        self.port = preferred_port
        self.base_url = ""
        self.ready_event = threading.Event()
        self.error: BaseException | None = None

        self.loop: asyncio.AbstractEventLoop | None = None
        self.session: BudsSessionService | None = None
        self.updater: UpdateService | None = None
        self.on_state_cb: Any = None
        self.on_activate_cb: Any = None
        self._stop_future: asyncio.Future[None] | None = None

    def run(self) -> None:
        try:
            asyncio.run(self._async_main())
        except BaseException as ex:
            self.error = ex
            self.ready_event.set()

    async def _async_main(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.port = resolve_free_port(self.preferred_port)
        self.base_url = f"http://127.0.0.1:{self.port}"

        session = BudsSessionService()
        updater = UpdateService()
        self.session = session
        self.updater = updater

        if self.on_state_cb is not None:
            session.add_state_listener(self.on_state_cb)

        app = create_web_app(session, updater, on_activate=self.on_activate_cb)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", self.port)
        await site.start()
        await session.start()

        try:
            instance_url_path().write_text(self.base_url, encoding="utf-8")
        except OSError:
            pass

        self._stop_future = self.loop.create_future()
        self.ready_event.set()
        try:
            await self._stop_future
        finally:
            await session.stop()
            await runner.cleanup()
            try:
                instance_url_path().unlink(missing_ok=True)
            except OSError:
                pass

    def call_coro(self, coro: Any) -> None:
        if self.loop is not None and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(coro, self.loop)

    def stop(self) -> None:
        if self.loop is not None and not self.loop.is_closed() and self._stop_future is not None:
            self.loop.call_soon_threadsafe(
                lambda: not self._stop_future.done() and self._stop_future.set_result(None)
            )


def _open_in_browser_app(url: str) -> None:
    target = f"{url.rstrip('/')}/?v={__version__}"
    for browser in ("chromium", "google-chrome-stable", "google-chrome", "brave", "vivaldi"):
        exe = shutil.which(browser)
        if exe:
            try:
                subprocess.Popen(
                    [exe, f"--app={target}", "--window-size=1380,920"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return
            except OSError:
                pass
    try:
        subprocess.Popen(
            ["xdg-open", target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        webbrowser.open(target)


def _start_instance_socket(on_activate: Any) -> socket.socket | None:
    sock_path = instance_socket_path()
    try:
        sock_path.unlink(missing_ok=True)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        srv.bind(str(sock_path))
        srv.listen(4)
    except OSError:
        srv.close()
        return None

    def _accept_loop() -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                break
            try:
                data = conn.recv(64)
                if b"ACTIVATE" in data:
                    on_activate()
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    threading.Thread(target=_accept_loop, name="single-instance-ipc", daemon=True).start()
    return srv


def run_desktop_app(
    preferred_port: int = 5188,
    tray_only: bool = False,
    browser_mode: bool = False,
) -> int:
    """Launch the Linux desktop studio (PyQt6-WebEngine + System Tray, or browser fallback)."""
    if try_activate_existing_instance():
        return 0

    if not browser_mode:
        try:
            return _run_qt_desktop(preferred_port, tray_only)
        except ImportError:
            pass

    return _run_browser_mode(preferred_port, open_immediately=not tray_only)


def _run_browser_mode(preferred_port: int, open_immediately: bool) -> int:
    bridge = _BridgeThread(preferred_port)
    bridge.on_activate_cb = lambda: _open_in_browser_app(bridge.base_url)
    bridge.start()
    bridge.ready_event.wait(timeout=8.0)
    if bridge.error is not None:
        print(f"Failed to start OneMinus + Buds bridge: {bridge.error}", file=sys.stderr)
        return 1

    ipc_sock = _start_instance_socket(lambda: _open_in_browser_app(bridge.base_url))
    if open_immediately:
        _open_in_browser_app(bridge.base_url)

    stop_ev = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_ev.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_ev.set())
    print(f"OneMinus + Buds Linux bridge running on {bridge.base_url}")
    try:
        stop_ev.wait()
    finally:
        bridge.stop()
        if ipc_sock is not None:
            ipc_sock.close()
            instance_socket_path().unlink(missing_ok=True)
    return 0


def _run_qt_desktop(preferred_port: int, tray_only: bool) -> int:
    from PyQt6.QtCore import QObject, QUrl, Qt, pyqtSignal
    from PyQt6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QShortcut
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

    DEFAULT_ZOOM = 1.12

    class _Signals(QObject):
        state_updated = pyqtSignal(dict)
        activate_requested = pyqtSignal()

    class _StudioPage(QWebEnginePage):
        def acceptNavigationRequest(self, url: QUrl, nav_type: QWebEnginePage.NavigationType, is_main_frame: bool) -> bool:
            if url.scheme() in ("http", "https") and url.host() not in ("127.0.0.1", "localhost"):
                QDesktopServices.openUrl(url)
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    class _StudioWindow(QMainWindow):
        def __init__(self, url: str, app_icon: QIcon, has_tray: bool) -> None:
            super().__init__()
            self._has_tray = has_tray
            self._force_quit = False
            self.setWindowTitle("OneMinus + Buds")
            self.setWindowIcon(app_icon)
            self.resize(1240, 840)
            self.setMinimumSize(820, 620)

            self.view = QWebEngineView(self)
            page = _StudioPage(self.view)
            page.setBackgroundColor(QColor("#EAE1CF"))
            self.view.setPage(page)
            self.view.setZoomFactor(DEFAULT_ZOOM)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            self.view.load(QUrl(f"{url.rstrip('/')}/?v={__version__}"))
            self.view.loadFinished.connect(lambda _ok: self.view.setZoomFactor(self._zoom))
            self._zoom = DEFAULT_ZOOM
            self.setCentralWidget(self.view)

            for seq, delta in (("Ctrl++", 0.08), ("Ctrl+=", 0.08), ("Ctrl+-", -0.08), ("Ctrl+0", 0.0)):
                sc = QShortcut(QKeySequence(seq), self)
                sc.activated.connect(lambda d=delta: self._step_zoom(d))

        def _step_zoom(self, delta: float) -> None:
            self._zoom = DEFAULT_ZOOM if delta == 0.0 else max(0.85, min(1.8, self._zoom + delta))
            self.view.setZoomFactor(self._zoom)

        def force_quit(self) -> None:
            self._force_quit = True
            self.close()

        def closeEvent(self, event: Any) -> None:
            if self._has_tray and not self._force_quit:
                event.hide()
                self.hide()
                event.ignore()
                return
            super().closeEvent(event)

    os.environ.setdefault("QT_LOGGING_RULES", "qt.webenginecontext.debug=false")
    app = QApplication(sys.argv)
    app.setApplicationName("OneMinus + Buds")
    app.setDesktopFileName("oneminus-buds")

    app_icon = QIcon(str(ICON_SVG_PATH)) if ICON_SVG_PATH.exists() else QIcon.fromTheme("audio-headphones")
    app.setWindowIcon(app_icon)

    signals = _Signals()
    bridge = _BridgeThread(preferred_port)
    bridge.on_state_cb = lambda snap: signals.state_updated.emit(snap)
    bridge.on_activate_cb = lambda: signals.activate_requested.emit()
    bridge.start()
    bridge.ready_event.wait(timeout=8.0)
    if bridge.error is not None:
        print(f"Failed to start OneMinus + Buds bridge: {bridge.error}", file=sys.stderr)
        return 1

    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    app.setQuitOnLastWindowClosed(not tray_available)

    window = _StudioWindow(bridge.base_url, app_icon, has_tray=tray_available)

    def _raise_window() -> None:
        window.show()
        window.setWindowState((window.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
        window.raise_()
        window.activateWindow()

    signals.activate_requested.connect(_raise_window)
    ipc_sock = _start_instance_socket(lambda: signals.activate_requested.emit())

    tray: QSystemTrayIcon | None = None
    find_state = {"active": False}

    if tray_available:
        tray = QSystemTrayIcon(app_icon, app)
        tray.setToolTip("OneMinus + Buds — Standby")
        menu = QMenu()
        status_action = QAction(f"OneMinus + Buds v{__version__}")
        status_action.setEnabled(False)
        open_action = QAction("Open OneMinus + Buds")
        reconnect_action = QAction("Reconnect Earbuds")

        anc_menu = QMenu("Noise Control (ANC)", menu)
        anc_deep = QAction("Noise Cancellation (Deep)")
        anc_trans = QAction("Transparency Mode")
        anc_off = QAction("Off")
        anc_menu.addAction(anc_deep)
        anc_menu.addAction(anc_trans)
        anc_menu.addAction(anc_off)

        find_action = QAction("Ring Find Buds")
        quit_action = QAction("Quit OneMinus + Buds")

        menu.addAction(status_action)
        menu.addSeparator()
        menu.addAction(open_action)
        menu.addAction(reconnect_action)
        menu.addMenu(anc_menu)
        menu.addAction(find_action)
        menu.addSeparator()
        menu.addAction(quit_action)

        tray.setContextMenu(menu)
        tray.show()

        open_action.triggered.connect(_raise_window)
        tray.activated.connect(
            lambda reason: _raise_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        reconnect_action.triggered.connect(lambda: bridge.session and bridge.session.request_connect())
        anc_deep.triggered.connect(
            lambda: bridge.session and bridge.call_coro(bridge.session.set_anc_mode_async("anc_deep"))
        )
        anc_trans.triggered.connect(
            lambda: bridge.session and bridge.call_coro(bridge.session.set_anc_mode_async("transparency"))
        )
        anc_off.triggered.connect(
            lambda: bridge.session and bridge.call_coro(bridge.session.set_anc_mode_async("off"))
        )
        find_action.triggered.connect(
            lambda: bridge.session and bridge.call_coro(bridge.session.find_buds_async(not find_state["active"]))
        )

        def _quit_app() -> None:
            if tray is not None:
                tray.hide()
            window.force_quit()
            app.quit()

        quit_action.triggered.connect(_quit_app)

        def _on_state_ui(snap: dict[str, Any]) -> None:
            find_state["active"] = bool(snap.get("findRingActive"))
            bat = snap.get("battery") or {}
            l_lvl = (bat.get("left") or {}).get("level")
            r_lvl = (bat.get("right") or {}).get("level")
            c_lvl = (bat.get("case") or {}).get("level") or snap.get("lastKnownCasePercent")
            l_s = str(l_lvl) if l_lvl is not None else "--"
            r_s = str(r_lvl) if r_lvl is not None else "--"
            c_s = str(c_lvl) if c_lvl is not None else "--"

            if snap.get("connected"):
                status_action.setText(f"Connected · L {l_s}% · R {r_s}% · C {c_s}%")
                tray.setToolTip(f"OneMinus + Buds ({l_s}%/{r_s}% | Case {c_s}%)")
            elif snap.get("connecting"):
                status_action.setText("Connecting over BlueZ...")
                tray.setToolTip("OneMinus + Buds — Connecting")
            else:
                status_action.setText("Standby (Waiting for earbuds)")
                tray.setToolTip("OneMinus + Buds — Standby")

            find_action.setText("Stop Find Buds Chime" if find_state["active"] else "Ring Find Buds")

        signals.state_updated.connect(_on_state_ui)
        if bridge.session is not None:
            _on_state_ui(bridge.session.get_snapshot())

    if not tray_only:
        _raise_window()

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    try:
        return app.exec()
    finally:
        bridge.stop()
        if ipc_sock is not None:
            ipc_sock.close()
            instance_socket_path().unlink(missing_ok=True)
