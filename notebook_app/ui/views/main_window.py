"""Main application window: sidebar navigation, content card, and forum / section / note detail views."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __full_title__, __version__
from notebook_app.core.i18n import I18n, LANG_LABELS, SUPPORTED_LANGS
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
from notebook_app.services.note_service import NoteService
from notebook_app.services.unit_service import UnitService
from notebook_app.services.validators import COVER_PRESETS, normalize_rectangle_points
from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
from notebook_app.ui.components.title_bar import MessengerTitleBar, load_app_icon, make_window_shell
from notebook_app.ui.components.widgets import (
    ClickableFrame,
    CoverBannerWidget,
    ElidedLabel,
    FlowLayout,
    apply_app_layout_direction,
    bidi_text,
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
from notebook_app.ui.dialogs.search_dialog import SearchEngineDialog
from notebook_app.ui.dialogs.unit_converter_dialog import UnitConverterDialog

SIDEBAR_WIDTH = 272
CONTENT_MAX_WIDTH = 1040
DETAIL_MAX_WIDTH = 860
AUTO_COLLAPSE_BELOW = 900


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
    """Breadcrumb link that shrinks and elides its own text instead of overlapping its neighbours."""

    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self._full = text
        self._hint = super().sizeHint()
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:  # always the full-text size, so eliding never feeds back into the layout
        return self._hint

    def minimumSizeHint(self) -> QSize:
        return QSize(44, self._hint.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        shown = self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(12, self.width() - 24))
        if shown != self.text():
            self.setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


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


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------
class NotebookMessengerWindow(QMainWindow):
    """Main application window for MOUSSAHAMDI Notebook 1.3.0 Gold."""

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
        saved_scheme = normalize_scheme(scheme or service.get_setting("scheme", "emerald"))

        self.i18n = I18n(saved_lang)
        self.theme = "dark" if saved_theme == "dark" else "light"
        self.scheme = saved_scheme

        self.current_view: str = "forum"  # "forum" | "section" | "note"
        self.current_section_id: int | None = None
        self.current_note_id: int | None = None
        self.current_page: int = 1
        self.filter_mode: str = "all"
        self.selected_note_types: set[str] = set()

        self._closing = False
        self._sidebar_forced: bool | None = None  # None = auto (collapse on narrow windows)
        self._layout_signature: tuple[int, int] = (0, 0)
        self._relayout_timer = QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(140)
        self._relayout_timer.timeout.connect(self._on_relayout_timeout)

        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_QuitOnClose, True)
        self.setWindowTitle(__full_title__)
        icon = load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1120, 760)
        self.setMinimumSize(720, 520)

        shell = make_window_shell(self, surface="main")
        self.setCentralWidget(shell)
        root = QVBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Title bar
        self.title_bar = MessengerTitleBar(self, show_max_min=True, show_ontop=True, parent=shell)
        self.title_bar.ontop_toggled.connect(self._on_ontop_toggled)
        root.addWidget(self.title_bar)

        # 2. Body: sidebar + content card
        body = QHBoxLayout()
        body.setContentsMargins(10, 0, 10, 10)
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

        # 2a. Top bar (sidebar toggle · breadcrumb · omnibox)
        top = QFrame()
        top.setObjectName("NbTopBar")
        top_lay = QHBoxLayout(top)
        top_lay.setContentsMargins(14, 10, 14, 10)
        top_lay.setSpacing(8)

        self.btn_sidebar_toggle = QPushButton("☰")
        self.btn_sidebar_toggle.setObjectName("IconBtn")
        self.btn_sidebar_toggle.setFixedSize(34, 34)
        self.btn_sidebar_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_sidebar_toggle.clicked.connect(self._on_toggle_sidebar)
        top_lay.addWidget(self.btn_sidebar_toggle)

        self.bc_bar = QFrame()
        self.bc_bar.setObjectName("BreadcrumbBar")
        self.bc_lay = QHBoxLayout(self.bc_bar)
        self.bc_lay.setContentsMargins(0, 0, 0, 0)
        self.bc_lay.setSpacing(2)
        top_lay.addWidget(self.bc_bar, 1)

        self.btn_quick_add = QPushButton("＋")
        self.btn_quick_add.setObjectName("NbPrimaryBtn")
        self.btn_quick_add.setFixedSize(34, 34)
        self.btn_quick_add.setCursor(Qt.PointingHandCursor)
        self.btn_quick_add.setMenu(self._build_new_note_menu())
        self.btn_quick_add.setVisible(False)
        top_lay.addWidget(self.btn_quick_add)

        self.btn_palette = QPushButton("")
        self.btn_palette.setObjectName("NbSearchPill")
        self.btn_palette.setCursor(Qt.PointingHandCursor)
        self.btn_palette.setFixedHeight(34)
        self.btn_palette.setFixedWidth(280)
        self.btn_palette.clicked.connect(self._on_open_palette)
        pill_lay = QHBoxLayout(self.btn_palette)
        pill_lay.setContentsMargins(14, 0, 8, 0)
        pill_lay.setSpacing(8)
        self.palette_text = ElidedLabel("")
        self.palette_text.setObjectName("PaletteHint")
        self.palette_text.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        pill_lay.addWidget(self.palette_text, 1)
        kbd = QLabel("Ctrl K")
        kbd.setObjectName("NbKbdHint")
        kbd.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        pill_lay.addWidget(kbd)
        top_lay.addWidget(self.btn_palette)
        card.addWidget(top)

        # 2b. Cover banner
        cover_wrap = QWidget()
        cw = QVBoxLayout(cover_wrap)
        cw.setContentsMargins(16, 12, 16, 0)
        self.cover_banner = CoverBannerWidget()
        self.cover_banner.setObjectName("CoverBanner")
        cb_lay = QHBoxLayout(self.cover_banner)
        cb_lay.setContentsMargins(10, 8, 10, 8)
        cb_lay.addStretch(1)
        self.btn_cover = QPushButton("")
        self.btn_cover.setObjectName("CoverEditBtn")
        self.btn_cover.setCursor(Qt.PointingHandCursor)
        self.btn_cover.clicked.connect(self._on_cover_menu)
        cb_lay.addWidget(self.btn_cover, 0, Qt.AlignBottom)
        cw.addWidget(self.cover_banner)
        self.cover_wrap = cover_wrap
        card.addWidget(cover_wrap)

        # 2c. Multi-select note-type filter chips (visible inside sections)
        self.type_filter_bar = QWidget()
        tf_outer = QVBoxLayout(self.type_filter_bar)
        tf_outer.setContentsMargins(16, 12, 16, 0)
        tf_outer.setSpacing(0)
        chip_host = QWidget()
        chips = FlowLayout(chip_host, margin=0, h_spacing=6, v_spacing=6)
        self.btn_type_all = QPushButton("")
        self.btn_type_all.setObjectName("ToggleChip")
        self.btn_type_all.setCheckable(True)
        self.btn_type_all.setChecked(True)
        self.btn_type_all.setCursor(Qt.PointingHandCursor)
        self.btn_type_all.clicked.connect(lambda: self.set_note_type_filters(None))
        chips.addWidget(self.btn_type_all)
        self._type_filter_btns: dict[str, QPushButton] = {}
        for nt_key in NOTE_TYPES:
            chips.addWidget(self._make_type_chip(nt_key))
        tf_outer.addWidget(chip_host)
        self.type_filter_bar.setVisible(False)
        card.addWidget(self.type_filter_bar)

        # 2d. Scrollable page
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._content_host = QWidget()
        self._content_host.setMaximumWidth(CONTENT_MAX_WIDTH)
        self._content_lay = QVBoxLayout(self._content_host)
        self._content_lay.setContentsMargins(16, 14, 16, 18)
        self._content_lay.setSpacing(12)
        self.scroll.setWidget(self._content_host)
        card.addWidget(self.scroll, 1)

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
        card.addWidget(self.page_bar)

        # 2f. Statistics chips
        self.status_bar = QFrame()
        self.status_bar.setObjectName("StatusBar")
        sb_outer = QVBoxLayout(self.status_bar)
        sb_outer.setContentsMargins(14, 8, 14, 8)
        self._stats_host = QWidget()
        self._stats_flow = FlowLayout(self._stats_host, margin=0, h_spacing=6, v_spacing=4)
        sb_outer.addWidget(self._stats_host)
        card.addWidget(self.status_bar)

        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self._on_open_search_engine("text"))
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._on_add_note)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._on_open_palette)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._on_toggle_sidebar)

        self.cover_banner.apply_config(self.service.get_cover_config())
        self._apply_sidebar_visibility()
        self._apply_ui_chrome()
        self.reload()

    # ------------------------------------------------------------------
    # Sidebar
    # ------------------------------------------------------------------
    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setObjectName("NbSidebar")
        sb.setFixedWidth(SIDEBAR_WIDTH)
        v = QVBoxLayout(sb)
        v.setContentsMargins(2, 0, 2, 0)
        v.setSpacing(4)

        v.addSpacing(2)

        self.btn_add_note = QPushButton("")
        self.btn_add_note.setObjectName("NbPrimaryBtn")
        self.btn_add_note.setCursor(Qt.PointingHandCursor)
        self.btn_add_note.setFixedHeight(40)
        self.btn_add_note.setMenu(self._build_new_note_menu())
        v.addWidget(self.btn_add_note)

        self.btn_add_section = QPushButton("")
        self.btn_add_section.setObjectName("SecondaryBtn")
        self.btn_add_section.setCursor(Qt.PointingHandCursor)
        self.btn_add_section.setFixedHeight(34)
        self.btn_add_section.clicked.connect(self._on_add_section)
        v.addWidget(self.btn_add_section)
        v.addSpacing(6)

        self.nav_home = SidebarItem("🏠", "", None, align=self._abs_align)
        self.nav_home.clicked.connect(self.go_home)
        self.btn_logo_home = self.nav_home  # backward-compatible alias
        v.addWidget(self.nav_home)

        self.btn_calendar = SidebarItem("📅", "", align=self._abs_align)
        self.btn_calendar.clicked.connect(self._on_open_calendar)
        v.addWidget(self.btn_calendar)

        self.btn_search = SidebarItem("🔍", "", align=self._abs_align)
        self.btn_search.clicked.connect(lambda: self._on_open_search_engine("text"))
        v.addWidget(self.btn_search)

        self.btn_img_search = SidebarItem("🖼️", "", align=self._abs_align)
        self.btn_img_search.clicked.connect(lambda: self._on_open_search_engine("images"))
        v.addWidget(self.btn_img_search)

        self.btn_units = SidebarItem("📏", "", align=self._abs_align)
        self.btn_units.clicked.connect(self._on_open_unit_converter)
        v.addWidget(self.btn_units)

        self.btn_currencies = SidebarItem("💱", "", align=self._abs_align)
        self.btn_currencies.clicked.connect(self._on_open_currencies)
        v.addWidget(self.btn_currencies)

        self.lbl_forums = QLabel("")
        self.lbl_forums.setObjectName("NbSidebarLabel")
        v.addWidget(self.lbl_forums)

        self._tree_scroll = QScrollArea()
        self._tree_scroll.setWidgetResizable(True)
        self._tree_scroll.setFrameShape(QScrollArea.NoFrame)
        self._tree_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tree_host = QWidget()
        self._tree_lay = QVBoxLayout(tree_host)
        self._tree_lay.setContentsMargins(0, 0, 0, 0)
        self._tree_lay.setSpacing(2)
        self._tree_scroll.setWidget(tree_host)
        v.addWidget(self._tree_scroll, 1)

        self.lbl_appearance = QLabel("")
        self.lbl_appearance.setObjectName("NbSidebarLabel")
        v.addWidget(self.lbl_appearance)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.scheme_combo = QComboBox()
        self.scheme_combo.setFixedHeight(32)
        for sc in SUPPORTED_SCHEMES:
            self.scheme_combo.addItem(scheme_label(sc, self.i18n.lang), sc)
        self.scheme_combo.setCurrentIndex(max(0, self.scheme_combo.findData(self.scheme)))
        self.scheme_combo.currentIndexChanged.connect(self._on_scheme_changed)
        row1.addWidget(self.scheme_combo, 1)
        self.btn_theme = QPushButton("")
        self.btn_theme.setObjectName("SecondaryBtn")
        self.btn_theme.setFixedHeight(32)
        self.btn_theme.setCursor(Qt.PointingHandCursor)
        self.btn_theme.clicked.connect(self._on_toggle_theme)
        row1.addWidget(self.btn_theme)
        v.addLayout(row1)

        self.lang_combo = QComboBox()
        self.lang_combo.setFixedHeight(32)
        for lg in SUPPORTED_LANGS:
            self.lang_combo.addItem(LANG_LABELS[lg], lg)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.i18n.lang)))
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        v.addWidget(self.lang_combo)

        row3 = QHBoxLayout()
        row3.setSpacing(6)
        self.btn_export = QPushButton("")
        self.btn_export.setObjectName("SecondaryBtn")
        self.btn_export.setFixedHeight(32)
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.clicked.connect(self._on_export)
        row3.addWidget(self.btn_export, 1)
        self.btn_about = QPushButton("")
        self.btn_about.setObjectName("SecondaryBtn")
        self.btn_about.setFixedHeight(32)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.clicked.connect(self._on_about)
        row3.addWidget(self.btn_about, 1)
        v.addLayout(row3)
        return sb

    def _build_new_note_menu(self) -> QMenu:
        """One action per note type; labels are (re)translated in `_apply_ui_chrome`."""
        menu = QMenu(self)
        for nt_key in NOTE_TYPES:
            act = menu.addAction(NOTE_TYPE_ICONS[nt_key])
            act.triggered.connect(lambda _=False, nt=nt_key: self._on_add_note(nt))
        return menu

    def _rebuild_sidebar_tree(self) -> None:
        while self._tree_lay.count():
            item = self._tree_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for sec in self.service.list_sections():
            depth = int(sec.get("depth", 0) or 0)
            if not sec["accepts_notes"]:
                lbl = ElidedLabel(f"{sec['icon']}  {sec['name']}")
                lbl.setObjectName("NbTreeCategory")
                lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
                self._tree_lay.addWidget(lbl)
                continue
            item = SidebarItem(sec["icon"], sec["name"], sec["notes_count"], tree=True, align=self._abs_align)
            item.set_active(self.current_section_id == sec["id"] and self.current_view != "forum")
            item.clicked.connect(lambda _=False, sid=sec["id"]: self.open_section(sid))
            if depth > 1:
                item.layout().setContentsMargins(10 + 14 * (depth - 1), 0, 10, 0)
            self._tree_lay.addWidget(item)
        self._tree_lay.addStretch(1)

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

        self.title_bar.set_title(self.i18n.t("app_title"), badge=__version__)
        self.title_bar.apply_direction(
            self.i18n.is_rtl,
            min_tip=self.i18n.t("win_min"),
            max_tip=self.i18n.t("win_max"),
            close_tip=self.i18n.t("win_close"),
            ontop_tip=self.i18n.t("win_ontop"),
        )

        self.btn_add_note.setText(f"＋  {self.i18n.t('btn_new_note').lstrip('+ ').strip()}  ▾")
        self.btn_add_section.setText(self.i18n.t("btn_new_section"))
        self.nav_home.text_lbl.setText(self.i18n.t("btn_home"))
        self._set_nav_text(self.btn_calendar, self.i18n.t("btn_open_calendar"))
        self._set_nav_text(self.btn_search, self.i18n.t("btn_search"))
        self._set_nav_text(self.btn_img_search, self.i18n.t("btn_img_search"))
        self._set_nav_text(self.btn_units, self.i18n.t("btn_units"))
        self._set_nav_text(self.btn_currencies, self.i18n.t("btn_currencies"))
        for nav in (self.nav_home, self.btn_calendar, self.btn_search, self.btn_img_search, self.btn_units, self.btn_currencies):
            nav.text_lbl.setAlignment(self._abs_align | Qt.AlignVCenter)
        self.lbl_forums.setText(self.i18n.t("nav_forums"))
        self.lbl_appearance.setText(self.i18n.t("nav_appearance"))
        self.btn_cover.setText(self.i18n.t("btn_cover"))
        self.btn_prev_page.setText(self.i18n.t("page_prev"))
        self.btn_next_page.setText(self.i18n.t("page_next"))
        self.btn_export.setText(f"📤  {self.i18n.t('btn_export')}")
        self.btn_about.setText(f"ⓘ  {self.i18n.t('btn_about')}")
        self.btn_theme.setText(self.i18n.t("btn_theme_light" if self.theme == "dark" else "btn_theme_dark"))
        self.btn_sidebar_toggle.setToolTip(self.i18n.t("tip_toggle_sidebar"))
        self.palette_text.setText(f"🔍  {self.i18n.t('search_pill_ph')}")
        self.btn_quick_add.setToolTip(self.i18n.t("btn_new_note"))

        self.btn_type_all.setText(self.i18n.t("type_filter_all"))
        for nt_key, btn in self._type_filter_btns.items():
            btn.setText(self.i18n.t(f"type_filter_{nt_key}"))
        for menu in (self.btn_add_note.menu(), self.btn_quick_add.menu()):
            for act, nt_key in zip(menu.actions(), NOTE_TYPES):
                act.setText(self.i18n.t(f"type_filter_{nt_key}"))

        self.scheme_combo.blockSignals(True)
        for i, sc in enumerate(SUPPORTED_SCHEMES):
            self.scheme_combo.setItemText(i, scheme_label(sc, self.i18n.lang))
        self.scheme_combo.blockSignals(False)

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
        self.service.set_setting("scheme", self.scheme)
        self._apply_ui_chrome()
        self.reload()

    def _on_toggle_theme(self) -> None:
        self.theme = "light" if self.theme == "dark" else "dark"
        self.service.set_setting("theme", self.theme)
        self._apply_ui_chrome()
        self.reload()

    def _on_lang_changed(self) -> None:
        lg = str(self.lang_combo.currentData() or "ar")
        self.i18n.set_lang(lg)
        self.service.set_setting("lang", lg)
        self._apply_ui_chrome()
        self.reload()

    def _on_ontop_toggled(self, checked: bool) -> None:
        self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(checked))
        self.show()

    def set_note_type_filters(self, types: list[str] | set[str] | None) -> None:
        if not types:
            self.selected_note_types = set()
        else:
            self.selected_note_types = {str(t).strip().lower() for t in types if str(t).strip() in self._type_filter_btns}
        self.btn_type_all.setChecked(len(self.selected_note_types) == 0)
        for k, b in self._type_filter_btns.items():
            b.setChecked(k in self.selected_note_types)
        self.current_page = 1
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
            self.btn_palette.setFixedWidth(280 if self.width() >= AUTO_COLLAPSE_BELOW else 200)
            self._apply_sidebar_visibility()
            self._schedule_relayout()

    def _schedule_relayout(self) -> None:
        if self.current_view in ("forum", "section") and self._layout_signature != (
            self._section_columns(), self._note_columns()
        ):
            self._relayout_timer.start()

    def _on_relayout_timeout(self) -> None:
        if self._closing:
            return
        if self.current_view in ("forum", "section"):
            self.reload()

    def closeEvent(self, event) -> None:
        """Stop pending debounced work so nothing touches the database after the window is closed."""
        self._closing = True
        self._relayout_timer.stop()
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit()

    # ------------------------------------------------------------------
    # Navigation & breadcrumbs
    # ------------------------------------------------------------------
    def go_home(self) -> None:
        self.current_view = "forum"
        self.current_section_id = None
        self.current_note_id = None
        self.current_page = 1
        self.reload()

    def open_section(self, section_id: int) -> None:
        self.current_view = "section"
        self.current_section_id = int(section_id)
        self.current_note_id = None
        self.current_page = 1
        self.reload()

    def open_note_detail(self, note_id: int) -> None:
        note = self.service.get_note(int(note_id))
        if note is None:
            return
        self.current_view = "note"
        self.current_note_id = int(note_id)
        self.current_section_id = note.get("section_id")
        self.reload()

    def _change_page(self, delta: int) -> None:
        self.current_page = max(1, self.current_page + delta)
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

        b_home = CrumbButton(f"🏠 {self.i18n.t('breadcrumb_home')}")
        b_home.setObjectName("BreadcrumbLink")
        b_home.setCursor(Qt.PointingHandCursor)
        b_home.clicked.connect(self.go_home)
        self.bc_lay.addWidget(b_home)
        elided_tail = False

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
        if not elided_tail:
            self.bc_lay.addStretch(1)

    def _clear_content(self) -> None:
        self._clear_layout(self._content_lay)

    def _refresh_stats(self) -> None:
        st = self.service.comprehensive_stats()
        self._clear_layout(self._stats_flow)
        spec = (
            ("📁", "sections", "stat_sections"),
            ("📝", "notes", "stat_notes"),
            ("📇", "contacts", "type_filter_contact"),
            ("🗺️", "locations", "type_filter_location"),
            ("🔗", "bookmarks", "type_filter_bookmark"),
            ("❝", "citations", "type_filter_citation"),
            ("🧪", "procedures", "type_filter_procedure"),
            ("📅", "appointments", "stat_appointments"),
            ("📌", "pinned", "stat_pinned"),
            ("💬", "comments", "stat_comments"),
        )
        for icon, key, label_key in spec:
            chip = QLabel(f"{icon} {st.get(key, 0)}")
            chip.setObjectName("StatChip")
            chip.setToolTip(f"{self.i18n.t(label_key)}: {st.get(key, 0)}")
            self._stats_flow.addWidget(chip)
        self.status_bar.setToolTip(self.i18n.t("stats_summary", **st))

    def _update_nav_state(self) -> None:
        self.nav_home.set_active(self.current_view == "forum")

    def reload(self) -> None:
        self._clear_content()
        self._rebuild_breadcrumbs()
        self._rebuild_sidebar_tree()
        self._update_nav_state()
        self.type_filter_bar.setVisible(self.current_view == "section")
        self.page_bar.setVisible(False)
        self.cover_banner.setFixedHeight(92 if self.current_view == "forum" else 60)
        self._layout_signature = (self._section_columns(), self._note_columns())

        if self.current_view == "forum":
            self._render_forum_home()
        elif self.current_view == "section" and self.current_section_id is not None:
            self._render_section_page(self.current_section_id)
        elif self.current_view == "note" and self.current_note_id is not None:
            self._render_note_detail_page(self.current_note_id)
        else:
            self.current_view = "forum"
            self._render_forum_home()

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
    # View 1: Forum home (categories & sections)
    # ------------------------------------------------------------------
    def _render_forum_home(self) -> None:
        secs = self.service.list_sections()
        st = self.service.comprehensive_stats()
        subtitle = (
            f"{self.i18n.t('stat_sections')} {st.get('sections', 0)}  ·  "
            f"{self.i18n.t('stat_notes')} {st.get('notes', 0)}  ·  "
            f"{self.i18n.t('stat_pinned')} {st.get('pinned', 0)}"
        )
        self._content_lay.addWidget(self._page_header("🏠", self.i18n.t("breadcrumb_home"), subtitle))

        if not secs:
            self._content_lay.addWidget(
                make_empty_state("🗂️", self.i18n.t("forum_empty"), self.i18n.t("forum_empty_hint"))
            )
            return

        by_parent: dict[int | None, list[dict[str, Any]]] = {}
        for s in secs:
            by_parent.setdefault(s["parent_id"], []).append(s)

        def descendants(sec_id: int) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for child in by_parent.get(sec_id, []):
                out.append(child)
                out.extend(descendants(child["id"]))
            return out

        cols = self._section_columns()
        loose: list[QWidget] = []

        def flush_loose() -> None:
            if loose:
                self._content_lay.addWidget(self._grid(list(loose), cols))
                loose.clear()

        for top in by_parent.get(None, []):
            if top["accepts_notes"]:
                loose.append(self._make_section_card(top))
                continue
            flush_loose()
            box = QFrame()
            box.setObjectName("ForumCategoryBox")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 12)
            bl.setSpacing(10)
            bl.addLayout(self._make_section_header(top, is_category=True))
            if top.get("description"):
                dl = QLabel(top["description"])
                dl.setObjectName("SectionDesc")
                dl.setWordWrap(True)
                dl.setAlignment(self._abs_align)
                bl.addWidget(dl)
            kids = descendants(top["id"])
            if kids:
                bl.addWidget(self._grid([self._make_section_card(k) for k in kids], cols))
            self._content_lay.addWidget(box)
        flush_loose()

    def _make_section_header(self, sec: dict[str, Any], is_category: bool) -> QHBoxLayout:
        hdr = QHBoxLayout()
        hdr.setSpacing(2)
        title = ElidedLabel(f"{sec['icon']}  {sec['name']}")
        title.setObjectName("SectionTitle" if is_category else "CardHeading")
        title.setAlignment(self._abs_align | Qt.AlignVCenter)
        hdr.addWidget(title, 1)
        if is_category:
            cnt = QLabel(self.i18n.t("section_notes_count", count=sec["notes_count"]))
            cnt.setObjectName("StickyTagChip")
            hdr.addWidget(cnt)
            hdr.addSpacing(4)
        hdr.addWidget(self._action_btn("▲", lambda sid=sec["id"]: self._move_section(sid, -1)))
        hdr.addWidget(self._action_btn("▼", lambda sid=sec["id"]: self._move_section(sid, 1)))
        hdr.addWidget(self._action_btn("✎", lambda s=sec: self._on_edit_section(s)))
        hdr.addWidget(self._action_btn("✕", lambda sid=sec["id"]: self._on_delete_section(sid), danger=True))
        return hdr

    def _action_btn(self, text: str, fn, danger: bool = False) -> QPushButton:
        b = self._icon_button(text, danger=danger, size=28)
        b.clicked.connect(lambda _=False, f=fn: f())
        return b

    def _make_section_card(self, sec: dict[str, Any]) -> QFrame:
        card = ClickableFrame()
        card.setObjectName("ForumSectionCard")
        card.clicked.connect(lambda sid=sec["id"]: self.open_section(sid))
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 12, 12, 10)
        cl.setSpacing(8)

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
            d = QLabel(sec["description"])
            d.setObjectName("SectionDesc")
            d.setWordWrap(True)
            d.setAlignment(self._abs_align)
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
            sub = self.i18n.t("section_notes_count", count=sec["notes_count"])
            if sec.get("description"):
                sub = f"{sub}  ·  {sec['description']}"
            btn_new = QPushButton(self.i18n.t("btn_new_note"))
            btn_new.setCursor(Qt.PointingHandCursor)
            btn_new.clicked.connect(lambda: self._on_add_note())
            btn_edit = self._icon_button("✎", self.i18n.t("btn_edit"), size=34)
            btn_edit.clicked.connect(lambda _=False, s=sec: self._on_edit_section(s))
            self._content_lay.addWidget(self._page_header(sec["icon"], sec["name"], sub, [btn_edit, btn_new]))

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

    def _tag_chips(self, tags: list[str], limit: int = 5) -> QWidget:
        host = QWidget()
        flow = FlowLayout(host, margin=0, h_spacing=5, v_spacing=5)
        for tg in [t for t in tags if t][:limit]:
            chip = QLabel(f"# {tg}")
            chip.setObjectName("StickyTagChip")
            flow.addWidget(chip)
        return host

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
        icon = QLabel(row.get("icon", "📝"))
        icon.setStyleSheet("font-size: 16px;")
        top.addWidget(icon)
        top.addWidget(make_badge(self._type_label(row), nt))
        if row.get("is_pinned"):
            top.addWidget(make_badge(f"📌 {self.i18n.t('pinned_badge')}", None, "PinBadge"))
        top.addStretch(1)
        if nt == "bookmark" and (row.get("bookmark_data") or {}).get("url"):
            u = row["bookmark_data"]["url"]
            b_ext = QPushButton(self.i18n.t("btn_open_external_url"))
            b_ext.setObjectName("SecondaryBtn")
            b_ext.setCursor(Qt.PointingHandCursor)
            b_ext.clicked.connect(lambda _=False, url=u: QDesktopServices.openUrl(QUrl(url)))
            top.addWidget(b_ext)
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
    # View 3: Note detail (all types + images + integrated comments)
    # ------------------------------------------------------------------
    def _render_note_detail_page(self, note_id: int) -> None:
        note = self.service.get_note(note_id)
        if note is None:
            self.go_home()
            return

        abs_align = self._abs_align
        nt = note.get("note_type", "simple")

        wrap = QWidget()
        wrap.setMaximumWidth(DETAIL_MAX_WIDTH)
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(12)

        # Toolbar: back · badges · actions
        bar = QHBoxLayout()
        bar.setSpacing(6)
        arrow = "→" if self.i18n.is_rtl else "←"
        b_back = QPushButton(f"{arrow}  {self.i18n.t('btn_back')}")
        b_back.setObjectName("SecondaryBtn")
        b_back.setCursor(Qt.PointingHandCursor)
        b_back.clicked.connect(self._on_back_from_note)
        bar.addWidget(b_back)
        bar.addStretch(1)

        b_pin = self._icon_button("📌", self.i18n.t("tip_pin_note"), size=34)
        b_pin.setCheckable(True)
        b_pin.setChecked(bool(note.get("is_pinned")))
        b_pin.clicked.connect(lambda: self._on_toggle_pin(note_id))
        bar.addWidget(b_pin)
        b_ed = QPushButton(f"✎  {self.i18n.t('btn_edit')}")
        b_ed.setObjectName("SecondaryBtn")
        b_ed.setCursor(Qt.PointingHandCursor)
        b_ed.clicked.connect(lambda: self._on_edit_note(note))
        bar.addWidget(b_ed)
        b_del = QPushButton(f"✕  {self.i18n.t('btn_delete')}")
        b_del.setObjectName("DangerBtn")
        b_del.setCursor(Qt.PointingHandCursor)
        b_del.clicked.connect(lambda: self._on_delete_note(note_id))
        bar.addWidget(b_del)
        wl.addLayout(bar)

        card = QFrame()
        card.setObjectName("NoteDetailCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(12)

        meta = QHBoxLayout()
        meta.setSpacing(6)
        ic = QLabel(note.get("icon", "📝"))
        ic.setStyleSheet("font-size: 22px;")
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

        # Integrated comments
        comments = self.service.list_comments(note_id)
        c_box = QFrame()
        c_box.setObjectName("NoteDetailCard")
        c_lay = QVBoxLayout(c_box)
        c_lay.setContentsMargins(18, 14, 18, 14)
        c_lay.setSpacing(8)
        c_hdr = QLabel(self.i18n.t("comments_title", count=len(comments)))
        c_hdr.setObjectName("CardHeading")
        c_lay.addWidget(c_hdr)

        for cm in comments:
            cm_f = QFrame()
            cm_f.setObjectName("CommentCard")
            cml = QHBoxLayout(cm_f)
            cml.setContentsMargins(12, 8, 8, 8)
            txt = QLabel(f"{cm['icon']} {cm['body']}")
            txt.setWordWrap(True)
            txt.setAlignment(abs_align)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(txt)
            tm = QLabel(bidi_text(f"🕒 {cm['updated_at']}"))
            tm.setObjectName("StickyTime")
            col.addWidget(tm)
            cml.addLayout(col, 1)
            b_dc = self._icon_button("✕", self.i18n.t("btn_delete"), danger=True, size=28)
            b_dc.clicked.connect(lambda _=False, cid=cm["id"]: self._on_delete_comment(cid))
            cml.addWidget(b_dc, 0, Qt.AlignTop)
            c_lay.addWidget(cm_f)

        add_c_row = QHBoxLayout()
        add_c_row.setSpacing(8)
        self._comment_icon_cb = _build_icon_combo("💬")
        add_c_row.addWidget(self._comment_icon_cb, 0, Qt.AlignTop)
        self._comment_ed = QTextEdit()
        self._comment_ed.setFixedHeight(56)
        self._comment_ed.setPlaceholderText(self.i18n.t("ph_comment"))
        _apply_text_direction(self._comment_ed, self.i18n.is_rtl)
        add_c_row.addWidget(self._comment_ed, 1)
        b_add_c = QPushButton(self.i18n.t("btn_add_comment"))
        b_add_c.setCursor(Qt.PointingHandCursor)
        b_add_c.clicked.connect(lambda: self._on_add_comment(note_id))
        add_c_row.addWidget(b_add_c, 0, Qt.AlignTop)
        c_lay.addLayout(add_c_row)
        wl.addWidget(c_box)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(wrap, 100)
        row.addStretch(1)
        self._content_lay.addLayout(row)

    def _on_back_from_note(self) -> None:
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
        if any(str(v).strip() for v in w.values()):
            w_txt = "  ·  ".join(x for x in [f"Tmax: {w['temp_max']}°C" if w.get("temp_max") else "", f"Tmin: {w['temp_min']}°C" if w.get("temp_min") else "", f"Hum: {w['humidity_pct']}%" if w.get("humidity_pct") else "", f"Wind: {w['wind_kmh']} km/h" if w.get("wind_kmh") else "", f"Rain: {w['rain_mm']} mm" if w.get("rain_mm") else ""] if x)
            lay.addWidget(self._meta_label(f"☀️ {w_txt}", align=abs_align))
        wa = ed.get("water") or {}
        if any(str(v).strip() for v in wa.values()):
            wa_txt = "  ·  ".join(x for x in [wa.get("source", ""), f"pH: {wa['ph']}" if wa.get("ph") else "", f"EC: {wa['ec']} dS/m" if wa.get("ec") else "", f"TDS: {wa['tds']} ppm" if wa.get("tds") else "", f"SAR: {wa['sar']}" if wa.get("sar") else ""] if x)
            lay.addWidget(self._meta_label(f"💧 {wa_txt}", align=abs_align))
            suit = ed.get("water_suitability") or {}
            if suit.get("label") and suit["label"] != "—":
                sl = QLabel(f"💧 {suit['label']}"); sl.setObjectName("EnvSuitability"); sl.setProperty("level", suit.get("level", "ok")); lay.addWidget(sl)
        so = ed.get("soil") or {}
        if any(str(v).strip() for v in so.values()):
            so_txt = "  ·  ".join(x for x in [so.get("texture", ""), f"pH: {so['ph']}" if so.get("ph") else "", f"EC: {so['ec']}" if so.get("ec") else "", f"OM: {so['om_pct']}%" if so.get("om_pct") else "", f"NPK: {so['npk']}" if so.get("npk") else ""] if x)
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
        for u in ("m", "cm", "mm", "ft", "in"):
            ucb.addItem(u, u)
        ucb.setCurrentIndex(max(0, ucb.findData(base_u))); top.addWidget(ucb)
        def _update_u() -> None:
            tu = str(ucb.currentData() or base_u)
            k = UnitService.convert(1.0, base_u, tu, "length")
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
                "icon": "",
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
            p = dlg.get_payload()
            created = self.service.create_note(**p)
            self.open_note_detail(created["id"])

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
            p = dlg.get_payload()
            self.service.update_note(note_id=note["id"], **p)
            self.reload()

    def _on_toggle_pin(self, note_id: int) -> None:
        self.service.toggle_pin(note_id)
        self.reload()

    def _on_delete_note(self, note_id: int) -> None:
        if QMessageBox.question(self, self.i18n.t("btn_delete"), self.i18n.t("confirm_delete_note")) == QMessageBox.Yes:
            sid = self.current_section_id
            self.service.delete_note(note_id)
            if sid is not None:
                self.open_section(sid)
            else:
                self.go_home()

    def _on_add_comment(self, note_id: int) -> None:
        body = self._comment_ed.toPlainText().strip()
        if not body:
            return
        self.service.add_comment(note_id, body, icon=str(self._comment_icon_cb.currentData() or "💬"))
        self.reload()

    def _on_delete_comment(self, comment_id: int) -> None:
        self.service.delete_comment(comment_id)
        self.reload()

    def _on_add_section(self) -> None:
        dlg = SectionEditorDialog(self.i18n, self.service.list_sections(), theme=self.theme, scheme=self.scheme, parent=self)
        if dlg.exec() == SectionEditorDialog.Accepted:
            self.service.create_section(**dlg.get_payload())
            self.reload()

    def _on_edit_section(self, sec: dict[str, Any]) -> None:
        dlg = SectionEditorDialog(self.i18n, self.service.list_sections(), existing=sec, theme=self.theme, scheme=self.scheme, parent=self)
        if dlg.exec() == SectionEditorDialog.Accepted:
            p = dlg.get_payload()
            self.service.update_section(sec["id"], update_parent=True, **p)
            self.reload()

    def _move_section(self, section_id: int, direction: int) -> None:
        self.service.move_section(section_id, direction)
        self.reload()

    def _on_delete_section(self, section_id: int) -> None:
        if QMessageBox.question(self, self.i18n.t("btn_delete"), self.i18n.t("confirm_delete_section")) == QMessageBox.Yes:
            self.service.delete_section(section_id)
            self.go_home()

    def _on_cover_menu(self) -> None:
        menu = QMenu(self)
        for key in COVER_PRESETS:
            act = menu.addAction(key.replace("_", " ").title())
            act.triggered.connect(lambda _=False, k=key: self._apply_cover_preset(k))
        menu.addSeparator()
        act_c = menu.addAction(self.i18n.t("cover_custom_btn"))
        act_c.triggered.connect(self._choose_custom_cover)
        menu.exec(self.btn_cover.mapToGlobal(QPoint(0, self.btn_cover.height())))

    def _apply_cover_preset(self, key: str) -> None:
        self.cover_banner.apply_config(self.service.set_cover_preset(key))

    def _choose_custom_cover(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, self.i18n.t("cover_custom_btn"), "", "Images (*.png *.jpg *.jpeg *.webp)")
        if fp:
            self.cover_banner.apply_config(self.service.set_custom_cover(fp))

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
            p = dlg.get_payload()
            created = self.service.create_note(**p)
            self.open_note_detail(created["id"])

    def _on_export(self) -> None:
        fp, _ = QFileDialog.getSaveFileName(self, self.i18n.t("btn_export"), "moussahamdi_notes.json", "JSON (*.json);;CSV (*.csv)")
        if not fp:
            return
        res = self.service.export_with_images(fp)
        QMessageBox.information(self, self.i18n.t("btn_export"), self.i18n.t("export_success", notes=res["notes_count"], images=res["images_count"]))

    def _on_about(self) -> None:
        AboutDialog(self.i18n, self.service.db.db_path, theme=self.theme, scheme=self.scheme, parent=self).exec()

    # ------------------------------------------------------------------
    # Command palette (Ctrl+K)
    # ------------------------------------------------------------------
    def build_palette_commands(self) -> list[PaletteCommand]:
        t = self.i18n.t
        action = t("palette_kind_action")
        cmds: list[PaletteCommand] = []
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
            PaletteCommand("📤", t("btn_export"), action, self._on_export),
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
