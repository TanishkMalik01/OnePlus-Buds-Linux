"""Discovers paired Linux BlueZ Bluetooth devices via D-Bus with bluetoothctl fallback."""

from __future__ import annotations

import asyncio
import re
import subprocess
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from ..protocol.codec import OpoCodec

try:
    from dbus_fast import BusType, Message
    from dbus_fast.aio import MessageBus
    HAS_DBUS_FAST = True
except ImportError:
    HAS_DBUS_FAST = False


@dataclass(frozen=True, slots=True)
class BtPairedDevice:
    mac: str
    name: str
    connected: bool
    has_vendor_service: bool
    paired: bool = True
    uuids: tuple[str, ...] = field(default_factory=tuple)
    dbus_path: str = ""
    battery_percent: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "mac": self.mac,
            "name": self.name,
            "connected": self.connected,
            "hasVendorService": self.has_vendor_service,
            "paired": self.paired,
            "batteryPercent": self.battery_percent,
        }


def _has_vendor_uuid(uuids: list[str] | tuple[str, ...]) -> bool:
    norm = {u.lower() for u in uuids}
    return any(v.lower() in norm for v in OpoCodec.VENDOR_UUIDS)


class BtDeviceDiscovery:
    """Enumerates paired BlueZ devices and optionally watches BlueZ D-Bus state changes."""

    @staticmethod
    async def get_paired_devices_async() -> list[BtPairedDevice]:
        if HAS_DBUS_FAST:
            try:
                return await BtDeviceDiscovery._query_bluez_dbus()
            except Exception:
                pass
        return await asyncio.to_thread(BtDeviceDiscovery._query_bluetoothctl_sync)

    @staticmethod
    def get_paired_devices() -> list[BtPairedDevice]:
        return BtDeviceDiscovery._query_bluetoothctl_sync()

    @staticmethod
    async def _query_bluez_dbus() -> list[BtPairedDevice]:
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        try:
            reply = await bus.call(
                Message(
                    destination="org.bluez",
                    path="/",
                    interface="org.freedesktop.DBus.ObjectManager",
                    member="GetManagedObjects",
                )
            )
            if not reply.body:
                return []
            managed = reply.body[0]
            devices: list[BtPairedDevice] = []
            for path, ifaces in managed.items():
                dev_props = ifaces.get("org.bluez.Device1")
                if not dev_props:
                    continue
                paired = bool(dev_props.get("Paired").value) if "Paired" in dev_props else False
                connected = bool(dev_props.get("Connected").value) if "Connected" in dev_props else False
                if not paired and not connected:
                    continue

                mac = str(dev_props.get("Address").value).upper() if "Address" in dev_props else ""
                if not mac:
                    continue
                name_var = dev_props.get("Alias") or dev_props.get("Name")
                name = str(name_var.value) if name_var is not None else mac
                uuids_var = dev_props.get("UUIDs")
                uuids = tuple(str(u).lower() for u in uuids_var.value) if uuids_var is not None else ()

                bat_pct: int | None = None
                bat_iface = ifaces.get("org.bluez.Battery1")
                if bat_iface and "Percentage" in bat_iface:
                    bat_pct = int(bat_iface["Percentage"].value)

                devices.append(
                    BtPairedDevice(
                        mac=mac,
                        name=name,
                        connected=connected,
                        has_vendor_service=_has_vendor_uuid(uuids),
                        paired=paired,
                        uuids=uuids,
                        dbus_path=path,
                        battery_percent=bat_pct,
                    )
                )
            devices.sort(key=lambda d: (not d.connected, not d.has_vendor_service, d.name.lower()))
            return devices
        finally:
            bus.disconnect()

    @staticmethod
    def _query_bluetoothctl_sync() -> list[BtPairedDevice]:
        try:
            res = subprocess.run(
                ["bluetoothctl", "devices", "Paired"],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            lines = res.stdout.splitlines()
            if not lines:
                res2 = subprocess.run(
                    ["bluetoothctl", "devices"],
                    capture_output=True,
                    text=True,
                    timeout=3.0,
                    check=False,
                )
                lines = res2.stdout.splitlines()
        except Exception:
            return []

        devices: list[BtPairedDevice] = []
        pattern = re.compile(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)")
        for line in lines:
            m = pattern.search(line.strip())
            if not m:
                continue
            mac = m.group(1).upper()
            name = m.group(2).strip() or mac
            connected = False
            paired = True
            uuids: list[str] = []
            try:
                info = subprocess.run(
                    ["bluetoothctl", "info", mac],
                    capture_output=True,
                    text=True,
                    timeout=2.5,
                    check=False,
                )
                for iline in info.stdout.splitlines():
                    s = iline.strip()
                    if s.startswith("Connected:"):
                        connected = s.endswith("yes")
                    elif s.startswith("Paired:"):
                        paired = s.endswith("yes")
                    elif s.startswith("UUID:"):
                        um = re.search(r"\(([0-9a-fA-F-]+)\)", s)
                        if um:
                            uuids.append(um.group(1).lower())
            except Exception:
                pass

            devices.append(
                BtPairedDevice(
                    mac=mac,
                    name=name,
                    connected=connected,
                    has_vendor_service=_has_vendor_uuid(uuids),
                    paired=paired,
                    uuids=tuple(uuids),
                )
            )
        devices.sort(key=lambda d: (not d.connected, not d.has_vendor_service, d.name.lower()))
        return devices

    @staticmethod
    async def connect_device_async(mac: str) -> tuple[bool, str]:
        """Ask BlueZ to establish classic ACL/audio connection if device is currently offline."""
        norm_mac = mac.strip().upper()
        if HAS_DBUS_FAST:
            try:
                devs = await BtDeviceDiscovery._query_bluez_dbus()
                target = next((d for d in devs if d.mac == norm_mac), None)
                if target and target.connected:
                    return True, "Already connected in BlueZ."
                if target and target.dbus_path:
                    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
                    try:
                        reply = await bus.call(
                            Message(
                                destination="org.bluez",
                                path=target.dbus_path,
                                interface="org.bluez.Device1",
                                member="Connect",
                            )
                        )
                        if reply.message_type.name == "ERROR":
                            err_msg = str(reply.body[0]) if reply.body else "BlueZ Connect failed"
                            return False, err_msg
                        return True, f"BlueZ connected {target.name}."
                    finally:
                        bus.disconnect()
            except Exception as ex:
                return False, str(ex)

        res = await asyncio.to_thread(
            subprocess.run,
            ["bluetoothctl", "connect", norm_mac],
            capture_output=True,
            text=True,
            timeout=10.0,
            check=False,
        )
        ok = res.returncode == 0
        msg = (res.stdout or res.stderr or "").strip() or ("Connected." if ok else "Connection failed.")
        return ok, msg

    @staticmethod
    async def watch_bluez_changes(
        on_change: Callable[[], Awaitable[None]],
        stop_event: asyncio.Event,
    ) -> None:
        """Listen for BlueZ Device1 Connected changes so reconnect is instant."""
        if not HAS_DBUS_FAST:
            await stop_event.wait()
            return

        bus: MessageBus | None = None
        try:
            bus = await MessageBus(bus_type=BusType.SYSTEM).connect()

            def _handler(msg: Message) -> None:
                if msg.member != "PropertiesChanged" or not msg.body:
                    return
                iface = msg.body[0]
                if iface == "org.bluez.Device1":
                    changed = msg.body[1] if len(msg.body) > 1 else {}
                    if "Connected" in changed:
                        asyncio.create_task(on_change())

            bus.add_message_handler(_handler)
            await bus.call(
                Message(
                    destination="org.freedesktop.DBus",
                    path="/org/freedesktop/DBus",
                    interface="org.freedesktop.DBus",
                    member="AddMatch",
                    signature="s",
                    body=["type='signal',sender='org.bluez',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged'"],
                )
            )
            await stop_event.wait()
        except Exception:
            await stop_event.wait()
        finally:
            if bus is not None:
                try:
                    bus.disconnect()
                except Exception:
                    pass
