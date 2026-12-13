"""Frameless window chrome, resize grips, and RTL/LTR MessengerTitleBar."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QMouseEvent, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from notebook_app.core.config import get_asset_path

_EDGE = 5      # thickness of the invisible resize grips (px)
_CORNER = 12   # size of the corner grips (px)
_NON_COMPOSITED_PLATFORMS = {"offscreen", "minimal", "linuxfb", "vnc", "eglfs"}
_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
_APP_LOGO_SOURCE: QPixmap | None = None
_APP_LOGO_CHECKED: bool = False
_APP_ICON_CACHE: QIcon | None = None
_BRAND_WORDMARK_SOURCE: QPixmap | None = None
_BRAND_WORDMARK_CHECKED: bool = False


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent


def _resolve_logo_file(*candidates: str) -> Path | None:
    """Return the first existing logo asset from `notebook_app/assets/` or project root."""
    for name in candidates:
        p = get_asset_path(name)
        if p.exists():
            return p
    root = _project_root()
    for name in candidates:
        p = root / name
        if p.exists():
            return p
    return None


def _load_logo_source() -> QPixmap | None:
    global _APP_LOGO_SOURCE, _APP_LOGO_CHECKED
    if not _APP_LOGO_CHECKED:
        _APP_LOGO_CHECKED = True
        png = _resolve_logo_file("icon.png", "logo_1024.png")
        if png is not None:
            pm = QPixmap(str(png))
            if not pm.isNull():
                _APP_LOGO_SOURCE = pm
    return _APP_LOGO_SOURCE


def load_app_icon() -> QIcon:
    """Build a multi-resolution QIcon for window/taskbar chrome (PNG/ICO with SVG fallback)."""
    global _APP_ICON_CACHE
    if _APP_ICON_CACHE is not None and not _APP_ICON_CACHE.isNull():
        return _APP_ICON_CACHE
    icon = QIcon()
    if sys.platform == "win32":
        ico = _resolve_logo_file("icon.ico")
        if ico is not None:
            icon = QIcon(str(ico))
    if icon.isNull():
        src = _load_logo_source()
        if src is not None and not src.isNull():
            for s in _ICON_SIZES:
                icon.addPixmap(src.scaled(s, s, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    if icon.isNull():
        svg = _resolve_logo_file("icon.svg", "logo.svg")
        if svg is not None:
            icon = QIcon(str(svg))
    if not icon.isNull():
        _APP_ICON_CACHE = icon
    return icon


def load_app_logo_pixmap(size: int, dpr: float = 1.0) -> QPixmap | None:
    """Return a crisp, HiDPI-aware QPixmap of the application logo scaled to `size` logical px."""
    ratio = max(1.0, float(dpr))
    px = max(1, int(round(size * ratio)))
    src = _load_logo_source()
    if src is not None and not src.isNull():
        pm = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(ratio)
        return pm
    svg = _resolve_logo_file("icon.svg", "logo.svg")
    if svg is not None:
        pm = QIcon(str(svg)).pixmap(px, px)
        if not pm.isNull():
            pm.setDevicePixelRatio(ratio)
            return pm
    return None


def apply_brand_logo(label: QLabel, size: int, object_name: str, fallback_text: str = "M") -> None:
    """Show the app logo inside `label` at `size`x`size`, falling back to a styled letter badge."""
    label.setObjectName(object_name)
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignCenter)
    screen = QGuiApplication.primaryScreen()
    dpr = max(
        label.devicePixelRatioF() if hasattr(label, "devicePixelRatioF") else 1.0,
        screen.devicePixelRatio() if screen is not None else 1.0,
    )
    pm = load_app_logo_pixmap(size, dpr=dpr)
    if pm is not None and not pm.isNull():
        label.setText("")
        label.setPixmap(pm)
        label.setProperty("logo", "true")
    else:
        label.setText(fallback_text)
        label.setProperty("logo", "false")


def _load_wordmark_source() -> QPixmap | None:
    global _BRAND_WORDMARK_SOURCE, _BRAND_WORDMARK_CHECKED
    if not _BRAND_WORDMARK_CHECKED:
        _BRAND_WORDMARK_CHECKED = True
        png = _resolve_logo_file("brand_wordmark.png", "MOUSSAHAMDI-Notebook.png")
        if png is not None:
            pm = QPixmap(str(png))
            if not pm.isNull():
                _BRAND_WORDMARK_SOURCE = pm
    return _BRAND_WORDMARK_SOURCE


def load_brand_wordmark_pixmap(height: int, dpr: float = 1.0) -> QPixmap | None:
    """Return a crisp, HiDPI-aware QPixmap of the golden brand wordmark scaled to `height` logical px."""
    ratio = max(1.0, float(dpr))
    px_h = max(1, int(round(height * ratio)))
    src = _load_wordmark_source()
    if src is not None and not src.isNull():
        pm = src.scaledToHeight(px_h, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(ratio)
        return pm
    return None


def apply_brand_wordmark(label: QLabel, height: int, fallback_text: str = "MOUSSAHAMDI Notebook") -> bool:
    """Display the golden brand wordmark inside `label` at `height` logical px; returns True on pixmap load."""
    label.setAlignment(Qt.AlignCenter)
    screen = QGuiApplication.primaryScreen()
    dpr = max(
        label.devicePixelRatioF() if hasattr(label, "devicePixelRatioF") else 1.0,
        screen.devicePixelRatio() if screen is not None else 1.0,
    )
    pm = load_brand_wordmark_pixmap(height, dpr=dpr)
    if pm is not None and not pm.isNull():
        logical_w = max(1, int(round(pm.width() / pm.devicePixelRatio())))
        logical_h = max(1, int(round(pm.height() / pm.devicePixelRatio())))
        label.setText("")
        label.setPixmap(pm)
        label.setFixedSize(logical_w, logical_h)
        label.setProperty("wordmark", "true")
        return True
    label.setText(fallback_text)
    label.setProperty("wordmark", "false")
    return False


def window_is_translucent() -> bool:
    """True when the platform can draw rounded, translucent frameless windows."""
    return QGuiApplication.platformName().lower() not in _NON_COMPOSITED_PLATFORMS


def compute_fullscreen_rect(screen_geo: QRect, margin_ratio: float = 0.05) -> QRect:
    """Return a centered rectangle occupying `(1 - margin_ratio)` (default 95%) of `screen_geo`."""
    ratio = max(0.0, min(0.5, float(margin_ratio)))
    w = max(320, int(round(screen_geo.width() * (1.0 - ratio))))
    h = max(240, int(round(screen_geo.height() * (1.0 - ratio))))
    x = screen_geo.x() + (screen_geo.width() - w) // 2
    y = screen_geo.y() + (screen_geo.height() - h) // 2
    return QRect(x, y, w, h)


def compute_fullscreen_margins(bounds: QRect, margin_ratio: float = 0.05) -> tuple[int, int, int, int]:
    """Return symmetric (left, top, right, bottom) margins so the inner shell sits centered at 95%."""
    inner = compute_fullscreen_rect(bounds, margin_ratio=margin_ratio)
    left = max(0, inner.x() - bounds.x())
    top = max(0, inner.y() - bounds.y())
    right = max(0, bounds.right() - inner.right())
    bottom = max(0, bounds.bottom() - inner.bottom())
    return (left, top, right, bottom)


def _is_wayland_platform() -> bool:
    return QGuiApplication.platformName().lower().startswith("wayland")


def _is_xcb_platform() -> bool:
    return QGuiApplication.platformName().lower() in ("xcb", "x11")


_KWIN_SCRIPT_SEQ: int = 0


def _build_kwin_keep_above_js(pid: int, title: str, enabled: bool) -> str:
    """Build a self-contained KWin Plasma 5/6 script setting `keepAbove` on this process's window."""
    title_js = json.dumps(title or "")
    want_js = "true" if enabled else "false"
    return (
        "(function () {\n"
        f"    var targetPid = {int(pid)};\n"
        f"    var targetTitle = {title_js};\n"
        f"    var want = {want_js};\n"
        "    var wins = (typeof workspace.windowList === 'function')\n"
        "        ? workspace.windowList()\n"
        "        : (typeof workspace.clientList === 'function' ? workspace.clientList() : []);\n"
        "    var matched = false;\n"
        "    for (var i = 0; i < wins.length; i++) {\n"
        "        var w = wins[i];\n"
        "        if (w && w.pid === targetPid && (!targetTitle || w.caption === targetTitle)) {\n"
        "            w.keepAbove = want;\n"
        "            matched = true;\n"
        "        }\n"
        "    }\n"
        "    if (!matched) {\n"
        "        var act = (typeof workspace.activeWindow !== 'undefined')\n"
        "            ? workspace.activeWindow\n"
        "            : workspace.activeClient;\n"
        "        if (act && act.pid === targetPid) {\n"
        "            act.keepAbove = want;\n"
        "            matched = true;\n"
        "        }\n"
        "    }\n"
        "    if (!matched) {\n"
        "        for (var j = 0; j < wins.length; j++) {\n"
        "            var w2 = wins[j];\n"
        "            if (w2 && w2.pid === targetPid && w2.normalWindow) {\n"
        "                w2.keepAbove = want;\n"
        "            }\n"
        "        }\n"
        "    }\n"
        "})();\n"
    )


def _set_ontop_kwin_dbus(win: QWidget, enabled: bool) -> bool:
    """Set `keepAbove` on KDE Plasma 5/6 KWin (Wayland or X11) via QtDBus without recreating the window."""
    global _KWIN_SCRIPT_SEQ
    try:
        from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage
    except ImportError:
        return False

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False

    # 1. Preferred: explicit boolean setter via KWin's documented /Scripting DBus API (idempotent, PID-scoped).
    _KWIN_SCRIPT_SEQ += 1
    plugin_name = f"moussahamdi_ontop_{os.getpid()}_{_KWIN_SCRIPT_SEQ}"
    script_src = _build_kwin_keep_above_js(os.getpid(), win.windowTitle(), enabled)
    tmp_path: Path | None = None
    loaded = False
    try:
        fd, raw_path = tempfile.mkstemp(prefix="nb_kwin_ontop_", suffix=".js")
        tmp_path = Path(raw_path)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(script_src)

        load_msg = QDBusMessage.createMethodCall(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript"
        )
        load_msg.setArguments([str(tmp_path), plugin_name])
        load_reply = bus.call(load_msg, QDBus.CallMode.Block, 1500)
        if load_reply.type() == QDBusMessage.MessageType.ReplyMessage and load_reply.arguments():
            script_id = int(load_reply.arguments()[0])
            if script_id >= 0:
                loaded = True
                # Plasma 6 exposes /Scripting/Script<id>; Plasma 5 exposes /<id>.
                for obj_path in (f"/Scripting/Script{script_id}", f"/{script_id}"):
                    run_msg = QDBusMessage.createMethodCall(
                        "org.kde.KWin", obj_path, "org.kde.kwin.Script", "run"
                    )
                    run_reply = bus.call(run_msg, QDBus.CallMode.Block, 1500)
                    if run_reply.type() == QDBusMessage.MessageType.ReplyMessage:
                        stop_msg = QDBusMessage.createMethodCall(
                            "org.kde.KWin", obj_path, "org.kde.kwin.Script", "stop"
                        )
                        bus.call(stop_msg, QDBus.CallMode.Block, 1000)
                        return True
    except Exception:
        pass
    finally:
        if loaded:
            try:
                unload_msg = QDBusMessage.createMethodCall(
                    "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript"
                )
                unload_msg.setArguments([plugin_name])
                bus.call(unload_msg, QDBus.CallMode.Block, 1000)
            except Exception:
                pass
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    # 2. Fallback: KDE kglobalaccel KWin action (only when our window is the active KWin window).
    if win.isActiveWindow():
        try:
            accel_msg = QDBusMessage.createMethodCall(
                "org.kde.kglobalaccel",
                "/component/kwin",
                "org.kde.kglobalaccel.Component",
                "invokeShortcut",
            )
            accel_msg.setArguments(["Window Above Other Windows"])
            accel_reply = bus.call(accel_msg, QDBus.CallMode.Block, 1500)
            if accel_reply.type() == QDBusMessage.MessageType.ReplyMessage:
                return True
        except Exception:
            pass
    return False


def _set_ontop_win32(win: QWidget, enabled: bool) -> bool:
    """Toggle HWND_TOPMOST in-place on Windows without hiding, resizing, or moving the window."""
    if sys.platform != "win32":
        return False
    try:
        hwnd = int(win.winId())
        if not hwnd:
            return False
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_int
        hwnd_insert = ctypes.c_void_p(-1 if enabled else -2)  # HWND_TOPMOST / HWND_NOTOPMOST
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        return bool(user32.SetWindowPos(ctypes.c_void_p(hwnd), hwnd_insert, 0, 0, 0, 0, flags))
    except Exception:
        return False


def _set_ontop_x11(win: QWidget, enabled: bool) -> bool:
    """Toggle EWMH _NET_WM_STATE_ABOVE in-place on X11 without hiding, resizing, or moving the window."""
    if not _is_xcb_platform():
        return False
    try:
        xid = int(win.winId())
        if not xid:
            return False
        xlib = ctypes.cdll.LoadLibrary("libX11.so.6")
        xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        xlib.XOpenDisplay.restype = ctypes.c_void_p
        xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        xlib.XDefaultRootWindow.restype = ctypes.c_ulong
        xlib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        xlib.XInternAtom.restype = ctypes.c_ulong
        xlib.XSendEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_long,
            ctypes.c_void_p,
        ]
        xlib.XSendEvent.restype = ctypes.c_int
        xlib.XFlush.argtypes = [ctypes.c_void_p]
        xlib.XFlush.restype = ctypes.c_int
        xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        xlib.XCloseDisplay.restype = ctypes.c_int

        dpy = xlib.XOpenDisplay(None)
        if not dpy:
            return False
        try:
            root = xlib.XDefaultRootWindow(dpy)
            atom_state = xlib.XInternAtom(dpy, b"_NET_WM_STATE", 0)
            atom_above = xlib.XInternAtom(dpy, b"_NET_WM_STATE_ABOVE", 0)
            if not atom_state or not atom_above:
                return False

            class _XClientMessageData(ctypes.Union):
                _fields_ = [("b", ctypes.c_char * 20), ("s", ctypes.c_short * 10), ("l", ctypes.c_long * 5)]

            class _XClientMessageEvent(ctypes.Structure):
                _fields_ = [
                    ("type", ctypes.c_int),
                    ("serial", ctypes.c_ulong),
                    ("send_event", ctypes.c_int),
                    ("display", ctypes.c_void_p),
                    ("window", ctypes.c_ulong),
                    ("message_type", ctypes.c_ulong),
                    ("format", ctypes.c_int),
                    ("data", _XClientMessageData),
                ]

            class _XEvent(ctypes.Union):
                _fields_ = [("xclient", _XClientMessageEvent), ("pad", ctypes.c_long * 24)]

            ev = _XEvent()
            ev.xclient.type = 33  # ClientMessage
            ev.xclient.send_event = 1
            ev.xclient.display = dpy
            ev.xclient.window = xid
            ev.xclient.message_type = atom_state
            ev.xclient.format = 32
            ev.xclient.data.l[0] = 1 if enabled else 0  # _NET_WM_STATE_ADD / _NET_WM_STATE_REMOVE
            ev.xclient.data.l[1] = atom_above
            ev.xclient.data.l[2] = 0
            ev.xclient.data.l[3] = 1  # source indication: normal application
            ev.xclient.data.l[4] = 0

            mask = (1 << 20) | (1 << 19)  # SubstructureRedirectMask | SubstructureNotifyMask
            res = xlib.XSendEvent(dpy, root, 0, mask, ctypes.byref(ev))
            xlib.XFlush(dpy)
            return bool(res)
        finally:
            xlib.XCloseDisplay(dpy)
    except Exception:
        return False


def set_window_always_on_top(win: QWidget, enabled: bool) -> bool:
    """Toggle Always-on-Top without destroying, hiding, resizing, or moving `win`.

    Returns True when the active windowing backend accepted the request.
    """
    want = bool(enabled)

    # 1. Windows: in-place Win32 SetWindowPos (zero flicker, preserves size/position/state).
    if sys.platform == "win32" and _set_ontop_win32(win, want):
        return True

    # 2. Linux X11: in-place EWMH _NET_WM_STATE_ABOVE message.
    if _is_xcb_platform() and _set_ontop_x11(win, want):
        return True

    # 3. Linux Wayland: xdg-shell ignores Qt.WindowStaysOnTopHint, and calling QWidget.setWindowFlag()
    #    destroys/recreates the xdg_toplevel surface (causing the window to resize & jump to center!).
    #    Use KDE KWin's documented DBus interface directly in-place instead.
    if _is_wayland_platform():
        return _set_ontop_kwin_dbus(win, want)

    # 4. macOS / offscreen / generic fallback: update QWindow flag in-place when available,
    #    preserving current geometry and maximized/fullscreen state without re-centering.
    wh = win.windowHandle()
    if wh is not None:
        geo = QRect(win.geometry())
        wh.setFlag(Qt.WindowStaysOnTopHint, want)
        if not (win.isMaximized() or win.isFullScreen()) and win.geometry() != geo:
            win.setGeometry(geo)
        return True

    was_visible = win.isVisible()
    was_max = win.isMaximized()
    was_fs = win.isFullScreen()
    geo = QRect(win.geometry())
    win.setWindowFlag(Qt.WindowStaysOnTopHint, want)
    if was_visible:
        if was_fs:
            win.showFullScreen()
        elif was_max:
            win.showMaximized()
        else:
            win.setGeometry(geo)
            win.show()
    return True


class _EdgeGrip(QWidget):
    """Invisible strip along a window edge that starts a native system resize."""

    def __init__(self, host: QWidget, edges: Qt.Edge, cursor: Qt.CursorShape):
        super().__init__(host)
        self._edges = edges
        self.setCursor(cursor)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            wh = self.window().windowHandle()
            if wh is not None and wh.startSystemResize(self._edges):
                event.accept()
                return
        super().mousePressEvent(event)


class FramelessChrome(QObject):
    """Keeps resize grips in place and mirrors the maximized state onto the shell frame."""

    def __init__(self, win: QWidget, shell: QFrame):
        super().__init__(win)
        self._win = win
        self._shell = shell
        self._fitted = False
        top, bottom, left, right = Qt.TopEdge, Qt.BottomEdge, Qt.LeftEdge, Qt.RightEdge
        specs = [
            (top, Qt.SizeVerCursor), (bottom, Qt.SizeVerCursor),
            (left, Qt.SizeHorCursor), (right, Qt.SizeHorCursor),
            (top | left, Qt.SizeFDiagCursor), (bottom | right, Qt.SizeFDiagCursor),
            (top | right, Qt.SizeBDiagCursor), (bottom | left, Qt.SizeBDiagCursor),
        ]
        self._specs = [s[0] for s in specs]
        self._grips = [_EdgeGrip(win, edges, cur) for edges, cur in specs]
        win.installEventFilter(self)
        self._sync()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is getattr(self, "_win", None) and event.type() in (QEvent.Resize, QEvent.WindowStateChange, QEvent.Show):
            if event.type() == QEvent.Show and not self._fitted:
                self._fit_to_screen()
            self._sync()
        return False

    def _fit_to_screen(self) -> None:
        """Fit inside 95% of available desktop area and center on screen at launch."""
        self._fitted = True
        win = self._win
        screen = win.screen() or QGuiApplication.primaryScreen()
        if screen is None or win.isMaximized() or win.isFullScreen():
            return
        avail = screen.availableGeometry()
        max_rect = compute_fullscreen_rect(avail, margin_ratio=0.05)
        w = min(win.width(), max_rect.width())
        h = min(win.height(), max_rect.height())
        w = max(win.minimumWidth(), w)
        h = max(win.minimumHeight(), h)
        if (w, h) != (win.width(), win.height()):
            win.resize(w, h)
        if not _is_wayland_platform():
            x = avail.x() + (avail.width() - w) // 2
            y = avail.y() + (avail.height() - h) // 2
            win.move(x, y)

    def _sync(self) -> None:
        win = self._win
        margined_fs = bool(win.property("_nb_margined_fs"))
        if margined_fs and not (win.isMaximized() or win.isFullScreen()):
            # Compositor/shortcut unmaximized the window externally: reset Wayland margins & grips
            win.setProperty("_nb_margined_fs", False)
            win.setContentsMargins(0, 0, 0, 0)
            margined_fs = False
            tb = getattr(win, "title_bar", None)
            if tb is not None and hasattr(tb, "_expanded_fullscreen"):
                tb._expanded_fullscreen = False
                if getattr(tb, "btn_max", None):
                    tb.btn_max.setText("▢")
        elif margined_fs and (win.isMaximized() or win.isFullScreen()):
            # Keep the translucent outer margins dynamically locked to exact 95% centered on Wayland
            margins = compute_fullscreen_margins(QRect(0, 0, win.width(), win.height()), margin_ratio=0.05)
            cur_m = win.contentsMargins()
            if (cur_m.left(), cur_m.top(), cur_m.right(), cur_m.bottom()) != margins:
                win.setContentsMargins(*margins)
        flat = (win.isMaximized() or win.isFullScreen()) and not margined_fs
        flag = "true" if flat else "false"
        if self._shell.property("winflat") != flag:
            self._shell.setProperty("winflat", flag)
            self._shell.style().unpolish(self._shell)
            self._shell.style().polish(self._shell)
        tb = getattr(win, "title_bar", None)
        if tb is not None and tb.property("winflat") != flag:
            tb.setProperty("winflat", flag)
            tb.style().unpolish(tb)
            tb.style().polish(tb)

        hide_grips = flat or margined_fs
        w, h = win.width(), win.height()
        e, c = _EDGE, _CORNER
        rects = {
            Qt.TopEdge: (c, 0, w - 2 * c, e),
            Qt.BottomEdge: (c, h - e, w - 2 * c, e),
            Qt.LeftEdge: (0, c, e, h - 2 * c),
            Qt.RightEdge: (w - e, c, e, h - 2 * c),
            Qt.TopEdge | Qt.LeftEdge: (0, 0, c, c),
            Qt.BottomEdge | Qt.RightEdge: (w - c, h - c, c, c),
            Qt.TopEdge | Qt.RightEdge: (w - c, 0, c, c),
            Qt.BottomEdge | Qt.LeftEdge: (0, h - c, c, c),
        }
        for edges, grip in zip(self._specs, self._grips):
            grip.setGeometry(*rects[edges])
            grip.setVisible(not hide_grips)
            grip.raise_()


def make_window_shell(win: QWidget, surface: str = "dialog") -> QFrame:
    """Create the rounded shell frame for a frameless window or dialog.

    `surface="dialog"` paints the shell with the card colour; `surface="main"` uses a
    `PatternShellFrame` over the canvas colour so the full-window translucent pattern shows across
    the entire application window.
    """
    translucent = window_is_translucent()
    win.setAttribute(Qt.WA_TranslucentBackground, translucent)
    win.setObjectName("NbWin" if translucent else "NbWinSolid")
    if surface == "main":
        from notebook_app.ui.components.widgets import PatternShellFrame

        shell: QFrame = PatternShellFrame()
    else:
        shell = QFrame()
    shell.setObjectName("MessengerWindowShell")
    shell.setProperty("surface", surface)
    shell.setProperty("chrome", "round" if translucent else "solid")
    shell.setProperty("winflat", "false")
    win._nb_chrome = FramelessChrome(win, shell)  # type: ignore[attr-defined]
    return shell


class MessengerTitleBar(QFrame):
    """Borderless header bar with RTL/LTR mirroring and an optional Always-on-Top toggle."""

    ontop_toggled = Signal(bool)

    def __init__(
        self,
        host_window: QWidget,
        show_max_min: bool = True,
        show_ontop: bool = True,
        parent: QWidget | None = None,
        *,
        branded: bool = False,
    ):
        super().__init__(parent or host_window)
        self._host = host_window
        self._branded = bool(branded)
        self._has_wordmark = False
        self._drag_offset: QPoint | None = None
        self._expanded_fullscreen: bool = False
        self._saved_normal_geo: QRect | None = None
        self.setObjectName("WindowTitleBar")
        self.setProperty("branded", "true" if self._branded else "false")
        self.setProperty("chrome", "round" if window_is_translucent() else "solid")
        self.setProperty("winflat", "false")
        self.setFixedHeight(52 if self._branded else 46)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 12 if self._branded else 10, 0)
        lay.setSpacing(10 if self._branded else 8)
        self._lay = lay

        self.icon_lbl = QLabel()
        apply_brand_logo(self.icon_lbl, 34 if self._branded else 26, "BrandMark")
        lay.addWidget(self.icon_lbl, 0, Qt.AlignVCenter)

        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("TitleBarText")
        if self._branded:
            self._has_wordmark = apply_brand_wordmark(self.title_lbl, 36)
        lay.addWidget(self.title_lbl, 0, Qt.AlignVCenter)

        self.badge_lbl = QLabel("")
        self.badge_lbl.setObjectName("TitleBarBadge")
        self.badge_lbl.setVisible(False)
        lay.addWidget(self.badge_lbl, 0, Qt.AlignVCenter)

        if self._branded:
            div_left = QFrame()
            div_left.setObjectName("TitleBarDivider")
            div_left.setFixedSize(1, 24)
            lay.addWidget(div_left, 0, Qt.AlignVCenter)

        # Slot between brand identity and search bar (action icons in branded mode)
        self._fav_slot = QHBoxLayout()
        self._fav_slot.setContentsMargins(0 if self._branded else 4, 0, 0 if self._branded else 4, 0)
        self._fav_slot.setSpacing(6 if self._branded else 4)
        lay.addLayout(self._fav_slot)

        if not self._branded:
            lay.addStretch(1)

        # Center / expanding slot (Facebook-style full-span live-search bar when branded)
        self._center_slot = QHBoxLayout()
        self._center_slot.setContentsMargins(2 if self._branded else 0, 0, 2 if self._branded else 0, 0)
        self._center_slot.setSpacing(6)
        lay.addLayout(self._center_slot, 1 if self._branded else 0)

        if not self._branded:
            lay.addStretch(1)
        else:
            div_right = QFrame()
            div_right.setObjectName("TitleBarDivider")
            div_right.setFixedSize(1, 24)
            lay.addWidget(div_right, 0, Qt.AlignVCenter)

        ctrl_size = 32 if self._branded else 30
        self.btn_ontop: QPushButton | None = None
        if show_ontop:
            self.btn_ontop = self._ctrl_button("📌", "WinCtrlBtn", size=ctrl_size)
            self.btn_ontop.setCheckable(True)
            self.btn_ontop.toggled.connect(self._on_ontop_changed)
            lay.addWidget(self.btn_ontop, 0, Qt.AlignVCenter)

        self.btn_min: QPushButton | None = None
        self.btn_max: QPushButton | None = None
        if show_max_min:
            self.btn_min = self._ctrl_button("─", "WinCtrlBtn", size=ctrl_size)
            self.btn_min.clicked.connect(self._host.showMinimized)
            lay.addWidget(self.btn_min, 0, Qt.AlignVCenter)

            self.btn_max = self._ctrl_button("☐", "WinCtrlBtn", size=ctrl_size)
            self.btn_max.clicked.connect(self.toggle_maximize)
            lay.addWidget(self.btn_max, 0, Qt.AlignVCenter)

        self.btn_close = self._ctrl_button("✕", "WinCloseBtn", size=ctrl_size)
        self.btn_close.clicked.connect(self._host.close)
        lay.addWidget(self.btn_close, 0, Qt.AlignVCenter)

    def set_favorites_widget(self, widget: QWidget) -> None:
        while self._fav_slot.count():
            item = self._fav_slot.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        self._fav_slot.addWidget(widget)

    def set_center_widget(self, widget: QWidget) -> None:
        while self._center_slot.count():
            item = self._center_slot.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        self._center_slot.addWidget(widget, 1 if self._branded else 0)

    @property
    def is_expanded_fullscreen(self) -> bool:
        return self._expanded_fullscreen or self._host.isMaximized() or self._host.isFullScreen()

    @staticmethod
    def _ctrl_button(text: str, object_name: str, *, size: int = 30) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName(object_name)
        btn.setFixedSize(size, size)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        return btn

    def _on_ontop_changed(self, checked: bool) -> None:
        if self.btn_ontop is not None:
            self.btn_ontop.setProperty("active", "true" if checked else "false")
            self.btn_ontop.style().unpolish(self.btn_ontop)
            self.btn_ontop.style().polish(self.btn_ontop)
        self.ontop_toggled.emit(checked)

    def set_ontop_checked(self, checked: bool) -> None:
        if self.btn_ontop is not None:
            self.btn_ontop.blockSignals(True)
            self.btn_ontop.setChecked(checked)
            self.btn_ontop.setProperty("active", "true" if checked else "false")
            self.btn_ontop.style().unpolish(self.btn_ontop)
            self.btn_ontop.style().polish(self.btn_ontop)
            self.btn_ontop.blockSignals(False)

    def set_title(self, text: str, badge: str = "") -> None:
        if self._branded and self._has_wordmark:
            self.title_lbl.setToolTip(text)
        else:
            self.title_lbl.setText(text)
        self.badge_lbl.setText(badge)
        self.badge_lbl.setVisible(bool(badge))

    def apply_direction(
        self,
        is_rtl: bool,
        min_tip: str = "",
        max_tip: str = "",
        close_tip: str = "",
        ontop_tip: str = "",
    ) -> None:
        direction = Qt.RightToLeft if is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        if self._branded and self._has_wordmark:
            self.title_lbl.setAlignment(Qt.AlignCenter)
        else:
            self.title_lbl.setAlignment(
                (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignVCenter
            )
        if self.btn_ontop:
            self.btn_ontop.setToolTip(ontop_tip)
        if self.btn_min:
            self.btn_min.setToolTip(min_tip)
        if self.btn_max:
            self.btn_max.setToolTip(max_tip)
        self.btn_close.setToolTip(close_tip)

    def toggle_maximize(self, *, use_full_screen_bounds: bool = False) -> None:
        """Toggle between normal geometry and centered 95%-of-screen mode (works on Wayland, X11, Windows, macOS)."""
        if self._expanded_fullscreen or self._host.isMaximized() or self._host.isFullScreen():
            self._expanded_fullscreen = False
            self._host.setProperty("_nb_margined_fs", False)
            self._host.setContentsMargins(0, 0, 0, 0)
            if self._host.isMaximized() or self._host.isFullScreen():
                self._host.showNormal()
            if self._saved_normal_geo is not None and self._saved_normal_geo.isValid():
                if _is_wayland_platform():
                    self._host.resize(self._saved_normal_geo.size())
                else:
                    self._host.setGeometry(self._saved_normal_geo)
            if self.btn_max:
                self.btn_max.setText("☐")
        else:
            self._saved_normal_geo = QRect(self._host.geometry())
            screen = self._host.screen() or QGuiApplication.primaryScreen()
            if _is_wayland_platform() and window_is_translucent():
                # Wayland compositors ignore move(x, y); maximize/fullscreen the transparent host
                # and inset the shell with symmetric 2.5% margins so the visible window is centered at 95%.
                bounds = (screen.geometry() if use_full_screen_bounds else screen.availableGeometry()) if screen else QRect(0, 0, 1920, 1080)
                margins = compute_fullscreen_margins(bounds, margin_ratio=0.05)
                self._host.setProperty("_nb_margined_fs", True)
                self._host.setContentsMargins(*margins)
                if use_full_screen_bounds:
                    self._host.showFullScreen()
                else:
                    self._host.showMaximized()
                self._expanded_fullscreen = True
            elif screen is not None:
                self._host.setProperty("_nb_margined_fs", False)
                self._host.setContentsMargins(0, 0, 0, 0)
                bounds = screen.geometry() if use_full_screen_bounds else screen.availableGeometry()
                target = compute_fullscreen_rect(bounds, margin_ratio=0.05)
                if self._host.isMaximized() or self._host.isFullScreen():
                    self._host.showNormal()
                self._host.setGeometry(target)
                self._expanded_fullscreen = True
            else:
                self._host.showMaximized()
                self._expanded_fullscreen = True
            if self.btn_max:
                self.btn_max.setText("❐")

    def _is_interactive_child(self, pos: QPoint) -> bool:
        child = self.childAt(pos)
        while child is not None and child is not self:
            if isinstance(child, (QLineEdit, QAbstractButton)):
                return True
            child = child.parentWidget()
        return False

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.btn_max is not None and not self._is_interactive_child(event.position().toPoint()):
            self.toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and not self._is_interactive_child(event.position().toPoint()):
            wh = self._host.windowHandle()
            if wh is not None and wh.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            if self._host.isMaximized() or self._expanded_fullscreen:
                old_w = max(1, self._host.width())
                ratio = max(0.0, min(1.0, self._drag_offset.x() / float(old_w)))
                self.toggle_maximize()
                self._drag_offset = QPoint(int(self._host.width() * ratio), min(self._drag_offset.y(), max(12, self.height() // 2)))
            self._host.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
