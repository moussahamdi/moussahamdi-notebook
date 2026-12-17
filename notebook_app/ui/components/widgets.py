"""Reusable UI widgets: FlowLayout, ClickableFrame, ElidedLabel, CoverBannerWidget, badges."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStyle,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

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
    """Rounded hero banner: branded artwork, 6 gradient presets, or a custom cover image."""

    def __init__(self, parent: QWidget | None = None, default_artwork: Path | str | None = None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self._mode = "preset"
        self._preset = "emerald_grid"
        self._custom_pm: QPixmap | None = None
        self._default_artwork_pm: QPixmap | None = None
        if default_artwork is not None:
            self.set_default_artwork(default_artwork)

    def set_default_artwork(self, path: Path | str | None) -> None:
        self._default_artwork_pm = None
        if path:
            p = Path(path)
            if p.exists():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    self._default_artwork_pm = pm
        self.update()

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

    def _draw_cover_pixmap(self, p: QPainter, r: QRect, pm: QPixmap, mirror_rtl: bool = False) -> None:
        dpr = max(1.0, float(self.devicePixelRatioF()))
        target_w = max(1, int(round(r.width() * dpr)))
        target_h = max(1, int(round(r.height() * dpr)))
        src = pm
        if mirror_rtl and self.layoutDirection() == Qt.RightToLeft:
            src = QPixmap.fromImage(pm.toImage().mirrored(True, False))
        scaled = src.scaled(target_w, target_h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        sx = (scaled.width() - target_w) // 2
        sy = (scaled.height() - target_h) // 2
        cropped = scaled.copy(sx, sy, target_w, target_h)
        cropped.setDevicePixelRatio(dpr)
        p.drawPixmap(0, 0, cropped)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        r = self.rect()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(r), 14, 14)
        p.setClipPath(clip)
        if self._mode == "custom" and self._custom_pm is not None:
            self._draw_cover_pixmap(p, r, self._custom_pm, mirror_rtl=False)
        elif self._preset == "emerald_grid" and self._default_artwork_pm is not None:
            self._draw_cover_pixmap(p, r, self._default_artwork_pm, mirror_rtl=True)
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
        # Subtle inner hairline border for crisp framing in both light and dark themes
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.end()


class PatternShellFrame(QFrame):
    """Window shell frame that paints a full-window translucent geometric or custom pattern."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._mode = "preset"
        self._preset = "geometric"
        self._custom_pm: QPixmap | None = None
        self._tile_cache: QPixmap | None = None
        self._accent_hex = "#0A7456"
        self._border_hex = "#769386"
        self._is_dark = False

    def apply_pattern(self, cfg: dict[str, str], palette) -> None:
        self._mode = cfg.get("mode", "preset")
        self._preset = cfg.get("preset", "geometric")
        self._accent_hex = getattr(palette, "accent", "#0A7456")
        self._border_hex = getattr(palette, "border_strong", "") or getattr(palette, "border", "#769386")
        self._is_dark = bool(getattr(palette, "is_dark", False))
        self._custom_pm = None
        cp = cfg.get("custom_path", "")
        if self._mode == "custom" and cp and Path(cp).exists():
            pm = QPixmap(cp)
            if not pm.isNull():
                self._custom_pm = pm
        self._tile_cache = self._build_tile() if self._mode != "custom" else None
        self.update()

    def _build_tile(self) -> QPixmap | None:
        preset = self._preset
        if preset == "none":
            return None

        accent = QColor(self._accent_hex)
        neutral = QColor(self._border_hex)

        primary = QColor(accent)
        primary.setAlpha(54 if not self._is_dark else 46)
        secondary = QColor(neutral)
        secondary.setAlpha(36 if not self._is_dark else 30)
        soft_fill = QColor(accent)
        soft_fill.setAlpha(22 if not self._is_dark else 22)

        if preset == "dots":
            size = 22
            pm = QPixmap(size, size)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)
            p.setBrush(primary)
            p.drawEllipse(QPointF(5.5, 5.5), 1.45, 1.45)
            p.setBrush(secondary)
            p.drawEllipse(QPointF(16.5, 16.5), 1.05, 1.05)
            p.end()
            return pm

        if preset == "grid":
            size = 28
            pm = QPixmap(size, size)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setPen(QPen(secondary, 1.0))
            p.drawLine(0, 0, size, 0)
            p.drawLine(0, 0, 0, size)
            p.setPen(Qt.NoPen)
            p.setBrush(primary)
            p.drawEllipse(QPointF(0.5, 0.5), 1.6, 1.6)
            p.end()
            return pm

        if preset == "diagonal":
            size = 24
            pm = QPixmap(size, size)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(primary, 1.0))
            p.drawLine(0, size, size, 0)
            p.drawLine(-size, size, size, -size)
            p.drawLine(0, 2 * size, 2 * size, 0)
            p.setPen(QPen(secondary, 0.8))
            p.drawLine(0, 0, size, size)
            p.end()
            return pm

        if preset == "waves":
            w, h = 48, 24
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing, True)
            path = QPainterPath()
            path.moveTo(0, h * 0.5)
            path.cubicTo(w * 0.25, h * 0.12, w * 0.25, h * 0.12, w * 0.5, h * 0.5)
            path.cubicTo(w * 0.75, h * 0.88, w * 0.75, h * 0.88, w, h * 0.5)
            p.setPen(QPen(primary, 1.15))
            p.drawPath(path)
            path2 = QPainterPath()
            path2.moveTo(0, h * 0.92)
            path2.cubicTo(w * 0.25, h * 0.54, w * 0.25, h * 0.54, w * 0.5, h * 0.92)
            path2.cubicTo(w * 0.75, h * 1.30, w * 0.75, h * 1.30, w, h * 0.92)
            p.setPen(QPen(secondary, 0.9))
            p.drawPath(path2)
            p.end()
            return pm

        if preset == "hexagons":
            w, h = 32, 56
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(primary, 1.0))
            p.drawLine(QPointF(0, 10), QPointF(16, 0))
            p.drawLine(QPointF(16, 0), QPointF(32, 10))
            p.drawLine(QPointF(0, 10), QPointF(0, 28))
            p.drawLine(QPointF(0, 28), QPointF(16, 38))
            p.drawLine(QPointF(16, 38), QPointF(32, 28))
            p.drawLine(QPointF(16, 38), QPointF(16, 56))
            p.setPen(Qt.NoPen)
            p.setBrush(soft_fill)
            p.drawEllipse(QPointF(16, 19), 2.2, 2.2)
            p.end()
            return pm

        # Default: "geometric" — refined subtle diamond & rosette lattice
        size = 48
        half = size / 2.0
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        # Outer diamond lattice
        p.setPen(QPen(secondary, 1.0))
        p.drawLine(QPointF(half, 0), QPointF(size, half))
        p.drawLine(QPointF(size, half), QPointF(half, size))
        p.drawLine(QPointF(half, size), QPointF(0, half))
        p.drawLine(QPointF(0, half), QPointF(half, 0))
        # Inner rotated motif at center
        r_in = 7.0
        inner_diamond = QPainterPath()
        inner_diamond.moveTo(half, half - r_in)
        inner_diamond.lineTo(half + r_in, half)
        inner_diamond.lineTo(half, half + r_in)
        inner_diamond.lineTo(half - r_in, half)
        inner_diamond.closeSubpath()
        p.setPen(QPen(primary, 1.0))
        p.setBrush(soft_fill)
        p.drawPath(inner_diamond)
        # Subtle intersection dot at corners
        p.setPen(Qt.NoPen)
        p.setBrush(primary)
        p.drawEllipse(QPointF(half, half), 1.6, 1.6)
        p.drawEllipse(QPointF(0, 0), 1.5, 1.5)
        p.drawEllipse(QPointF(size, 0), 1.5, 1.5)
        p.drawEllipse(QPointF(0, size), 1.5, 1.5)
        p.drawEllipse(QPointF(size, size), 1.5, 1.5)
        p.end()
        return pm

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._mode == "preset" and self._preset == "none":
            return
        r = self.rect()
        if r.width() <= 2 or r.height() <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        flat = self.property("winflat") == "true" or self.property("chrome") == "solid"
        radius = 0.0 if flat else 13.5
        inner = QRectF(r).adjusted(1.0, 1.0, -1.0, -1.0)
        clip = QPainterPath()
        if radius > 0:
            clip.addRoundedRect(inner, radius, radius)
        else:
            clip.addRect(inner)
        p.setClipPath(clip)

        # Very gentle ambient wash so the whole window has subtle warmth/depth
        tint_hi = QColor(self._accent_hex)
        tint_hi.setAlpha(14 if not self._is_dark else 18)
        tint_lo = QColor(self._accent_hex)
        tint_lo.setAlpha(4 if not self._is_dark else 6)
        grad = QLinearGradient(0, 0, r.width(), r.height())
        grad.setColorAt(0.0, tint_hi)
        grad.setColorAt(0.55, tint_lo)
        grad.setColorAt(1.0, tint_hi)
        p.fillRect(inner, grad)

        if self._mode == "custom" and self._custom_pm is not None:
            p.setOpacity(0.14 if not self._is_dark else 0.17)
            scaled = self._custom_pm.scaled(r.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            sx = (scaled.width() - r.width()) // 2
            sy = (scaled.height() - r.height()) // 2
            p.drawPixmap(0, 0, scaled, sx, sy, r.width(), r.height())
        elif self._tile_cache is not None:
            p.drawTiledPixmap(r, self._tile_cache)
        p.end()


class _HorizontalWheelScrollArea(QScrollArea):
    """Borderless single-row horizontal scroll area that converts vertical mouse-wheel deltas to horizontal scrolling."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        sb = self.horizontalScrollBar()
        if sb.maximum() > 0:
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta:
                step = -int(delta * 0.6)
                sb.setValue(max(sb.minimum(), min(sb.maximum(), sb.value() + step)))
                event.accept()
                return
        super().wheelEvent(event)


class HorizontalChipStrip(QWidget):
    """Single-line horizontal chip strip with automatic RTL/LTR scroll arrows and wheel scrolling."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        spacing: int = 6,
        row_height: int = 34,
        show_arrows: bool = True,
    ):
        super().__init__(parent)
        self._show_arrows = show_arrows
        self._needs_start_align = True
        self.setFixedHeight(row_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        self._btn_start = QPushButton("")
        self._btn_start.setObjectName("ChipScrollBtn")
        self._btn_start.setLayoutDirection(Qt.LeftToRight)
        arrow_sz = max(24, min(28, row_height - 6))
        self._btn_start.setFixedSize(arrow_sz, arrow_sz)
        self._btn_start.setCursor(Qt.PointingHandCursor)
        self._btn_start.setFocusPolicy(Qt.NoFocus)
        self._btn_start.clicked.connect(lambda: self._scroll_by(-180))
        self._btn_start.setVisible(False)
        outer.addWidget(self._btn_start, 0, Qt.AlignVCenter)

        self._scroll = _HorizontalWheelScrollArea()
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.setWidgetResizable(True)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFixedHeight(row_height)

        self._host = QWidget()
        self._host.setAutoFillBackground(False)
        self._host.setStyleSheet("background: transparent;")
        self._host.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self._lay = QHBoxLayout(self._host)
        self._lay.setContentsMargins(0, 2, 0, 2)
        self._lay.setSpacing(spacing)
        self._lay.addStretch(1)
        self._scroll.setWidget(self._host)
        outer.addWidget(self._scroll, 1)

        self._btn_end = QPushButton("")
        self._btn_end.setObjectName("ChipScrollBtn")
        self._btn_end.setLayoutDirection(Qt.LeftToRight)
        self._btn_end.setFixedSize(arrow_sz, arrow_sz)
        self._btn_end.setCursor(Qt.PointingHandCursor)
        self._btn_end.setFocusPolicy(Qt.NoFocus)
        self._btn_end.clicked.connect(lambda: self._scroll_by(180))
        self._btn_end.setVisible(False)
        outer.addWidget(self._btn_end, 0, Qt.AlignVCenter)

        sb = self._scroll.horizontalScrollBar()
        sb.rangeChanged.connect(self._on_range_changed)
        sb.valueChanged.connect(lambda _v: self._update_arrows())
        self._sync_glyphs()

    def add_widget(self, widget: QWidget) -> None:
        # Insert before the trailing stretch so items pack cleanly toward the reading start edge
        idx = max(0, self._lay.count() - 1)
        self._lay.insertWidget(idx, widget, 0, Qt.AlignVCenter)
        self._needs_start_align = True

    def clear_widgets(self) -> None:
        while self._lay.count() > 1:
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._needs_start_align = True
        self._update_arrows()

    def _is_rtl(self) -> bool:
        return self.layoutDirection() == Qt.RightToLeft

    def _sync_glyphs(self) -> None:
        rtl = self._is_rtl()
        self._btn_start.setText("\u200e›\u200e" if rtl else "\u200e‹\u200e")
        self._btn_end.setText("\u200e‹\u200e" if rtl else "\u200e›\u200e")

    def scroll_to_start(self) -> None:
        sb = self._scroll.horizontalScrollBar()
        sb.setValue(sb.minimum())
        self._needs_start_align = False
        self._update_arrows()

    def _scroll_by(self, reading_delta: int) -> None:
        sb = self._scroll.horizontalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), sb.value() + reading_delta)))

    def _on_range_changed(self, _mn: int, _mx: int) -> None:
        if self._needs_start_align:
            self.scroll_to_start()
        else:
            self._update_arrows()

    def _update_arrows(self) -> None:
        sb = self._scroll.horizontalScrollBar()
        overflow = self._show_arrows and sb.maximum() > 2
        self._btn_start.setVisible(overflow)
        self._btn_end.setVisible(overflow)
        if overflow:
            self._btn_start.setEnabled(sb.value() > sb.minimum())
            self._btn_end.setEnabled(sb.value() < sb.maximum())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_glyphs()
        if self._needs_start_align:
            QTimer.singleShot(0, self, self.scroll_to_start)
        else:
            self._update_arrows()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_arrows()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.LayoutDirectionChange:
            self._sync_glyphs()
            self._needs_start_align = True
            QTimer.singleShot(0, self, self.scroll_to_start)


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
            if app.focusWindow() is None:
                return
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


def copy_to_clipboard(text: str, button: QPushButton | None = None, feedback_text: str = "✓") -> None:
    """Copy clean text (without bidi isolates) to the system clipboard with brief button feedback."""
    clean = _BIDI_CONTROLS.sub("", text or "")
    app = QGuiApplication.instance()
    if app is not None:
        cb = app.clipboard()
        if cb is not None:
            cb.setText(clean)
    if button is not None:
        orig = button.property("_nb_copy_orig")
        if orig is None:
            orig = button.text()
            button.setProperty("_nb_copy_orig", orig)
        button.setText(feedback_text)

        def _restore(b=button, label=str(orig)) -> None:
            try:
                b.setText(label)
                b.setProperty("_nb_copy_orig", None)
            except RuntimeError:
                pass

        QTimer.singleShot(1100, button, _restore)


class SeekSlider(QSlider):
    """Horizontal QSlider supporting instant click-to-seek on the groove as well as dragging."""

    seek_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(Qt.Horizontal, parent)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.maximum() > self.minimum():
            span = max(1, self.width())
            ratio = max(0.0, min(1.0, event.position().x() / float(span)))
            val = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(round(ratio * span)), span)
            self.setValue(val)
            self.seek_requested.emit(val)
            event.accept()
        super().mousePressEvent(event)


class AudioClipWidget(QFrame):
    """Compact inline voice clip player attached to a note or comment."""

    play_requested = Signal(dict)
    export_requested = Signal(dict)
    delete_requested = Signal(int)

    def __init__(
        self,
        clip: dict,
        *,
        play_tip: str = "",
        export_tip: str = "",
        delete_tip: str = "",
        allow_export: bool = True,
        allow_delete: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.clip = dict(clip)
        self.setObjectName("AudioClipCard")
        self.setProperty("playing", "false")

        from notebook_app.services.audio_service import format_duration_ms

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(8)

        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("AudioPlayBtn")
        self.btn_play.setFixedSize(28, 28)
        self.btn_play.setCursor(Qt.PointingHandCursor)
        if play_tip:
            self.btn_play.setToolTip(play_tip)
        self.btn_play.clicked.connect(lambda: self.play_requested.emit(self.clip))
        lay.addWidget(self.btn_play)

        from notebook_app.core.voice_icons import fallback_voice_icon

        clip_icon = str(clip.get("icon") or "").strip() or fallback_voice_icon(clip.get("id") or clip.get("filename"))
        self.clip["icon"] = clip_icon
        self.icon_badge = QLabel(clip_icon)
        self.icon_badge.setObjectName("VoiceIconBadge")
        self.icon_badge.setFixedSize(32, 32)
        self.icon_badge.setAlignment(Qt.AlignCenter)
        self.icon_badge.setStyleSheet("font-size: 20px; background: transparent;")
        lay.addWidget(self.icon_badge)

        dur = format_duration_ms(int(clip.get("duration_ms") or 0))
        title = str(clip.get("title") or "").strip() or "🎙️"
        when = str(clip.get("created_at") or "").strip()
        lbl_text = f"{title}  ·  {dur}" + (f"  ·  {when}" if when else "")
        self.lbl = ElidedLabel(bidi_text(lbl_text))
        self.lbl.setObjectName("MetaLine")
        lay.addWidget(self.lbl, 1)

        self.btn_export: QPushButton | None = None
        if allow_export and clip.get("id"):
            self.btn_export = QPushButton("⬇")
            self.btn_export.setObjectName("IconBtn")
            self.btn_export.setFixedSize(24, 24)
            self.btn_export.setCursor(Qt.PointingHandCursor)
            if export_tip:
                self.btn_export.setToolTip(export_tip)
            self.btn_export.clicked.connect(lambda: self.export_requested.emit(self.clip))
            lay.addWidget(self.btn_export)

        self.btn_del: QPushButton | None = None
        if allow_delete and clip.get("id"):
            self.btn_del = QPushButton("✕")
            self.btn_del.setObjectName("IconDangerBtn")
            self.btn_del.setFixedSize(24, 24)
            self.btn_del.setCursor(Qt.PointingHandCursor)
            if delete_tip:
                self.btn_del.setToolTip(delete_tip)
            self.btn_del.clicked.connect(lambda: self.delete_requested.emit(int(self.clip["id"])))
            lay.addWidget(self.btn_del)

    def set_duration_ms(self, duration_ms: int) -> None:
        from notebook_app.services.audio_service import format_duration_ms

        self.clip["duration_ms"] = max(0, int(duration_ms or 0))
        dur = format_duration_ms(self.clip["duration_ms"])
        title = str(self.clip.get("title") or "").strip() or "🎙️"
        when = str(self.clip.get("created_at") or "").strip()
        lbl_text = f"🎙️ {title}  ·  {dur}" + (f"  ·  {when}" if when else "")
        self.lbl.setText(bidi_text(lbl_text))

    def set_playing(self, playing: bool) -> None:
        flag = "true" if playing else "false"
        self.btn_play.setText("⏸" if playing else "▶")
        if self.property("playing") != flag:
            self.setProperty("playing", flag)
            self.style().unpolish(self)
            self.style().polish(self)


_FORM_FOCUS_TYPES = (
    QLineEdit,
    QTextEdit,
    QPlainTextEdit,
    QComboBox,
    QAbstractSpinBox,
    QAbstractButton,
)


def _is_explicitly_hidden(w: QWidget) -> bool:
    """True only when `w` was explicitly hidden (ignores newly-added children awaiting Qt ShowToParent)."""
    return w.isHidden() and w.testAttribute(Qt.WA_WState_ExplicitShowHide)


def _collect_focus_chain(root: QWidget | QLayout, out: list[QWidget], seen: set[int]) -> None:
    """Recursively collect visible, enabled form controls & buttons in exact layout order."""
    if isinstance(root, QWidget):
        if _is_explicitly_hidden(root) or root.objectName() == "WindowTitleBar":
            return
        if isinstance(root, _FORM_FOCUS_TYPES):
            if root.isEnabled() and id(root) not in seen:
                seen.add(id(root))
                out.append(root)
            return
        if isinstance(root, QScrollArea):
            root.setFocusPolicy(Qt.NoFocus)
            inner = root.widget()
            if inner is not None:
                _collect_focus_chain(inner, out, seen)
            return
        if isinstance(root, QTabWidget):
            cur = root.currentWidget()
            if cur is not None:
                _collect_focus_chain(cur, out, seen)
            return
        lay = root.layout()
        if lay is not None:
            _collect_focus_chain(lay, out, seen)
        return

    for i in range(root.count()):
        item = root.itemAt(i)
        if item is None:
            continue
        w = item.widget()
        if w is not None:
            _collect_focus_chain(w, out, seen)
        else:
            sub = item.layout()
            if sub is not None:
                _collect_focus_chain(sub, out, seen)


class FormKeyboardNavigator(QObject):
    """Provides full Tab/Shift+Tab/Arrow/Enter keyboard navigation across form fields and buttons."""

    def __init__(
        self,
        dialog: QDialog,
        containers: list[QWidget] | None = None,
        scroll_area: QScrollArea | None = None,
    ):
        super().__init__(dialog)
        self._dialog = dialog
        self._containers = list(containers) if containers is not None else [dialog]
        self._scroll_area = scroll_area
        self._chain: list[QWidget] = []
        self.refresh()

    @property
    def chain(self) -> list[QWidget]:
        return list(self._chain)

    def refresh(self, containers: list[QWidget] | None = None) -> list[QWidget]:
        """Recompute visual tab order across all visible inputs and buttons."""
        if containers is not None:
            self._containers = list(containers)
        chain: list[QWidget] = []
        seen: set[int] = set()
        for root in self._containers:
            if root is not None:
                _collect_focus_chain(root, chain, seen)

        for w in chain:
            w.setFocusPolicy(Qt.StrongFocus)
            if isinstance(w, (QTextEdit, QPlainTextEdit)):
                w.setTabChangesFocus(True)
            elif isinstance(w, QPushButton):
                w.setAutoDefault(False)
                w.setDefault(False)
            if not w.property("_kb_nav_installed"):
                w.installEventFilter(self)
                w.setProperty("_kb_nav_installed", True)

        for i in range(len(chain) - 1):
            QWidget.setTabOrder(chain[i], chain[i + 1])

        self._chain = chain
        return list(chain)

    def _move_from(self, current: QWidget, step: int) -> bool:
        live = [w for w in self._chain if w.isEnabled() and not _is_explicitly_hidden(w)]
        if not live:
            return False
        try:
            idx = live.index(current)
        except ValueError:
            live[0].setFocus(Qt.TabFocusReason)
            return True
        nxt = live[(idx + step) % len(live)]
        nxt.setFocus(Qt.TabFocusReason if step > 0 else Qt.BacktabFocusReason)
        return True

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        etype = event.type()
        if etype == QEvent.FocusIn and self._scroll_area is not None and isinstance(obj, QWidget):
            inner = self._scroll_area.widget()
            if inner is not None and inner.isAncestorOf(obj):
                self._scroll_area.ensureWidgetVisible(obj, 20, 24)
            return False

        if etype == QEvent.KeyPress and isinstance(obj, QWidget):
            key = event.key()
            mods = event.modifiers()
            no_mod = mods == Qt.NoModifier
            if no_mod and key in (Qt.Key_Return, Qt.Key_Enter):
                if isinstance(obj, QPushButton):
                    obj.click()
                    return True
                if isinstance(obj, QCheckBox):
                    obj.toggle()
                    return True
            if no_mod and key in (Qt.Key_Left, Qt.Key_Right) and isinstance(obj, (QPushButton, QCheckBox)):
                is_rtl = self._dialog.layoutDirection() == Qt.RightToLeft
                forward = (key == Qt.Key_Left) if is_rtl else (key == Qt.Key_Right)
                return self._move_from(obj, 1 if forward else -1)

        return super().eventFilter(obj, event)


def install_form_keyboard_nav(
    dialog: QDialog,
    containers: list[QWidget] | None = None,
    scroll_area: QScrollArea | None = None,
) -> FormKeyboardNavigator:
    """Attach a `FormKeyboardNavigator` to `dialog` and return it for dynamic refreshes."""
    nav = FormKeyboardNavigator(dialog, containers=containers, scroll_area=scroll_area)
    dialog._keyboard_nav = nav  # type: ignore[attr-defined]
    return nav
