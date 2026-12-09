"""Reusable UI widgets: FlowLayout, ClickableFrame, ElidedLabel, CoverBannerWidget, badges."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QLayout, QSizePolicy, QVBoxLayout, QWidget

class FlowLayout(QLayout):
    """Left-to-right (or right-to-left) wrapping layout with height-for-width support."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 6, v_spacing: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._hs = h_spacing
        self._vs = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item) -> None:  # noqa: N802 (Qt API)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        parent = self.parentWidget()
        rtl = parent is not None and parent.layoutDirection() == Qt.RightToLeft
        x, y, line_h = eff.x(), eff.y(), 0
        placed: list[tuple] = []
        for it in self._items:
            if it.isEmpty():
                continue
            hint = it.sizeHint()
            w, h = hint.width(), hint.height()
            if line_h > 0 and x + w > eff.right() + 1:
                x = eff.x()
                y += line_h + self._vs
                line_h = 0
            placed.append((it, x, y, w, h))
            x += w + self._hs
            line_h = max(line_h, h)
        if not test_only:
            for it, px, py, w, h in placed:
                if rtl:
                    px = eff.x() + eff.right() - px - w + 1
                it.setGeometry(QRect(QPoint(px, py), QSize(w, h)))
        return y + line_h - rect.y() + m.bottom()


class ClickableFrame(QFrame):
    """QFrame that behaves like a button: pointer cursor and a `clicked` signal."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ElidedLabel(QLabel):
    """Single-line label that elides its text to the available width."""

    def __init__(self, text: str = "", parent: QWidget | None = None, mode: Qt.TextElideMode = Qt.ElideRight):
        super().__init__(parent)
        self._full = ""
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text or ""
        self.setToolTip(self._full)
        self._refresh()

    def fullText(self) -> str:  # noqa: N802
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, super().minimumSizeHint().height())

    def _refresh(self) -> None:
        fm = QFontMetrics(self.font())
        width = max(0, self.width() - 2)
        super().setText(fm.elidedText(self._full, self._mode, width) if width else self._full)


def make_badge(text: str, note_type: str | None = None, object_name: str = "TypeBadge") -> QLabel:
    """Colour-coded pill. `note_type` selects the hue via the QSS `[note_type=...]` selector."""
    lbl = QLabel(bidi_text(text))
    lbl.setObjectName(object_name)
    if note_type:
        lbl.setProperty("note_type", note_type)
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lbl


def make_empty_state(icon: str, title: str, hint: str = "", parent: QWidget | None = None) -> QFrame:
    box = QFrame(parent)
    box.setObjectName("EmptyState")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(24, 34, 24, 34)
    lay.setSpacing(6)
    ic = QLabel(icon)
    ic.setObjectName("EmptyIcon")
    ic.setAlignment(Qt.AlignCenter)
    lay.addWidget(ic)
    tt = QLabel(title)
    tt.setObjectName("EmptyTitle")
    tt.setAlignment(Qt.AlignCenter)
    tt.setWordWrap(True)
    lay.addWidget(tt)
    if hint:
        hh = QLabel(hint)
        hh.setObjectName("EmptyHint")
        hh.setAlignment(Qt.AlignCenter)
        hh.setWordWrap(True)
        lay.addWidget(hh)
    return box


def rounded_pixmap(pm: QPixmap, radius: float = 10.0) -> QPixmap:
    """Return `pm` clipped to a rounded rectangle (transparent corners)."""
    if pm.isNull():
        return pm
    out = QPixmap(pm.size())
    out.setDevicePixelRatio(pm.devicePixelRatio())
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    path = QPainterPath()
    logical = QRectF(0, 0, pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio())
    path.addRoundedRect(logical, radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, pm)
    painter.end()
    return out


class CoverBannerWidget(QFrame):
    """Rounded hero banner: 6 gradient presets or a custom cover image."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self._mode = "preset"
        self._preset = "emerald_grid"
        self._custom_pm: QPixmap | None = None

    def apply_config(self, cfg: dict[str, str]) -> None:
        self._mode = cfg.get("mode", "preset")
        self._preset = cfg.get("preset", "emerald_grid")
        self._custom_pm = None
        cp = cfg.get("custom_path", "")
        if self._mode == "custom" and cp and Path(cp).exists():
            pm = QPixmap(cp)
            if not pm.isNull():
                self._custom_pm = pm
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.rect()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(r), 14, 14)
        p.setClipPath(clip)
        if self._mode == "custom" and self._custom_pm is not None:
            scaled = self._custom_pm.scaled(r.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = (scaled.width() - r.width()) // 2
            y = (scaled.height() - r.height()) // 2
            p.drawPixmap(0, 0, scaled, x, y, r.width(), r.height())
        else:
            from notebook_app.services.validators import COVER_PRESETS  # lazy: keeps this module light

            c1, c2, c3 = COVER_PRESETS.get(self._preset, COVER_PRESETS["emerald_grid"])
            grad = QLinearGradient(0, 0, r.width(), r.height())
            grad.setColorAt(0.0, QColor(c1))
            grad.setColorAt(0.65, QColor(c2))
            grad.setColorAt(1.0, QColor(c3))
            p.fillRect(r, grad)
            # soft "paper grain": faint grid + two translucent discs
            p.setPen(QPen(QColor(255, 255, 255, 20), 1))
            for gx in range(0, r.width(), 28):
                p.drawLine(gx, 0, gx, r.height())
            for gy in range(0, r.height(), 28):
                p.drawLine(0, gy, r.width(), gy)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26))
            p.drawEllipse(QPointF(r.width() * 0.82, r.height() * 0.15), r.height() * 0.9, r.height() * 0.9)
            p.setBrush(QColor(0, 0, 0, 24))
            p.drawEllipse(QPointF(r.width() * 0.10, r.height() * 1.05), r.height() * 0.8, r.height() * 0.8)
        p.end()


# ---------------------------------------------------------------------------------------------
# Bidi helpers. In an RTL paragraph, numbers with signs / units / currencies fall apart
# ("-5.04%" is drawn as "%5.04-", "24500.0 EGP [date]" as "EGP [date] 24500.0"). Wrapping each
# left-to-right "island" in LRI…PDI isolates keeps it in one piece, in its natural order.
# ---------------------------------------------------------------------------------------------
_LRI, _PDI = "\u2066", "\u2069"
_BIDI_CONTROLS = re.compile("[\u200e\u200f\u2066-\u2069]")
_LTR_WORD = r"[+\-\u2212]?(?:\d[\d.,:/\-+\u00d7]*|[A-Za-z][A-Za-z0-9._\-/@+#]*)[%\u00b0\u00b2\u00b3]*"
_LTR_ISLAND = re.compile(rf"{_LTR_WORD}(?:(?: = |, | / | ){_LTR_WORD})*")


def isolate_ltr(text: str) -> str:
    """Wrap every Latin/number run in LRI…PDI so RTL text cannot scramble it. Plain text only (no HTML)."""
    if not text or _LRI in text or "<" in text:
        return text
    return _LTR_ISLAND.sub(lambda m: f"{_LRI}{m.group(0)}{_PDI}", text)


def bidi_text(text: str) -> str:
    """`isolate_ltr` when the application runs right-to-left, unchanged text otherwise."""
    app = QGuiApplication.instance()
    if app is not None and app.layoutDirection() == Qt.RightToLeft:
        return isolate_ltr(text)
    return text


_clipboard_clean_installed = False


def _install_clipboard_sanitizer() -> None:
    """Strip the invisible bidi controls from anything copied out of the app (emails, phones, URLs)."""
    global _clipboard_clean_installed
    app = QGuiApplication.instance()
    if _clipboard_clean_installed or app is None:
        return
    clipboard = app.clipboard()

    def _clean() -> None:
        try:
            txt = clipboard.text()
            if txt and _BIDI_CONTROLS.search(txt):
                clipboard.setText(_BIDI_CONTROLS.sub("", txt))
        except Exception:
            pass

    clipboard.dataChanged.connect(_clean)
    _clipboard_clean_installed = True


def apply_app_layout_direction(is_rtl: bool) -> None:
    """Set the direction for the whole application, not just individual windows.

    Qt paints text with the *application* direction: without this, button/label text that starts with an
    icon or punctuation is laid out as a left-to-right paragraph even inside an RTL window (icons land on
    the wrong side), and top-level popups such as tooltips ignore RTL entirely.
    """
    app = QGuiApplication.instance()
    if app is not None:
        app.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        _install_clipboard_sanitizer()


def forward_chevron(is_rtl: bool) -> str:
    """Chevron that points along the reading direction (› in LTR, ‹ in RTL).

    Show it in a label whose layout direction is forced to LTR (see `make_chevron`) so that Qt's
    bidi mirroring can never flip it a second time.
    """
    return "‹" if is_rtl else "›"


def range_arrow(is_rtl: bool) -> str:
    """Arrow for 'from → to' ranges: the *end* sits to the left of the start in RTL text."""
    return "←" if is_rtl else "→"


def make_chevron(is_rtl: bool, object_name: str = "BreadcrumbSep") -> QLabel:
    # LRM on both sides pins the glyph inside an LTR run, so the bidi algorithm can never mirror it
    lbl = QLabel(f"\u200e{forward_chevron(is_rtl)}\u200e")
    lbl.setObjectName(object_name)
    lbl.setLayoutDirection(Qt.LeftToRight)
    return lbl
