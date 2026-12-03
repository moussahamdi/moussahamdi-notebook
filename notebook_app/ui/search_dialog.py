"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Search Engine Window (`ui/search_dialog.py`)
Supports:
  - Mode 1 (Text Search): Classic newest-to-oldest list of matching notes; clicking opens the Note page.
  - Mode 2 (Image Search): 2-per-row Google-Images style thumbnail grid with the user's 5-word image
    description directly underneath each thumbnail, plus inline preview & direct navigation to the note.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.note_service import NoteService, first_n_words
from notebook_app.ui.title_bar import MessengerTitleBar


class GoogleImageTile(QFrame):
    """Visual thumbnail tile (2 per row) displaying the image and 5-word user caption directly underneath."""

    selected = Signal(dict)
    activated = Signal(dict)

    def __init__(self, image_row: dict[str, Any], i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self.image_row = image_row
        self.setObjectName("GoogleImageTile")
        self.setProperty("selected", "false")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        is_rtl = i18n.is_rtl
        self.setLayoutDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)

        v = QVBoxLayout(self)
        v.setContentsMargins(5, 5, 5, 6)
        v.setSpacing(4)

        thumb = QLabel()
        thumb.setFixedHeight(124)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet("background-color: rgba(128,128,128,0.10);")
        p = Path(str(image_row.get("path") or ""))
        if p.exists() and p.is_file():
            pm = QPixmap(str(p))
            if not pm.isNull():
                scaled = pm.scaled(192, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                thumb.setPixmap(scaled)
            else:
                thumb.setText("🖼️")
        else:
            thumb.setText("🖼️")
        v.addWidget(thumb)

        # Strictly show up to 5 words of the user-written image description underneath the thumbnail
        raw_desc = (
            str(image_row.get("short_caption") or "").strip()
            or str(image_row.get("caption") or "").strip()
            or str(image_row.get("descriptor_summary") or "").strip()
            or str(image_row.get("filename") or "")
        )
        five_words = first_n_words(raw_desc, 5)
        self.caption_lbl = QLabel(five_words)
        self.caption_lbl.setWordWrap(True)
        self.caption_lbl.setAlignment(Qt.AlignCenter)
        self.caption_lbl.setStyleSheet("font-size: 11px; font-weight: 800; padding: 2px 2px;")
        v.addWidget(self.caption_lbl)

    def set_selected(self, flag: bool) -> None:
        self.setProperty("selected", "true" if flag else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.selected.emit(self.image_row)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.activated.emit(self.image_row)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class SearchEngineDialog(QDialog):
    """Search window: Classic Newest-to-Oldest Text Search & 2-per-row Image Grid Search."""

    note_selected = Signal(dict)

    def __init__(
        self,
        service: NoteService,
        i18n: I18n,
        include_hidden: bool = True,
        theme: str = "light",
        scheme: str = "emerald",
        initial_mode: str = "text",
        initial_query: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self.include_hidden = bool(include_hidden)
        self.search_mode: str = "images" if initial_mode == "images" else "text"
        self._results_cache: list[dict[str, Any]] = []
        self._tiles: list[GoogleImageTile] = []
        self._selected_image: dict[str, Any] | None = None

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(470, 650)
        self.setMinimumSize(360, 480)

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
        tb.set_title(i18n.t("search_dlg_title"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(7)

        # Search input row
        q_row = QHBoxLayout()
        q_row.setSpacing(5)
        self.query_ed = QLineEdit()
        self.query_ed.setFixedHeight(30)
        self.query_ed.setPlaceholderText(i18n.t("search_engine_ph"))
        if initial_query:
            self.query_ed.setText(initial_query)
        self.query_ed.textChanged.connect(self.run_search)
        q_row.addWidget(self.query_ed, 1)

        self.btn_search = QPushButton(i18n.t("btn_do_search"))
        self.btn_search.setFixedHeight(30)
        self.btn_search.setCursor(Qt.PointingHandCursor)
        self.btn_search.clicked.connect(self.run_search)
        q_row.addWidget(self.btn_search)
        lay.addLayout(q_row)

        # Mode switcher: Text Search vs Image Search (2 per row)
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(5)
        self.btn_tab_text = QPushButton(i18n.t("tab_search_text"))
        self.btn_tab_text.setObjectName("ToggleChip")
        self.btn_tab_text.setCheckable(True)
        self.btn_tab_text.setChecked(self.search_mode == "text")
        self.btn_tab_text.setCursor(Qt.PointingHandCursor)
        self.btn_tab_text.clicked.connect(lambda: self.set_mode("text"))
        tabs_row.addWidget(self.btn_tab_text)

        self.btn_tab_images = QPushButton(i18n.t("tab_search_images"))
        self.btn_tab_images.setObjectName("ToggleChip")
        self.btn_tab_images.setCheckable(True)
        self.btn_tab_images.setChecked(self.search_mode == "images")
        self.btn_tab_images.setCursor(Qt.PointingHandCursor)
        self.btn_tab_images.clicked.connect(lambda: self.set_mode("images"))
        tabs_row.addWidget(self.btn_tab_images)
        tabs_row.addStretch(1)
        lay.addLayout(tabs_row)

        self.count_lbl = QLabel("")
        self.count_lbl.setObjectName("StatusText")
        lay.addWidget(self.count_lbl)

        # Inline preview card shown when clicking any image tile
        self.preview_box = QFrame()
        self.preview_box.setObjectName("GoogleImagePreview")
        self.preview_box.setVisible(False)
        pl = QHBoxLayout(self.preview_box)
        pl.setContentsMargins(8, 8, 8, 8)
        pl.setSpacing(8)

        self.preview_img = QLabel()
        self.preview_img.setFixedSize(136, 102)
        self.preview_img.setAlignment(Qt.AlignCenter)
        self.preview_img.setFrameShape(QFrame.Box)
        pl.addWidget(self.preview_img)

        pinfo = QVBoxLayout()
        pinfo.setSpacing(4)
        self.preview_meta = QLabel("")
        self.preview_meta.setWordWrap(True)
        self.preview_meta.setStyleSheet("font-size: 11px; font-weight: 800;")
        pinfo.addWidget(self.preview_meta)

        self.preview_excerpt = QLabel("")
        self.preview_excerpt.setWordWrap(True)
        self.preview_excerpt.setStyleSheet("font-size: 11px;")
        pinfo.addWidget(self.preview_excerpt)

        pbtns = QHBoxLayout()
        pbtns.setSpacing(5)
        self.btn_preview_open = QPushButton(i18n.t("btn_open_note"))
        self.btn_preview_open.setCursor(Qt.PointingHandCursor)
        self.btn_preview_open.clicked.connect(self._open_selected_preview)
        pbtns.addWidget(self.btn_preview_open)

        btn_hide_prev = QPushButton("✕")
        btn_hide_prev.setObjectName("SecondaryBtn")
        btn_hide_prev.setFixedWidth(28)
        btn_hide_prev.setCursor(Qt.PointingHandCursor)
        btn_hide_prev.clicked.connect(lambda: self.preview_box.setVisible(False))
        pbtns.addWidget(btn_hide_prev)
        pbtns.addStretch(1)
        pinfo.addLayout(pbtns)
        pl.addLayout(pinfo, 1)
        lay.addWidget(self.preview_box)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._host = QWidget()
        self._v = QVBoxLayout(self._host)
        self._v.setContentsMargins(2, 2, 2, 2)
        self._v.setSpacing(7)
        self.scroll.setWidget(self._host)
        lay.addWidget(self.scroll, 1)

        btn_close = QPushButton(i18n.t("btn_close"))
        btn_close.setObjectName("SecondaryBtn")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, 0, Qt.AlignRight)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self.run_search()
        self.query_ed.setFocus()

    def set_mode(self, mode: str) -> None:
        self.search_mode = "images" if mode == "images" else "text"
        self.btn_tab_text.setChecked(self.search_mode == "text")
        self.btn_tab_images.setChecked(self.search_mode == "images")
        self.preview_box.setVisible(False)
        self.run_search()

    def result_count(self) -> int:
        return len(self._results_cache)

    def _clear_results(self) -> None:
        self._tiles = []
        self._selected_image = None
        while self._v.count():
            item = self._v.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _choose_note(self, note_row: dict[str, Any]) -> None:
        self.note_selected.emit(note_row)
        self.accept()

    def _open_selected_preview(self) -> None:
        if self._selected_image and self._selected_image.get("note"):
            self._choose_note(self._selected_image["note"])

    def _on_tile_selected(self, im: dict[str, Any]) -> None:
        self._selected_image = im
        for tile in self._tiles:
            tile.set_selected(tile.image_row is im)

        p = Path(str(im.get("path") or ""))
        if p.exists() and p.is_file():
            pm = QPixmap(str(p))
            if not pm.isNull():
                self.preview_img.setPixmap(pm.scaled(132, 98, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.preview_img.setText("🖼️")
        else:
            self.preview_img.setText("🖼️")

        desc_txt = im.get("caption") or im.get("descriptor_summary") or im.get("filename", "")
        note = im.get("note") or {}
        sec_name = str(note.get("section_name") or "")
        self.preview_meta.setText(f"📁 {sec_name}  •  🖼️ {desc_txt}" if sec_name else f"🖼️ {desc_txt}")
        self.preview_excerpt.setText(f"📝 {im.get('note_excerpt') or first_n_words(str(note.get('body') or ''), 14)}")
        self.preview_box.setVisible(True)

    def run_search(self) -> None:
        self._clear_results()
        self.preview_box.setVisible(False)
        q = self.query_ed.text()
        if self.search_mode == "text":
            # Classic newest-to-oldest note cards
            rows = self.service.search_engine_text(q, include_hidden=self.include_hidden)
            self._results_cache = rows
            self.count_lbl.setText(self.i18n.t("search_results_count", count=len(rows)))
            if not rows:
                lbl = QLabel(self.i18n.t("search_no_results"))
                lbl.setWordWrap(True)
                self._v.addWidget(lbl)
            else:
                for r in rows:
                    card = QFrame()
                    card.setObjectName("StickyNoteCard")
                    cl = QVBoxLayout(card)
                    cl.setContentsMargins(8, 6, 8, 6)
                    cl.setSpacing(4)

                    top = QHBoxLayout()
                    sec_lbl = QLabel(f"{r.get('icon', '📝')}  📁 {r.get('section_name', '')}  •  {r.get('updated_at', '')}")
                    sec_lbl.setObjectName("StickyTagChip")
                    sec_lbl.setWordWrap(True)
                    top.addWidget(sec_lbl, 1)

                    btn_go = QPushButton(self.i18n.t("btn_open_note"))
                    btn_go.setCursor(Qt.PointingHandCursor)
                    btn_go.clicked.connect(lambda _=False, nr=r: self._choose_note(nr))
                    top.addWidget(btn_go)
                    cl.addLayout(top)

                    body_lbl = QLabel(str(r.get("plain_body") or r.get("body") or ""))
                    body_lbl.setWordWrap(True)
                    cl.addWidget(body_lbl)
                    self._v.addWidget(card)
        else:
            # 2-per-row Google-Images style thumbnail grid with 5-word caption under each image
            imgs = self.service.search_engine_images(q, include_hidden=self.include_hidden)
            self._results_cache = imgs
            self.count_lbl.setText(f"{self.i18n.t('search_results_count', count=len(imgs))}  •  {self.i18n.t('img_grid_hint')}")
            if not imgs:
                lbl = QLabel(self.i18n.t("search_no_results"))
                lbl.setWordWrap(True)
                self._v.addWidget(lbl)
            else:
                grid_wrap = QWidget()
                grid = QGridLayout(grid_wrap)
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setHorizontalSpacing(7)
                grid.setVerticalSpacing(7)
                cols = 2
                for idx, im in enumerate(imgs):
                    tile = GoogleImageTile(im, self.i18n, parent=grid_wrap)
                    tile.selected.connect(self._on_tile_selected)
                    tile.activated.connect(lambda row: self._choose_note(row["note"]))
                    self._tiles.append(tile)
                    grid.addWidget(tile, idx // cols, idx % cols)
                for c in range(cols):
                    grid.setColumnStretch(c, 1)
                self._v.addWidget(grid_wrap)
        self._v.addStretch(1)
