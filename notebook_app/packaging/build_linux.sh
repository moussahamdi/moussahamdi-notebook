#!/usr/bin/env bash
# Universal Linux Release Builder — MOUSSAHAMDI Notebook 1.0.0 Gold (www.moussahamdi.com)
# Produces installers for ALL Linux distributions:
#   1. Portable .tar.gz with one-click install_linux.sh (Arch, Gentoo, Alpine, any distro)
#   2. .deb package (Ubuntu, Debian, Linux Mint, Pop!_OS, Kali, Zorin, Elementary)
#   3. .rpm package (Fedora, RHEL, Rocky, AlmaLinux, openSUSE) via rpmbuild
#   4. .AppImage (100% distro-independent single executable file) via appimagetool
set -euo pipefail

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${PKG_DIR}/.." && pwd)"
DIST_DIR="${APP_DIR}/dist"
BUILD_DIR="${APP_DIR}/build"
RELEASE_DIR="${APP_DIR}/release"
VERSION="1.0.0"
ARCH="$(uname -m)"
DEB_ARCH="amd64"
[ "${ARCH}" = "aarch64" ] && DEB_ARCH="arm64"

mkdir -p "${RELEASE_DIR}"

echo "[1/5] Generating Gold edition icons..."
python3 "${APP_DIR}/assets/generate_icons.py"

echo "[2/5] Building Linux ELF bundle via PyInstaller..."
python3 -m PyInstaller --noconfirm --clean \
    --distpath "${DIST_DIR}" \
    --workpath "${BUILD_DIR}" \
    "${PKG_DIR}/moussahamdi_notebook.spec"

BUNDLE_DIR="${DIST_DIR}/MOUSSAHAMDI-Notebook"
cp -f "${PKG_DIR}/install_linux.sh" "${BUNDLE_DIR}/install_linux.sh"
chmod +x "${BUNDLE_DIR}/install_linux.sh" "${BUNDLE_DIR}/MOUSSAHAMDI-Notebook"

echo "[3/5] Packaging Universal Portable Tarball (.tar.gz)..."
TAR_OUT="${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.tar.gz"
tar -czf "${TAR_OUT}" -C "${DIST_DIR}" "MOUSSAHAMDI-Notebook"
echo "  -> ${TAR_OUT}"

echo "[4/5] Building Debian / Ubuntu / Mint (.deb)..."
if command -v dpkg-deb >/dev/null 2>&1; then
    DEB_ROOT="${BUILD_DIR}/deb_pkg"
    rm -rf "${DEB_ROOT}"
    mkdir -p "${DEB_ROOT}/DEBIAN" \
             "${DEB_ROOT}/opt/moussahamdi-notebook" \
             "${DEB_ROOT}/usr/bin" \
             "${DEB_ROOT}/usr/share/applications" \
             "${DEB_ROOT}/usr/share/icons/hicolor/512x512/apps"

    cp -a "${BUNDLE_DIR}/." "${DEB_ROOT}/opt/moussahamdi-notebook/"
    ln -sf "/opt/moussahamdi-notebook/MOUSSAHAMDI-Notebook" "${DEB_ROOT}/usr/bin/moussahamdi-notebook"
    cp -f "${PKG_DIR}/moussahamdi-notebook.desktop" "${DEB_ROOT}/usr/share/applications/moussahamdi-notebook.desktop"
    cp -f "${APP_DIR}/assets/icon.png" "${DEB_ROOT}/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png"

    cat > "${DEB_ROOT}/DEBIAN/control" <<EOF
Package: moussahamdi-notebook
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${DEB_ARCH}
Maintainer: Moussa Hamdi <https://www.moussahamdi.com>
Homepage: https://www.moussahamdi.com
Description: MOUSSAHAMDI Notebook 1.0.0 Gold — Free Classic-Messenger Sticky Notebook
 Lightweight standalone sticky-note application with 2..250 word direct notes,
 tags, pinning, hidden notes, 6 languages (Arabic RTL + LTR) and 12 WCAG themes.
EOF
    DEB_OUT="${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${DEB_ARCH}.deb"
    dpkg-deb --build --root-owner-group "${DEB_ROOT}" "${DEB_OUT}"
    echo "  -> ${DEB_OUT}"
fi

echo "[5/5] Building Fedora/openSUSE (.rpm) & Universal (.AppImage) if tools present..."
if command -v rpmbuild >/dev/null 2>&1; then
    RPM_TOP="${BUILD_DIR}/rpmbuild"
    rm -rf "${RPM_TOP}"
    mkdir -p "${RPM_TOP}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
    cat > "${RPM_TOP}/SPECS/moussahamdi-notebook.spec" <<EOF
Name:           moussahamdi-notebook
Version:        ${VERSION}
Release:        1%{?dist}
Summary:        MOUSSAHAMDI Notebook 1.0.0 Gold — Free Sticky Notebook
License:        Freeware
URL:            https://www.moussahamdi.com
AutoReqProv:    no

%description
MOUSSAHAMDI Notebook 1.0.0 Gold — Lightweight classic-Messenger sticky notebook from www.moussahamdi.com.

%install
mkdir -p %{buildroot}/opt/moussahamdi-notebook %{buildroot}/usr/bin %{buildroot}/usr/share/applications %{buildroot}/usr/share/icons/hicolor/512x512/apps
cp -a ${BUNDLE_DIR}/. %{buildroot}/opt/moussahamdi-notebook/
ln -sf /opt/moussahamdi-notebook/MOUSSAHAMDI-Notebook %{buildroot}/usr/bin/moussahamdi-notebook
cp -f ${PKG_DIR}/moussahamdi-notebook.desktop %{buildroot}/usr/share/applications/moussahamdi-notebook.desktop
cp -f ${APP_DIR}/assets/icon.png %{buildroot}/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png

%files
/opt/moussahamdi-notebook
/usr/bin/moussahamdi-notebook
/usr/share/applications/moussahamdi-notebook.desktop
/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png
EOF
    rpmbuild --define "_topdir ${RPM_TOP}" -bb "${RPM_TOP}/SPECS/moussahamdi-notebook.spec"
    find "${RPM_TOP}/RPMS" -name "*.rpm" -exec cp -f {} "${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.rpm" \;
    echo "  -> ${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.rpm"
fi

if command -v appimagetool >/dev/null 2>&1; then
    APPDIR="${BUILD_DIR}/MOUSSAHAMDI-Notebook.AppDir"
    rm -rf "${APPDIR}"
    mkdir -p "${APPDIR}/usr/bin"
    cp -a "${BUNDLE_DIR}/." "${APPDIR}/usr/bin/"
    cp -f "${APP_DIR}/assets/icon.png" "${APPDIR}/moussahamdi-notebook.png"
    cp -f "${APP_DIR}/assets/icon.png" "${APPDIR}/.DirIcon"
    cp -f "${PKG_DIR}/moussahamdi-notebook.desktop" "${APPDIR}/moussahamdi-notebook.desktop"
    cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "${HERE}/usr/bin/MOUSSAHAMDI-Notebook" "$@"
EOF
    chmod +x "${APPDIR}/AppRun"
    APPIMAGE_OUT="${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.AppImage"
    ARCH="${ARCH}" appimagetool --appimage-extract-and-run "${APPDIR}" "${APPIMAGE_OUT}" || ARCH="${ARCH}" appimagetool "${APPDIR}" "${APPIMAGE_OUT}"
    echo "  -> ${APPIMAGE_OUT}"
fi
