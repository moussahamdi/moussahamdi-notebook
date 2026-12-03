"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Unified Main Window (`ui/main_window.py`)
Layout Architecture:
  1. Dark Facebook-style Top Header Bar (replaces title bar; draggable; ONLY Close `✕` at end):
       - Home Logo Button `MOUSSAHAMDI` (Right side in Arabic RTL, Left in LTR)
       - Dark Search Bar (`search_ed`) + Classic Text Search (`🔍`) + 2-per-row Image Search (`🖼️`)
       - Close button (`✕`) at the far end
  2. Cover Banner (clean default cover with NO logo + 6 ready-made presets + user custom image)
  3. Separated Clickable Centered Breadcrumb Links directly beneath the Cover
  4. Compact Action Strip (`+ قسم`, `+ ملاحظة`)
  5. Section Filter & Pagination Bar (All / General / Pinned inside each section — NO Hidden UI)
  6. Three-level Forum Navigation:
       - Home / Category view: Nested Forum Category Boxes enclosing their Note Sections
       - Section view: Forum Topic List (first 25 words ONLY, NO images rendered, single-click opens Note)
       - Note Detail Page: Full note text, full attached images + captions, inline Comments (`التعليقات`)
  7. Comprehensive Statistics Bar (using `تعليقات`)
  8. Bottom Settings Bar (below Statistics): Color Scheme, Light/Dark Theme, Language, Export & About
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeySequence, QLinearGradient, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __full_title__
from notebook_app.core.database import get_asset_path
from notebook_app.core.i18n import LANG_DISPLAY, SUPPORTED_LANGS, I18n
from notebook_app.core.theme import COLOR_SCHEMES, SUPPORTED_SCHEMES, build_qss, normalize_scheme, scheme_label
from notebook_app.services.note_service import (
    AVAILABLE_ICONS,
    COVER_PRESETS,
    MAX_IMAGES_PER_NOTE,
    NoteService,
    count_words,
    first_n_words,
)
from notebook_app.ui.about_dialog import AboutDialog
from notebook_app.ui.note_dialog import DescriptionEditorDialog, NoteEditorDialog, NoteRepliesDialog, SectionEditorDialog
from notebook_app.ui.search_dialog import SearchEngineDialog
from notebook_app.ui.title_bar import MessengerTitleBar


_COVER_PALETTES: dict[str, tuple[str, str, str, str]] = {
    "emerald_gold": ("#064E3B", "#0A7456", "#F5B63F", "#34D399"),
    "ocean_horizon": ("#0C2D57", "#1B5FC4", "#6AAEFF", "#38BDF8"),
    "sunset_amber": ("#5C2808", "#B45309", "#FBBF24", "#F97316"),
    "olive_canopy": ("#273B0B", "#476F0F", "#B3D95A", "#84CC16"),
    "royal_midnight": ("#1E1B4B", "#4338CA", "#A5B4FC", "#818CF8"),
    "slate_grid": ("#111827", "#334155", "#38BDF8", "#64748B"),
}


def render_cover_preset_pixmap(preset_id: str, width: int = 480, height: int = 92) -> QPixmap:
    """Renders a crisp zero-radius architectural ready-made cover banner with NO logo/text."""
    c1, c2, stripe, accent2 = _COVER_PALETTES.get(preset_id, _COVER_PALETTES["emerald_gold"])
    w = max(120, int(width))
    h = max(48, int(height))
    pm = QPixmap(w, h)
    pm.fill(QColor(c1))

    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    p.fillRect(0, 0, w, h, grad)

    # Subtle architectural grid lines
    grid_pen = QPen(QColor(255, 255, 255, 22))
    grid_pen.setWidth(1)
    p.setPen(grid_pen)
    step = 24
    for x in range(0, w, step):
        p.drawLine(x, 0, x, h)
    for y in range(0, h, step):
        p.drawLine(0, y, w, y)

    # Geometric blocks (no text / no logo)
    b1 = QColor(accent2)
    b1.setAlpha(42)
    p.fillRect(int(w * 0.06), int(h * 0.16), int(w * 0.22), int(h * 0.56), b1)

    b2 = QColor(stripe)
    b2.setAlpha(55)
    p.fillRect(int(w * 0.66), 0, int(w * 0.14), h, b2)
    b2.setAlpha(30)
    p.fillRect(int(w * 0.82), 0, int(w * 0.09), h, b2)

    p.fillRect(0, h - 5, w, 5, QColor(stripe))
    p.end()
    return pm


class WindowDragHandle(QLabel):
    """Dedicated hand-icon drag handle between MOUSSAHAMDI logo and search bar to move the window."""

    def __init__(self, target_window: QWidget, parent: QWidget | None = None):
        super().__init__("✋", parent)
        self._target_window = target_window
        self._drag_offset: QPoint | None = None
        self.setObjectName("FbDragHandle")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(28, 30)
        self.setCursor(Qt.OpenHandCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self._target_window.frameGeometry().topLeft()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self._target_window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        self.setCursor(Qt.OpenHandCursor)
        super().mouseReleaseEvent(event)


class DraggableTopBar(QFrame):
    """Dark Facebook-style top bar that also allows dragging the frameless window."""

    def __init__(self, target_window: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._target_window = target_window
        self._drag_offset: QPoint | None = None
        self.setObjectName("FbTopBar")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.childAt(event.position().toPoint()) is None:
            self._drag_offset = event.globalPosition().toPoint() - self._target_window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self._target_window.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class CoverPickerDialog(QDialog):
    """Dialog allowing user to select from 6 ready-made covers or upload a custom cover image."""

    def __init__(
        self,
        service: NoteService,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self.chosen_config: dict[str, str] | None = None

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(430, 390)

        direction = Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = QFrame()
        shell.setObjectName("MessengerWindowShell")
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        slay.setSpacing(0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("cover_dlg_title"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        body = QVBoxLayout()
        body.setContentsMargins(12, 10, 12, 12)
        body.setSpacing(8)

        btn_upload = QPushButton(i18n.t("cover_choose_file"))
        btn_upload.setFixedHeight(32)
        btn_upload.setCursor(Qt.PointingHandCursor)
        btn_upload.clicked.connect(self._on_choose_custom_file)
        body.addWidget(btn_upload)

        lbl_pre = QLabel(i18n.t("cover_presets_lbl"))
        lbl_pre.setStyleSheet("font-size: 11.5px; font-weight: 800;")
        body.addWidget(lbl_pre)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        cur = service.get_cover_config()
        for idx, pid in enumerate(COVER_PRESETS):
            card = QFrame()
            card.setObjectName("GoogleImageTile")
            card.setProperty("selected", "true" if (cur["mode"] == "preset" and cur["value"] == pid) else "false")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(4, 4, 4, 5)
            cl.setSpacing(4)

            thumb = QLabel()
            thumb.setFixedHeight(58)
            thumb.setAlignment(Qt.AlignCenter)
            thumb.setPixmap(render_cover_preset_pixmap(pid, 180, 56))
            cl.addWidget(thumb)

            btn_pick = QPushButton(i18n.t(f"cover_preset_{pid}"))
            btn_pick.setObjectName("SecondaryBtn")
            btn_pick.setCursor(Qt.PointingHandCursor)
            btn_pick.clicked.connect(lambda _=False, p=pid: self._on_pick_preset(p))
            cl.addWidget(btn_pick)

            grid.addWidget(card, idx // 2, idx % 2)
        body.addLayout(grid, 1)

        btn_close = QPushButton(i18n.t("btn_close"))
        btn_close.setObjectName("SecondaryBtn")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.reject)
        body.addWidget(btn_close, 0, Qt.AlignRight)

        slay.addLayout(body, 1)
        root.addWidget(shell)

    def _on_pick_preset(self, preset_id: str) -> None:
        self.chosen_config = self.service.set_cover_preset(preset_id)
        self.accept()

    def _on_choose_custom_file(self) -> None:
        p_str, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("cover_choose_file"),
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",
        )
        if p_str:
            self.chosen_config = self.service.save_custom_cover(p_str)
            self.accept()


class CoverBannerWidget(QFrame):
    """Full-width cover banner with a clean default cover (no logo) + user custom upload."""

    change_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CoverBanner")
        self.setFixedHeight(88)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._config: dict[str, str] = {"mode": "preset", "value": COVER_PRESETS[0], "path": ""}
        self._pixmap = QPixmap()

        self.btn_change = QPushButton("", self)
        self.btn_change.setObjectName("CoverEditBtn")
        self.btn_change.setCursor(Qt.PointingHandCursor)
        self.btn_change.clicked.connect(self.change_requested.emit)
        self._is_rtl = True

    def set_button_text(self, text: str, is_rtl: bool) -> None:
        self._is_rtl = is_rtl
        self.btn_change.setText(text)
        self.btn_change.adjustSize()
        self._reposition_btn()

    def set_cover_config(self, cfg: dict[str, str]) -> None:
        self._config = dict(cfg)
        self._rebuild_pixmap()
        self.update()

    def _reposition_btn(self) -> None:
        bw = max(72, self.btn_change.sizeHint().width() + 8)
        bh = max(24, self.btn_change.sizeHint().height())
        self.btn_change.setFixedSize(bw, bh)
        x = 8 if self._is_rtl else max(8, self.width() - bw - 8)
        y = max(6, self.height() - bh - 10)
        self.btn_change.move(x, y)

    def _rebuild_pixmap(self) -> None:
        w = max(240, self.width())
        h = max(48, self.height())
        if self._config.get("mode") == "custom" and self._config.get("path"):
            p = Path(self._config["path"])
            if p.exists() and p.is_file():
                raw = QPixmap(str(p))
                if not raw.isNull():
                    scaled = raw.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    sx = max(0, (scaled.width() - w) // 2)
                    sy = max(0, (scaled.height() - h) // 2)
                    self._pixmap = scaled.copy(sx, sy, min(w, scaled.width()), min(h, scaled.height()))
                    return
        self._pixmap = render_cover_preset_pixmap(self._config.get("value", COVER_PRESETS[0]), w, h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rebuild_pixmap()
        self._reposition_btn()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._pixmap.isNull():
            painter = QPainter(self)
            painter.drawPixmap(QPoint(0, 0), self._pixmap)
            painter.end()


class ForumSectionCard(QFrame):
    """Forum section card inside a category (or standalone): icon, name, description, latest note & actions."""

    open_clicked = Signal(int)
    edit_desc_clicked = Signal(int)

    def __init__(
        self,
        sec: dict[str, Any],
        i18n: I18n,
        in_category: bool = False,
        display_depth: int | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._sec = sec
        accepts = bool(sec.get("accepts_notes"))
        self.setObjectName("ForumSectionCard")
        self.setProperty("category_only", "false" if accepts else "true")
        self.setProperty("in_category", "true" if in_category else "false")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.setCursor(Qt.PointingHandCursor)

        is_rtl = i18n.is_rtl
        self.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        abs_align = (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignTop

        v = QVBoxLayout(self)
        v.setContentsMargins(9, 7, 9, 7)
        v.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        kind = sec.get("kind", "main")
        if kind == "category":
            badge_txt = i18n.t("cat_no_notes_badge")
        elif kind == "sub":
            badge_txt = i18n.t("section_sub_badge")
        else:
            badge_txt = i18n.t("section_main_badge")

        eff_depth = int(sec.get("depth", 0)) if display_depth is None else max(0, int(display_depth))
        sec_icon = str(sec.get("icon") or ("📁" if not accepts else "💬"))
        indent_spaces = "  " * eff_depth
        branch = "↳ " if eff_depth > 0 else ""
        title_lbl = QLabel(f"{indent_spaces}{branch}{sec_icon} {sec.get('name', '')}")
        title_lbl.setObjectName("SectionTitle")
        title_lbl.setWordWrap(True)
        title_lbl.setAlignment(abs_align)
        top.addWidget(title_lbl, 1)

        badge_lbl = QLabel(badge_txt)
        badge_lbl.setObjectName("StickyTagChip")
        top.addWidget(badge_lbl, 0, Qt.AlignTop)

        v.addLayout(top)

        desc = str(sec.get("description") or "").strip()
        if desc:
            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("SectionDesc")
            desc_lbl.setWordWrap(True)
            desc_lbl.setAlignment(abs_align)
            v.addWidget(desc_lbl)

        excerpt = str(sec.get("latest_note_excerpt") or "").strip()
        latest_dt = str(sec.get("latest_note_date") or "").strip()
        ex_val = excerpt if excerpt else i18n.t("no_latest_note")
        ex_lbl = QLabel(f"{i18n.t('latest_note_lbl')} {ex_val}")
        ex_lbl.setObjectName("LatestNoteExcerpt")
        ex_lbl.setWordWrap(True)
        ex_lbl.setAlignment(abs_align)
        v.addWidget(ex_lbl)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 2, 0, 0)
        foot.setSpacing(6)

        dt_lbl = QLabel(f"{i18n.t('latest_date_lbl')} {latest_dt or i18n.t('no_latest_date')}")
        dt_lbl.setObjectName("LatestNoteDate")
        dt_lbl.setWordWrap(True)
        dt_lbl.setAlignment(abs_align)
        foot.addWidget(dt_lbl, 1)

        self._btn_desc = QPushButton(i18n.t("btn_edit_desc"))
        self._btn_desc.setObjectName("SecondaryBtn")
        self._btn_desc.setCursor(Qt.PointingHandCursor)
        self._btn_desc.clicked.connect(lambda _=False: self.edit_desc_clicked.emit(int(self._sec["id"])))
        foot.addWidget(self._btn_desc, 0, Qt.AlignVCenter)

        self._btn_open: QPushButton | None = None
        if accepts:
            btn_open = QPushButton(i18n.t("btn_open_section"))
            btn_open.setCursor(Qt.PointingHandCursor)
            btn_open.clicked.connect(lambda _=False: self.open_clicked.emit(int(self._sec["id"])))
            foot.addWidget(btn_open, 0, Qt.AlignVCenter)
            self._btn_open = btn_open

        v.addLayout(foot)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            child = self.childAt(event.position().toPoint())
            if child is not self._btn_desc and child is not self._btn_open:
                self.open_clicked.emit(int(self._sec["id"]))
                event.accept()
                return
        super().mouseReleaseEvent(event)


class ForumCategoryBox(QFrame):
    """True forum-style Category container enclosing its child note sections inside."""

    open_clicked = Signal(int)
    edit_desc_clicked = Signal(int)

    def __init__(self, cat: dict[str, Any], i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self._cat = cat
        self.setObjectName("ForumCategoryBox")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        is_rtl = i18n.is_rtl
        self.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        abs_align = (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignTop

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._header = QFrame(self)
        self._header.setObjectName("ForumCategoryHeader")
        self._header.setCursor(Qt.PointingHandCursor)
        hv = QVBoxLayout(self._header)
        hv.setContentsMargins(10, 7, 10, 7)
        hv.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        cat_icon = str(cat.get("icon") or "📁")
        title_lbl = QLabel(f"{cat_icon} {cat.get('name', '')}")
        title_lbl.setObjectName("CategoryHeaderTitle")
        title_lbl.setWordWrap(True)
        title_lbl.setAlignment(abs_align)
        top.addWidget(title_lbl, 1)

        badge_lbl = QLabel(i18n.t("cat_no_notes_badge"))
        badge_lbl.setObjectName("CategoryHeaderBadge")
        top.addWidget(badge_lbl, 0, Qt.AlignTop)

        self._btn_desc = QPushButton(i18n.t("btn_edit_desc"))
        self._btn_desc.setObjectName("CategoryHeaderBtn")
        self._btn_desc.setCursor(Qt.PointingHandCursor)
        self._btn_desc.clicked.connect(lambda _=False: self.edit_desc_clicked.emit(int(self._cat["id"])))
        top.addWidget(self._btn_desc, 0, Qt.AlignTop)
        hv.addLayout(top)

        desc = str(cat.get("description") or "").strip()
        if desc:
            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("CategoryHeaderDesc")
            desc_lbl.setWordWrap(True)
            desc_lbl.setAlignment(abs_align)
            hv.addWidget(desc_lbl)

        outer.addWidget(self._header)

        self.body_widget = QWidget(self)
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(7, 7, 7, 7)
        self.body_layout.setSpacing(6)
        outer.addWidget(self.body_widget)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            if self._header.geometry().contains(pos):
                child = self.childAt(pos)
                if child is not self._btn_desc:
                    self.open_clicked.emit(int(self._cat["id"]))
                    event.accept()
                    return
        super().mouseReleaseEvent(event)


class StickyNoteCard(QFrame):
    """Forum Topic Row inside a Section: shows first 25 words ONLY, NO images; single-click opens Note page."""

    open_clicked = Signal(int)
    pin_clicked = Signal(int)
    edit_clicked = Signal(dict)
    delete_clicked = Signal(int)
    replies_clicked = Signal(dict)

    def __init__(self, row: dict[str, Any], i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self._row = row
        self.setObjectName("StickyNoteCard")
        self.setProperty("pinned", "true" if row.get("is_pinned") else "false")
        self.setProperty("hidden_note", "false")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.setCursor(Qt.PointingHandCursor)

        is_rtl = i18n.is_rtl
        self.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        abs_align = (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignTop

        v = QVBoxLayout(self)
        v.setContentsMargins(9, 7, 9, 7)
        v.setSpacing(5)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)

        meta_parts: list[str] = [str(row.get("icon") or "📝")]
        if row.get("is_pinned"):
            meta_parts.append("📌")
        imgs_cnt = len(list(row.get("images") or [])[:MAX_IMAGES_PER_NOTE])
        if imgs_cnt:
            meta_parts.append(f"🖼️ {imgs_cnt}")
        tags_raw = str(row.get("tags") or "").strip()
        if tags_raw:
            meta_parts.append(f"🏷️ {tags_raw}")
        elif row.get("is_general"):
            meta_parts.append(f"[{i18n.t('general_badge')}]")

        meta_lbl = QLabel("  ".join(meta_parts))
        meta_lbl.setObjectName("StickyTagChip")
        meta_lbl.setWordWrap(True)
        meta_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        top.addWidget(meta_lbl, 1)

        self._btn_pin = QPushButton("📌")
        self._btn_pin.setObjectName("SecondaryBtn")
        self._btn_pin.setFixedSize(24, 22)
        self._btn_pin.setToolTip(i18n.t("tip_pin_note"))
        self._btn_pin.setCursor(Qt.PointingHandCursor)
        self._btn_pin.clicked.connect(lambda: self.pin_clicked.emit(int(self._row["id"])))
        top.addWidget(self._btn_pin)

        self._btn_edit = QPushButton("✏️")
        self._btn_edit.setObjectName("SecondaryBtn")
        self._btn_edit.setFixedSize(24, 22)
        self._btn_edit.setToolTip(i18n.t("btn_edit"))
        self._btn_edit.setCursor(Qt.PointingHandCursor)
        self._btn_edit.clicked.connect(lambda: self.edit_clicked.emit(self._row))
        top.addWidget(self._btn_edit)

        self._btn_del = QPushButton("✕")
        self._btn_del.setObjectName("DangerBtn")
        self._btn_del.setFixedSize(24, 22)
        self._btn_del.setToolTip(i18n.t("btn_delete"))
        self._btn_del.setCursor(Qt.PointingHandCursor)
        self._btn_del.clicked.connect(lambda: self.delete_clicked.emit(int(self._row["id"])))
        top.addWidget(self._btn_del)
        v.addLayout(top)

        # Strictly first 25 words only (like forum topic titles — NO images rendered here!)
        full_body = str(row.get("body") or "")
        preview_25 = first_n_words(full_body, 25)
        if count_words(full_body) > 25:
            preview_25 = f"{preview_25}…"
        self.body_lbl = QLabel(preview_25)
        self.body_lbl.setObjectName("StickyBody")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setAlignment(abs_align)
        self.body_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        v.addWidget(self.body_lbl)

        foot_row = QHBoxLayout()
        foot_row.setSpacing(6)
        ts = str(row.get("updated_at") or "")
        wc = int(row.get("word_count") or 0)
        foot_lbl = QLabel(f"{i18n.t('words_counter', count=wc)}  •  {ts}" if ts else i18n.t("words_counter", count=wc))
        foot_lbl.setObjectName("StickyTime")
        foot_lbl.setAlignment(abs_align)
        foot_row.addWidget(foot_lbl, 1)

        self._btn_rep = QPushButton(i18n.t("btn_replies", count=int(row.get("replies_count") or 0)))
        self._btn_rep.setObjectName("SecondaryBtn")
        self._btn_rep.setCursor(Qt.PointingHandCursor)
        self._btn_rep.clicked.connect(lambda: self.open_clicked.emit(int(self._row["id"])))
        foot_row.addWidget(self._btn_rep)
        v.addLayout(foot_row)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            child = self.childAt(event.position().toPoint())
            if child not in (self._btn_pin, self._btn_edit, self._btn_del, self._btn_rep):
                self.open_clicked.emit(int(self._row["id"]))
                event.accept()
                return
        super().mouseReleaseEvent(event)


class NotebookMessengerWindow(QMainWindow):
    """MOUSSAHAMDI Notebook 1.1.0 Gold — Unified Forum Main Window (`480 × 827 px`)."""

    MESSENGER_W = 480
    MESSENGER_H = 827
    MIN_W = 360
    MIN_H = 540

    def __init__(self, service: NoteService, lang: str | None = None, theme: str | None = None, scheme: str | None = None):
        super().__init__()
        self.service = service
        self.i18n = I18n(lang or service.get_setting("lang", "ar"))
        self.theme = (theme or service.get_setting("theme", "light")).lower()
        self.scheme = normalize_scheme(scheme or service.get_setting("scheme", "emerald"))
        self.always_on_top = service.get_setting("always_on_top", "false") == "true"

        icon_path = get_asset_path("icon.png")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.current_section_id: int | None = None
        self.current_note_id: int | None = None
        self.current_page: int = 1
        self.page_size: int = self.service.get_page_size()
        self.filter_mode: str = "all"
        self.active_tag: str = ""
        self._sections_cache: list[dict[str, Any]] = []
        self._rows_cache: list[dict[str, Any]] = []
        self._total_pages: int = 1

        flags = Qt.Window | Qt.FramelessWindowHint
        if self.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self._apply_messenger_geometry()

        self.shell = QFrame()
        self.shell.setObjectName("MessengerWindowShell")
        self.setCentralWidget(self.shell)

        root = QVBoxLayout(self.shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Dark Facebook-style Top Header Bar (replaces Title Bar; Close `✕` at end)
        self.fb_top_bar = DraggableTopBar(self, parent=self.shell)
        fb_lay = QHBoxLayout(self.fb_top_bar)
        fb_lay.setContentsMargins(8, 6, 8, 6)
        fb_lay.setSpacing(5)

        self.btn_brand_home = QPushButton("MOUSSAHAMDI")
        self.btn_brand_home.setObjectName("BrandLogoBtn")
        self.btn_brand_home.setFixedHeight(30)
        self.btn_brand_home.setCursor(Qt.PointingHandCursor)
        self.btn_brand_home.clicked.connect(self.leave_section)
        fb_lay.addWidget(self.btn_brand_home)

        self.drag_handle = WindowDragHandle(self, parent=self.fb_top_bar)
        fb_lay.addWidget(self.drag_handle)

        self.search_ed = QLineEdit()
        self.search_ed.setObjectName("FbSearchInput")
        self.search_ed.setFixedHeight(30)
        self.search_ed.textChanged.connect(self._on_search_changed)
        self.search_ed.returnPressed.connect(lambda: self._on_open_search_engine("text"))
        fb_lay.addWidget(self.search_ed, 1)

        self.btn_search_engine = QPushButton("🔍")
        self.btn_search_engine.setObjectName("FbBarBtn")
        self.btn_search_engine.setFixedHeight(30)
        self.btn_search_engine.setCursor(Qt.PointingHandCursor)
        self.btn_search_engine.clicked.connect(lambda: self._on_open_search_engine("text"))
        fb_lay.addWidget(self.btn_search_engine)

        self.btn_img_search = QPushButton("")
        self.btn_img_search.setObjectName("FbBarBtn")
        self.btn_img_search.setFixedHeight(30)
        self.btn_img_search.setCursor(Qt.PointingHandCursor)
        self.btn_img_search.clicked.connect(lambda: self._on_open_search_engine("images"))
        fb_lay.addWidget(self.btn_img_search)

        self.btn_close_win = QPushButton("✕")
        self.btn_close_win.setObjectName("FbCloseBtn")
        self.btn_close_win.setFixedSize(28, 30)
        self.btn_close_win.setCursor(Qt.PointingHandCursor)
        self.btn_close_win.clicked.connect(self.close)
        fb_lay.addWidget(self.btn_close_win)

        root.addWidget(self.fb_top_bar)

        # 2. Cover Banner (clean default cover with NO logo + ready-made presets + user image)
        self.cover_banner = CoverBannerWidget(parent=self.shell)
        self.cover_banner.change_requested.connect(self._on_change_cover)
        self.cover_banner.set_cover_config(self.service.get_cover_config())
        root.addWidget(self.cover_banner)

        # 3. Separated Clickable Centered Breadcrumb Bar directly beneath the Cover
        self.breadcrumb_bar = QFrame()
        self.breadcrumb_bar.setObjectName("BreadcrumbCenterBar")
        bb = QHBoxLayout(self.breadcrumb_bar)
        bb.setContentsMargins(10, 5, 10, 5)
        bb.setSpacing(4)

        self.breadcrumb_lbl = QLabel("")
        self.breadcrumb_lbl.setObjectName("BreadcrumbCenterText")
        self.breadcrumb_lbl.setTextFormat(Qt.RichText)
        self.breadcrumb_lbl.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.breadcrumb_lbl.setOpenExternalLinks(False)
        self.breadcrumb_lbl.setWordWrap(True)
        self.breadcrumb_lbl.setAlignment(Qt.AlignCenter)
        self.breadcrumb_lbl.linkActivated.connect(self._on_breadcrumb_link)
        bb.addWidget(self.breadcrumb_lbl, 1)
        root.addWidget(self.breadcrumb_bar)

        # 4. Compact Action Bar (+ Section / + Note)
        self.action_box = QWidget()
        ab = QHBoxLayout(self.action_box)
        ab.setContentsMargins(8, 6, 8, 5)
        ab.setSpacing(6)

        self.btn_add_section = QPushButton("")
        self.btn_add_section.setObjectName("SecondaryBtn")
        self.btn_add_section.setFixedHeight(27)
        self.btn_add_section.setCursor(Qt.PointingHandCursor)
        self.btn_add_section.clicked.connect(self._on_add_section)
        ab.addWidget(self.btn_add_section)

        self.btn_add = QPushButton("")
        self.btn_add.setFixedHeight(27)
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.clicked.connect(self._on_add_note)
        ab.addWidget(self.btn_add)

        ab.addStretch(1)
        root.addWidget(self.action_box)

        # 5. Section Filter & Pagination Bar (All / General / Pinned inside each section — NO Hidden!)
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("FilterBar")
        self.filter_bar.setVisible(False)
        fb = QVBoxLayout(self.filter_bar)
        fb.setContentsMargins(8, 5, 8, 5)
        fb.setSpacing(5)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(4)
        self._mode_btns: dict[str, QPushButton] = {}
        for mode in ("all", "general", "pinned"):
            b = QPushButton("")
            b.setObjectName("ToggleChip")
            b.setCheckable(True)
            b.setChecked(mode == "all")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, m=mode: self._set_filter_mode(m))
            self._mode_btns[mode] = b
            chips_row.addWidget(b)
        chips_row.addStretch(1)
        fb.addLayout(chips_row)

        self.tag_combo = QComboBox()
        self.tag_combo.setFixedHeight(25)
        self.tag_combo.currentIndexChanged.connect(self._on_tag_filter_changed)
        fb.addWidget(self.tag_combo)

        page_row = QHBoxLayout()
        page_row.setSpacing(4)
        self.page_size_lbl = QLabel("")
        self.page_size_lbl.setStyleSheet("font-size: 10.5px; font-weight: 700;")
        page_row.addWidget(self.page_size_lbl)

        self.page_size_combo = QComboBox()
        self.page_size_combo.setFixedHeight(24)
        for sz in (3, 5, 10, 20):
            self.page_size_combo.addItem(str(sz), sz)
        idx_sz = self.page_size_combo.findData(self.page_size)
        if idx_sz < 0:
            self.page_size_combo.addItem(str(self.page_size), self.page_size)
            idx_sz = self.page_size_combo.findData(self.page_size)
        self.page_size_combo.setCurrentIndex(max(0, idx_sz))
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)
        page_row.addWidget(self.page_size_combo)

        page_row.addStretch(1)

        self.btn_prev = QPushButton("")
        self.btn_prev.setObjectName("SecondaryBtn")
        self.btn_prev.setCursor(Qt.PointingHandCursor)
        self.btn_prev.clicked.connect(self._on_prev_page)
        page_row.addWidget(self.btn_prev)

        self.page_lbl = QLabel("")
        self.page_lbl.setStyleSheet("font-size: 11px; font-weight: 800;")
        page_row.addWidget(self.page_lbl)

        self.btn_next = QPushButton("")
        self.btn_next.setObjectName("SecondaryBtn")
        self.btn_next.setCursor(Qt.PointingHandCursor)
        self.btn_next.clicked.connect(self._on_next_page)
        page_row.addWidget(self.btn_next)

        fb.addLayout(page_row)
        root.addWidget(self.filter_bar)

        # 6. Scrollable Forum / Section / Note Detail Area
        self.sticky_scroll = QScrollArea()
        self.sticky_scroll.setWidgetResizable(True)
        self.sticky_scroll.setFrameShape(QScrollArea.NoFrame)
        self.sticky_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sticky_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._sticky_host = QWidget()
        self.sticky_layout = QVBoxLayout(self._sticky_host)
        self.sticky_layout.setContentsMargins(8, 8, 8, 8)
        self.sticky_layout.setSpacing(7)
        self.sticky_scroll.setWidget(self._sticky_host)
        root.addWidget(self.sticky_scroll, 1)

        self.empty_lbl = QLabel("")
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_lbl.setStyleSheet("padding: 18px 12px; font-size: 12px;")
        self.empty_lbl.setVisible(False)
        root.addWidget(self.empty_lbl)

        # 7. Comprehensive Statistics Bar
        self.status_bar = QFrame()
        self.status_bar.setObjectName("StatusBar")
        self.status_bar.setMinimumHeight(30)
        sb = QHBoxLayout(self.status_bar)
        sb.setContentsMargins(10, 4, 10, 4)
        sb.setSpacing(6)
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("StatusText")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setAlignment(Qt.AlignCenter)
        sb.addWidget(self.status_lbl, 1)
        root.addWidget(self.status_bar)

        # 8. Bottom Settings Bar (BELOW Statistics): Color Scheme, Theme, Language, Export & About
        self.bottom_settings_bar = QFrame()
        self.bottom_settings_bar.setObjectName("BottomSettingsBar")
        cs = QHBoxLayout(self.bottom_settings_bar)
        cs.setContentsMargins(8, 5, 4, 5)
        cs.setSpacing(4)

        self.scheme_combo = QComboBox()
        self.scheme_combo.setFixedHeight(26)
        self.scheme_combo.setMinimumWidth(92)
        self.scheme_combo.currentIndexChanged.connect(self._on_scheme_changed)
        cs.addWidget(self.scheme_combo, 1)

        self.lang_combo = QComboBox()
        self.lang_combo.setFixedHeight(26)
        self.lang_combo.setMinimumWidth(86)
        for lc in SUPPORTED_LANGS:
            self.lang_combo.addItem(LANG_DISPLAY[lc], lc)
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        cs.addWidget(self.lang_combo, 1)

        self.btn_theme = QPushButton("🌙")
        self.btn_theme.setObjectName("SecondaryBtn")
        self.btn_theme.setFixedSize(28, 26)
        self.btn_theme.setCursor(Qt.PointingHandCursor)
        self.btn_theme.clicked.connect(self._toggle_theme)
        cs.addWidget(self.btn_theme)

        self.btn_export = QPushButton("⬇")
        self.btn_export.setObjectName("SecondaryBtn")
        self.btn_export.setFixedSize(26, 26)
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.clicked.connect(self._on_export)
        cs.addWidget(self.btn_export)

        self.btn_about = QPushButton("ℹ")
        self.btn_about.setObjectName("SecondaryBtn")
        self.btn_about.setFixedSize(26, 26)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.clicked.connect(self._on_about)
        cs.addWidget(self.btn_about)

        self.size_grip = QSizeGrip(self.bottom_settings_bar)
        self.size_grip.setFixedSize(14, 14)
        cs.addWidget(self.size_grip, 0, Qt.AlignBottom)

        root.addWidget(self.bottom_settings_bar)

        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._on_add_note)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self._on_open_search_engine("text"))

        self._apply_style_and_texts()
        self.reload()

    def _apply_messenger_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(self.MESSENGER_W, self.MESSENGER_H)
            return
        avail = screen.availableGeometry()
        w = min(self.MESSENGER_W, max(self.MIN_W, avail.width() - 24))
        h = min(self.MESSENGER_H, max(self.MIN_H, avail.height() - 24))
        self.resize(w, h)
        x = avail.x() + avail.width() - w - 18
        y = avail.y() + max(12, (avail.height() - h) // 2)
        self.move(x, y)

    def _rebuild_scheme_combo(self) -> None:
        self.scheme_combo.blockSignals(True)
        self.scheme_combo.clear()
        for sc in SUPPORTED_SCHEMES:
            self.scheme_combo.addItem(f"🎨 {scheme_label(sc, self.i18n.lang)}", sc)
        idx = self.scheme_combo.findData(self.scheme)
        if idx >= 0:
            self.scheme_combo.setCurrentIndex(idx)
        self.scheme_combo.blockSignals(False)

    def _apply_style_and_texts(self) -> None:
        is_rtl = self.i18n.is_rtl
        direction = Qt.RightToLeft if is_rtl else Qt.LeftToRight
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)
        self.setLayoutDirection(direction)
        self.shell.setLayoutDirection(direction)
        self.fb_top_bar.setLayoutDirection(direction)
        self.breadcrumb_bar.setLayoutDirection(direction)
        self.action_box.setLayoutDirection(direction)
        self.filter_bar.setLayoutDirection(direction)
        self.status_bar.setLayoutDirection(direction)
        self.bottom_settings_bar.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(self.theme, rtl=is_rtl, scheme=self.scheme))

        self.setWindowTitle(__full_title__)

        self.btn_brand_home.setText("MOUSSAHAMDI")
        self.btn_brand_home.setToolTip(self.i18n.t("tip_brand_home"))
        self.drag_handle.setToolTip(self.i18n.t("tip_drag_window"))
        self.search_ed.setPlaceholderText(self.i18n.t("fb_search_ph"))
        self.btn_search_engine.setText("🔍")
        self.btn_search_engine.setToolTip(self.i18n.t("btn_search_engine"))
        self.btn_img_search.setText(self.i18n.t("btn_img_search"))
        self.btn_img_search.setToolTip(self.i18n.t("tip_img_search"))
        self.btn_close_win.setToolTip(self.i18n.t("win_close"))

        self.cover_banner.set_button_text(self.i18n.t("btn_change_cover"), is_rtl=is_rtl)

        self._rebuild_scheme_combo()
        self.lang_combo.blockSignals(True)
        l_idx = self.lang_combo.findData(self.i18n.lang)
        if l_idx >= 0:
            self.lang_combo.setCurrentIndex(l_idx)
        self.lang_combo.blockSignals(False)

        self.scheme_combo.setToolTip(self.i18n.t("tip_scheme"))
        self.lang_combo.setToolTip(self.i18n.t("tip_lang"))
        self.btn_theme.setText(self.i18n.t("btn_theme_light" if self.theme == "dark" else "btn_theme_dark"))
        self.btn_theme.setToolTip(self.i18n.t("tip_theme"))
        self.btn_export.setToolTip(self.i18n.t("tip_export"))
        self.btn_about.setToolTip(self.i18n.t("tip_about"))

        self.btn_add_section.setText(self.i18n.t("btn_new_section"))
        self.btn_add.setText(self.i18n.t("btn_add"))
        self._mode_btns["all"].setText(self.i18n.t("filter_all"))
        self._mode_btns["general"].setText(self.i18n.t("filter_general"))
        self._mode_btns["pinned"].setText(self.i18n.t("filter_pinned"))
        self.page_size_lbl.setText(self.i18n.t("page_size_lbl"))
        self.btn_prev.setText(self.i18n.t("btn_prev_page"))
        self.btn_next.setText(self.i18n.t("btn_next_page"))

    def set_language(self, lang: str) -> None:
        self.i18n = I18n(lang)
        self.service.set_setting("lang", self.i18n.lang)
        self._apply_style_and_texts()
        self.reload()

    def set_theme(self, theme: str) -> None:
        self.theme = "dark" if (theme or "").lower() == "dark" else "light"
        self.service.set_setting("theme", self.theme)
        self._apply_style_and_texts()
        self.reload()

    def set_color_scheme(self, scheme: str) -> None:
        self.scheme = normalize_scheme(scheme)
        self.service.set_setting("scheme", self.scheme)
        self._apply_style_and_texts()
        self.reload()

    def _toggle_theme(self) -> None:
        self.set_theme("light" if self.theme == "dark" else "dark")

    def _on_scheme_changed(self, idx: int) -> None:
        sc = self.scheme_combo.itemData(idx)
        if sc and sc != self.scheme:
            self.set_color_scheme(str(sc))

    def _on_lang_changed(self, idx: int) -> None:
        lc = self.lang_combo.itemData(idx)
        if lc and lc != self.i18n.lang:
            self.set_language(str(lc))

    def _on_change_cover(self) -> None:
        dlg = CoverPickerDialog(
            self.service,
            self.i18n,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        if dlg.exec() == CoverPickerDialog.Accepted and dlg.chosen_config:
            self.cover_banner.set_cover_config(dlg.chosen_config)

    def _on_search_changed(self) -> None:
        self.current_page = 1
        if self.current_note_id is None:
            self.reload()

    def _on_breadcrumb_link(self, href: str) -> None:
        if href == "home":
            self.leave_section()
        elif href.startswith("sec:"):
            try:
                sid = int(href.split(":", 1)[1])
                self.open_section(sid)
            except ValueError:
                pass

    def open_section(self, section_id: int) -> None:
        sec = self.service.get_section(section_id)
        if sec is None:
            return
        self.current_section_id = int(section_id)
        self.current_note_id = None
        self.current_page = 1
        self.reload()

    def open_note(self, note_id: int) -> None:
        note = self.service.get_note(int(note_id))
        if note is None:
            return
        if note.get("section_id") is not None:
            self.current_section_id = int(note["section_id"])
        self.current_note_id = int(note["id"])
        self.reload()

    def navigate_to_note(self, note_row: dict[str, Any]) -> None:
        nid = note_row.get("id")
        if nid is not None:
            self.open_note(int(nid))
            return
        sid = note_row.get("section_id")
        if sid is not None:
            self.open_section(int(sid))

    def leave_section(self) -> None:
        self.current_section_id = None
        self.current_note_id = None
        self.current_page = 1
        self.active_tag = ""
        self.reload()

    def _set_filter_mode(self, mode: str) -> None:
        self.filter_mode = mode
        self.current_page = 1
        for m, btn in self._mode_btns.items():
            btn.setChecked(m == mode)
        self.reload()

    def _on_tag_filter_changed(self, idx: int) -> None:
        self.active_tag = str(self.tag_combo.itemData(idx) or "")
        self.current_page = 1
        self.reload()

    def _on_page_size_changed(self, idx: int) -> None:
        val = self.page_size_combo.itemData(idx)
        if val is not None:
            self.page_size = self.service.set_page_size(int(val))
            self.current_page = 1
            self.reload()

    def _on_prev_page(self) -> None:
        if self.current_page > 1:
            self.current_page -= 1
            self.reload()

    def _on_next_page(self) -> None:
        if self.current_page < self._total_pages:
            self.current_page += 1
            self.reload()

    def _refresh_tag_combo(self) -> None:
        tags = self.service.list_all_tags(include_hidden=True)
        self.tag_combo.blockSignals(True)
        self.tag_combo.clear()
        self.tag_combo.addItem(f"🏷️ {self.i18n.t('filter_all')}", "")
        for tok in tags:
            self.tag_combo.addItem(f"🏷️ {tok}", tok)
        idx = self.tag_combo.findData(self.active_tag)
        if idx >= 0:
            self.tag_combo.setCurrentIndex(idx)
        else:
            self.active_tag = ""
            self.tag_combo.setCurrentIndex(0)
        self.tag_combo.blockSignals(False)

    def section_count(self) -> int:
        return len(self._sections_cache)

    def row_count(self) -> int:
        return len(self._rows_cache)

    def _clear_feed(self) -> None:
        while self.sticky_layout.count():
            item = self.sticky_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _update_breadcrumb_text(self, sec_id: int | None, note_row: dict[str, Any] | None = None) -> None:
        pal = COLOR_SCHEMES[self.scheme][self.theme]
        link_style = f"color: {pal.accent}; text-decoration: none; font-weight: 800;"
        cur_style = f"color: {pal.text_primary}; font-weight: 800;"
        sep = " / " if self.i18n.is_rtl else " › "
        root_lbl = escape(self.i18n.t("path_root"))

        if sec_id is None and note_row is None:
            self.breadcrumb_lbl.setText(f'<span style="{cur_style}">{root_lbl}</span>')
            return

        parts: list[str] = [f'<a href="home" style="{link_style}">{root_lbl}</a>']
        chain = self.service.get_section_breadcrumb(sec_id) if sec_id is not None else []
        for idx, x in enumerate(chain):
            label = escape(f"{x.get('icon', '💬')} {x['name']}")
            is_last = (idx == len(chain) - 1) and (note_row is None)
            if is_last:
                parts.append(f'<span style="{cur_style}">{label}</span>')
            else:
                parts.append(f'<a href="sec:{int(x["id"])}" style="{link_style}">{label}</a>')

        if note_row is not None:
            short_title = escape(f"{note_row.get('icon', '📝')} {first_n_words(str(note_row.get('body') or ''), 5)}")
            parts.append(f'<span style="{cur_style}">{short_title}</span>')

        self.breadcrumb_lbl.setText(sep.join(parts))

    def _render_forum_hierarchy(
        self,
        secs: list[dict[str, Any]],
        root_parent_id: int | None = None,
    ) -> None:
        """Render categories as enclosing ForumCategoryBox containers with their child sections nested inside."""
        sec_ids = {int(s["id"]) for s in secs}
        children_by_parent: dict[int | None, list[dict[str, Any]]] = {}
        for s in secs:
            pid = s.get("parent_id")
            if pid is not None and int(pid) not in sec_ids and pid != root_parent_id:
                pid = root_parent_id
            children_by_parent.setdefault(pid, []).append(s)

        def _add_node(node: dict[str, Any], container_layout: QVBoxLayout, parent_widget: QWidget, in_category: bool, rel_depth: int) -> None:
            nid = int(node["id"])
            kids = children_by_parent.get(nid, [])
            if not node.get("accepts_notes"):
                cbox = ForumCategoryBox(node, self.i18n, parent=parent_widget)
                cbox.open_clicked.connect(self.open_section)
                cbox.edit_desc_clicked.connect(self._on_edit_section_desc)
                for ch in kids:
                    _add_node(ch, cbox.body_layout, cbox.body_widget, in_category=True, rel_depth=0)
                if not kids:
                    cbox.body_widget.setVisible(False)
                container_layout.addWidget(cbox)
            else:
                scard = ForumSectionCard(
                    node,
                    self.i18n,
                    in_category=in_category,
                    display_depth=rel_depth,
                    parent=parent_widget,
                )
                scard.open_clicked.connect(self.open_section)
                scard.edit_desc_clicked.connect(self._on_edit_section_desc)
                container_layout.addWidget(scard)
                for ch in kids:
                    _add_node(ch, container_layout, parent_widget, in_category=in_category, rel_depth=rel_depth + 1)

        rendered: set[int] = set()
        for top_node in children_by_parent.get(root_parent_id, []):
            _add_node(top_node, self.sticky_layout, self._sticky_host, in_category=False, rel_depth=0)
            rendered.add(int(top_node["id"]))

        if not rendered and secs:
            for s in secs:
                scard = ForumSectionCard(s, self.i18n, in_category=False, parent=self._sticky_host)
                scard.open_clicked.connect(self.open_section)
                scard.edit_desc_clicked.connect(self._on_edit_section_desc)
                self.sticky_layout.addWidget(scard)

    def _render_note_detail_page(self, note: dict[str, Any]) -> None:
        """Render the dedicated full Note Detail Page: complete text, images + captions, & inline Comments."""
        is_rtl = self.i18n.is_rtl
        abs_align = (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignTop
        nid = int(note["id"])
        sid = note.get("section_id")

        card = QFrame(self._sticky_host)
        card.setObjectName("NoteDetailCard")
        card.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        v = QVBoxLayout(card)
        v.setContentsMargins(11, 9, 11, 10)
        v.setSpacing(8)

        # Header row: Back to Section + meta + Pin/Edit/Delete
        hdr = QHBoxLayout()
        hdr.setSpacing(5)
        if sid is not None:
            btn_back = QPushButton(self.i18n.t("btn_back_section"))
            btn_back.setObjectName("SecondaryBtn")
            btn_back.setCursor(Qt.PointingHandCursor)
            btn_back.clicked.connect(lambda _=False, s=int(sid): self.open_section(s))
            hdr.addWidget(btn_back)

        meta_parts = [str(note.get("icon") or "📝")]
        if note.get("is_pinned"):
            meta_parts.append("📌")
        if note.get("tags"):
            meta_parts.append(f"🏷️ {note['tags']}")
        meta_lbl = QLabel("  ".join(meta_parts))
        meta_lbl.setObjectName("StickyTagChip")
        meta_lbl.setWordWrap(True)
        hdr.addWidget(meta_lbl, 1)

        btn_pin = QPushButton("📌")
        btn_pin.setObjectName("SecondaryBtn")
        btn_pin.setFixedSize(26, 24)
        btn_pin.setToolTip(self.i18n.t("tip_pin_note"))
        btn_pin.setCursor(Qt.PointingHandCursor)
        btn_pin.clicked.connect(lambda _=False, n_id=nid: self._on_toggle_pin(n_id))
        hdr.addWidget(btn_pin)

        btn_edit = QPushButton("✏️")
        btn_edit.setObjectName("SecondaryBtn")
        btn_edit.setFixedSize(26, 24)
        btn_edit.setToolTip(self.i18n.t("btn_edit"))
        btn_edit.setCursor(Qt.PointingHandCursor)
        btn_edit.clicked.connect(lambda _=False, nr=note: self._on_edit_note(nr))
        hdr.addWidget(btn_edit)

        btn_del = QPushButton("✕")
        btn_del.setObjectName("DangerBtn")
        btn_del.setFixedSize(26, 24)
        btn_del.setToolTip(self.i18n.t("btn_delete"))
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(lambda _=False, n_id=nid: self._on_delete_note(n_id))
        hdr.addWidget(btn_del)
        v.addLayout(hdr)

        # Full note body text
        full_body_lbl = QLabel(str(note.get("body") or ""))
        full_body_lbl.setObjectName("StickyBody")
        full_body_lbl.setWordWrap(True)
        full_body_lbl.setAlignment(abs_align)
        full_body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(full_body_lbl)

        # Attached images rendered ONLY here on the Note Detail Page (with their user captions)
        imgs = list(note.get("images") or [])[:MAX_IMAGES_PER_NOTE]
        if imgs:
            for im in imgs:
                im_box = QFrame()
                im_box.setObjectName("GoogleImageTile")
                iv = QVBoxLayout(im_box)
                iv.setContentsMargins(6, 6, 6, 6)
                iv.setSpacing(4)
                pic_lbl = QLabel()
                pic_lbl.setAlignment(Qt.AlignCenter)
                im_path = Path(str(im.get("path") or ""))
                if im_path.exists() and im_path.is_file():
                    pm = QPixmap(str(im_path))
                    if not pm.isNull():
                        pic_lbl.setPixmap(pm.scaled(410, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                    else:
                        pic_lbl.setText(im_path.name)
                else:
                    pic_lbl.setText(im_path.name)
                iv.addWidget(pic_lbl)
                cap = str(im.get("caption") or im.get("descriptor_summary") or "").strip()
                if cap:
                    cap_lbl = QLabel(f"🖼️ {cap}")
                    cap_lbl.setWordWrap(True)
                    cap_lbl.setAlignment(Qt.AlignCenter)
                    cap_lbl.setStyleSheet("font-size: 11px; font-weight: 700;")
                    iv.addWidget(cap_lbl)
                v.addWidget(im_box)

        ts = str(note.get("updated_at") or "")
        wc = int(note.get("word_count") or 0)
        foot_lbl = QLabel(f"{self.i18n.t('words_counter', count=wc)}  •  {ts}" if ts else self.i18n.t("words_counter", count=wc))
        foot_lbl.setObjectName("StickyTime")
        foot_lbl.setAlignment(abs_align)
        v.addWidget(foot_lbl)
        self.sticky_layout.addWidget(card)

        # Inline Comments Section (`التعليقات`)
        comments = self.service.list_comments(nid)
        c_hdr = QLabel(self.i18n.t("note_comments_hdr", count=len(comments)))
        c_hdr.setStyleSheet("font-size: 12px; font-weight: 800; padding-top: 4px;")
        c_hdr.setAlignment(abs_align)
        self.sticky_layout.addWidget(c_hdr)

        if not comments:
            no_c = QLabel(self.i18n.t("no_replies"))
            no_c.setObjectName("StickyTime")
            no_c.setAlignment(abs_align)
            self.sticky_layout.addWidget(no_c)
        else:
            for c in comments:
                cc = QFrame(self._sticky_host)
                cc.setObjectName("CommentCard")
                cc.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
                cv = QVBoxLayout(cc)
                cv.setContentsMargins(8, 6, 8, 6)
                cv.setSpacing(3)
                ctop = QHBoxLayout()
                cmeta = QLabel(f"{c.get('icon', '💬')}  •  {c.get('created_at', '')}")
                cmeta.setObjectName("StickyTime")
                ctop.addWidget(cmeta, 1)
                b_cdel = QPushButton("✕")
                b_cdel.setObjectName("DangerBtn")
                b_cdel.setFixedSize(22, 20)
                b_cdel.setCursor(Qt.PointingHandCursor)
                b_cdel.clicked.connect(lambda _=False, cid=int(c["id"]): self._on_delete_inline_comment(cid))
                ctop.addWidget(b_cdel)
                cv.addLayout(ctop)
                cbody = QLabel(str(c.get("body") or ""))
                cbody.setWordWrap(True)
                cbody.setAlignment(abs_align)
                cbody.setTextInteractionFlags(Qt.TextSelectableByMouse)
                cv.addWidget(cbody)
                self.sticky_layout.addWidget(cc)

        # Inline Add Comment Composer
        comp = QFrame(self._sticky_host)
        comp.setObjectName("FilterBar")
        comp.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        cpl = QVBoxLayout(comp)
        cpl.setContentsMargins(8, 7, 8, 7)
        cpl.setSpacing(5)

        c_row = QHBoxLayout()
        c_row.setSpacing(5)
        self._inline_c_icon = QComboBox()
        self._inline_c_icon.setFixedHeight(26)
        self._inline_c_icon.setFixedWidth(60)
        for ic in AVAILABLE_ICONS:
            self._inline_c_icon.addItem(ic, ic)
        c_row.addWidget(self._inline_c_icon)

        self._inline_c_ed = QTextEdit()
        self._inline_c_ed.setFixedHeight(58)
        self._inline_c_ed.setAcceptRichText(False)
        self._inline_c_ed.setPlaceholderText(self.i18n.t("replies_ph"))
        c_row.addWidget(self._inline_c_ed, 1)
        cpl.addLayout(c_row)

        btn_send_c = QPushButton(self.i18n.t("btn_add_reply"))
        btn_send_c.setCursor(Qt.PointingHandCursor)
        btn_send_c.clicked.connect(lambda _=False, n_id=nid: self._on_add_inline_comment(n_id))
        cpl.addWidget(btn_send_c, 0, Qt.AlignRight if not is_rtl else Qt.AlignLeft)
        self.sticky_layout.addWidget(comp)

    def _on_add_inline_comment(self, note_id: int) -> None:
        txt = self._inline_c_ed.toPlainText().strip()
        if not txt:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_empty_reply"))
            return
        icon = str(self._inline_c_icon.currentData() or "💬")
        self.service.add_comment(note_id, txt, icon=icon)
        self.reload()

    def _on_delete_inline_comment(self, comment_id: int) -> None:
        self.service.delete_comment(comment_id)
        self.reload()

    def reload(self) -> None:
        self._clear_feed()

        # Mode A: Dedicated Note Detail Page
        if self.current_note_id is not None:
            note = self.service.get_note(self.current_note_id)
            if note is None:
                self.current_note_id = None
                self.reload()
                return
            self.filter_bar.setVisible(False)
            self.empty_lbl.setVisible(False)
            self._sections_cache = []
            self._rows_cache = [note]
            self._update_breadcrumb_text(note.get("section_id"), note_row=note)
            self._render_note_detail_page(note)
            self.sticky_layout.addStretch(1)
            st = self.service.comprehensive_stats(include_hidden=True, page_size=self.page_size)
            self.status_lbl.setText(self.i18n.t("stats_summary", **st))
            return

        self._update_breadcrumb_text(self.current_section_id, note_row=None)

        # Mode B: Forum Home View
        if self.current_section_id is None:
            self.filter_bar.setVisible(False)
            self._rows_cache = []

            secs = self.service.list_sections(q=self.search_ed.text(), include_hidden_notes=True)
            self._sections_cache = secs
            self.empty_lbl.setText(self.i18n.t("empty_sections"))
            self.empty_lbl.setVisible(len(secs) == 0)

            self._render_forum_hierarchy(secs, root_parent_id=None)
            self.sticky_layout.addStretch(1)
        else:
            sec = self.service.get_section(self.current_section_id)
            if sec is None:
                self.current_section_id = None
                self.reload()
                return

            all_secs = self.service.list_sections(q="", include_hidden_notes=True)
            by_parent: dict[int | None, list[dict[str, Any]]] = {}
            for item in all_secs:
                by_parent.setdefault(item.get("parent_id"), []).append(item)

            # Mode C1: Category View (shows nested child sections)
            if not sec.get("accepts_notes"):
                self.filter_bar.setVisible(False)
                self._rows_cache = []
                sub_secs: list[dict[str, Any]] = []

                def _walk_children(pid: int) -> None:
                    for ch in by_parent.get(pid, []):
                        sub_secs.append(ch)
                        _walk_children(int(ch["id"]))

                _walk_children(int(sec["id"]))
                q_l = self.search_ed.text().strip().lower()
                if q_l:
                    sub_secs = [
                        x for x in sub_secs
                        if q_l in x["name"].lower() or q_l in (x.get("description") or "").lower()
                    ]
                self._sections_cache = sub_secs
                self.empty_lbl.setText(self.i18n.t("empty_sections"))
                self.empty_lbl.setVisible(len(sub_secs) == 0)
                self._render_forum_hierarchy(sub_secs, root_parent_id=int(sec["id"]))
                self.sticky_layout.addStretch(1)
            else:
                # Mode C2: Section Topic List View (sub-sections + 25-word note rows, NO images rendered!)
                direct_subs = by_parent.get(int(sec["id"]), [])
                self._sections_cache = direct_subs
                self.filter_bar.setVisible(True)
                self._refresh_tag_combo()

                if direct_subs:
                    for sub_s in direct_subs:
                        scard = ForumSectionCard(sub_s, self.i18n, in_category=True, display_depth=0, parent=self._sticky_host)
                        scard.open_clicked.connect(self.open_section)
                        scard.edit_desc_clicked.connect(self._on_edit_section_desc)
                        self.sticky_layout.addWidget(scard)

                filtered = self.service.list_notes(
                    q=self.search_ed.text(),
                    filter_mode=self.filter_mode,
                    tag_filter=self.active_tag,
                    section_id=self.current_section_id,
                    include_hidden=True,
                )
                pg = self.service.paginate_notes(filtered, page=self.current_page, page_size=self.page_size)
                self.current_page = int(pg["page"])
                self._total_pages = int(pg["total_pages"])
                page_rows = pg["items"]
                self._rows_cache = page_rows

                self.page_lbl.setText(self.i18n.t("page_lbl", page=self.current_page, pages=self._total_pages))
                self.btn_prev.setEnabled(self.current_page > 1)
                self.btn_next.setEnabled(self.current_page < self._total_pages)

                self.empty_lbl.setText(self.i18n.t("empty_notes"))
                self.empty_lbl.setVisible(len(page_rows) == 0 and len(direct_subs) == 0)

                for r in page_rows:
                    card = StickyNoteCard(r, self.i18n, parent=self._sticky_host)
                    card.open_clicked.connect(self.open_note)
                    card.pin_clicked.connect(self._on_toggle_pin)
                    card.edit_clicked.connect(self._on_edit_note)
                    card.delete_clicked.connect(self._on_delete_note)
                    card.replies_clicked.connect(self._on_open_replies)
                    self.sticky_layout.addWidget(card)
                self.sticky_layout.addStretch(1)

        st = self.service.comprehensive_stats(include_hidden=True, page_size=self.page_size)
        self.status_lbl.setText(self.i18n.t("stats_summary", **st))

    def _on_open_search_engine(self, initial_mode: str = "text") -> None:
        dlg = SearchEngineDialog(
            self.service,
            i18n=self.i18n,
            include_hidden=True,
            theme=self.theme,
            scheme=self.scheme,
            initial_mode=initial_mode,
            initial_query=self.search_ed.text(),
            parent=self,
        )
        dlg.note_selected.connect(self.navigate_to_note)
        dlg.exec()

    def _on_edit_section_desc(self, section_id: int) -> None:
        sec = self.service.get_section(section_id)
        if sec is None:
            return
        dlg = DescriptionEditorDialog(
            self.i18n,
            title_text=str(sec["name"]),
            current_description=str(sec.get("description") or ""),
            current_icon=str(sec.get("icon") or "💬"),
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        if dlg.exec() == DescriptionEditorDialog.Accepted:
            self.service.update_section_description(int(section_id), dlg.get_description(), icon=dlg.get_icon())
            self.reload()

    def _on_add_section(self) -> None:
        all_secs = self.service.list_sections(include_hidden_notes=True)
        dlg = SectionEditorDialog(
            self.i18n,
            sections=all_secs,
            default_parent_id=self.current_section_id,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        if dlg.exec() == SectionEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                self.service.create_section(
                    name=p["name"],
                    description=p["description"],
                    parent_id=p["parent_id"],
                    accepts_notes=p["accepts_notes"],
                    icon=p["icon"],
                )
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_add_note(self) -> None:
        accepting = self.service.list_note_accepting_sections()
        if not accepting:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_sec_required"))
            return
        accepting_ids = {int(x["id"]) for x in accepting}
        default_sid = (
            self.current_section_id
            if (self.current_section_id is not None and int(self.current_section_id) in accepting_ids)
            else accepting[0]["id"]
        )
        dlg = NoteEditorDialog(
            self.i18n,
            theme=self.theme,
            scheme=self.scheme,
            existing=None,
            sections=accepting,
            default_section_id=default_sid,
            parent=self,
        )
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                self.service.create_note(
                    body=p["body"],
                    tags=p["tags"],
                    is_pinned=p["is_pinned"],
                    is_hidden=False,
                    section_id=p["section_id"],
                    icon=p["icon"],
                    image_paths=p["image_paths"],
                )
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_edit_note(self, row: dict[str, Any]) -> None:
        accepting = self.service.list_note_accepting_sections()
        dlg = NoteEditorDialog(
            self.i18n,
            theme=self.theme,
            scheme=self.scheme,
            existing=row,
            sections=accepting,
            default_section_id=row.get("section_id"),
            parent=self,
        )
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                self.service.update_note(
                    int(row["id"]),
                    body=p["body"],
                    tags=p["tags"],
                    is_pinned=p["is_pinned"],
                    is_hidden=False,
                    section_id=p["section_id"],
                    icon=p["icon"],
                    image_paths=p["image_paths"],
                )
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_open_replies(self, row: dict[str, Any]) -> None:
        dlg = NoteRepliesDialog(
            self.service,
            note_row=row,
            i18n=self.i18n,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        dlg.exec()
        self.reload()

    def _on_toggle_pin(self, note_id: int) -> None:
        self.service.toggle_pin(note_id)
        self.reload()

    def _on_delete_note(self, note_id: int) -> None:
        ans = QMessageBox.question(
            self,
            self.i18n.t("confirm_delete_title"),
            self.i18n.t("confirm_delete_msg"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self.service.delete_note(note_id)
            if self.current_note_id == int(note_id):
                self.current_note_id = None
            self.reload()

    def _on_about(self) -> None:
        dlg = AboutDialog(
            self.i18n,
            db_path=self.service.db.db_path,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        dlg.exec()

    def _on_export(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("btn_export"),
            "notes_export.json",
            "JSON (*.json);;CSV (*.csv)",
        )
        if not path_str:
            return
        res = self.service.export_with_images(path_str, include_hidden=True)
        QMessageBox.information(
            self,
            self.i18n.t("app_title"),
            self.i18n.t("export_done", count=res["notes_count"], images=res["images_count"]),
        )
