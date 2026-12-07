# Security Policy

## Scope & Safety Boundaries

- **Loopback Only:** The HTTP and WebSocket control bridge binds strictly to `127.0.0.1` (IPv4 loopback) and does not expose network listeners to LAN or WAN interfaces.
- **Firmware OTA Blocking:** All `0x03xx` OPOv1 command opcodes are hard-blocked inside `BudsSessionService.send_custom_raw()` and `/api/raw` to prevent accidental or unsafe firmware writes.
- **No Root Privileges Required:** Both L2CAP SDP service resolution (`PSM 1`), `AF_BLUETOOTH` RFCOMM sockets, BlueZ D-Bus queries, and PipeWire/PulseAudio `pactl` per-app volume routing operate purely in unprivileged user space.
- **Zero Telemetry:** No analytics, tracking, or background outbound connections are made by the daemon unless the user explicitly invokes an update check.
