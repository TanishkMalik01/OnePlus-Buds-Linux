#!/usr/bin/env bash
set -euo pipefail
BIN_PATH="${HOME}/.local/bin/oneminus-buds"
DESKTOP_PATH="${HOME}/.local/share/applications/oneminus-buds.desktop"
ICON_PATH="${HOME}/.local/share/icons/hicolor/scalable/apps/oneminus-buds.svg"
SERVICE_PATH="${HOME}/.config/systemd/user/oneminus-buds.service"

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user disable --now oneminus-buds.service >/dev/null 2>&1 || true
fi

rm -f "${BIN_PATH}" "${DESKTOP_PATH}" "${ICON_PATH}" "${SERVICE_PATH}"

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "OneMinus + Buds user installation files removed."
