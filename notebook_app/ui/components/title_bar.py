"""Frameless window chrome, resize grips, and RTL/LTR MessengerTitleBar."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QMouseEvent, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from notebook_app.core.config import get_asset_path

_EDGE = 5      # thickness of the invisible resize grips (px)
_CORNER = 12   # size of the corner grips (px)
_NON_COMPOSITED_PLATFORMS = {"offscreen", "minimal", "linuxfb", "vnc", "eglfs"}
_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
_APP_LOGO_SOURCE: QPixmap | None = None
_APP_LOGO_CHECKED: bool = False
_APP_ICON_CACHE: QIcon | None = None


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


def window_is_translucent() -> bool:
    """True when the platform can draw rounded, translucent frameless windows."""
    return QGuiApplication.platformName().lower() not in _NON_COMPOSITED_PLATFORMS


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
        """Never open larger than the available desktop area (small laptop screens)."""
        self._fitted = True
        win = self._win
        screen = win.screen() or QGuiApplication.primaryScreen()
        if screen is None or win.isMaximized():
            return
        avail = screen.availableGeometry()
        w = min(win.width(), int(avail.width() * 0.96))
        h = min(win.height(), int(avail.height() * 0.94))
        if (w, h) != (win.width(), win.height()):
            win.resize(max(win.minimumWidth(), w), max(win.minimumHeight(), h))

    def _sync(self) -> None:
        win = self._win
        flat = win.isMaximized() or win.isFullScreen()
        flag = "true" if flat else "false"
        if self._shell.property("winflat") != flag:
            self._shell.setProperty("winflat", flag)
            self._shell.style().unpolish(self._shell)
            self._shell.style().polish(self._shell)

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
            grip.setVisible(not flat)
            grip.raise_()


def make_window_shell(win: QWidget, surface: str = "dialog") -> QFrame:
    """Create the rounded shell frame for a frameless window or dialog.

    `surface="dialog"` paints the shell with the card colour; `surface="main"` uses the canvas colour
    (the main window floats its content card on top of it).
    """
    translucent = window_is_translucent()
    win.setAttribute(Qt.WA_TranslucentBackground, translucent)
    win.setObjectName("NbWin" if translucent else "NbWinSolid")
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
    ):
        super().__init__(parent or host_window)
        self._host = host_window
        self._drag_offset: QPoint | None = None
        self.setObjectName("WindowTitleBar")
        self.setFixedHeight(44)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 10, 0)
        lay.setSpacing(8)

        self.icon_lbl = QLabel()
        apply_brand_logo(self.icon_lbl, 26, "BrandMark")
        lay.addWidget(self.icon_lbl)

        self.title_lbl = QLabel("")
        self.title_lbl.setObjectName("TitleBarText")
        lay.addWidget(self.title_lbl)

        self.badge_lbl = QLabel("")
        self.badge_lbl.setObjectName("TitleBarBadge")
        self.badge_lbl.setVisible(False)
        lay.addWidget(self.badge_lbl, 0, Qt.AlignVCenter)

        lay.addStretch(1)

        self.btn_ontop: QPushButton | None = None
        if show_ontop:
            self.btn_ontop = self._ctrl_button("📌", "WinCtrlBtn")
            self.btn_ontop.setCheckable(True)
            self.btn_ontop.toggled.connect(self._on_ontop_changed)
            lay.addWidget(self.btn_ontop)

        self.btn_min: QPushButton | None = None
        self.btn_max: QPushButton | None = None
        if show_max_min:
            self.btn_min = self._ctrl_button("─", "WinCtrlBtn")
            self.btn_min.clicked.connect(self._host.showMinimized)
            lay.addWidget(self.btn_min)

            self.btn_max = self._ctrl_button("☐", "WinCtrlBtn")
            self.btn_max.clicked.connect(self.toggle_maximize)
            lay.addWidget(self.btn_max)

        self.btn_close = self._ctrl_button("✕", "WinCloseBtn")
        self.btn_close.clicked.connect(self._host.close)
        lay.addWidget(self.btn_close)

    @staticmethod
    def _ctrl_button(text: str, object_name: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName(object_name)
        btn.setFixedSize(30, 30)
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

    def toggle_maximize(self) -> None:
        if self._host.isMaximized():
            self._host.showNormal()
            if self.btn_max:
                self.btn_max.setText("☐")
        else:
            self._host.showMaximized()
            if self.btn_max:
                self.btn_max.setText("❐")

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.btn_max is not None:
            self.toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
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
            if self._host.isMaximized():
                self.toggle_maximize()
            self._host.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
