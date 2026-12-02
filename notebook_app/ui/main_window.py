"""
Standalone Smart Notebook — Classic Messenger-Sized Main Window (`ui/main_window.py`)
Exact design & specifications extracted from AgriPlatform Notebook:
  - Classic Messenger dimensions (`340 × 620 px`, slim vertical companion window, resizable via QSizeGrip).
  - Docked cleanly at the reading-start edge of the desktop (Right in Arabic RTL) with Always-on-Top (`📌`) toggle.
  - Sticky Notes visual feed: direct text ONLY (no title! 2..250 words), full word-wrap, ZERO horizontal scrollbars.
  - Optional tags (empty = General Note), Pinned-first ordering, Hidden notes toggle (`👁️`).
  - All 6 Color Schemes × Light/Dark (12 WCAG-verified palettes) + 6 Languages (`ar`, `en`, `fr`, `es`, `de`, `it`) + `0px` corners.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __full_title__
from notebook_app.core.database import get_asset_path
from notebook_app.core.i18n import LANG_DISPLAY, SUPPORTED_LANGS, I18n
from notebook_app.core.theme import SUPPORTED_SCHEMES, build_qss, normalize_scheme, scheme_label
from notebook_app.services.note_service import NoteService
from notebook_app.ui.about_dialog import AboutDialog
from notebook_app.ui.note_dialog import NoteEditorDialog
from notebook_app.ui.title_bar import MessengerTitleBar


class StickyNoteCard(QFrame):
    """Sharp-cornered Sticky Note card with full word-wrapping, inline pin/edit/delete & double-click edit."""

    pin_clicked = Signal(int)
    edit_clicked = Signal(dict)
    delete_clicked = Signal(int)

    def __init__(self, row: dict[str, Any], i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self._row = row
        self.setObjectName("StickyNoteCard")
        self.setProperty("pinned", "true" if row.get("is_pinned") else "false")
        self.setProperty("hidden_note", "true" if row.get("is_hidden") else "false")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        is_rtl = i18n.is_rtl
        self.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
        abs_align = (Qt.AlignRight | Qt.AlignAbsolute if is_rtl else Qt.AlignLeft | Qt.AlignAbsolute) | Qt.AlignTop

        v = QVBoxLayout(self)
        v.setContentsMargins(9, 7, 9, 7)
        v.setSpacing(5)

        # Header Row: Metadata chip + Pin / Edit / Delete
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)

        meta_parts: list[str] = []
        if row.get("is_pinned"):
            meta_parts.append("📌")
        if row.get("is_hidden"):
            meta_parts.append("👁️")
        tags_raw = str(row.get("tags") or "").strip()
        if tags_raw:
            meta_parts.append(f"🏷️ {tags_raw}")
        elif row.get("is_general"):
            meta_parts.append(f"[{i18n.t('general_badge')}]")

        meta_lbl = QLabel("  ".join(meta_parts) if meta_parts else f"#{row.get('id', '')}")
        meta_lbl.setObjectName("StickyTagChip")
        meta_lbl.setWordWrap(True)
        meta_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        top.addWidget(meta_lbl, 1)

        btn_pin = QPushButton("📌")
        btn_pin.setObjectName("SecondaryBtn")
        btn_pin.setFixedSize(24, 22)
        btn_pin.setToolTip(i18n.t("tip_pin_note"))
        btn_pin.setCursor(Qt.PointingHandCursor)
        btn_pin.clicked.connect(lambda: self.pin_clicked.emit(int(self._row["id"])))
        top.addWidget(btn_pin)

        btn_edit = QPushButton("✏️")
        btn_edit.setObjectName("SecondaryBtn")
        btn_edit.setFixedSize(24, 22)
        btn_edit.setToolTip(i18n.t("btn_edit"))
        btn_edit.setCursor(Qt.PointingHandCursor)
        btn_edit.clicked.connect(lambda: self.edit_clicked.emit(self._row))
        top.addWidget(btn_edit)

        btn_del = QPushButton("✕")
        btn_del.setObjectName("DangerBtn")
        btn_del.setFixedSize(24, 22)
        btn_del.setToolTip(i18n.t("btn_delete"))
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(lambda: self.delete_clicked.emit(int(self._row["id"])))
        top.addWidget(btn_del)
        v.addLayout(top)

        # Direct Note Body — Full Word-Wrapping!
        body_lbl = QLabel(str(row.get("body") or ""))
        body_lbl.setObjectName("StickyBody")
        body_lbl.setWordWrap(True)
        body_lbl.setAlignment(abs_align)
        body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        v.addWidget(body_lbl)

        # Compact Timestamp + Word Count Footer
        ts = str(row.get("updated_at") or "")
        wc = int(row.get("word_count") or 0)
        foot_lbl = QLabel(f"{i18n.t('words_counter', count=wc)}  •  {ts}" if ts else i18n.t("words_counter", count=wc))
        foot_lbl.setObjectName("StickyTime")
        foot_lbl.setAlignment(abs_align)
        v.addWidget(foot_lbl)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.edit_clicked.emit(self._row)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class NotebookMessengerWindow(QMainWindow):
    """
    Standalone Smart Notebook — Classic Messenger Companion Window (`340 × 620 px`).
    """

    MESSENGER_W = 360
    MESSENGER_H = 620
    MIN_W = 310
    MIN_H = 460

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

        self.filter_mode: str = "all"     # all | general | pinned
        self.active_tag: str = ""
        self.show_hidden: bool = False
        self._rows_cache: list[dict[str, Any]] = []

        flags = Qt.Window | Qt.FramelessWindowHint
        if self.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self._apply_classic_messenger_geometry()

        # Root Framed Shell
        self.shell = QFrame()
        self.shell.setObjectName("MessengerWindowShell")
        self.setCentralWidget(self.shell)

        root = QVBoxLayout(self.shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Classic Colored Messenger Header Bar (Title + Pin On-Top + Min/Max/Close)
        self.title_bar = MessengerTitleBar(self, show_max_min=True, show_ontop=True, parent=self.shell)
        self.title_bar.set_ontop_checked(self.always_on_top)
        self.title_bar.ontop_toggled.connect(self._set_always_on_top)
        root.addWidget(self.title_bar)

        # 2. Compact Messenger Control Strip (Color Scheme + Language + Theme + Export)
        self.ctrl_strip = QFrame()
        self.ctrl_strip.setObjectName("ControlStrip")
        cs = QHBoxLayout(self.ctrl_strip)
        cs.setContentsMargins(8, 5, 8, 5)
        cs.setSpacing(4)

        self.scheme_combo = QComboBox()
        self.scheme_combo.setFixedHeight(26)
        self.scheme_combo.setMinimumWidth(86)
        self.scheme_combo.currentIndexChanged.connect(self._on_scheme_changed)
        cs.addWidget(self.scheme_combo, 1)

        self.lang_combo = QComboBox()
        self.lang_combo.setFixedHeight(26)
        self.lang_combo.setMinimumWidth(80)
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

        root.addWidget(self.ctrl_strip)

        # 3. Search + "+ New Note" Primary Action Bar
        action_box = QWidget()
        ab = QVBoxLayout(action_box)
        ab.setContentsMargins(8, 7, 8, 6)
        ab.setSpacing(6)

        search_row = QHBoxLayout()
        search_row.setSpacing(5)
        self.search_ed = QLineEdit()
        self.search_ed.setFixedHeight(28)
        self.search_ed.textChanged.connect(self.reload)
        search_row.addWidget(self.search_ed, 1)

        self.btn_add = QPushButton("")
        self.btn_add.setFixedHeight(28)
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.clicked.connect(self._on_add_note)
        search_row.addWidget(self.btn_add)
        ab.addLayout(search_row)
        root.addWidget(action_box)

        # 4. Compact Filter Bar (All | General | Pinned | Hidden + Dynamic Tag Picker)
        self.filter_bar = QFrame()
        self.filter_bar.setObjectName("FilterBar")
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

        self.btn_hidden = QPushButton("")
        self.btn_hidden.setObjectName("ToggleChip")
        self.btn_hidden.setCheckable(True)
        self.btn_hidden.setChecked(False)
        self.btn_hidden.setCursor(Qt.PointingHandCursor)
        self.btn_hidden.clicked.connect(self._on_toggle_hidden)
        chips_row.addWidget(self.btn_hidden)
        chips_row.addStretch(1)
        fb.addLayout(chips_row)

        self.tag_combo = QComboBox()
        self.tag_combo.setFixedHeight(25)
        self.tag_combo.currentIndexChanged.connect(self._on_tag_filter_changed)
        fb.addWidget(self.tag_combo)

        root.addWidget(self.filter_bar)

        # 5. Sticky Notes Vertical Feed (ZERO Horizontal Scrollbar, Full Word-Wrap!)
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

        # 6. Classic Compact Status Bar + Corner Resize Grip
        self.status_bar = QFrame()
        self.status_bar.setObjectName("StatusBar")
        self.status_bar.setFixedHeight(26)
        sb = QHBoxLayout(self.status_bar)
        sb.setContentsMargins(10, 0, 4, 0)
        sb.setSpacing(6)
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("StatusText")
        sb.addWidget(self.status_lbl, 1)
        self.size_grip = QSizeGrip(self.status_bar)
        self.size_grip.setFixedSize(14, 14)
        sb.addWidget(self.size_grip, 0, Qt.AlignBottom)
        root.addWidget(self.status_bar)

        # Keyboard Shortcuts
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._on_add_note)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search_ed.setFocus)

        self._apply_style_and_texts()
        self.reload()

    def _apply_classic_messenger_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(self.MESSENGER_W, self.MESSENGER_H)
            return
        avail = screen.availableGeometry()
        w = min(self.MESSENGER_W, max(self.MIN_W, avail.width() - 40))
        h = min(self.MESSENGER_H, max(self.MIN_H, avail.height() - 60))
        self.resize(w, h)
        # Dock cleanly on the right edge (classic Messenger companion placement!)
        x = avail.x() + avail.width() - w - 18
        y = avail.y() + max(24, (avail.height() - h) // 2)
        self.move(x, y)

    # ------------------------------------------------------------------
    # Theme, Color Scheme, Language & Always-on-Top
    # ------------------------------------------------------------------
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
        self.ctrl_strip.setLayoutDirection(direction)
        self.filter_bar.setLayoutDirection(direction)
        self.status_bar.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(self.theme, rtl=is_rtl, scheme=self.scheme))

        self.setWindowTitle(__full_title__)
        self.title_bar.set_title(self.i18n.t("app_title"), badge=self.i18n.t("app_badge"))
        self.title_bar.apply_direction(
            is_rtl,
            min_tip=self.i18n.t("win_min"),
            max_tip=self.i18n.t("win_max"),
            close_tip=self.i18n.t("win_close"),
            ontop_tip=self.i18n.t("tip_ontop"),
        )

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

        self.search_ed.setPlaceholderText(self.i18n.t("search_ph"))
        self.btn_add.setText(self.i18n.t("btn_add"))
        self._mode_btns["all"].setText(self.i18n.t("filter_all"))
        self._mode_btns["general"].setText(self.i18n.t("filter_general"))
        self._mode_btns["pinned"].setText(self.i18n.t("filter_pinned"))
        self.btn_hidden.setText(self.i18n.t("btn_show_hidden"))
        self.empty_lbl.setText(self.i18n.t("empty_notes"))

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

    def _set_always_on_top(self, on_top: bool) -> None:
        self.always_on_top = bool(on_top)
        self.service.set_setting("always_on_top", "true" if self.always_on_top else "false")
        was_vis = self.isVisible()
        geo = self.geometry()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.always_on_top)
        if was_vis:
            self.setGeometry(geo)
            self.show()

    # ------------------------------------------------------------------
    # Filters, Rendering & CRUD Actions
    # ------------------------------------------------------------------
    def _set_filter_mode(self, mode: str) -> None:
        self.filter_mode = mode
        for m, btn in self._mode_btns.items():
            btn.setChecked(m == mode)
        self.reload()

    def _on_toggle_hidden(self) -> None:
        self.show_hidden = self.btn_hidden.isChecked()
        self.reload()

    def _on_tag_filter_changed(self, idx: int) -> None:
        self.active_tag = str(self.tag_combo.itemData(idx) or "")
        self.reload()

    def _refresh_tag_combo(self) -> None:
        tags = self.service.list_all_tags(include_hidden=self.show_hidden)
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

    def row_count(self) -> int:
        return len(self._rows_cache)

    def reload(self) -> None:
        self._refresh_tag_combo()
        rows = self.service.list_notes(
            q=self.search_ed.text(),
            filter_mode=self.filter_mode,
            tag_filter=self.active_tag,
            include_hidden=self.show_hidden,
        )
        self._rows_cache = rows

        while self.sticky_layout.count():
            item = self.sticky_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.empty_lbl.setVisible(len(rows) == 0)
        for r in rows:
            card = StickyNoteCard(r, self.i18n, parent=self._sticky_host)
            card.pin_clicked.connect(self._on_toggle_pin)
            card.edit_clicked.connect(self._on_edit_note)
            card.delete_clicked.connect(self._on_delete_note)
            self.sticky_layout.addWidget(card)
        self.sticky_layout.addStretch(1)

        st = self.service.stats(include_hidden=self.show_hidden)
        s_notes = self.i18n.t("status_notes", shown=len(rows), total=st["total"])
        s_pin = self.i18n.t("status_pinned", count=st["pinned"])
        self.status_lbl.setText(f"{s_notes}  •  {s_pin}")

    def _on_add_note(self) -> None:
        dlg = NoteEditorDialog(self.i18n, theme=self.theme, scheme=self.scheme, existing=None, parent=self)
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                self.service.create_note(
                    body=p["body"],
                    tags=p["tags"],
                    is_pinned=p["is_pinned"],
                    is_hidden=p["is_hidden"],
                )
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_edit_note(self, row: dict[str, Any]) -> None:
        dlg = NoteEditorDialog(self.i18n, theme=self.theme, scheme=self.scheme, existing=row, parent=self)
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                self.service.update_note(
                    int(row["id"]),
                    body=p["body"],
                    tags=p["tags"],
                    is_pinned=p["is_pinned"],
                    is_hidden=p["is_hidden"],
                )
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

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
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("btn_export"),
            "notes_export.csv",
            "CSV (*.csv);;JSON (*.json)",
        )
        if not path_str:
            return
        out_path = Path(path_str)
        if out_path.suffix.lower() == ".json" or "JSON" in selected_filter:
            data = self.service.export_json(include_hidden=self.show_hidden)
        else:
            data = self.service.export_csv(include_hidden=self.show_hidden)
        out_path.write_text(data, encoding="utf-8")
        cnt = len(self.service.list_notes(include_hidden=self.show_hidden))
        QMessageBox.information(self, self.i18n.t("app_title"), self.i18n.t("export_done", count=cnt))
