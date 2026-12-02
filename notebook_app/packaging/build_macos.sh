#!/usr/bin/env bash
# macOS Universal App & DMG Builder — MOUSSAHAMDI Notebook 1.0.0 Gold (www.moussahamdi.com)
# Produces:
#   1. Native macOS Application Bundle: dist/MOUSSAHAMDI Notebook.app
#   2. Drag-to-Applications Disk Image: release/MOUSSAHAMDI-Notebook-1.0.0-Gold-macOS-<arch>.dmg
set -euo pipefail

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${PKG_DIR}/.." && pwd)"
DIST_DIR="${APP_DIR}/dist"
BUILD_DIR="${APP_DIR}/build"
RELEASE_DIR="${APP_DIR}/release"
VERSION="1.0.0"
ARCH="$(uname -m)"

mkdir -p "${RELEASE_DIR}"

echo "[1/4] Generating PNG & native macOS .icns icon..."
python3 "${APP_DIR}/assets/generate_icons.py"
ICONSET="${BUILD_DIR}/icon.iconset"
rm -rf "${ICONSET}"
mkdir -p "${ICONSET}"
for sz in 16 32 64 128 256 512; do
    sips -z ${sz} ${sz} "${APP_DIR}/assets/icon.png" --out "${ICONSET}/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    if [ ${sz2} -le 1024 ]; then
        sips -z ${sz2} ${sz2} "${APP_DIR}/assets/icon.png" --out "${ICONSET}/icon_${sz}x${sz}@2x.png" >/dev/null
    fi
done
iconutil -c icns "${ICONSET}" -o "${APP_DIR}/assets/icon.icns"

echo "[2/4] Building MOUSSAHAMDI Notebook.app via PyInstaller..."
python3 -m PyInstaller --noconfirm --clean \
    --distpath "${DIST_DIR}" \
    --workpath "${BUILD_DIR}" \
    "${PKG_DIR}/moussahamdi_notebook.spec"

APP_BUNDLE="${DIST_DIR}/MOUSSAHAMDI Notebook.app"

echo "[3/4] Ad-hoc code signing for smooth local Gatekeeper launch..."
codesign --force --deep --sign - "${APP_BUNDLE}" || true

echo "[4/4] Creating drag-to-Applications DMG installer..."
DMG_STAGE="${BUILD_DIR}/dmg_stage"
rm -rf "${DMG_STAGE}"
mkdir -p "${DMG_STAGE}"
cp -R "${APP_BUNDLE}" "${DMG_STAGE}/"
ln -s /Applications "${DMG_STAGE}/Applications"
cp -f "${APP_DIR}/LICENSE.txt" "${DMG_STAGE}/LICENSE.txt"

DMG_OUT="${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-macOS-${ARCH}.dmg"
rm -f "${DMG_OUT}"
hdiutil create -volname "MOUSSAHAMDI Notebook 1.0.0 Gold" \
    -srcfolder "${DMG_STAGE}" \
    -ov -format UDZO \
    "${DMG_OUT}"
echo "  -> Created: ${DMG_OUT}"
