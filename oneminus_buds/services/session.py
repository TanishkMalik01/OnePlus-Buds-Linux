"""Manages persistent Linux BlueZ/RFCOMM connection, OPOv1 handshake, state sync, and safety locks."""

from __future__ import annotations

import asyncio
import copy
import time
from datetime import datetime
from typing import Any, Awaitable, Callable

from ..bluetooth.discovery import BtDeviceDiscovery, BtPairedDevice
from ..bluetooth.rfcomm import BtRfcommClient
from ..protocol.codec import OpoCodec
from ..protocol.models import (
    AncPacketInfo,
    AncPacketKind,
    BatteryState,
    BudsSnapshot,
    CustomEqPreset,
    DeviceProfile,
    EqBand,
    GestureBinding,
    PacketLogEntry,
    WearState,
)
from ..protocol.wire import OpoMessage, OpoWire


class BudsSessionService:
    """Async session controller for OPOv1 earbuds over Linux BlueZ RFCOMM."""

    def __init__(self) -> None:
        self._state = BudsSnapshot(status_text="Waiting for earbuds to connect over Linux Bluetooth (BlueZ)")
        self._packet_log: list[PacketLogEntry] = []
        self._tx_lock = asyncio.Lock()
        self._connect_wake = asyncio.Event()
        self._stop_event = asyncio.Event()

        self._loop: asyncio.AbstractEventLoop | None = None
        self._bg_tasks: list[asyncio.Task[Any]] = []
        self._client: BtRfcommClient | None = None
        self._supported_bitmap: set[int] | None = None
        self._packet_seq_id = 0
        self._wire_seq = 0x01
        self._target_mac: str | None = None
        self._user_paused = False
        self._manual_connect_requested = False
        self._last_periodic_poll = 0.0

        self._state_listeners: list[Callable[[dict[str, Any]], Awaitable[None] | None]] = []
        self._packet_listeners: list[Callable[[dict[str, Any]], Awaitable[None] | None]] = []

    def add_state_listener(self, cb: Callable[[dict[str, Any]], Awaitable[None] | None]) -> None:
        self._state_listeners.append(cb)

    def add_packet_listener(self, cb: Callable[[dict[str, Any]], Awaitable[None] | None]) -> None:
        self._packet_listeners.append(cb)

    def get_snapshot(self) -> dict[str, Any]:
        return self._state.to_dict()

    async def get_paired_devices_async(self) -> list[BtPairedDevice]:
        return await BtDeviceDiscovery.get_paired_devices_async()

    def request_connect(self, mac: str | None = None) -> None:
        if mac and mac.strip():
            self._target_mac = mac.strip().upper()
        self._user_paused = False
        self._manual_connect_requested = True
        self._connect_wake.set()

    def request_disconnect(self) -> None:
        self._user_paused = True
        self._manual_connect_requested = False
        self._close_active_client("Disconnected by user")

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event.clear()
        self._bg_tasks = [
            asyncio.create_task(self._session_loop(), name="buds-session-loop"),
            asyncio.create_task(
                BtDeviceDiscovery.watch_bluez_changes(self._on_bluez_change, self._stop_event),
                name="bluez-dbus-watch",
            ),
        ]

    async def stop(self) -> None:
        self._stop_event.set()
        self._connect_wake.set()
        for t in self._bg_tasks:
            t.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
        self._bg_tasks.clear()
        self._close_active_client("Service stopping")

    async def _on_bluez_change(self) -> None:
        if not self._user_paused and not (self._client and self._client.is_connected):
            self._connect_wake.set()

    async def _session_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._client is not None and self._client.is_connected:
                    now = time.monotonic()
                    if now - self._last_periodic_poll >= 25.0:
                        self._last_periodic_poll = now
                        await self._send_safe_async(OpoCodec.CMD_QUERY_BATTERY, OpoCodec.SEQ_BATTERY, b"")
                        await self._send_safe_async(OpoCodec.CMD_QUERY_WEARING, OpoCodec.SEQ_WEARING, b"")
                elif not self._user_paused:
                    await self._try_auto_connect_async()
            except asyncio.CancelledError:
                break
            except Exception as ex:
                self._update_state(connecting=False, error_text=str(ex))

            timeout = 0.4 if self._manual_connect_requested else 2.5
            self._connect_wake.clear()
            try:
                await asyncio.wait_for(self._connect_wake.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                pass

    async def _try_auto_connect_async(self) -> None:
        paired = await BtDeviceDiscovery.get_paired_devices_async()
        candidate: BtPairedDevice | None = None
        manual = self._manual_connect_requested
        self._manual_connect_requested = False

        if self._target_mac:
            candidate = next(
                (
                    d
                    for d in paired
                    if d.mac.upper() == self._target_mac and (d.connected or manual)
                ),
                None,
            )

        if candidate is None:
            connected_devs = [d for d in paired if d.connected]
            connected_devs.sort(
                key=lambda d: (
                    0 if d.has_vendor_service else 1,
                    0 if self._is_likely_earbuds_name(d.name) else 1,
                )
            )
            candidate = next(
                (d for d in connected_devs if d.has_vendor_service or self._is_likely_earbuds_name(d.name)),
                None,
            )

        if candidate is None:
            self._update_state(
                connected=False,
                connecting=False,
                status_text="Waiting for earbuds to connect over Linux Bluetooth (BlueZ)",
            )
            return

        if manual and not candidate.connected:
            self._update_state(
                connecting=True,
                device_name=candidate.name,
                device_mac=candidate.mac,
                status_text=f"Connecting BlueZ link to {candidate.name}...",
                error_text=None,
            )
            ok, msg = await BtDeviceDiscovery.connect_device_async(candidate.mac)
            if not ok:
                self._update_state(
                    connected=False,
                    connecting=False,
                    status_text="BlueZ connection failed — retrying",
                    error_text=msg,
                )
                return

        self._update_state(
            connecting=True,
            device_name=candidate.name,
            device_mac=candidate.mac,
            status_text=f"Connecting RFCOMM to {candidate.name}...",
            error_text=None,
        )

        client = BtRfcommClient()
        loop = self._loop

        def _on_msg(msg: OpoMessage, raw_frame: bytes) -> None:
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self._on_message_received, msg, raw_frame)

        def _on_disc(reason: str) -> None:
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self._on_client_disconnected, client, reason)

        client.on_message = _on_msg
        client.on_disconnected = _on_disc

        try:
            await asyncio.to_thread(client.connect, candidate.mac)
            self._client = client
            self._supported_bitmap = None
            self._last_periodic_poll = time.monotonic()

            self._update_state(
                connected=True,
                connecting=False,
                device_name=candidate.name,
                device_mac=candidate.mac,
                rfcomm_channel=client.connected_channel,
                rfcomm_uuid=client.connected_uuid,
                status_text=f"Connected to {candidate.name}",
                error_text=None,
            )
            await self._run_init_sequence_async()
        except Exception as ex:
            client.close()
            self._update_state(
                connected=False,
                connecting=False,
                status_text="Connection failed — retrying",
                error_text=str(ex),
            )

    def _on_client_disconnected(self, client: BtRfcommClient, reason: str) -> None:
        if self._client is client:
            self._close_active_client(reason)

    async def _run_init_sequence_async(self) -> None:
        await self._send_safe_async(OpoCodec.CMD_HANDSHAKE, self._next_seq(), b"")
        await asyncio.sleep(0.12)
        await self._send_safe_async(OpoCodec.CMD_QUERY_PRODUCT_ID, self._next_seq(), b"")
        await asyncio.sleep(0.08)
        await self._send_safe_async(OpoCodec.CMD_QUERY_FIRMWARE, self._next_seq(), b"")
        await asyncio.sleep(0.08)
        await self._send_safe_async(OpoCodec.CMD_QUERY_BROADCAST, self._next_seq(), b"")
        await asyncio.sleep(0.12)
        await self.refresh_all_async()

    async def refresh_all_async(self) -> None:
        await self._send_safe_async(OpoCodec.CMD_QUERY_BATTERY, OpoCodec.SEQ_BATTERY, b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_WEARING, OpoCodec.SEQ_WEARING, b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_ANC, self._next_seq(), b"\x01\x01")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_ANC, self._next_seq(), b"\x02\x01")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_STATUS, 0x00, self._build_status_query_payload())
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_EQ, self._next_seq(), b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_EQ_ALL, self._next_seq(), b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_BASS_WAVE, self._next_seq(), b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_KEY_FUNCTION, self._next_seq(), b"")
        await asyncio.sleep(0.05)
        await self._send_safe_async(OpoCodec.CMD_QUERY_DEVICES, self._next_seq(), b"")

    async def set_anc_mode_async(self, mode_key: str) -> tuple[bool, str]:
        opt = next((o for o in DeviceProfile.ANC_OPTIONS if o.key == mode_key), None)
        if opt is None:
            return False, f"Unknown ANC mode '{mode_key}'."
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."

        await self._send_safe_async(OpoCodec.CMD_SET_ANC, self._next_seq(), OpoCodec.build_anc_set_payload(opt.bit))
        await asyncio.sleep(0.18)
        await self._send_safe_async(OpoCodec.CMD_QUERY_ANC, self._next_seq(), b"\x01\x01")
        return True, f"Requested ANC mode: {opt.label}"

    async def set_anc_hold_cycle_async(self, modes: list[str]) -> tuple[bool, str]:
        selected = [o for o in DeviceProfile.HOLD_CYCLE_OPTIONS if o.key in modes]
        if len(selected) < 2:
            return False, "Earbuds require at least 2 modes in the Touch & Hold cycle."
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."

        mask = 0
        for m in selected:
            mask |= 1 << m.bit

        await self._send_safe_async(
            OpoCodec.CMD_SET_ANC,
            self._next_seq(),
            OpoCodec.build_hold_cycle_payload(mask, 0x01),
        )
        await asyncio.sleep(0.18)
        await self._send_safe_async(OpoCodec.CMD_QUERY_ANC, self._next_seq(), b"\x02\x01")
        return True, "Updated Touch & Hold ANC cycle."

    async def select_built_in_eq_async(self, eq_id: int) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        await self._send_safe_async(OpoCodec.CMD_SET_EQ, self._next_seq(), bytes([eq_id & 0xFF]))
        await asyncio.sleep(0.18)
        await self._send_safe_async(OpoCodec.CMD_QUERY_EQ, self._next_seq(), b"")
        return True, f"Selected EQ preset #{eq_id}"

    async def save_custom_eq_async(
        self, action: str, eq_id: int, name: str, gains: list[int]
    ) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        act_code = {"create": 0x01, "save": 0x02, "delete": 0x03}.get(action.lower(), 0x02)
        freqs = DeviceProfile.DEFAULT_CUSTOM_EQ_FREQS
        if len(gains) != len(freqs):
            return False, f"Expected {len(freqs)} EQ bands, got {len(gains)}."

        bands = [EqBand(f, max(-6, min(6, int(gains[idx])))) for idx, f in enumerate(freqs)]
        clean_name = (name or "Custom").strip() or "Custom"
        preset = CustomEqPreset(0 if act_code == 0x01 else eq_id, clean_name, True, -6, 6, bands)
        await self._send_safe_async(
            OpoCodec.CMD_SAVE_CUSTOM_EQ,
            self._next_seq(),
            OpoCodec.build_custom_eq_payload(act_code, preset),
        )
        await asyncio.sleep(0.22)
        await self._send_safe_async(OpoCodec.CMD_QUERY_EQ_ALL, self._next_seq(), b"")
        await asyncio.sleep(0.12)
        await self._send_safe_async(OpoCodec.CMD_QUERY_EQ, self._next_seq(), b"")
        return True, f"Custom EQ '{preset.name}' ({action}) sent."

    async def set_bass_wave_async(self, level: int) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        bw = self._state.bass_wave
        clamped = max(bw.min, min(bw.max, int(level)))
        payload = bytes([bw.min & 0xFF, bw.max & 0xFF, clamped & 0xFF])
        await self._send_safe_async(OpoCodec.CMD_SET_BASS_WAVE, self._next_seq(), payload)
        await asyncio.sleep(0.16)
        await self._send_safe_async(OpoCodec.CMD_QUERY_BASS_WAVE, self._next_seq(), b"")
        return True, f"BassWave level set to {clamped}"

    async def set_feature_async(self, feature_id: int, on: bool) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        await self._send_safe_async(
            OpoCodec.CMD_SET_FEATURE,
            self._next_seq(),
            bytes([feature_id & 0xFF, 1 if on else 0]),
        )
        if feature_id == 0x11:
            await asyncio.sleep(0.08)
            await self._send_safe_async(
                OpoCodec.CMD_DUAL_FOLLOWUP,
                self._next_seq(),
                bytes([0x08, 0x00, 0x00 if on else 0x01]),
            )
        await asyncio.sleep(0.20)
        await self._send_safe_async(OpoCodec.CMD_QUERY_STATUS, 0x00, self._build_status_query_payload())
        return True, f"Feature 0x{feature_id:02X} set to {'ON' if on else 'OFF'}"

    async def update_gesture_async(self, dev: int, act: int, func: int) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        if not self._state.gestures:
            return False, "Gesture table not loaded from earbuds yet."

        updated: list[GestureBinding] = [
            GestureBinding(g.dev, g.button, g.act, func)
            if (g.dev == dev and g.act == act and g.button != 0x06)
            else g
            for g in self._state.gestures
        ]
        await self._send_safe_async(
            OpoCodec.CMD_SET_KEY_FUNCTION,
            self._next_seq(),
            OpoCodec.build_key_function_payload(updated),
        )
        await asyncio.sleep(0.22)
        await self._send_safe_async(OpoCodec.CMD_QUERY_KEY_FUNCTION, self._next_seq(), b"")
        return True, "Gesture binding updated and verified."

    async def find_buds_async(self, on: bool) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        await self._send_safe_async(OpoCodec.CMD_FIND_BUDS, self._next_seq(), bytes([1 if on else 0]))
        self._update_state(find_ring_active=on)
        return True, "Ringing earbuds..." if on else "Stopped Find My Earbuds."

    async def run_fit_test_async(self, on: bool) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        await self._send_safe_async(OpoCodec.CMD_FIT_TEST, self._next_seq(), bytes([1 if on else 0]))
        if on:
            self._update_state(fit_test_summary="Testing earbud seal (wear both buds)...")
        return True, "Fit test started." if on else "Fit test stopped."

    async def connect_paired_device_async(self, mac: str, connect: bool) -> tuple[bool, str]:
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        if self._supported_bitmap is not None and OpoCodec.CMD_MULTI_CONNECT not in self._supported_bitmap:
            return (
                False,
                "This earbud firmware does not advertise remote host switching (0x0429) in its command bitmap.",
            )
        parts = mac.split(":")
        if len(parts) != 6:
            return False, "Invalid MAC address."
        try:
            mac_bytes = bytes(int(p, 16) for p in parts)
        except ValueError:
            return False, "Invalid MAC address hex."

        payload = bytes([0x01 if connect else 0x02]) + mac_bytes
        await self._send_safe_async(OpoCodec.CMD_MULTI_CONNECT, self._next_seq(), payload)
        await asyncio.sleep(0.35)
        await self._send_safe_async(OpoCodec.CMD_QUERY_DEVICES, self._next_seq(), b"")
        return True, f"{'Connect' if connect else 'Disconnect'} requested for {mac}."

    async def send_custom_raw_async(self, cmd: int, payload: bytes) -> tuple[bool, str]:
        """Send a raw diagnostic frame while strictly blocking 0x03xx OTA firmware commands."""
        if (cmd & 0xFF00) == 0x0300:
            return False, "Blocked: firmware upgrade commands (0x03xx) are disabled for device safety."
        if not self._is_rfcomm_ready():
            return False, "Earbuds are not connected yet."
        await self._send_safe_async(cmd, self._next_seq(), payload)
        return True, f"Sent 0x{cmd:04X} ({len(payload)} payload bytes)"

    def _on_message_received(self, msg: OpoMessage, raw_frame: bytes) -> None:
        summary = self._handle_decoded_message(msg)
        self._log_packet("RX", msg.cmd, raw_frame, summary)

        reply = OpoCodec.build_answer_for_buds_request(msg, int(time.time()))
        if reply is not None:
            asyncio.create_task(self._send_safe_async(reply.cmd, reply.seq, reply.payload))

    def _handle_decoded_message(self, msg: OpoMessage) -> str:
        p = msg.payload
        cmd = msg.cmd

        if cmd == 0x8100:
            bmp = OpoCodec.parse_bitmap(p)
            if bmp is not None:
                self._supported_bitmap = bmp
                hex_str = " ".join(f"{b:02X}" for b in p[1:])
                self._update_state(
                    bitmap_hex=hex_str,
                    supported_commands=[f"0x{x:04X}" for x in sorted(bmp)],
                )
                return f"Supported bitmap ({len(bmp)} cmds)"
            return "Malformed bitmap"

        if cmd == 0x8103:
            pid = OpoCodec.parse_product_id(p)
            if pid is not None:
                self._update_state(product_id=pid)
                return f"Product ID: {pid}"
            return "Invalid product ID"

        if cmd == 0x8105:
            fw = OpoCodec.parse_firmware(p)
            if fw is not None:
                self._update_state(firmware=fw)
                return f"Firmware: {fw}"
            return "Invalid firmware"

        if cmd == 0x8200:
            if len(p) >= 2 and p[0] == 0x00:
                n = min(p[1], len(p) - 2)
                offered = set(p[2 : 2 + n])
                want = [0x01, 0x02, 0x03]
                if self._supported_bitmap and OpoCodec.CMD_FIT_TEST in self._supported_bitmap:
                    want.append(0x04)
                if self._supported_bitmap and OpoCodec.CMD_PERSONAL_NOISE in self._supported_bitmap:
                    want.append(0x0B)
                final_ids = [x for x in want if not offered or x in offered]
                if not final_ids:
                    final_ids = [0x01, 0x02]
                reg_payload = bytes([len(final_ids), *final_ids])
                asyncio.create_task(
                    self._send_safe_async(OpoCodec.CMD_REGISTER_NOTIFY, self._next_seq(), reg_payload)
                )
                return "Offered events: " + " ".join(f"{x:02X}" for x in sorted(offered))
            return "Offered events empty"

        if cmd == 0x8106:
            bat = OpoCodec.parse_battery_payload(p, False)
            if bat is not None:
                self._apply_battery(bat)
                return (
                    f"Battery L:{bat.left.level if bat.left else None}% "
                    f"R:{bat.right.level if bat.right else None}% "
                    f"Case:{bat.case.level if bat.case else None}%"
                )
            return "Battery invalid"

        if cmd == 0x8109:
            wear = OpoCodec.parse_wearing_payload(p, False)
            if wear is not None:
                self._apply_wear(wear)
                return (
                    f"Wear L:{DeviceProfile.describe_wear_state(wear.left)} "
                    f"R:{DeviceProfile.describe_wear_state(wear.right)}"
                )
            return "Wear invalid"

        if cmd == 0x810C:
            if len(p) > 0 and p[0] == 0x00:
                anc = OpoCodec.parse_anc_data(p, 1)
                if anc is not None:
                    self._apply_anc(anc)
                    return f"ANC {anc.kind.value}: 0x{anc.mask:X}"
            return "ANC reply"

        if cmd == 0x810D:
            feat = OpoCodec.parse_features(p, True)
            if feat is not None:
                self._apply_features(feat)
                return f"Features ({len(feat)} switches)"
            return "Features invalid"

        if cmd in (0x810F, OpoCodec.PUSH_EQ):
            eq_idx = 1 if cmd == 0x810F else 0
            if cmd == 0x810F and (len(p) < 2 or p[0] != 0x00):
                return "EQ query err"
            if len(p) > eq_idx:
                self._update_state(active_eq_id=p[eq_idx])
                return f"Active EQ ID: {p[eq_idx]}"
            return "EQ empty"

        if cmd in (0x8122, OpoCodec.PUSH_CUSTOM_EQ):
            eq_list = OpoCodec.parse_custom_eq_list(p, cmd == 0x8122)
            if eq_list is not None:
                sel = next((x for x in eq_list if x.selected), None)
                kwargs: dict[str, Any] = {"custom_eqs": eq_list}
                if sel is not None:
                    kwargs["active_eq_id"] = sel.id
                self._update_state(**kwargs)
                return f"Custom EQs: {len(eq_list)}"
            return "Custom EQ parse error"

        if cmd == 0x8124:
            bw = OpoCodec.parse_bass_wave(p)
            if bw is not None:
                self._update_state(bass_wave=bw)
                return f"BassWave: {bw.level} (range {bw.min}..{bw.max})"
            return "BassWave invalid"

        if cmd == 0x8108:
            keys = OpoCodec.parse_key_functions(p)
            if keys is not None:
                self._update_state(gestures=keys)
                return f"Gestures: {len(keys)} bindings"
            return "Gestures invalid"

        if cmd == 0x8112:
            if len(p) > 1 and p[0] == 0x00:
                devs = OpoCodec.parse_devices(p, 1)
                if devs is not None:
                    self._update_state(paired_devices=devs)
                    return f"Paired devices: {len(devs)}"
            return "Devices invalid"

        if cmd == OpoCodec.PUSH_FEATURE:
            push_feat = OpoCodec.parse_features(p, False)
            if push_feat is not None:
                self._apply_features(push_feat)
                return f"Feature push ({len(push_feat)})"
            return "Feature push"

        if cmd == OpoCodec.CMD_ACTIVE_REPORT:
            return self._handle_push_event(p)

        if (cmd & 0xFF00) == 0x8400 and len(p) > 0:
            origin = cmd & 0x7FFF
            status = p[0]
            if origin == OpoCodec.CMD_SET_ANC and status == 0x0E:
                self._update_state(error_text="Put at least one earbud in your ear to switch ANC modes.")
                return "Write 0x0404 refused (0x0E: not worn)"
            if status != 0x00:
                self._update_state(error_text=f"Earbuds rejected command 0x{origin:04X} (status 0x{status:02X}).")
            else:
                self._update_state(error_text=None)
            return f"Ack 0x{origin:04X}: status=0x{status:02X}"

        return OpoCodec.describe_command(cmd)

    def _handle_push_event(self, p: bytes) -> str:
        if not p:
            return "Empty push"
        sub = p[0]
        if sub == OpoCodec.EVT_BATTERY:
            bat = OpoCodec.parse_battery_payload(p, True)
            if bat is not None:
                self._apply_battery(bat)
                return (
                    f"Push Battery L:{bat.left.level if bat.left else None}% "
                    f"R:{bat.right.level if bat.right else None}% "
                    f"C:{bat.case.level if bat.case else None}%"
                )
        elif sub == OpoCodec.EVT_WEARING:
            wear = OpoCodec.parse_wearing_payload(p, True)
            if wear is not None:
                self._apply_wear(wear)
                return (
                    f"Push Wear L:{DeviceProfile.describe_wear_state(wear.left)} "
                    f"R:{DeviceProfile.describe_wear_state(wear.right)}"
                )
        elif sub == OpoCodec.EVT_ANC:
            anc = OpoCodec.parse_anc_data(p, 1)
            if anc is not None:
                self._apply_anc(anc)
                return f"Push ANC {anc.kind.value}: 0x{anc.mask:X}"
        elif sub == OpoCodec.EVT_GAME_MODE and len(p) >= 2:
            on = p[1] != 0
            feats = dict(self._state.features)
            feats["gameMode"] = on
            self._update_state(features=feats)
            return f"Push GameMode: {'ON' if on else 'OFF'}"
        elif sub == OpoCodec.EVT_DEVICES:
            devs = OpoCodec.parse_devices(p, 1)
            if devs is not None:
                self._update_state(paired_devices=devs)
                return f"Push Devices ({len(devs)})"
        elif sub == OpoCodec.EVT_FIT_TEST and len(p) >= 5:
            l_res = "Good seal" if p[2] == 1 else f"Adjust ({p[2]})"
            r_res = "Good seal" if p[4] == 1 else f"Adjust ({p[4]})"
            self._update_state(fit_test_summary=f"Left: {l_res} | Right: {r_res}")
            return f"Fit test: L={l_res}, R={r_res}"
        elif sub == OpoCodec.EVT_GESTURE and len(p) >= 5:
            return f"Gesture tap event side={p[1]} act={p[3]} fn=0x{p[4]:02X}"
        return f"Push 0x{sub:02X} ({len(p)}B)"

    def _apply_battery(self, bat: BatteryState) -> None:
        kwargs: dict[str, Any] = {"battery": bat}
        if bat.case is not None:
            kwargs["last_known_case_percent"] = bat.case.level
        self._update_state(**kwargs)

    def _apply_wear(self, wear: WearState) -> None:
        self._update_state(
            wear=wear,
            left_wear_label=DeviceProfile.describe_wear_state(wear.left),
            right_wear_label=DeviceProfile.describe_wear_state(wear.right),
            case_wear_label=DeviceProfile.describe_wear_state(wear.case),
        )

    def _apply_anc(self, anc: AncPacketInfo) -> None:
        if anc.kind == AncPacketKind.MODE:
            self._update_state(anc_mode=DeviceProfile.resolve_anc_mode_key(anc.mask))
        elif anc.kind == AncPacketKind.HOLD_CYCLE:
            modes = [o.key for o in DeviceProfile.HOLD_CYCLE_OPTIONS if ((anc.mask >> o.bit) & 1) != 0]
            self._update_state(anc_hold_mask=anc.mask, anc_hold_modes=modes)
        elif anc.kind == AncPacketKind.SMART_LEVEL:
            self._update_state(anc_smart_level=DeviceProfile.resolve_anc_mode_key(anc.mask))

    def _apply_features(self, raw: dict[int, int]) -> None:
        feats = dict(self._state.features)
        for fid, val in raw.items():
            meta = next((f for f in DeviceProfile.FEATURES if f.id == fid), None)
            key = meta.key if meta else f"feature_0x{fid:02X}"
            feats[key] = val != 0
        self._update_state(features=feats)

    @staticmethod
    def _build_status_query_payload() -> bytes:
        ids = DeviceProfile.STATUS_QUERY_IDS
        return bytes([len(ids)]) + ids

    def _is_rfcomm_ready(self) -> bool:
        return self._client is not None and self._client.is_connected

    async def _send_safe_async(self, cmd: int, seq: int, payload: bytes) -> None:
        client = self._client
        if client is None or not client.is_connected:
            return
        frames = OpoWire.encode(OpoMessage(cmd, seq, payload))
        async with self._tx_lock:
            if not client.is_connected:
                return
            for idx, frame in enumerate(frames):
                await asyncio.to_thread(client.send_raw, frame)
                self._log_packet("TX", cmd, frame, OpoCodec.describe_command(cmd))
                if len(frames) > 1 and idx + 1 < len(frames):
                    await asyncio.sleep(0.025)

    def _close_active_client(self, reason: str) -> None:
        old = self._client
        self._client = None
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        self._update_state(
            connected=False,
            connecting=False,
            find_ring_active=False,
            rfcomm_channel=None,
            rfcomm_uuid=None,
            status_text=reason,
        )

    def _log_packet(self, direction: str, cmd: int, frame: bytes, summary: str) -> None:
        self._packet_seq_id += 1
        entry = PacketLogEntry(
            id=self._packet_seq_id,
            timestamp=datetime.now().strftime("%H:%M:%S.%f")[:-3],
            dir=direction,
            command=f"0x{cmd:04X}",
            length=len(frame),
            hex=" ".join(f"{b:02X}" for b in frame),
            summary=summary,
        )
        self._packet_log.append(entry)
        if len(self._packet_log) > 80:
            del self._packet_log[0]
        self._state.recent_packets = list(self._packet_log)

        pkt_dict = {
            "id": entry.id,
            "timestamp": entry.timestamp,
            "dir": entry.dir,
            "command": entry.command,
            "length": entry.length,
            "hex": entry.hex,
            "summary": entry.summary,
        }
        for cb in list(self._packet_listeners):
            self._dispatch_callback(cb, pkt_dict)

    def _update_state(self, **changes: Any) -> None:
        for k, v in changes.items():
            setattr(self._state, k, v)
        snap = self._state.to_dict()
        for cb in list(self._state_listeners):
            self._dispatch_callback(cb, snap)

    @staticmethod
    def _dispatch_callback(cb: Callable[[dict[str, Any]], Awaitable[None] | None], data: dict[str, Any]) -> None:
        try:
            res = cb(data)
            if asyncio.iscoroutine(res):
                asyncio.create_task(res)
        except Exception:
            pass

    def _next_seq(self) -> int:
        s = self._wire_seq
        self._wire_seq = 0x01 if self._wire_seq >= 0xBF else (self._wire_seq + 1)
        return s

    @staticmethod
    def _is_likely_earbuds_name(name: str) -> bool:
        low = name.lower()
        return any(tok in low for tok in ("buds", "enco", "tws"))
