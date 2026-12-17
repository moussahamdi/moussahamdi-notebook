"""Unified editor dialogs for all 13 note types, sections, and image descriptions."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDateTime, QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notebook_app.core.i18n import I18n, icon_tooltip
from notebook_app.core.suggested_tags import DEFAULT_SUGGESTION_BATCH_SIZE, SuggestedTagDeck
from notebook_app.core.theme import NOTE_TYPES, build_qss
from notebook_app.services.currency_service import DEFAULT_CURRENCY_RATES
from notebook_app.services.validators import (
    COMPOUND_TITLE_MAX_WORDS,
    DEFAULT_BIO_TEMPLATES,
    MAX_IMAGES_PER_NOTE,
    NOTE_MAX_WORDS,
    NOTE_MIN_WORDS,
    SUPPORTED_ENV_KINDS,
    SUPPORTED_METER_TYPES,
    SUPPORTED_SHAPES_3D,
    clamp_caption_5_words,
    count_words,
    first_n_words,
    parse_copied_coordinates,
    split_tags,
    validate_bookmark_payload,
    validate_contact_payload,
    validate_location_payload,
)
from notebook_app.services.weather_service import fetch_weather_for_coords
from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import FlowLayout, bidi_text, copy_to_clipboard, install_form_keyboard_nav
from notebook_app.ui.dialogs.map_picker_dialog import SatelliteMapPickerDialog

DEFAULT_ICONS: tuple[str, ...] = (
    "📝", "📁", "📂", "📌", "💡", "🎯", "💬", "✅", "⭐", "🔥", "🎙️",
    "📇", "🗺️", "📍", "🔗", "🌐", "❝", "📖", "🧪", "🍳", "🌱", "🛡️", "📅", "🕒", "⚡", "🏷️", "⚖️", "🌦️", "🧬", "📐",
)


def _build_icon_combo(current_icon: str = "📝", lang: str = "ar") -> QComboBox:
    combo = QComboBox()
    combo.setObjectName("IconCombo")
    combo.setFixedHeight(36)
    combo.setFixedWidth(92)
    combo.view().setMinimumWidth(110)
    for ic in DEFAULT_ICONS:
        combo.addItem(ic, ic)
        combo.setItemData(combo.count() - 1, icon_tooltip(lang, ic), Qt.ToolTipRole)
    if current_icon and combo.findData(current_icon) < 0:
        combo.insertItem(0, current_icon, current_icon)
        combo.setItemData(0, icon_tooltip(lang, current_icon), Qt.ToolTipRole)
    idx = combo.findData(current_icon)
    combo.setCurrentIndex(max(0, idx))

    def _sync_tip() -> None:
        ic = str(combo.currentData() or combo.currentText() or "")
        combo.setToolTip(icon_tooltip(lang, ic))

    combo.currentIndexChanged.connect(lambda _i: _sync_tip())
    _sync_tip()
    return combo


def _num_str(val: Any) -> str:
    return "" if val is None else str(val)


class _WeatherFetchBus(QObject):
    done = Signal(bool, object)


class _WeatherFetchTask(QRunnable):
    def __init__(self, lat: float, lng: float, bus: _WeatherFetchBus):
        super().__init__()
        self.lat, self.lng, self.bus = lat, lng, bus

    def _emit(self, ok: bool, payload: Any) -> None:
        try:
            self.bus.done.emit(ok, payload)
        except RuntimeError:
            pass

    def run(self) -> None:
        try:
            self._emit(True, fetch_weather_for_coords(self.lat, self.lng))
        except Exception as exc:
            self._emit(False, str(exc))


def _apply_text_direction(editor: QTextEdit, is_rtl: bool) -> None:
    align = (Qt.AlignRight if is_rtl else Qt.AlignLeft) | Qt.AlignAbsolute
    opt = editor.document().defaultTextOption()
    opt.setTextDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
    opt.setAlignment(align)
    editor.document().setDefaultTextOption(opt)
    editor.setAlignment(align)


class ForumEditorToolbar(QFrame):
    """Compact forum BBCode toolbar attached to any QTextEdit."""

    def __init__(self, editor: QTextEdit, parent: QWidget | None = None):
        super().__init__(parent)
        self.editor = editor
        self.setObjectName("FilterBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(3)

        buttons = [
            ("B", "[b]", "[/b]"),
            ("I", "[i]", "[/i]"),
            ("U", "[u]", "[/u]"),
            ("❝", "[quote]", "[/quote]"),
            ("•", "[list]\n[*]", "\n[/list]"),
            ("</>", "[code]", "[/code]"),
        ]
        for label, open_t, close_t in buttons:
            btn = QPushButton(label)
            btn.setObjectName("SecondaryBtn")
            btn.setFixedHeight(28)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, ot=open_t, ct=close_t: self._wrap(ot, ct))
            lay.addWidget(btn)
        lay.addStretch(1)
        btn_copy = QPushButton("📋")
        btn_copy.setObjectName("IconBtn")
        btn_copy.setFixedSize(28, 28)
        btn_copy.setCursor(Qt.PointingHandCursor)
        btn_copy.setToolTip("نسخ النص / Copy text")
        btn_copy.clicked.connect(lambda: copy_to_clipboard(self.editor.toPlainText(), btn_copy))
        lay.addWidget(btn_copy)

    def _wrap(self, open_tag: str, close_tag: str) -> None:
        cur = self.editor.textCursor()
        selected = cur.selectedText()
        cur.insertText(f"{open_tag}{selected}{close_tag}")
        self.editor.setFocus()


class ImageDescriptorDialog(QDialog):
    """Prompts for 5-word image caption and semantic metadata with a Skip option."""

    def __init__(
        self,
        i18n: I18n,
        filename: str,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self._skipped = False
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(420, 380)

        direction = Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        slay.setSpacing(0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(f"🖼️ {filename[:28]}")
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)

        self.cap_ed = self._add_field(lay, i18n.t("lbl_img_caption"))
        self.people_ed = self._add_field(lay, i18n.t("lbl_img_people"))
        self.objects_ed = self._add_field(lay, i18n.t("lbl_img_objects"))
        self.actions_ed = self._add_field(lay, i18n.t("lbl_img_actions"))
        self.props_ed = self._add_field(lay, i18n.t("lbl_img_props"))

        btns = QHBoxLayout()
        btns.setSpacing(6)
        btn_skip = QPushButton(i18n.t("btn_skip"))
        btn_skip.setObjectName("SecondaryBtn")
        btn_skip.setCursor(Qt.PointingHandCursor)
        btn_skip.clicked.connect(self._on_skip)
        btns.addWidget(btn_skip)
        btns.addStretch(1)

        btn_save = QPushButton(i18n.t("btn_save"))
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self.accept)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        install_form_keyboard_nav(self)

    @staticmethod
    def _add_field(parent_lay: QVBoxLayout, label: str) -> QLineEdit:
        lbl = QLabel(label)
        lbl.setObjectName("FieldLabel")
        parent_lay.addWidget(lbl)
        ed = QLineEdit()
        parent_lay.addWidget(ed)
        return ed

    def _on_skip(self) -> None:
        self._skipped = True
        self.accept()

    def get_metadata(self) -> dict[str, str]:
        if self._skipped:
            return {"caption": "", "people": "", "objects": "", "actions": "", "object_properties": ""}
        return {
            "caption": clamp_caption_5_words(self.cap_ed.text()),
            "people": self.people_ed.text().strip(),
            "objects": self.objects_ed.text().strip(),
            "actions": self.actions_ed.text().strip(),
            "object_properties": self.props_ed.text().strip(),
        }


class SectionEditorDialog(QDialog):
    """Create or edit a forum category or section."""

    def __init__(
        self,
        i18n: I18n,
        sections: list[dict[str, Any]],
        existing: dict[str, Any] | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.existing = existing
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(440, 400)

        direction = Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        slay.setSpacing(0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("dlg_sec_edit" if existing else "dlg_sec_new"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(7)

        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        self.icon_combo = _build_icon_combo(existing.get("icon", "📁") if existing else "📁", lang=i18n.lang)
        name_row.addWidget(self.icon_combo)
        self.name_ed = QLineEdit(existing.get("name", "") if existing else "")
        self.name_ed.setPlaceholderText(i18n.t("lbl_sec_name"))
        name_row.addWidget(self.name_ed, 1)
        lay.addLayout(name_row)

        lbl_desc = QLabel(i18n.t("lbl_sec_desc"))
        lbl_desc.setObjectName("FieldLabel")
        lay.addWidget(lbl_desc)
        self.desc_ed = QTextEdit()
        self.desc_ed.setFixedHeight(74)
        self.desc_ed.setAcceptRichText(False)
        if existing:
            self.desc_ed.setPlainText(existing.get("description", ""))
        lay.addWidget(self.desc_ed)

        lbl_parent = QLabel(i18n.t("lbl_sec_parent"))
        lbl_parent.setObjectName("FieldLabel")
        lay.addWidget(lbl_parent)
        self.parent_combo = QComboBox()
        self.parent_combo.addItem(i18n.t("opt_top_level"), None)
        ex_id = int(existing["id"]) if existing else None
        excluded_ids: set[int] = set()
        if ex_id is not None:
            children_by_parent: dict[int | None, list[int]] = {}
            for s_item in sections:
                pid_raw = s_item.get("parent_id")
                children_by_parent.setdefault(int(pid_raw) if pid_raw is not None else None, []).append(int(s_item["id"]))
            stack = [ex_id]
            while stack:
                cur = stack.pop()
                if cur not in excluded_ids:
                    excluded_ids.add(cur)
                    stack.extend(children_by_parent.get(cur, []))
        for sec in sections:
            if int(sec["id"]) in excluded_ids:
                continue
            self.parent_combo.addItem(f"{sec.get('icon', '📁')} {sec['name']}", int(sec["id"]))
        if existing and existing.get("parent_id") is not None:
            pi = self.parent_combo.findData(int(existing["parent_id"]))
            if pi >= 0:
                self.parent_combo.setCurrentIndex(pi)
        lay.addWidget(self.parent_combo)

        self.chk_accepts = QCheckBox(i18n.t("chk_accepts_notes"))
        self.chk_accepts.setChecked(bool(existing.get("accepts_notes", True)) if existing else True)
        lay.addWidget(self.chk_accepts)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btn_save = QPushButton(i18n.t("btn_save"))
        btn_save.clicked.connect(self._on_save)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        install_form_keyboard_nav(self)

    def _on_save(self) -> None:
        if not self.name_ed.text().strip():
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("lbl_sec_name"))
            return
        self.accept()

    def get_payload(self) -> dict[str, Any]:
        return {
            "name": self.name_ed.text().strip(),
            "description": self.desc_ed.toPlainText().strip(),
            "parent_id": self.parent_combo.currentData(),
            "accepts_notes": self.chk_accepts.isChecked(),
            "icon": str(self.icon_combo.currentData() or "📁"),
        }


class DescriptionEditorDialog(QDialog):
    """Quick dialog for editing a section description."""

    def __init__(self, i18n: I18n, current_desc: str = "", theme: str = "light", scheme: str = "emerald", parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(420, 270)
        self.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("dlg_desc_edit"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        self.desc_ed = QTextEdit()
        self.desc_ed.setAcceptRichText(False)
        self.desc_ed.setPlainText(current_desc or "")
        lay.addWidget(self.desc_ed, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton(i18n.t("btn_cancel"))
        b_cancel.setObjectName("SecondaryBtn")
        b_cancel.clicked.connect(self.reject)
        btns.addWidget(b_cancel)
        b_save = QPushButton(i18n.t("btn_save"))
        b_save.clicked.connect(self.accept)
        btns.addWidget(b_save)
        lay.addLayout(btns)
        slay.addLayout(lay, 1)
        root.addWidget(shell)
        install_form_keyboard_nav(self)

    def get_description(self) -> str:
        return self.desc_ed.toPlainText().strip()


class NoteEditorDialog(QDialog):
    """Unified editor for Simple Notes, all 5 Compound Note Types, and Calendar Appointments."""

    def __init__(
        self,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        existing: dict[str, Any] | None = None,
        sections: list[dict[str, Any]] | None = None,
        default_section_id: int | None = None,
        contacts: list[dict[str, Any]] | None = None,
        linkable_notes: list[dict[str, Any]] | None = None,
        tiles_dir: Path | None = None,
        service=None,
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.theme = theme
        self.scheme = scheme
        self.existing = existing
        self._closed = False
        self._weather_bus = _WeatherFetchBus(self)
        self._weather_bus.done.connect(self._on_weather_fetch_done)
        self._service = service
        self._contacts = contacts or []
        self._linkable_notes = linkable_notes or []
        self._currencies = service.list_supported_currencies() if service else sorted(DEFAULT_CURRENCY_RATES.keys())
        self._tiles_dir = tiles_dir or (Path.home() / ".moussahamdi_map_tiles")
        self._images: list[dict[str, str]] = []
        if existing:
            for im in existing.get("images") or []:
                self._images.append({
                    "path": str(im.get("path") or im.get("filename") or ""),
                    "caption": str(im.get("caption") or ""),
                    "people": str(im.get("people") or ""),
                    "objects": str(im.get("objects") or ""),
                    "actions": str(im.get("actions") or ""),
                    "object_properties": str(im.get("object_properties") or ""),
                })

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(600, 760)
        self.setMinimumSize(460, 560)

        direction = Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight
        self.setLayoutDirection(direction)
        self.setStyleSheet(build_qss(theme, rtl=i18n.is_rtl, scheme=scheme))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        shell = make_window_shell(self)
        slay = QVBoxLayout(shell)
        slay.setContentsMargins(0, 0, 0, 0)
        slay.setSpacing(0)

        tb = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        is_edit = bool(existing and int(existing.get("id") or 0) > 0)
        tb.set_title(i18n.t("dlg_note_edit" if is_edit else "dlg_note_new"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        scroll = QScrollArea()
        self._scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.NoFocus)
        body_w = QWidget()
        body_lay = QVBoxLayout(body_w)
        body_lay.setContentsMargins(12, 8, 12, 8)
        body_lay.setSpacing(7)
        scroll.setWidget(body_w)

        # Full-width Header (Section, Icon, Note Type Chips)
        self._header_widget = QWidget()
        hdr_lay = QVBoxLayout(self._header_widget)
        hdr_lay.setContentsMargins(0, 0, 0, 0)
        hdr_lay.setSpacing(6)

        # Row 1: Section & Icon
        sec_row = QHBoxLayout()
        sec_row.setSpacing(6)
        lbl_sec = QLabel(i18n.t("lbl_section"))
        lbl_sec.setObjectName("FieldLabel")
        sec_row.addWidget(lbl_sec)

        self.sec_combo = QComboBox()
        self.sec_combo.setFixedHeight(34)
        for sec in (sections or []):
            self.sec_combo.addItem(f"{sec.get('icon', '📝')} {sec['name']}", int(sec["id"]))
        target_sid = existing.get("section_id") if existing else default_section_id
        if target_sid is not None:
            si = self.sec_combo.findData(int(target_sid))
            if si >= 0:
                self.sec_combo.setCurrentIndex(si)
        sec_row.addWidget(self.sec_combo, 1)

        _type_default_icons = {
            "simple": "📝", "contact": "📇", "location": "🗺️", "bookmark": "🔗", "citation": "❝",
            "procedure": "🧪", "appointment": "📅", "meter": "⚡", "product": "🏷️", "comparison": "⚖️",
            "environment": "🌦️", "bio": "🧬", "engineering": "📐",
        }
        init_nt = str((existing or {}).get("note_type") or "simple").strip().lower()
        init_icon = str((existing or {}).get("icon") or "").strip() or _type_default_icons.get(init_nt, "📝")
        self.icon_combo = _build_icon_combo(init_icon, lang=i18n.lang)
        sec_row.addWidget(self.icon_combo)
        hdr_lay.addLayout(sec_row)

        # Row 2: Note Type selector (Simple + 12 Compound Types)
        lbl_nt = QLabel(i18n.t("lbl_note_type"))
        lbl_nt.setObjectName("FieldLabel")
        hdr_lay.addWidget(lbl_nt)

        self.note_type_combo = QComboBox()
        self.note_type_combo.setFixedHeight(34)
        self.note_type_combo.addItem(i18n.t("note_type_simple"), "simple")
        self.note_type_combo.addItem(i18n.t("note_type_contact"), "contact")
        self.note_type_combo.addItem(i18n.t("note_type_location"), "location")
        self.note_type_combo.addItem(i18n.t("note_type_bookmark"), "bookmark")
        self.note_type_combo.addItem(i18n.t("note_type_citation"), "citation")
        self.note_type_combo.addItem(i18n.t("note_type_procedure"), "procedure")
        self.note_type_combo.addItem(i18n.t("note_type_appointment"), "appointment")
        self.note_type_combo.addItem(i18n.t("note_type_meter"), "meter")
        self.note_type_combo.addItem(i18n.t("note_type_product"), "product")
        self.note_type_combo.addItem(i18n.t("note_type_comparison"), "comparison")
        self.note_type_combo.addItem(i18n.t("note_type_environment"), "environment")
        self.note_type_combo.addItem(i18n.t("note_type_bio"), "bio")
        self.note_type_combo.addItem(i18n.t("note_type_engineering"), "engineering")
        cur_type = (existing.get("note_type") if existing else "simple") or "simple"
        t_idx = self.note_type_combo.findData(cur_type)
        self.note_type_combo.setCurrentIndex(max(0, t_idx))
        self.note_type_combo.currentIndexChanged.connect(self._on_note_type_changed)

        # The combo remains the single source of truth (payload, validation); chips are its visual front-end.
        self.note_type_combo.setParent(body_w)
        self.note_type_combo.hide()
        chip_host = QWidget()
        chip_flow = FlowLayout(chip_host, margin=0, h_spacing=6, v_spacing=6)
        self._type_chip_btns: dict[str, QPushButton] = {}
        self._type_chip_group = QButtonGroup(self)
        self._type_chip_group.setExclusive(True)
        for nt_key in NOTE_TYPES:
            chip = QPushButton(i18n.t(f"type_filter_{nt_key}"))
            chip.setObjectName("ToggleChip")
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _=False, nt=nt_key: self._on_type_chip_clicked(nt))
            self._type_chip_group.addButton(chip)
            self._type_chip_btns[nt_key] = chip
            chip_flow.addWidget(chip)
        hdr_lay.addWidget(chip_host)
        body_lay.addWidget(self._header_widget)

        # Two-column content container:
        # - Column 1 (Right in RTL / Left in LTR): Body/Title + active compound note panel
        # - Column 2 (Left in RTL / Right in LTR): Tags, Suggested Tags, Pin, Attached Images (shown for compound notes)
        self._columns_row = QHBoxLayout()
        self._columns_row.setContentsMargins(0, 0, 0, 0)
        self._columns_row.setSpacing(12)

        self._col1_widget = QWidget()
        self._col1_layout = QVBoxLayout(self._col1_widget)
        self._col1_layout.setContentsMargins(0, 0, 0, 0)
        self._col1_layout.setSpacing(7)

        self._col2_widget = QWidget()
        self._col2_layout = QVBoxLayout(self._col2_widget)
        self._col2_layout.setContentsMargins(0, 0, 0, 0)
        self._col2_layout.setSpacing(7)
        self._col2_layout.addStretch(1)

        self._columns_row.addWidget(self._col1_widget, 6)
        self._columns_row.addWidget(self._col2_widget, 4)
        body_lay.addLayout(self._columns_row, 1)

        # Body / Compound Title + Forum Toolbar + Word Counter
        body_hdr = QHBoxLayout()
        self.body_lbl = QLabel(i18n.t("lbl_note_body"))
        self.body_lbl.setObjectName("FieldLabel")
        body_hdr.addWidget(self.body_lbl, 1)
        self.word_counter_lbl = QLabel("")
        self.word_counter_lbl.setObjectName("WordCounter")
        body_hdr.addWidget(self.word_counter_lbl)
        self._col1_layout.addLayout(body_hdr)

        self.body_ed = QTextEdit()
        self.body_ed.setAcceptRichText(False)
        self.body_ed.setTabChangesFocus(True)
        self.body_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.body_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body_ed.setMinimumHeight(52)
        if existing and existing.get("body"):
            self.body_ed.setPlainText(str(existing["body"]))
        _apply_text_direction(self.body_ed, i18n.is_rtl)
        self.body_ed.textChanged.connect(self._update_word_counter)

        self.forum_toolbar = ForumEditorToolbar(self.body_ed, self._col1_widget)
        self._col1_layout.addWidget(self.forum_toolbar)
        self._col1_layout.addWidget(self.body_ed)

        # ---- Panel 1: Contact (Type 1) ----
        self._build_contact_panel(self._col1_layout, (existing.get("contact_data") if existing else None) or {})
        # ---- Panel 2: Location (Type 2) ----
        self._build_location_panel(self._col1_layout, (existing.get("location_data") if existing else None) or {})
        # ---- Panel 3: Bookmark (Type 3) ----
        self._build_bookmark_panel(self._col1_layout, (existing.get("bookmark_data") if existing else None) or {})
        # ---- Panel 4: Citation (Type 4) ----
        self._build_citation_panel(self._col1_layout, (existing.get("citation_data") if existing else None) or {})
        # ---- Panel 5: Procedure (Type 5) ----
        self._build_procedure_panel(self._col1_layout, (existing.get("procedure_data") if existing else None) or {})
        # ---- Panel 6: Appointment (v1.1.7) ----
        self._build_appointment_panel(self._col1_layout, (existing.get("appointment_data") if existing else None) or {})
        self._build_meter_panel(self._col1_layout, (existing.get("meter_data") if existing else None) or {})
        self._build_product_panel(self._col1_layout, (existing.get("product_data") if existing else None) or {})
        self._build_comparison_panel(self._col1_layout, (existing.get("comparison_data") if existing else None) or {})
        self._build_environment_panel(self._col1_layout, (existing.get("environment_data") if existing else None) or {})
        self._build_bio_panel(self._col1_layout, (existing.get("bio_data") if existing else None) or {})
        self._build_engineering_panel(self._col1_layout, (existing.get("engineering_data") if existing else None) or {})
        self._col1_layout.addStretch(1)

        # Shared Meta Panel (Tags, Suggested Tags, Pin, Attached Images) — moves to Column 2 for Compound Notes
        self._meta_panel = QWidget()
        meta_lay = QVBoxLayout(self._meta_panel)
        meta_lay.setContentsMargins(0, 0, 0, 0)
        meta_lay.setSpacing(7)

        lbl_tags = QLabel(i18n.t("lbl_tags"))
        lbl_tags.setObjectName("FieldLabel")
        meta_lay.addWidget(lbl_tags)
        tags_row = QHBoxLayout()
        tags_row.setContentsMargins(0, 0, 0, 0)
        tags_row.setSpacing(4)
        self.tags_ed = QLineEdit(str(existing.get("tags") or "") if existing else "")
        self.tags_ed.setPlaceholderText(i18n.t("ph_tags"))
        tags_row.addWidget(self.tags_ed, 1)
        btn_copy_tags = QPushButton("📋")
        btn_copy_tags.setObjectName("IconBtn")
        btn_copy_tags.setFixedSize(30, 30)
        btn_copy_tags.setCursor(Qt.PointingHandCursor)
        btn_copy_tags.setToolTip(i18n.t("tip_copy_field"))
        btn_copy_tags.clicked.connect(lambda: copy_to_clipboard(self.tags_ed.text(), btn_copy_tags))
        tags_row.addWidget(btn_copy_tags)
        meta_lay.addLayout(tags_row)

        # Suggested common tags + shuffle button (200 localized tags per language)
        sug_hdr = QHBoxLayout()
        sug_hdr.setContentsMargins(0, 2, 0, 0)
        sug_hdr.setSpacing(6)
        lbl_sug = QLabel(i18n.t("lbl_suggested_tags"))
        lbl_sug.setObjectName("FieldLabel")
        sug_hdr.addWidget(lbl_sug, 1)
        self.btn_shuffle_tags = QPushButton(i18n.t("btn_shuffle_tags"))
        self.btn_shuffle_tags.setObjectName("SecondaryBtn")
        self.btn_shuffle_tags.setAutoDefault(False)
        self.btn_shuffle_tags.setFixedHeight(28)
        self.btn_shuffle_tags.setCursor(Qt.PointingHandCursor)
        self.btn_shuffle_tags.setToolTip(i18n.t("tip_shuffle_tags"))
        self.btn_shuffle_tags.clicked.connect(self._refresh_tag_suggestions)
        sug_hdr.addWidget(self.btn_shuffle_tags)
        meta_lay.addLayout(sug_hdr)

        self._tag_deck = SuggestedTagDeck(i18n.lang)
        self._current_suggested_tags: list[str] = []
        self._tag_suggestion_btns: dict[str, QPushButton] = {}
        self._tag_suggestions_host = QWidget()
        self._tag_suggestions_flow = FlowLayout(self._tag_suggestions_host, margin=0, h_spacing=6, v_spacing=6)
        meta_lay.addWidget(self._tag_suggestions_host)

        self.tags_ed.textChanged.connect(self._sync_tag_suggestion_chips)

        self.chk_pinned = QCheckBox(i18n.t("chk_pinned"))
        self.chk_pinned.setChecked(bool(existing.get("is_pinned", False)) if existing else False)
        meta_lay.addWidget(self.chk_pinned)

        # Attached Images (max 2)
        img_hdr = QHBoxLayout()
        lbl_img = QLabel(i18n.t("lbl_images"))
        lbl_img.setObjectName("FieldLabel")
        img_hdr.addWidget(lbl_img, 1)
        self.btn_add_img = QPushButton(i18n.t("btn_add_image"))
        self.btn_add_img.setObjectName("SecondaryBtn")
        self.btn_add_img.setCursor(Qt.PointingHandCursor)
        self.btn_add_img.clicked.connect(self._on_add_image)
        img_hdr.addWidget(self.btn_add_img)
        meta_lay.addLayout(img_hdr)

        self._img_list_lay = QVBoxLayout()
        self._img_list_lay.setSpacing(4)
        meta_lay.addLayout(self._img_list_lay)

        slay.addWidget(scroll, 1)

        # Bottom Save / Cancel Bar
        foot = QFrame()
        self._footer_widget = foot
        foot.setObjectName("DialogFooter")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(12, 8, 12, 8)
        fl.setSpacing(6)
        fl.addStretch(1)
        self.btn_cancel = QPushButton(i18n.t("btn_cancel"))
        self.btn_cancel.setObjectName("SecondaryBtn")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        fl.addWidget(self.btn_cancel)

        self.btn_save = QPushButton(i18n.t("btn_save"))
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save)
        fl.addWidget(self.btn_save)
        slay.addWidget(foot)

        root.addWidget(shell)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._on_save)
        self._kb_nav = install_form_keyboard_nav(
            self,
            containers=[self._header_widget, self._col1_widget, self._col2_widget, self._footer_widget],
            scroll_area=self._scroll,
        )
        self._refresh_tag_suggestions()
        self._refresh_images_list()
        self._on_note_type_changed()

    # ------------------------------------------------------------------
    # Specialized Panel Builders
    # ------------------------------------------------------------------
    def _build_contact_panel(self, body_lay: QVBoxLayout, existing_c: dict[str, Any]) -> None:
        i18n = self.i18n
        self.contact_panel = QFrame()
        self.contact_panel.setObjectName("EditorSectionPanel")
        cp = QVBoxLayout(self.contact_panel)
        cp.setContentsMargins(10, 8, 10, 8)
        cp.setSpacing(6)
        lbl = QLabel(f"📇 {i18n.t('lbl_contact_details')}")
        lbl.setObjectName("PanelTitle")
        cp.addWidget(lbl)

        self.c_name_ed, self.c_email_ed = self._labeled_line_pair(
            cp,
            (i18n.t("lbl_contact_name"), str(existing_c.get("full_name") or ""), ""),
            (i18n.t("lbl_contact_email"), str(existing_c.get("email") or ""), ""),
        )
        self.c_home_ed, self.c_work_ed = self._labeled_line_pair(
            cp,
            (i18n.t("lbl_contact_home"), str(existing_c.get("home_address") or ""), ""),
            (i18n.t("lbl_contact_work"), str(existing_c.get("work_address") or ""), ""),
        )

        lbl_cc = QLabel(i18n.t("lbl_contact_coords"))
        lbl_cc.setObjectName("FieldLabel")
        cp.addWidget(lbl_cc)
        cc_row = QHBoxLayout()
        cc_row.setSpacing(4)
        self.c_lat_ed = QLineEdit("" if existing_c.get("latitude") is None else str(existing_c["latitude"]))
        self.c_lat_ed.setFixedHeight(34)
        self.c_lat_ed.setPlaceholderText("Lat")
        self.c_lng_ed = QLineEdit("" if existing_c.get("longitude") is None else str(existing_c["longitude"]))
        self.c_lng_ed.setFixedHeight(34)
        self.c_lng_ed.setPlaceholderText("Lng")
        cc_row.addWidget(self.c_lat_ed, 1)
        cc_row.addWidget(self.c_lng_ed, 1)

        btn_c_sat = QPushButton("🛰️")
        btn_c_sat.setObjectName("IconBtn")
        btn_c_sat.setFixedSize(34, 34)
        btn_c_sat.setCursor(Qt.PointingHandCursor)
        btn_c_sat.setToolTip(i18n.t("btn_pick_satellite"))
        btn_c_sat.clicked.connect(self._on_pick_contact_satellite)
        cc_row.addWidget(btn_c_sat)

        btn_c_paste = QPushButton(i18n.t("btn_paste_coords_short"))
        btn_c_paste.setObjectName("SecondaryBtn")
        btn_c_paste.setFixedHeight(34)
        btn_c_paste.setCursor(Qt.PointingHandCursor)
        btn_c_paste.clicked.connect(self._on_paste_contact_coords)
        cc_row.addWidget(btn_c_paste)
        cp.addLayout(cc_row)

        # Phones
        ph_hdr = QHBoxLayout()
        lbl_ph = QLabel(i18n.t("lbl_contact_phones"))
        lbl_ph.setObjectName("FieldLabel")
        ph_hdr.addWidget(lbl_ph, 1)
        b_ph = QPushButton(i18n.t("btn_add_phone"))
        b_ph.setObjectName("SecondaryBtn")
        b_ph.setCursor(Qt.PointingHandCursor)
        b_ph.clicked.connect(lambda: self._add_phone_row("Mobile", ""))
        ph_hdr.addWidget(b_ph)
        cp.addLayout(ph_hdr)
        self._phone_rows: list[tuple[QWidget, QLineEdit, QLineEdit]] = []
        self._phone_host = QVBoxLayout()
        self._phone_host.setSpacing(4)
        cp.addLayout(self._phone_host)
        for ph in existing_c.get("phones") or []:
            self._add_phone_row(str(ph.get("label") or "Mobile"), str(ph.get("phone_number") or ""))

        # Websites
        ws_hdr = QHBoxLayout()
        lbl_ws = QLabel(i18n.t("lbl_contact_websites"))
        lbl_ws.setObjectName("FieldLabel")
        ws_hdr.addWidget(lbl_ws, 1)
        b_ws = QPushButton(i18n.t("btn_add_website"))
        b_ws.setObjectName("SecondaryBtn")
        b_ws.setCursor(Qt.PointingHandCursor)
        b_ws.clicked.connect(lambda: self._add_website_row("Website", ""))
        ws_hdr.addWidget(b_ws)
        cp.addLayout(ws_hdr)
        self._website_rows: list[tuple[QWidget, QLineEdit, QLineEdit]] = []
        self._website_host = QVBoxLayout()
        self._website_host.setSpacing(4)
        cp.addLayout(self._website_host)
        for ws in existing_c.get("websites") or []:
            self._add_website_row(str(ws.get("label") or "Website"), str(ws.get("url") or ""))

        body_lay.addWidget(self.contact_panel)

    def _build_location_panel(self, body_lay: QVBoxLayout, existing_l: dict[str, Any]) -> None:
        i18n = self.i18n
        self.location_panel = QFrame()
        self.location_panel.setObjectName("EditorSectionPanel")
        lp = QVBoxLayout(self.location_panel)
        lp.setContentsMargins(10, 8, 10, 8)
        lp.setSpacing(6)
        lbl = QLabel(f"🗺️ {i18n.t('lbl_location_details')}")
        lbl.setObjectName("PanelTitle")
        lp.addWidget(lbl)

        gs_row = QHBoxLayout()
        gs_row.setContentsMargins(0, 0, 0, 0)
        gs_row.setSpacing(8)
        g_col = QVBoxLayout()
        g_col.setContentsMargins(0, 0, 0, 0)
        g_col.setSpacing(4)
        lbl_g = QLabel(i18n.t("lbl_geometry_type"))
        lbl_g.setObjectName("FieldLabel")
        g_col.addWidget(lbl_g)
        self.geom_combo = QComboBox()
        self.geom_combo.setFixedHeight(34)
        self.geom_combo.addItem(i18n.t("geom_point"), "point")
        self.geom_combo.addItem(i18n.t("geom_path"), "path")
        self.geom_combo.addItem(i18n.t("geom_rectangle"), "rectangle")
        self.geom_combo.addItem(i18n.t("geom_polygon"), "polygon")
        gi = self.geom_combo.findData(str(existing_l.get("geometry_type") or "point"))
        self.geom_combo.setCurrentIndex(max(0, gi))
        g_col.addWidget(self.geom_combo)
        gs_row.addLayout(g_col, 1)

        sl_col = QVBoxLayout()
        sl_col.setContentsMargins(0, 0, 0, 0)
        sl_col.setSpacing(4)
        lbl_sl = QLabel(i18n.t("lbl_loc_slot"))
        lbl_sl.setObjectName("FieldLabel")
        sl_col.addWidget(lbl_sl)
        self.loc_slot_combo = QComboBox()
        self.loc_slot_combo.setFixedHeight(34)
        self.loc_slot_combo.addItem(i18n.t("slot_none"), "none")
        self.loc_slot_combo.addItem(i18n.t("slot_home"), "home")
        self.loc_slot_combo.addItem(i18n.t("slot_work"), "work")
        self.loc_slot_combo.addItem(i18n.t("slot_custom"), "custom")
        sli = self.loc_slot_combo.findData(str(existing_l.get("address_slot") or "none"))
        self.loc_slot_combo.setCurrentIndex(max(0, sli))
        sl_col.addWidget(self.loc_slot_combo)
        gs_row.addLayout(sl_col, 1)
        lp.addLayout(gs_row)

        self.loc_addr_ed = self._labeled_line(lp, i18n.t("lbl_loc_address"), str(existing_l.get("address_text") or ""))

        lbl_lc = QLabel(i18n.t("lbl_loc_contact"))
        lbl_lc.setObjectName("FieldLabel")
        lp.addWidget(lbl_lc)
        self.loc_contact_combo = QComboBox()
        self.loc_contact_combo.setFixedHeight(34)
        self.loc_contact_combo.addItem(i18n.t("opt_no_contact"), None)
        for c in self._contacts:
            self.loc_contact_combo.addItem(f"📇 #{c['id']} — {str(c.get('plain_body') or '')[:38]}", int(c["id"]))
        if existing_l.get("contact_note_id") is not None:
            ci = self.loc_contact_combo.findData(int(existing_l["contact_note_id"]))
            if ci >= 0:
                self.loc_contact_combo.setCurrentIndex(ci)
        lp.addWidget(self.loc_contact_combo)

        map_btns = QHBoxLayout()
        map_btns.setSpacing(4)
        b_sat = QPushButton(i18n.t("btn_pick_satellite"))
        b_sat.setFixedHeight(34)
        b_sat.setCursor(Qt.PointingHandCursor)
        b_sat.clicked.connect(self._on_pick_location_satellite)
        map_btns.addWidget(b_sat, 1)

        b_pst = QPushButton(i18n.t("btn_paste_coords"))
        b_pst.setObjectName("SecondaryBtn")
        b_pst.setFixedHeight(34)
        b_pst.setCursor(Qt.PointingHandCursor)
        b_pst.clicked.connect(self._on_paste_location_coords)
        map_btns.addWidget(b_pst)
        lp.addLayout(map_btns)

        pts_hdr = QHBoxLayout()
        lbl_pts = QLabel(i18n.t("lbl_loc_points"))
        lbl_pts.setWordWrap(True)
        lbl_pts.setObjectName("FieldLabel")
        pts_hdr.addWidget(lbl_pts, 1)
        b_pt = QPushButton(i18n.t("btn_add_point"))
        b_pt.setObjectName("SecondaryBtn")
        b_pt.setCursor(Qt.PointingHandCursor)
        b_pt.clicked.connect(lambda: self._add_point_row("", "", ""))
        pts_hdr.addWidget(b_pt)
        lp.addLayout(pts_hdr)

        self._point_rows: list[tuple[QWidget, QLineEdit, QLineEdit, QLineEdit]] = []
        self._point_host = QVBoxLayout()
        self._point_host.setSpacing(4)
        lp.addLayout(self._point_host)
        for pt in existing_l.get("points") or []:
            self._add_point_row(str(pt.get("latitude", "")), str(pt.get("longitude", "")), str(pt.get("label") or ""))

        body_lay.addWidget(self.location_panel)

    def _build_bookmark_panel(self, body_lay: QVBoxLayout, existing_bm: dict[str, Any]) -> None:
        i18n = self.i18n
        self.bookmark_panel = QFrame()
        self.bookmark_panel.setObjectName("EditorSectionPanel")
        bp = QVBoxLayout(self.bookmark_panel)
        bp.setContentsMargins(10, 8, 10, 8)
        bp.setSpacing(6)
        lbl = QLabel(f"🔗 {i18n.t('lbl_bookmark_details')}")
        lbl.setObjectName("PanelTitle")
        bp.addWidget(lbl)

        lbl_url = QLabel(i18n.t("lbl_bookmark_url"))
        lbl_url.setObjectName("FieldLabel")
        bp.addWidget(lbl_url)
        url_row = QHBoxLayout()
        url_row.setSpacing(4)
        self.bm_url_ed = QLineEdit(str(existing_bm.get("url") or ""))
        self.bm_url_ed.setFixedHeight(34)
        self.bm_url_ed.setLayoutDirection(Qt.LeftToRight)
        self.bm_url_ed.setPlaceholderText(i18n.t("ph_bookmark_url"))
        url_row.addWidget(self.bm_url_ed, 1)
        b_pu = QPushButton(i18n.t("btn_paste_url"))
        b_pu.setObjectName("SecondaryBtn")
        b_pu.setFixedHeight(34)
        b_pu.setCursor(Qt.PointingHandCursor)
        b_pu.clicked.connect(self._on_paste_bookmark_url)
        url_row.addWidget(b_pu)
        bp.addLayout(url_row)

        self.bm_site_ed = self._labeled_line(bp, i18n.t("lbl_bookmark_site_name"), str(existing_bm.get("site_name") or ""), i18n.t("ph_bookmark_site_name"))
        self.bm_summary_ed = self._labeled_line(bp, i18n.t("lbl_bookmark_summary"), str(existing_bm.get("notes_summary") or ""), i18n.t("ph_bookmark_summary"))
        body_lay.addWidget(self.bookmark_panel)

    def _build_citation_panel(self, body_lay: QVBoxLayout, existing_cit: dict[str, Any]) -> None:
        i18n = self.i18n
        self.citation_panel = QFrame()
        self.citation_panel.setObjectName("EditorSectionPanel")
        citp = QVBoxLayout(self.citation_panel)
        citp.setContentsMargins(10, 8, 10, 8)
        citp.setSpacing(6)
        lbl = QLabel(f"❝ {i18n.t('lbl_citation_details')}")
        lbl.setObjectName("PanelTitle")
        citp.addWidget(lbl)

        lbl_q = QLabel(i18n.t("lbl_quote_text"))
        lbl_q.setObjectName("FieldLabel")
        citp.addWidget(lbl_q)
        self.cit_quote_ed = QTextEdit()
        self.cit_quote_ed.setPlaceholderText(i18n.t("ph_quote_text"))
        self.cit_quote_ed.setAcceptRichText(False)
        self.cit_quote_ed.setTabChangesFocus(True)
        self.cit_quote_ed.setFixedHeight(68)
        if existing_cit.get("quote_text"):
            self.cit_quote_ed.setPlainText(str(existing_cit["quote_text"]))
        _apply_text_direction(self.cit_quote_ed, i18n.is_rtl)
        citp.addWidget(self.cit_quote_ed)

        sr_row = QHBoxLayout()
        sr_row.setContentsMargins(0, 0, 0, 0)
        sr_row.setSpacing(8)
        sk_col = QVBoxLayout()
        sk_col.setContentsMargins(0, 0, 0, 0)
        sk_col.setSpacing(4)
        lbl_sk = QLabel(i18n.t("lbl_source_kind"))
        lbl_sk.setObjectName("FieldLabel")
        sk_col.addWidget(lbl_sk)
        self.cit_kind_combo = QComboBox()
        self.cit_kind_combo.setFixedHeight(34)
        self.cit_kind_combo.addItem(i18n.t("src_kind_printed"), "printed")
        self.cit_kind_combo.addItem(i18n.t("src_kind_electronic"), "electronic")
        self.cit_kind_combo.addItem(i18n.t("src_kind_website"), "website")
        ski = self.cit_kind_combo.findData(str(existing_cit.get("source_kind") or "printed"))
        self.cit_kind_combo.setCurrentIndex(max(0, ski))
        sk_col.addWidget(self.cit_kind_combo)
        sr_row.addLayout(sk_col, 1)

        rn_col = QVBoxLayout()
        rn_col.setContentsMargins(0, 0, 0, 0)
        rn_col.setSpacing(4)
        self.cit_ref_name_ed = self._labeled_line(rn_col, i18n.t("lbl_ref_name"), str(existing_cit.get("reference_name") or ""), i18n.t("ph_ref_name"))
        sr_row.addLayout(rn_col, 2)
        citp.addLayout(sr_row)

        ayp_row = QHBoxLayout()
        ayp_row.setContentsMargins(0, 0, 0, 0)
        ayp_row.setSpacing(8)
        au_col = QVBoxLayout()
        au_col.setContentsMargins(0, 0, 0, 0)
        au_col.setSpacing(4)
        self.cit_author_ed = self._labeled_line(au_col, i18n.t("lbl_ref_author"), str(existing_cit.get("author") or ""), i18n.t("ph_ref_author"))
        ayp_row.addLayout(au_col, 2)
        yr_col = QVBoxLayout()
        yr_col.setContentsMargins(0, 0, 0, 0)
        yr_col.setSpacing(4)
        self.cit_year_ed = self._labeled_line(yr_col, i18n.t("lbl_ref_year"), str(existing_cit.get("publication_year") or ""), i18n.t("ph_ref_year"))
        ayp_row.addLayout(yr_col, 1)
        pg_col = QVBoxLayout()
        pg_col.setContentsMargins(0, 0, 0, 0)
        pg_col.setSpacing(4)
        self.cit_page_ed = self._labeled_line(pg_col, i18n.t("lbl_ref_page"), str(existing_cit.get("page_or_location") or ""), i18n.t("ph_ref_page"))
        ayp_row.addLayout(pg_col, 1)
        citp.addLayout(ayp_row)

        lbl_cu = QLabel(i18n.t("lbl_ref_url"))
        lbl_cu.setObjectName("FieldLabel")
        citp.addWidget(lbl_cu)
        cu_row = QHBoxLayout()
        cu_row.setSpacing(4)
        self.cit_url_ed = QLineEdit(str(existing_cit.get("source_url") or ""))
        self.cit_url_ed.setFixedHeight(34)
        self.cit_url_ed.setLayoutDirection(Qt.LeftToRight)
        self.cit_url_ed.setPlaceholderText(i18n.t("ph_ref_url"))
        cu_row.addWidget(self.cit_url_ed, 1)
        b_cu = QPushButton(i18n.t("btn_paste_url"))
        b_cu.setObjectName("SecondaryBtn")
        b_cu.setFixedHeight(34)
        b_cu.setCursor(Qt.PointingHandCursor)
        b_cu.clicked.connect(self._on_paste_citation_url)
        cu_row.addWidget(b_cu)
        citp.addLayout(cu_row)

        cd_hdr = QHBoxLayout()
        lbl_cd = QLabel(i18n.t("lbl_custom_details"))
        lbl_cd.setWordWrap(True)
        lbl_cd.setObjectName("FieldLabel")
        cd_hdr.addWidget(lbl_cd, 1)
        b_cd = QPushButton(i18n.t("btn_add_custom_detail"))
        b_cd.setObjectName("SecondaryBtn")
        b_cd.setCursor(Qt.PointingHandCursor)
        b_cd.clicked.connect(lambda: self._add_custom_detail_row("", ""))
        cd_hdr.addWidget(b_cd)
        citp.addLayout(cd_hdr)
        self._custom_detail_rows: list[tuple[QWidget, QLineEdit, QLineEdit]] = []
        self._custom_detail_host = QVBoxLayout()
        self._custom_detail_host.setSpacing(4)
        citp.addLayout(self._custom_detail_host)
        for cd in existing_cit.get("custom_details") or []:
            self._add_custom_detail_row(str(cd.get("field_name") or ""), str(cd.get("field_value") or ""))
        body_lay.addWidget(self.citation_panel)

    def _build_procedure_panel(self, body_lay: QVBoxLayout, existing_proc: dict[str, Any]) -> None:
        i18n = self.i18n
        self.procedure_panel = QFrame()
        self.procedure_panel.setObjectName("EditorSectionPanel")
        pp = QVBoxLayout(self.procedure_panel)
        pp.setContentsMargins(10, 8, 10, 8)
        pp.setSpacing(7)
        lbl = QLabel(f"🧪 {i18n.t('lbl_procedure_details')}")
        lbl.setObjectName("PanelTitle")
        pp.addWidget(lbl)

        dom_row = QHBoxLayout()
        dom_row.setSpacing(6)
        lbl_dom = QLabel(i18n.t("lbl_proc_domain"))
        lbl_dom.setObjectName("FieldLabel")
        dom_row.addWidget(lbl_dom)
        self.proc_domain_combo = QComboBox()
        self.proc_domain_combo.setFixedHeight(34)
        self.proc_domain_combo.addItem(i18n.t("proc_domain_general"), "general")
        self.proc_domain_combo.addItem(i18n.t("proc_domain_cooking"), "cooking")
        self.proc_domain_combo.addItem(i18n.t("proc_domain_fertilization"), "fertilization")
        self.proc_domain_combo.addItem(i18n.t("proc_domain_pest_control"), "pest_control")
        di = self.proc_domain_combo.findData(str(existing_proc.get("domain") or "general"))
        self.proc_domain_combo.setCurrentIndex(max(0, di))
        dom_row.addWidget(self.proc_domain_combo, 1)
        pp.addLayout(dom_row)

        ing_hdr = QHBoxLayout()
        ing_hdr.setSpacing(6)
        li = QLabel(i18n.t("lbl_ingredients"))
        li.setWordWrap(True)
        li.setObjectName("FieldLabel")
        ing_hdr.addWidget(li, 1)
        b_ing = QPushButton(i18n.t("btn_add_ingredient"))
        b_ing.setObjectName("SecondaryBtn")
        b_ing.setFixedHeight(34)
        b_ing.setCursor(Qt.PointingHandCursor)
        b_ing.clicked.connect(lambda: self._add_ingredient_row("", "", "", 1, ""))
        ing_hdr.addWidget(b_ing)
        pp.addLayout(ing_hdr)
        self._ingredient_rows: list[tuple[QWidget, QLineEdit, QLineEdit, QLineEdit, QComboBox, QLineEdit]] = []
        self._ingredient_host = QVBoxLayout()
        self._ingredient_host.setSpacing(5)
        pp.addLayout(self._ingredient_host)
        for ing in existing_proc.get("ingredients") or []:
            self._add_ingredient_row(
                str(ing.get("name") or ""), str(ing.get("quantity") or ""),
                str(ing.get("unit") or ""), int(ing.get("split_parts") or 1), str(ing.get("notes") or ""),
            )

        stp_hdr = QHBoxLayout()
        stp_hdr.setSpacing(6)
        ls = QLabel(i18n.t("lbl_steps"))
        ls.setWordWrap(True)
        ls.setObjectName("FieldLabel")
        stp_hdr.addWidget(ls, 1)
        b_stp = QPushButton(i18n.t("btn_add_step"))
        b_stp.setObjectName("SecondaryBtn")
        b_stp.setFixedHeight(34)
        b_stp.setCursor(Qt.PointingHandCursor)
        b_stp.clicked.connect(lambda: self._add_step_row("", "", "minutes"))
        stp_hdr.addWidget(b_stp)
        pp.addLayout(stp_hdr)
        self._step_rows: list[tuple[QWidget, QLineEdit, QLineEdit, QComboBox]] = []
        self._step_host = QVBoxLayout()
        self._step_host.setSpacing(5)
        pp.addLayout(self._step_host)
        for st in existing_proc.get("steps") or []:
            self._add_step_row(str(st.get("instruction") or ""), str(st.get("duration_value") or ""), str(st.get("duration_unit") or "minutes"))
        body_lay.addWidget(self.procedure_panel)

    def _build_appointment_panel(self, body_lay: QVBoxLayout, existing_appt: dict[str, Any]) -> None:
        i18n = self.i18n
        self.appointment_panel = QFrame()
        self.appointment_panel.setObjectName("EditorSectionPanel")
        ap = QVBoxLayout(self.appointment_panel)
        ap.setContentsMargins(10, 8, 10, 8)
        ap.setSpacing(6)
        lbl = QLabel(f"📅 {i18n.t('lbl_appointment_details')}")
        lbl.setObjectName("PanelTitle")
        ap.addWidget(lbl)

        lbl_ln = QLabel(i18n.t("lbl_appt_linked_note"))
        lbl_ln.setWordWrap(True)
        lbl_ln.setObjectName("FieldLabel")
        ap.addWidget(lbl_ln)
        self.appt_linked_note_combo = QComboBox()
        self.appt_linked_note_combo.setFixedHeight(34)
        self.appt_linked_note_combo.addItem(i18n.t("opt_no_linked_note"), None)
        ex_id = int(self.existing["id"]) if (self.existing and self.existing.get("id")) else 0
        for cand in self._linkable_notes:
            if ex_id and int(cand["id"]) == ex_id:
                continue
            self.appt_linked_note_combo.addItem(f"{cand.get('icon', '📝')} #{cand['id']} — {str(cand.get('plain_body') or '')[:40]}", int(cand["id"]))
        if existing_appt.get("linked_note_id") is not None:
            li = self.appt_linked_note_combo.findData(int(existing_appt["linked_note_id"]))
            if li >= 0:
                self.appt_linked_note_combo.setCurrentIndex(li)
        self.appt_linked_note_combo.currentIndexChanged.connect(self._on_appt_linked_note_changed)
        ap.addWidget(self.appt_linked_note_combo)

        now_utc = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        start_iso = str(existing_appt.get("start_at") or now_utc.isoformat())
        end_iso = str(existing_appt.get("end_at") or (now_utc + timedelta(hours=1)).isoformat())

        dt_row = QHBoxLayout()
        dt_row.setContentsMargins(0, 0, 0, 0)
        dt_row.setSpacing(8)
        s_col = QVBoxLayout()
        s_col.setContentsMargins(0, 0, 0, 0)
        s_col.setSpacing(4)
        lbl_as = QLabel(i18n.t("lbl_appt_start"))
        lbl_as.setObjectName("FieldLabel")
        s_col.addWidget(lbl_as)
        self.appt_start_ed = QDateTimeEdit()
        self.appt_start_ed.setFixedHeight(34)
        self.appt_start_ed.setCalendarPopup(True)
        self.appt_start_ed.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.appt_start_ed.setDateTime(QDateTime.fromString(start_iso[:16].replace("T", " "), "yyyy-MM-dd HH:mm"))
        s_col.addWidget(self.appt_start_ed)
        dt_row.addLayout(s_col, 1)

        e_col = QVBoxLayout()
        e_col.setContentsMargins(0, 0, 0, 0)
        e_col.setSpacing(4)
        lbl_ae = QLabel(i18n.t("lbl_appt_end"))
        lbl_ae.setObjectName("FieldLabel")
        e_col.addWidget(lbl_ae)
        self.appt_end_ed = QDateTimeEdit()
        self.appt_end_ed.setFixedHeight(34)
        self.appt_end_ed.setCalendarPopup(True)
        self.appt_end_ed.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.appt_end_ed.setDateTime(QDateTime.fromString(end_iso[:16].replace("T", " "), "yyyy-MM-dd HH:mm"))
        e_col.addWidget(self.appt_end_ed)
        dt_row.addLayout(e_col, 1)
        ap.addLayout(dt_row)

        self.appt_loc_ed = self._labeled_line(ap, i18n.t("lbl_appt_location"), str(existing_appt.get("location_text") or ""), i18n.t("ph_appt_location"))

        st_row = QHBoxLayout()
        st_row.setSpacing(8)
        self.chk_appt_all_day = QCheckBox(i18n.t("chk_appt_all_day"))
        self.chk_appt_all_day.setChecked(bool(existing_appt.get("is_all_day", False)))
        st_row.addWidget(self.chk_appt_all_day)
        lbl_st = QLabel(i18n.t("lbl_appt_status"))
        lbl_st.setObjectName("FieldLabel")
        st_row.addWidget(lbl_st)
        self.appt_status_combo = QComboBox()
        self.appt_status_combo.setFixedHeight(34)
        self.appt_status_combo.addItem(i18n.t("appt_status_scheduled"), "scheduled")
        self.appt_status_combo.addItem(i18n.t("appt_status_completed"), "completed")
        self.appt_status_combo.addItem(i18n.t("appt_status_cancelled"), "cancelled")
        ai = self.appt_status_combo.findData(str(existing_appt.get("status") or "scheduled"))
        self.appt_status_combo.setCurrentIndex(max(0, ai))
        st_row.addWidget(self.appt_status_combo, 1)
        ap.addLayout(st_row)
        body_lay.addWidget(self.appointment_panel)

    def _build_meter_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.meter_panel = QFrame(); self.meter_panel.setObjectName("EditorSectionPanel")
        ml = QVBoxLayout(self.meter_panel); ml.setContentsMargins(10, 8, 10, 8); ml.setSpacing(6)
        lbl = QLabel(f"⚡ {i18n.t('lbl_meter_details')}"); lbl.setObjectName("PanelTitle"); ml.addWidget(lbl)
        r1 = QHBoxLayout(); r1.setSpacing(6)
        self.m_type_cb = QComboBox(); self.m_type_cb.setFixedHeight(34)
        for mt in SUPPORTED_METER_TYPES:
            self.m_type_cb.addItem(mt.title(), mt)
        self.m_type_cb.setCurrentIndex(max(0, self.m_type_cb.findData(str(ex.get("meter_type") or "electricity"))))
        self.m_num_ed = QLineEdit(str(ex.get("meter_number") or "")); self.m_num_ed.setFixedHeight(34); self.m_num_ed.setPlaceholderText(i18n.t("lbl_meter_number"))
        r1.addWidget(self.m_type_cb, 1); r1.addWidget(self.m_num_ed, 1); ml.addLayout(r1)
        r2 = QHBoxLayout(); r2.setSpacing(6)
        self.m_unit_ed = QLineEdit(str(ex.get("unit") or "kWh")); self.m_unit_ed.setFixedHeight(34); self.m_unit_ed.setPlaceholderText(i18n.t("lbl_meter_unit"))
        self.m_price_ed = QLineEdit(str(ex.get("unit_price") or "")); self.m_price_ed.setFixedHeight(34); self.m_price_ed.setPlaceholderText(i18n.t("lbl_meter_unit_price"))
        self.m_cur_cb = QComboBox(); self.m_cur_cb.setFixedHeight(34)
        for cur in self._currencies:
            self.m_cur_cb.addItem(cur, cur)
        self.m_cur_cb.setCurrentIndex(max(0, self.m_cur_cb.findData(str(ex.get("currency") or "EGP"))))
        r2.addWidget(self.m_unit_ed, 1); r2.addWidget(self.m_price_ed, 1); r2.addWidget(self.m_cur_cb); ml.addLayout(r2)
        rh = QHBoxLayout()
        lr = QLabel(i18n.t("lbl_meter_readings")); lr.setObjectName("FieldLabel"); rh.addWidget(lr, 1)
        b_add = QPushButton(i18n.t("btn_add_reading")); b_add.setObjectName("SecondaryBtn")
        b_add.clicked.connect(lambda: self._add_meter_reading_row(datetime.now(timezone.utc).strftime("%Y-%m-%d"), "", ""))
        rh.addWidget(b_add); ml.addLayout(rh)
        self._meter_rows = []; self._meter_host = QVBoxLayout(); self._meter_host.setSpacing(4); ml.addLayout(self._meter_host)
        for rd in ex.get("readings") or []:
            self._add_meter_reading_row(str(rd.get("reading_date") or ""), _num_str(rd.get("value")), str(rd.get("note") or ""))
        body_lay.addWidget(self.meter_panel)

    def _add_meter_reading_row(self, dt: str, val: str, note: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        d_ed = QLineEdit(dt); d_ed.setFixedSize(108, 34); d_ed.setPlaceholderText("YYYY-MM-DD")
        v_ed = QLineEdit(val); v_ed.setFixedSize(96, 34); v_ed.setPlaceholderText("0.0")
        n_ed = QLineEdit(note); n_ed.setFixedHeight(34); n_ed.setPlaceholderText("Note")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(d_ed); hl.addWidget(v_ed); hl.addWidget(n_ed, 1); hl.addWidget(b_del)
        entry = (w, d_ed, v_ed, n_ed); self._meter_rows.append(entry); self._meter_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._meter_rows, entry, w))
        self._refresh_keyboard_nav()

    def _build_product_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.product_panel = QFrame(); self.product_panel.setObjectName("EditorSectionPanel")
        pl = QVBoxLayout(self.product_panel); pl.setContentsMargins(10, 8, 10, 8); pl.setSpacing(6)
        lbl = QLabel(f"🏷️ {i18n.t('lbl_product_details')}"); lbl.setObjectName("PanelTitle"); pl.addWidget(lbl)
        r1 = QHBoxLayout(); r1.setSpacing(6)
        self.p_cat_ed = QLineEdit(str(ex.get("category") or "")); self.p_cat_ed.setFixedHeight(34); self.p_cat_ed.setPlaceholderText(i18n.t("lbl_prod_category"))
        self.p_brand_ed = QLineEdit(str(ex.get("brand") or "")); self.p_brand_ed.setFixedHeight(34); self.p_brand_ed.setPlaceholderText(i18n.t("lbl_prod_brand"))
        self.p_cur_cb = QComboBox(); self.p_cur_cb.setFixedHeight(34)
        for cur in self._currencies:
            self.p_cur_cb.addItem(cur, cur)
        self.p_cur_cb.setCurrentIndex(max(0, self.p_cur_cb.findData(str(ex.get("currency") or "EGP"))))
        r1.addWidget(self.p_cat_ed, 1); r1.addWidget(self.p_brand_ed, 1); r1.addWidget(self.p_cur_cb); pl.addLayout(r1)
        ph = QHBoxLayout(); lp = QLabel(i18n.t("lbl_prod_prices")); lp.setObjectName("FieldLabel"); ph.addWidget(lp, 1)
        b_ap = QPushButton(i18n.t("btn_add_price")); b_ap.setObjectName("SecondaryBtn")
        b_ap.clicked.connect(lambda: self._add_product_price_row("", "", str(self.p_cur_cb.currentData() or "EGP"), datetime.now(timezone.utc).strftime("%Y-%m-%d")))
        ph.addWidget(b_ap); pl.addLayout(ph)
        self._prod_price_rows = []; self._prod_price_host = QVBoxLayout(); self._prod_price_host.setSpacing(4); pl.addLayout(self._prod_price_host)
        for pr in ex.get("prices") or []:
            self._add_product_price_row(str(pr.get("store_name") or ""), _num_str(pr.get("price")), str(pr.get("currency") or "EGP"), str(pr.get("price_date") or ""), str(pr.get("note") or ""))
        sh = QHBoxLayout(); ls = QLabel(i18n.t("lbl_prod_specs")); ls.setObjectName("FieldLabel"); sh.addWidget(ls, 1)
        b_as = QPushButton(i18n.t("btn_add_spec")); b_as.setObjectName("SecondaryBtn"); b_as.clicked.connect(lambda: self._add_product_spec_row("", "", ""))
        sh.addWidget(b_as); pl.addLayout(sh)
        self._prod_spec_rows = []; self._prod_spec_host = QVBoxLayout(); self._prod_spec_host.setSpacing(4); pl.addLayout(self._prod_spec_host)
        for sp in ex.get("specs") or []:
            self._add_product_spec_row(str(sp.get("spec_name") or ""), str(sp.get("spec_value") or ""), str(sp.get("unit") or ""))
        body_lay.addWidget(self.product_panel)

    def _add_product_price_row(self, store: str, price: str, cur: str, dt: str, note: str = "") -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        st_ed = QLineEdit(store); st_ed.setFixedHeight(34); st_ed.setPlaceholderText("Store")
        pr_ed = QLineEdit(price); pr_ed.setFixedSize(84, 34); pr_ed.setPlaceholderText("0.00")
        c_cb = QComboBox(); c_cb.setFixedSize(94, 34)  # wide enough for "USD" + the drop-down arrow
        for c in self._currencies:
            c_cb.addItem(c, c)
        c_cb.setCurrentIndex(max(0, c_cb.findData(cur)))
        dt_ed = QLineEdit(dt); dt_ed.setFixedSize(98, 34); dt_ed.setPlaceholderText("YYYY-MM-DD")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(st_ed, 1); hl.addWidget(pr_ed); hl.addWidget(c_cb); hl.addWidget(dt_ed); hl.addWidget(b_del)
        entry = (w, st_ed, pr_ed, c_cb, dt_ed, note); self._prod_price_rows.append(entry); self._prod_price_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._prod_price_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_product_spec_row(self, name: str, val: str, unit: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        n_ed = QLineEdit(name); n_ed.setFixedHeight(34); n_ed.setPlaceholderText("Spec")
        v_ed = QLineEdit(val); v_ed.setFixedHeight(34); v_ed.setPlaceholderText("Value")
        u_ed = QLineEdit(unit); u_ed.setFixedSize(72, 34); u_ed.setPlaceholderText("Unit")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(n_ed, 1); hl.addWidget(v_ed, 1); hl.addWidget(u_ed); hl.addWidget(b_del)
        entry = (w, n_ed, v_ed, u_ed); self._prod_spec_rows.append(entry); self._prod_spec_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._prod_spec_rows, entry, w))
        self._refresh_keyboard_nav()

    def _build_comparison_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.comparison_panel = QFrame(); self.comparison_panel.setObjectName("EditorSectionPanel")
        cl = QVBoxLayout(self.comparison_panel); cl.setContentsMargins(10, 8, 10, 8); cl.setSpacing(6)
        lbl = QLabel(f"⚖️ {i18n.t('lbl_comp_details')}"); lbl.setObjectName("PanelTitle"); cl.addWidget(lbl)
        cr = QHBoxLayout(); lc = QLabel(i18n.t("lbl_display_currency")); lc.setObjectName("FieldLabel"); cr.addWidget(lc)
        self.comp_cur_cb = QComboBox(); self.comp_cur_cb.setFixedHeight(34)
        for cur in self._currencies:
            self.comp_cur_cb.addItem(cur, cur)
        self.comp_cur_cb.setCurrentIndex(max(0, self.comp_cur_cb.findData(str(ex.get("display_currency") or "USD"))))
        cr.addWidget(self.comp_cur_cb); cr.addStretch(1); cl.addLayout(cr)
        ih = QHBoxLayout(); li = QLabel(i18n.t("lbl_comp_items")); li.setObjectName("FieldLabel"); ih.addWidget(li, 1)
        b_ai = QPushButton(i18n.t("btn_add_comp_item")); b_ai.setObjectName("SecondaryBtn"); b_ai.clicked.connect(lambda: self._add_comp_item_row("", "", "USD", "0", False))
        ih.addWidget(b_ai); cl.addLayout(ih)
        self._comp_item_rows = []; self._comp_item_host = QVBoxLayout(); self._comp_item_host.setSpacing(4); cl.addLayout(self._comp_item_host)
        for it in (ex.get("items") or [{"name": "", "price": "", "currency": "USD"}, {"name": "", "price": "", "currency": "USD"}]):
            self._add_comp_item_row(str(it.get("name") or ""), _num_str(it.get("price")), str(it.get("currency") or "USD"), _num_str(it.get("rating") if it.get("rating") is not None else "0"), bool(it.get("is_recommended", False)), it.get("product_note_id"))
        rh = QHBoxLayout(); lr = QLabel(i18n.t("lbl_comp_rows")); lr.setWordWrap(True); lr.setObjectName("FieldLabel"); rh.addWidget(lr, 1)
        b_ar = QPushButton(i18n.t("btn_add_comp_row")); b_ar.setObjectName("SecondaryBtn"); b_ar.clicked.connect(lambda: self._add_comp_crit_row("", ""))
        rh.addWidget(b_ar); cl.addLayout(rh)
        self._comp_crit_rows = []; self._comp_crit_host = QVBoxLayout(); self._comp_crit_host.setSpacing(4); cl.addLayout(self._comp_crit_host)
        for rw in ex.get("rows") or []:
            self._add_comp_crit_row(str(rw.get("criterion") or ""), " | ".join(str(v) for v in (rw.get("values") or [])))
        body_lay.addWidget(self.comparison_panel)

    def _add_comp_item_row(self, name: str, price: str, cur: str, rating: str, rec: bool, product_note_id: int | None = None) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        n_ed = QLineEdit(name); n_ed.setFixedHeight(34); n_ed.setPlaceholderText("Product")
        p_ed = QLineEdit(price); p_ed.setFixedSize(78, 34); p_ed.setPlaceholderText("Price")
        c_cb = QComboBox(); c_cb.setFixedSize(94, 34)  # wide enough for "USD" + the drop-down arrow
        for c in self._currencies:
            c_cb.addItem(c, c)
        c_cb.setCurrentIndex(max(0, c_cb.findData(cur)))
        r_ed = QLineEdit(rating); r_ed.setFixedSize(46, 34); r_ed.setPlaceholderText("★")
        chk = QCheckBox("⭐"); chk.setChecked(rec)
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(n_ed, 1); hl.addWidget(p_ed); hl.addWidget(c_cb); hl.addWidget(r_ed); hl.addWidget(chk); hl.addWidget(b_del)
        entry = (w, n_ed, p_ed, c_cb, r_ed, chk, product_note_id); self._comp_item_rows.append(entry); self._comp_item_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._comp_item_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_comp_crit_row(self, crit: str, vals_pipe: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        c_ed = QLineEdit(crit); c_ed.setFixedHeight(34); c_ed.setPlaceholderText("Criterion")
        v_ed = QLineEdit(vals_pipe); v_ed.setFixedHeight(34); v_ed.setPlaceholderText("Val 1 | Val 2")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(c_ed, 1); hl.addWidget(v_ed, 2); hl.addWidget(b_del)
        entry = (w, c_ed, v_ed); self._comp_crit_rows.append(entry); self._comp_crit_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._comp_crit_rows, entry, w))
        self._refresh_keyboard_nav()

    def _build_environment_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.environment_panel = QFrame(); self.environment_panel.setObjectName("EditorSectionPanel")
        el = QVBoxLayout(self.environment_panel); el.setContentsMargins(10, 8, 10, 8); el.setSpacing(6)
        lbl = QLabel(f"🌦️ {i18n.t('lbl_env_details')}"); lbl.setObjectName("PanelTitle"); el.addWidget(lbl)
        r1 = QHBoxLayout()
        self.env_kind_cb = QComboBox(); self.env_kind_cb.setFixedHeight(34)
        for k in SUPPORTED_ENV_KINDS:
            self.env_kind_cb.addItem(i18n.t(f"env_kind_{k}"), k)
        self.env_kind_cb.setCurrentIndex(max(0, self.env_kind_cb.findData(str(ex.get("env_kind") or "combined"))))
        self.env_date_ed = QLineEdit(str(ex.get("measured_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))); self.env_date_ed.setFixedHeight(34)
        r1.addWidget(self.env_kind_cb, 1); r1.addWidget(self.env_date_ed, 1); el.addLayout(r1)
        self.env_station_ed = self._labeled_line(el, i18n.t("lbl_env_station"), str(ex.get("station_or_lab") or ""))
        loc_row = QHBoxLayout()
        self.env_loc_cb = QComboBox(); self.env_loc_cb.setFixedHeight(34); self.env_loc_cb.addItem("—", None)
        for ln in self._linkable_notes:
            if ln.get("note_type") == "location":
                self.env_loc_cb.addItem(f"🗺️ #{ln['id']} — {str(ln.get('plain_body') or '')[:36]}", int(ln["id"]))
        if ex.get("location_note_id"):
            idx = self.env_loc_cb.findData(int(ex["location_note_id"]))
            if idx >= 0:
                self.env_loc_cb.setCurrentIndex(idx)
        loc_row.addWidget(self.env_loc_cb, 1)
        self.btn_fetch_weather = QPushButton(i18n.t("btn_fetch_weather")); self.btn_fetch_weather.setObjectName("SecondaryBtn"); self.btn_fetch_weather.setFixedHeight(34); self.btn_fetch_weather.clicked.connect(self._on_fetch_weather)
        loc_row.addWidget(self.btn_fetch_weather); el.addLayout(loc_row)
        w = ex.get("weather") or {}; w_row = QHBoxLayout()
        self.w_tmax, self.w_tmin, self.w_hum, self.w_wind, self.w_rain = QLineEdit(_num_str(w.get("temp_max"))), QLineEdit(_num_str(w.get("temp_min"))), QLineEdit(_num_str(w.get("humidity_pct"))), QLineEdit(_num_str(w.get("wind_kmh"))), QLineEdit(_num_str(w.get("rain_mm")))
        for x, ph in ((self.w_tmax, "Tmax °C"), (self.w_tmin, "Tmin °C"), (self.w_hum, "Hum %"), (self.w_wind, "Wind km/h"), (self.w_rain, "Rain mm")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); w_row.addWidget(x)
        el.addLayout(w_row)
        wa = ex.get("water") or {}; wa_row = QHBoxLayout()
        self.wa_src, self.wa_ph, self.wa_ec, self.wa_tds, self.wa_sar = QLineEdit(str(wa.get("source") or "")), QLineEdit(_num_str(wa.get("ph"))), QLineEdit(_num_str(wa.get("ec"))), QLineEdit(_num_str(wa.get("tds"))), QLineEdit(_num_str(wa.get("sar")))
        for x, ph in ((self.wa_src, "Water Source"), (self.wa_ph, "pH"), (self.wa_ec, "EC dS/m"), (self.wa_tds, "TDS ppm"), (self.wa_sar, "SAR")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); wa_row.addWidget(x)
        el.addLayout(wa_row)
        so = ex.get("soil") or {}; so_row = QHBoxLayout()
        self.so_tex, self.so_ph, self.so_ec, self.so_om, self.so_npk = QLineEdit(str(so.get("texture") or "")), QLineEdit(_num_str(so.get("ph"))), QLineEdit(_num_str(so.get("ec"))), QLineEdit(_num_str(so.get("om_pct"))), QLineEdit(str(so.get("npk") or ""))
        for x, ph in ((self.so_tex, "Soil Texture"), (self.so_ph, "Soil pH"), (self.so_ec, "Soil EC"), (self.so_om, "OM %"), (self.so_npk, "N-P-K")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); so_row.addWidget(x)
        el.addLayout(so_row)
        ch = QHBoxLayout(); lc = QLabel(i18n.t("lbl_env_custom")); lc.setObjectName("FieldLabel"); ch.addWidget(lc, 1)
        b_cm = QPushButton(i18n.t("btn_add_metric")); b_cm.setObjectName("SecondaryBtn"); b_cm.clicked.connect(lambda: self._add_env_metric_row("", "", "", ""))
        ch.addWidget(b_cm); el.addLayout(ch)
        self._env_metric_rows = []; self._env_metric_host = QVBoxLayout(); self._env_metric_host.setSpacing(4); el.addLayout(self._env_metric_host)
        for m in ex.get("custom_metrics") or []:
            self._add_env_metric_row(str(m.get("name") or ""), _num_str(m.get("value")), str(m.get("unit") or ""), str(m.get("ref_limit") or ""))
        body_lay.addWidget(self.environment_panel)

    def _add_env_metric_row(self, name: str, val: str, unit: str, ref: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        n_ed = QLineEdit(name); n_ed.setFixedHeight(32); n_ed.setPlaceholderText("Element")
        v_ed = QLineEdit(val); v_ed.setFixedHeight(32); v_ed.setPlaceholderText("Value")
        u_ed = QLineEdit(unit); u_ed.setFixedSize(64, 32); u_ed.setPlaceholderText("Unit")
        r_ed = QLineEdit(ref); r_ed.setFixedSize(80, 32); r_ed.setPlaceholderText("Limit")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(n_ed, 1); hl.addWidget(v_ed, 1); hl.addWidget(u_ed); hl.addWidget(r_ed); hl.addWidget(b_del)
        entry = (w, n_ed, v_ed, u_ed, r_ed); self._env_metric_rows.append(entry); self._env_metric_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._env_metric_rows, entry, w))
        self._refresh_keyboard_nav()

    def done(self, result: int) -> None:
        self._closed = True
        super().done(result)

    def closeEvent(self, event) -> None:
        self._closed = True
        super().closeEvent(event)

    def _on_fetch_weather(self) -> None:
        lid, lat, lng = self.env_loc_cb.currentData(), 29.9602, 31.2569
        if lid:
            for ln in self._linkable_notes:
                if int(ln["id"]) == int(lid) and ln.get("location_data"):
                    m = ln["location_data"].get("metrics") or {}
                    if m.get("center_lat") is not None and m.get("center_lng") is not None:
                        lat, lng = float(m["center_lat"]), float(m["center_lng"])
                    break
        self.btn_fetch_weather.setEnabled(False)
        QThreadPool.globalInstance().start(_WeatherFetchTask(lat, lng, self._weather_bus))

    def _on_weather_fetch_done(self, ok: bool, payload: Any) -> None:
        if self._closed:
            return
        try:
            self.btn_fetch_weather.setEnabled(True)
            if ok and isinstance(payload, dict):
                for k, ed in (("temp_max", self.w_tmax), ("temp_min", self.w_tmin), ("humidity_pct", self.w_hum), ("wind_kmh", self.w_wind), ("rain_mm", self.w_rain)):
                    if payload.get(k) is not None:
                        ed.setText(str(payload[k]))
            else:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("weather_fetch_fail"))
        except RuntimeError:
            pass

    def _build_bio_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.bio_panel = QFrame(); self.bio_panel.setObjectName("EditorSectionPanel")
        bl = QVBoxLayout(self.bio_panel); bl.setContentsMargins(10, 8, 10, 8); bl.setSpacing(6)
        lbl = QLabel(f"🧬 {i18n.t('lbl_bio_details')}"); lbl.setObjectName("PanelTitle"); bl.addWidget(lbl)
        tr = QHBoxLayout()
        self.bio_tpl_cb = QComboBox(); self.bio_tpl_cb.setFixedHeight(34); self.bio_tpl_cb.addItem(f"— {i18n.t('lbl_bio_template')} —", None)
        for t in (self._service.list_bio_templates() if self._service else DEFAULT_BIO_TEMPLATES):
            self.bio_tpl_cb.addItem(t["name"], t)
        ex_tpl = str(ex.get("template_name") or "").strip()
        if ex_tpl:
            self.bio_tpl_cb.blockSignals(True)
            tidx = self.bio_tpl_cb.findText(ex_tpl)
            if tidx < 0:
                self.bio_tpl_cb.addItem(ex_tpl, None)
                tidx = self.bio_tpl_cb.count() - 1
            self.bio_tpl_cb.setCurrentIndex(tidx)
            self.bio_tpl_cb.blockSignals(False)
        self.bio_tpl_cb.currentIndexChanged.connect(self._on_apply_bio_template)
        tr.addWidget(self.bio_tpl_cb, 1)
        b_save_tpl = QPushButton(i18n.t("btn_save_bio_template")); b_save_tpl.setObjectName("SecondaryBtn"); b_save_tpl.setFixedHeight(34); b_save_tpl.clicked.connect(self._on_save_bio_template)
        tr.addWidget(b_save_tpl); bl.addLayout(tr)
        r1 = QHBoxLayout()
        self.b_code_ed = QLineEdit(str(ex.get("experiment_code") or "")); self.b_code_ed.setPlaceholderText(i18n.t("lbl_bio_exp_code")); self.b_code_ed.setFixedHeight(34)
        self.b_rep_ed = QLineEdit(str(ex.get("replicate") or "")); self.b_rep_ed.setPlaceholderText(i18n.t("lbl_bio_replicate")); self.b_rep_ed.setFixedHeight(34)
        r1.addWidget(self.b_code_ed, 1); r1.addWidget(self.b_rep_ed, 1); bl.addLayout(r1)
        r2 = QHBoxLayout()
        self.b_sp_ed = QLineEdit(str(ex.get("species") or "")); self.b_sp_ed.setPlaceholderText(i18n.t("lbl_bio_species")); self.b_sp_ed.setFixedHeight(34)
        self.b_stage_ed = QLineEdit(str(ex.get("stage") or "")); self.b_stage_ed.setPlaceholderText(i18n.t("lbl_bio_stage")); self.b_stage_ed.setFixedHeight(34)
        r2.addWidget(self.b_sp_ed, 1); r2.addWidget(self.b_stage_ed, 1); bl.addLayout(r2)
        mh = QHBoxLayout(); lm = QLabel(i18n.t("lbl_bio_measurements")); lm.setWordWrap(True); lm.setObjectName("FieldLabel"); mh.addWidget(lm, 1)
        b_am = QPushButton(i18n.t("btn_add_metric")); b_am.setObjectName("SecondaryBtn"); b_am.clicked.connect(lambda: self._add_bio_measurement_row("", "", "", "", ""))
        mh.addWidget(b_am); bl.addLayout(mh)
        self._bio_rows = []; self._bio_host = QVBoxLayout(); self._bio_host.setSpacing(4); bl.addLayout(self._bio_host)
        for m in ex.get("measurements") or []:
            raw_mv = m.get("value_text")
            if raw_mv in (None, ""):
                raw_mv = m.get("value")
            self._add_bio_measurement_row(str(m.get("name") or ""), _num_str(raw_mv), str(m.get("unit") or ""), str(m.get("category") or ""), str(m.get("note") or ""))
        body_lay.addWidget(self.bio_panel)

    def _add_bio_measurement_row(self, name: str, val: str, unit: str, cat: str, note: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        n_ed = QLineEdit(name); n_ed.setFixedHeight(32); n_ed.setPlaceholderText("Metric")
        v_ed = QLineEdit(val); v_ed.setFixedSize(72, 32); v_ed.setPlaceholderText("Val")
        u_ed = QLineEdit(unit); u_ed.setFixedSize(64, 32); u_ed.setPlaceholderText("Unit")
        c_ed = QLineEdit(cat); c_ed.setFixedSize(74, 32); c_ed.setPlaceholderText("Cat")
        nt_ed = QLineEdit(note); nt_ed.setFixedHeight(32); nt_ed.setPlaceholderText("Note")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(n_ed, 2); hl.addWidget(v_ed); hl.addWidget(u_ed); hl.addWidget(c_ed); hl.addWidget(nt_ed, 1); hl.addWidget(b_del)
        entry = (w, n_ed, v_ed, u_ed, c_ed, nt_ed); self._bio_rows.append(entry); self._bio_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._bio_rows, entry, w))
        self._refresh_keyboard_nav()

    def _on_apply_bio_template(self) -> None:
        tpl = self.bio_tpl_cb.currentData()
        if isinstance(tpl, dict):
            for f in tpl.get("fields") or []:
                self._add_bio_measurement_row(str(f.get("name") or ""), "", str(f.get("unit") or ""), str(f.get("category") or ""), "")

    def _on_save_bio_template(self) -> None:
        if not self._service:
            return
        name, ok = QInputDialog.getText(self, self.i18n.t("btn_save_bio_template"), self.i18n.t("lbl_bio_template"))
        if ok and name.strip():
            fields = [{"name": n.text().strip(), "unit": u.text().strip(), "category": c.text().strip()} for _w, n, _v, u, c, _nt in self._bio_rows if n.text().strip()]
            if fields:
                saved = self._service.save_bio_template(name.strip(), fields)
                idx = self.bio_tpl_cb.findText(saved["name"])
                if idx >= 0:
                    self.bio_tpl_cb.setItemData(idx, saved)
                else:
                    self.bio_tpl_cb.addItem(saved["name"], saved)

    def _build_engineering_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.engineering_panel = QFrame(); self.engineering_panel.setObjectName("EditorSectionPanel")
        gl = QVBoxLayout(self.engineering_panel); gl.setContentsMargins(10, 8, 10, 8); gl.setSpacing(6)
        lbl = QLabel(f"📐 {i18n.t('lbl_eng_details')}"); lbl.setObjectName("PanelTitle"); gl.addWidget(lbl)
        cfg = QHBoxLayout(); cfg.setSpacing(6)
        self.eng_unit_cb = QComboBox(); self.eng_unit_cb.setFixedHeight(34)
        base_units = ["m", "cm", "mm", "km", "ft", "in"]
        ex_u = str(ex.get("scale_unit") or "m").strip() or "m"
        if ex_u not in base_units:
            base_units.append(ex_u)
        for u in base_units:
            self.eng_unit_cb.addItem(u, u)
        self.eng_unit_cb.setCurrentIndex(max(0, self.eng_unit_cb.findData(str(ex.get("scale_unit") or "m"))))
        self.eng_ppu_ed = QLineEdit(str(ex.get("pixels_per_unit") or 40.0)); self.eng_ppu_ed.setFixedHeight(34); self.eng_ppu_ed.setPlaceholderText("px/unit")
        self.eng_depth_ed = QLineEdit(str(ex.get("depth_or_height") or 0.0)); self.eng_depth_ed.setFixedHeight(34); self.eng_depth_ed.setPlaceholderText(i18n.t("lbl_eng_depth"))
        self.eng_shape3d_cb = QComboBox(); self.eng_shape3d_cb.setFixedHeight(34)
        for sh in SUPPORTED_SHAPES_3D:
            self.eng_shape3d_cb.addItem(sh.title(), sh)
        self.eng_shape3d_cb.setCurrentIndex(max(0, self.eng_shape3d_cb.findData(str(ex.get("shape_3d") or "prism"))))
        cfg.addWidget(self.eng_unit_cb); cfg.addWidget(self.eng_ppu_ed, 1); cfg.addWidget(self.eng_depth_ed, 1); cfg.addWidget(self.eng_shape3d_cb, 1); gl.addLayout(cfg)
        tbar = QHBoxLayout(); tbar.setSpacing(4)
        for tkey in ("freehand", "line", "rect", "polygon", "circle"):
            b = QPushButton(i18n.t(f"tool_{tkey}")); b.setObjectName("SecondaryBtn"); b.setFixedHeight(30)
            b.clicked.connect(lambda _=False, tk=tkey: self.eng_canvas.set_tool(tk)); tbar.addWidget(b)
        b_undo = QPushButton("↶"); b_undo.setObjectName("SecondaryBtn"); b_undo.setFixedSize(32, 30); b_undo.clicked.connect(lambda: self.eng_canvas.undo())
        b_clr = QPushButton("✕"); b_clr.setObjectName("DangerBtn"); b_clr.setFixedSize(32, 30); b_clr.clicked.connect(lambda: self.eng_canvas.clear_shapes())
        tbar.addWidget(b_undo); tbar.addWidget(b_clr); gl.addLayout(tbar)
        self.eng_canvas = TouchSketchCanvas(interactive=True, pixels_per_unit=float(ex.get("pixels_per_unit") or 40.0), depth_or_height=float(ex.get("depth_or_height") or 0.0), shape_3d=str(ex.get("shape_3d") or "prism"), parent=self.engineering_panel)
        self.eng_metrics_lbl = QLabel(""); self.eng_metrics_lbl.setObjectName("UnitBadge")
        self.eng_canvas.metrics_changed.connect(self._on_eng_metrics_changed)
        self.eng_canvas.set_sketch_dict(ex.get("sketch") or {"shapes": []})
        gl.addWidget(self.eng_canvas); gl.addWidget(self.eng_metrics_lbl)
        self.eng_ppu_ed.textChanged.connect(self._sync_eng_params); self.eng_depth_ed.textChanged.connect(self._sync_eng_params)
        self.eng_shape3d_cb.currentIndexChanged.connect(self._sync_eng_params); self.eng_unit_cb.currentIndexChanged.connect(self._sync_eng_params)
        body_lay.addWidget(self.engineering_panel)

    def _sync_eng_params(self) -> None:
        try:
            ppu = float(self.eng_ppu_ed.text().strip() or 40.0)
        except ValueError:
            ppu = 40.0
        try:
            depth = float(self.eng_depth_ed.text().strip() or 0.0)
        except ValueError:
            depth = 0.0
        self.eng_canvas.set_scale_params(ppu, depth, str(self.eng_shape3d_cb.currentData() or "prism"))

    def _on_eng_metrics_changed(self, m: dict[str, float]) -> None:
        u = str(self.eng_unit_cb.currentData() or "m")
        self.eng_metrics_lbl.setText(bidi_text(f"{self.i18n.t('eng_perimeter')}: {m['perimeter']} {u}   ·   {self.i18n.t('eng_area')}: {m['area']} {u}²   ·   {self.i18n.t('eng_volume')}: {m['volume']} {u}³"))

    @staticmethod
    def _labeled_line(lay: QVBoxLayout, label: str, val: str = "", ph: str = "") -> QLineEdit:
        l = QLabel(label)
        l.setObjectName("FieldLabel")
        lay.addWidget(l)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        ed = QLineEdit(val)
        ed.setFixedHeight(34)
        if ph:
            ed.setPlaceholderText(ph)
        row.addWidget(ed, 1)
        btn_cp = QPushButton("📋")
        btn_cp.setObjectName("IconBtn")
        btn_cp.setFixedSize(30, 30)
        btn_cp.setCursor(Qt.PointingHandCursor)
        btn_cp.setToolTip("نسخ / Copy")
        btn_cp.clicked.connect(lambda _=False, e=ed, b=btn_cp: copy_to_clipboard(e.text(), b))
        row.addWidget(btn_cp)
        lay.addLayout(row)
        return ed

    @classmethod
    def _labeled_line_pair(
        cls,
        lay: QVBoxLayout,
        first: tuple[str, str, str],
        second: tuple[str, str, str],
    ) -> tuple[QLineEdit, QLineEdit]:
        pair = QHBoxLayout()
        pair.setContentsMargins(0, 0, 0, 0)
        pair.setSpacing(8)
        col_a = QVBoxLayout()
        col_a.setContentsMargins(0, 0, 0, 0)
        col_a.setSpacing(4)
        ed_a = cls._labeled_line(col_a, first[0], first[1], first[2])
        col_b = QVBoxLayout()
        col_b.setContentsMargins(0, 0, 0, 0)
        col_b.setSpacing(4)
        ed_b = cls._labeled_line(col_b, second[0], second[1], second[2])
        pair.addLayout(col_a, 1)
        pair.addLayout(col_b, 1)
        lay.addLayout(pair)
        return ed_a, ed_b

    # ------------------------------------------------------------------
    # Dynamic Sub-Row Builders
    # ------------------------------------------------------------------
    def _add_phone_row(self, label: str, number: str) -> None:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        l_ed = QLineEdit(label)
        l_ed.setFixedSize(92, 34)
        n_ed = QLineEdit(number)
        n_ed.setFixedHeight(34)
        n_ed.setPlaceholderText("+20...")
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        hl.addWidget(l_ed)
        hl.addWidget(n_ed, 1)
        hl.addWidget(b_del)
        entry = (w, l_ed, n_ed)
        self._phone_rows.append(entry)
        self._phone_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._phone_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_website_row(self, label: str, url: str) -> None:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        l_ed = QLineEdit(label)
        l_ed.setFixedSize(92, 34)
        u_ed = QLineEdit(url)
        u_ed.setFixedHeight(34)
        u_ed.setLayoutDirection(Qt.LeftToRight)
        u_ed.setPlaceholderText("https://...")
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        hl.addWidget(l_ed)
        hl.addWidget(u_ed, 1)
        hl.addWidget(b_del)
        entry = (w, l_ed, u_ed)
        self._website_rows.append(entry)
        self._website_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._website_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_point_row(self, lat: str, lng: str, label: str) -> None:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        la = QLineEdit(lat)
        la.setFixedHeight(34)
        la.setPlaceholderText("Lat")
        ln = QLineEdit(lng)
        ln.setFixedHeight(34)
        ln.setPlaceholderText("Lng")
        lb = QLineEdit(label)
        lb.setFixedHeight(34)
        lb.setPlaceholderText(self.i18n.t("ph_point_label"))
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        hl.addWidget(la, 1)
        hl.addWidget(ln, 1)
        hl.addWidget(lb, 1)
        hl.addWidget(b_del)
        entry = (w, la, ln, lb)
        self._point_rows.append(entry)
        self._point_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._point_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_custom_detail_row(self, field_name: str, field_value: str) -> None:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        k_ed = QLineEdit(field_name)
        k_ed.setFixedHeight(34)
        k_ed.setPlaceholderText(self.i18n.t("ph_custom_field"))
        v_ed = QLineEdit(field_value)
        v_ed.setFixedHeight(34)
        v_ed.setPlaceholderText(self.i18n.t("ph_custom_value"))
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        hl.addWidget(k_ed, 1)
        hl.addWidget(v_ed, 2)
        hl.addWidget(b_del)
        entry = (w, k_ed, v_ed)
        self._custom_detail_rows.append(entry)
        self._custom_detail_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._custom_detail_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_ingredient_row(self, name: str, qty: str, unit: str, splits: int, notes: str) -> None:
        w = QFrame()
        w.setObjectName("SubRowCard")
        vl = QVBoxLayout(w)
        vl.setContentsMargins(6, 6, 6, 6)
        vl.setSpacing(4)

        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(4)
        n_ed = QLineEdit(name)
        n_ed.setFixedHeight(34)
        n_ed.setPlaceholderText(self.i18n.t("ph_ing_name"))
        q_ed = QLineEdit(qty)
        q_ed.setFixedSize(70, 34)
        q_ed.setPlaceholderText(self.i18n.t("ph_ing_qty"))
        u_ed = QLineEdit(unit)
        u_ed.setFixedSize(70, 34)
        u_ed.setPlaceholderText(self.i18n.t("ph_ing_unit"))
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        row1.addWidget(n_ed, 1)
        row1.addWidget(q_ed)
        row1.addWidget(u_ed)
        row1.addWidget(b_del)
        vl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(4)
        sp_lbl = QLabel(self.i18n.t("lbl_ing_split"))
        sp_lbl.setObjectName("FieldLabel")
        sp_cb = QComboBox()
        sp_cb.setFixedSize(112, 34)
        sp_cb.addItem(self.i18n.t("split_whole"), 1)
        for n_p in (2, 3, 4, 5, 6):
            sp_cb.addItem(self.i18n.t("split_parts_fmt", n=n_p), n_p)
        clean_splits = max(1, int(splits))
        si = sp_cb.findData(clean_splits)
        if si < 0:
            sp_cb.addItem(self.i18n.t("split_parts_fmt", n=clean_splits), clean_splits)
            si = sp_cb.findData(clean_splits)
        sp_cb.setCurrentIndex(max(0, si))
        nt_ed = QLineEdit(notes)
        nt_ed.setFixedHeight(34)
        nt_ed.setPlaceholderText(self.i18n.t("ph_ing_note"))
        row2.addWidget(sp_lbl)
        row2.addWidget(sp_cb)
        row2.addWidget(nt_ed, 1)
        vl.addLayout(row2)

        entry = (w, n_ed, q_ed, u_ed, sp_cb, nt_ed)
        self._ingredient_rows.append(entry)
        self._ingredient_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._ingredient_rows, entry, w))
        self._refresh_keyboard_nav()

    def _add_step_row(self, instruction: str, dur_val: str, dur_unit: str) -> None:
        w = QFrame()
        w.setObjectName("SubRowCard")
        vl = QVBoxLayout(w)
        vl.setContentsMargins(6, 6, 6, 6)
        vl.setSpacing(4)

        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(4)
        in_ed = QLineEdit(instruction)
        in_ed.setFixedHeight(34)
        in_ed.setPlaceholderText(self.i18n.t("ph_step_instr"))
        b_del = QPushButton("✕")
        b_del.setObjectName("IconDangerBtn")
        b_del.setFixedSize(30, 30)
        b_del.setCursor(Qt.PointingHandCursor)
        row1.addWidget(in_ed, 1)
        row1.addWidget(b_del)
        vl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(4)
        d_lbl = QLabel(self.i18n.t("lbl_step_duration"))
        d_lbl.setObjectName("FieldLabel")
        dv_ed = QLineEdit(dur_val)
        dv_ed.setFixedSize(70, 34)
        dv_ed.setPlaceholderText("0")
        du_cb = QComboBox()
        du_cb.setFixedSize(104, 34)
        du_cb.addItem(self.i18n.t("unit_minutes"), "minutes")
        du_cb.addItem(self.i18n.t("unit_hours"), "hours")
        du_cb.addItem(self.i18n.t("unit_days"), "days")
        di = du_cb.findData(dur_unit)
        du_cb.setCurrentIndex(max(0, di))
        row2.addWidget(d_lbl)
        row2.addWidget(dv_ed)
        row2.addWidget(du_cb)
        row2.addStretch(1)
        vl.addLayout(row2)

        entry = (w, in_ed, dv_ed, du_cb)
        self._step_rows.append(entry)
        self._step_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._step_rows, entry, w))
        self._refresh_keyboard_nav()

    def _remove_row(self, store: list, entry: tuple, widget: QWidget) -> None:
        if entry in store:
            store.remove(entry)
        widget.hide()
        widget.setParent(None)
        widget.deleteLater()
        self._refresh_keyboard_nav()

    def _refresh_keyboard_nav(self) -> None:
        nav = getattr(self, "_kb_nav", None)
        if nav is not None:
            nav.refresh()

    def _apply_editor_layout_mode(self, is_compound: bool) -> None:
        """Use 2 side-by-side columns for compound notes (fits on screen without scrolling) and 1 column for simple notes."""
        # Detach shared meta panel from its previous column cleanly before re-inserting
        self._col1_layout.removeWidget(self._meta_panel)
        self._col2_layout.removeWidget(self._meta_panel)

        if is_compound:
            self._col2_layout.insertWidget(0, self._meta_panel)
            self._col2_widget.show()
        else:
            insert_idx = max(0, self._col1_layout.count() - 1)
            self._col1_layout.insertWidget(insert_idx, self._meta_panel)
            self._col2_widget.hide()

        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        if is_compound:
            target_w, target_h = 1060, 660
            min_w, min_h = 820, 480
        else:
            target_w, target_h = 620, 700
            min_w, min_h = 460, 520

        if avail is not None:
            max_w = max(460, avail.width() - 48)
            max_h = max(440, avail.height() - 56)
            target_w = min(target_w, max_w)
            target_h = min(target_h, max_h)
            min_w = min(min_w, max_w)
            min_h = min(min_h, max_h)

        self.setMinimumSize(min_w, min_h)
        self.resize(target_w, target_h)
        if avail is not None and self.isVisible():
            nx = max(avail.left() + 16, min(self.x(), avail.right() - target_w - 16))
            ny = max(avail.top() + 16, min(self.y(), avail.bottom() - target_h - 16))
            self.move(nx, ny)

    # ------------------------------------------------------------------
    # Event Handlers (Type Switching, Clipboard, Satellite Map, Images)
    # ------------------------------------------------------------------
    def _current_note_type(self) -> str:
        return str(self.note_type_combo.currentData() or "simple")

    def _on_type_chip_clicked(self, nt_key: str) -> None:
        idx = self.note_type_combo.findData(nt_key)
        if idx >= 0 and idx != self.note_type_combo.currentIndex():
            self.note_type_combo.setCurrentIndex(idx)

    def _on_note_type_changed(self) -> None:
        nt = self._current_note_type()
        is_simple = nt == "simple"
        for key, chip in getattr(self, "_type_chip_btns", {}).items():
            chip.setChecked(key == nt)
        self.forum_toolbar.setVisible(is_simple)
        self.body_lbl.setText(self.i18n.t("lbl_note_body" if is_simple else "lbl_compound_title"))
        self.body_ed.setPlaceholderText(self.i18n.t("ph_note_body" if is_simple else "ph_compound_title"))
        self.body_ed.setFixedHeight(110 if is_simple else 52)

        self.contact_panel.setVisible(nt == "contact")
        self.location_panel.setVisible(nt == "location")
        self.bookmark_panel.setVisible(nt == "bookmark")
        self.citation_panel.setVisible(nt == "citation")
        self.procedure_panel.setVisible(nt == "procedure")
        self.appointment_panel.setVisible(nt == "appointment")
        self.meter_panel.setVisible(nt == "meter")
        self.product_panel.setVisible(nt == "product")
        self.comparison_panel.setVisible(nt == "comparison")
        self.environment_panel.setVisible(nt == "environment")
        self.bio_panel.setVisible(nt == "bio")
        self.engineering_panel.setVisible(nt == "engineering")
        self._apply_editor_layout_mode(is_compound=not is_simple)
        self._update_word_counter()
        self._refresh_keyboard_nav()

    def _update_word_counter(self) -> None:
        wc = count_words(self.body_ed.toPlainText())
        nt = self._current_note_type()
        max_w = NOTE_MAX_WORDS if nt == "simple" else COMPOUND_TITLE_MAX_WORDS
        valid = (NOTE_MIN_WORDS <= wc <= max_w) if nt == "simple" else (1 <= wc <= max_w)
        self.word_counter_lbl.setText(bidi_text(self.i18n.t("word_counter", count=wc, max=max_w)))
        self.word_counter_lbl.setProperty("valid", "true" if valid else "false")
        self.word_counter_lbl.style().unpolish(self.word_counter_lbl)
        self.word_counter_lbl.style().polish(self.word_counter_lbl)

    def _on_appt_linked_note_changed(self) -> None:
        ln_id = self.appt_linked_note_combo.currentData()
        if ln_id is not None and not self.body_ed.toPlainText().strip():
            for cand in self._linkable_notes:
                if int(cand["id"]) == int(ln_id):
                    self.body_ed.setPlainText(first_n_words(str(cand.get("body") or ""), COMPOUND_TITLE_MAX_WORDS))
                    break

    def _on_paste_bookmark_url(self) -> None:
        cb = QApplication.clipboard()
        if cb and cb.text().strip():
            self.bm_url_ed.setText(cb.text().strip())

    def _on_paste_citation_url(self) -> None:
        cb = QApplication.clipboard()
        if cb and cb.text().strip():
            self.cit_url_ed.setText(cb.text().strip())

    def _on_paste_contact_coords(self) -> None:
        cb = QApplication.clipboard()
        parsed = parse_copied_coordinates(cb.text() if cb else "")
        if not parsed:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_paste_no_coords"))
            return
        self.c_lat_ed.setText(str(parsed[0]["latitude"]))
        self.c_lng_ed.setText(str(parsed[0]["longitude"]))

    def _on_pick_contact_satellite(self) -> None:
        init_pts: list[dict[str, Any]] = []
        try:
            if self.c_lat_ed.text().strip() and self.c_lng_ed.text().strip():
                init_pts.append({"latitude": float(self.c_lat_ed.text()), "longitude": float(self.c_lng_ed.text()), "label": ""})
        except ValueError:
            pass
        dlg = SatelliteMapPickerDialog(
            self.i18n, tiles_dir=self._tiles_dir, geometry_type="point",
            initial_points=init_pts, theme=self.theme, scheme=self.scheme, parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            pts = dlg.get_points()
            if pts:
                self.c_lat_ed.setText(str(pts[0]["latitude"]))
                self.c_lng_ed.setText(str(pts[0]["longitude"]))

    def _collect_location_points(self) -> list[dict[str, Any]]:
        pts: list[dict[str, Any]] = []
        for _w, la, ln, lb in self._point_rows:
            try:
                lat_f = float(la.text().strip())
                lng_f = float(ln.text().strip())
            except ValueError:
                continue
            if math.isfinite(lat_f) and math.isfinite(lng_f) and -90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0:
                pts.append({"latitude": lat_f, "longitude": lng_f, "label": lb.text().strip()})
        return pts

    def _on_pick_location_satellite(self) -> None:
        gtype = str(self.geom_combo.currentData() or "point")
        dlg = SatelliteMapPickerDialog(
            self.i18n, tiles_dir=self._tiles_dir, geometry_type=gtype,
            initial_points=self._collect_location_points(), theme=self.theme, scheme=self.scheme, parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            for entry in list(self._point_rows):
                self._remove_row(self._point_rows, entry, entry[0])
            for pt in dlg.get_points():
                self._add_point_row(str(pt["latitude"]), str(pt["longitude"]), str(pt.get("label") or ""))

    def _on_paste_location_coords(self) -> None:
        cb = QApplication.clipboard()
        parsed = parse_copied_coordinates(cb.text() if cb else "")
        if not parsed:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_paste_no_coords"))
            return
        for pt in parsed:
            self._add_point_row(str(pt["latitude"]), str(pt["longitude"]), str(pt.get("label") or ""))

    def _on_add_image(self) -> None:
        if len(self._images) >= MAX_IMAGES_PER_NOTE:
            return
        fp, _ = QFileDialog.getOpenFileName(self, self.i18n.t("btn_add_image"), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if not fp:
            return
        dlg = ImageDescriptorDialog(self.i18n, Path(fp).name, theme=self.theme, scheme=self.scheme, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        meta = dlg.get_metadata()
        self._images.append({"path": fp, **meta})
        self._refresh_images_list()

    def _refresh_images_list(self) -> None:
        while self._img_list_lay.count():
            item = self._img_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for idx, im in enumerate(self._images):
            row = QFrame()
            row.setObjectName("SubRowCard")
            hl = QHBoxLayout(row)
            hl.setContentsMargins(6, 4, 6, 4)
            lbl = QLabel(f"🖼️ {Path(im['path']).name}  {im.get('caption', '')}")
            lbl.setWordWrap(True)
            hl.addWidget(lbl, 1)
            b_rm = QPushButton(self.i18n.t("btn_remove"))
            b_rm.setObjectName("DangerBtn")
            b_rm.clicked.connect(lambda _=False, i=idx: self._remove_image(i))
            hl.addWidget(b_rm)
            self._img_list_lay.addWidget(row)
        self.btn_add_img.setEnabled(len(self._images) < MAX_IMAGES_PER_NOTE)
        self._refresh_keyboard_nav()

    def _remove_image(self, idx: int) -> None:
        if 0 <= idx < len(self._images):
            self._images.pop(idx)
            self._refresh_images_list()

    # ------------------------------------------------------------------
    # Suggested Common Tags
    # ------------------------------------------------------------------
    def _refresh_tag_suggestions(self) -> None:
        selected = split_tags(self.tags_ed.text())
        batch = self._tag_deck.next_batch(
            size=DEFAULT_SUGGESTION_BATCH_SIZE,
            exclude=selected,
            avoid=self._current_suggested_tags,
        )
        while self._tag_suggestions_flow.count():
            item = self._tag_suggestions_flow.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._tag_suggestion_btns.clear()
        self._current_suggested_tags = list(batch)
        for tag in batch:
            chip = QPushButton(f"# {tag}")
            chip.setObjectName("ToggleChip")
            chip.setCheckable(True)
            chip.setAutoDefault(False)
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(self.i18n.t("tip_toggle_suggested_tag", tag=tag))
            chip.clicked.connect(lambda _=False, tg=tag: self._on_toggle_suggested_tag(tg))
            self._tag_suggestion_btns[tag] = chip
            self._tag_suggestions_flow.addWidget(chip)
        self._sync_tag_suggestion_chips()
        self._tag_suggestions_flow.invalidate()
        self._tag_suggestions_host.updateGeometry()
        self._refresh_keyboard_nav()

    def _on_toggle_suggested_tag(self, tag: str) -> None:
        current = split_tags(self.tags_ed.text())
        key = tag.strip().lower()
        if any(t.lower() == key for t in current):
            updated = [t for t in current if t.lower() != key]
        else:
            updated = [*current, tag]
        sep = "، " if self.i18n.is_rtl else ", "
        self.tags_ed.setText(sep.join(updated))

    def _sync_tag_suggestion_chips(self) -> None:
        active = {t.lower() for t in split_tags(self.tags_ed.text())}
        for tag, btn in self._tag_suggestion_btns.items():
            btn.blockSignals(True)
            btn.setChecked(tag.lower() in active)
            btn.blockSignals(False)

    # ------------------------------------------------------------------
    # Validation & Payload Extraction
    # ------------------------------------------------------------------
    def _on_save(self) -> None:
        nt = self._current_note_type()
        body = self.body_ed.toPlainText().strip()
        if nt == "appointment" and not body and self.appt_linked_note_combo.currentData() is not None:
            self._on_appt_linked_note_changed()
            body = self.body_ed.toPlainText().strip()

        wc = count_words(body)
        if nt == "simple":
            if wc < NOTE_MIN_WORDS or wc > NOTE_MAX_WORDS:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("word_counter", count=wc, max=NOTE_MAX_WORDS))
                return
        else:
            if wc < 1 or wc > COMPOUND_TITLE_MAX_WORDS:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("word_counter", count=wc, max=COMPOUND_TITLE_MAX_WORDS))
                return

        if nt == "contact":
            try:
                validate_contact_payload({
                    "latitude": self.c_lat_ed.text().strip(),
                    "longitude": self.c_lng_ed.text().strip(),
                })
            except ValueError:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_invalid_coords"))
                return
        elif nt == "location":
            pts = self._collect_location_points()
            gtype = str(self.geom_combo.currentData() or "point")
            req = 1 if gtype == "point" else (2 if gtype in ("path", "rectangle") else 3)
            if len(pts) < req:
                QMessageBox.warning(self, self.i18n.t("err_title"), f"Requires at least {req} valid coordinate point(s).")
                return
            try:
                validate_location_payload({"geometry_type": gtype, "points": pts})
            except ValueError:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_invalid_coords"))
                return
        elif nt == "bookmark":
            try:
                validate_bookmark_payload({"url": self.bm_url_ed.text().strip()})
            except ValueError:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("lbl_bookmark_url"))
                return
        elif nt == "citation":
            if not self.cit_quote_ed.toPlainText().strip() or not self.cit_ref_name_ed.text().strip():
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("lbl_citation_details"))
                return
        elif nt == "procedure":
            has_i = any(n.text().strip() for _w, n, *_ in self._ingredient_rows)
            has_s = any(i.text().strip() for _w, i, *_ in self._step_rows)
            if not has_i and not has_s:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_procedure_empty"))
                return
        elif nt == "appointment":
            if self.appt_end_ed.dateTime() < self.appt_start_ed.dateTime():
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_appt_time_order"))
                return
        elif nt == "comparison":
            if len([n.text().strip() for _w, n, *_ in self._comp_item_rows if n.text().strip()]) < 2:
                QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("lbl_comp_items"))
                return

        self.accept()

    def get_payload(self) -> dict[str, Any]:
        nt = self._current_note_type()
        payload: dict[str, Any] = {
            "section_id": self.sec_combo.currentData(),
            "icon": str(self.icon_combo.currentData() or "📝"),
            "note_type": nt,
            "body": self.body_ed.toPlainText().strip(),
            "tags": self.tags_ed.text().strip(),
            "is_pinned": self.chk_pinned.isChecked(),
            "image_paths": list(self._images),
        }
        ex_root = self.existing or {}
        if nt == "contact":
            ex_c = ex_root.get("contact_data") or {}
            lat_v = self.c_lat_ed.text().strip()
            lng_v = self.c_lng_ed.text().strip()
            try:
                clean_lat = float(lat_v) if lat_v else None
            except ValueError:
                clean_lat = None
            try:
                clean_lng = float(lng_v) if lng_v else None
            except ValueError:
                clean_lng = None
            payload["contact_data"] = {
                "full_name": self.c_name_ed.text().strip(),
                "email": self.c_email_ed.text().strip(),
                "home_address": self.c_home_ed.text().strip(),
                "work_address": self.c_work_ed.text().strip(),
                "latitude": clean_lat,
                "longitude": clean_lng,
                "notes": str(ex_c.get("notes") or ""),
                "phones": [{"label": l.text().strip(), "phone_number": n.text().strip()} for _w, l, n in self._phone_rows if n.text().strip()],
                "websites": [{"label": l.text().strip(), "url": u.text().strip()} for _w, l, u in self._website_rows if u.text().strip()],
            }
        elif nt == "location":
            ex_l = ex_root.get("location_data") or {}
            payload["location_data"] = {
                "geometry_type": str(self.geom_combo.currentData() or "point"),
                "address_text": self.loc_addr_ed.text().strip(),
                "contact_note_id": self.loc_contact_combo.currentData(),
                "address_slot": str(self.loc_slot_combo.currentData() or "none"),
                "notes": str(ex_l.get("notes") or ""),
                "points": self._collect_location_points(),
            }
        elif nt == "bookmark":
            payload["bookmark_data"] = {
                "url": self.bm_url_ed.text().strip(),
                "site_name": self.bm_site_ed.text().strip(),
                "notes_summary": self.bm_summary_ed.text().strip(),
            }
        elif nt == "citation":
            payload["citation_data"] = {
                "quote_text": self.cit_quote_ed.toPlainText().strip(),
                "source_kind": str(self.cit_kind_combo.currentData() or "printed"),
                "reference_name": self.cit_ref_name_ed.text().strip(),
                "author": self.cit_author_ed.text().strip(),
                "publication_year": self.cit_year_ed.text().strip(),
                "page_or_location": self.cit_page_ed.text().strip(),
                "source_url": self.cit_url_ed.text().strip(),
                "custom_details": [{"field_name": k.text().strip(), "field_value": v.text().strip()} for _w, k, v in self._custom_detail_rows if k.text().strip()],
            }
        elif nt == "procedure":
            ex_pr = ex_root.get("procedure_data") or {}
            ings: list[dict[str, Any]] = []
            for _w, n, q, u, sp, nt_ed in self._ingredient_rows:
                if n.text().strip():
                    try:
                        qv = float(q.text().strip() or 0.0)
                    except ValueError:
                        qv = 0.0
                    ings.append({
                        "name": n.text().strip(), "quantity": qv, "unit": u.text().strip(),
                        "split_parts": int(sp.currentData() or 1), "notes": nt_ed.text().strip(),
                    })
            stps: list[dict[str, Any]] = []
            for _w, ins, dv, du in self._step_rows:
                if ins.text().strip():
                    try:
                        dv_f = float(dv.text().strip() or 0.0)
                    except ValueError:
                        dv_f = 0.0
                    stps.append({"instruction": ins.text().strip(), "duration_value": dv_f, "duration_unit": str(du.currentData() or "minutes")})
            payload["procedure_data"] = {
                "domain": str(self.proc_domain_combo.currentData() or "general"),
                "default_splits": int(ex_pr.get("default_splits") or 1),
                "summary_notes": str(ex_pr.get("summary_notes") or ""),
                "ingredients": ings,
                "steps": stps,
            }
        elif nt == "appointment":
            s_str = self.appt_start_ed.dateTime().toString("yyyy-MM-ddTHH:mm:00+00:00")
            e_str = self.appt_end_ed.dateTime().toString("yyyy-MM-ddTHH:mm:00+00:00")
            payload["appointment_data"] = {
                "linked_note_id": self.appt_linked_note_combo.currentData(),
                "start_at": s_str, "end_at": e_str,
                "is_all_day": self.chk_appt_all_day.isChecked(),
                "location_text": self.appt_loc_ed.text().strip(),
                "status": str(self.appt_status_combo.currentData() or "scheduled"),
            }
        elif nt == "meter":
            ex_m = ex_root.get("meter_data") or {}
            readings = []
            for _w, d, v, n in self._meter_rows:
                if v.text().strip():
                    try:
                        readings.append({"reading_date": d.text().strip(), "value": float(v.text().strip()), "note": n.text().strip()})
                    except ValueError:
                        pass
            try:
                up = float(self.m_price_ed.text().strip() or 0.0)
            except ValueError:
                up = 0.0
            payload["meter_data"] = {"meter_type": str(self.m_type_cb.currentData() or "electricity"), "meter_number": self.m_num_ed.text().strip(), "unit": self.m_unit_ed.text().strip() or "kWh", "unit_price": up, "currency": str(self.m_cur_cb.currentData() or "EGP"), "notes": str(ex_m.get("notes") or ""), "readings": readings}
        elif nt == "product":
            ex_p = ex_root.get("product_data") or {}
            prices = []
            for _w, st, pr, c_cb, dt, p_note in self._prod_price_rows:
                if pr.text().strip():
                    try:
                        prices.append({"store_name": st.text().strip(), "price": float(pr.text().strip()), "currency": str(c_cb.currentData() or "EGP"), "price_date": dt.text().strip(), "note": p_note})
                    except ValueError:
                        pass
            specs = [{"spec_name": n.text().strip(), "spec_value": v.text().strip(), "unit": u.text().strip()} for _w, n, v, u in self._prod_spec_rows if n.text().strip()]
            payload["product_data"] = {"category": self.p_cat_ed.text().strip(), "brand": self.p_brand_ed.text().strip(), "currency": str(self.p_cur_cb.currentData() or "EGP"), "notes": str(ex_p.get("notes") or ""), "prices": prices, "specs": specs}
        elif nt == "comparison":
            ex_cmp = ex_root.get("comparison_data") or {}
            items = []
            for _w, n, p, c_cb, r, chk, pid in self._comp_item_rows:
                if n.text().strip():
                    try:
                        pv = float(p.text().strip() or 0.0)
                    except ValueError:
                        pv = 0.0
                    try:
                        rv = float(r.text().strip() or 0.0)
                    except ValueError:
                        rv = 0.0
                    items.append({"product_note_id": pid, "name": n.text().strip(), "price": pv, "currency": str(c_cb.currentData() or "USD"), "rating": rv, "is_recommended": chk.isChecked()})
            rows = [{"criterion": c.text().strip(), "values": [x.strip() for x in v.text().split("|")]} for _w, c, v in self._comp_crit_rows if c.text().strip()]
            payload["comparison_data"] = {"display_currency": str(self.comp_cur_cb.currentData() or "USD"), "summary_notes": str(ex_cmp.get("summary_notes") or ""), "items": items, "rows": rows}
        elif nt == "environment":
            ex_env = ex_root.get("environment_data") or {}
            payload["environment_data"] = {
                "env_kind": str(self.env_kind_cb.currentData() or "combined"), "measured_at": self.env_date_ed.text().strip(),
                "station_or_lab": self.env_station_ed.text().strip(), "location_note_id": self.env_loc_cb.currentData(),
                "weather": {"temp_max": self.w_tmax.text().strip(), "temp_min": self.w_tmin.text().strip(), "humidity_pct": self.w_hum.text().strip(), "wind_kmh": self.w_wind.text().strip(), "rain_mm": self.w_rain.text().strip()},
                "water": {"source": self.wa_src.text().strip(), "ph": self.wa_ph.text().strip(), "ec": self.wa_ec.text().strip(), "tds": self.wa_tds.text().strip(), "sar": self.wa_sar.text().strip()},
                "soil": {"texture": self.so_tex.text().strip(), "ph": self.so_ph.text().strip(), "ec": self.so_ec.text().strip(), "om_pct": self.so_om.text().strip(), "npk": self.so_npk.text().strip()},
                "custom_metrics": [{"name": n.text().strip(), "value": v.text().strip(), "unit": u.text().strip(), "ref_limit": r.text().strip()} for _w, n, v, u, r in self._env_metric_rows if n.text().strip()],
                "notes": str(ex_env.get("notes") or ""),
            }
        elif nt == "bio":
            ex_bio = ex_root.get("bio_data") or {}
            ms = [{"name": n.text().strip(), "value": v.text().strip(), "unit": u.text().strip(), "category": c.text().strip(), "note": nt_ed.text().strip()} for _w, n, v, u, c, nt_ed in self._bio_rows if n.text().strip()]
            payload["bio_data"] = {
                "experiment_code": self.b_code_ed.text().strip(), "replicate": self.b_rep_ed.text().strip(),
                "species": self.b_sp_ed.text().strip(), "stage": self.b_stage_ed.text().strip(),
                "measured_at": str(ex_bio.get("measured_at") or ""),
                "template_name": self.bio_tpl_cb.currentText() if self.bio_tpl_cb.currentIndex() > 0 else "",
                "location_note_id": ex_bio.get("location_note_id"),
                "env_note_id": ex_bio.get("env_note_id"),
                "procedure_note_id": ex_bio.get("procedure_note_id"),
                "notes": str(ex_bio.get("notes") or ""),
                "measurements": ms,
            }
        elif nt == "engineering":
            ex_eng = ex_root.get("engineering_data") or {}
            try:
                ppu = float(self.eng_ppu_ed.text().strip() or 40.0)
            except ValueError:
                ppu = 40.0
            try:
                depth = float(self.eng_depth_ed.text().strip() or 0.0)
            except ValueError:
                depth = 0.0
            payload["engineering_data"] = {"scale_unit": str(self.eng_unit_cb.currentData() or "m"), "pixels_per_unit": ppu, "depth_or_height": depth, "shape_3d": str(self.eng_shape3d_cb.currentData() or "prism"), "sketch": self.eng_canvas.get_sketch_dict(), "notes": str(ex_eng.get("notes") or "")}
        return payload
