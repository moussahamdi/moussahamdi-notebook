#!/usr/bin/env bash
# Universal Linux Release Builder — MOUSSAHAMDI Notebook 1.8.5 Gold (www.moussahamdi.com)
set -euo pipefail

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${PKG_DIR}/.." && pwd)"
DIST_DIR="${APP_DIR}/dist"
BUILD_DIR="${APP_DIR}/build"
RELEASE_DIR="${APP_DIR}/release"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VERSION="1.8.5"
ARCH="$(uname -m)"
DEB_ARCH="amd64"
[ "${ARCH}" = "aarch64" ] && DEB_ARCH="arm64"

mkdir -p "${RELEASE_DIR}"

echo "[1/5] Verifying application icon assets..."
for asset in icon.png icon.ico icon.svg; do
    if [ ! -f "${APP_DIR}/assets/${asset}" ]; then
        echo "ERROR: Missing required asset ${APP_DIR}/assets/${asset}" >&2
        exit 1
    fi
done

echo "[2/5] Building Linux ELF bundle via PyInstaller..."
"${PYTHON_BIN}" -m PyInstaller --noconfirm --clean \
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
             "${DEB_ROOT}/usr/share/metainfo" \
             "${DEB_ROOT}/usr/share/icons/hicolor/512x512/apps" \
             "${DEB_ROOT}/usr/share/icons/hicolor/scalable/apps"

    cp -a "${BUNDLE_DIR}/." "${DEB_ROOT}/opt/moussahamdi-notebook/"
    ln -sf "/opt/moussahamdi-notebook/MOUSSAHAMDI-Notebook" "${DEB_ROOT}/usr/bin/moussahamdi-notebook"
    cp -f "${PKG_DIR}/moussahamdi-notebook.desktop" "${DEB_ROOT}/usr/share/applications/moussahamdi-notebook.desktop"
    cp -f "${PKG_DIR}/moussahamdi-notebook.metainfo.xml" "${DEB_ROOT}/usr/share/metainfo/moussahamdi-notebook.metainfo.xml"
    cp -f "${APP_DIR}/assets/icon.png" "${DEB_ROOT}/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png"
    cp -f "${APP_DIR}/assets/icon.svg" "${DEB_ROOT}/usr/share/icons/hicolor/scalable/apps/moussahamdi-notebook.svg"

    cat > "${DEB_ROOT}/DEBIAN/control" <<EOF
Package: moussahamdi-notebook
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${DEB_ARCH}
Maintainer: Moussa Hamdi <https://www.moussahamdi.com>
Homepage: https://www.moussahamdi.com
Description: MOUSSAHAMDI Notebook 1.8.5 Gold — Smart Forum-Style Desktop Notebook
 Standalone offline-first forum-style notebook with 13 specialized note types,
 6-view calendar, interactive map picker, currency & unit converters,
 high-performance indexed SQLite engine, 10 languages (RTL/LTR), voice-first random icons,
 offline wireless & USB sync, and 4 eye-comfort themes.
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
Summary:        MOUSSAHAMDI Notebook 1.8.5 Gold — Free & Open-Source Forum-Style Desktop Notebook
License:        MIT
Vendor:         Moussa Hamdi
Packager:       Moussa Hamdi <https://www.moussahamdi.com>
URL:            https://www.moussahamdi.com
AutoReqProv:    no
%define debug_package %{nil}

%description
MOUSSAHAMDI Notebook 1.8.5 Gold — Free & Open-Source (MIT) forum-style desktop notebook with
13 specialized note types, 10 languages (RTL/LTR), voice-first random icons, offline wireless
& USB mobile sync, and 4 eye-comfort themes from www.moussahamdi.com.

%install
mkdir -p %{buildroot}/opt/moussahamdi-notebook %{buildroot}/usr/bin %{buildroot}/usr/share/applications %{buildroot}/usr/share/metainfo %{buildroot}/usr/share/icons/hicolor/512x512/apps %{buildroot}/usr/share/icons/hicolor/scalable/apps
cp -a "${BUNDLE_DIR}/." %{buildroot}/opt/moussahamdi-notebook/
ln -sf /opt/moussahamdi-notebook/MOUSSAHAMDI-Notebook %{buildroot}/usr/bin/moussahamdi-notebook
cp -f "${PKG_DIR}/moussahamdi-notebook.desktop" %{buildroot}/usr/share/applications/moussahamdi-notebook.desktop
cp -f "${PKG_DIR}/moussahamdi-notebook.metainfo.xml" %{buildroot}/usr/share/metainfo/moussahamdi-notebook.metainfo.xml
cp -f "${APP_DIR}/assets/icon.png" %{buildroot}/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png
cp -f "${APP_DIR}/assets/icon.svg" %{buildroot}/usr/share/icons/hicolor/scalable/apps/moussahamdi-notebook.svg

%post
update-desktop-database /usr/share/applications >/dev/null 2>&1 || :
gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || :

%postun
update-desktop-database /usr/share/applications >/dev/null 2>&1 || :
gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || :

%files
/opt/moussahamdi-notebook
/usr/bin/moussahamdi-notebook
/usr/share/applications/moussahamdi-notebook.desktop
/usr/share/metainfo/moussahamdi-notebook.metainfo.xml
/usr/share/icons/hicolor/512x512/apps/moussahamdi-notebook.png
/usr/share/icons/hicolor/scalable/apps/moussahamdi-notebook.svg
EOF
    rpmbuild --define "_topdir ${RPM_TOP}" -bb "${RPM_TOP}/SPECS/moussahamdi-notebook.spec"
    find "${RPM_TOP}/RPMS" -name "*.rpm" ! -name "*debug*" -exec cp -f {} "${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.rpm" \;
    echo "  -> ${RELEASE_DIR}/MOUSSAHAMDI-Notebook-${VERSION}-Gold-Linux-${ARCH}.rpm"
fi

if command -v appimagetool >/dev/null 2>&1; then
    APPDIR="${BUILD_DIR}/MOUSSAHAMDI-Notebook.AppDir"
    rm -rf "${APPDIR}"
    mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/metainfo"
    cp -a "${BUNDLE_DIR}/." "${APPDIR}/usr/bin/"
    ln -sf MOUSSAHAMDI-Notebook "${APPDIR}/usr/bin/moussahamdi-notebook"
    cp -f "${APP_DIR}/assets/icon.png" "${APPDIR}/moussahamdi-notebook.png"
    cp -f "${APP_DIR}/assets/icon.png" "${APPDIR}/.DirIcon"
    cp -f "${PKG_DIR}/moussahamdi-notebook.desktop" "${APPDIR}/moussahamdi-notebook.desktop"
    cp -f "${PKG_DIR}/moussahamdi-notebook.metainfo.xml" "${APPDIR}/usr/share/metainfo/moussahamdi-notebook.metainfo.xml"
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
