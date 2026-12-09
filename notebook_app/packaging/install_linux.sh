#!/usr/bin/env bash
# Universal One-Click User Installer for ANY Linux distribution
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${HOME}/.local/opt/moussahamdi-notebook"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${HOME}/.local/share/applications"
ICONS_DIR="${HOME}/.local/share/icons/hicolor/512x512/apps"

echo "============================================================"
echo "  MOUSSAHAMDI Notebook 1.3.0 Gold — Universal Linux Installer"
echo "  Official Website: https://www.moussahamdi.com"
echo "============================================================"

mkdir -p "${INSTALL_DIR}" "${BIN_DIR}" "${APPS_DIR}" "${ICONS_DIR}"
cp -rf "${APP_DIR}/"* "${INSTALL_DIR}/"
chmod +x "${INSTALL_DIR}/MOUSSAHAMDI-Notebook"

ln -sf "${INSTALL_DIR}/MOUSSAHAMDI-Notebook" "${BIN_DIR}/moussahamdi-notebook"
if [ -f "${INSTALL_DIR}/notebook_app/assets/icon.png" ]; then
    cp -f "${INSTALL_DIR}/notebook_app/assets/icon.png" "${ICONS_DIR}/moussahamdi-notebook.png"
elif [ -f "${INSTALL_DIR}/_internal/notebook_app/assets/icon.png" ]; then
    cp -f "${INSTALL_DIR}/_internal/notebook_app/assets/icon.png" "${ICONS_DIR}/moussahamdi-notebook.png"
fi

cat > "${APPS_DIR}/moussahamdi-notebook.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=MOUSSAHAMDI Notebook 1.3.0 Gold
Name[ar]=مفكرة MOUSSAHAMDI 1.3.0 Gold
Comment=Smart forum-style desktop notebook with 13 specialized note types — www.moussahamdi.com
Comment[ar]=المفكرة الذكية بنظام المنتديات و13 نوعًا من الملاحظات — www.moussahamdi.com
Exec=${INSTALL_DIR}/MOUSSAHAMDI-Notebook
Icon=moussahamdi-notebook
Terminal=false
Categories=Office;Utility;
StartupNotify=true
StartupWMClass=MOUSSAHAMDI Notebook
EOF

update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
echo "[OK] Installed to ${INSTALL_DIR}"
echo "     Launch from your Application Menu or run: moussahamdi-notebook"
