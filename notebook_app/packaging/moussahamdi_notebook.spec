# -*- mode: python ; coding: utf-8 -*-
"""
Unified Cross-Platform PyInstaller Spec for MOUSSAHAMDI Notebook 1.6.5 Gold
Supports Windows (.exe), Linux (ELF), and macOS (.app bundle).
"""

import sys
from pathlib import Path

SPEC_DIR = Path(SPECPATH).resolve()
APP_DIR = SPEC_DIR.parent
REPO_ROOT = APP_DIR.parent

is_win = sys.platform == "win32"
is_mac = sys.platform == "darwin"

datas = [
    (str(APP_DIR / "assets" / "icon.png"), "notebook_app/assets"),
    (str(APP_DIR / "assets" / "icon.ico"), "notebook_app/assets"),
    (str(APP_DIR / "assets" / "icon.svg"), "notebook_app/assets"),
    (str(APP_DIR / "assets" / "splash_cover.png"), "notebook_app/assets"),
    (str(APP_DIR / "assets" / "brand_wordmark.png"), "notebook_app/assets"),
    (str(REPO_ROOT / "LICENSE.txt"), "."),
    (str(REPO_ROOT / "USER_GUIDE.md"), "."),
]

hiddenimports = [
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.sql.default_comparator",
    "notebook_app",
    "notebook_app.run",
    "notebook_app.core",
    "notebook_app.core.config",
    "notebook_app.core.database",
    "notebook_app.core.i18n",
    "notebook_app.core.i18n_extra_langs",
    "notebook_app.core.suggested_tags",
    "notebook_app.core.theme",
    "notebook_app.core.voice_icons",
    "notebook_app.models",
    "notebook_app.models.base",
    "notebook_app.models.core_models",
    "notebook_app.models.compound_models",
    "notebook_app.models.specialized_models",
    "notebook_app.services",
    "notebook_app.services.audio_service",
    "notebook_app.services.currency_service",
    "notebook_app.services.noise_reduction",
    "notebook_app.services.note_service",
    "notebook_app.services.unit_service",
    "notebook_app.services.usb_sync_service",
    "notebook_app.services.validators",
    "notebook_app.services.weather_service",
    "notebook_app.services.wireless_share_service",
    "notebook_app.ui",
    "notebook_app.ui.components",
    "notebook_app.ui.components.sketch_canvas",
    "notebook_app.ui.components.splash_screen",
    "notebook_app.ui.components.title_bar",
    "notebook_app.ui.components.widgets",
    "notebook_app.ui.dialogs",
    "notebook_app.ui.dialogs.about_dialog",
    "notebook_app.ui.dialogs.calendar_dialog",
    "notebook_app.ui.dialogs.command_palette",
    "notebook_app.ui.dialogs.currency_dialog",
    "notebook_app.ui.dialogs.map_picker_dialog",
    "notebook_app.ui.dialogs.note_dialog",
    "notebook_app.ui.dialogs.quick_voice_dialog",
    "notebook_app.ui.dialogs.search_dialog",
    "notebook_app.ui.dialogs.statistics_dialog",
    "notebook_app.ui.dialogs.unit_converter_dialog",
    "notebook_app.ui.dialogs.usb_sync_dialog",
    "notebook_app.ui.views",
    "notebook_app.ui.views.main_window",
]
if sys.platform.startswith("linux"):
    hiddenimports.append("PySide6.QtDBus")

excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtNetwork",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "tkinter",
    "matplotlib",
    "numpy",
    "cv2",
    "PIL",
    "fastapi",
    "uvicorn",
    "httpx",
]

a = Analysis(
    [str(APP_DIR / "run.py")],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

icon_file = None
if is_win and (APP_DIR / "assets" / "icon.ico").exists():
    icon_file = str(APP_DIR / "assets" / "icon.ico")
elif is_mac and (APP_DIR / "assets" / "icon.icns").exists():
    icon_file = str(APP_DIR / "assets" / "icon.icns")
elif (APP_DIR / "assets" / "icon.png").exists():
    icon_file = str(APP_DIR / "assets" / "icon.png")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MOUSSAHAMDI-Notebook",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_file,
    version=str(SPEC_DIR / "windows_version_info.txt") if is_win else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MOUSSAHAMDI-Notebook",
)

if is_mac:
    app = BUNDLE(
        coll,
        name="MOUSSAHAMDI Notebook.app",
        icon=icon_file,
        bundle_identifier="com.moussahamdi.notebook",
        version="1.6.5",
        info_plist={
            "CFBundleDisplayName": "MOUSSAHAMDI Notebook",
            "CFBundleName": "MOUSSAHAMDI Notebook",
            "CFBundleShortVersionString": "1.6.5",
            "CFBundleVersion": "1.6.5 Gold",
            "NSHumanReadableCopyright": "Copyright (c) Moussa Hamdi — www.moussahamdi.com",
            "NSHighResolutionCapable": True,
            "NSMicrophoneUsageDescription": "MOUSSAHAMDI Notebook uses the microphone to record voice notes and voice comments.",
        },
    )
