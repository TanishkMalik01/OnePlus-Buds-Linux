# OneMinus + Buds (Linux) (`v1.2.1`)

An independent, clean-room **MIT open-source** Linux desktop control studio, PipeWire per-app ear splitter, CLI, and Three.js 3D workspace for OPOv1 Bluetooth Classic RFCOMM wireless earbuds — tune ANC, 6-band custom EQ, BassWave, touch gestures, multi-host connections, and live per-bud telemetry directly from Linux without needing your phone.

- **Interactive 3D Web Demo (GitHub Pages):** [tanishkmalik01.github.io/OnePlus-Buds-Linux](https://tanishkmalik01.github.io/OnePlus-Buds-Linux/)
- **Upstream Inspiration:** Linux native port & enhancement of [`XYRDO/oneminus-buds`](https://github.com/XYRDO/oneminus-buds)
- **Legal & Compliance Notice:** See [LEGAL.md](LEGAL.md)

---

## Legal Disclaimer & Safety Boundaries

> **Unofficial Community Utility — Not Affiliated with Any OEM:** OneMinus + Buds (Linux) is an independent clean-room open-source interoperability utility. It is not endorsed by or associated with OnePlus, OPPO, realme, or any hardware vendor.

- **100% Original MIT Source Code:** Zero vendor APK code, zero proprietary libraries, zero OEM brand logos, and zero copyrighted firmware files.
- **Unprivileged User Space:** Uses standard Linux BlueZ D-Bus, raw L2CAP SDP (`PSM 1`), `AF_BLUETOOTH` RFCOMM sockets, and PipeWire/PulseAudio `pactl` — no root privileges or `bluetoothd --compat` needed.
- **Firmware Safety Lock:** All `0x03xx` OTA firmware commands are hard-blocked (`oneminus_buds/services/session.py` & `/api/raw`).
- **Localhost Only:** Binds strictly to `127.0.0.1` with zero telemetry.

---

## Features

- **Native Linux Desktop Window & System Tray (`PyQt6-WebEngine` + `QSystemTrayIcon`):**
  - Tactile **Archival Cotton Paper** & **Dark Ink** tabbed studio UI (`01 Buds & Noise`, `02 Equalizer`, `03 Touch & Device`, `04 Ear Splitter`, `05 Diagnostics`) featuring mechanical Noise Control rocker keys, a rotary BassWave dial knob, millimeter-grid custom EQ faders, and an interactive earbud touch schematic, plus Wayland/X11 SNI system tray quick controls (live battery tooltip, ANC Deep/Transparency/Off toggles, Find Buds, Reconnect), single-instance IPC socket activation, and automatic `--browser` fallback if PyQt6 is absent.
- **Zero-Dependency L2CAP SDP + BlueZ RFCOMM:**
  - Automatically discovers paired BlueZ devices via D-Bus (`org.bluez.ObjectManager`), watches `PropertiesChanged` signals for instant reconnect, resolves vendor SDP UUIDs (`0x079A` / `0x1107` / `0x1101`) over L2CAP PSM 1 without `sdptool`, and maintains an async OPOv1 RFCOMM session.
- **Interactive 3D Earbuds View (`Three.js`):**
  - Articulated charging case + twin sculpted earbuds on a turntable scale in **Starry Black**, **Soft Jade**, and **Moonlight Pearl**, synced automatically to live case/wear telemetry with drag-to-orbit inspection.
- **Complete Audio & Hardware Tuning:**
  - **Noise Control:** Deep, Moderate, Mild, Auto, Transparency, Off, and Touch & Hold switch cycle configuration.
  - **6-Band EQ & BassWave:** Built-in EQ presets, up to 3 custom on-bud EQ slots (`62Hz–16kHz`) with live Bezier curve graph paper plot and draggable analog faders, Quick Starting Curves, and BassWave (`-10` to `+10`) rotary dial.
  - **Touch & Device:** Interactive Left/Right earbud schematic with tap & hold remapping, Wear Detection, Game Mode, Dual Connection, Personalized ANC, Golden Sound, Earbud Fit Test, paired hosts list, and **Find My Buds** chime.
- **PipeWire / PulseAudio Per-App Ear Splitter (`pactl`):**
  - Route active Linux audio streams individually to **Left**, **Both**, or **Right** while preserving per-app volume levels and maintaining sticky routes across new streams.
- **CLI & Waybar Integration:**
  - Control ANC, EQ, Game Mode, Find Buds, or output Waybar JSON (`oneminus-buds status --waybar`) from scripts and keybindings.
- **Advanced & Protocol Inspector:**
  - Switch BlueZ target device, inspect firmware/product/capability metadata, preview 3D poses, or send safe diagnostic OPOv1 frames with live TX/RX hex logging (`0x03xx` OTA commands blocked).

---

## Architecture

| Module | Responsibility |
| --- | --- |
| `oneminus_buds/bluetooth/discovery.py` | BlueZ 5 D-Bus device discovery (`org.bluez`), live `PropertiesChanged` watcher, `bluetoothctl` fallback |
| `oneminus_buds/bluetooth/sdp.py` | Clean-room L2CAP PSM 1 SDP client & Data Element parser for RFCOMM channel resolution |
| `oneminus_buds/bluetooth/rfcomm.py` | Asynchronous `AF_BLUETOOTH` / `BTPROTO_RFCOMM` stream socket client |
| `oneminus_buds/protocol/wire.py` | `0xAA` start-byte framing, LEB128 lengths, and sliced packet reassembly |
| `oneminus_buds/protocol/codec.py` | Builders and parsers for battery, wear, ANC, EQ, BassWave, gestures, devices, and bitmaps |
| `oneminus_buds/audio/splitter.py` | PipeWire / PulseAudio per-app `pactl` Left / Both / Right stereo channel splitter |
| `oneminus_buds/services/session.py` | Handshake, read-back verification, WebSocket notifications, and `0x03xx` OTA blocking |
| `oneminus_buds/server.py` | Loopback-only (`127.0.0.1`) `aiohttp` HTTP + WebSocket API & Waybar endpoint |
| `oneminus_buds/desktop/tray_app.py` | Single-instance Unix socket guard, PyQt6-WebEngine studio window, SNI tray, and browser fallback |
| `oneminus_buds/web/` | Tactile hardware console UI + Three.js 3D studio |
| `docs/` | Serverless GitHub Pages 3D demo (`./` relative paths + simulated OPOv1/PipeWire engine) |

---

## Quick Start

### Requirements
- Linux with **BlueZ 5** (`bluetooth.service` running) and **PipeWire** (`pipewire-pulse`) or **PulseAudio** (`pactl`)
- Python **3.11+** with `aiohttp` and `dbus-fast` (and optional `PyQt6` + `PyQt6-WebEngine` for native window & tray)

### Run directly

```bash
# Run deterministic protocol, SDP & audio splitter self-tests
./start.sh --test

# Launch Desktop Window + System Tray
./start.sh

# Launch headless HTTP/WebSocket bridge on http://127.0.0.1:5188
./start.sh --headless

# Launch in system web browser instead of PyQt6-WebEngine
./start.sh --browser
```

### Install Desktop Entry, CLI & Optional User Service

```bash
./install.sh
```

Then run `oneminus-buds` from your app launcher or terminal:

```bash
oneminus-buds status
oneminus-buds status --waybar
oneminus-buds anc deep
oneminus-buds anc transparency
oneminus-buds game on
oneminus-buds find off
```

See [contrib/waybar-module.jsonc](contrib/waybar-module.jsonc) for a ready-to-use Waybar widget configuration.

---

## License

Released under the [MIT License](LICENSE). Clean-room interoperability implementation.
