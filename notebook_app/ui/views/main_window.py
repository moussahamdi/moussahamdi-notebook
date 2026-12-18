"""Main application window: sidebar navigation, content card, and forum / section / note detail views."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __full_title__, __version__
from notebook_app.core.i18n import I18n, LANG_LABELS, SUPPORTED_LANGS, icon_tooltip
from notebook_app.core.theme import (
    NOTE_TYPE_ICONS,
    NOTE_TYPES,
    SUPPORTED_SCHEMES,
    ThemePalette,
    build_qss,
    get_palette,
    normalize_scheme,
    scheme_label,
)
from notebook_app.services.audio_service import AudioController, format_duration_ms, probe_wav_duration_ms
from notebook_app.services.note_service import NoteService
from notebook_app.services.unit_service import UnitService
from notebook_app.services.validators import WINDOW_PATTERNS, normalize_rectangle_points
from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
from notebook_app.ui.components.title_bar import (
    MessengerTitleBar,
    load_app_icon,
    make_window_shell,
    set_window_always_on_top,
)
from notebook_app.ui.components.widgets import (
    AudioClipWidget,
    ClickableFrame,
    ElidedLabel,
    FlowLayout,
    HorizontalChipStrip,
    PatternShellFrame,
    SeekSlider,
    apply_app_layout_direction,
    bidi_text,
    copy_to_clipboard,
    make_badge,
    make_chevron,
    make_empty_state,
    range_arrow,
    rounded_pixmap,
)
from notebook_app.ui.dialogs.about_dialog import AboutDialog
from notebook_app.ui.dialogs.calendar_dialog import CalendarDialog
from notebook_app.ui.dialogs.command_palette import CommandPaletteDialog, PaletteCommand
from notebook_app.ui.dialogs.currency_dialog import CurrencyRatesDialog
from notebook_app.ui.dialogs.note_dialog import (
    NoteEditorDialog,
    SectionEditorDialog,
    _apply_text_direction,
    _build_icon_combo,
)
from notebook_app.ui.dialogs.quick_voice_dialog import QuickVoiceNoteDialog
from notebook_app.ui.dialogs.search_dialog import SearchEngineDialog
from notebook_app.ui.dialogs.statistics_dialog import StatisticsDialog
from notebook_app.ui.dialogs.unit_converter_dialog import UnitConverterDialog
from notebook_app.ui.dialogs.usb_sync_dialog import UsbSyncDialog
from notebook_app.ui.views.media_hub_views import PhotoAlbumView, RadioMarkersView, VideoReelsView

SIDEBAR_WIDTH = 56
CONTENT_MAX_WIDTH = 1180
DETAIL_MAX_WIDTH = 880
AUTO_COLLAPSE_BELOW = 640


# ----------------------------------------------------------------------------
# Custom paint widgets
# ----------------------------------------------------------------------------
class LocationGeometryPreviewWidget(QFrame):
    """Offline geometric preview for Points, Paths, Rectangles and Irregular Polygons."""

    def __init__(
        self,
        geometry_type: str,
        points: list[dict[str, Any]],
        parent: QWidget | None = None,
        palette: ThemePalette | None = None,
    ):
        super().__init__(parent)
        self.geometry_type = geometry_type
        self.points = normalize_rectangle_points(points) if geometry_type == "rectangle" else points
        self._pal = palette
        self.setFixedHeight(150)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        pal = self._pal
        bg = QColor(pal.bg_surface_alt if pal else "#0E1713")
        grid = QColor(pal.border_subtle if pal else "#1E2F27")
        accent = QColor(pal.accent if pal else "#34D3A0")
        halo = QColor(pal.accent_soft if pal else "#0E3B2D")
        dot_edge = QColor(pal.bg_surface if pal else "#FFFFFF")

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 12, 12)
        painter.setClipPath(clip)
        painter.fillRect(0, 0, w, h, bg)
        painter.setPen(QPen(grid, 1))
        for gx in range(0, w, 22):
            painter.drawLine(gx, 0, gx, h)
        for gy in range(0, h, 22):
            painter.drawLine(0, gy, w, gy)

        if not self.points:
            painter.end()
            return

        lats = [float(p["latitude"]) for p in self.points]
        lngs = [float(p["longitude"]) for p in self.points]
        min_lat, max_lat = min(lats), max(lats)
        min_lng, max_lng = min(lngs), max(lngs)
        span_lat = max(max_lat - min_lat, 1e-6)
        span_lng = max(max_lng - min_lng, 1e-6)
        pad = 24

        def _proj(lat: float, lng: float) -> QPointF:
            if len(self.points) == 1:
                return QPointF(w / 2.0, h / 2.0)
            x = pad + ((lng - min_lng) / span_lng) * (w - 2 * pad)
            y = h - pad - ((lat - min_lat) / span_lat) * (h - 2 * pad)
            return QPointF(x, y)

        spts = [_proj(float(p["latitude"]), float(p["longitude"])) for p in self.points]
        painter.setPen(QPen(accent, 2.4))
        if self.geometry_type in ("rectangle", "polygon") and len(spts) >= 3:
            fill = QColor(accent)
            fill.setAlpha(60)
            painter.setBrush(QBrush(fill))
            painter.drawPolygon(QPolygonF(spts))
        elif self.geometry_type == "path" and len(spts) >= 2:
            for i in range(len(spts) - 1):
                painter.drawLine(spts[i], spts[i + 1])

        for sp in spts:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(sp, 9, 9)
            painter.setPen(QPen(dot_edge, 2))
            painter.setBrush(QBrush(accent))
            painter.drawEllipse(sp, 5, 5)
        painter.end()


# ----------------------------------------------------------------------------
class CrumbButton(QPushButton):
    """Breadcrumb link that shows its full text whenever space allows and only elides when squeezed."""

    def __init__(self, text: str, parent=None, *, keep_full: bool = False) -> None:
        super().__init__(text, parent)
        self._full = text
        self._keep_full = keep_full
        self.setSizePolicy(
            QSizePolicy.Fixed if keep_full else QSizePolicy.Preferred,
            QSizePolicy.Fixed,
        )

    def _ideal_size(self) -> QSize:
        fm = self.fontMetrics()
        # Reserve room for QSS horizontal padding (8px + 8px) plus Arabic/emoji glyph overhang
        w = fm.horizontalAdvance(self._full) + 24
        h = max(28, fm.height() + 10)
        return QSize(w, h)

    def sizeHint(self) -> QSize:  # always based on full text, so eliding never feeds back into layout
        return self._ideal_size()

    def minimumSizeHint(self) -> QSize:
        ideal = self._ideal_size()
        if self._keep_full:
            return ideal
        return QSize(min(ideal.width(), 56), ideal.height())

    def _sync_elide(self) -> None:
        if self._keep_full:
            if self.text() != self._full:
                self.setText(self._full)
            self.setToolTip("")
            return
        fm = self.fontMetrics()
        avail = max(16, self.width() - 18)
        if fm.horizontalAdvance(self._full) <= avail:
            shown = self._full
        else:
            shown = fm.elidedText(self._full, Qt.ElideRight, avail)
        if shown != self.text():
            self.setText(shown)
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_elide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange, QEvent.Polish):
            self.updateGeometry()
            self._sync_elide()


# Sidebar item: icon + elided label + optional count, inside a flat button (RTL-safe)
# ----------------------------------------------------------------------------
class SidebarItem(QPushButton):
    def __init__(
        self,
        icon: str,
        text: str,
        count: int | None = None,
        tree: bool = False,
        align: Qt.AlignmentFlag = Qt.AlignLeft | Qt.AlignAbsolute,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("NbTreeBtn" if tree else "NbNavBtn")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(34 if tree else 38)
        self.setToolTip(text)
        self.setProperty("active", "false")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(8)

        self.icon_lbl = QLabel(icon)
        self.icon_lbl.setObjectName("NbItemIcon")
        self.icon_lbl.setFixedWidth(22)
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.icon_lbl)

        self.text_lbl = ElidedLabel(text)
        self.text_lbl.setObjectName("NbItemText")
        self.text_lbl.setProperty("dense", "true" if tree else "false")
        self.text_lbl.setToolTip("")
        self.text_lbl.setAlignment(align | Qt.AlignVCenter)
        self.text_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.text_lbl, 1)

        self.count_lbl: QLabel | None = None
        if count is not None:
            self.count_lbl = QLabel(str(count))
            self.count_lbl.setObjectName("NbItemCount")
            self.count_lbl.setFixedHeight(20)
            self.count_lbl.setMinimumWidth(22)
            self.count_lbl.setAlignment(Qt.AlignCenter)
            self.count_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            lay.addWidget(self.count_lbl, 0, Qt.AlignVCenter)

    def set_active(self, flag: bool) -> None:
        value = "true" if flag else "false"
        for w in (self, self.icon_lbl, self.text_lbl, self.count_lbl):
            if w is None:
                continue
            w.setProperty("active", value)
            w.style().unpolish(w)
            w.style().polish(w)


class SearchSuggestPopup(QFrame):
    """Non-focus-stealing in-window live autocomplete overlay anchored below the title-bar search input."""

    entry_activated = Signal(object)  # dict describing target (note/section/tag/search)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("SearchSuggestPopup")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(0)
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("SearchSuggestList")
        self.list_widget.setFocusPolicy(Qt.NoFocus)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        lay.addWidget(self.list_widget)

    def populate(self, entries: list[dict[str, Any]]) -> None:
        self.list_widget.clear()
        for entry in entries:
            item = QListWidgetItem(entry["label"])
            item.setData(Qt.UserRole, entry)
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        rows = min(8, max(1, self.list_widget.count()))
        self.setFixedHeight(rows * 36 + 14)

    def move_selection(self, delta: int) -> None:
        cnt = self.list_widget.count()
        if cnt <= 0:
            return
        cur = self.list_widget.currentRow()
        self.list_widget.setCurrentRow((cur + delta) % cnt)

    def activate_current(self) -> bool:
        it = self.list_widget.currentItem()
        if it is None:
            return False
        payload = it.data(Qt.UserRole)
        if payload:
            self.entry_activated.emit(payload)
            return True
        return False

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        payload = item.data(Qt.UserRole)
        if payload:
            self.entry_activated.emit(payload)


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------
class NotebookMessengerWindow(QMainWindow):
    """Main application window for MOUSSAHAMDI Notebook 1.8.5 Gold."""

    closed = Signal()

    def __init__(
        self,
        service: NoteService,
        lang: str | None = None,
        theme: str | None = None,
        scheme: str | None = None,
    ):
        super().__init__()
        self.service = service
        saved_lang = lang or service.get_setting("lang", "ar")
        saved_theme = theme or service.get_setting("theme", "light")
        saved_scheme = normalize_scheme(scheme or service.get_setting("scheme", "white"))
        if scheme is None and saved_theme == "dark" and saved_scheme == "white":
            saved_scheme = "black"

        self.i18n = I18n(saved_lang)
        self.scheme = saved_scheme
        self.theme = "dark" if saved_scheme == "black" else "light"

        self.current_view: str = "forum"  # "forum" | "section" | "note" | "favorites" | "tag"
        self.current_category_id: int | None = None
        self.current_section_id: int | None = None
        self.current_note_id: int | None = None
        self.current_fav_list_id: int | None = None
        self.current_tag: str | None = None
        self.current_page: int = 1
        self.filter_mode: str = "all"
        self.selected_note_types: set[str] = set()

        # v1.4.0 browser-style tabs in bottom taskbar, comment multi-selection/editing, & audio controller
        self._open_items: list[dict[str, Any]] = []
        self._active_tab_idx: int = 0
        self._next_tab_id: int = 1
        self._restoring_tabs: bool = False
        self._selected_comment_ids: set[int] = set()
        self._comment_rows_order: list[dict[str, Any]] = []
        self._comment_card_widgets: dict[int, tuple[QFrame, QCheckBox]] = {}
        self._last_selected_comment_idx: int | None = None
        self._editing_comment_id: int | None = None
        self._comment_sel_bar: QFrame | None = None
        self._comment_sel_lbl: QLabel | None = None
        self._comment_sel_copy_btn: QPushButton | None = None
        self._comment_ed: QTextEdit | None = None
        self._comment_icon_cb: QComboBox | None = None
        self._fav_max_inline: int = -1
        self._last_stats_summary: str = ""
        self._audio_widgets: list[AudioClipWidget] = []
        self._recording_target: tuple[str, int, int | None] | None = None
        self._active_rec_btn: QPushButton | None = None
        self._collapsed_section_ids: set[int] = self._load_collapsed_sections()
        self._category_widgets: dict[int, tuple[QFrame, QPushButton, QWidget | None]] = {}

        pause_typing = service.get_setting("audio_pause_on_typing", "1") != "0"
        try:
            saved_vol = max(0.0, min(1.0, float(service.get_setting("audio_volume", "0.9"))))
        except (TypeError, ValueError):
            saved_vol = 0.9
        self._radio_seeking: bool = False
        self._radio_last_error: str = ""
        self.audio = AudioController(self, pause_on_typing=pause_typing, volume=saved_vol)
        self.audio.playback_changed.connect(self._on_audio_playback_changed)
        self.audio.position_changed.connect(self._on_audio_position_changed)
        self.audio.queue_changed.connect(self._on_audio_queue_changed)
        self.audio.playback_error.connect(self._on_audio_playback_error)
        self.audio.volume_changed.connect(self._on_audio_volume_changed)
        self.audio.duration_discovered.connect(self._on_audio_duration_discovered)
        self.audio.recording_state_changed.connect(self._on_recording_state_changed)
        self.audio.recording_finished.connect(self._on_recording_finished)
        self.audio.recording_error.connect(self._on_recording_error)

        self._closing = False
        self._sidebar_forced: bool | None = None  # None = auto (collapse on narrow windows)
        self._layout_signature: tuple[int, int] = (0, 0)
        self._relayout_timer = QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(140)
        self._relayout_timer.timeout.connect(self._on_relayout_timeout)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(130)
        self._search_timer.timeout.connect(self._run_inline_search)

        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_QuitOnClose, True)
        self.setWindowTitle(__full_title__)
        icon = load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1160, 780)
        self.setMinimumSize(720, 520)

        shell = make_window_shell(self, surface="main")
        self._shell = shell
        self.setCentralWidget(shell)
        root = QVBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Branded Emerald & Gold Facebook-style title bar:
        #    [App Icon] [Golden Wordmark] | [⭐ Favorites] [＋ Add] [📻 Radio] | [══ Expanding Search ══] | [📌 ─ ☐ ✕]
        self.title_bar = MessengerTitleBar(self, show_max_min=True, show_ontop=True, branded=True, parent=shell)
        self.title_bar.ontop_toggled.connect(self._on_ontop_toggled)

        # 1a. Essential action icons — Favorites, Add Note, Calendar, Radio, Prominent USB Sync
        self._fav_bar_host = QWidget()
        self._fav_bar_lay = QHBoxLayout(self._fav_bar_host)
        self._fav_bar_lay.setContentsMargins(0, 0, 0, 0)
        self._fav_bar_lay.setSpacing(6)

        self.btn_favorites_menu = self._make_title_action_btn("🗂️")
        self.btn_favorites_menu.clicked.connect(self._on_favorites_menu)
        self._fav_bar_lay.addWidget(self.btn_favorites_menu)

        self.btn_title_add = self._make_title_action_btn("📝")
        self.btn_title_add.setProperty("active", "true")
        self.btn_title_add.setFixedSize(36, 34)
        self.btn_title_add.setMenu(self._build_title_add_menu())
        self.btn_add_note = self.btn_title_add  # backward-compatible alias
        self._fav_bar_lay.addWidget(self.btn_title_add)

        self.btn_calendar = self._make_title_action_btn("📅")
        self.btn_calendar.clicked.connect(self._on_open_calendar)
        self._fav_bar_lay.addWidget(self.btn_calendar)

        self.btn_title_radio = self._make_title_action_btn("📻")
        self.btn_title_radio.clicked.connect(self._on_toggle_radio_bar)
        self._fav_bar_lay.addWidget(self.btn_title_radio)

        self.btn_title_usb_sync = self._make_title_action_btn("🔄")
        self.btn_title_usb_sync.clicked.connect(self._on_open_usb_sync)
        self._fav_bar_lay.addWidget(self.btn_title_usb_sync)

        self.title_bar.set_favorites_widget(self._fav_bar_host)

        # 1b. Expanding Facebook-style live-autocomplete search bar (fills full span to window controls)
        self._title_search_wrap = QWidget()
        self._title_search_wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        tsl = QHBoxLayout(self._title_search_wrap)
        tsl.setContentsMargins(0, 0, 0, 0)
        tsl.setSpacing(4)
        self.title_search_input = QLineEdit()
        self.title_search_input.setObjectName("TitleSearchInput")
        self.title_search_input.setFixedHeight(34)
        self.title_search_input.setMinimumWidth(140)
        self.title_search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.title_search_input.setClearButtonEnabled(True)
        self.title_search_input.textChanged.connect(self._on_inline_search_text_changed)
        self.title_search_input.installEventFilter(self)
        tsl.addWidget(self.title_search_input, 1)
        self.title_bar.set_center_widget(self._title_search_wrap)

        self._search_popup = SearchSuggestPopup(shell)
        self._search_popup.entry_activated.connect(self._on_search_suggestion_chosen)
        self._search_popup.hide()

        root.addWidget(self.title_bar)

        # 1c. Primary 4-Hub Switcher Bar in exact Desktop order:
        #     1. Written Notes (First / Default) -> 2. Photos -> 3. Videos (8s Reels) -> 4. Radio
        self.active_hub: str = "notes"
        self.hub_bar = QFrame()
        self.hub_bar.setObjectName("ControlStrip")
        hub_lay = QHBoxLayout(self.hub_bar)
        hub_lay.setContentsMargins(12, 5, 12, 5)
        hub_lay.setSpacing(8)
        self._hub_buttons: dict[str, QPushButton] = {}
        for h_key in ("notes", "photos", "videos", "radio"):
            b = QPushButton("")
            b.setObjectName("ToggleChip")
            b.setCheckable(True)
            b.setChecked(h_key == "notes")
            b.setFixedHeight(32)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=h_key: self.set_active_hub(k))
            self._hub_buttons[h_key] = b
            hub_lay.addWidget(b)
        self.btn_hub_notes = self._hub_buttons["notes"]
        self.btn_hub_photos = self._hub_buttons["photos"]
        self.btn_hub_videos = self._hub_buttons["videos"]
        self.btn_hub_radio = self._hub_buttons["radio"]
        hub_lay.addStretch(1)

        # Prominent Add Buttons for Written Notes (highlighted NbPrimaryBtn)
        self._notes_add_bar = QWidget()
        nab_lay = QHBoxLayout(self._notes_add_bar)
        nab_lay.setContentsMargins(0, 0, 0, 0)
        nab_lay.setSpacing(6)
        self.btn_notes_add_note = QPushButton("")
        self.btn_notes_add_note.setObjectName("NbPrimaryBtn")
        self.btn_notes_add_note.setFixedHeight(32)
        self.btn_notes_add_note.setCursor(Qt.PointingHandCursor)
        self.btn_notes_add_note.setMenu(self._build_new_note_menu())
        nab_lay.addWidget(self.btn_notes_add_note)

        self.btn_notes_add_section = QPushButton("")
        self.btn_notes_add_section.setObjectName("NbPrimaryBtn")
        self.btn_notes_add_section.setFixedHeight(32)
        self.btn_notes_add_section.setCursor(Qt.PointingHandCursor)
        self.btn_notes_add_section.clicked.connect(self._on_add_section)
        nab_lay.addWidget(self.btn_notes_add_section)
        hub_lay.addWidget(self._notes_add_bar)

        # Quick 4-Theme Swatch Switcher (White | Warm Red | Antique Paper Brown | Black)
        self._theme_swatch_btns: dict[str, QPushButton] = {}
        swatch_colors = {
            "white": ("#FFFFFF", "#CBD4E1"),
            "red": ("#E58A7E", "#A63B32"),
            "brown": ("#E8D5B0", "#7C4D24"),
            "black": ("#13151A", "#60A5FA"),
        }
        for sc_key in SUPPORTED_SCHEMES:
            fill_c, ring_c = swatch_colors[sc_key]
            sb_btn = QPushButton("")
            sb_btn.setCheckable(True)
            sb_btn.setChecked(self.scheme == sc_key)
            sb_btn.setFixedSize(22, 22)
            sb_btn.setCursor(Qt.PointingHandCursor)
            sb_btn.setStyleSheet(
                f"QPushButton {{ background:{fill_c}; border:2px solid {ring_c}; border-radius:11px; padding:0px; }}"
                f"QPushButton:checked {{ border:3px solid {ring_c}; }}"
            )
            sb_btn.clicked.connect(lambda _=False, k=sc_key: self._set_scheme_direct(k))
            self._theme_swatch_btns[sc_key] = sb_btn
            hub_lay.addWidget(sb_btn)

        root.addWidget(self.hub_bar)

        # 2. Body: sidebar + content card
        body = QHBoxLayout()
        body.setContentsMargins(10, 8, 10, 8)
        body.setSpacing(10)
        root.addLayout(body, 1)

        self.sidebar = self._build_sidebar()
        body.addWidget(self.sidebar)

        self.content_card = QFrame()
        self.content_card.setObjectName("NbContent")
        card = QVBoxLayout(self.content_card)
        card.setContentsMargins(0, 0, 0, 0)
        card.setSpacing(0)
        body.addWidget(self.content_card, 1)

        self.hub_stack = QStackedWidget()
        card.addWidget(self.hub_stack, 1)

        # Hub 0: Classic Written Notes Workspace (Forum / Sections / Notes / Favorites / Tags)
        self._notes_hub_page = QWidget()
        notes_card = QVBoxLayout(self._notes_hub_page)
        notes_card.setContentsMargins(0, 0, 0, 0)
        notes_card.setSpacing(0)

        # 2a. Contextual top bar (note-type filter chips in Section view + contextual actions; hidden on Home)
        self.top_bar = QFrame()
        self.top_bar.setObjectName("NbTopBar")
        top_lay = QHBoxLayout(self.top_bar)
        top_lay.setContentsMargins(12, 5, 12, 5)
        top_lay.setSpacing(6)

        # Single-line multi-select note-type filter chips (visible inline inside Section view next to Edit Section)
        self.type_filter_bar = QWidget()
        tf_outer = QHBoxLayout(self.type_filter_bar)
        tf_outer.setContentsMargins(0, 0, 0, 0)
        tf_outer.setSpacing(0)
        self._type_chip_strip = HorizontalChipStrip(spacing=6, row_height=34, show_arrows=True)
        self.btn_type_all = QPushButton("")
        self.btn_type_all.setObjectName("ToggleChip")
        self.btn_type_all.setFixedHeight(28)
        self.btn_type_all.setCheckable(True)
        self.btn_type_all.setChecked(True)
        self.btn_type_all.setCursor(Qt.PointingHandCursor)
        self.btn_type_all.clicked.connect(lambda: self.set_note_type_filters(None))
        self._type_chip_strip.add_widget(self.btn_type_all)
        self._type_filter_btns: dict[str, QPushButton] = {}
        self._type_chip_strip.add_widget(self._make_type_chip("voice"))
        for nt_key in NOTE_TYPES:
            self._type_chip_strip.add_widget(self._make_type_chip(nt_key))
        tf_outer.addWidget(self._type_chip_strip, 1)
        self.type_filter_bar.setVisible(False)
        top_lay.addWidget(self.type_filter_bar, 1)

        self._top_bar_spacer = QWidget()
        self._top_bar_spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_lay.addWidget(self._top_bar_spacer, 1)

        self._top_actions_host = QWidget()
        self._top_actions_lay = QHBoxLayout(self._top_actions_host)
        self._top_actions_lay.setContentsMargins(0, 0, 0, 0)
        self._top_actions_lay.setSpacing(4)
        self._top_actions_host.setVisible(False)
        top_lay.addWidget(self._top_actions_host)

        self.top_bar.setVisible(False)
        notes_card.addWidget(self.top_bar)

        # 2d. Scrollable page
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._content_host = QWidget()
        self._content_host.setMaximumWidth(CONTENT_MAX_WIDTH)
        self._content_lay = QVBoxLayout(self._content_host)
        self._content_lay.setContentsMargins(12, 6, 12, 12)
        self._content_lay.setSpacing(10)
        self.scroll.setWidget(self._content_host)
        notes_card.addWidget(self.scroll, 1)

        # 2e. Pagination strip
        self.page_bar = QFrame()
        self.page_bar.setObjectName("ControlStrip")
        pl = QHBoxLayout(self.page_bar)
        pl.setContentsMargins(14, 8, 14, 8)
        self.btn_prev_page = QPushButton("")
        self.btn_prev_page.setObjectName("SecondaryBtn")
        self.btn_prev_page.setCursor(Qt.PointingHandCursor)
        self.btn_prev_page.clicked.connect(lambda: self._change_page(-1))
        pl.addWidget(self.btn_prev_page)
        self.page_lbl = QLabel("")
        self.page_lbl.setObjectName("StatusText")
        self.page_lbl.setAlignment(Qt.AlignCenter)
        pl.addWidget(self.page_lbl, 1)
        self.btn_next_page = QPushButton("")
        self.btn_next_page.setObjectName("SecondaryBtn")
        self.btn_next_page.setCursor(Qt.PointingHandCursor)
        self.btn_next_page.clicked.connect(lambda: self._change_page(1))
        pl.addWidget(self.btn_next_page)
        self.page_bar.setVisible(False)
        notes_card.addWidget(self.page_bar)

        self.hub_stack.addWidget(self._notes_hub_page)

        # Hub 1: Photo Album, Document Scanner & Visual Properties
        self.photo_album_view = PhotoAlbumView(self.service, self.i18n, parent=self)
        self.photo_album_view.open_note_requested.connect(self._open_note_from_hub)
        self.photo_album_view.data_changed.connect(self._on_media_hub_data_changed)
        self.hub_stack.addWidget(self.photo_album_view)

        # Hub 2: 8-Second Video Note Reels
        self.video_reels_view = VideoReelsView(self.service, self.i18n, parent=self)
        self.video_reels_view.open_note_requested.connect(self._open_note_from_hub)
        self.video_reels_view.data_changed.connect(self._on_media_hub_data_changed)
        self.hub_stack.addWidget(self.video_reels_view)

        # Hub 3: Radio & Second-by-Second Timestamp Markers
        self.radio_markers_view = RadioMarkersView(self.service, self.audio, self.i18n, parent=self)
        self.radio_markers_view.open_note_requested.connect(self._open_note_from_hub)
        self.radio_markers_view.quick_record_requested.connect(self._on_open_quick_voice)
        self.radio_markers_view.data_changed.connect(self._on_media_hub_data_changed)
        self.hub_stack.addWidget(self.radio_markers_view)

        # 3. Dockable Sequential Audio Radio Player Bar (above bottom taskbar)
        self.radio_bar = self._build_radio_bar()
        self.radio_bar.setVisible(False)
        root.addWidget(self.radio_bar)

        # 4. Bottom Browser-style Tabs Bar (all utility tools are merged into the sidebar gear ⚙️)
        self.status_bar = self._build_taskbar_status_bar()
        root.addWidget(self.status_bar)

        # Hidden synced combos kept for backward compatibility with tests/automation
        self.scheme_combo = QComboBox(self)
        for sc in SUPPORTED_SCHEMES:
            self.scheme_combo.addItem(scheme_label(sc, self.i18n.lang), sc)
        self.scheme_combo.setCurrentIndex(max(0, self.scheme_combo.findData(self.scheme)))
        self.scheme_combo.currentIndexChanged.connect(self._on_scheme_changed)
        self.scheme_combo.hide()

        self.lang_combo = QComboBox(self)
        for lg in SUPPORTED_LANGS:
            self.lang_combo.addItem(LANG_LABELS[lg], lg)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.i18n.lang)))
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        self.lang_combo.hide()

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_inline_search)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._on_add_note)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._on_open_palette)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._on_toggle_sidebar)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=lambda: self.new_tab())
        QShortcut(QKeySequence("Ctrl+W"), self, activated=lambda: self.close_tab(self._active_tab_idx))
        QShortcut(QKeySequence("F11"), self, activated=lambda: self.title_bar.toggle_maximize(use_full_screen_bounds=True))

        self._apply_sidebar_visibility()
        self._apply_ui_chrome()
        if not self._restore_open_tabs():
            self._register_open_item("forum", None, "🏠", self.i18n.t("breadcrumb_home"))
            self.reload()

    # ------------------------------------------------------------------
    # Microsoft Edge-style vertical Icon Rail
    # ------------------------------------------------------------------
    @staticmethod
    def _make_title_action_btn(icon: str) -> QPushButton:
        b = QPushButton(icon)
        b.setObjectName("TitleActionBtn")
        b.setFixedSize(34, 34)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b.setProperty("active", "false")
        return b

    @staticmethod
    def _make_rail_btn(icon: str, *, primary: bool = False) -> QPushButton:
        b = QPushButton(icon)
        b.setObjectName("EdgeRailPrimaryBtn" if primary else "EdgeRailBtn")
        b.setFixedSize(36, 36)
        b.setCursor(Qt.PointingHandCursor)
        b.setProperty("active", "false")
        return b

    @staticmethod
    def _set_btn_active(btn: QPushButton, active: bool) -> None:
        flag = "true" if active else "false"
        if btn.property("active") != flag:
            btn.setProperty("active", flag)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _make_sidebar_row_button(self, icon: str, text: str, object_name: str, height: int = 38) -> tuple[QPushButton, QLabel, ElidedLabel]:
        """Build a compact icon-only sidebar button (full text shown via tooltip on hover)."""
        btn = QPushButton("")
        btn.setObjectName(object_name)
        btn.setFixedSize(38, height)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setProperty("active", "false")
        lay = QHBoxLayout(btn)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        ic_lbl = QLabel(icon)
        ic_lbl.setObjectName("NbItemIcon")
        ic_lbl.setAlignment(Qt.AlignCenter)
        ic_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay.addWidget(ic_lbl, 1)
        tx_lbl = ElidedLabel(text)
        tx_lbl.setObjectName("NbItemText")
        tx_lbl.setVisible(False)
        tx_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        return btn, ic_lbl, tx_lbl

    def _build_sidebar(self) -> QFrame:
        """Compact icons-only vertical tabs rail (New Tab, Open Tabs, USB Sync, Options)."""
        sb = QFrame()
        sb.setObjectName("NbSidebar")
        sb.setFixedWidth(SIDEBAR_WIDTH)
        v = QVBoxLayout(sb)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        v.setAlignment(Qt.AlignHCenter)

        self.btn_new_tab, self._new_tab_icon_lbl, self._new_tab_text_lbl = self._make_sidebar_row_button(
            "＋", "", "EdgeNewTabBtn", height=36
        )
        self.btn_new_tab.clicked.connect(lambda _=False: self.new_tab())
        v.addWidget(self.btn_new_tab, 0, Qt.AlignHCenter)

        sep_top = QFrame()
        sep_top.setObjectName("NbRailDivider")
        sep_top.setFixedHeight(1)
        v.addWidget(sep_top)

        self._open_items_strip = QScrollArea()
        self._open_items_strip.setObjectName("EdgeTabsScroll")
        self._open_items_strip.setWidgetResizable(True)
        self._open_items_strip.setFrameShape(QScrollArea.NoFrame)
        self._open_items_strip.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._open_tabs_host = QWidget()
        self._open_tabs_lay = QVBoxLayout(self._open_tabs_host)
        self._open_tabs_lay.setContentsMargins(0, 0, 0, 0)
        self._open_tabs_lay.setSpacing(5)
        self._open_tabs_lay.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self._open_items_strip.setWidget(self._open_tabs_host)
        v.addWidget(self._open_items_strip, 1)

        sep_bottom = QFrame()
        sep_bottom.setObjectName("NbRailDivider")
        sep_bottom.setFixedHeight(1)
        v.addWidget(sep_bottom)

        self.btn_sidebar_usb_sync, self._sidebar_sync_icon_lbl, self._sidebar_sync_text_lbl = self._make_sidebar_row_button(
            "🔄", "", "EdgeNewTabBtn", height=36
        )
        self.btn_sidebar_usb_sync.clicked.connect(self._on_open_usb_sync)
        v.addWidget(self.btn_sidebar_usb_sync, 0, Qt.AlignHCenter)

        self.btn_settings_gear, self._gear_icon_lbl, self._gear_text_lbl = self._make_sidebar_row_button(
            "⚙️", "", "EdgeOptionsBtn", height=36
        )
        self.btn_settings_gear.clicked.connect(self._on_settings_gear_menu)
        v.addWidget(self.btn_settings_gear, 0, Qt.AlignHCenter)
        return sb

    def _active_root_category_id(self) -> int | None:
        """Return the top-level category/section ID currently active (if any)."""
        if self.current_view == "forum":
            return self.current_category_id
        if self.current_view in ("section", "note") and self.current_section_id is not None:
            chain = self.service.get_section_breadcrumb(self.current_section_id)
            if chain:
                return int(chain[0]["id"])
        return None

    def _on_category_nav_context(self, btn: QPushButton, pos: QPoint, top_sec: dict[str, Any]) -> None:
        """Context menu on a main category navbar item: jump to sub-sections, open in new tab, edit/delete."""
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight)
        secs = self.service.list_sections()
        by_parent: dict[int | None, list[dict[str, Any]]] = {}
        for s in secs:
            by_parent.setdefault(s["parent_id"], []).append(s)

        def collect_kids(pid: int, seen: set[int]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for ch in by_parent.get(pid, []):
                cid = int(ch["id"])
                if cid in seen:
                    continue
                seen.add(cid)
                if ch.get("accepts_notes"):
                    out.append(ch)
                out.extend(collect_kids(cid, seen))
            return out

        top_id = int(top_sec["id"])
        if not top_sec.get("accepts_notes"):
            act_tab = menu.addAction(f"＋  {self.i18n.t('btn_open_in_new_tab')}")
            act_tab.triggered.connect(lambda _=False, cid=top_id: self.new_tab("category", cid, switch=True))
            kids = collect_kids(top_id, {top_id})
            if kids:
                menu.addSeparator()
                for k in kids:
                    act_k = menu.addAction(f"{k.get('icon', '📁')}  {k['name']} ({k.get('notes_count', 0)})")
                    act_k.triggered.connect(lambda _=False, sid=int(k["id"]): self.open_section(sid))
        else:
            act_tab = menu.addAction(f"＋  {self.i18n.t('btn_open_in_new_tab')}")
            act_tab.triggered.connect(lambda _=False, sid=top_id: self.new_tab("section", sid, switch=True))

        menu.addSeparator()
        sid = int(top_sec["id"])
        if not top_sec.get("accepts_notes"):
            is_col = self.is_section_collapsed(sid)
            act_tog = menu.addAction(
                f"{'▸' if is_col else '▾'}  {self.i18n.t('tip_expand_section' if is_col else 'tip_collapse_section')}"
            )
            act_tog.triggered.connect(lambda _=False, cid=sid: self.toggle_section_collapsed(cid))
            act_col_all = menu.addAction(f"▴  {self.i18n.t('btn_collapse_all_sections')}")
            act_col_all.triggered.connect(self.collapse_all_sections)
            act_exp_all = menu.addAction(f"▾  {self.i18n.t('btn_expand_all_sections')}")
            act_exp_all.triggered.connect(self.expand_all_sections)
            menu.addSeparator()
        act_edit = menu.addAction(f"✎  {self.i18n.t('dlg_sec_edit')}")
        act_edit.triggered.connect(lambda _=False, s=top_sec: self._on_edit_section(s))
        act_new = menu.addAction(f"🗂️  {self.i18n.t('btn_new_section')}")
        act_new.triggered.connect(self._on_add_section)
        menu.exec(btn.mapToGlobal(pos))

    def _build_taskbar_status_bar(self) -> QFrame:
        """Bottom status bar: sidebar toggle + full-width breadcrumb path (with Home) + collapsed-sidebar quick add."""
        bar = QFrame()
        bar.setObjectName("TaskbarFrame")
        bar.setFixedHeight(36)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 3, 10, 3)
        lay.setSpacing(6)

        self.btn_sidebar_toggle = QPushButton("☰")
        self.btn_sidebar_toggle.setObjectName("IconBtn")
        self.btn_sidebar_toggle.setFixedSize(28, 28)
        self.btn_sidebar_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_sidebar_toggle.clicked.connect(self._on_toggle_sidebar)
        lay.addWidget(self.btn_sidebar_toggle)

        # Notes breadcrumb path (Home › Category › Section › Note)
        self.bc_bar = QFrame()
        self.bc_bar.setObjectName("BreadcrumbBar")
        self.bc_lay = QHBoxLayout(self.bc_bar)
        self.bc_lay.setContentsMargins(0, 0, 0, 0)
        self.bc_lay.setSpacing(2)
        lay.addWidget(self.bc_bar, 1)

        self.nav_home: QPushButton | None = None
        self.btn_logo_home: QPushButton | None = None

        self.btn_quick_add = QPushButton("📝")
        self.btn_quick_add.setObjectName("EdgeRailPrimaryBtn")
        self.btn_quick_add.setFixedSize(28, 28)
        self.btn_quick_add.setCursor(Qt.PointingHandCursor)
        self.btn_quick_add.setMenu(self._build_new_note_menu())
        self.btn_quick_add.setVisible(False)
        lay.addWidget(self.btn_quick_add)
        return bar

    def _build_radio_bar(self) -> QFrame:
        """Responsive 2-row sequential Audio Radio player docked above the bottom taskbar."""
        bar = QFrame()
        bar.setObjectName("AudioRadioBar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(12, 5, 12, 5)
        outer.setSpacing(4)

        # Row 1: Radio label · LTR Transport [⏮ ▶ ⏭ ⏹] · Expanding track button · Playlist · Close
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(6)

        self.lbl_radio_hdr = QLabel("")
        self.lbl_radio_hdr.setObjectName("PanelTitle")
        self.lbl_radio_hdr.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row1.addWidget(self.lbl_radio_hdr)

        transport = QWidget()
        transport.setLayoutDirection(Qt.LeftToRight)
        transport.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        t_lay = QHBoxLayout(transport)
        t_lay.setContentsMargins(0, 0, 0, 0)
        t_lay.setSpacing(4)

        self.btn_radio_prev = self._icon_button("⏮", size=28)
        self.btn_radio_prev.clicked.connect(self._on_radio_prev)
        t_lay.addWidget(self.btn_radio_prev)

        self.btn_radio_play = QPushButton("▶")
        self.btn_radio_play.setObjectName("AudioPlayBtn")
        self.btn_radio_play.setFixedSize(30, 30)
        self.btn_radio_play.setCursor(Qt.PointingHandCursor)
        self.btn_radio_play.clicked.connect(self._on_radio_play_pause)
        t_lay.addWidget(self.btn_radio_play)

        self.btn_radio_next = self._icon_button("⏭", size=28)
        self.btn_radio_next.clicked.connect(self._on_radio_next)
        t_lay.addWidget(self.btn_radio_next)

        self.btn_radio_stop = self._icon_button("⏹", size=28)
        self.btn_radio_stop.clicked.connect(self.audio.stop)
        t_lay.addWidget(self.btn_radio_stop)
        row1.addWidget(transport)

        self.btn_radio_track = QPushButton("")
        self.btn_radio_track.setObjectName("RadioTrackBtn")
        self.btn_radio_track.setFixedHeight(28)
        self.btn_radio_track.setMinimumWidth(80)
        self.btn_radio_track.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.btn_radio_track.setCursor(Qt.PointingHandCursor)
        self.btn_radio_track.clicked.connect(self._on_radio_open_current_note)
        row1.addWidget(self.btn_radio_track, 1)

        self.btn_radio_playlist = self._icon_button("📋", size=28)
        self.btn_radio_playlist.clicked.connect(self._on_radio_playlist_menu)
        row1.addWidget(self.btn_radio_playlist)

        self.btn_radio_add_marker = self._icon_button("📌", size=28)
        self.btn_radio_add_marker.clicked.connect(self._on_radio_bar_add_marker)
        row1.addWidget(self.btn_radio_add_marker)

        self.btn_radio_export_voice = self._icon_button("📤", size=28)
        self.btn_radio_export_voice.clicked.connect(self._on_export_voice_notes)
        row1.addWidget(self.btn_radio_export_voice)

        self.btn_radio_import_voice = self._icon_button("📥", size=28)
        self.btn_radio_import_voice.clicked.connect(self._on_import_voice_notes)
        row1.addWidget(self.btn_radio_import_voice)

        self.btn_radio_close = self._icon_button("✕", size=26)
        self.btn_radio_close.clicked.connect(self._on_hide_radio_bar)
        row1.addWidget(self.btn_radio_close)
        outer.addLayout(row1)

        # Row 2: Seek progress slider · Time · Volume/Mute · Pause on typing
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(8)

        self.slider_radio_seek = SeekSlider()
        self.slider_radio_seek.setObjectName("RadioSeekSlider")
        self.slider_radio_seek.setRange(0, 0)
        self.slider_radio_seek.setMinimumWidth(100)
        self.slider_radio_seek.sliderPressed.connect(self._on_radio_seek_pressed)
        self.slider_radio_seek.sliderMoved.connect(self._on_radio_seek_moved)
        self.slider_radio_seek.sliderReleased.connect(self._on_radio_seek_released)
        self.slider_radio_seek.seek_requested.connect(self._on_radio_seek_clicked)
        row2.addWidget(self.slider_radio_seek, 1)

        self.lbl_radio_time = QLabel("00:00 / 00:00")
        self.lbl_radio_time.setObjectName("StickyTime")
        self.lbl_radio_time.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        row2.addWidget(self.lbl_radio_time)

        vol_wrap = QWidget()
        vol_wrap.setLayoutDirection(Qt.LeftToRight)
        vol_wrap.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        v_lay = QHBoxLayout(vol_wrap)
        v_lay.setContentsMargins(0, 0, 0, 0)
        v_lay.setSpacing(4)
        self.btn_radio_mute = self._icon_button("🔊", size=24)
        self.btn_radio_mute.clicked.connect(self.audio.toggle_mute)
        v_lay.addWidget(self.btn_radio_mute)
        self.slider_radio_vol = SeekSlider()
        self.slider_radio_vol.setObjectName("RadioVolSlider")
        self.slider_radio_vol.setRange(0, 100)
        self.slider_radio_vol.setValue(int(round(self.audio.volume * 100)))
        self.slider_radio_vol.setFixedWidth(64)
        self.slider_radio_vol.valueChanged.connect(self._on_radio_volume_slider)
        v_lay.addWidget(self.slider_radio_vol)
        row2.addWidget(vol_wrap)

        self.chk_pause_on_typing = QCheckBox("")
        self.chk_pause_on_typing.setChecked(self.audio.pause_on_typing)
        self.chk_pause_on_typing.toggled.connect(self._on_pause_on_typing_toggled)
        row2.addWidget(self.chk_pause_on_typing)
        outer.addLayout(row2)
        return bar

    def _build_new_note_menu(self) -> QMenu:
        """One action per note type; labels are (re)translated in `_apply_ui_chrome`."""
        menu = QMenu(self)
        self._quick_add_note_actions = []
        for nt_key in NOTE_TYPES:
            act = menu.addAction(NOTE_TYPE_ICONS[nt_key])
            act.triggered.connect(lambda _=False, nt=nt_key: self._on_add_note(nt))
            self._quick_add_note_actions.append((act, nt_key))
        return menu

    def _build_title_add_menu(self) -> QMenu:
        """Quick-create menu for the title bar Add icon: all note types + section + favorites."""
        menu = QMenu(self)
        self._title_add_note_actions = []
        for nt_key in NOTE_TYPES:
            act = menu.addAction(NOTE_TYPE_ICONS[nt_key])
            act.triggered.connect(lambda _=False, nt=nt_key: self._on_add_note(nt))
            self._title_add_note_actions.append((act, nt_key))
        menu.addSeparator()
        self._act_title_add_section = menu.addAction("🗂️")
        self._act_title_add_section.triggered.connect(self._on_add_section)
        self._act_title_add_fav_folder = menu.addAction("📁")
        self._act_title_add_fav_folder.triggered.connect(lambda _=False: self._on_create_favorite_folder())
        self._act_title_add_fav = menu.addAction("📄")
        self._act_title_add_fav.triggered.connect(lambda _=False: self._on_create_favorite_list())
        return menu

    def _rebuild_sidebar_tree(self) -> None:
        """Hook kept for callers; navigation lives in the bottom breadcrumb & vertical tabs sidebar."""
        return

    def _apply_sidebar_visibility(self) -> None:
        if self._sidebar_forced is None:
            visible = self.width() >= AUTO_COLLAPSE_BELOW
        else:
            visible = self._sidebar_forced
        self.sidebar.setVisible(visible)
        self.btn_quick_add.setVisible(not visible)

    def _on_toggle_sidebar(self) -> None:
        self._sidebar_forced = self.sidebar.isHidden()
        self._apply_sidebar_visibility()
        self._schedule_relayout()

    # ------------------------------------------------------------------
    # Theme, language & filters
    # ------------------------------------------------------------------
    def _make_type_chip(self, nt_key: str) -> QPushButton:
        b = QPushButton("")
        b.setObjectName("ToggleChip")
        b.setFixedHeight(28)
        b.setCheckable(True)
        b.setChecked(False)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, nt=nt_key: self._on_type_filter_toggled(nt))
        self._type_filter_btns[nt_key] = b
        return b

    def _apply_ui_chrome(self) -> None:
        direction = Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight
        apply_app_layout_direction(self.i18n.is_rtl)
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(self.theme, rtl=self.i18n.is_rtl, scheme=self.scheme))

        self.title_bar.set_title(self.i18n.t("app_title"), badge="")
        self.title_bar.apply_direction(
            self.i18n.is_rtl,
            min_tip=self.i18n.t("win_min"),
            max_tip=self.i18n.t("win_max"),
            close_tip=self.i18n.t("win_close"),
            ontop_tip=self.i18n.t("win_ontop"),
        )
        self.btn_title_add.setToolTip(self.i18n.t("btn_new_note").lstrip("+ ").strip())
        self.btn_calendar.setToolTip(self.i18n.t("btn_open_calendar"))
        self.btn_title_radio.setToolTip(self.i18n.t("btn_radio"))
        self.btn_title_usb_sync.setToolTip(self.i18n.t("tip_usb_sync"))
        for act, nt_key in getattr(self, "_title_add_note_actions", ()):
            act.setText(self.i18n.t(f"type_filter_{nt_key}"))
        if hasattr(self, "_act_title_add_section"):
            self._act_title_add_section.setText(f"🗂️  {self.i18n.t('btn_new_section')}")
        if hasattr(self, "_act_title_add_fav_folder"):
            self._act_title_add_fav_folder.setText(self.i18n.t("btn_new_favorite_folder"))
        if hasattr(self, "_act_title_add_fav"):
            self._act_title_add_fav.setText(self.i18n.t("btn_new_favorite_page"))
        self._sync_radio_btn_active()

        # Edge-style vertical tabs sidebar chrome (explicitly direction-aware RTL/LTR)
        self.sidebar.setLayoutDirection(direction)
        self.btn_new_tab.setLayoutDirection(direction)
        self._new_tab_text_lbl.setText(self.i18n.t("btn_new_tab_short"))
        self._new_tab_text_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
        self.btn_new_tab.setToolTip(self.i18n.t("btn_new_tab"))
        self.btn_sidebar_usb_sync.setLayoutDirection(direction)
        sync_lbl = self.i18n.t("btn_usb_sync").replace("🔄", "").strip()
        self._sidebar_sync_text_lbl.setText(sync_lbl)
        self._sidebar_sync_text_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
        self.btn_sidebar_usb_sync.setToolTip(self.i18n.t("tip_usb_sync"))
        self.btn_settings_gear.setLayoutDirection(direction)
        self._gear_text_lbl.setText(self.i18n.t("btn_settings_tools"))
        self._gear_text_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
        gear_tip = self.i18n.t("btn_settings_tools")
        if self._last_stats_summary:
            gear_tip = f"{gear_tip}\n{self._last_stats_summary}"
        self.btn_settings_gear.setToolTip(gear_tip)
        self._apply_window_pattern()
        self.btn_prev_page.setText(self.i18n.t("page_prev"))
        self.btn_next_page.setText(self.i18n.t("page_next"))

        # Primary 4-Hub Bar labels (Order: Written Notes -> Photos -> Videos -> Radio)
        self.hub_bar.setLayoutDirection(direction)
        self.btn_hub_notes.setText(f"📝  {self.i18n.t('hub_notes')}")
        self.btn_hub_photos.setText(f"🖼️  {self.i18n.t('hub_photos')}")
        self.btn_hub_videos.setText(f"🎬  {self.i18n.t('hub_videos')}")
        self.btn_hub_radio.setText(f"📻  {self.i18n.t('hub_radio')}")
        self.btn_notes_add_note.setText(f"＋  {self.i18n.t('btn_new_note').lstrip('+ ').strip()}")
        self.btn_notes_add_section.setText(f"＋  {self.i18n.t('btn_new_section').lstrip('+ ').strip()}")
        self._notes_add_bar.setVisible(self.active_hub == "notes")
        for sc_key, sb_btn in self._theme_swatch_btns.items():
            sb_btn.setChecked(self.scheme == sc_key)
            sb_btn.setToolTip(scheme_label(sc_key, self.i18n.lang))
        self.photo_album_view.apply_i18n(self.i18n)
        self.video_reels_view.apply_i18n(self.i18n)
        self.radio_markers_view.apply_i18n(self.i18n)
        if hasattr(self, "btn_radio_add_marker"):
            self.btn_radio_add_marker.setToolTip(self.i18n.t("tip_radio_add_marker"))

        # Radio bar texts
        self.lbl_radio_hdr.setText(self.i18n.t("radio_short_title"))
        self.lbl_radio_hdr.setToolTip(self.i18n.t("radio_title"))
        self.btn_radio_prev.setToolTip(self.i18n.t("tip_radio_prev"))
        self.btn_radio_next.setToolTip(self.i18n.t("tip_radio_next"))
        self.btn_radio_play.setToolTip(self.i18n.t("tip_audio_play"))
        self.btn_radio_stop.setToolTip(self.i18n.t("tip_radio_stop"))
        self.btn_radio_track.setToolTip(self.i18n.t("tip_radio_open_note"))
        self.btn_radio_playlist.setToolTip(self.i18n.t("tip_radio_playlist"))
        self.btn_radio_export_voice.setToolTip(self.i18n.t("btn_export_voice_notes"))
        self.btn_radio_import_voice.setToolTip(self.i18n.t("btn_import_voice_notes"))
        self.slider_radio_seek.setToolTip(self.i18n.t("tip_radio_seek"))
        self.btn_radio_mute.setToolTip(self.i18n.t("tip_radio_mute"))
        self.slider_radio_vol.setToolTip(self.i18n.t("tip_radio_volume"))
        self.chk_pause_on_typing.setText(self.i18n.t("chk_pause_on_typing"))
        self._refresh_radio_bar_state()

        self.btn_sidebar_toggle.setToolTip(self.i18n.t("tip_toggle_sidebar"))
        self.title_search_input.setPlaceholderText(f"🔍  {self.i18n.t('title_search_ph')}")
        self.title_search_input.setAlignment(self._abs_align)
        spal = self.title_search_input.palette()
        spal.setColor(QPalette.PlaceholderText, QColor(get_palette(self.theme, self.scheme).text_muted))
        self.title_search_input.setPalette(spal)
        self._search_popup.setLayoutDirection(direction)
        self.btn_quick_add.setToolTip(self.i18n.t("btn_new_note"))

        self.btn_type_all.setText(self.i18n.t("type_filter_all"))
        for nt_key, btn in self._type_filter_btns.items():
            btn.setText(self.i18n.t(f"type_filter_{nt_key}"))
        if hasattr(self, "_act_quick_voice_new"):
            self._act_quick_voice_new.setText(self.i18n.t("btn_quick_voice_note"))
        for act, nt_key in getattr(self, "_quick_add_note_actions", ()):
            act.setText(self.i18n.t(f"type_filter_{nt_key}"))

        self.scheme_combo.blockSignals(True)
        for i, sc in enumerate(SUPPORTED_SCHEMES):
            self.scheme_combo.setItemText(i, scheme_label(sc, self.i18n.lang))
        self.scheme_combo.setCurrentIndex(max(0, self.scheme_combo.findData(self.scheme)))
        self.scheme_combo.blockSignals(False)

        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.i18n.lang)))
        self.lang_combo.blockSignals(False)

        # Keep Home tab label & New Tab button tooltip translated
        if hasattr(self, "btn_new_tab"):
            self.btn_new_tab.setToolTip(self.i18n.t("btn_new_tab"))
        for it in self._open_items:
            if it["kind"] == "forum":
                home_lbl = self.i18n.t("breadcrumb_home")
                it["label"] = home_lbl
                it["full_label"] = home_lbl
        self._rebuild_favorites_bar()
        self._refresh_open_items_bar()

    @staticmethod
    def _set_nav_text(item: SidebarItem, label: str) -> None:
        """Nav labels in i18n carry a leading emoji ("📅 Calendar") — it is shown by the item's icon slot."""
        parts = label.split(" ", 1)
        if len(parts) == 2 and not parts[0].isalnum():
            item.icon_lbl.setText(parts[0])
            label = parts[1]
        item.text_lbl.setText(label)
        item.setToolTip(label)

    def _on_scheme_changed(self) -> None:
        self.scheme = normalize_scheme(self.scheme_combo.currentData())
        self.theme = "dark" if self.scheme == "black" else "light"
        self.service.set_setting("scheme", self.scheme)
        self.service.set_setting("theme", self.theme)
        self._apply_ui_chrome()
        self.reload()

    def _on_toggle_theme(self) -> None:
        next_scheme = "white" if self.scheme == "black" or self.theme == "dark" else "black"
        self._set_scheme_direct(next_scheme)

    def _on_lang_changed(self) -> None:
        lg = str(self.lang_combo.currentData() or "ar")
        self.i18n.set_lang(lg)
        self.service.set_setting("lang", lg)
        self._apply_ui_chrome()
        self.reload()

    def _on_ontop_toggled(self, checked: bool) -> None:
        if not set_window_always_on_top(self, bool(checked)):
            self.title_bar.set_ontop_checked(not bool(checked))

    def set_note_type_filters(self, types: list[str] | set[str] | None) -> None:
        if not types:
            self.selected_note_types = set()
        else:
            self.selected_note_types = {str(t).strip().lower() for t in types if str(t).strip().lower() in self._type_filter_btns}
        self.btn_type_all.setChecked(len(self.selected_note_types) == 0)
        for k, b in self._type_filter_btns.items():
            b.setChecked(k in self.selected_note_types)
        self.current_page = 1
        self._save_active_tab_state()
        self._save_open_tabs()
        self.reload()

    def _on_type_filter_toggled(self, nt_key: str) -> None:
        if nt_key in self.selected_note_types:
            self.selected_note_types.remove(nt_key)
        else:
            self.selected_note_types.add(nt_key)
        self.btn_type_all.setChecked(len(self.selected_note_types) == 0)
        for k, b in self._type_filter_btns.items():
            b.setChecked(k in self.selected_note_types)
        self.current_page = 1
        self._save_active_tab_state()
        self._save_open_tabs()
        self.reload()

    # ------------------------------------------------------------------
    # Responsive layout
    # ------------------------------------------------------------------
    def _content_width(self) -> int:
        side = 0 if self.sidebar.isHidden() else SIDEBAR_WIDTH + 10
        return min(CONTENT_MAX_WIDTH, max(320, self.width() - side - 20 - 32))

    def _section_columns(self) -> int:
        return max(1, min(3, self._content_width() // 360))

    def _note_columns(self) -> int:
        return max(1, min(2, self._content_width() // 470))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self._apply_sidebar_visibility()
            if hasattr(self, "_search_popup") and self._search_popup.isVisible():
                self._position_search_popup()
            self._schedule_relayout()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if hasattr(self, "_search_popup") and self._search_popup.isVisible():
            self._position_search_popup()

    def mousePressEvent(self, event) -> None:
        if hasattr(self, "_search_popup") and self._search_popup.isVisible():
            pos_shell = self._shell.mapFromGlobal(event.globalPosition().toPoint())
            in_popup = self._search_popup.geometry().contains(pos_shell)
            in_input = QRect(
                self.title_search_input.mapTo(self._shell, QPoint(0, 0)),
                self.title_search_input.size(),
            ).contains(pos_shell)
            if not in_popup and not in_input:
                self._search_timer.stop()
                self._search_popup.hide()
        super().mousePressEvent(event)

    def eventFilter(self, obj, event) -> bool:
        if obj is getattr(self, "title_search_input", None):
            et = event.type()
            if et == QEvent.FocusIn:
                reason = event.reason() if hasattr(event, "reason") else Qt.OtherFocusReason
                if (
                    reason not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason)
                    and self.title_search_input.text().strip()
                    and not self._search_popup.isVisible()
                ):
                    self._run_inline_search()
            elif et == QEvent.FocusOut:
                self._search_timer.stop()
                QTimer.singleShot(140, self, self._maybe_hide_search_popup)
            elif et == QEvent.KeyPress:
                key = event.key()
                if key == Qt.Key_Down and self._search_popup.isVisible():
                    self._search_popup.move_selection(1)
                    return True
                if key == Qt.Key_Up and self._search_popup.isVisible():
                    self._search_popup.move_selection(-1)
                    return True
                if key in (Qt.Key_Return, Qt.Key_Enter):
                    if self._search_popup.isVisible() and self._search_popup.activate_current():
                        return True
                    q = self.title_search_input.text().strip()
                    if q:
                        self._run_inline_search()
                        return True
                if key == Qt.Key_Escape:
                    self._search_timer.stop()
                    self._search_popup.hide()
                    self.title_search_input.clearFocus()
                    return True
        return super().eventFilter(obj, event)

    def _schedule_relayout(self) -> None:
        if self.current_view in ("forum", "section", "tag") and self._layout_signature != (
            self._section_columns(), self._note_columns()
        ):
            self._relayout_timer.start()

    def _on_relayout_timeout(self) -> None:
        if self._closing:
            return
        if self.current_view in ("forum", "section", "tag") and self._layout_signature != (
            self._section_columns(), self._note_columns()
        ):
            self.reload()

    def closeEvent(self, event) -> None:
        """Persist open tabs and stop pending debounced work/audio cleanly before close."""
        self._save_active_tab_state()
        self._save_open_tabs()
        self._closing = True
        self._relayout_timer.stop()
        self._search_timer.stop()
        if hasattr(self, "_search_popup"):
            self._search_popup.hide()
        if hasattr(self, "video_reels_view"):
            self.video_reels_view.set_active(False)
        if hasattr(self, "audio"):
            self.audio.cleanup()
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit()

    # ------------------------------------------------------------------
    # Inline live search in title bar
    # ------------------------------------------------------------------
    def _focus_inline_search(self) -> None:
        self.title_search_input.setFocus()
        self.title_search_input.selectAll()
        if self.title_search_input.text().strip():
            self._run_inline_search()

    def _on_inline_search_text_changed(self, text: str) -> None:
        if not text.strip():
            self._search_timer.stop()
            self._search_popup.hide()
            return
        self._search_timer.start()

    def _position_search_popup(self) -> None:
        max_w = max(240, self._shell.width() - 16)
        w = min(max_w, max(300, self.title_search_input.width()))
        self._search_popup.setFixedWidth(w)
        pt = self.title_search_input.mapTo(self._shell, QPoint(0, self.title_search_input.height() + 4))
        if self.i18n.is_rtl:
            pt.setX(pt.x() + self.title_search_input.width() - w)
        x = max(8, min(pt.x(), max(8, self._shell.width() - w - 8)))
        y = max(4, min(pt.y(), max(4, self._shell.height() - self._search_popup.height() - 8)))
        self._search_popup.move(x, y)
        self._search_popup.raise_()

    def _maybe_hide_search_popup(self) -> None:
        if self._closing:
            return
        try:
            if not self.title_search_input.hasFocus():
                self._search_popup.hide()
        except RuntimeError:
            pass

    def _run_inline_search(self) -> None:
        self._search_timer.stop()
        if self._closing:
            return
        q = self.title_search_input.text().strip()
        if not q:
            self._search_popup.hide()
            return
        ql = q.lstrip("#").lower()
        entries: list[dict[str, Any]] = []

        # 1. Matching tags
        for tg in self.service.list_all_tags():
            if ql in tg.lower():
                entries.append({"kind": "tag", "tag": tg, "label": f"#  {tg}"})
                if len(entries) >= 3:
                    break

        # 2. Matching sections
        for sec in self.service.list_sections():
            if sec["accepts_notes"] and ql in sec["name"].lower():
                entries.append({
                    "kind": "section",
                    "id": sec["id"],
                    "label": f"{sec.get('icon', '📁')}  {sec['name']}  ({sec.get('notes_count', 0)})",
                })
                if len(entries) >= 6:
                    break

        # 3. Matching notes (instant SQL search)
        notes = self.service.search_engine_text(q.lstrip("#"), limit=8)
        for row in notes:
            excerpt = str(row.get("excerpt_25") or row.get("plain_body") or "").strip()
            if len(excerpt) > 64:
                excerpt = excerpt[:63] + "…"
            sec_nm = row.get("section_name") or ""
            suffix = f"  ·  {sec_nm}" if sec_nm else ""
            entries.append({
                "kind": "note",
                "id": int(row["id"]),
                "label": f"{row.get('icon', '📝')}  {excerpt}{suffix}",
            })

        if not entries:
            entries.append({"kind": "full_search", "query": q, "label": f"🔍  {self.i18n.t('search_no_inline_match')} — {self.i18n.t('search_open_full')}"})
        else:
            entries.append({"kind": "full_search", "query": q, "label": f"🔍  {self.i18n.t('search_open_full')}"})

        self._search_popup.populate(entries)
        self._position_search_popup()
        self._search_popup.show()
        self._search_popup.raise_()

    def _on_search_suggestion_chosen(self, payload: dict[str, Any]) -> None:
        self._search_timer.stop()
        self._search_popup.hide()
        kind = payload.get("kind")
        if kind == "note":
            self.open_note_detail(int(payload["id"]))
        elif kind == "section":
            self.open_section(int(payload["id"]))
        elif kind == "tag":
            self.open_tag_view(str(payload["tag"]))
        elif kind == "full_search":
            self._on_open_search_engine("text", str(payload.get("query") or ""))
        self.title_search_input.blockSignals(True)
        self.title_search_input.clear()
        self.title_search_input.blockSignals(False)

    # ------------------------------------------------------------------
    # Title Bar Favorites Folders & Pages Menu (Hierarchical)
    # ------------------------------------------------------------------
    def _rebuild_favorites_bar(self) -> None:
        if not hasattr(self, "btn_favorites_menu"):
            return
        favs = self.service.list_favorite_lists()
        title = self.i18n.t("favorites_title")
        tip = f"{title} ({len(favs)})" if favs else title
        self.btn_favorites_menu.setToolTip(tip)
        self._set_btn_active(self.btn_favorites_menu, self.current_view == "favorites")

    def _populate_favorites_menu(
        self,
        menu: QMenu,
        children_map: dict[int | None, list[dict[str, Any]]],
        parent_id: int | None,
    ) -> None:
        direction = Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight
        menu.setLayoutDirection(direction)
        nodes = children_map.get(parent_id, [])
        for fl in nodes:
            fid = int(fl["id"])
            active = self.current_view == "favorites" and self.current_fav_list_id == fid
            if fl.get("node_kind") == "folder":
                sub = menu.addMenu(f"{fl['icon']}  {fl['name']}")
                sub.setLayoutDirection(direction)
                prefix = "✓  " if active else ""
                act_open = sub.addAction(f"{prefix}{self.i18n.t('btn_open_folder')}")
                act_open.triggered.connect(lambda _=False, lid=fid: self.open_favorite_list(lid))
                sub_kids = children_map.get(fid, [])
                if sub_kids:
                    sub.addSeparator()
                self._populate_favorites_menu(sub, children_map, fid)
            else:
                prefix = "✓  " if active else "    "
                act = menu.addAction(f"{prefix}{fl['icon']}  {fl['name']} ({fl['items_count']})")
                act.triggered.connect(lambda _=False, lid=fid: self.open_favorite_list(lid))
        if nodes or parent_id is not None:
            menu.addSeparator()
        act_new_folder = menu.addAction(self.i18n.t("btn_new_favorite_folder"))
        act_new_folder.triggered.connect(lambda _=False, pid=parent_id: self._on_create_favorite_folder(parent_id=pid))
        act_new_page = menu.addAction(self.i18n.t("btn_new_favorite_page"))
        act_new_page.triggered.connect(lambda _=False, pid=parent_id: self._on_create_favorite_list(parent_id=pid))

    def _on_favorites_menu(self) -> None:
        menu = QMenu(self)
        favs = self.service.list_favorite_lists()
        children_map: dict[int | None, list[dict[str, Any]]] = {}
        for fl in favs:
            children_map.setdefault(fl.get("parent_id"), []).append(fl)
        self._populate_favorites_menu(menu, children_map, None)
        anchor = getattr(self, "btn_favorites_menu", self.title_bar)
        if self.i18n.is_rtl:
            pt = anchor.mapToGlobal(QPoint(anchor.width() - menu.sizeHint().width(), anchor.height() + 4))
        else:
            pt = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        menu.exec(pt)

    def _on_create_favorite_folder(self, *, parent_id: int | None = None) -> None:
        name, ok = QInputDialog.getText(
            self,
            self.i18n.t("btn_new_favorite_folder"),
            self.i18n.t("ph_favorite_folder_name"),
        )
        if not ok or not name.strip():
            return
        created = self.service.create_favorite_list(
            name.strip(), icon="📁", parent_id=parent_id, node_kind="folder"
        )
        self._rebuild_favorites_bar()
        if parent_id is not None and self.current_view == "favorites" and self.current_fav_list_id == parent_id:
            self.reload()
        else:
            self.open_favorite_list(created["id"])

    def _on_create_favorite_list(
        self,
        *,
        initial_note_id: int | None = None,
        parent_id: int | None = None,
    ) -> None:
        name, ok = QInputDialog.getText(
            self,
            self.i18n.t("btn_new_favorite_page"),
            self.i18n.t("ph_favorite_page_name"),
        )
        if not ok or not name.strip():
            return
        created = self.service.create_favorite_list(
            name.strip(), icon="📄", parent_id=parent_id, node_kind="page"
        )
        if initial_note_id is not None:
            self.service.add_note_to_favorite_list(created["id"], int(initial_note_id))
        self._rebuild_favorites_bar()
        if initial_note_id is None:
            if parent_id is not None and self.current_view == "favorites" and self.current_fav_list_id == parent_id:
                self.reload()
            else:
                self.open_favorite_list(created["id"])

    def _on_rename_favorite_node(self, node_id: int) -> None:
        fl = self.service.get_favorite_list(node_id)
        if fl is None:
            return
        prompt_key = "ph_favorite_folder_name" if fl.get("node_kind") == "folder" else "ph_favorite_page_name"
        name, ok = QInputDialog.getText(self, self.i18n.t("btn_rename"), self.i18n.t(prompt_key), text=fl["name"])
        if not ok or not name.strip():
            return
        updated = self.service.update_favorite_list(node_id, name=name.strip())
        for it in self._open_items:
            if it["kind"] == "favorites" and it["key"] == int(node_id):
                it["label"] = self._short_tab_label(updated["name"])
                it["full_label"] = updated["name"]
        self._rebuild_favorites_bar()
        self.reload()

    def _populate_note_favorites_menu(
        self,
        menu: QMenu,
        children_map: dict[int | None, list[dict[str, Any]]],
        parent_id: int | None,
        note_id: int,
        in_ids: set[int],
    ) -> None:
        direction = Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight
        menu.setLayoutDirection(direction)
        nodes = children_map.get(parent_id, [])
        for fl in nodes:
            fid = int(fl["id"])
            if fl.get("node_kind") == "folder":
                sub = menu.addMenu(f"{fl['icon']}  {fl['name']}")
                sub.setLayoutDirection(direction)
                self._populate_note_favorites_menu(sub, children_map, fid, note_id, in_ids)
            else:
                is_in = fid in in_ids
                prefix = "✓  " if is_in else "    "
                act = menu.addAction(f"{prefix}{fl['icon']}  {fl['name']}")
                act.triggered.connect(
                    lambda _=False, lid=fid, nid=note_id, add=(not is_in): self._toggle_note_in_fav(lid, nid, add)
                )
        if nodes:
            menu.addSeparator()
        act_new = menu.addAction(self.i18n.t("btn_new_favorite_page"))
        act_new.triggered.connect(
            lambda _=False, nid=note_id, pid=parent_id: self._on_create_favorite_list(initial_note_id=nid, parent_id=pid)
        )

    def _on_note_favorites_menu(self, note_id: int, anchor: QWidget) -> None:
        menu = QMenu(self)
        favs = self.service.list_favorite_lists()
        children_map: dict[int | None, list[dict[str, Any]]] = {}
        for fl in favs:
            children_map.setdefault(fl.get("parent_id"), []).append(fl)
        in_ids = set(self.service.get_note_favorite_list_ids(note_id))
        self._populate_note_favorites_menu(menu, children_map, None, note_id, in_ids)
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def _toggle_note_in_fav(self, list_id: int, note_id: int, add: bool) -> None:
        if add:
            self.service.add_note_to_favorite_list(list_id, note_id)
        else:
            self.service.remove_note_from_favorite_list(list_id, note_id)
        self._rebuild_favorites_bar()
        if self.current_view == "favorites" and self.current_fav_list_id == list_id:
            self.reload()

    # ------------------------------------------------------------------
    # Browser-Style Tabs (Center of bottom status bar)
    # ------------------------------------------------------------------
    def _on_section_sidebar_context(self, widget: QWidget, pos: QPoint, section_id: int) -> None:
        menu = QMenu(self)
        act = menu.addAction(f"＋  {self.i18n.t('btn_open_in_new_tab')}")
        act.triggered.connect(lambda _=False, sid=section_id: self.new_tab("section", sid, switch=True))
        menu.exec(widget.mapToGlobal(pos))

    def _current_item_key(self) -> tuple[str, Any]:
        if self.current_view == "section":
            return ("section", self.current_section_id)
        if self.current_view == "note":
            return ("note", self.current_note_id)
        if self.current_view == "favorites":
            return ("favorites", self.current_fav_list_id)
        if self.current_view == "tag":
            return ("tag", self.current_tag)
        return ("forum", None)

    @staticmethod
    def _short_tab_label(label: str) -> str:
        clean = (label or "").strip()
        return clean[:21] + "…" if len(clean) > 22 else clean

    def _make_tab_dict(self, kind: str, key: Any, icon: str, label: str) -> dict[str, Any]:
        tid = self._next_tab_id
        self._next_tab_id += 1
        return {
            "id": tid,
            "kind": kind,
            "key": key,
            "section_id": self.current_section_id if kind == "note" else (key if kind == "section" else None),
            "page": self.current_page,
            "filter_mode": self.filter_mode,
            "note_types": set(self.selected_note_types),
            "icon": icon,
            "label": self._short_tab_label(label),
            "full_label": (label or "").strip(),
        }

    def _save_active_tab_state(self) -> None:
        if 0 <= self._active_tab_idx < len(self._open_items):
            tab = self._open_items[self._active_tab_idx]
            tab["page"] = self.current_page
            tab["filter_mode"] = self.filter_mode
            tab["note_types"] = set(self.selected_note_types)
            tab["section_id"] = self.current_section_id

    def _save_open_tabs(self) -> None:
        """Persist all open browser-style tabs & active tab index into SQLite settings."""
        if getattr(self, "_restoring_tabs", False) or getattr(self, "_closing", False):
            return
        if not self._open_items:
            return
        payload = {
            "active_index": max(0, min(self._active_tab_idx, len(self._open_items) - 1)),
            "tabs": [
                {
                    "kind": str(it.get("kind") or "forum"),
                    "key": it.get("key"),
                    "page": max(1, int(it.get("page") or 1)),
                    "filter_mode": str(it.get("filter_mode") or "all"),
                    "note_types": sorted(str(t) for t in (it.get("note_types") or ())),
                }
                for it in self._open_items
            ],
        }
        try:
            self.service.set_setting("open_tabs_session", json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass

    def _restore_open_tabs(self) -> bool:
        """Restore previously open tabs from SQLite settings, validating each against the live DB."""
        raw = self.service.get_setting("open_tabs_session", "")
        if not raw:
            return False
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return False
        saved_tabs = data.get("tabs") if isinstance(data, dict) else None
        if not isinstance(saved_tabs, list) or not saved_tabs:
            return False

        restored: list[dict[str, Any]] = []
        for entry in saved_tabs[:40]:
            if not isinstance(entry, dict):
                continue
            kind = str(entry.get("kind") or "forum")
            key = entry.get("key")
            page = max(1, int(entry.get("page") or 1))
            fmode = str(entry.get("filter_mode") or "all")
            ntypes = {
                str(t).strip().lower()
                for t in (entry.get("note_types") or [])
                if str(t).strip().lower() in self._type_filter_btns
            }

            icon, label = "🏠", self.i18n.t("breadcrumb_home")
            sec_id_ref: int | None = None
            if kind == "forum":
                key = None
            elif kind == "category" and key is not None:
                cat = self.service.get_section(int(key))
                if cat is None or cat.get("accepts_notes"):
                    continue
                key = int(key)
                icon, label = cat.get("icon", "📂"), cat["name"]
            elif kind == "section" and key is not None:
                sec = self.service.get_section(int(key))
                if sec is None or not sec.get("accepts_notes"):
                    continue
                key = int(key)
                sec_id_ref = key
                icon, label = sec.get("icon", "📁"), sec["name"]
            elif kind == "note" and key is not None:
                note = self.service.get_note(int(key))
                if note is None:
                    continue
                key = int(key)
                sec_id_ref = note.get("section_id")
                icon = note.get("icon", "📝")
                label = str(note.get("excerpt_25") or note.get("plain_body") or f"#{key}").strip()
            elif kind == "favorites" and key is not None:
                fl = self.service.get_favorite_list(int(key))
                if fl is None:
                    continue
                key = int(key)
                icon, label = fl.get("icon", "⭐"), fl["name"]
            elif kind == "tag" and key:
                clean = str(key).strip().lstrip("#").strip()
                if not clean:
                    continue
                key, icon, label = clean, "#", f"#{clean}"
            else:
                continue

            tab = {
                "id": self._next_tab_id,
                "kind": kind,
                "key": key,
                "section_id": sec_id_ref,
                "page": page,
                "filter_mode": fmode,
                "note_types": ntypes,
                "icon": icon,
                "label": self._short_tab_label(label),
                "full_label": label,
            }
            self._next_tab_id += 1
            restored.append(tab)

        if not restored:
            return False

        self._restoring_tabs = True
        try:
            self._open_items = restored
            req_idx = int(data.get("active_index", 0) or 0)
            self._active_tab_idx = max(0, min(req_idx, len(self._open_items) - 1))
            self._apply_tab_state_and_load(self._open_items[self._active_tab_idx])
        finally:
            self._restoring_tabs = False
        self._save_open_tabs()
        return True

    def _register_open_item(self, kind: str, key: Any, icon: str, label: str) -> None:
        """Update the currently active tab in place (browser behavior — never spawns leftover tabs)."""
        clean_label = self._short_tab_label(label)
        if not self._open_items:
            self._open_items.append(self._make_tab_dict(kind, key, icon, label))
            self._active_tab_idx = 0
            self._save_open_tabs()
            return
        self._active_tab_idx = max(0, min(self._active_tab_idx, len(self._open_items) - 1))
        tab = self._open_items[self._active_tab_idx]
        tab["kind"] = kind
        tab["key"] = key
        tab["section_id"] = self.current_section_id if kind == "note" else (key if kind == "section" else None)
        tab["page"] = self.current_page
        tab["filter_mode"] = self.filter_mode
        tab["note_types"] = set(self.selected_note_types)
        tab["icon"] = icon
        tab["label"] = clean_label
        tab["full_label"] = (label or "").strip()
        self._save_open_tabs()

    def new_tab(self, kind: str = "forum", key: Any = None, *, switch: bool = True) -> int:
        """Open a fresh browser-style tab while keeping all existing tabs untouched."""
        self._save_active_tab_state()
        icon, label = "🏠", self.i18n.t("breadcrumb_home")
        if kind == "category" and key is not None:
            cat = self.service.get_section(int(key))
            if cat is not None and not cat.get("accepts_notes"):
                icon, label = cat.get("icon", "📂"), cat["name"]
            else:
                kind, key = "forum", None
        elif kind == "section" and key is not None:
            sec = self.service.get_section(int(key))
            if sec is not None and sec.get("accepts_notes"):
                icon, label = sec.get("icon", "📁"), sec["name"]
            else:
                kind, key = "forum", None
        elif kind == "note" and key is not None:
            note = self.service.get_note(int(key))
            if note is not None:
                icon = note.get("icon", "📝")
                label = str(note.get("excerpt_25") or note.get("plain_body") or f"#{key}").strip()
            else:
                kind, key = "forum", None
        elif kind == "favorites" and key is not None:
            fl = self.service.get_favorite_list(int(key))
            if fl is not None:
                icon, label = fl.get("icon", "⭐"), fl["name"]
            else:
                kind, key = "forum", None
        elif kind == "tag" and key:
            clean = str(key).strip().lstrip("#").strip()
            if clean:
                key, icon, label = clean, "#", f"#{clean}"
            else:
                kind, key = "forum", None

        tab = {
            "id": self._next_tab_id,
            "kind": kind,
            "key": key,
            "section_id": int(key) if (kind == "section" and key is not None) else None,
            "page": 1,
            "filter_mode": "all",
            "note_types": set(),
            "icon": icon,
            "label": self._short_tab_label(label),
            "full_label": label,
        }
        self._next_tab_id += 1
        self._open_items.append(tab)
        new_idx = len(self._open_items) - 1
        if switch:
            self._active_tab_idx = new_idx
            self._apply_tab_state_and_load(tab)
        else:
            self._refresh_open_items_bar()
            self._save_open_tabs()
        return new_idx

    def _sync_filter_chips_from_state(self) -> None:
        if hasattr(self, "btn_type_all"):
            self.btn_type_all.setChecked(len(self.selected_note_types) == 0)
            for k, b in self._type_filter_btns.items():
                b.setChecked(k in self.selected_note_types)

    def _apply_tab_state_and_load(self, tab: dict[str, Any]) -> None:
        self.current_page = max(1, int(tab.get("page") or 1))
        self.filter_mode = str(tab.get("filter_mode") or "all")
        self.selected_note_types = set(tab.get("note_types") or set())
        self._sync_filter_chips_from_state()
        kind, key = tab["kind"], tab["key"]
        if kind == "category" and key is not None:
            cat = self.service.get_section(int(key))
            if cat is not None and not cat.get("accepts_notes"):
                self.current_view = "forum"
                self.current_category_id = int(key)
                self.current_section_id = None
                self.current_note_id = None
                self.current_fav_list_id = None
                self.current_tag = None
                self._register_open_item("category", int(key), cat.get("icon", "📂"), cat["name"])
                self.reload()
                return
        elif kind == "section" and key is not None:
            sec = self.service.get_section(int(key))
            if sec is not None and sec.get("accepts_notes"):
                self.current_view = "section"
                self.current_category_id = None
                self.current_section_id = int(key)
                self.current_note_id = None
                self.current_fav_list_id = None
                self.current_tag = None
                self._register_open_item("section", int(key), sec.get("icon", "📁"), sec["name"])
                self.reload()
                return
        elif kind == "note" and key is not None:
            note = self.service.get_note(int(key))
            if note is not None:
                self.current_view = "note"
                self.current_note_id = int(key)
                self.current_section_id = note.get("section_id")
                self.current_fav_list_id = None
                self.current_tag = None
                self._selected_comment_ids.clear()
                self._last_selected_comment_idx = None
                self._editing_comment_id = None
                title = str(note.get("excerpt_25") or note.get("plain_body") or f"#{key}").strip()
                self._register_open_item("note", int(key), note.get("icon", "📝"), title)
                self.reload()
                return
        elif kind == "favorites" and key is not None:
            fl = self.service.get_favorite_list(int(key))
            if fl is not None:
                self.current_view = "favorites"
                self.current_fav_list_id = int(key)
                self.current_section_id = None
                self.current_note_id = None
                self.current_tag = None
                self._register_open_item("favorites", int(key), fl.get("icon", "⭐"), fl["name"])
                self.reload()
                return
        elif kind == "tag" and key:
            clean = str(key).strip().lstrip("#").strip()
            if clean:
                self.current_view = "tag"
                self.current_tag = clean
                self.current_section_id = None
                self.current_note_id = None
                self.current_fav_list_id = None
                self._register_open_item("tag", clean, "#", f"#{clean}")
                self.reload()
                return
        self.go_home()

    def switch_to_tab(self, idx: int) -> None:
        if not (0 <= idx < len(self._open_items)):
            return
        if idx == self._active_tab_idx:
            return
        self._save_active_tab_state()
        self._active_tab_idx = idx
        self._apply_tab_state_and_load(self._open_items[idx])

    def close_tab(self, idx: int) -> None:
        if not (0 <= idx < len(self._open_items)):
            return
        if len(self._open_items) <= 1:
            self.go_home()
            return
        was_active = idx == self._active_tab_idx
        self._open_items.pop(idx)
        if was_active:
            self._active_tab_idx = min(idx, len(self._open_items) - 1)
            self._apply_tab_state_and_load(self._open_items[self._active_tab_idx])
        else:
            if idx < self._active_tab_idx:
                self._active_tab_idx -= 1
            self._refresh_open_items_bar()
            self._save_open_tabs()

    def close_other_tabs(self, keep_idx: int) -> None:
        if not (0 <= keep_idx < len(self._open_items)) or len(self._open_items) <= 1:
            return
        kept = self._open_items[keep_idx]
        was_active = keep_idx == self._active_tab_idx
        self._open_items = [kept]
        self._active_tab_idx = 0
        if was_active:
            self._refresh_open_items_bar()
            self._save_open_tabs()
        else:
            self._apply_tab_state_and_load(kept)

    def _prune_inactive_tabs_for(self, kind: str, key: Any) -> None:
        """Close any background tabs pointing to a deleted note/section/favorite list."""
        active_id = self._open_items[self._active_tab_idx]["id"] if (0 <= self._active_tab_idx < len(self._open_items)) else None
        kept = [
            it for it in self._open_items
            if it["id"] == active_id or not (it["kind"] == kind and it["key"] == key)
        ]
        self._open_items = kept
        if active_id is not None:
            for i, it in enumerate(self._open_items):
                if it["id"] == active_id:
                    self._active_tab_idx = i
                    break
        self._save_open_tabs()

    def _refresh_open_items_bar(self) -> None:
        if not hasattr(self, "_open_tabs_lay"):
            return
        self._clear_layout(self._open_tabs_lay)
        direction = Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight
        for idx, it in enumerate(self._open_items):
            is_act = idx == self._active_tab_idx
            act_flag = "true" if is_act else "false"
            row = QFrame()
            row.setObjectName("EdgeVerticalTab")
            row.setLayoutDirection(direction)
            row.setProperty("active", act_flag)
            row.setFixedSize(38, 38)
            pl = QHBoxLayout(row)
            pl.setContentsMargins(2, 2, 2, 2)
            pl.setSpacing(0)

            btn = QPushButton("")
            btn.setObjectName("TaskbarActiveItem")
            btn.setLayoutDirection(direction)
            btn.setFixedSize(34, 34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("active", act_flag)
            close_hint = f" ({self.i18n.t('btn_close_tab')}: Ctrl+W)" if len(self._open_items) > 1 else ""
            btn.setToolTip(f"{it['icon']} {it['full_label']}{close_hint}")
            bl = QHBoxLayout(btn)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(0)
            ic_lbl = QLabel(str(it["icon"] or "📄"))
            ic_lbl.setObjectName("NbItemIcon")
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            bl.addWidget(ic_lbl, 1)

            btn.clicked.connect(lambda _=False, i=idx: self.switch_to_tab(i))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, b=btn, i=idx: self._on_open_item_context(b, pos, i)
            )
            pl.addWidget(btn)
            self._open_tabs_lay.addWidget(row, 0, Qt.AlignHCenter)

    def _on_open_item_context(self, btn: QPushButton, pos: QPoint, idx: int) -> None:
        menu = QMenu(self)
        act_new = menu.addAction(f"＋  {self.i18n.t('btn_new_tab')}")
        act_new.triggered.connect(lambda _=False: self.new_tab())
        if len(self._open_items) > 1:
            menu.addSeparator()
            act_close = menu.addAction(f"✕  {self.i18n.t('btn_close_tab')}")
            act_close.triggered.connect(lambda _=False, i=idx: self.close_tab(i))
            act_others = menu.addAction(f"✕  {self.i18n.t('btn_close_other_tabs')}")
            act_others.triggered.connect(lambda _=False, i=idx: self.close_other_tabs(i))
        menu.exec(btn.mapToGlobal(pos))

    def _close_open_item(self, kind: str, key: Any) -> None:
        """Close the first tab matching (kind, key), or close active tab if matching."""
        for idx, it in enumerate(self._open_items):
            if it["kind"] == kind and it["key"] == key:
                self.close_tab(idx)
                return

    # ------------------------------------------------------------------
    # Primary 4-Hub Navigation (Notes -> Photos -> Videos -> Radio)
    # ------------------------------------------------------------------
    def set_active_hub(self, hub_key: str) -> None:
        order = ("notes", "photos", "videos", "radio")
        key = hub_key if hub_key in order else "notes"
        self.active_hub = key
        for k, b in self._hub_buttons.items():
            b.setChecked(k == key)
        idx = order.index(key)
        self.hub_stack.setCurrentIndex(idx)
        if hasattr(self, "_notes_add_bar"):
            self._notes_add_bar.setVisible(key == "notes")
        self.video_reels_view.set_active(key == "videos")
        if key == "photos":
            self.photo_album_view.reload()
        elif key == "videos":
            self.video_reels_view.reload()
        elif key == "radio":
            self.radio_markers_view.reload()

    def _open_note_from_hub(self, note_id: int) -> None:
        self.set_active_hub("notes")
        self.open_note_detail(int(note_id))

    def _on_media_hub_data_changed(self) -> None:
        if self.active_hub == "notes":
            self.reload()

    def _on_radio_bar_add_marker(self) -> None:
        cur = self.audio.current_item()
        if not cur or cur.get("id") is None:
            self.set_active_hub("radio")
            return
        aid = int(cur["id"])
        pos_ms = max(0, int(self.slider_radio_seek.value()))
        sec = pos_ms // 1000
        is_ar = self.i18n.lang == "ar"
        cmt, ok = QInputDialog.getText(
            self,
            "📌 علامة صوتية بالثانية" if is_ar else "📌 Audio Timestamp Marker",
            (f"اكتب تعليقاً عند الثانية {sec} ({format_duration_ms(pos_ms)}):" if is_ar
             else f"Write a comment at second {sec} ({format_duration_ms(pos_ms)}):"),
        )
        if not ok:
            return
        self.service.media_hub.add_audio_marker(aid, pos_ms, cmt)
        if self.active_hub == "radio":
            self.radio_markers_view.reload()

    # ------------------------------------------------------------------
    # Navigation & breadcrumbs
    # ------------------------------------------------------------------
    def go_home(self) -> None:
        if self.active_hub != "notes":
            self.set_active_hub("notes")
        self.current_view = "forum"
        self.current_category_id = None
        self.current_section_id = None
        self.current_note_id = None
        self.current_fav_list_id = None
        self.current_tag = None
        self.current_page = 1
        self._register_open_item("forum", None, "🏠", self.i18n.t("breadcrumb_home"))
        self.reload()

    def open_category(self, category_id: int) -> None:
        cat = self.service.get_section(int(category_id))
        if cat is None:
            self._prune_inactive_tabs_for("category", int(category_id))
            self.go_home()
            return
        if cat.get("accepts_notes"):
            self.open_section(int(category_id))
            return
        self.current_view = "forum"
        self.current_category_id = int(category_id)
        self.current_section_id = None
        self.current_note_id = None
        self.current_fav_list_id = None
        self.current_tag = None
        self.current_page = 1
        self._register_open_item("category", int(category_id), cat.get("icon", "📂"), cat["name"])
        self.reload()

    def open_section(self, section_id: int) -> None:
        if self.active_hub != "notes":
            self.set_active_hub("notes")
        sec = self.service.get_section(int(section_id))
        if sec is None or not sec.get("accepts_notes"):
            self._prune_inactive_tabs_for("section", int(section_id))
            self.go_home()
            return
        self.current_view = "section"
        self.current_category_id = None
        self.current_section_id = int(section_id)
        self.current_note_id = None
        self.current_fav_list_id = None
        self.current_tag = None
        self.current_page = 1
        self._register_open_item("section", int(section_id), sec.get("icon", "📁"), sec["name"])
        self.reload()

    def open_note_detail(self, note_id: int) -> None:
        if self.active_hub != "notes":
            self.set_active_hub("notes")
        note = self.service.get_note(int(note_id))
        if note is None:
            self._prune_inactive_tabs_for("note", int(note_id))
            if self.current_view == "note" and self.current_note_id == int(note_id):
                self.go_home()
            else:
                self._refresh_open_items_bar()
            return
        self.current_view = "note"
        self.current_category_id = None
        self.current_note_id = int(note_id)
        self.current_section_id = note.get("section_id")
        self.current_fav_list_id = None
        self.current_tag = None
        self._selected_comment_ids.clear()
        self._last_selected_comment_idx = None
        self._editing_comment_id = None
        title = str(note.get("excerpt_25") or note.get("plain_body") or f"#{note_id}").strip()
        self._register_open_item("note", int(note_id), note.get("icon", "📝"), title)
        self.reload()

    def open_favorite_list(self, list_id: int) -> None:
        if self.active_hub != "notes":
            self.set_active_hub("notes")
        fl = self.service.get_favorite_list(int(list_id))
        if fl is None:
            self.go_home()
            return
        self.current_view = "favorites"
        self.current_category_id = None
        self.current_fav_list_id = int(list_id)
        self.current_section_id = None
        self.current_note_id = None
        self.current_tag = None
        self.current_page = 1
        self._register_open_item("favorites", int(list_id), fl.get("icon", "⭐"), fl["name"])
        self.reload()

    def open_tag_view(self, tag: str) -> None:
        if self.active_hub != "notes":
            self.set_active_hub("notes")
        clean = (tag or "").strip().lstrip("#").strip()
        if not clean:
            return
        self.current_view = "tag"
        self.current_category_id = None
        self.current_tag = clean
        self.current_section_id = None
        self.current_note_id = None
        self.current_fav_list_id = None
        self.current_page = 1
        self._register_open_item("tag", clean, "#", f"#{clean}")
        self.reload()

    def _change_page(self, delta: int) -> None:
        self.current_page = max(1, self.current_page + delta)
        self._save_active_tab_state()
        self._save_open_tabs()
        self.reload()

    @classmethod
    def _clear_layout(cls, lay) -> None:
        """Remove (and schedule deletion of) every widget, including those inside nested layouts."""
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
                continue
            child = item.layout()
            if child is not None:
                cls._clear_layout(child)
                child.deleteLater()

    def _rebuild_breadcrumbs(self) -> None:
        self._clear_layout(self.bc_lay)
        def sep() -> QLabel:
            # explicit, direction-aware chevron (never relies on Qt's automatic glyph mirroring)
            return make_chevron(self.i18n.is_rtl)

        b_home = CrumbButton(f"🏠 {self.i18n.t('breadcrumb_home')}", keep_full=True)
        b_home.setObjectName("BreadcrumbLink")
        b_home.setCursor(Qt.PointingHandCursor)
        b_home.setToolTip(self.i18n.t("btn_home"))
        is_home = self.current_view == "forum" and self.current_category_id is None
        b_home.setProperty("active", "true" if is_home else "false")
        b_home.clicked.connect(self.go_home)
        self.nav_home = b_home
        self.btn_logo_home = b_home
        self.bc_lay.addWidget(b_home)
        elided_tail = False

        if self.current_view == "forum" and self.current_category_id is not None:
            cat = self.service.get_section(self.current_category_id)
            if cat is not None:
                self.bc_lay.addWidget(sep())
                cat_lbl = ElidedLabel(f"{cat.get('icon', '📂')} {cat['name']}")
                cat_lbl.setObjectName("BreadcrumbCenterText")
                cat_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
                cat_lbl.setMinimumWidth(96)
                self.bc_lay.addWidget(cat_lbl, 1)
                elided_tail = True

        if self.current_section_id is not None:
            chain = self.service.get_section_breadcrumb(self.current_section_id)
            for i, sec in enumerate(chain):
                self.bc_lay.addWidget(sep())
                is_last = i == len(chain) - 1 and self.current_view == "section"
                if is_last:
                    cur = ElidedLabel(f"{sec.get('icon', '📁')} {sec['name']}")
                    cur.setObjectName("BreadcrumbCenterText")
                    cur.setAlignment(self._abs_align | Qt.AlignVCenter)
                    cur.setMinimumWidth(96)  # the current location must never be squeezed out of a narrow bar
                    tip_parts = [f"{sec['name']} ({self.i18n.t('section_notes_count', count=sec.get('notes_count', 0))})"]
                    if sec.get("description"):
                        tip_parts.append(str(sec["description"]))
                    cur.setToolTip("\n".join(tip_parts))
                    self.bc_lay.addWidget(cur, 1)
                    elided_tail = True
                    continue
                bs = CrumbButton(f"{sec.get('icon', '📁')} {sec['name']}")
                bs.setObjectName("BreadcrumbLink")
                bs.setCursor(Qt.PointingHandCursor)
                if sec.get("accepts_notes"):
                    bs.clicked.connect(lambda _=False, sid=sec["id"]: self.open_section(sid))
                else:
                    bs.clicked.connect(self.go_home)
                self.bc_lay.addWidget(bs)

        if self.current_view == "note" and self.current_note_id is not None:
            self.bc_lay.addWidget(sep())
            current = self.service.get_note(self.current_note_id)
            title = str((current or {}).get("plain_body") or (current or {}).get("body") or "").strip()
            nl = ElidedLabel(f"{(current or {}).get('icon', '📝')} {title}" if title else f"#{self.current_note_id}")
            nl.setObjectName("BreadcrumbCenterText")
            nl.setAlignment(self._abs_align | Qt.AlignVCenter)
            nl.setMinimumWidth(96)
            self.bc_lay.addWidget(nl, 1)
            elided_tail = True
        elif self.current_view == "favorites" and self.current_fav_list_id is not None:
            fav_chain = self.service.get_favorite_breadcrumb(self.current_fav_list_id)
            if fav_chain:
                for i, fnode in enumerate(fav_chain):
                    self.bc_lay.addWidget(sep())
                    is_last = i == len(fav_chain) - 1
                    if is_last:
                        fl_lbl = ElidedLabel(f"{fnode.get('icon', '📄')} {fnode['name']}")
                        fl_lbl.setObjectName("BreadcrumbCenterText")
                        fl_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
                        fl_lbl.setMinimumWidth(96)
                        self.bc_lay.addWidget(fl_lbl, 1)
                        elided_tail = True
                    else:
                        fb = CrumbButton(f"{fnode.get('icon', '📁')} {fnode['name']}")
                        fb.setObjectName("BreadcrumbLink")
                        fb.setCursor(Qt.PointingHandCursor)
                        fb.clicked.connect(lambda _=False, fid=int(fnode["id"]): self.open_favorite_list(fid))
                        self.bc_lay.addWidget(fb)
            else:
                self.bc_lay.addWidget(sep())
                fl_lbl = ElidedLabel(f"🗂️ {self.i18n.t('favorites_title')}")
                fl_lbl.setObjectName("BreadcrumbCenterText")
                fl_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
                fl_lbl.setMinimumWidth(96)
                self.bc_lay.addWidget(fl_lbl, 1)
                elided_tail = True
        elif self.current_view == "tag" and self.current_tag:
            self.bc_lay.addWidget(sep())
            tg_lbl = ElidedLabel(f"# {self.current_tag}")
            tg_lbl.setObjectName("BreadcrumbCenterText")
            tg_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
            tg_lbl.setMinimumWidth(96)
            self.bc_lay.addWidget(tg_lbl, 1)
            elided_tail = True
        if not elided_tail:
            self.bc_lay.addStretch(1)

    def _sync_top_bar_visibility(self) -> None:
        in_section = self.current_view == "section"
        has_actions = self._top_actions_lay.count() > 0
        self.type_filter_bar.setVisible(in_section)
        self._top_bar_spacer.setVisible(not in_section)
        self._top_actions_host.setVisible(has_actions)
        self.top_bar.setVisible(in_section or has_actions)

    def _clear_content(self) -> None:
        self._audio_widgets.clear()
        self._category_widgets.clear()
        self._comment_card_widgets.clear()
        self._comment_sel_bar = None
        self._comment_sel_lbl = None
        self._comment_sel_copy_btn = None
        self._comment_ed = None
        self._comment_icon_cb = None
        self._clear_layout(self._top_actions_lay)
        self._sync_top_bar_visibility()
        self._clear_layout(self._content_lay)

    def _set_top_actions(self, widgets: list[QWidget]) -> None:
        self._clear_layout(self._top_actions_lay)
        for w in widgets:
            self._top_actions_lay.addWidget(w)
        self._sync_top_bar_visibility()

    def _refresh_stats(self) -> None:
        st = self.service.comprehensive_stats()
        self._last_stats_summary = self.i18n.t("stats_summary", **st)
        self.btn_settings_gear.setToolTip(f"{self.i18n.t('btn_settings_tools')}\n{self._last_stats_summary}")
        self._refresh_open_items_bar()
        self._rebuild_favorites_bar()

    def _update_nav_state(self) -> None:
        if hasattr(self, "nav_home") and self.nav_home is not None:
            try:
                is_home = self.current_view == "forum" and self.current_category_id is None
                self._set_btn_active(self.nav_home, is_home)
            except RuntimeError:
                pass

    def reload(self) -> None:
        if hasattr(self, "_relayout_timer"):
            self._relayout_timer.stop()
        self._clear_content()
        self._rebuild_breadcrumbs()
        self._rebuild_sidebar_tree()
        self._update_nav_state()
        self._sync_top_bar_visibility()
        if self.current_view == "section":
            QTimer.singleShot(0, self, self._type_chip_strip.scroll_to_start)
        self.page_bar.setVisible(False)
        self._layout_signature = (self._section_columns(), self._note_columns())

        rendered = True
        if self.current_view == "forum":
            self._render_forum_home()
        elif self.current_view == "section" and self.current_section_id is not None:
            self._render_section_page(self.current_section_id)
        elif self.current_view == "note" and self.current_note_id is not None:
            rendered = self._render_note_detail_page(self.current_note_id)
        elif self.current_view == "favorites" and self.current_fav_list_id is not None:
            rendered = self._render_favorites_page(self.current_fav_list_id)
        elif self.current_view == "tag" and self.current_tag:
            self._render_tag_page(self.current_tag)
        else:
            self.current_view = "forum"
            self._render_forum_home()

        if not rendered:
            return
        self._content_lay.addStretch(1)
        self._refresh_stats()

    # ------------------------------------------------------------------
    # Small builders
    # ------------------------------------------------------------------
    @property
    def _abs_align(self):
        return (Qt.AlignRight | Qt.AlignAbsolute) if self.i18n.is_rtl else (Qt.AlignLeft | Qt.AlignAbsolute)

    @staticmethod
    def _icon_button(text: str, tip: str = "", danger: bool = False, size: int = 30) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("IconDangerBtn" if danger else "IconBtn")
        b.setFixedSize(size, size)
        b.setCursor(Qt.PointingHandCursor)
        if tip:
            b.setToolTip(tip)
        return b

    def _page_header(self, icon: str, title: str, subtitle: str = "", actions: list[QWidget] | None = None) -> QFrame:
        hdr = QFrame()
        hdr.setObjectName("NbPageHeader")
        h = QHBoxLayout(hdr)
        h.setContentsMargins(0, 0, 0, 2)
        h.setSpacing(12)
        bubble = QLabel(icon)
        bubble.setObjectName("IconBubble")
        bubble.setFixedSize(46, 46)
        bubble.setAlignment(Qt.AlignCenter)
        h.addWidget(bubble)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel(title)
        t.setObjectName("PageTitle")
        t.setWordWrap(True)
        col.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("PageSubtitle")
            s.setWordWrap(True)
            col.addWidget(s)
        h.addLayout(col, 1)
        for a in actions or []:
            h.addWidget(a)
        return hdr

    def _grid(self, widgets: list[QWidget], cols: int) -> QWidget:
        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(10)
        for i, w in enumerate(widgets):
            g.addWidget(w, i // cols, i % cols, Qt.AlignTop)
        for c in range(cols):
            g.setColumnStretch(c, 1)
        return host

    # ------------------------------------------------------------------
    # View 1: Forum home (collapsible categories & sections)
    # ------------------------------------------------------------------
    def _load_collapsed_sections(self) -> set[int]:
        raw = self.service.get_setting("collapsed_section_ids", "[]")
        try:
            parsed = json.loads(raw) if raw else []
            if isinstance(parsed, list):
                return {int(x) for x in parsed}
        except (TypeError, ValueError):
            pass
        return set()

    def _save_collapsed_sections(self) -> None:
        try:
            self.service.set_setting("collapsed_section_ids", json.dumps(sorted(self._collapsed_section_ids)))
        except Exception:
            pass

    def _collapse_glyph(self, collapsed: bool) -> str:
        if not collapsed:
            return "▾"
        return "◂" if self.i18n.is_rtl else "▸"

    def is_section_collapsed(self, section_id: int) -> bool:
        return int(section_id) in self._collapsed_section_ids

    def set_section_collapsed(self, section_id: int, collapsed: bool) -> None:
        sid = int(section_id)
        if collapsed:
            self._collapsed_section_ids.add(sid)
        else:
            self._collapsed_section_ids.discard(sid)
        self._save_collapsed_sections()
        entry = self._category_widgets.get(sid)
        if entry is not None:
            box, btn, kids_w = entry
            try:
                if kids_w is not None:
                    kids_w.setVisible(not collapsed)
                btn.setText(self._collapse_glyph(collapsed))
                btn.setToolTip(self.i18n.t("tip_expand_section" if collapsed else "tip_collapse_section"))
                box.setProperty("collapsed", "true" if collapsed else "false")
                box.style().unpolish(box)
                box.style().polish(box)
            except RuntimeError:
                self._category_widgets.pop(sid, None)

    def toggle_section_collapsed(self, section_id: int) -> bool:
        new_state = not self.is_section_collapsed(section_id)
        self.set_section_collapsed(section_id, new_state)
        return new_state

    def collapse_all_sections(self) -> None:
        for sid in list(self._category_widgets.keys()):
            self.set_section_collapsed(sid, True)

    def expand_all_sections(self) -> None:
        for sid in list(self._category_widgets.keys()):
            self.set_section_collapsed(sid, False)

    def _build_home_voice_sync_banner(self) -> QFrame:
        """Compact, prominent Voice-First + USB Sync hero strip at the top of the Home workspace."""
        card = QFrame()
        card.setObjectName("HomeVoiceSyncBanner")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(10)

        btn_voice = QPushButton(self.i18n.t("btn_quick_voice_note"))
        btn_voice.setFixedHeight(38)
        btn_voice.setCursor(Qt.PointingHandCursor)
        btn_voice.setStyleSheet(
            "QPushButton { font-size: 13px; font-weight: 700; border-radius: 10px; padding: 4px 16px; "
            "background: #059669; color: white; border: none; }"
            "QPushButton:hover { background: #047857; }"
        )
        btn_voice.setToolTip(self.i18n.t("voice_notes_banner_hint"))
        btn_voice.clicked.connect(self._on_open_quick_voice)
        top.addWidget(btn_voice)

        hint_lbl = ElidedLabel(self.i18n.t("voice_notes_banner_hint"))
        hint_lbl.setObjectName("SectionDesc")
        hint_lbl.setToolTip(self.i18n.t("voice_notes_banner_hint"))
        top.addWidget(hint_lbl, 1)

        btn_sync = QPushButton(self.i18n.t("btn_usb_sync"))
        btn_sync.setObjectName("SecondaryBtn")
        btn_sync.setFixedHeight(38)
        btn_sync.setCursor(Qt.PointingHandCursor)
        btn_sync.setToolTip(self.i18n.t("tip_usb_sync"))
        btn_sync.clicked.connect(self._on_open_usb_sync)
        top.addWidget(btn_sync)
        outer.addLayout(top)

        # Quick visual strip of recent voice notes by their distinctive random picture icon
        recent_voice = self.service.get_audio_radio_feed(limit=10)
        if recent_voice:
            strip = QHBoxLayout()
            strip.setSpacing(6)
            for clip in recent_voice:
                ic = str(clip.get("icon") or "🎙️").strip()
                dur = format_duration_ms(int(clip.get("duration_ms") or 0))
                b = QPushButton(f"{ic} ▶")
                b.setObjectName("ToggleChip")
                b.setFixedHeight(32)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet("font-size: 15px; padding: 2px 8px;")
                b.setToolTip(f"{ic} {clip.get('title') or ''} · {dur}")
                b.clicked.connect(lambda _=False, c=clip: self._on_play_single_clip(c))
                strip.addWidget(b)
            strip.addStretch(1)
            outer.addLayout(strip)
        return card

    def _render_forum_home(self) -> None:
        secs = self.service.list_sections()
        if not secs:
            self._content_lay.addWidget(
                make_empty_state("🗂️", self.i18n.t("forum_empty"), self.i18n.t("forum_empty_hint"))
            )
            return

        by_parent: dict[int | None, list[dict[str, Any]]] = {}
        for s in secs:
            by_parent.setdefault(s["parent_id"], []).append(s)

        def descendants(sec_id: int, seen: set[int] | None = None) -> list[dict[str, Any]]:
            visited = seen if seen is not None else {sec_id}
            out: list[dict[str, Any]] = []
            for child in by_parent.get(sec_id, []):
                cid = int(child["id"])
                if cid in visited:
                    continue
                visited.add(cid)
                if child.get("accepts_notes"):
                    out.append(child)
                out.extend(descendants(cid, visited))
            return out

        cols = self._section_columns()
        loose: list[QWidget] = []

        def flush_loose() -> None:
            if loose:
                self._content_lay.addWidget(self._grid(list(loose), cols))
                loose.clear()

        top_nodes = by_parent.get(None, [])
        if self.current_category_id is not None:
            matched_nodes = [t for t in top_nodes if int(t["id"]) == int(self.current_category_id)]
            if matched_nodes:
                top_nodes = matched_nodes
            else:
                self.current_category_id = None

        for top in top_nodes:
            if top["accepts_notes"]:
                loose.append(self._make_section_card(top))
                for child_sec in descendants(int(top["id"])):
                    loose.append(self._make_section_card(child_sec))
                continue
            flush_loose()
            sid = int(top["id"])
            collapsed = self.is_section_collapsed(sid)
            box = QFrame()
            box.setObjectName("ForumCategoryBox")
            box.setProperty("section_id", sid)
            box.setProperty("collapsed", "true" if collapsed else "false")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 6, 10, 8)
            bl.setSpacing(6)
            hdr_widget, btn_collapse = self._make_category_header(top, collapsed=collapsed)
            bl.addWidget(hdr_widget)
            kids = descendants(sid)
            kids_w: QWidget | None = None
            if kids:
                kids_w = self._grid([self._make_section_card(k) for k in kids], cols)
                bl.addWidget(kids_w)
                if collapsed:
                    kids_w.setVisible(False)
            self._category_widgets[sid] = (box, btn_collapse, kids_w)
            self._content_lay.addWidget(box)
        flush_loose()

    def _make_category_header(self, sec: dict[str, Any], *, collapsed: bool) -> tuple[QFrame, QPushButton]:
        sid = int(sec["id"])
        hdr_frame = ClickableFrame()
        hdr_frame.setObjectName("ForumCategoryHeader")
        hdr_frame.clicked.connect(lambda cid=sid: self.toggle_section_collapsed(cid))
        hdr_frame.setContextMenuPolicy(Qt.CustomContextMenu)
        hdr_frame.customContextMenuRequested.connect(
            lambda pos, w=hdr_frame, s=sec: self._on_category_nav_context(w, pos, s)
        )

        hdr = QHBoxLayout(hdr_frame)
        hdr.setContentsMargins(2, 0, 2, 0)
        hdr.setSpacing(4)

        btn_collapse = QPushButton(self._collapse_glyph(collapsed))
        btn_collapse.setObjectName("SectionCollapseBtn")
        btn_collapse.setFixedSize(26, 26)
        btn_collapse.setCursor(Qt.PointingHandCursor)
        btn_collapse.setToolTip(self.i18n.t("tip_expand_section" if collapsed else "tip_collapse_section"))
        btn_collapse.clicked.connect(lambda _=False, cid=sid: self.toggle_section_collapsed(cid))
        hdr.addWidget(btn_collapse)

        desc = (sec.get("description") or "").strip()
        if desc:
            title = QLabel(f"{sec['icon']}  {sec['name']}")
            title.setObjectName("SectionTitle")
            title.setAlignment(self._abs_align | Qt.AlignVCenter)
            title.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            title.setToolTip(f"{sec['name']}\n{desc}")
            hdr.addWidget(title)
            desc_lbl = ElidedLabel(f"— {desc}")
            desc_lbl.setObjectName("SectionDesc")
            desc_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
            desc_lbl.setToolTip(desc)
            hdr.addWidget(desc_lbl, 1)
        else:
            title = ElidedLabel(f"{sec['icon']}  {sec['name']}")
            title.setObjectName("SectionTitle")
            title.setAlignment(self._abs_align | Qt.AlignVCenter)
            hdr.addWidget(title, 1)

        cnt = QLabel(self.i18n.t("section_notes_count", count=sec["notes_count"]))
        cnt.setObjectName("StickyTagChip")
        hdr.addWidget(cnt)
        hdr.addSpacing(2)
        hdr.addWidget(self._action_btn("▲", lambda cid=sid: self._move_section(cid, -1)))
        hdr.addWidget(self._action_btn("▼", lambda cid=sid: self._move_section(cid, 1)))
        hdr.addWidget(self._action_btn("✎", lambda s=sec: self._on_edit_section(s)))
        hdr.addWidget(self._action_btn("✕", lambda cid=sid: self._on_delete_section(cid), danger=True))
        return hdr_frame, btn_collapse

    def _action_btn(self, text: str, fn, danger: bool = False) -> QPushButton:
        b = self._icon_button(text, danger=danger, size=28)
        b.clicked.connect(lambda _=False, f=fn: f())
        return b

    def _make_section_card(self, sec: dict[str, Any]) -> QFrame:
        card = ClickableFrame()
        card.setObjectName("ForumSectionCard")
        card.clicked.connect(lambda sid=sec["id"]: self.open_section(sid))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 8)
        cl.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(10)
        bubble = QLabel(sec["icon"])
        bubble.setObjectName("IconBubble")
        bubble.setFixedSize(42, 42)
        bubble.setAlignment(Qt.AlignCenter)
        head.addWidget(bubble, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(sec["name"])
        t.setObjectName("CardHeading")
        t.setWordWrap(True)
        t.setAlignment(self._abs_align)
        col.addWidget(t)
        if sec.get("description"):
            d = ElidedLabel(sec["description"])
            d.setObjectName("SectionDesc")
            d.setAlignment(self._abs_align | Qt.AlignVCenter)
            d.setToolTip(sec["description"])
            col.addWidget(d)
        head.addLayout(col, 1)
        cl.addLayout(head)

        meta = QHBoxLayout()
        meta.setSpacing(6)
        cnt = QLabel(self.i18n.t("section_notes_count", count=sec["notes_count"]))
        cnt.setObjectName("StickyTagChip")
        meta.addWidget(cnt)
        if sec.get("latest_note_excerpt"):
            ex = ElidedLabel(sec["latest_note_excerpt"])
            ex.setObjectName("LatestNoteExcerpt")
            meta.addWidget(ex, 1)
        else:
            meta.addStretch(1)
        cl.addLayout(meta)

        foot = QHBoxLayout()
        foot.setSpacing(0)
        foot.addWidget(self._action_btn("▲", lambda sid=sec["id"]: self._move_section(sid, -1)))
        foot.addWidget(self._action_btn("▼", lambda sid=sec["id"]: self._move_section(sid, 1)))
        foot.addWidget(self._action_btn("✎", lambda s=sec: self._on_edit_section(s)))
        foot.addWidget(self._action_btn("✕", lambda sid=sec["id"]: self._on_delete_section(sid), danger=True))
        foot.addStretch(1)
        arrow = make_chevron(self.i18n.is_rtl, "PanelTitle")
        arrow.setStyleSheet("font-size: 20px;")
        foot.addWidget(arrow)
        cl.addLayout(foot)
        return card

    # ------------------------------------------------------------------
    # View 2: Section page (note cards, filters, pagination)
    # ------------------------------------------------------------------
    def _render_section_page(self, section_id: int) -> None:
        sec = self.service.get_section(section_id)
        if sec is not None:
            btn_edit = self._icon_button("✎", self.i18n.t("btn_edit"), size=30)
            btn_edit.clicked.connect(lambda _=False, s=sec: self._on_edit_section(s))
            self._set_top_actions([btn_edit])

        # Paging happens inside SQLite (COUNT + LIMIT/OFFSET): only the visible page is ever loaded.
        paged = self.service.list_notes_page(
            page=self.current_page,
            section_id=section_id,
            filter_mode=self.filter_mode,
            note_types=self.selected_note_types if self.selected_note_types else None,
        )
        self.current_page = paged["page"]
        items = paged["items"]

        if not items:
            self._content_lay.addWidget(
                make_empty_state("🗒️", self.i18n.t("section_empty"), self.i18n.t("section_empty_hint"))
            )
            return

        self._content_lay.addWidget(self._grid([self._make_topic_row(r) for r in items], self._note_columns()))

        if paged["total_pages"] > 1:
            self.page_bar.setVisible(True)
            self.page_lbl.setText(bidi_text(self.i18n.t("page_info", page=paged["page"], total=paged["total_pages"])))
            self.btn_prev_page.setEnabled(paged["page"] > 1)
            self.btn_next_page.setEnabled(paged["page"] < paged["total_pages"])

    def _type_label(self, row: dict[str, Any]) -> str:
        nt = row.get("note_type", "simple")
        label = self.i18n.t(f"type_filter_{nt}")
        if nt == "appointment":
            start = (row.get("appointment_data") or {}).get("start_display", "")
            if start:
                label = f"{label} • {start}"
        return label

    def _tag_chips(self, tags: list[str], limit: int = 12) -> QWidget:
        strip = HorizontalChipStrip(spacing=5, row_height=26, show_arrows=True)
        for tg in [t for t in tags if t][:limit]:
            chip = QPushButton(f"# {tg}")
            chip.setObjectName("StickyTagChip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(self.i18n.t("tip_filter_tag", tag=tg))
            chip.clicked.connect(lambda _=False, tag_val=tg: self.open_tag_view(tag_val))
            strip.add_widget(chip)
        return strip

    def _note_copy_text(self, row: dict[str, Any]) -> str:
        parts = [str(row.get("body") or row.get("plain_body") or "").strip()]
        nt = row.get("note_type", "simple")
        if nt == "bookmark" and (row.get("bookmark_data") or {}).get("url"):
            parts.append(str(row["bookmark_data"]["url"]))
        elif nt == "citation" and (row.get("citation_data") or {}).get("quote_text"):
            parts.append(f"❝ {row['citation_data']['quote_text']} ❞")
        elif nt == "contact" and row.get("contact_data"):
            cd = row["contact_data"]
            for k in ("full_name", "email", "home_address", "work_address"):
                if cd.get(k):
                    parts.append(str(cd[k]))
            for ph in cd.get("phones") or []:
                parts.append(f"{ph.get('label', '')}: {ph.get('phone_number', '')}".strip(": "))
        return "\n".join(p for p in parts if p)

    def _make_topic_row(self, row: dict[str, Any]) -> QFrame:
        nt = row.get("note_type", "simple")
        card = ClickableFrame()
        card.setObjectName("StickyNoteCard")
        card.setProperty("pinned", "true" if row.get("is_pinned") else "false")
        card.clicked.connect(lambda nid=row["id"]: self.open_note_detail(nid))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 10)
        cl.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        ic_str = row.get("icon", "📝")
        icon = QLabel(ic_str)
        icon.setFixedSize(26, 26)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet("font-size: 16px;")
        icon.setToolTip(icon_tooltip(self.i18n.lang, ic_str, self._type_label(row)))
        top.addWidget(icon)
        top.addWidget(make_badge(self._type_label(row), nt))
        if row.get("is_pinned"):
            top.addWidget(make_badge(f"📌 {self.i18n.t('pinned_badge')}", None, "PinBadge"))
        if row.get("audio_attachments"):
            top.addWidget(make_badge(f"🎙️ {len(row['audio_attachments'])}", None, "StickyTagChip"))
        top.addStretch(1)
        if nt == "bookmark" and (row.get("bookmark_data") or {}).get("url"):
            u = row["bookmark_data"]["url"]
            b_ext = QPushButton(self.i18n.t("btn_open_external_url"))
            b_ext.setObjectName("SecondaryBtn")
            b_ext.setCursor(Qt.PointingHandCursor)
            b_ext.clicked.connect(lambda _=False, url=u: QDesktopServices.openUrl(QUrl(url)))
            top.addWidget(b_ext)

        b_send_w = self._icon_button("📡", self.i18n.t("btn_send_wireless"), size=28)
        b_send_w.clicked.connect(lambda _=False, nid=row["id"]: self._on_open_usb_sync(preselected_note_ids=[int(nid)]))
        top.addWidget(b_send_w)

        b_fav = self._icon_button("⭐", self.i18n.t("btn_add_to_favorites"), size=28)
        b_fav.clicked.connect(lambda _=False, nid=row["id"], b=b_fav: self._on_note_favorites_menu(nid, b))
        top.addWidget(b_fav)

        b_cp = self._icon_button("📋", self.i18n.t("tip_copy_note"), size=28)
        b_cp.clicked.connect(lambda _=False, r=row, b=b_cp: copy_to_clipboard(self._note_copy_text(r), b))
        top.addWidget(b_cp)
        cl.addLayout(top)

        ex_lbl = QLabel(row.get("excerpt_25") or row.get("plain_body") or "")
        ex_lbl.setObjectName("StickyBody")
        ex_lbl.setWordWrap(True)
        ex_lbl.setAlignment(self._abs_align)
        cl.addWidget(ex_lbl)

        tags = row.get("tags_list") or []
        if tags:
            cl.addWidget(self._tag_chips(list(tags)))

        t_lbl = QLabel(bidi_text(f"🕒 {row.get('updated_at', '')}   ·   💬 {row.get('comments_count', 0)}"))
        t_lbl.setObjectName("StickyTime")
        t_lbl.setAlignment(self._abs_align)
        cl.addWidget(t_lbl)
        return card

    # ------------------------------------------------------------------
    # View 3: Note detail (all types + images + audio + comments with edit/copy/multi-select)
    # ------------------------------------------------------------------
    def _make_audio_clip_widget(self, clip: dict[str, Any], allow_delete: bool = True) -> AudioClipWidget:
        w = AudioClipWidget(
            clip,
            play_tip=self.i18n.t("tip_audio_play"),
            export_tip=self.i18n.t("tip_audio_export"),
            delete_tip=self.i18n.t("tip_audio_delete"),
            allow_export=True,
            allow_delete=allow_delete,
        )
        cur = self.audio.current_item
        if self.audio.is_playing and cur and cur.get("id") == clip.get("id"):
            w.set_playing(True)
        w.play_requested.connect(self._on_play_single_clip)
        w.export_requested.connect(self._on_export_single_audio_clip)
        w.delete_requested.connect(self._on_delete_audio_clip)
        self._audio_widgets.append(w)
        return w

    def _render_note_detail_page(self, note_id: int) -> bool:
        note = self.service.get_note(note_id)
        if note is None:
            self.go_home()
            return False

        abs_align = self._abs_align
        nt = note.get("note_type", "simple")

        wrap = QWidget()
        wrap.setMaximumWidth(DETAIL_MAX_WIDTH)
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(12)

        # Compact contextual actions integrated right into the breadcrumb bar
        arrow = "→" if self.i18n.is_rtl else "←"
        b_back = self._icon_button(arrow, self.i18n.t("btn_back"), size=30)
        b_back.clicked.connect(self._on_back_from_note)

        b_pin = self._icon_button("📌", self.i18n.t("tip_pin_note"), size=30)
        b_pin.setCheckable(True)
        b_pin.setChecked(bool(note.get("is_pinned")))
        b_pin.clicked.connect(lambda: self._on_toggle_pin(note_id))

        b_fav = self._icon_button("⭐", self.i18n.t("btn_add_to_favorites"), size=30)
        b_fav.clicked.connect(lambda _=False, nid=note_id, b=b_fav: self._on_note_favorites_menu(nid, b))

        b_copy = self._icon_button("📋", self.i18n.t("tip_copy_note"), size=30)
        b_copy.clicked.connect(
            lambda _=False, n=note, b=b_copy: copy_to_clipboard(self._note_copy_text(n), b)
        )

        b_rec = QPushButton("🎙️")
        b_rec.setObjectName("AudioRecBtn")
        b_rec.setProperty("compact", "true")
        b_rec.setProperty("recording", "false")
        b_rec.setFixedSize(30, 30)
        b_rec.setCursor(Qt.PointingHandCursor)
        b_rec.setToolTip(self.i18n.t("btn_voice_record"))
        b_rec.clicked.connect(lambda _=False, nid=note_id, b=b_rec: self._on_toggle_voice_record("note", nid, b))

        b_imp_au = self._icon_button("📎", self.i18n.t("btn_voice_import"), size=30)
        b_imp_au.clicked.connect(lambda _=False, nid=note_id: self._on_attach_audio_file(nid, None))

        b_send_w = self._icon_button("📡", self.i18n.t("btn_send_wireless"), size=30)
        b_send_w.clicked.connect(lambda _=False, nid=note_id: self._on_open_usb_sync(preselected_note_ids=[int(nid)]))

        b_ed = self._icon_button("✎", self.i18n.t("btn_edit"), size=30)
        b_ed.clicked.connect(lambda: self._on_edit_note(note))

        b_del = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=30)
        b_del.clicked.connect(lambda: self._on_delete_note(note_id))

        self._set_top_actions([b_back, b_pin, b_fav, b_copy, b_rec, b_imp_au, b_send_w, b_ed, b_del])

        card = QFrame()
        card.setObjectName("NoteDetailCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(12)

        meta = QHBoxLayout()
        meta.setSpacing(6)
        ic_str = note.get("icon", "📝")
        ic = QLabel(ic_str)
        ic.setFixedSize(32, 32)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet("font-size: 22px;")
        ic.setToolTip(icon_tooltip(self.i18n.lang, ic_str, self._type_label(note)))
        meta.addWidget(ic)
        meta.addWidget(make_badge(self._type_label(note), nt))
        if note.get("is_pinned"):
            meta.addWidget(make_badge(f"📌 {self.i18n.t('pinned_badge')}", None, "PinBadge"))
        meta.addStretch(1)
        when = QLabel(bidi_text(f"🕒 {note.get('updated_at', '')}"))
        when.setObjectName("StickyTime")
        meta.addWidget(when)
        cl.addLayout(meta)

        body_lbl = QLabel(note.get("body") or "")
        body_lbl.setObjectName("StickyBody")
        body_lbl.setStyleSheet("font-size: 15px;")
        body_lbl.setWordWrap(True)
        body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body_lbl.setAlignment(abs_align)
        cl.addWidget(body_lbl)

        # Specialized detail sections
        if nt == "contact" and note.get("contact_data"):
            self._render_contact_box(cl, note["contact_data"], note.get("linked_locations") or [], abs_align)
        elif nt == "location" and note.get("location_data"):
            self._render_location_box(cl, note["location_data"], abs_align)
        elif nt == "bookmark" and note.get("bookmark_data"):
            self._render_bookmark_box(cl, note["bookmark_data"], abs_align)
        elif nt == "citation" and note.get("citation_data"):
            self._render_citation_box(cl, note["citation_data"], abs_align)
        elif nt == "procedure" and note.get("procedure_data"):
            self._render_procedure_box(cl, note["procedure_data"], abs_align)
        elif nt == "appointment" and note.get("appointment_data"):
            self._render_appointment_box(cl, note["appointment_data"], abs_align)
        elif nt == "meter" and note.get("meter_data"):
            self._render_meter_box(cl, note["meter_data"], abs_align)
        elif nt == "product" and note.get("product_data"):
            self._render_product_box(cl, note["product_data"], abs_align)
        elif nt == "comparison" and note.get("comparison_data"):
            self._render_comparison_box(cl, note["comparison_data"], abs_align)
        elif nt == "environment" and note.get("environment_data"):
            self._render_environment_box(cl, note["environment_data"], abs_align)
        elif nt == "bio" and note.get("bio_data"):
            self._render_bio_box(cl, note["bio_data"], abs_align)
        elif nt == "engineering" and note.get("engineering_data"):
            self._render_engineering_box(cl, note["engineering_data"], abs_align)

        # Attached voice recordings on the note
        for au in note.get("audio_attachments") or []:
            cl.addWidget(self._make_audio_clip_widget(au, allow_delete=True))

        # Attached images
        for im in note.get("images") or []:
            p = Path(str(im.get("path") or ""))
            if p.exists():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    im_lbl = QLabel()
                    im_lbl.setObjectName("NoteImage")
                    im_lbl.setAlignment(Qt.AlignCenter)
                    im_lbl.setPixmap(rounded_pixmap(pm.scaledToWidth(min(pm.width(), 640), Qt.SmoothTransformation), 12))
                    cl.addWidget(im_lbl)
                if im.get("caption"):
                    cap = QLabel(im["caption"])
                    cap.setObjectName("SectionDesc")
                    cap.setAlignment(Qt.AlignCenter)
                    cap.setWordWrap(True)
                    cl.addWidget(cap)

        tag_list = note.get("tags_list") or [t.strip() for t in str(note.get("tags") or "").replace("،", ",").split(",")]
        if any(tag_list):
            cl.addWidget(self._tag_chips([t for t in tag_list if t], limit=12))
        wl.addWidget(card)

        # Integrated comments (with consecutive multi-selection copy, edit, quick copy & voice comments)
        comments = self.service.list_comments(note_id)
        self._comment_rows_order = list(comments)
        valid_cids = {int(c["id"]) for c in comments}
        self._selected_comment_ids &= valid_cids

        c_box = QFrame()
        c_box.setObjectName("NoteDetailCard")
        c_lay = QVBoxLayout(c_box)
        c_lay.setContentsMargins(18, 14, 18, 14)
        c_lay.setSpacing(8)
        c_hdr = QLabel(self.i18n.t("comments_title", count=len(comments)))
        c_hdr.setObjectName("CardHeading")
        c_lay.addWidget(c_hdr)

        # Contextual multi-comment copy bar (appears when 1+ comments are selected)
        sel_bar = QFrame()
        sel_bar.setObjectName("CommentSelectionBar")
        sbl = QHBoxLayout(sel_bar)
        sbl.setContentsMargins(12, 6, 12, 6)
        sbl.setSpacing(8)
        sel_lbl = QLabel("")
        sel_lbl.setObjectName("PanelTitle")
        sbl.addWidget(sel_lbl, 1)
        sel_copy = QPushButton("")
        sel_copy.setCursor(Qt.PointingHandCursor)
        sel_copy.clicked.connect(self._on_copy_selected_comments)
        sbl.addWidget(sel_copy)
        sel_clear = QPushButton(self.i18n.t("btn_clear_selection"))
        sel_clear.setObjectName("SecondaryBtn")
        sel_clear.setCursor(Qt.PointingHandCursor)
        sel_clear.clicked.connect(self._clear_comment_selection)
        sbl.addWidget(sel_clear)
        sel_bar.setVisible(False)
        c_lay.addWidget(sel_bar)
        self._comment_sel_bar = sel_bar
        self._comment_sel_lbl = sel_lbl
        self._comment_sel_copy_btn = sel_copy

        for idx, cm in enumerate(comments):
            cid = int(cm["id"])
            cm_f = QFrame()
            cm_f.setObjectName("CommentCard")
            is_sel = cid in self._selected_comment_ids
            cm_f.setProperty("selected", "true" if is_sel else "false")
            cml = QHBoxLayout(cm_f)
            cml.setContentsMargins(10, 8, 8, 8)
            cml.setSpacing(8)

            chk = QCheckBox()
            chk.setChecked(is_sel)
            chk.setToolTip(self.i18n.t("tip_select_comment"))
            chk.clicked.connect(lambda checked, c_idx=idx, c_id=cid: self._on_comment_select_toggled(c_idx, c_id, checked))
            cml.addWidget(chk, 0, Qt.AlignTop)

            self._comment_card_widgets[cid] = (cm_f, chk)

            if self._editing_comment_id == cid:
                ed_col = QVBoxLayout()
                ed_col.setSpacing(6)
                ed_top = QHBoxLayout()
                ed_top.setSpacing(6)
                ed_ic = _build_icon_combo(cm.get("icon", "💬"), lang=self.i18n.lang)
                ed_top.addWidget(ed_ic, 0, Qt.AlignTop)
                ed_txt = QTextEdit()
                ed_txt.setFixedHeight(64)
                ed_txt.setPlainText(cm["body"])
                _apply_text_direction(ed_txt, self.i18n.is_rtl)
                ed_top.addWidget(ed_txt, 1)
                ed_col.addLayout(ed_top)
                ed_btns = QHBoxLayout()
                ed_btns.setSpacing(6)
                b_cp_ed = self._icon_button("📋", self.i18n.t("tip_copy_field"), size=28)
                b_cp_ed.clicked.connect(lambda _=False, t=ed_txt, b=b_cp_ed: copy_to_clipboard(t.toPlainText(), b))
                ed_btns.addWidget(b_cp_ed)
                ed_btns.addStretch(1)
                b_cancel_ed = QPushButton(self.i18n.t("btn_cancel"))
                b_cancel_ed.setObjectName("SecondaryBtn")
                b_cancel_ed.setCursor(Qt.PointingHandCursor)
                b_cancel_ed.clicked.connect(self._on_cancel_edit_comment)
                ed_btns.addWidget(b_cancel_ed)
                b_save_ed = QPushButton(self.i18n.t("btn_save"))
                b_save_ed.setCursor(Qt.PointingHandCursor)
                b_save_ed.clicked.connect(
                    lambda _=False, c_id=cid, t=ed_txt, cb=ed_ic: self._on_save_edit_comment(c_id, t.toPlainText(), str(cb.currentData() or "💬"))
                )
                ed_btns.addWidget(b_save_ed)
                ed_col.addLayout(ed_btns)
                cml.addLayout(ed_col, 1)
            else:
                cm_ic = QLabel(cm.get("icon", "💬"))
                cm_ic.setFixedSize(26, 26)
                cm_ic.setAlignment(Qt.AlignCenter)
                cm_ic.setStyleSheet("font-size: 16px;")
                cm_ic.setToolTip(icon_tooltip(self.i18n.lang, cm.get("icon", "💬")))
                cml.addWidget(cm_ic, 0, Qt.AlignTop)

                col = QVBoxLayout()
                col.setSpacing(4)
                txt = QLabel(cm["body"])
                txt.setWordWrap(True)
                txt.setTextInteractionFlags(Qt.TextSelectableByMouse)
                txt.setAlignment(abs_align)
                col.addWidget(txt)
                for au in cm.get("audio_attachments") or []:
                    col.addWidget(self._make_audio_clip_widget(au, allow_delete=True))
                tm = QLabel(bidi_text(f"🕒 {cm['updated_at']}"))
                tm.setObjectName("StickyTime")
                col.addWidget(tm)
                cml.addLayout(col, 1)

                b_cp_c = self._icon_button("📋", self.i18n.t("tip_copy_comment"), size=28)
                b_cp_c.clicked.connect(lambda _=False, body=cm["body"], b=b_cp_c: copy_to_clipboard(body, b))
                cml.addWidget(b_cp_c, 0, Qt.AlignTop)

                b_au_c = QPushButton("🎙️")
                b_au_c.setObjectName("AudioRecBtn")
                b_au_c.setProperty("compact", "true")
                b_au_c.setProperty("recording", "false")
                b_au_c.setFixedSize(28, 28)
                b_au_c.setCursor(Qt.PointingHandCursor)
                b_au_c.setToolTip(self.i18n.t("btn_voice_record"))
                b_au_c.clicked.connect(lambda _=False, nid=note_id, c_id=cid, b=b_au_c: self._on_toggle_voice_record("comment_existing", c_id, b, note_id=nid))
                cml.addWidget(b_au_c, 0, Qt.AlignTop)

                b_ed_c = self._icon_button("✎", self.i18n.t("btn_edit_comment"), size=28)
                b_ed_c.clicked.connect(lambda _=False, c_id=cid: self._on_start_edit_comment(c_id))
                cml.addWidget(b_ed_c, 0, Qt.AlignTop)

                b_dc = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=28)
                b_dc.clicked.connect(lambda _=False, c_id=cid: self._on_delete_comment(c_id))
                cml.addWidget(b_dc, 0, Qt.AlignTop)
            c_lay.addWidget(cm_f)

        self._sync_comment_selection_ui()

        # Add comment composer (fixed icon combo + text + copy + voice record + attach audio + add)
        add_c_row = QHBoxLayout()
        add_c_row.setSpacing(6)
        self._comment_icon_cb = _build_icon_combo("💬", lang=self.i18n.lang)
        add_c_row.addWidget(self._comment_icon_cb, 0, Qt.AlignTop)
        self._comment_ed = QTextEdit()
        self._comment_ed.setFixedHeight(58)
        self._comment_ed.setPlaceholderText(self.i18n.t("ph_comment"))
        _apply_text_direction(self._comment_ed, self.i18n.is_rtl)
        add_c_row.addWidget(self._comment_ed, 1)

        c_actions = QVBoxLayout()
        c_actions.setSpacing(4)
        b_add_c = QPushButton(self.i18n.t("btn_add_comment"))
        b_add_c.setCursor(Qt.PointingHandCursor)
        b_add_c.clicked.connect(lambda: self._on_add_comment(note_id))
        c_actions.addWidget(b_add_c)

        c_mini = QHBoxLayout()
        c_mini.setSpacing(4)
        b_cp_in = self._icon_button("📋", self.i18n.t("tip_copy_field"), size=28)
        b_cp_in.clicked.connect(lambda _=False, b=b_cp_in: copy_to_clipboard(self._comment_ed.toPlainText(), b))
        c_mini.addWidget(b_cp_in)
        b_rec_c = QPushButton("🎙️")
        b_rec_c.setObjectName("AudioRecBtn")
        b_rec_c.setProperty("compact", "true")
        b_rec_c.setProperty("recording", "false")
        b_rec_c.setFixedSize(32, 28)
        b_rec_c.setCursor(Qt.PointingHandCursor)
        b_rec_c.setToolTip(self.i18n.t("btn_voice_record"))
        b_rec_c.clicked.connect(lambda _=False, nid=note_id, b=b_rec_c: self._on_toggle_voice_record("comment_new", nid, b))
        c_mini.addWidget(b_rec_c)
        b_att_c = self._icon_button("📎", self.i18n.t("btn_voice_import"), size=28)
        b_att_c.clicked.connect(lambda _=False, nid=note_id: self._on_attach_voice_comment_file(nid))
        c_mini.addWidget(b_att_c)
        c_actions.addLayout(c_mini)
        add_c_row.addLayout(c_actions)
        c_lay.addLayout(add_c_row)
        wl.addWidget(c_box)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(wrap, 100)
        row.addStretch(1)
        self._content_lay.addLayout(row)
        return True

    # ------------------------------------------------------------------
    # View 4: Hierarchical Favorites (Folders & Pages)
    # ------------------------------------------------------------------
    def _make_favorite_node_card(self, node: dict[str, Any]) -> QFrame:
        nid = int(node["id"])
        is_folder = node.get("node_kind") == "folder"
        card = ClickableFrame()
        card.setObjectName("ForumSectionCard")
        card.clicked.connect(lambda fid=nid: self.open_favorite_list(fid))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 8)
        cl.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(10)
        bubble = QLabel(node.get("icon") or ("📁" if is_folder else "📄"))
        bubble.setObjectName("IconBubble")
        bubble.setFixedSize(42, 42)
        bubble.setAlignment(Qt.AlignCenter)
        head.addWidget(bubble, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(node["name"])
        t.setObjectName("CardHeading")
        t.setWordWrap(True)
        t.setAlignment(self._abs_align)
        col.addWidget(t)
        if node.get("description"):
            d = ElidedLabel(node["description"])
            d.setObjectName("SectionDesc")
            d.setAlignment(self._abs_align | Qt.AlignVCenter)
            col.addWidget(d)
        head.addLayout(col, 1)

        if is_folder:
            badge_txt = self.i18n.t(
                "favorites_folder_counts",
                folders=int(node.get("subfolders_count", 0)),
                pages=int(node.get("pages_count", 0)),
            )
        else:
            badge_txt = self.i18n.t("section_notes_count", count=int(node.get("items_count", 0)))
        head.addWidget(make_badge(badge_txt, None, "StickyTagChip"), 0, Qt.AlignTop)
        cl.addLayout(head)

        foot = QHBoxLayout()
        foot.setSpacing(4)
        foot.addStretch(1)
        b_ren = self._icon_button("✎", self.i18n.t("btn_rename"), size=26)
        b_ren.clicked.connect(lambda _=False, fid=nid: self._on_rename_favorite_node(fid))
        foot.addWidget(b_ren)
        b_del = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=26)
        b_del.clicked.connect(lambda _=False, fid=nid: self._on_delete_favorite_list(fid))
        foot.addWidget(b_del)
        cl.addLayout(foot)
        return card

    def _render_favorites_page(self, list_id: int) -> bool:
        fl = self.service.get_favorite_list(list_id)
        if fl is None:
            self.go_home()
            return False

        parent_id = fl.get("parent_id")
        actions: list[QWidget] = []
        if parent_id is not None:
            b_up = self._icon_button("→" if self.i18n.is_rtl else "←", self.i18n.t("btn_back"), size=30)
            b_up.clicked.connect(lambda _=False, pid=int(parent_id): self.open_favorite_list(pid))
            actions.append(b_up)

        if fl.get("node_kind") == "folder":
            btn_new_sub = self._icon_button("📁", self.i18n.t("btn_new_favorite_folder"), size=30)
            btn_new_sub.clicked.connect(lambda _=False, pid=list_id: self._on_create_favorite_folder(parent_id=pid))
            btn_new_pg = QPushButton("📄")
            btn_new_pg.setObjectName("EdgeRailPrimaryBtn")
            btn_new_pg.setFixedSize(30, 30)
            btn_new_pg.setCursor(Qt.PointingHandCursor)
            btn_new_pg.setToolTip(self.i18n.t("btn_new_favorite_page"))
            btn_new_pg.clicked.connect(lambda _=False, pid=list_id: self._on_create_favorite_list(parent_id=pid))
            btn_ren = self._icon_button("✎", self.i18n.t("btn_rename"), size=30)
            btn_ren.clicked.connect(lambda _=False, fid=list_id: self._on_rename_favorite_node(fid))
            btn_del_fl = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=30)
            btn_del_fl.clicked.connect(lambda _=False, fid=list_id: self._on_delete_favorite_list(fid))
            actions.extend([btn_new_sub, btn_new_pg, btn_ren, btn_del_fl])
            self._set_top_actions(actions)

            kids = self.service.list_favorite_lists(parent_id=list_id, all_nodes=False)
            subfolders = [k for k in kids if k.get("node_kind") == "folder"]
            pages = [k for k in kids if k.get("node_kind") != "folder"]
            if not subfolders and not pages:
                self._content_lay.addWidget(
                    make_empty_state("📁", self.i18n.t("favorites_folder_empty"), self.i18n.t("favorites_folder_empty_hint"))
                )
                return True

            cols = self._section_columns()
            if subfolders:
                box_f = QFrame()
                box_f.setObjectName("ForumCategoryBox")
                bf = QVBoxLayout(box_f)
                bf.setContentsMargins(10, 8, 10, 10)
                bf.setSpacing(6)
                hf = QLabel(f"📁  {self.i18n.t('favorites_subfolders_hdr')} ({len(subfolders)})")
                hf.setObjectName("SectionTitle")
                hf.setAlignment(self._abs_align | Qt.AlignVCenter)
                bf.addWidget(hf)
                bf.addWidget(self._grid([self._make_favorite_node_card(k) for k in subfolders], cols))
                self._content_lay.addWidget(box_f)
            if pages:
                box_p = QFrame()
                box_p.setObjectName("ForumCategoryBox")
                bp = QVBoxLayout(box_p)
                bp.setContentsMargins(10, 8, 10, 10)
                bp.setSpacing(6)
                hp = QLabel(f"📄  {self.i18n.t('favorites_pages_hdr')} ({len(pages)})")
                hp.setObjectName("SectionTitle")
                hp.setAlignment(self._abs_align | Qt.AlignVCenter)
                bp.addWidget(hp)
                bp.addWidget(self._grid([self._make_favorite_node_card(k) for k in pages], cols))
                self._content_lay.addWidget(box_p)
            return True

        notes = self.service.get_favorite_list_notes(list_id)
        btn_add_existing = QPushButton("＋")
        btn_add_existing.setObjectName("EdgeRailPrimaryBtn")
        btn_add_existing.setFixedSize(30, 30)
        btn_add_existing.setCursor(Qt.PointingHandCursor)
        btn_add_existing.setToolTip(self.i18n.t("btn_add_note_to_fav"))
        btn_add_existing.clicked.connect(lambda: self._on_pick_note_for_favorite_list(list_id))

        btn_ren = self._icon_button("✎", self.i18n.t("btn_rename"), size=30)
        btn_ren.clicked.connect(lambda _=False, fid=list_id: self._on_rename_favorite_node(fid))

        btn_del_fl = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=30)
        btn_del_fl.clicked.connect(lambda: self._on_delete_favorite_list(list_id))
        actions.extend([btn_del_fl, btn_ren, btn_add_existing])
        self._set_top_actions(actions)

        if not notes:
            self._content_lay.addWidget(
                make_empty_state("📄", self.i18n.t("favorites_empty"), self.i18n.t("favorites_empty_hint"))
            )
            return True

        abs_align = self._abs_align
        for row in notes:
            nt = row.get("note_type", "simple")
            card = QFrame()
            card.setObjectName("FavStreamCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 12, 16, 12)
            cl.setSpacing(8)

            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            ic_str = row.get("icon", "📝")
            ic = QLabel(ic_str)
            ic.setFixedSize(26, 26)
            ic.setAlignment(Qt.AlignCenter)
            ic.setStyleSheet("font-size: 16px;")
            ic.setToolTip(icon_tooltip(self.i18n.lang, ic_str, self._type_label(row)))
            hdr.addWidget(ic)
            hdr.addWidget(make_badge(self._type_label(row), nt))
            if row.get("section_name"):
                hdr.addWidget(make_badge(f"📁 {row['section_name']}", None, "StickyTagChip"))
            hdr.addStretch(1)

            b_cp = self._icon_button("📋", self.i18n.t("tip_copy_note"), size=28)
            b_cp.clicked.connect(lambda _=False, r=row, b=b_cp: copy_to_clipboard(self._note_copy_text(r), b))
            hdr.addWidget(b_cp)

            b_open = QPushButton(self.i18n.t("btn_open_note"))
            b_open.setObjectName("SecondaryBtn")
            b_open.setCursor(Qt.PointingHandCursor)
            b_open.clicked.connect(lambda _=False, nid=row["id"]: self.open_note_detail(nid))
            hdr.addWidget(b_open)

            b_rm = self._icon_button("✕", self.i18n.t("btn_remove_from_fav"), danger=True, size=28)
            b_rm.clicked.connect(lambda _=False, lid=list_id, nid=row["id"]: self._toggle_note_in_fav(lid, nid, False))
            hdr.addWidget(b_rm)
            cl.addLayout(hdr)

            body_lbl = QLabel(row.get("body") or row.get("plain_body") or "")
            body_lbl.setObjectName("StickyBody")
            body_lbl.setWordWrap(True)
            body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            body_lbl.setAlignment(abs_align)
            cl.addWidget(body_lbl)

            for au in row.get("audio_attachments") or []:
                cl.addWidget(self._make_audio_clip_widget(au, allow_delete=False))

            tags = row.get("tags_list") or []
            if tags:
                cl.addWidget(self._tag_chips(list(tags)))

            meta_lbl = QLabel(bidi_text(f"🕒 {row.get('updated_at', '')}   ·   💬 {row.get('comments_count', 0)}"))
            meta_lbl.setObjectName("StickyTime")
            meta_lbl.setAlignment(abs_align)
            cl.addWidget(meta_lbl)
            self._content_lay.addWidget(card)
        return True

    # ------------------------------------------------------------------
    # View 5: Hashtag filtered view (triggered by clicking any #tag chip)
    # ------------------------------------------------------------------
    def _render_tag_page(self, tag: str) -> None:
        paged = self.service.list_notes_page(page=self.current_page, tag_filter=tag)
        self.current_page = paged["page"]
        items = paged["items"]
        if not items:
            self._content_lay.addWidget(make_empty_state("#", self.i18n.t("search_no_results")))
            return
        self._content_lay.addWidget(self._grid([self._make_topic_row(r) for r in items], self._note_columns()))
        if paged["total_pages"] > 1:
            self.page_bar.setVisible(True)
            self.page_lbl.setText(bidi_text(self.i18n.t("page_info", page=paged["page"], total=paged["total_pages"])))
            self.btn_prev_page.setEnabled(paged["page"] > 1)
            self.btn_next_page.setEnabled(paged["page"] < paged["total_pages"])

    def _on_back_from_note(self) -> None:
        if self.current_view == "forum" and self.current_category_id is not None:
            cat = self.service.get_section(self.current_category_id)
            if cat is not None:
                self.bc_lay.addWidget(sep())
                cat_lbl = ElidedLabel(f"{cat.get('icon', '📂')} {cat['name']}")
                cat_lbl.setObjectName("BreadcrumbCenterText")
                cat_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
                cat_lbl.setMinimumWidth(96)
                self.bc_lay.addWidget(cat_lbl, 1)
                elided_tail = True

        if self.current_section_id is not None:
            self.open_section(self.current_section_id)
        else:
            self.go_home()

    # --- detail boxes ---------------------------------------------------
    @staticmethod
    def _info_box(object_name: str = "EditorSectionPanel", spacing: int = 6) -> tuple[QFrame, QVBoxLayout]:
        box = QFrame()
        box.setObjectName(object_name)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(spacing)
        return box, lay

    def _meta_label(self, text: str, strong: bool = False, align=None) -> QLabel:
        lbl = QLabel(bidi_text(text))
        lbl.setObjectName("MetaLineStrong" if strong else "MetaLine")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lbl.setAlignment(align or self._abs_align)
        return lbl

    def _render_contact_box(self, cl: QVBoxLayout, cd: dict[str, Any], linked_locs: list[dict[str, Any]], abs_align) -> None:
        box, lay = self._info_box()
        lines: list[str] = []
        if cd.get("full_name"):
            lines.append(f"👤 {cd['full_name']}")
        if cd.get("email"):
            lines.append(f"✉️ {cd['email']}")
        if cd.get("home_address"):
            lines.append(f"🏠 {cd['home_address']}")
        if cd.get("work_address"):
            lines.append(f"🏢 {cd['work_address']}")
        if cd.get("latitude") is not None and cd.get("longitude") is not None:
            lines.append(f"📍 {cd['latitude']}, {cd['longitude']}")
        for ph in cd.get("phones") or []:
            lines.append(f"📞 {ph.get('label', '')}: {ph['phone_number']}")
        for ws in cd.get("websites") or []:
            lines.append(f"🌐 {ws.get('label', '')}: {ws['url']}")
        if not lines:
            lines = ["—"]
        for i, ln in enumerate(lines):
            lay.addWidget(self._meta_label(ln, strong=(i == 0 and bool(cd.get("full_name"))), align=abs_align))
        for lk in linked_locs:
            b = QPushButton(f"🗺️ {lk['title']} ({lk['geometry_type']})")
            b.setObjectName("SecondaryBtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, nid=lk["note_id"]: self.open_note_detail(nid))
            lay.addWidget(b)
        cl.addWidget(box)

    def _render_location_box(self, cl: QVBoxLayout, ld: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        m = ld.get("metrics") or {}
        chips = QWidget()
        flow = FlowLayout(chips, margin=0, h_spacing=6, v_spacing=6)
        for text in (
            f"🗺️ {ld.get('geometry_type', '')}",
            f"Pts: {m.get('points_count', 0)}",
            f"L: {m.get('length_m', 0)} m",
            f"A: {m.get('area_m2', 0)} m²",
        ):
            c = QLabel(text)
            c.setObjectName("StickyTagChip")
            flow.addWidget(c)
        lay.addWidget(chips)
        if ld.get("resolved_address"):
            lay.addWidget(self._meta_label(f"📍 {ld['resolved_address']}", align=abs_align))
        lay.addWidget(
            LocationGeometryPreviewWidget(
                ld.get("geometry_type", "point"), ld.get("points") or [], box, palette=get_palette(self.theme, self.scheme)
            )
        )
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        if ld.get("google_maps_url"):
            bg = QPushButton(self.i18n.t("btn_open_gmaps"))
            bg.setCursor(Qt.PointingHandCursor)
            bg.clicked.connect(lambda _=False, u=ld["google_maps_url"]: QDesktopServices.openUrl(QUrl(u)))
            btn_row.addWidget(bg)
        if ld.get("contact_note_id"):
            bc = QPushButton(f"📇 {ld.get('contact_title', '')}")
            bc.setObjectName("SecondaryBtn")
            bc.setCursor(Qt.PointingHandCursor)
            bc.clicked.connect(lambda _=False, cid=ld["contact_note_id"]: self.open_note_detail(cid))
            btn_row.addWidget(bc)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        cl.addWidget(box)

    def _render_bookmark_box(self, cl: QVBoxLayout, bd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box()
        if bd.get("site_name"):
            lay.addWidget(self._meta_label(f"🔗 {bd['site_name']}", strong=True, align=abs_align))
        url_lbl = QLabel(bd.get("url", ""))
        url_lbl.setObjectName("UrlText")
        url_lbl.setWordWrap(True)
        url_lbl.setLayoutDirection(Qt.LeftToRight)
        url_lbl.setAlignment(Qt.AlignLeft | Qt.AlignAbsolute)
        url_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(url_lbl)
        if bd.get("notes_summary"):
            s = QLabel(bd["notes_summary"])
            s.setObjectName("SectionDesc")
            s.setWordWrap(True)
            s.setAlignment(abs_align)
            lay.addWidget(s)
        btn_row = QHBoxLayout()
        btn = QPushButton(self.i18n.t("btn_open_external_url"))
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda _=False, u=bd["url"]: QDesktopServices.openUrl(QUrl(u)))
        btn_row.addWidget(btn)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)
        cl.addWidget(box)

    def _render_citation_box(self, cl: QVBoxLayout, cd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        q = QLabel(f"❝ {cd.get('quote_text', '')} ❞")
        q.setObjectName("QuoteText")
        q.setWordWrap(True)
        q.setTextInteractionFlags(Qt.TextSelectableByMouse)
        q.setAlignment(abs_align)
        lay.addWidget(q)
        meta = [cd.get("reference_name", ""), cd.get("author", ""), cd.get("publication_year", ""), cd.get("page_or_location", "")]
        meta_txt = " • ".join(str(x) for x in meta if x)
        if meta_txt:
            lay.addWidget(self._meta_label(meta_txt, strong=True, align=abs_align))
        for d in cd.get("custom_details") or []:
            lay.addWidget(self._meta_label(f"• {d['field_name']}: {d['field_value']}", align=abs_align))
        if cd.get("source_url"):
            bu = QPushButton(self.i18n.t("btn_open_external_url"))
            bu.setCursor(Qt.PointingHandCursor)
            bu.clicked.connect(lambda _=False, u=cd["source_url"]: QDesktopServices.openUrl(QUrl(u)))
            row = QHBoxLayout()
            row.addWidget(bu)
            row.addStretch(1)
            lay.addLayout(row)
        cl.addWidget(box)

    def _render_procedure_box(self, cl: QVBoxLayout, pd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        dom_key = f"proc_domain_{pd.get('domain', 'general')}"
        dom_label = self.i18n.t(dom_key) if dom_key != self.i18n.t(dom_key) else pd.get("domain", "general")
        lay.addWidget(self._meta_label(f"{dom_label}  •  ⏱️ {pd.get('total_duration_display', '0m')}", strong=True, align=abs_align))

        ingredients = pd.get("ingredients") or []
        if ingredients:
            ing_box, ilay = self._info_box("SubRowCard", spacing=4)
            ih = QLabel(f"📦 {self.i18n.t('lbl_proc_ingredients_hdr')}")
            ih.setObjectName("PanelTitle")
            ih.setAlignment(abs_align)
            ilay.addWidget(ih)
            for ing in ingredients:
                sp = f" ({ing['split_parts']} × {ing['per_part_quantity']} {ing['unit']})" if ing.get("split_parts", 1) > 1 else ""
                note_sfx = f" — {ing['notes']}" if ing.get("notes") else ""
                ilay.addWidget(self._meta_label(f"• {ing['name']}: {ing['quantity']} {ing['unit']}{sp}{note_sfx}", align=abs_align))
            lay.addWidget(ing_box)

        steps = pd.get("steps") or []
        if steps:
            stp_box, slay = self._info_box("SubRowCard", spacing=4)
            sh = QLabel(f"⏱️ {self.i18n.t('lbl_proc_steps_hdr')}")
            sh.setObjectName("PanelTitle")
            sh.setAlignment(abs_align)
            slay.addWidget(sh)
            for idx, st in enumerate(steps, start=1):
                slay.addWidget(
                    self._meta_label(f"{idx}. [{st['start_display']} {range_arrow(self.i18n.is_rtl)} {st['end_display']}]  {st['instruction']}", align=abs_align)
                )
            lay.addWidget(stp_box)
        cl.addWidget(box)

    def _render_appointment_box(self, cl: QVBoxLayout, ad: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        st_key = f"appt_status_{ad.get('status', 'scheduled')}"
        lay.addWidget(
            self._meta_label(f"📅 {self.i18n.t('lbl_appointment_details')}  •  {self.i18n.t(st_key)}", strong=True, align=abs_align)
        )
        when_txt = (
            f"☀️ {self.i18n.t('chk_appt_all_day')} ({ad.get('start_date', '')})"
            if ad.get("is_all_day")
            else f"🕒 {ad.get('start_display', '')}  {range_arrow(self.i18n.is_rtl)}  {ad.get('end_display', '')}"
        )
        lay.addWidget(self._meta_label(when_txt, align=abs_align))
        if ad.get("location_text"):
            lay.addWidget(self._meta_label(f"📍 {ad['location_text']}", align=abs_align))

        row = QHBoxLayout()
        row.setSpacing(6)
        if ad.get("linked_note_id"):
            ln_id = int(ad["linked_note_id"])
            bln = QPushButton(f"{self.i18n.t('btn_open_linked_note')} (#{ln_id})")
            bln.setCursor(Qt.PointingHandCursor)
            bln.clicked.connect(lambda _=False, nid=ln_id: self.open_note_detail(nid))
            row.addWidget(bln)
        bcal = QPushButton(self.i18n.t("btn_open_calendar"))
        bcal.setObjectName("SecondaryBtn")
        bcal.setCursor(Qt.PointingHandCursor)
        bcal.clicked.connect(self._on_open_calendar)
        row.addWidget(bcal)
        row.addStretch(1)
        lay.addLayout(row)
        cl.addWidget(box)

    def _make_currency_switcher(self, default_currency: str, on_change) -> tuple[QFrame, QComboBox, QLabel]:
        bar = QFrame(); bar.setObjectName("CurrencyBar")
        hl = QHBoxLayout(bar); hl.setContentsMargins(10, 6, 10, 6); hl.setSpacing(8)
        lbl = QLabel(self.i18n.t("lbl_display_currency")); lbl.setObjectName("FieldLabel"); hl.addWidget(lbl)
        cb = QComboBox(); cb.setFixedHeight(30)
        for cur in self.service.list_supported_currencies():
            cb.addItem(cur, cur)
        cb.setCurrentIndex(max(0, cb.findData(default_currency)))
        hl.addWidget(cb)
        rate_lbl = QLabel(""); rate_lbl.setObjectName("RateBadge"); hl.addWidget(rate_lbl, 1)
        b_mgr = QPushButton(self.i18n.t("btn_currencies")); b_mgr.setObjectName("SecondaryBtn"); b_mgr.setFixedHeight(30)
        b_mgr.clicked.connect(self._on_open_currencies); hl.addWidget(b_mgr)
        def _update() -> None:
            cur = str(cb.currentData() or default_currency)
            info = self.service.get_rate_relative_to_reference(cur)
            rate_lbl.setText(bidi_text(f"1 {info['ref']} = {info['rate_per_ref']} {cur}  ·  1 {cur} = {info['ref_per_unit']} {info['ref']}"))
            on_change(cur)
        cb.currentIndexChanged.connect(lambda _i: _update())
        return bar, cb, rate_lbl

    def _render_meter_box(self, cl: QVBoxLayout, md: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        base_cur, unit = md.get("currency", "EGP"), md.get("unit", "kWh")
        lay.addWidget(self._meta_label(f"⚡ {md.get('meter_type', '').title()}  •  #{md.get('meter_number', '—')}  •  {unit}", strong=True, align=abs_align))
        summary_lbl = QLabel(""); summary_lbl.setObjectName("UnitBadge"); summary_lbl.setWordWrap(True)
        rows_host = QWidget(); rows_lay = QVBoxLayout(rows_host); rows_lay.setContentsMargins(0, 0, 0, 0); rows_lay.setSpacing(4)
        def _render_cur(disp_cur: str) -> None:
            est = self.service.convert_currency(md.get("estimated_cost", 0.0), base_cur, disp_cur)
            summary_lbl.setText(bidi_text(f"{self.i18n.t('meter_total_cons')}: {md.get('total_consumption', 0)} {unit}   ·   {self.i18n.t('meter_avg_daily')}: {md.get('avg_daily', 0)} {unit}/d   ·   {self.i18n.t('meter_est_cost')}: {est} {disp_cur}"))
            self._clear_layout(rows_lay)
            for rd in md.get("readings") or []:
                c_cost = self.service.convert_currency(rd.get("cost", 0.0), base_cur, disp_cur)
                t = f"• {rd.get('reading_date', '—')}: {rd.get('value', 0)} {unit}  (Δ +{rd.get('delta', 0)} {unit} · {c_cost} {disp_cur})"
                if rd.get("note"):
                    t += f" — {rd['note']}"
                rows_lay.addWidget(self._meta_label(t, align=abs_align))
        bar, cb, _rl = self._make_currency_switcher(base_cur, _render_cur)
        lay.addWidget(bar); lay.addWidget(summary_lbl); lay.addWidget(rows_host)
        cb.currentIndexChanged.emit(cb.currentIndex()); cl.addWidget(box)

    def _render_product_box(self, cl: QVBoxLayout, pd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        base_cur = pd.get("currency", "EGP")
        hdr = "  •  ".join(x for x in [pd.get("brand", ""), pd.get("category", "")] if x) or "🏷️"
        lay.addWidget(self._meta_label(f"🏷️ {hdr}", strong=True, align=abs_align))
        summary_lbl = QLabel(""); summary_lbl.setObjectName("UnitBadge"); summary_lbl.setWordWrap(True)
        prices_host = QWidget(); prices_lay = QVBoxLayout(prices_host); prices_lay.setContentsMargins(0, 0, 0, 0); prices_lay.setSpacing(4)
        def _render_cur(disp_cur: str) -> None:
            mn = self.service.convert_currency(pd.get("min_price", 0.0), base_cur, disp_cur)
            mx = self.service.convert_currency(pd.get("max_price", 0.0), base_cur, disp_cur)
            summary_lbl.setText(bidi_text(f"{self.i18n.t('prod_min_price')}: {mn} {disp_cur}   ·   {self.i18n.t('prod_max_price')}: {mx} {disp_cur}   ·   {self.i18n.t('prod_change_pct')}: {pd.get('price_change_pct', 0)}%"))
            self._clear_layout(prices_lay)
            for pr in pd.get("prices") or []:
                conv = self.service.convert_currency(pr["price"], pr["currency"], disp_cur)
                orig = f" ({pr['price']} {pr['currency']})" if pr["currency"] != disp_cur else ""
                prices_lay.addWidget(self._meta_label(f"• {pr.get('store_name') or '—'}: {conv} {disp_cur}{orig}  [{pr.get('price_date', '')}]", align=abs_align))
        bar, cb, _rl = self._make_currency_switcher(base_cur, _render_cur)
        lay.addWidget(bar); lay.addWidget(summary_lbl); lay.addWidget(prices_host)
        cb.currentIndexChanged.emit(cb.currentIndex())
        if pd.get("specs"):
            sp_box, splay = self._info_box("SubRowCard", spacing=4)
            for sp in pd["specs"]:
                u = f" {sp['unit']}" if sp.get("unit") else ""
                splay.addWidget(self._meta_label(f"• {sp['spec_name']}: {sp['spec_value']}{u}", align=abs_align))
            lay.addWidget(sp_box)
        cl.addWidget(box)

    def _render_comparison_box(self, cl: QVBoxLayout, cd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        table_host = QFrame(); table_host.setObjectName("CompTable")
        tlay = QVBoxLayout(table_host); tlay.setContentsMargins(8, 8, 8, 8); tlay.setSpacing(6)
        def _render_cur(disp_cur: str) -> None:
            self._clear_layout(tlay)
            items = cd.get("items") or []
            if not items:
                return
            converted = [self.service.convert_currency(it["price"], it["currency"], disp_cur) for it in items]
            pos = [(i, v) for i, v in enumerate(converted) if v > 0]
            cheapest_i = min(pos, key=lambda x: x[1])[0] if pos else -1
            grid = QGridLayout(); grid.setSpacing(6)
            grid.addWidget(self._meta_label("⚖️", strong=True, align=Qt.AlignCenter), 0, 0)
            for idx, (it, cv) in enumerate(zip(items, converted)):
                cell = QFrame(); cell.setObjectName("CompCell"); cell.setProperty("recommended", "true" if it.get("is_recommended") else "false")
                cvl = QVBoxLayout(cell); cvl.setContentsMargins(8, 6, 8, 6); cvl.setSpacing(2)
                badges = ([self.i18n.t("comp_recommended")] if it.get("is_recommended") else []) + ([self.i18n.t("comp_cheapest")] if idx == cheapest_i else [])
                cvl.addWidget(self._meta_label(it["name"], strong=True, align=Qt.AlignCenter))
                cvl.addWidget(self._meta_label(f"{cv} {disp_cur}", strong=True, align=Qt.AlignCenter))
                if it.get("rating", 0) > 0:
                    cvl.addWidget(self._meta_label(f"★ {it['rating']}/5", align=Qt.AlignCenter))
                if badges:
                    cvl.addWidget(self._meta_label(" · ".join(badges), align=Qt.AlignCenter))
                grid.addWidget(cell, 0, idx + 1)
            for r_idx, rw in enumerate(cd.get("rows") or [], start=1):
                grid.addWidget(self._meta_label(rw.get("criterion", ""), strong=True, align=abs_align), r_idx, 0)
                vals = rw.get("values") or []
                for c_idx in range(len(items)):
                    grid.addWidget(self._meta_label(vals[c_idx] if c_idx < len(vals) else "—", align=Qt.AlignCenter), r_idx, c_idx + 1)
            tlay.addLayout(grid)
        bar, cb, _rl = self._make_currency_switcher(cd.get("display_currency", "USD"), _render_cur)
        lay.addWidget(bar); lay.addWidget(table_host); cb.currentIndexChanged.emit(cb.currentIndex()); cl.addWidget(box)

    def _render_environment_box(self, cl: QVBoxLayout, ed: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        hdr = f"🌦️ {self.i18n.t('env_kind_' + ed.get('env_kind', 'combined'))}" + (f"  •  {ed['station_or_lab']}" if ed.get("station_or_lab") else "") + (f"  •  {ed['measured_at']}" if ed.get("measured_at") else "")
        lay.addWidget(self._meta_label(hdr, strong=True, align=abs_align))
        w = ed.get("weather") or {}
        if any(v is not None and str(v).strip() for v in w.values()):
            w_txt = "  ·  ".join(x for x in [f"Tmax: {w['temp_max']}°C" if w.get("temp_max") not in (None, "") else "", f"Tmin: {w['temp_min']}°C" if w.get("temp_min") not in (None, "") else "", f"Hum: {w['humidity_pct']}%" if w.get("humidity_pct") not in (None, "") else "", f"Wind: {w['wind_kmh']} km/h" if w.get("wind_kmh") not in (None, "") else "", f"Rain: {w['rain_mm']} mm" if w.get("rain_mm") not in (None, "") else ""] if x)
            if w_txt:
                lay.addWidget(self._meta_label(f"☀️ {w_txt}", align=abs_align))
        wa = ed.get("water") or {}
        if any(v is not None and str(v).strip() for v in wa.values()):
            wa_txt = "  ·  ".join(x for x in [str(wa.get("source") or "").strip(), f"pH: {wa['ph']}" if wa.get("ph") not in (None, "") else "", f"EC: {wa['ec']} dS/m" if wa.get("ec") not in (None, "") else "", f"TDS: {wa['tds']} ppm" if wa.get("tds") not in (None, "") else "", f"SAR: {wa['sar']}" if wa.get("sar") not in (None, "") else ""] if x)
            if wa_txt:
                lay.addWidget(self._meta_label(f"💧 {wa_txt}", align=abs_align))
            suit = ed.get("water_suitability") or {}
            if suit.get("label") and suit["label"] != "—":
                sl = QLabel(f"💧 {suit['label']}"); sl.setObjectName("EnvSuitability"); sl.setProperty("level", suit.get("level", "ok")); lay.addWidget(sl)
        so = ed.get("soil") or {}
        if any(v is not None and str(v).strip() for v in so.values()):
            so_txt = "  ·  ".join(x for x in [str(so.get("texture") or "").strip(), f"pH: {so['ph']}" if so.get("ph") not in (None, "") else "", f"EC: {so['ec']}" if so.get("ec") not in (None, "") else "", f"OM: {so['om_pct']}%" if so.get("om_pct") not in (None, "") else "", f"NPK: {so['npk']}" if so.get("npk") not in (None, "") else ""] if x)
            if so_txt:
                lay.addWidget(self._meta_label(f"🌱 {so_txt}", align=abs_align))
        for m in ed.get("custom_metrics") or []:
            lay.addWidget(self._meta_label(f"• {m['name']}: {m['value']} {m.get('unit', '')}" + (f" (ref: {m['ref_limit']})" if m.get("ref_limit") else ""), align=abs_align))
        if ed.get("location_note_id"):
            bl = QPushButton(f"🗺️ {ed.get('location_title') or ('#' + str(ed['location_note_id']))}"); bl.setObjectName("SecondaryBtn")
            bl.clicked.connect(lambda _=False, nid=int(ed["location_note_id"]): self.open_note_detail(nid)); lay.addWidget(bl, 0, Qt.AlignLeft)
        cl.addWidget(box)

    def _render_bio_box(self, cl: QVBoxLayout, bd: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        meta = "  •  ".join(x for x in [f"Code: {bd['experiment_code']}" if bd.get("experiment_code") else "", f"Rep: {bd['replicate']}" if bd.get("replicate") else "", bd.get("species", ""), bd.get("stage", "")] if x)
        if meta:
            lay.addWidget(self._meta_label(f"🧬 {meta}", strong=True, align=abs_align))
        for m in bd.get("measurements") or []:
            row = QHBoxLayout(); row.setSpacing(6)
            val, unit = m.get("value"), str(m.get("unit") or "")
            lbl = self._meta_label(f"• {m['name']}: {m.get('value_text', val)} {unit}" + (f" — {m['note']}" if m.get("note") else ""), align=abs_align)
            row.addWidget(lbl, 1)
            cat = UnitService.find_category(unit) if val is not None else None
            if cat:
                ucb = QComboBox(); ucb.setFixedHeight(28)
                for u in UnitService.list_units(cat):
                    ucb.addItem(u, u)
                ucb.setCurrentIndex(max(0, ucb.findData(unit)))
                ucb.currentIndexChanged.connect(lambda _i, l=lbl, v=val, fu=unit, c=cat, cb=ucb, nm=m["name"], nt=m.get("note", ""): l.setText(bidi_text(f"• {nm}: {UnitService.convert(v, fu, str(cb.currentData()), c):g} {cb.currentData()}" + (f" — {nt}" if nt else ""))))
                row.addWidget(ucb)
            lay.addLayout(row)
        if bd.get("stats"):
            sb, slay = self._info_box("StatBox", spacing=4)
            sh = QLabel(f"📊 {self.i18n.t('bio_stats_hdr')}"); sh.setObjectName("PanelTitle"); slay.addWidget(sh)
            for st in bd["stats"]:
                slay.addWidget(self._meta_label(f"• {st['name']} ({st['unit']}) [n={st['count']}]: Mean={st['mean']} · Min={st['min']} · Max={st['max']} · SD={st['sd']}", align=abs_align))
            lay.addWidget(sb)
        cl.addWidget(box)

    def _render_engineering_box(self, cl: QVBoxLayout, ed: dict[str, Any], abs_align) -> None:
        box, lay = self._info_box(spacing=8)
        base_u, perim, area, vol = str(ed.get("scale_unit") or "m"), float(ed.get("perimeter") or 0.0), float(ed.get("area") or 0.0), float(ed.get("volume") or 0.0)
        top = QHBoxLayout(); top.setSpacing(6)
        metrics_lbl = QLabel(""); metrics_lbl.setObjectName("UnitBadge"); metrics_lbl.setWordWrap(True); top.addWidget(metrics_lbl, 1)
        ucb = QComboBox(); ucb.setFixedHeight(30)
        eng_units = ["m", "cm", "mm", "km", "ft", "in"]
        if base_u and base_u not in eng_units:
            eng_units.append(base_u)
        for u in eng_units:
            ucb.addItem(u, u)
        ucb.setCurrentIndex(max(0, ucb.findData(base_u))); top.addWidget(ucb)
        def _update_u() -> None:
            tu = str(ucb.currentData() or base_u)
            try:
                k = UnitService.convert(1.0, base_u, tu, "length")
            except ValueError:
                k = 1.0
                tu = base_u
            metrics_lbl.setText(bidi_text(f"{self.i18n.t('eng_perimeter')}: {round(perim * k, 4)} {tu}   ·   {self.i18n.t('eng_area')}: {round(area * (k ** 2), 4)} {tu}²   ·   {self.i18n.t('eng_volume')}: {round(vol * (k ** 3), 4)} {tu}³  ({ed.get('shape_3d', 'prism')})"))
        ucb.currentIndexChanged.connect(lambda _i: _update_u()); _update_u(); lay.addLayout(top)
        canvas = TouchSketchCanvas(interactive=False, pixels_per_unit=float(ed.get("pixels_per_unit") or 40.0), depth_or_height=float(ed.get("depth_or_height") or 0.0), shape_3d=str(ed.get("shape_3d") or "prism"), parent=box)
        canvas.set_sketch_dict(ed.get("sketch") or {"shapes": []}); lay.addWidget(canvas)
        b_png = QPushButton(self.i18n.t("btn_export_png")); b_png.setObjectName("SecondaryBtn"); b_png.setCursor(Qt.PointingHandCursor)
        b_png.clicked.connect(lambda: self._on_export_sketch_png(canvas)); lay.addWidget(b_png, 0, Qt.AlignLeft)
        cl.addWidget(box)

    def _on_export_sketch_png(self, canvas: TouchSketchCanvas) -> None:
        fp, _ = QFileDialog.getSaveFileName(self, self.i18n.t("btn_export_png"), "sketch.png", "PNG (*.png)")
        if fp:
            canvas.export_png(fp)

    def _on_open_unit_converter(self) -> None:
        UnitConverterDialog(self.i18n, theme=self.theme, scheme=self.scheme, parent=self).exec()

    def _on_open_currencies(self) -> None:
        CurrencyRatesDialog(self.service, self.i18n, theme=self.theme, scheme=self.scheme, parent=self).exec()
        if self.current_view == "note":
            self.reload()

    # ------------------------------------------------------------------
    # CRUD & dialog actions
    # ------------------------------------------------------------------
    def _on_add_note(self, initial_note_type: str = "simple") -> None:
        accepting = self.service.list_note_accepting_sections()
        if not accepting:
            return
        nt = initial_note_type if isinstance(initial_note_type, str) and initial_note_type else "simple"
        default_sid = self.current_section_id or accepting[0]["id"]
        prefill = None
        if nt != "simple":
            prefill = {
                "id": 0,
                "note_type": nt,
                "section_id": default_sid,
                "body": "",
                "tags": "",
                "icon": NOTE_TYPE_ICONS.get(nt, "📝"),
                "is_pinned": False,
                "images": [],
            }
        contacts = self.service.list_link_candidates(note_types=["contact"])
        all_notes = self.service.list_link_candidates()
        dlg = NoteEditorDialog(
            self.i18n, theme=self.theme, scheme=self.scheme, existing=prefill, sections=accepting,
            default_section_id=default_sid,
            contacts=contacts, linkable_notes=all_notes, tiles_dir=self.service.db.map_tiles_dir, service=self.service, parent=self,
        )
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                created = self.service.create_note(**p)
                self.open_note_detail(created["id"])
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    @staticmethod
    def _linked_note_ids(note: dict[str, Any]) -> list[int]:
        """Ids of notes this note already points at, so pickers keep them selectable even if they are old."""
        ids: list[int] = []
        ap = note.get("appointment_data") or {}
        loc = note.get("location_data") or {}
        env = note.get("environment_data") or {}
        bio = note.get("bio_data") or {}
        cmp_ = note.get("comparison_data") or {}
        ids += [ap.get("linked_note_id"), loc.get("contact_note_id"), env.get("location_note_id"),
                bio.get("location_note_id"), bio.get("env_note_id"), bio.get("procedure_note_id")]
        ids += [it.get("product_note_id") for it in cmp_.get("items") or []]
        ids += [r.get("note_id") for r in note.get("related_notes") or []]
        return [int(i) for i in ids if i]

    def _on_edit_note(self, note: dict[str, Any]) -> None:
        accepting = self.service.list_note_accepting_sections()
        linked = self._linked_note_ids(note)
        contacts = self.service.list_link_candidates(note_types=["contact"], include_ids=linked)
        all_notes = self.service.list_link_candidates(include_ids=linked)
        dlg = NoteEditorDialog(
            self.i18n, theme=self.theme, scheme=self.scheme, existing=note, sections=accepting,
            contacts=contacts, linkable_notes=all_notes, tiles_dir=self.service.db.map_tiles_dir, service=self.service, parent=self,
        )
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                updated = self.service.update_note(note_id=note["id"], **p)
                if self.current_view == "note" and self.current_note_id == int(note["id"]):
                    self.current_section_id = updated.get("section_id")
                title = str(updated.get("excerpt_25") or updated.get("plain_body") or f"#{updated['id']}").strip()
                for it in self._open_items:
                    if it["kind"] == "note" and it["key"] == int(updated["id"]):
                        it["icon"] = updated.get("icon", "📝")
                        it["label"] = self._short_tab_label(title)
                        it["full_label"] = title
                        it["section_id"] = updated.get("section_id")
                self.reload()
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_toggle_pin(self, note_id: int) -> None:
        self.service.toggle_pin(note_id)
        self.reload()

    def _on_delete_note(self, note_id: int) -> None:
        if QMessageBox.question(self, self.i18n.t("btn_delete"), self.i18n.t("confirm_delete_note")) == QMessageBox.Yes:
            sid = self.current_section_id
            self.audio.remove_matching_items(note_id=int(note_id))
            self._prune_inactive_tabs_for("note", int(note_id))
            self.service.delete_note(note_id)
            if sid is not None:
                self.open_section(sid)
            else:
                self.go_home()

    def _on_add_comment(self, note_id: int) -> None:
        if self._comment_ed is None or self._comment_icon_cb is None:
            return
        body = self._comment_ed.toPlainText().strip()
        if not body:
            return
        self.service.add_comment(note_id, body, icon=str(self._comment_icon_cb.currentData() or "💬"))
        self.reload()

    def _on_start_edit_comment(self, comment_id: int) -> None:
        self._editing_comment_id = int(comment_id)
        self.reload()

    def _on_cancel_edit_comment(self) -> None:
        self._editing_comment_id = None
        self.reload()

    def _on_save_edit_comment(self, comment_id: int, body: str, icon: str) -> None:
        clean = (body or "").strip()
        if not clean:
            return
        self.service.update_comment(comment_id, clean, icon=icon)
        self._editing_comment_id = None
        self.reload()

    def _on_delete_comment(self, comment_id: int) -> None:
        cid = int(comment_id)
        self._selected_comment_ids.discard(cid)
        if self._editing_comment_id == cid:
            self._editing_comment_id = None
        self._last_selected_comment_idx = None
        self.audio.remove_matching_items(comment_id=cid)
        self.service.delete_comment(cid)
        self.reload()

    # --- multi-comment consecutive selection & batch copy ---
    def _on_comment_select_toggled(self, idx: int, comment_id: int, checked: bool) -> None:
        mods = QApplication.keyboardModifiers()
        if (mods & Qt.ShiftModifier) and self._last_selected_comment_idx is not None:
            lo, hi = sorted((self._last_selected_comment_idx, idx))
            for i in range(lo, hi + 1):
                if 0 <= i < len(self._comment_rows_order):
                    cid = int(self._comment_rows_order[i]["id"])
                    if checked:
                        self._selected_comment_ids.add(cid)
                    else:
                        self._selected_comment_ids.discard(cid)
        else:
            if checked:
                self._selected_comment_ids.add(int(comment_id))
            else:
                self._selected_comment_ids.discard(int(comment_id))
        self._last_selected_comment_idx = idx
        self._sync_comment_selection_ui()

    def select_consecutive_comments(self, start_idx: int, end_idx: int) -> None:
        """Programmatic helper to select a consecutive range of comments on the current note."""
        n = len(self._comment_rows_order)
        if n == 0:
            return
        a = max(0, min(n - 1, int(start_idx)))
        b = max(0, min(n - 1, int(end_idx)))
        lo, hi = (a, b) if a <= b else (b, a)
        for i in range(lo, hi + 1):
            self._selected_comment_ids.add(int(self._comment_rows_order[i]["id"]))
        self._last_selected_comment_idx = hi
        self._sync_comment_selection_ui()

    def _sync_comment_selection_ui(self) -> None:
        for cid, (frame, chk) in self._comment_card_widgets.items():
            sel = cid in self._selected_comment_ids
            chk.blockSignals(True)
            chk.setChecked(sel)
            chk.blockSignals(False)
            flag = "true" if sel else "false"
            if frame.property("selected") != flag:
                frame.setProperty("selected", flag)
                frame.style().unpolish(frame)
                frame.style().polish(frame)
        if self._comment_sel_bar is not None and self._comment_sel_lbl is not None and self._comment_sel_copy_btn is not None:
            cnt = len(self._selected_comment_ids)
            self._comment_sel_bar.setVisible(cnt > 0)
            if cnt > 0:
                self._comment_sel_lbl.setText(self.i18n.t("comments_selected_count", count=cnt))
                self._comment_sel_copy_btn.setProperty("_nb_copy_orig", None)
                self._comment_sel_copy_btn.setText(self.i18n.t("btn_copy_selected", count=cnt))

    def _on_copy_selected_comments(self) -> None:
        chosen = [c for c in self._comment_rows_order if int(c["id"]) in self._selected_comment_ids]
        if not chosen:
            return
        combined = "\n\n".join(str(c.get("body") or "").strip() for c in chosen if str(c.get("body") or "").strip())
        copy_to_clipboard(combined, self._comment_sel_copy_btn, self.i18n.t("copied_feedback"))

    def _clear_comment_selection(self) -> None:
        self._selected_comment_ids.clear()
        self._last_selected_comment_idx = None
        self._sync_comment_selection_ui()

    # --- favorites list management ---
    def _on_pick_note_for_favorite_list(self, list_id: int) -> None:
        candidates = self.service.list_link_candidates(limit=150)
        if not candidates:
            return
        labels = [f"#{n['id']}  {n.get('icon', '📝')}  {n.get('excerpt_25') or n.get('plain_body') or ''}" for n in candidates]
        chosen, ok = QInputDialog.getItem(
            self,
            self.i18n.t("btn_add_note_to_fav"),
            self.i18n.t("favorites_title"),
            labels,
            0,
            False,
        )
        if ok and chosen in labels:
            nid = int(candidates[labels.index(chosen)]["id"])
            self.service.add_note_to_favorite_list(list_id, nid)
            self.reload()

    def _on_delete_favorite_list(self, list_id: int) -> None:
        if QMessageBox.question(self, self.i18n.t("btn_delete"), self.i18n.t("confirm_delete_fav_list")) == QMessageBox.Yes:
            target = self.service.get_favorite_list(list_id)
            parent_id = target.get("parent_id") if target else None
            self.service.delete_favorite_list(list_id)
            self._prune_inactive_tabs_for("favorites", list_id)
            if self.current_view == "favorites" and self.current_fav_list_id == int(list_id):
                if parent_id is not None and self.service.get_favorite_list(int(parent_id)) is not None:
                    self.open_favorite_list(int(parent_id))
                else:
                    self._close_open_item("favorites", list_id)
            else:
                self._rebuild_favorites_bar()
                self.reload()

    # --- sidebar settings gear menu & utilities ---
    def _populate_appearance_menu(self, menu: QMenu) -> None:
        for sc in SUPPORTED_SCHEMES:
            prefix = "✓  " if sc == self.scheme else "    "
            act = menu.addAction(f"{prefix}{scheme_label(sc, self.i18n.lang)}")
            act.triggered.connect(lambda _=False, s=sc: self._set_scheme_direct(s))
        menu.addSeparator()
        pat_sub = menu.addMenu(self.i18n.t("btn_pattern"))
        cfg = self.service.get_pattern_config()
        active_mode = cfg.get("mode", "preset")
        active_preset = cfg.get("preset", "geometric")
        for key in WINDOW_PATTERNS:
            prefix = "✓  " if (active_mode == "preset" and active_preset == key) else "    "
            act = pat_sub.addAction(f"{prefix}{self.i18n.t(f'pattern_{key}')}")
            act.triggered.connect(lambda _=False, k=key: self._apply_pattern_preset(k))
        pat_sub.addSeparator()
        prefix_c = "✓  " if active_mode == "custom" else "    "
        act_c = pat_sub.addAction(f"{prefix_c}{self.i18n.t('pattern_custom_btn')}")
        act_c.triggered.connect(self._choose_custom_pattern)

    def _populate_language_menu(self, menu: QMenu) -> None:
        for lg in SUPPORTED_LANGS:
            prefix = "✓  " if lg == self.i18n.lang else "    "
            act = menu.addAction(f"{prefix}{LANG_LABELS[lg]}")
            act.triggered.connect(lambda _=False, code=lg: self._set_lang_direct(code))

    def _gear_menu_popup_pos(self, menu: QMenu) -> QPoint:
        anchor = self.btn_settings_gear if self.btn_settings_gear.isVisible() else self.btn_sidebar_toggle
        menu.setLayoutDirection(Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight)
        sz = menu.sizeHint()
        if anchor is self.btn_settings_gear:
            if self.i18n.is_rtl:
                return anchor.mapToGlobal(QPoint(-sz.width() - 4, anchor.height() - sz.height()))
            return anchor.mapToGlobal(QPoint(anchor.width() + 4, anchor.height() - sz.height()))
        return anchor.mapToGlobal(QPoint(0, anchor.height() + 4))

    def _build_settings_gear_menu(self) -> QMenu:
        """Unified Options menu housing Tools, Appearance, Theme, Language, Radio, Statistics, Export & About."""
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight)

        act_search = menu.addAction(self.i18n.t("btn_search"))
        act_search.setData("search")
        act_search.triggered.connect(lambda _=False: self._on_open_search_engine("text"))

        act_img = menu.addAction(self.i18n.t("btn_img_search"))
        act_img.setData("img_search")
        act_img.triggered.connect(lambda _=False: self._on_open_search_engine("images"))

        act_cal = menu.addAction(self.i18n.t("btn_open_calendar"))
        act_cal.setData("calendar")
        act_cal.triggered.connect(self._on_open_calendar)

        act_units = menu.addAction(self.i18n.t("btn_units"))
        act_units.setData("units")
        act_units.triggered.connect(self._on_open_unit_converter)

        act_curr = menu.addAction(self.i18n.t("btn_currencies"))
        act_curr.setData("currencies")
        act_curr.triggered.connect(self._on_open_currencies)

        act_new_sec = menu.addAction(f"🗂️  {self.i18n.t('btn_new_section')}")
        act_new_sec.setData("new_section")
        act_new_sec.triggered.connect(self._on_add_section)

        menu.addSeparator()

        app_sub = menu.addMenu(f"🎨  {self.i18n.t('btn_appearance_menu')} — {scheme_label(self.scheme, self.i18n.lang)}")
        app_sub.setProperty("tool_key", "appearance")
        self._populate_appearance_menu(app_sub)

        act_theme = menu.addAction(self.i18n.t("btn_theme_light" if self.theme == "dark" else "btn_theme_dark"))
        act_theme.setData("theme")
        act_theme.triggered.connect(self._on_toggle_theme)

        lang_sub = menu.addMenu(f"🌐  {self.i18n.t('btn_language_menu')} — {LANG_LABELS.get(self.i18n.lang, self.i18n.lang)}")
        lang_sub.setProperty("tool_key", "language")
        self._populate_language_menu(lang_sub)

        menu.addSeparator()

        radio_active = self.audio.is_playing or self.radio_bar.isVisible()
        radio_prefix = "✓  " if radio_active else ""
        act_radio = menu.addAction(f"{radio_prefix}{self.i18n.t('radio_title')}")
        act_radio.setData("radio")
        act_radio.triggered.connect(self._on_toggle_radio_bar)

        act_stats = menu.addAction(f"📊  {self.i18n.t('stats_dlg_title')}")
        act_stats.setData("statistics")
        act_stats.triggered.connect(self._on_open_statistics)

        act_export = menu.addAction(f"📤  {self.i18n.t('btn_export')}")
        act_export.setData("export")
        act_export.triggered.connect(self._on_export)

        act_export_voice = menu.addAction(f"🎙️  {self.i18n.t('btn_export_voice_notes')}")
        act_export_voice.setData("export_voice")
        act_export_voice.triggered.connect(self._on_export_voice_notes)

        act_import_voice = menu.addAction(f"📥  {self.i18n.t('btn_import_voice_notes')}")
        act_import_voice.setData("import_voice")
        act_import_voice.triggered.connect(self._on_import_voice_notes)

        menu.addSeparator()
        act_usb_sync = menu.addAction(self.i18n.t("btn_usb_sync"))
        act_usb_sync.setData("usb_sync")
        act_usb_sync.triggered.connect(self._on_open_usb_sync)

        menu.addSeparator()

        act_about = menu.addAction(f"ⓘ  {self.i18n.t('about_title')}")
        act_about.setData("about")
        act_about.triggered.connect(self._on_about)
        return menu

    def _on_settings_gear_menu(self) -> None:
        menu = self._build_settings_gear_menu()
        pt = self._gear_menu_popup_pos(menu)
        self._set_btn_active(self.btn_settings_gear, True)
        try:
            menu.exec(pt)
        finally:
            self._set_btn_active(self.btn_settings_gear, False)

    def _on_appearance_menu(self) -> None:
        menu = QMenu(self)
        self._populate_appearance_menu(menu)
        menu.exec(self._gear_menu_popup_pos(menu))

    def _set_scheme_direct(self, scheme_key: str) -> None:
        idx = self.scheme_combo.findData(scheme_key)
        if idx >= 0:
            self.scheme_combo.setCurrentIndex(idx)

    def _on_language_menu(self) -> None:
        menu = QMenu(self)
        self._populate_language_menu(menu)
        menu.exec(self._gear_menu_popup_pos(menu))

    def _set_lang_direct(self, lang_code: str) -> None:
        idx = self.lang_combo.findData(lang_code)
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)

    def _on_open_statistics(self) -> None:
        StatisticsDialog(self.service, self.i18n, theme=self.theme, scheme=self.scheme, parent=self).exec()

    def _on_open_quick_voice(self) -> None:
        dlg = QuickVoiceNoteDialog(
            self.service,
            self.audio,
            self.i18n,
            section_id=self.current_section_id if self.current_view in ("section", "note") else None,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        dlg.note_opened.connect(self.open_note_detail)
        dlg.send_wireless_requested.connect(lambda nid: self._on_open_usb_sync(preselected_note_ids=[int(nid)]))
        dlg.exec()
        if dlg.did_change:
            self.reload()
            self._sync_radio_queue()
            self._refresh_radio_bar_state()
            if hasattr(self, "radio_markers_view"):
                self.radio_markers_view.reload()

    def _on_open_usb_sync(self, preselected_note_ids: list[int] | None = None) -> None:
        dlg = UsbSyncDialog(
            self.service.db,
            self.i18n,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
            preselected_note_ids=preselected_note_ids,
        )
        dlg.exec()
        if dlg.did_sync:
            self.reload()
            self._sync_radio_queue()
            self._refresh_radio_bar_state()

    # --- voice recording & sequential Audio Radio ---
    def _on_toggle_voice_record(
        self, target_kind: str, target_id: int, button: QPushButton, *, note_id: int | None = None
    ) -> None:
        if self.audio.is_recording:
            self.audio.stop_recording()
            return
        if target_kind == "comment_existing":
            nid = int(note_id) if note_id is not None else int(self.current_note_id or 0)
            cid: int | None = int(target_id)
        else:
            nid = int(target_id)
            cid = None
        self._recording_target = (target_kind, nid, cid)
        self._active_rec_btn = button
        if not self.audio.start_recording(self.service.db.audio_dir):
            self._recording_target = None
            self._active_rec_btn = None

    def _on_recording_state_changed(self, recording: bool, elapsed_ms: int) -> None:
        if self._closing:
            return
        btn = self._active_rec_btn
        if btn is None:
            return
        try:
            btn.setProperty("recording", "true" if recording else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            is_compact = btn.maximumWidth() <= 60 or btn.width() <= 60
            if recording:
                dur_txt = format_duration_ms(elapsed_ms)
                if is_compact:
                    btn.setText("⏹")
                    btn.setToolTip(f"⏹ {dur_txt}")
                else:
                    btn.setText(f"⏹ {dur_txt}")
            else:
                btn.setText("🎙️" if is_compact else self.i18n.t("btn_voice_record"))
                btn.setToolTip(self.i18n.t("btn_voice_record"))
        except RuntimeError:
            self._active_rec_btn = None

    def _read_comment_composer(self) -> tuple[str, str]:
        body, icon = "", "🎙️"
        if self._comment_ed is not None:
            try:
                body = self._comment_ed.toPlainText().strip()
            except RuntimeError:
                self._comment_ed = None
        if self._comment_icon_cb is not None:
            try:
                icon = str(self._comment_icon_cb.currentData() or "🎙️")
            except RuntimeError:
                self._comment_icon_cb = None
        return body, icon

    def _on_recording_finished(self, file_path: str, duration_ms: int) -> None:
        target = self._recording_target
        self._recording_target = None
        self._active_rec_btn = None
        if self._closing or target is None:
            return
        kind, nid, cid = target
        title = self.i18n.t("voice_comment_default")
        try:
            if kind == "note":
                self.service.add_audio_attachment(nid, file_path, title=title, duration_ms=duration_ms)
            elif kind == "comment_new":
                body, icon = self._read_comment_composer()
                self.service.add_comment(nid, body, icon=icon, audio_path=file_path, audio_duration_ms=duration_ms, audio_title=title)
            elif kind == "comment_existing" and nid and cid is not None:
                self.service.add_audio_attachment(nid, file_path, comment_id=cid, title=title, duration_ms=duration_ms)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        self.reload()
        self._sync_radio_queue()
        self._refresh_radio_bar_state()

    def _on_recording_error(self, msg: str) -> None:
        if msg != "MIC_LEVEL_LOW":  # a late warning must not cancel a new recording
            self._recording_target = None
            self._active_rec_btn = None
        if self._closing:
            return
        keys = {"NO_AUDIO_INPUT": "err_no_microphone", "MIC_LEVEL_LOW": "err_mic_level_low"}
        text = self.i18n.t(keys[msg]) if msg in keys else msg
        QMessageBox.information(self, self.i18n.t("btn_voice_record"), text)

    def _on_attach_audio_file(self, note_id: int, comment_id: int | None) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self, self.i18n.t("btn_voice_import"), "", "Audio (*.wav *.mp3 *.m4a *.ogg *.flac)"
        )
        if not fp:
            return
        dur = probe_wav_duration_ms(fp)
        try:
            self.service.add_audio_attachment(note_id, fp, comment_id=comment_id, duration_ms=dur)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        self.reload()
        self._sync_radio_queue()
        self._refresh_radio_bar_state()

    def _on_attach_voice_comment_file(self, note_id: int) -> None:
        fp, _ = QFileDialog.getOpenFileName(
            self, self.i18n.t("btn_voice_import"), "", "Audio (*.wav *.mp3 *.m4a *.ogg *.flac)"
        )
        if not fp:
            return
        dur = probe_wav_duration_ms(fp)
        body, icon = self._read_comment_composer()
        try:
            self.service.add_comment(note_id, body, icon=icon, audio_path=fp, audio_duration_ms=dur, audio_title=Path(fp).stem)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        self.reload()
        self._sync_radio_queue()
        self._refresh_radio_bar_state()

    def _sync_radio_queue(self) -> list[dict[str, Any]]:
        feed = self.service.get_audio_radio_feed()
        return self.audio.sync_queue(feed)

    def _on_play_single_clip(self, clip: dict[str, Any]) -> None:
        cur = self.audio.current_item
        if cur is not None and cur.get("id") == clip.get("id"):
            self.audio.toggle_play_pause()
        else:
            feed = self.service.get_audio_radio_feed()
            enriched = next((it for it in feed if it.get("id") == clip.get("id")), clip)
            if self.audio.play_item(enriched, radio=False):
                self.audio.sync_queue(feed)
                self.radio_bar.setVisible(True)
                self._refresh_radio_bar_state()
                self._sync_radio_btn_active()

    def _on_delete_audio_clip(self, audio_id: int) -> None:
        self.audio.remove_matching_items(audio_id=int(audio_id))
        self.service.delete_audio_attachment(audio_id)
        self.reload()
        self._sync_radio_queue()
        self._refresh_radio_bar_state()

    def _on_export_single_audio_clip(self, clip: dict[str, Any]) -> None:
        audio_id = clip.get("id")
        if not audio_id:
            return
        src_name = Path(str(clip.get("filename") or f"voice_{audio_id}.wav")).name
        ext = Path(src_name).suffix or ".wav"
        raw_title = str(clip.get("title") or Path(src_name).stem).strip()
        safe_title = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ")) else "_" for ch in raw_title).strip()[:48] or Path(src_name).stem
        default_name = f"{safe_title}{ext}"
        fp, _ = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("tip_audio_export"),
            default_name,
            f"Audio (*{ext});;All Files (*.*)",
        )
        if not fp:
            return
        try:
            self.service.export_audio_clip(int(audio_id), fp)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        QMessageBox.information(self, self.i18n.t("tip_audio_export"), self.i18n.t("voice_clip_export_success"))

    def _on_export_voice_notes(self) -> None:
        if not self.service.get_audio_radio_feed(limit=1):
            QMessageBox.information(self, self.i18n.t("btn_export_voice_notes"), self.i18n.t("voice_export_empty"))
            return
        fp, _ = QFileDialog.getSaveFileName(
            self,
            self.i18n.t("btn_export_voice_notes"),
            "moussahamdi_voice_notes.zip",
            "ZIP Archive (*.zip)",
        )
        if not fp:
            return
        try:
            res = self.service.export_voice_notes(fp)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        if res["clips_count"] == 0:
            QMessageBox.information(self, self.i18n.t("btn_export_voice_notes"), self.i18n.t("voice_export_empty"))
            return
        QMessageBox.information(
            self,
            self.i18n.t("btn_export_voice_notes"),
            self.i18n.t("voice_export_success", clips=res["clips_count"], notes=res["notes_count"]),
        )

    def _on_import_voice_notes(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            self.i18n.t("btn_import_voice_notes"),
            "",
            "Voice Notes (*.zip *.wav *.mp3 *.m4a *.ogg *.flac);;ZIP Archive (*.zip);;Audio (*.wav *.mp3 *.m4a *.ogg *.flac)",
        )
        if not files:
            return
        target_sid = self.current_section_id if self.current_view in ("section", "note") else None
        try:
            res = self.service.import_voice_notes(
                files,
                section_id=target_sid,
                default_title=self.i18n.t("voice_comment_default"),
            )
        except (ValueError, OSError, zipfile.BadZipFile) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        if res["clips_count"] == 0:
            QMessageBox.information(self, self.i18n.t("btn_import_voice_notes"), self.i18n.t("voice_import_empty"))
            return
        self.reload()
        self._sync_radio_queue()
        self._refresh_radio_bar_state()
        QMessageBox.information(
            self,
            self.i18n.t("btn_import_voice_notes"),
            self.i18n.t("voice_import_success", clips=res["clips_count"], notes=res["notes_count"]),
        )

    def _on_toggle_radio_bar(self) -> None:
        if self.radio_bar.isVisible():
            self.audio.stop()
            self.radio_bar.setVisible(False)
            self._sync_radio_btn_active()
            return
        self.radio_bar.setVisible(True)
        feed = self.service.get_audio_radio_feed()
        if self.audio.is_playing:
            self.audio.sync_queue(feed)
        elif feed:
            self.audio.start_radio(feed, 0)
        else:
            self.audio.sync_queue([])
        self._refresh_radio_bar_state()
        self._sync_radio_btn_active()

    def _on_hide_radio_bar(self) -> None:
        self.audio.stop()
        self.radio_bar.setVisible(False)
        self._sync_radio_btn_active()

    def _on_radio_play_pause(self) -> None:
        if self.audio.is_playing:
            self.audio.pause()
        elif self.audio.is_paused and self.audio.current_item is not None:
            self.audio.resume(restore_radio=True)
        else:
            feed = self.service.get_audio_radio_feed()
            if not feed:
                self.audio.sync_queue([])
            elif self.audio.finished_queue or self.audio.current_item is None:
                self.audio.start_radio(feed, 0)
            else:
                cur_id = self.audio.current_item.get("id")
                idx = next((i for i, it in enumerate(feed) if it.get("id") == cur_id), 0)
                self.audio.start_radio(feed, idx)
        self._refresh_radio_bar_state()

    def _on_radio_prev(self) -> None:
        if not self.audio.queue:
            feed = self.service.get_audio_radio_feed()
            if feed:
                self.audio.start_radio(feed, 0)
            return
        self.audio.play_prev()

    def _on_radio_next(self) -> None:
        if not self.audio.queue:
            feed = self.service.get_audio_radio_feed()
            if feed:
                self.audio.start_radio(feed, 0)
            return
        self.audio.play_next()

    def _on_radio_open_current_note(self) -> None:
        cur = self.audio.current_item
        if cur and cur.get("note_id"):
            self.open_note_detail(int(cur["note_id"]))

    def _on_radio_playlist_menu(self) -> None:
        """Show all audio recordings (newest -> oldest) in a quick-jump menu."""
        feed = self._sync_radio_queue()
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.RightToLeft if self.i18n.is_rtl else Qt.LeftToRight)
        if not feed:
            act = menu.addAction(self.i18n.t("radio_empty"))
            act.setEnabled(False)
        else:
            cur_id = self.audio.current_item.get("id") if self.audio.current_item else None
            for i, it in enumerate(feed[:50]):
                dur = format_duration_ms(int(it.get("duration_ms") or 0))
                raw = str(it.get("note_excerpt") or it.get("title") or "🎙️").strip()
                if len(raw) > 42:
                    raw = raw[:41] + "…"
                mark = "▶ " if (cur_id is not None and it.get("id") == cur_id) else f"{i + 1}. "
                clip_ic = str(it.get("icon") or it.get("note_icon") or "🎙️").strip()
                act = menu.addAction(bidi_text(f"{mark}{clip_ic} {raw}  ·  {dur}"))
                act.triggered.connect(lambda _=False, idx=i, items=feed: self.audio.start_radio(items, idx))
        pt = self.btn_radio_playlist.mapToGlobal(QPoint(0, 0))
        mh = menu.sizeHint().height()
        menu.exec(QPoint(pt.x(), max(8, pt.y() - mh)))

    def _on_radio_seek_clicked(self, pos_ms: int) -> None:
        self.audio.seek(pos_ms)

    def _on_radio_seek_pressed(self) -> None:
        self._radio_seeking = True

    def _on_radio_seek_moved(self, pos_ms: int) -> None:
        self.lbl_radio_time.setText(
            bidi_text(f"{format_duration_ms(pos_ms)} / {format_duration_ms(self.audio.duration_ms)}")
        )

    def _on_radio_seek_released(self) -> None:
        self._radio_seeking = False
        self.audio.seek(self.slider_radio_seek.value())

    def _on_radio_volume_slider(self, value: int) -> None:
        vol = max(0.0, min(1.0, float(value) / 100.0))
        self.audio.set_volume(vol)
        self.service.set_setting("audio_volume", f"{vol:.2f}")

    def _on_audio_volume_changed(self, vol: float, muted: bool) -> None:
        if self._closing:
            return
        self.btn_radio_mute.setText("🔇" if (muted or vol <= 0.0) else "🔊")
        target_val = int(round(vol * 100))
        if self.slider_radio_vol.value() != target_val:
            self.slider_radio_vol.blockSignals(True)
            self.slider_radio_vol.setValue(target_val)
            self.slider_radio_vol.blockSignals(False)

    def _on_audio_playback_error(self, msg: str, item: Any) -> None:
        if self._closing:
            return
        self._radio_last_error = self.i18n.t("radio_playback_err").format(msg=msg)
        self._refresh_radio_bar_state()

    def _on_audio_duration_discovered(self, audio_id: int, duration_ms: int) -> None:
        if self._closing:
            return
        try:
            self.service.update_audio_duration(audio_id, duration_ms)
        except Exception:
            pass
        for w in list(self._audio_widgets):
            try:
                if w.clip.get("id") == audio_id:
                    w.set_duration_ms(duration_ms)
            except RuntimeError:
                pass

    def _on_pause_on_typing_toggled(self, checked: bool) -> None:
        self.audio.set_pause_on_typing(checked)
        self.service.set_setting("audio_pause_on_typing", "1" if checked else "0")

    def _on_audio_playback_changed(self, playing: bool, item: Any) -> None:
        if self._closing:
            return
        if playing:
            self._radio_last_error = ""
        cur_id = item.get("id") if isinstance(item, dict) else None
        for w in list(self._audio_widgets):
            try:
                w.set_playing(bool(playing and cur_id is not None and w.clip.get("id") == cur_id))
            except RuntimeError:
                pass
        self._refresh_radio_bar_state()
        self._sync_radio_btn_active()

    def _on_audio_position_changed(self, pos_ms: int, dur_ms: int) -> None:
        if self._closing:
            return
        if not self._radio_seeking:
            self.lbl_radio_time.setText(bidi_text(f"{format_duration_ms(pos_ms)} / {format_duration_ms(dur_ms)}"))
            self.slider_radio_seek.blockSignals(True)
            self.slider_radio_seek.setRange(0, max(0, int(dur_ms)))
            self.slider_radio_seek.setValue(max(0, min(int(pos_ms), max(0, int(dur_ms)))))
            self.slider_radio_seek.blockSignals(False)
            if pos_ms > 0 and self.audio.queue and not self.btn_radio_prev.isEnabled():
                self.btn_radio_prev.setEnabled(True)

    def _on_audio_queue_changed(self, _queue: list, _idx: int) -> None:
        if self._closing:
            return
        self._refresh_radio_bar_state()

    def _sync_radio_btn_active(self) -> None:
        active = bool(self.audio.is_playing or self.radio_bar.isVisible())
        if hasattr(self, "btn_title_radio"):
            self._set_btn_active(self.btn_title_radio, active)

    def _refresh_radio_bar_state(self) -> None:
        self.btn_radio_play.setText("⏸" if self.audio.is_playing else "▶")
        cur = self.audio.current_item
        q = self.audio.queue
        idx = self.audio.queue_index
        has_any = cur is not None or bool(q)
        self.btn_radio_prev.setEnabled(bool(q) and (idx > 0 or idx < 0 or self.audio.position_ms > 0))
        self.btn_radio_next.setEnabled(bool(q) and (idx < 0 or idx + 1 < len(q)))
        self.btn_radio_stop.setEnabled(bool(self.audio.is_playing or self.audio.is_paused))
        self.slider_radio_seek.setEnabled(cur is not None and self.audio.duration_ms > 0)
        self.btn_radio_mute.setText("🔇" if (self.audio.is_muted or self.audio.volume <= 0.0) else "🔊")
        if self._radio_last_error and not self.audio.is_playing:
            self.btn_radio_track.setText(bidi_text(f"⚠️ {self._radio_last_error}"))
            self.btn_radio_track.setToolTip(self._radio_last_error)
            self.btn_radio_track.setEnabled(bool(cur and cur.get("note_id")))
        elif cur is not None:
            prefix = f"[{idx + 1}/{len(q)}] " if (q and idx >= 0) else ""
            raw_excerpt = str(cur.get("note_excerpt") or cur.get("title") or "🎙️").strip()
            note_icon = str(cur.get("icon") or cur.get("note_icon") or "🎙️").strip()
            display_body = raw_excerpt[len(note_icon):].strip() if raw_excerpt.startswith(note_icon) else raw_excerpt
            excerpt = display_body if len(display_body) <= 36 else (display_body[:35] + "…")
            when = cur.get("created_at") or ""
            full = f"{prefix}{note_icon} {display_body}".strip()
            self.btn_radio_track.setText(bidi_text(f"{prefix}{note_icon} {excerpt}" + (f"  ·  {when}" if when else "")))
            self.btn_radio_track.setToolTip(f"{self.i18n.t('tip_radio_open_note')}\n{full}")
            self.btn_radio_track.setEnabled(bool(cur.get("note_id")))
        elif has_any:
            self.btn_radio_track.setText(bidi_text(self.i18n.t("radio_ready_count").format(n=len(q))))
            self.btn_radio_track.setToolTip(self.i18n.t("tip_audio_play"))
            self.btn_radio_track.setEnabled(False)
        else:
            self.btn_radio_track.setText(self.i18n.t("radio_empty"))
            self.btn_radio_track.setToolTip("")
            self.btn_radio_track.setEnabled(False)

    def _on_add_section(self) -> None:
        dlg = SectionEditorDialog(self.i18n, self.service.list_sections(), theme=self.theme, scheme=self.scheme, parent=self)
        if dlg.exec() == SectionEditorDialog.Accepted:
            self.service.create_section(**dlg.get_payload())
            self.reload()

    def _on_edit_section(self, sec: dict[str, Any]) -> None:
        dlg = SectionEditorDialog(self.i18n, self.service.list_sections(), existing=sec, theme=self.theme, scheme=self.scheme, parent=self)
        if dlg.exec() == SectionEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                updated = self.service.update_section(sec["id"], update_parent=True, **p)
            except ValueError as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
                return
            sid = int(updated["id"])
            if not updated.get("accepts_notes"):
                self._prune_inactive_tabs_for("section", sid)
                if self.current_view == "section" and self.current_section_id == sid:
                    self.go_home()
                    return
            else:
                nm = updated["name"]
                for it in self._open_items:
                    if it["kind"] == "section" and it["key"] == sid:
                        it["icon"] = updated.get("icon", "📁")
                        it["label"] = self._short_tab_label(nm)
                        it["full_label"] = nm
            self.reload()

    def _move_section(self, section_id: int, direction: int) -> None:
        self.service.move_section(section_id, direction)
        self.reload()

    def _on_delete_section(self, section_id: int) -> None:
        if QMessageBox.question(self, self.i18n.t("btn_delete"), self.i18n.t("confirm_delete_section")) == QMessageBox.Yes:
            sid = int(section_id)
            if sid in self._collapsed_section_ids:
                self._collapsed_section_ids.discard(sid)
                self._save_collapsed_sections()
            self._prune_inactive_tabs_for("section", sid)
            self._prune_inactive_tabs_for("category", sid)
            self.service.delete_section(sid)
            self.go_home()

    def _apply_window_pattern(self, cfg: dict[str, str] | None = None) -> None:
        if isinstance(self._shell, PatternShellFrame):
            self._shell.apply_pattern(
                cfg or self.service.get_pattern_config(),
                get_palette(self.theme, self.scheme),
            )

    def _on_pattern_menu(self) -> None:
        cfg = self.service.get_pattern_config()
        active_mode = cfg.get("mode", "preset")
        active_preset = cfg.get("preset", "geometric")
        menu = QMenu(self)
        for key in WINDOW_PATTERNS:
            prefix = "✓  " if (active_mode == "preset" and active_preset == key) else "    "
            act = menu.addAction(f"{prefix}{self.i18n.t(f'pattern_{key}')}")
            act.triggered.connect(lambda _=False, k=key: self._apply_pattern_preset(k))
        menu.addSeparator()
        prefix_c = "✓  " if active_mode == "custom" else "    "
        act_c = menu.addAction(f"{prefix_c}{self.i18n.t('pattern_custom_btn')}")
        act_c.triggered.connect(self._choose_custom_pattern)
        menu.exec(self._gear_menu_popup_pos(menu))

    def _apply_pattern_preset(self, key: str) -> None:
        self._apply_window_pattern(self.service.set_pattern_preset(key))

    def _choose_custom_pattern(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, self.i18n.t("pattern_custom_btn"), "", "Images (*.png *.jpg *.jpeg *.webp)")
        if fp:
            try:
                self._apply_window_pattern(self.service.set_custom_pattern(fp))
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_open_search_engine(self, mode: str = "text", query: str = "") -> None:
        dlg = SearchEngineDialog(
            self.service, self.i18n, initial_mode=mode, initial_query=query,
            theme=self.theme, scheme=self.scheme, parent=self,
        )
        dlg.note_selected.connect(self._on_search_note_selected)
        dlg.exec()

    def _on_search_note_selected(self, note_row: dict[str, Any]) -> None:
        self.open_note_detail(int(note_row["id"]))

    def _on_open_calendar(self) -> None:
        dlg = CalendarDialog(self.service, self.i18n, initial_view="month", theme=self.theme, scheme=self.scheme, parent=self)
        dlg.note_selected.connect(self._on_search_note_selected)
        dlg.new_appointment_requested.connect(self._on_new_appointment_from_calendar)
        dlg.exec()

    def _on_new_appointment_from_calendar(self, iso_date: str) -> None:
        accepting = self.service.list_note_accepting_sections()
        if not accepting:
            return
        default_sid = self.current_section_id if self.current_section_id is not None else accepting[0]["id"]
        prefill = {
            "id": 0, "note_type": "appointment", "section_id": default_sid, "body": "",
            "tags": "", "icon": "📅", "is_pinned": False, "images": [],
            "appointment_data": {
                "start_at": f"{iso_date}T09:00:00+00:00",
                "end_at": f"{iso_date}T10:00:00+00:00",
                "is_all_day": False, "status": "scheduled",
            },
        }
        dlg = NoteEditorDialog(
            self.i18n, theme=self.theme, scheme=self.scheme, existing=prefill,
            sections=accepting, default_section_id=default_sid,
            linkable_notes=self.service.list_link_candidates(), tiles_dir=self.service.db.map_tiles_dir, service=self.service, parent=self,
        )
        if dlg.exec() == NoteEditorDialog.Accepted:
            try:
                p = dlg.get_payload()
                created = self.service.create_note(**p)
                self.open_note_detail(created["id"])
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))

    def _on_export(self) -> None:
        fp, selected_filter = QFileDialog.getSaveFileName(self, self.i18n.t("btn_export"), "moussahamdi_notes.json", "JSON (*.json);;CSV (*.csv)")
        if not fp:
            return
        out_p = Path(fp)
        if not out_p.suffix:
            out_p = out_p.with_suffix(".json" if "json" in (selected_filter or "").lower() else ".csv")
        try:
            res = self.service.export_with_images(out_p)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.i18n.t("err_title"), str(exc))
            return
        QMessageBox.information(self, self.i18n.t("btn_export"), self.i18n.t("export_success", notes=res["notes_count"], images=res["images_count"]))

    def _on_about(self) -> None:
        AboutDialog(self.i18n, self.service.db.db_path, theme=self.theme, scheme=self.scheme, parent=self).exec()

    # ------------------------------------------------------------------
    # Command palette (Ctrl+K)
    # ------------------------------------------------------------------
    def build_palette_commands(self) -> list[PaletteCommand]:
        t = self.i18n.t
        action = t("palette_kind_action")
        cmds: list[PaletteCommand] = [
            PaletteCommand("🔄", t("btn_usb_sync"), action, self._on_open_usb_sync),
        ]
        for nt_key in NOTE_TYPES:
            cmds.append(PaletteCommand(
                NOTE_TYPE_ICONS[nt_key],
                f"{t('btn_new_note').lstrip('+ ').strip()}: {t(f'type_filter_{nt_key}').split(' ', 1)[-1]}",
                action, lambda nt=nt_key: self._on_add_note(nt),
            ))
        cmds += [
            PaletteCommand("🗂️", t("btn_new_section"), action, self._on_add_section),
            PaletteCommand("🏠", t("btn_home"), action, self.go_home),
            PaletteCommand("📅", t("btn_open_calendar").split(" ", 1)[-1], action, self._on_open_calendar),
            PaletteCommand("🔍", t("btn_search").split(" ", 1)[-1], action, lambda: self._on_open_search_engine("text")),
            PaletteCommand("🖼️", t("btn_img_search").split(" ", 1)[-1], action, lambda: self._on_open_search_engine("images")),
            PaletteCommand("📏", t("btn_units").split(" ", 1)[-1], action, self._on_open_unit_converter),
            PaletteCommand("💱", t("btn_currencies").split(" ", 1)[-1], action, self._on_open_currencies),
            PaletteCommand("🌓", t("btn_theme_light" if self.theme == "dark" else "btn_theme_dark"), action, self._on_toggle_theme),
            PaletteCommand("🎨", t("btn_pattern").split(" ", 1)[-1], action, self._on_pattern_menu),
            PaletteCommand("⭐", t("btn_new_favorite_list"), action, self._on_create_favorite_list),
            PaletteCommand("📻", t("btn_radio").split(" ", 1)[-1], action, self._on_toggle_radio_bar),
            PaletteCommand("📊", t("stats_dlg_title"), action, self._on_open_statistics),
            PaletteCommand("📤", t("btn_export"), action, self._on_export),
            PaletteCommand("🎙️", t("btn_export_voice_notes"), action, self._on_export_voice_notes),
            PaletteCommand("📥", t("btn_import_voice_notes"), action, self._on_import_voice_notes),
            PaletteCommand("ℹ️", t("btn_about"), action, self._on_about),
            PaletteCommand("☰", t("tip_toggle_sidebar"), action, self._on_toggle_sidebar),
        ]
        sec_kind = t("palette_kind_section")
        for sec in self.service.list_sections():
            if sec["accepts_notes"]:
                cmds.append(PaletteCommand(sec["icon"], sec["name"], sec_kind, lambda sid=sec["id"]: self.open_section(sid)))
        return cmds

    def _on_open_palette(self) -> None:
        dlg = CommandPaletteDialog(
            self.i18n, self.build_palette_commands(),
            on_search=lambda q: self._on_open_search_engine("text", q),
            theme=self.theme, scheme=self.scheme, parent=self,
        )
        dlg.exec()
        if dlg.chosen is not None:
            QTimer.singleShot(0, dlg.chosen)
