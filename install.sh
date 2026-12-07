#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="$(command -v python3)"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"
SERVICE_DIR="${HOME}/.config/systemd/user"

mkdir -p "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}" "${SERVICE_DIR}"

cat > "${BIN_DIR}/oneminus-buds" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${ROOT}\${PYTHONPATH:+:\${PYTHONPATH}}"
exec "${PYTHON_BIN}" -m oneminus_buds "\$@"
EOF
chmod +x "${BIN_DIR}/oneminus-buds"

cp "${ROOT}/assets/icon.svg" "${ICON_DIR}/oneminus-buds.svg"

sed "s|__EXEC_PATH__|${BIN_DIR}/oneminus-buds|g; s|__ICON_PATH__|${ICON_DIR}/oneminus-buds.svg|g" \
  "${ROOT}/assets/oneminus-buds.desktop" > "${APP_DIR}/oneminus-buds.desktop"
chmod 644 "${APP_DIR}/oneminus-buds.desktop"

sed "s|__EXEC_PATH__|${BIN_DIR}/oneminus-buds|g" \
  "${ROOT}/contrib/oneminus-buds.service" > "${SERVICE_DIR}/oneminus-buds.service"

if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "${APP_DIR}/oneminus-buds.desktop"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" || true
fi

echo "Installed oneminus-buds:"
echo "  CLI / GUI:  ${BIN_DIR}/oneminus-buds"
echo "  Desktop:    ${APP_DIR}/oneminus-buds.desktop"
echo "  Systemd:    ${SERVICE_DIR}/oneminus-buds.service"
echo ""
echo "Optional: enable background bridge on login with:"
echo "  systemctl --user daemon-reload && systemctl --user enable --now oneminus-buds.service"
