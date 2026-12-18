"""Desktop 1.8.5 Gold Media Hub Views:
- PhotoAlbumView (Hub 2: Photos, Student Document Scanner, Handwritten Notes & Visual Properties)
- VideoReelsView (Hub 3: 8-Second TikTok-style Video Note Reels with daily like & 5-view rules)
- RadioMarkersView (Hub 4: Radio & Voice Notes with Second-by-Second Timestamp Markers & Comments)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notebook_app.core.i18n import I18n
from notebook_app.core.voice_icons import fallback_voice_icon
from notebook_app.services.audio_service import AudioController, format_duration_ms
from notebook_app.services.media_hub_service import ReelRules, format_timestamp_sec
from notebook_app.services.note_service import NoteService
from notebook_app.ui.components.widgets import SeekSlider
from notebook_app.ui.dialogs.media_hub_dialogs import DocumentScannerDialog, MediaMetadataDialog

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    _HAS_VIDEO_WIDGET = True
except Exception:
    _HAS_VIDEO_WIDGET = False


# =============================================================================
# 1. Photo Album & Document Scanner Hub (Hub #2)
# =============================================================================

class PhotoAlbumView(QWidget):
    """Photo Notes Gallery + Offline Document Scanner + Handwritten Notes Classifier."""

    open_note_requested = Signal(int)
    data_changed = Signal()

    def __init__(self, service: NoteService, i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self._selected_kind = "all"
        self._images: list[dict[str, Any]] = []
        self._contacts: list[dict[str, Any]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Quick-action capture bar
        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.btn_scan_doc = QPushButton("")
        self.btn_scan_doc.setObjectName("NbPrimaryBtn")
        self.btn_scan_doc.setCursor(Qt.PointingHandCursor)
        self.btn_scan_doc.clicked.connect(lambda: self._add_photo_flow("document", open_scanner=True))
        actions_row.addWidget(self.btn_scan_doc)

        self.btn_scan_hand = QPushButton("")
        self.btn_scan_hand.setObjectName("SecondaryBtn")
        self.btn_scan_hand.setCursor(Qt.PointingHandCursor)
        self.btn_scan_hand.clicked.connect(lambda: self._add_photo_flow("handwritten", open_scanner=True))
        actions_row.addWidget(self.btn_scan_hand)

        self.btn_add_photo = QPushButton("")
        self.btn_add_photo.setObjectName("SecondaryBtn")
        self.btn_add_photo.setCursor(Qt.PointingHandCursor)
        self.btn_add_photo.clicked.connect(lambda: self._add_photo_flow("photo", open_scanner=False))
        actions_row.addWidget(self.btn_add_photo)
        actions_row.addStretch(1)
        root.addLayout(actions_row)

        # Search + Filters row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.ed_search = QLineEdit()
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self.reload)
        filter_row.addWidget(self.ed_search, 2)

        self.cmb_kind = QComboBox()
        self.cmb_kind.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self.cmb_kind, 1)

        self.cmb_category = QComboBox()
        self.cmb_category.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self.cmb_category, 1)

        self.cmb_contact = QComboBox()
        self.cmb_contact.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self.cmb_contact, 1)
        root.addLayout(filter_row)

        # Scrollable Photo Cards Grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self._grid_host = QWidget()
        self._grid_lay = QGridLayout(self._grid_host)
        self._grid_lay.setContentsMargins(2, 2, 2, 12)
        self._grid_lay.setSpacing(12)
        self._grid_lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self._grid_host)
        root.addWidget(self.scroll, 1)

        self.apply_i18n(i18n)

    def apply_i18n(self, i18n: I18n) -> None:
        self.i18n = i18n
        is_ar = i18n.lang == "ar"
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.btn_scan_doc.setText("📄 تحويل صورة لمستند (للطلاب)" if is_ar else "📄 Scan to Document")
        self.btn_scan_hand.setText("✍️ تصوير ملاحظة يدوية وتصنيفها" if is_ar else "✍️ Handwritten Note")
        self.btn_add_photo.setText("🖼️ إضافة صورة ملاحظة بخصائص" if is_ar else "🖼️ Add Photo Note")
        self.ed_search.setPlaceholderText(
            "🔍 ابحث بالخصائص (لون الزهرة، التصنيف، الأشخاص، الوصف)..."
            if is_ar
            else "🔍 Search visual properties (flower color, category, people)..."
        )
        cur_kind = self.cmb_kind.currentData() or "all"
        self.cmb_kind.blockSignals(True)
        self.cmb_kind.clear()
        self.cmb_kind.addItem("الكل" if is_ar else "All Kinds", "all")
        self.cmb_kind.addItem("📄 مستندات" if is_ar else "📄 Documents", "document")
        self.cmb_kind.addItem("✍️ ملاحظات يدوية" if is_ar else "✍️ Handwritten", "handwritten")
        self.cmb_kind.addItem("🖼️ صور ملاحظات" if is_ar else "🖼️ Photos", "photo")
        self.cmb_kind.setCurrentIndex(max(0, self.cmb_kind.findData(cur_kind)))
        self.cmb_kind.blockSignals(False)

    def _on_filter_changed(self) -> None:
        self._selected_kind = str(self.cmb_kind.currentData() or "all")
        self.reload(refresh_dropdowns=False)

    def reload(self, refresh_dropdowns: bool = True) -> None:
        is_ar = self.i18n.lang == "ar"
        if refresh_dropdowns:
            cats = self.service.media_hub.list_image_categories()
            sel_cat = self.cmb_category.currentData()
            self.cmb_category.blockSignals(True)
            self.cmb_category.clear()
            self.cmb_category.addItem("📂 كل التصنيفات" if is_ar else "📂 All Categories", None)
            for c in cats:
                self.cmb_category.addItem(f"📂 {c}", c)
            self.cmb_category.setCurrentIndex(max(0, self.cmb_category.findData(sel_cat)))
            self.cmb_category.blockSignals(False)

            self._contacts = self.service.media_hub.list_contacts_for_linking()
            sel_cid = self.cmb_contact.currentData()
            self.cmb_contact.blockSignals(True)
            self.cmb_contact.clear()
            self.cmb_contact.addItem("👤 كل الأشخاص" if is_ar else "👤 All Contacts", None)
            for ct in self._contacts:
                self.cmb_contact.addItem(f"👤 {ct['full_name']}", int(ct["note_id"]))
            self.cmb_contact.setCurrentIndex(max(0, self.cmb_contact.findData(sel_cid)))
            self.cmb_contact.blockSignals(False)

        self._images = self.service.media_hub.list_album_images(
            query=self.ed_search.text(),
            media_kind=str(self.cmb_kind.currentData() or "all"),
            category=self.cmb_category.currentData(),
            contact_note_id=self.cmb_contact.currentData(),
        )
        self._render_grid()

    def _render_grid(self) -> None:
        while self._grid_lay.count():
            it = self._grid_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

        is_ar = self.i18n.lang == "ar"
        if not self._images:
            lbl = QLabel(
                "ألبوم الصور فارغ حالياً.\nاستخدم الأزرار أعلاه لتحويل صورة إلى مستند دراسي، أو حفظ ملاحظة يدوية، أو إضافة صورة بخصائص مثل لون الزهرة."
                if is_ar
                else "Your Photo Album is empty.\nUse the buttons above to scan student documents, save handwritten notes, or tag photos with visual properties."
            )
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("padding:40px; font-size:14px;")
            self._grid_lay.addWidget(lbl, 0, 0)
            return

        cols = 3 if self.width() >= 900 else 2
        for idx, item in enumerate(self._images):
            card = self._build_photo_card(item, is_ar)
            self._grid_lay.addWidget(card, idx // cols, idx % cols)

    def _build_photo_card(self, item: dict[str, Any], is_ar: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("ForumSectionCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        # Header badges (Kind + Category)
        hdr = QHBoxLayout()
        mk = item["media_kind"]
        kind_txt = (
            ("📄 مستند" if is_ar else "📄 Doc") if mk == "document"
            else (("✍️ يدوي" if is_ar else "✍️ Hand") if mk == "handwritten" else ("🖼️ صورة" if is_ar else "🖼️ Photo"))
        )
        hdr.addWidget(QLabel(f"<b>{kind_txt}</b>"))
        if item["category"]:
            cat_lbl = QLabel(f"📂 {item['category']}")
            cat_lbl.setObjectName("StickyTagChip")
            hdr.addWidget(cat_lbl)
        hdr.addStretch(1)
        v.addLayout(hdr)

        # Thumbnail
        thumb = QLabel()
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setFixedHeight(170)
        thumb.setStyleSheet("background:#15181C; border-radius:10px;")
        pm = QPixmap(item["path"])
        if not pm.isNull():
            thumb.setPixmap(pm.scaled(280, 166, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            thumb.setText("🖼️")
        v.addWidget(thumb)

        # Caption
        title = item["caption"] or (item["note_body"].splitlines()[0] if item["note_body"] else item["filename"])
        lbl_title = QLabel(title)
        lbl_title.setWordWrap(True)
        lbl_title.setStyleSheet("font-weight:700;")
        v.addWidget(lbl_title)

        # Visual Properties preview
        if item["object_properties"]:
            lbl_props = QLabel(f"🎨 {item['object_properties']}")
            lbl_props.setWordWrap(True)
            v.addWidget(lbl_props)

        # Linked People / Contacts
        if item["people"]:
            lbl_ppl = QLabel(f"👤 {item['people']}")
            lbl_ppl.setWordWrap(True)
            v.addWidget(lbl_ppl)

        # Actions row
        act = QHBoxLayout()
        act.setSpacing(4)
        btn_scan = QPushButton("📄" if is_ar else "📄 Scan")
        btn_scan.setToolTip("تحسين / تحويل كمستند" if is_ar else "Enhance as Document")
        btn_scan.setObjectName("SecondaryBtn")
        btn_scan.clicked.connect(lambda _=False, it=item: self._rescan_image(it))
        act.addWidget(btn_scan)

        btn_edit = QPushButton("🎨")
        btn_edit.setToolTip("تعديل الخصائص والتصنيف وجهات الاتصال" if is_ar else "Edit Properties & Contacts")
        btn_edit.setObjectName("SecondaryBtn")
        btn_edit.clicked.connect(lambda _=False, it=item: self._edit_image(it))
        act.addWidget(btn_edit)

        btn_open = QPushButton("📝")
        btn_open.setToolTip("فتح الملاحظة المرتبطة" if is_ar else "Open Linked Note")
        btn_open.setObjectName("SecondaryBtn")
        btn_open.clicked.connect(lambda _=False, nid=int(item["note_id"]): self.open_note_requested.emit(nid))
        act.addWidget(btn_open)

        btn_del = QPushButton("🗑️")
        btn_del.setToolTip(self.i18n.t("btn_delete"))
        btn_del.setObjectName("SecondaryBtn")
        btn_del.clicked.connect(lambda _=False, iid=int(item["id"]): self._delete_image(iid))
        act.addWidget(btn_del)
        v.addLayout(act)
        return card

    def _add_photo_flow(self, media_kind: str, *, open_scanner: bool) -> None:
        is_ar = self.i18n.lang == "ar"
        path, _ = QFileDialog.getOpenFileName(
            self,
            "اختر صورة من جهازك" if is_ar else "Select Image",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        file_to_save = Path(path)
        if open_scanner:
            init_mode = "handwritten_boost" if media_kind == "handwritten" else "document_color"
            dlg_scan = DocumentScannerDialog(file_to_save, self.i18n, initial_mode=init_mode, parent=self)
            if dlg_scan.exec() != QDialog.Accepted or dlg_scan.output_path is None:
                return
            file_to_save = dlg_scan.output_path

        default_cat = (
            ("مستندات دراسية" if is_ar else "Student Docs") if media_kind == "document"
            else (("ملاحظات يدوية" if is_ar else "Handwritten") if media_kind == "handwritten" else "")
        )
        dlg_meta = MediaMetadataDialog(
            self.service,
            self.i18n,
            is_video=False,
            initial_media_kind=media_kind,
            initial_category=default_cat,
            parent=self,
        )
        if dlg_meta.exec() != QDialog.Accepted or dlg_meta.result_data is None:
            return
        d = dlg_meta.result_data
        self.service.media_hub.create_photo_note(
            file_to_save,
            caption=d["caption"],
            media_kind=d["media_kind"],
            category=d["category"],
            properties=d["properties"],
            objects=d["objects"],
            actions=d["actions"],
            contact_note_ids=d["contact_ids"],
            extra_people=d["extra_people"],
        )
        self.data_changed.emit()
        self.reload()

    def _edit_image(self, item: dict[str, Any]) -> None:
        dlg = MediaMetadataDialog(
            self.service,
            self.i18n,
            is_video=False,
            initial_caption=item["caption"],
            initial_media_kind=item["media_kind"],
            initial_category=item["category"],
            initial_properties=item["properties"],
            initial_objects=item["objects"],
            initial_actions=item["actions"],
            initial_contact_ids=item["contact_ids"],
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or dlg.result_data is None:
            return
        d = dlg.result_data
        self.service.media_hub.update_image_metadata(
            int(item["id"]),
            caption=d["caption"],
            media_kind=d["media_kind"],
            category=d["category"],
            properties=d["properties"],
            objects=d["objects"],
            actions=d["actions"],
            contact_note_ids=d["contact_ids"],
            extra_people=d["extra_people"],
        )
        self.data_changed.emit()
        self.reload()

    def _rescan_image(self, item: dict[str, Any]) -> None:
        src = Path(item["path"])
        if not src.exists():
            return
        init_mode = "handwritten_boost" if item["media_kind"] == "handwritten" else "document_color"
        dlg = DocumentScannerDialog(src, self.i18n, initial_mode=init_mode, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.output_path is not None:
            self.service.media_hub.replace_image_file(int(item["id"]), dlg.output_path)
            self.data_changed.emit()
            self.reload(refresh_dropdowns=False)

    def _delete_image(self, image_id: int) -> None:
        is_ar = self.i18n.lang == "ar"
        ans = QMessageBox.question(
            self,
            self.i18n.t("btn_delete"),
            "هل تريد حذف هذه الصورة من الألبوم؟" if is_ar else "Delete this photo from the album?",
        )
        if ans == QMessageBox.Yes:
            self.service.media_hub.delete_album_image(image_id)
            self.data_changed.emit()
            self.reload()


# =============================================================================
# 2. 8-Second Video Reels Hub (Hub #3)
# =============================================================================

class VideoReelsView(QWidget):
    """TikTok-style 8-second Video Note Reels player for Desktop:
    - Vertical next/prev navigation (buttons + mouse wheel)
    - Strict 8-second loop playback
    - Cumulative Daily Like (max 1 like/day per reel)
    - Daily View counting (unlimited replays, max 5 counted views/day per reel)
    - Visual Properties (carpet color, wall color, flower color...) & Linked Contacts memories
    """

    open_note_requested = Signal(int)
    data_changed = Signal()

    def __init__(self, service: NoteService, i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self._reels: list[dict[str, Any]] = []
        self._contacts: list[dict[str, Any]] = []
        self._index: int = -1
        self._active_view: bool = False
        self._counted_initial_for_idx: int = -1
        self._loop_guard: bool = False

        # Headless/offscreen safety: only create QMediaPlayer when not running offscreen
        self._headless = QGuiApplication.platformName().lower() in ("offscreen", "minimal")
        self._player = None
        self._audio_out = None
        self._video_widget = None
        if _HAS_VIDEO_WIDGET and not self._headless:
            self._player = QMediaPlayer(self)
            self._audio_out = QAudioOutput(self)
            self._audio_out.setVolume(0.9)
            self._player.setAudioOutput(self._audio_out)
            self._video_widget = QVideoWidget(self)
            self._player.setVideoOutput(self._video_widget)
            self._player.positionChanged.connect(self._on_position_changed)
            self._player.mediaStatusChanged.connect(self._on_media_status_changed)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Top Action & Search Bar
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.btn_add_reel = QPushButton("")
        self.btn_add_reel.setObjectName("NbPrimaryBtn")
        self.btn_add_reel.setCursor(Qt.PointingHandCursor)
        self.btn_add_reel.clicked.connect(self._add_reel_flow)
        top_row.addWidget(self.btn_add_reel)

        self.ed_search = QLineEdit()
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self.reload)
        top_row.addWidget(self.ed_search, 2)

        self.cmb_contact = QComboBox()
        self.cmb_contact.currentIndexChanged.connect(lambda: self.reload(refresh_contacts=False))
        top_row.addWidget(self.cmb_contact, 1)
        root.addLayout(top_row)

        # Main 2-column layout: Left = Reel Theater (8s Player + Swipe Controls), Right = Engagement, Properties & Playlist
        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # Left: Theater frame
        theater = QFrame()
        theater.setObjectName("ForumSectionCard")
        t_lay = QVBoxLayout(theater)
        t_lay.setContentsMargins(10, 10, 10, 10)
        t_lay.setSpacing(8)

        self.stage_box = QFrame()
        self.stage_box.setMinimumHeight(340)
        self.stage_box.setStyleSheet("background:#0B0C0F; border-radius:14px;")
        stage_lay = QVBoxLayout(self.stage_box)
        stage_lay.setContentsMargins(0, 0, 0, 0)
        if self._video_widget is not None:
            stage_lay.addWidget(self._video_widget, 1)
        self.lbl_stage_fallback = QLabel("🎬")
        self.lbl_stage_fallback.setAlignment(Qt.AlignCenter)
        self.lbl_stage_fallback.setStyleSheet("color:#FFFFFF; font-size:18px; padding:20px;")
        self.lbl_stage_fallback.setWordWrap(True)
        stage_lay.addWidget(self.lbl_stage_fallback)
        t_lay.addWidget(self.stage_box, 1)

        # 8-second Progress Bar
        self.prog_8s = QProgressBar()
        self.prog_8s.setRange(0, ReelRules.MAX_REEL_DURATION_MS)
        self.prog_8s.setValue(0)
        self.prog_8s.setTextVisible(True)
        self.prog_8s.setFormat("0.0s / 8.0s")
        t_lay.addWidget(self.prog_8s)

        # Transport + Vertical Swipe Controls
        ctrl = QHBoxLayout()
        self.btn_prev_reel = QPushButton("⬆")
        self.btn_prev_reel.setObjectName("SecondaryBtn")
        self.btn_prev_reel.clicked.connect(lambda: self._step_reel(-1))
        ctrl.addWidget(self.btn_prev_reel)

        self.btn_play_pause = QPushButton("▶ / ⏸")
        self.btn_play_pause.setObjectName("NbPrimaryBtn")
        self.btn_play_pause.clicked.connect(self._toggle_play_pause)
        ctrl.addWidget(self.btn_play_pause)

        self.btn_next_reel = QPushButton("⬇")
        self.btn_next_reel.setObjectName("SecondaryBtn")
        self.btn_next_reel.clicked.connect(lambda: self._step_reel(1))
        ctrl.addWidget(self.btn_next_reel)

        self.lbl_reel_counter = QLabel("0 / 0")
        self.lbl_reel_counter.setAlignment(Qt.AlignCenter)
        ctrl.addWidget(self.lbl_reel_counter, 1)
        t_lay.addLayout(ctrl)

        body.addWidget(theater, 3)

        # Right: Engagement (Daily Like + 5 Views/Day) + Visual Properties + Contacts + Reel List
        side = QFrame()
        side.setObjectName("ForumSectionCard")
        side.setMinimumWidth(290)
        side.setMaximumWidth(380)
        s_lay = QVBoxLayout(side)
        s_lay.setContentsMargins(12, 12, 12, 12)
        s_lay.setSpacing(8)

        self.lbl_reel_caption = QLabel("")
        self.lbl_reel_caption.setWordWrap(True)
        self.lbl_reel_caption.setStyleSheet("font-size:15px; font-weight:800;")
        s_lay.addWidget(self.lbl_reel_caption)

        # Engagement Buttons Row (Daily Like + Daily Views 5/day)
        eng_row = QHBoxLayout()
        self.btn_like = QPushButton("❤️ 0")
        self.btn_like.setObjectName("NbPrimaryBtn")
        self.btn_like.setCursor(Qt.PointingHandCursor)
        self.btn_like.clicked.connect(self._on_like_clicked)
        eng_row.addWidget(self.btn_like, 1)

        self.btn_views = QPushButton("👁️ 0 (0/5)")
        self.btn_views.setObjectName("SecondaryBtn")
        self.btn_views.setCursor(Qt.PointingHandCursor)
        self.btn_views.clicked.connect(self._show_engagement_history)
        eng_row.addWidget(self.btn_views, 1)
        s_lay.addLayout(eng_row)

        self.lbl_status_hint = QLabel("")
        self.lbl_status_hint.setWordWrap(True)
        self.lbl_status_hint.setStyleSheet("font-size:12px;")
        s_lay.addWidget(self.lbl_status_hint)

        self.lbl_props = QLabel("")
        self.lbl_props.setWordWrap(True)
        s_lay.addWidget(self.lbl_props)

        self.lbl_people = QLabel("")
        self.lbl_people.setWordWrap(True)
        s_lay.addWidget(self.lbl_people)

        # Quick actions on current reel
        meta_row = QHBoxLayout()
        self.btn_edit_props = QPushButton("🎨")
        self.btn_edit_props.setObjectName("SecondaryBtn")
        self.btn_edit_props.clicked.connect(self._edit_current_reel)
        meta_row.addWidget(self.btn_edit_props, 1)

        self.btn_open_note = QPushButton("📝")
        self.btn_open_note.setObjectName("SecondaryBtn")
        self.btn_open_note.clicked.connect(self._open_current_note)
        meta_row.addWidget(self.btn_open_note, 1)

        self.btn_delete_reel = QPushButton("🗑️")
        self.btn_delete_reel.setObjectName("SecondaryBtn")
        self.btn_delete_reel.clicked.connect(self._delete_current_reel)
        meta_row.addWidget(self.btn_delete_reel)
        s_lay.addLayout(meta_row)

        # Playlist of Reels
        self.lst_reels = QListWidget()
        self.lst_reels.currentRowChanged.connect(self._on_list_row_changed)
        s_lay.addWidget(self.lst_reels, 1)

        body.addWidget(side, 2)
        self.apply_i18n(i18n)

    def apply_i18n(self, i18n: I18n) -> None:
        self.i18n = i18n
        is_ar = i18n.lang == "ar"
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.btn_add_reel.setText("🎬 إضافة فيديو ريلز (8 ثوانٍ)" if is_ar else "🎬 Add 8s Video Reel")
        self.ed_search.setPlaceholderText(
            "🔍 ابحث بلون السجادة، الحائط، الزهرة، الوصف..."
            if is_ar
            else "🔍 Search carpet color, wall color, caption..."
        )
        self.btn_prev_reel.setText("⬆ السابق" if is_ar else "⬆ Prev")
        self.btn_next_reel.setText("⬇ التالي" if is_ar else "⬇ Next")
        self.btn_edit_props.setText("🎨 الخصائص" if is_ar else "🎨 Props")
        self.btn_open_note.setText("📝 الملاحظة" if is_ar else "📝 Note")

    def set_active(self, active: bool) -> None:
        self._active_view = active
        if not active and self._player is not None:
            self._player.pause()
        elif active and self._index >= 0 and self._index < len(self._reels):
            self._load_current_reel(autoplay=True)

    def wheelEvent(self, event: QWheelEvent) -> None:
        # TikTok-style mouse wheel vertical swipe between reels
        delta = event.angleDelta().y()
        if delta < -40 and self._reels:
            self._step_reel(1)
            event.accept()
            return
        if delta > 40 and self._reels:
            self._step_reel(-1)
            event.accept()
            return
        super().wheelEvent(event)

    def reload(self, refresh_contacts: bool = True) -> None:
        is_ar = self.i18n.lang == "ar"
        if refresh_contacts:
            self._contacts = self.service.media_hub.list_contacts_for_linking()
            sel_cid = self.cmb_contact.currentData()
            self.cmb_contact.blockSignals(True)
            self.cmb_contact.clear()
            self.cmb_contact.addItem("👤 كل الأشخاص (الذكريات)" if is_ar else "👤 All Contacts", None)
            for ct in self._contacts:
                self.cmb_contact.addItem(f"👤 {ct['full_name']}", int(ct["note_id"]))
            self.cmb_contact.setCurrentIndex(max(0, self.cmb_contact.findData(sel_cid)))
            self.cmb_contact.blockSignals(False)

        self._reels = self.service.media_hub.list_video_reels(
            query=self.ed_search.text(),
            contact_note_id=self.cmb_contact.currentData(),
        )
        self.lst_reels.blockSignals(True)
        self.lst_reels.clear()
        for r in self._reels:
            title = r["caption"] or r["filename"]
            line = f"🎬 {title}  •  ❤️ {r['total_likes']}  •  👁️ {r['total_views']}"
            self.lst_reels.addItem(line)
        self.lst_reels.blockSignals(False)

        if not self._reels:
            self._index = -1
            if self._player is not None:
                self._player.stop()
            self._update_info_panel()
            return

        if self._index < 0 or self._index >= len(self._reels):
            self._index = 0
        self.lst_reels.blockSignals(True)
        self.lst_reels.setCurrentRow(self._index)
        self.lst_reels.blockSignals(False)
        self._load_current_reel(autoplay=self._active_view)

    def _on_list_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._reels):
            self._index = row
            self._counted_initial_for_idx = -1
            self._load_current_reel(autoplay=self._active_view)

    def _step_reel(self, delta: int) -> None:
        if not self._reels:
            return
        nxt = (self._index + delta) % len(self._reels)
        self._index = nxt
        self._counted_initial_for_idx = -1
        self.lst_reels.blockSignals(True)
        self.lst_reels.setCurrentRow(nxt)
        self.lst_reels.blockSignals(False)
        self._load_current_reel(autoplay=self._active_view)

    def _load_current_reel(self, *, autoplay: bool) -> None:
        self._update_info_panel()
        if self._index < 0 or self._index >= len(self._reels):
            return
        reel = self._reels[self._index]
        vpath = Path(reel["path"])
        if self._player is not None and vpath.exists():
            self.lbl_stage_fallback.setVisible(False)
            if self._video_widget is not None:
                self._video_widget.setVisible(True)
            self._player.setSource(QUrl.fromLocalFile(str(vpath)))
            if autoplay:
                self._player.play()
                if self._counted_initial_for_idx != self._index:
                    self._counted_initial_for_idx = self._index
                    self._record_view_for_current()
        else:
            if self._video_widget is not None:
                self._video_widget.setVisible(False)
            self.lbl_stage_fallback.setVisible(True)
            self.lbl_stage_fallback.setText(
                f"🎬 {reel['caption'] or reel['filename']}\n(8s Reel)"
            )

    def _on_position_changed(self, pos_ms: int) -> None:
        if self._player is None or self._index < 0 or self._index >= len(self._reels):
            return
        dur = int(self._player.duration() or ReelRules.MAX_REEL_DURATION_MS)
        cap_ms = min(dur, ReelRules.MAX_REEL_DURATION_MS) if dur > 0 else ReelRules.MAX_REEL_DURATION_MS
        self.prog_8s.setRange(0, max(1, cap_ms))
        self.prog_8s.setValue(min(pos_ms, cap_ms))
        self.prog_8s.setFormat(f"{min(pos_ms, cap_ms) / 1000.0:.1f}s / {cap_ms / 1000.0:.1f}s")

        # Strict 8-second loop playback + view count check (max 5 counted views/day)
        if self._active_view and not self._loop_guard and pos_ms >= cap_ms - 80:
            self._loop_guard = True
            self._player.setPosition(0)
            self._player.play()
            self._record_view_for_current()
            self._loop_guard = False

    def _on_media_status_changed(self, status) -> None:
        if self._player is None or not self._active_view:
            return
        if _HAS_VIDEO_WIDGET and status == QMediaPlayer.EndOfMedia:
            self._player.setPosition(0)
            self._player.play()
            self._record_view_for_current()

    def _toggle_play_pause(self) -> None:
        if self._player is None:
            return
        if _HAS_VIDEO_WIDGET and self._player.playbackState() == QMediaPlayer.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def _record_view_for_current(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        reel = self._reels[self._index]
        res = self.service.media_hub.record_reel_view(int(reel["id"]))
        reel["total_views"] = res["total_views"]
        reel["views_today"] = res["views_today"]
        self._update_info_panel()

    def _on_like_clicked(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        is_ar = self.i18n.lang == "ar"
        reel = self._reels[self._index]
        res = self.service.media_hub.record_reel_like(int(reel["id"]))
        reel["total_likes"] = res["total_likes"]
        reel["liked_today"] = res["liked_today"]
        self._update_info_panel()
        if res["added"]:
            self.lbl_status_hint.setText(
                f"❤️ تم تسجيل إعجاب اليوم! الإجمالي: {res['total_likes']}"
                if is_ar
                else f"❤️ Today's like recorded! Total: {res['total_likes']}"
            )
        else:
            self.lbl_status_hint.setText(
                "❤️ لقد سجلت إعجاباً لهذا المقطع اليوم بالفعل — يمكنك الإعجاب مجدداً غداً (إعجاب واحد يومياً)."
                if is_ar
                else "❤️ Already liked today — you can like again tomorrow (max 1/day)."
            )
        self.data_changed.emit()

    def _update_info_panel(self) -> None:
        is_ar = self.i18n.lang == "ar"
        if self._index < 0 or self._index >= len(self._reels):
            self.lbl_reel_counter.setText("0 / 0")
            self.lbl_reel_caption.setText(
                "لا توجد مقاطع فيديو (ريلز 8 ثوانٍ) بعد.\nاضغط «إضافة فيديو ريلز» لإضافة أول ملاحظة فيديو."
                if is_ar
                else "No 8-second Video Reels yet.\nClick 'Add 8s Video Reel' to add your first video note."
            )
            self.btn_like.setText("❤️ 0")
            self.btn_views.setText("👁️ 0 (0/5)")
            self.lbl_props.setText("")
            self.lbl_people.setText("")
            self.lbl_stage_fallback.setVisible(True)
            self.lbl_stage_fallback.setText("🎬 ريلز 8 ثوانٍ" if is_ar else "🎬 8s Video Reels")
            return

        r = self._reels[self._index]
        self.lbl_reel_counter.setText(f"{self._index + 1} / {len(self._reels)}")
        self.lbl_reel_caption.setText(f"🎬 {r['caption'] or r['filename']}  ({r['category']})")
        day_tag = ("اليوم ✓" if is_ar else "Today ✓") if r["liked_today"] else ("+1 يومي" if is_ar else "+1 daily")
        self.btn_like.setText(f"❤️ {r['total_likes']} ({day_tag})")
        self.btn_views.setText(f"👁️ {r['total_views']} ({r['views_today']}/{ReelRules.MAX_DAILY_COUNTED_VIEWS_PER_REEL})")
        self.lbl_props.setText(f"🎨 {r['object_properties']}" if r["object_properties"] else "")
        self.lbl_people.setText(f"👥 {r['people']}" if r["people"] else "")

        # Refresh row text in list
        it = self.lst_reels.item(self._index)
        if it is not None:
            it.setText(f"🎬 {r['caption'] or r['filename']}  •  ❤️ {r['total_likes']}  •  👁️ {r['total_views']}")

    def _show_engagement_history(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        is_ar = self.i18n.lang == "ar"
        r = self._reels[self._index]
        hist = self.service.media_hub.get_reel_engagement_history(int(r["id"]))
        lines = [
            f"❤️ {'إجمالي الإعجابات' if is_ar else 'Total Likes'}: {r['total_likes']}",
            f"👁️ {'إجمالي المشاهدات المحتسبة' if is_ar else 'Total Counted Views'}: {r['total_views']} ({r['views_today']}/5 {'اليوم' if is_ar else 'today'})",
            "",
            ("• الإعجاب: بحد أقصى إعجاب واحد في اليوم الواحد لكل مقطع (تراكمي عبر الأيام)." if is_ar
             else "• Likes: max 1 like per reel per day (cumulative across days)."),
            ("• المشاهدة: مشاهدة غير محدودة، ويُحتسب حد أقصى 5 مشاهدات في اليوم الواحد." if is_ar
             else "• Views: unlimited replays, up to 5 views counted per reel per day."),
        ]
        if hist["daily_views"]:
            lines.append("")
            lines.append("سجل المشاهدات اليومي:" if is_ar else "Daily Views Log:")
            for dv in hist["daily_views"][:10]:
                lines.append(f"  {dv['view_date']}  →  {dv['view_count']} / 5")
        QMessageBox.information(
            self,
            "إحصائيات الإعجاب والمشاهدة" if is_ar else "Reel Engagement History",
            "\n".join(lines),
        )

    def _add_reel_flow(self) -> None:
        is_ar = self.i18n.lang == "ar"
        path, _ = QFileDialog.getOpenFileName(
            self,
            "اختر مقطع فيديو (سيُعرض كريلز 8 ثوانٍ)" if is_ar else "Select Video Clip (8s Reel)",
            "",
            "Videos (*.mp4 *.mkv *.mov *.webm *.avi *.m4v)",
        )
        if not path:
            return
        dlg = MediaMetadataDialog(
            self.service,
            self.i18n,
            is_video=True,
            initial_category="ذكريات" if is_ar else "Memories",
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or dlg.result_data is None:
            return
        d = dlg.result_data
        self.service.media_hub.create_video_reel(
            path,
            caption=d["caption"],
            category=d["category"] or ("عام" if is_ar else "General"),
            duration_ms=ReelRules.MAX_REEL_DURATION_MS,
            properties=d["properties"],
            objects=d["objects"],
            actions=d["actions"],
            contact_note_ids=d["contact_ids"],
            extra_people=d["extra_people"],
        )
        self._index = 0
        self.data_changed.emit()
        self.reload()

    def _edit_current_reel(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        r = self._reels[self._index]
        dlg = MediaMetadataDialog(
            self.service,
            self.i18n,
            is_video=True,
            initial_caption=r["caption"],
            initial_category=r["category"],
            initial_properties=r["properties"],
            initial_objects=r["objects"],
            initial_actions=r["actions"],
            initial_contact_ids=r["contact_ids"],
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted or dlg.result_data is None:
            return
        d = dlg.result_data
        self.service.media_hub.update_video_reel_metadata(
            int(r["id"]),
            caption=d["caption"],
            category=d["category"],
            properties=d["properties"],
            objects=d["objects"],
            actions=d["actions"],
            contact_note_ids=d["contact_ids"],
            extra_people=d["extra_people"],
        )
        self.data_changed.emit()
        self.reload()

    def _open_current_note(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        nid = self._reels[self._index].get("note_id")
        if nid is not None:
            self.open_note_requested.emit(int(nid))

    def _delete_current_reel(self) -> None:
        if self._index < 0 or self._index >= len(self._reels):
            return
        is_ar = self.i18n.lang == "ar"
        ans = QMessageBox.question(
            self,
            self.i18n.t("btn_delete"),
            "هل تريد حذف مقطع الريلز هذا نهائياً؟" if is_ar else "Delete this video reel permanently?",
        )
        if ans == QMessageBox.Yes:
            if self._player is not None:
                self._player.stop()
            self.service.media_hub.delete_video_reel(int(self._reels[self._index]["id"]))
            self.data_changed.emit()
            self.reload()


# =============================================================================
# 3. Radio & Second-by-Second Timestamp Markers Hub (Hub #4)
# =============================================================================

class MarkerTimelineSlider(SeekSlider):
    """SeekSlider that paints golden pin dots at every timestamp marker along the groove."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._marker_positions_ms: list[int] = []

    def set_marker_positions(self, positions_ms: list[int]) -> None:
        self._marker_positions_ms = list(positions_ms)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        max_v = self.maximum()
        if max_v <= 0 or not self._marker_positions_ms:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w = max(1, self.width() - 16)
        cy = self.height() // 2
        painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
        painter.setBrush(QColor("#F59E0B"))
        for pos in self._marker_positions_ms:
            frac = max(0.0, min(1.0, pos / max_v))
            x = int(8 + frac * w)
            painter.drawEllipse(x - 4, cy - 10, 8, 8)
        painter.end()


class RadioMarkersView(QWidget):
    """Full Radio Hub with Voice Notes, Sequential Playback & Second-by-Second Timestamp Markers."""

    open_note_requested = Signal(int)
    quick_record_requested = Signal()
    data_changed = Signal()

    def __init__(
        self,
        service: NoteService,
        audio: AudioController,
        i18n: I18n,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.service = service
        self.audio = audio
        self.i18n = i18n
        self._clips: list[dict[str, Any]] = []
        self._active_idx: int = -1
        self._markers: list[dict[str, Any]] = []
        self._seeking: bool = False

        self.audio.position_changed.connect(self._on_audio_position)
        self.audio.playback_changed.connect(self._on_audio_playback)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Top Action Row
        top = QHBoxLayout()
        top.setSpacing(8)
        self.btn_record = QPushButton("")
        self.btn_record.setObjectName("NbPrimaryBtn")
        self.btn_record.setCursor(Qt.PointingHandCursor)
        self.btn_record.clicked.connect(self.quick_record_requested.emit)
        top.addWidget(self.btn_record)

        self.ed_search = QLineEdit()
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self.reload)
        top.addWidget(self.ed_search, 1)
        root.addLayout(top)

        # Active Radio Deck Card
        deck = QFrame()
        deck.setObjectName("ForumSectionCard")
        d_lay = QVBoxLayout(deck)
        d_lay.setContentsMargins(14, 12, 14, 12)
        d_lay.setSpacing(8)

        hdr = QHBoxLayout()
        self.lbl_now_playing = QLabel("📻")
        self.lbl_now_playing.setStyleSheet("font-size:15px; font-weight:800;")
        hdr.addWidget(self.lbl_now_playing, 1)

        self.lbl_time = QLabel("00:00 / 00:00")
        hdr.addWidget(self.lbl_time)

        self.btn_add_marker = QPushButton("")
        self.btn_add_marker.setObjectName("NbPrimaryBtn")
        self.btn_add_marker.setCursor(Qt.PointingHandCursor)
        self.btn_add_marker.clicked.connect(self._add_marker_at_current_second)
        hdr.addWidget(self.btn_add_marker)
        d_lay.addLayout(hdr)

        self.slider = MarkerTimelineSlider()
        self.slider.setRange(0, 0)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._on_seek_released)
        self.slider.seek_requested.connect(self._on_seek_to)
        d_lay.addWidget(self.slider)

        # Transport Row
        tr = QHBoxLayout()
        self.btn_prev = QPushButton("⏮")
        self.btn_prev.setObjectName("SecondaryBtn")
        self.btn_prev.clicked.connect(lambda: self._play_at_index(self._active_idx - 1))
        tr.addWidget(self.btn_prev)

        self.btn_rw5 = QPushButton("⏪ -5s")
        self.btn_rw5.setObjectName("SecondaryBtn")
        self.btn_rw5.clicked.connect(lambda: self._jump_relative(-5000))
        tr.addWidget(self.btn_rw5)

        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("NbPrimaryBtn")
        self.btn_play.clicked.connect(self._toggle_play_pause)
        tr.addWidget(self.btn_play)

        self.btn_fw5 = QPushButton("+5s ⏩")
        self.btn_fw5.setObjectName("SecondaryBtn")
        self.btn_fw5.clicked.connect(lambda: self._jump_relative(5000))
        tr.addWidget(self.btn_fw5)

        self.btn_next = QPushButton("⏭")
        self.btn_next.setObjectName("SecondaryBtn")
        self.btn_next.clicked.connect(lambda: self._play_at_index(self._active_idx + 1))
        tr.addWidget(self.btn_next)

        self.btn_open_note = QPushButton("📝")
        self.btn_open_note.setObjectName("SecondaryBtn")
        self.btn_open_note.clicked.connect(self._open_active_note)
        tr.addWidget(self.btn_open_note)
        tr.addStretch(1)
        d_lay.addLayout(tr)
        root.addWidget(deck)

        # Bottom Split: Left = Voice Clips Playlist, Right = Timestamp Markers on Selected Clip
        split = QHBoxLayout()
        split.setSpacing(12)
        root.addLayout(split, 1)

        clips_box = QFrame()
        clips_box.setObjectName("ForumSectionCard")
        cl = QVBoxLayout(clips_box)
        cl.setContentsMargins(10, 10, 10, 10)
        self.lbl_clips_hdr = QLabel("")
        self.lbl_clips_hdr.setStyleSheet("font-weight:800;")
        cl.addWidget(self.lbl_clips_hdr)
        self.lst_clips = QListWidget()
        self.lst_clips.currentRowChanged.connect(self._on_clip_selected)
        self.lst_clips.itemDoubleClicked.connect(lambda _: self._play_at_index(self.lst_clips.currentRow()))
        cl.addWidget(self.lst_clips, 1)
        split.addWidget(clips_box, 1)

        markers_box = QFrame()
        markers_box.setObjectName("ForumSectionCard")
        ml = QVBoxLayout(markers_box)
        ml.setContentsMargins(10, 10, 10, 10)
        m_hdr = QHBoxLayout()
        self.lbl_markers_hdr = QLabel("")
        self.lbl_markers_hdr.setStyleSheet("font-weight:800;")
        m_hdr.addWidget(self.lbl_markers_hdr, 1)
        self.btn_edit_marker = QPushButton("✏️")
        self.btn_edit_marker.setObjectName("SecondaryBtn")
        self.btn_edit_marker.clicked.connect(self._edit_selected_marker)
        m_hdr.addWidget(self.btn_edit_marker)
        self.btn_del_marker = QPushButton("🗑️")
        self.btn_del_marker.setObjectName("SecondaryBtn")
        self.btn_del_marker.clicked.connect(self._delete_selected_marker)
        m_hdr.addWidget(self.btn_del_marker)
        ml.addLayout(m_hdr)

        self.lst_markers = QListWidget()
        self.lst_markers.itemClicked.connect(self._on_marker_clicked)
        ml.addWidget(self.lst_markers, 1)
        split.addWidget(markers_box, 1)

        self.apply_i18n(i18n)

    def apply_i18n(self, i18n: I18n) -> None:
        self.i18n = i18n
        is_ar = i18n.lang == "ar"
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.btn_record.setText("🎙️ تسجيل صوتي جديد" if is_ar else "🎙️ New Audio Recording")
        self.ed_search.setPlaceholderText(
            "🔍 ابحث في الراديو أو تعليقات العلامات الصوتية بالثانية..."
            if is_ar
            else "🔍 Search radio clips & timestamp marker comments..."
        )
        self.btn_add_marker.setText("📌 وضع علامة عند هذه الثانية" if is_ar else "📌 Mark This Second")
        self.btn_open_note.setText("📝 فتح الملاحظة" if is_ar else "📝 Open Note")
        self.lbl_clips_hdr.setText("📻 قائمة الملاحظات الصوتية (الراديو)" if is_ar else "📻 Radio Voice Clips")
        self.lbl_markers_hdr.setText(
            "📌 علامات الثواني والتعليقات (اضغط للانتقال فوراً للثانية)"
            if is_ar
            else "📌 Second-by-Second Markers (click to jump)"
        )

    def reload(self) -> None:
        self._clips = self.service.media_hub.list_radio_clips_with_markers(query=self.ed_search.text())
        self.lst_clips.blockSignals(True)
        self.lst_clips.clear()
        for c in self._clips:
            ic = (c["icon"] or "").strip() or fallback_voice_icon(c["id"])
            title = c["title"] or c["filename"]
            dur = format_duration_ms(c["duration_ms"])
            m_badge = f"  •  📌 {c['marker_count']}" if c["marker_count"] else ""
            self.lst_clips.addItem(f"{ic}  {title}  ({dur}){m_badge}")
        self.lst_clips.blockSignals(False)

        if not self._clips:
            self._active_idx = -1
            self._markers = []
            self.lst_markers.clear()
            self.slider.set_marker_positions([])
            self.lbl_now_playing.setText("📻 " + ("لا توجد ملاحظات صوتية بعد" if self.i18n.lang == "ar" else "No voice notes yet"))
            return

        if self._active_idx < 0 or self._active_idx >= len(self._clips):
            self._active_idx = 0
        self.lst_clips.blockSignals(True)
        self.lst_clips.setCurrentRow(self._active_idx)
        self.lst_clips.blockSignals(False)
        self._refresh_active_clip_ui()

    def _on_clip_selected(self, row: int) -> None:
        if 0 <= row < len(self._clips):
            self._active_idx = row
            self._refresh_active_clip_ui()

    def _refresh_active_clip_ui(self) -> None:
        if self._active_idx < 0 or self._active_idx >= len(self._clips):
            return
        c = self._clips[self._active_idx]
        ic = (c["icon"] or "").strip() or fallback_voice_icon(c["id"])
        self.lbl_now_playing.setText(f"{ic}  {c['title'] or c['filename']}")
        dur_ms = int(c["duration_ms"] or 0)
        if dur_ms > 0 and self.slider.maximum() <= 0:
            self.slider.setRange(0, dur_ms)
            self.lbl_time.setText(f"00:00 / {format_duration_ms(dur_ms)}")
        self._load_markers_for_active()

    def _load_markers_for_active(self) -> None:
        if self._active_idx < 0 or self._active_idx >= len(self._clips):
            self._markers = []
            self.lst_markers.clear()
            self.slider.set_marker_positions([])
            return
        aid = int(self._clips[self._active_idx]["id"])
        self._markers = self.service.media_hub.list_audio_markers(aid)
        self.lst_markers.clear()
        for m in self._markers:
            self.lst_markers.addItem(f"📌 [{m['timestamp']}]  —  {m['comment']}")
        self.slider.set_marker_positions([int(m["position_ms"]) for m in self._markers])

    def _play_at_index(self, idx: int, *, seek_ms: int | None = None) -> None:
        if idx < 0 or idx >= len(self._clips):
            return
        self._active_idx = idx
        self.lst_clips.blockSignals(True)
        self.lst_clips.setCurrentRow(idx)
        self.lst_clips.blockSignals(False)
        self._refresh_active_clip_ui()

        queue = [
            {
                "id": int(c["id"]),
                "note_id": int(c["note_id"]),
                "path": c["path"],
                "title": c["title"] or c["filename"],
                "icon": c["icon"] or "",
                "duration_ms": int(c["duration_ms"] or 0),
                "note_excerpt": (c["note_body"] or "")[:80],
            }
            for c in self._clips
        ]
        self.audio.play_queue(queue, start_index=idx)
        if seek_ms is not None and seek_ms > 0:
            self.audio.seek(seek_ms)

    def _toggle_play_pause(self) -> None:
        if self._active_idx < 0:
            return
        if self.audio.is_playing():
            self.audio.pause()
        elif self.audio.current_item() is not None and int(self.audio.current_item().get("id", -1)) == int(self._clips[self._active_idx]["id"]):
            self.audio.resume()
        else:
            self._play_at_index(self._active_idx)

    def _jump_relative(self, delta_ms: int) -> None:
        target = max(0, self.slider.value() + delta_ms)
        self._on_seek_to(target)

    def _on_seek_released(self) -> None:
        self._seeking = False
        self._on_seek_to(self.slider.value())

    def _on_seek_to(self, pos_ms: int) -> None:
        if self._active_idx < 0 or self._active_idx >= len(self._clips):
            return
        cur = self.audio.current_item()
        if cur is None or int(cur.get("id", -1)) != int(self._clips[self._active_idx]["id"]):
            self._play_at_index(self._active_idx, seek_ms=pos_ms)
        else:
            self.audio.seek(pos_ms)
            self.slider.setValue(pos_ms)

    def _on_audio_position(self, pos_ms: int, dur_ms: int) -> None:
        if self._seeking:
            return
        if dur_ms > 0:
            self.slider.setRange(0, dur_ms)
            self.slider.setValue(min(pos_ms, dur_ms))
            self.lbl_time.setText(f"{format_duration_ms(pos_ms)} / {format_duration_ms(dur_ms)}")
            is_ar = self.i18n.lang == "ar"
            ts = format_timestamp_sec(pos_ms)
            self.btn_add_marker.setText(f"📌 وضع علامة ({ts})" if is_ar else f"📌 Mark ({ts})")

    def _on_audio_playback(self, playing: bool) -> None:
        self.btn_play.setText("⏸" if playing else "▶")

    def _add_marker_at_current_second(self) -> None:
        if self._active_idx < 0 or self._active_idx >= len(self._clips):
            return
        aid = int(self._clips[self._active_idx]["id"])
        cur_sec = max(0, self.slider.value() // 1000)
        res = self._prompt_marker_dialog(initial_sec=cur_sec, initial_comment="")
        if res is None:
            return
        sec, comment = res
        self.service.media_hub.add_audio_marker(aid, sec * 1000, comment)
        self.data_changed.emit()
        self.reload()

    def _edit_selected_marker(self) -> None:
        row = self.lst_markers.currentRow()
        if row < 0 or row >= len(self._markers):
            return
        m = self._markers[row]
        res = self._prompt_marker_dialog(initial_sec=int(m["position_seconds"]), initial_comment=m["comment"])
        if res is None:
            return
        sec, comment = res
        self.service.media_hub.update_audio_marker(int(m["id"]), position_ms=sec * 1000, comment=comment)
        self.data_changed.emit()
        self._load_markers_for_active()

    def _delete_selected_marker(self) -> None:
        row = self.lst_markers.currentRow()
        if row < 0 or row >= len(self._markers):
            return
        self.service.media_hub.delete_audio_marker(int(self._markers[row]["id"]))
        self.data_changed.emit()
        self.reload()

    def _on_marker_clicked(self, _item: QListWidgetItem) -> None:
        row = self.lst_markers.currentRow()
        if 0 <= row < len(self._markers):
            pos_ms = int(self._markers[row]["position_ms"])
            self._on_seek_to(pos_ms)

    def _open_active_note(self) -> None:
        if 0 <= self._active_idx < len(self._clips):
            self.open_note_requested.emit(int(self._clips[self._active_idx]["note_id"]))

    def _prompt_marker_dialog(self, *, initial_sec: int, initial_comment: str) -> tuple[int, str] | None:
        is_ar = self.i18n.lang == "ar"
        dlg = QDialog(self)
        dlg.setLayoutDirection(Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight)
        dlg.setWindowTitle("📌 علامة صوتية بالثانية" if is_ar else "📌 Audio Timestamp Marker")
        dlg.resize(420, 220)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        sec_row = QHBoxLayout()
        sec_row.addWidget(QLabel("الثانية داخل المقطع الصوتي:" if is_ar else "Second in audio clip:"))
        sp_sec = QSpinBox()
        sp_sec.setRange(0, 86400)
        sp_sec.setValue(max(0, int(initial_sec)))
        sp_sec.setSuffix(" s")
        sec_row.addWidget(sp_sec)
        lay.addLayout(sec_row)

        lay.addWidget(QLabel("التعليق على هذه الثانية:" if is_ar else "Comment at this second:"))
        ed_cmt = QTextEdit()
        ed_cmt.setPlainText(initial_comment)
        ed_cmt.setMaximumHeight(84)
        lay.addWidget(ed_cmt)

        foot = QHBoxLayout()
        foot.addStretch(1)
        b_cancel = QPushButton(self.i18n.t("btn_cancel"))
        b_cancel.setObjectName("SecondaryBtn")
        b_cancel.clicked.connect(dlg.reject)
        foot.addWidget(b_cancel)
        b_save = QPushButton(f"📌 {self.i18n.t('btn_save')}")
        b_save.setObjectName("NbPrimaryBtn")
        b_save.clicked.connect(dlg.accept)
        foot.addWidget(b_save)
        lay.addLayout(foot)

        if dlg.exec() != QDialog.Accepted:
            return None
        return sp_sec.value(), ed_cmt.toPlainText().strip()
