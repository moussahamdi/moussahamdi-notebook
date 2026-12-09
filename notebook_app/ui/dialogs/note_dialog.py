"""Unified editor dialogs for all 13 note types, sections, and image descriptions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDateTime, Qt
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

from notebook_app.core.i18n import I18n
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
)
from notebook_app.services.weather_service import fetch_weather_for_coords
from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import FlowLayout, bidi_text
from notebook_app.ui.dialogs.map_picker_dialog import SatelliteMapPickerDialog

DEFAULT_ICONS: tuple[str, ...] = (
    "📝", "📁", "📂", "📌", "💡", "🎯", "💬", "✅", "⭐", "🔥",
    "📇", "🗺️", "📍", "🔗", "🌐", "❝", "📖", "🧪", "🍳", "🌱", "🛡️", "📅", "🕒", "⚡", "🏷️", "⚖️", "🌦️", "🧬", "📐",
)


def _build_icon_combo(current_icon: str = "📝") -> QComboBox:
    combo = QComboBox()
    combo.setFixedHeight(34)
    combo.setFixedWidth(76)
    for ic in DEFAULT_ICONS:
        combo.addItem(ic, ic)
    if current_icon and combo.findData(current_icon) < 0:
        combo.insertItem(0, current_icon, current_icon)
    idx = combo.findData(current_icon)
    combo.setCurrentIndex(max(0, idx))
    return combo


def _apply_text_direction(editor: QTextEdit, is_rtl: bool) -> None:
    opt = editor.document().defaultTextOption()
    opt.setTextDirection(Qt.RightToLeft if is_rtl else Qt.LeftToRight)
    opt.setAlignment(Qt.AlignRight if is_rtl else Qt.AlignLeft)
    editor.document().setDefaultTextOption(opt)
    editor.setAlignment(Qt.AlignRight if is_rtl else Qt.AlignLeft)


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
        self.icon_combo = _build_icon_combo(existing.get("icon", "📁") if existing else "📁")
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
        for sec in sections:
            if ex_id is not None and int(sec["id"]) == ex_id:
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
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body_w = QWidget()
        body_lay = QVBoxLayout(body_w)
        body_lay.setContentsMargins(12, 10, 12, 10)
        body_lay.setSpacing(7)
        scroll.setWidget(body_w)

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

        self.icon_combo = _build_icon_combo(existing.get("icon", "📝") if existing else "📝")
        sec_row.addWidget(self.icon_combo)
        body_lay.addLayout(sec_row)

        # Row 2: Note Type selector (Simple + 5 Compound + Appointment)
        lbl_nt = QLabel(i18n.t("lbl_note_type"))
        lbl_nt.setObjectName("FieldLabel")
        body_lay.addWidget(lbl_nt)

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
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _=False, nt=nt_key: self._on_type_chip_clicked(nt))
            self._type_chip_group.addButton(chip)
            self._type_chip_btns[nt_key] = chip
            chip_flow.addWidget(chip)
        body_lay.addWidget(chip_host)

        # Body / Compound Title + Forum Toolbar + Word Counter
        body_hdr = QHBoxLayout()
        self.body_lbl = QLabel(i18n.t("lbl_note_body"))
        self.body_lbl.setObjectName("FieldLabel")
        body_hdr.addWidget(self.body_lbl, 1)
        self.word_counter_lbl = QLabel("")
        self.word_counter_lbl.setObjectName("WordCounter")
        body_hdr.addWidget(self.word_counter_lbl)
        body_lay.addLayout(body_hdr)

        self.body_ed = QTextEdit()
        self.body_ed.setAcceptRichText(False)
        self.body_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.body_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body_ed.setMinimumHeight(60)
        _apply_text_direction(self.body_ed, i18n.is_rtl)
        if existing and existing.get("body"):
            self.body_ed.setPlainText(str(existing["body"]))
        self.body_ed.textChanged.connect(self._update_word_counter)

        self.forum_toolbar = ForumEditorToolbar(self.body_ed, body_w)
        body_lay.addWidget(self.forum_toolbar)
        body_lay.addWidget(self.body_ed)

        # ---- Panel 1: Contact (Type 1) ----
        self._build_contact_panel(body_lay, (existing.get("contact_data") if existing else None) or {})
        # ---- Panel 2: Location (Type 2) ----
        self._build_location_panel(body_lay, (existing.get("location_data") if existing else None) or {})
        # ---- Panel 3: Bookmark (Type 3) ----
        self._build_bookmark_panel(body_lay, (existing.get("bookmark_data") if existing else None) or {})
        # ---- Panel 4: Citation (Type 4) ----
        self._build_citation_panel(body_lay, (existing.get("citation_data") if existing else None) or {})
        # ---- Panel 5: Procedure (Type 5) ----
        self._build_procedure_panel(body_lay, (existing.get("procedure_data") if existing else None) or {})
        # ---- Panel 6: Appointment (v1.1.7) ----
        self._build_appointment_panel(body_lay, (existing.get("appointment_data") if existing else None) or {})
        self._build_meter_panel(body_lay, (existing.get("meter_data") if existing else None) or {})
        self._build_product_panel(body_lay, (existing.get("product_data") if existing else None) or {})
        self._build_comparison_panel(body_lay, (existing.get("comparison_data") if existing else None) or {})
        self._build_environment_panel(body_lay, (existing.get("environment_data") if existing else None) or {})
        self._build_bio_panel(body_lay, (existing.get("bio_data") if existing else None) or {})
        self._build_engineering_panel(body_lay, (existing.get("engineering_data") if existing else None) or {})

        # Tags & Pin
        lbl_tags = QLabel(i18n.t("lbl_tags"))
        lbl_tags.setObjectName("FieldLabel")
        body_lay.addWidget(lbl_tags)
        self.tags_ed = QLineEdit(str(existing.get("tags") or "") if existing else "")
        self.tags_ed.setPlaceholderText(i18n.t("ph_tags"))
        body_lay.addWidget(self.tags_ed)

        self.chk_pinned = QCheckBox(i18n.t("chk_pinned"))
        self.chk_pinned.setChecked(bool(existing.get("is_pinned", False)) if existing else False)
        body_lay.addWidget(self.chk_pinned)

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
        body_lay.addLayout(img_hdr)

        self._img_list_lay = QVBoxLayout()
        self._img_list_lay.setSpacing(4)
        body_lay.addLayout(self._img_list_lay)
        self._refresh_images_list()
        body_lay.addStretch(1)

        slay.addWidget(scroll, 1)

        # Bottom Save / Cancel Bar
        foot = QFrame()
        foot.setObjectName("DialogFooter")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(12, 8, 12, 8)
        fl.setSpacing(6)
        fl.addStretch(1)
        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        fl.addWidget(btn_cancel)

        btn_save = QPushButton(i18n.t("btn_save"))
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self._on_save)
        fl.addWidget(btn_save)
        slay.addWidget(foot)

        root.addWidget(shell)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._on_save)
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

        self.c_name_ed = self._labeled_line(cp, i18n.t("lbl_contact_name"), str(existing_c.get("full_name") or ""))
        self.c_email_ed = self._labeled_line(cp, i18n.t("lbl_contact_email"), str(existing_c.get("email") or ""))
        self.c_home_ed = self._labeled_line(cp, i18n.t("lbl_contact_home"), str(existing_c.get("home_address") or ""))
        self.c_work_ed = self._labeled_line(cp, i18n.t("lbl_contact_work"), str(existing_c.get("work_address") or ""))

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

        lbl_g = QLabel(i18n.t("lbl_geometry_type"))
        lbl_g.setObjectName("FieldLabel")
        lp.addWidget(lbl_g)
        self.geom_combo = QComboBox()
        self.geom_combo.setFixedHeight(34)
        self.geom_combo.addItem(i18n.t("geom_point"), "point")
        self.geom_combo.addItem(i18n.t("geom_path"), "path")
        self.geom_combo.addItem(i18n.t("geom_rectangle"), "rectangle")
        self.geom_combo.addItem(i18n.t("geom_polygon"), "polygon")
        gi = self.geom_combo.findData(str(existing_l.get("geometry_type") or "point"))
        self.geom_combo.setCurrentIndex(max(0, gi))
        lp.addWidget(self.geom_combo)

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

        lbl_sl = QLabel(i18n.t("lbl_loc_slot"))
        lbl_sl.setObjectName("FieldLabel")
        lp.addWidget(lbl_sl)
        self.loc_slot_combo = QComboBox()
        self.loc_slot_combo.setFixedHeight(34)
        self.loc_slot_combo.addItem(i18n.t("slot_none"), "none")
        self.loc_slot_combo.addItem(i18n.t("slot_home"), "home")
        self.loc_slot_combo.addItem(i18n.t("slot_work"), "work")
        self.loc_slot_combo.addItem(i18n.t("slot_custom"), "custom")
        sli = self.loc_slot_combo.findData(str(existing_l.get("address_slot") or "none"))
        self.loc_slot_combo.setCurrentIndex(max(0, sli))
        lp.addWidget(self.loc_slot_combo)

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
        self.cit_quote_ed.setFixedHeight(80)
        _apply_text_direction(self.cit_quote_ed, i18n.is_rtl)
        if existing_cit.get("quote_text"):
            self.cit_quote_ed.setPlainText(str(existing_cit["quote_text"]))
        citp.addWidget(self.cit_quote_ed)

        lbl_sk = QLabel(i18n.t("lbl_source_kind"))
        lbl_sk.setObjectName("FieldLabel")
        citp.addWidget(lbl_sk)
        self.cit_kind_combo = QComboBox()
        self.cit_kind_combo.setFixedHeight(34)
        self.cit_kind_combo.addItem(i18n.t("src_kind_printed"), "printed")
        self.cit_kind_combo.addItem(i18n.t("src_kind_electronic"), "electronic")
        self.cit_kind_combo.addItem(i18n.t("src_kind_website"), "website")
        ski = self.cit_kind_combo.findData(str(existing_cit.get("source_kind") or "printed"))
        self.cit_kind_combo.setCurrentIndex(max(0, ski))
        citp.addWidget(self.cit_kind_combo)

        self.cit_ref_name_ed = self._labeled_line(citp, i18n.t("lbl_ref_name"), str(existing_cit.get("reference_name") or ""), i18n.t("ph_ref_name"))
        self.cit_author_ed = self._labeled_line(citp, i18n.t("lbl_ref_author"), str(existing_cit.get("author") or ""), i18n.t("ph_ref_author"))
        self.cit_year_ed = self._labeled_line(citp, i18n.t("lbl_ref_year"), str(existing_cit.get("publication_year") or ""), i18n.t("ph_ref_year"))
        self.cit_page_ed = self._labeled_line(citp, i18n.t("lbl_ref_page"), str(existing_cit.get("page_or_location") or ""), i18n.t("ph_ref_page"))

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

        lbl_as = QLabel(i18n.t("lbl_appt_start"))
        lbl_as.setObjectName("FieldLabel")
        ap.addWidget(lbl_as)
        self.appt_start_ed = QDateTimeEdit()
        self.appt_start_ed.setFixedHeight(34)
        self.appt_start_ed.setCalendarPopup(True)
        self.appt_start_ed.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.appt_start_ed.setDateTime(QDateTime.fromString(start_iso[:16].replace("T", " "), "yyyy-MM-dd HH:mm"))
        ap.addWidget(self.appt_start_ed)

        lbl_ae = QLabel(i18n.t("lbl_appt_end"))
        lbl_ae.setObjectName("FieldLabel")
        ap.addWidget(lbl_ae)
        self.appt_end_ed = QDateTimeEdit()
        self.appt_end_ed.setFixedHeight(34)
        self.appt_end_ed.setCalendarPopup(True)
        self.appt_end_ed.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.appt_end_ed.setDateTime(QDateTime.fromString(end_iso[:16].replace("T", " "), "yyyy-MM-dd HH:mm"))
        ap.addWidget(self.appt_end_ed)

        self.chk_appt_all_day = QCheckBox(i18n.t("chk_appt_all_day"))
        self.chk_appt_all_day.setChecked(bool(existing_appt.get("is_all_day", False)))
        ap.addWidget(self.chk_appt_all_day)

        self.appt_loc_ed = self._labeled_line(ap, i18n.t("lbl_appt_location"), str(existing_appt.get("location_text") or ""), i18n.t("ph_appt_location"))

        st_row = QHBoxLayout()
        st_row.setSpacing(6)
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
            self._add_meter_reading_row(str(rd.get("reading_date") or ""), str(rd.get("value") or ""), str(rd.get("note") or ""))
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
            self._add_product_price_row(str(pr.get("store_name") or ""), str(pr.get("price") or ""), str(pr.get("currency") or "EGP"), str(pr.get("price_date") or ""))
        sh = QHBoxLayout(); ls = QLabel(i18n.t("lbl_prod_specs")); ls.setObjectName("FieldLabel"); sh.addWidget(ls, 1)
        b_as = QPushButton(i18n.t("btn_add_spec")); b_as.setObjectName("SecondaryBtn"); b_as.clicked.connect(lambda: self._add_product_spec_row("", "", ""))
        sh.addWidget(b_as); pl.addLayout(sh)
        self._prod_spec_rows = []; self._prod_spec_host = QVBoxLayout(); self._prod_spec_host.setSpacing(4); pl.addLayout(self._prod_spec_host)
        for sp in ex.get("specs") or []:
            self._add_product_spec_row(str(sp.get("spec_name") or ""), str(sp.get("spec_value") or ""), str(sp.get("unit") or ""))
        body_lay.addWidget(self.product_panel)

    def _add_product_price_row(self, store: str, price: str, cur: str, dt: str) -> None:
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
        entry = (w, st_ed, pr_ed, c_cb, dt_ed); self._prod_price_rows.append(entry); self._prod_price_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._prod_price_rows, entry, w))

    def _add_product_spec_row(self, name: str, val: str, unit: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        n_ed = QLineEdit(name); n_ed.setFixedHeight(34); n_ed.setPlaceholderText("Spec")
        v_ed = QLineEdit(val); v_ed.setFixedHeight(34); v_ed.setPlaceholderText("Value")
        u_ed = QLineEdit(unit); u_ed.setFixedSize(72, 34); u_ed.setPlaceholderText("Unit")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(n_ed, 1); hl.addWidget(v_ed, 1); hl.addWidget(u_ed); hl.addWidget(b_del)
        entry = (w, n_ed, v_ed, u_ed); self._prod_spec_rows.append(entry); self._prod_spec_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._prod_spec_rows, entry, w))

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
            self._add_comp_item_row(str(it.get("name") or ""), str(it.get("price") or ""), str(it.get("currency") or "USD"), str(it.get("rating") or "0"), bool(it.get("is_recommended", False)))
        rh = QHBoxLayout(); lr = QLabel(i18n.t("lbl_comp_rows")); lr.setWordWrap(True); lr.setObjectName("FieldLabel"); rh.addWidget(lr, 1)
        b_ar = QPushButton(i18n.t("btn_add_comp_row")); b_ar.setObjectName("SecondaryBtn"); b_ar.clicked.connect(lambda: self._add_comp_crit_row("", ""))
        rh.addWidget(b_ar); cl.addLayout(rh)
        self._comp_crit_rows = []; self._comp_crit_host = QVBoxLayout(); self._comp_crit_host.setSpacing(4); cl.addLayout(self._comp_crit_host)
        for rw in ex.get("rows") or []:
            self._add_comp_crit_row(str(rw.get("criterion") or ""), " | ".join(str(v) for v in (rw.get("values") or [])))
        body_lay.addWidget(self.comparison_panel)

    def _add_comp_item_row(self, name: str, price: str, cur: str, rating: str, rec: bool) -> None:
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
        entry = (w, n_ed, p_ed, c_cb, r_ed, chk); self._comp_item_rows.append(entry); self._comp_item_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._comp_item_rows, entry, w))

    def _add_comp_crit_row(self, crit: str, vals_pipe: str) -> None:
        w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(4)
        c_ed = QLineEdit(crit); c_ed.setFixedHeight(34); c_ed.setPlaceholderText("Criterion")
        v_ed = QLineEdit(vals_pipe); v_ed.setFixedHeight(34); v_ed.setPlaceholderText("Val 1 | Val 2")
        b_del = QPushButton("✕"); b_del.setObjectName("IconDangerBtn"); b_del.setFixedSize(30, 30)
        hl.addWidget(c_ed, 1); hl.addWidget(v_ed, 2); hl.addWidget(b_del)
        entry = (w, c_ed, v_ed); self._comp_crit_rows.append(entry); self._comp_crit_host.addWidget(w)
        b_del.clicked.connect(lambda: self._remove_row(self._comp_crit_rows, entry, w))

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
        b_fw = QPushButton(i18n.t("btn_fetch_weather")); b_fw.setObjectName("SecondaryBtn"); b_fw.setFixedHeight(34); b_fw.clicked.connect(self._on_fetch_weather)
        loc_row.addWidget(b_fw); el.addLayout(loc_row)
        w = ex.get("weather") or {}; w_row = QHBoxLayout()
        self.w_tmax, self.w_tmin, self.w_hum, self.w_wind, self.w_rain = QLineEdit(str(w.get("temp_max") or "")), QLineEdit(str(w.get("temp_min") or "")), QLineEdit(str(w.get("humidity_pct") or "")), QLineEdit(str(w.get("wind_kmh") or "")), QLineEdit(str(w.get("rain_mm") or ""))
        for x, ph in ((self.w_tmax, "Tmax °C"), (self.w_tmin, "Tmin °C"), (self.w_hum, "Hum %"), (self.w_wind, "Wind km/h"), (self.w_rain, "Rain mm")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); w_row.addWidget(x)
        el.addLayout(w_row)
        wa = ex.get("water") or {}; wa_row = QHBoxLayout()
        self.wa_src, self.wa_ph, self.wa_ec, self.wa_tds, self.wa_sar = QLineEdit(str(wa.get("source") or "")), QLineEdit(str(wa.get("ph") or "")), QLineEdit(str(wa.get("ec") or "")), QLineEdit(str(wa.get("tds") or "")), QLineEdit(str(wa.get("sar") or ""))
        for x, ph in ((self.wa_src, "Water Source"), (self.wa_ph, "pH"), (self.wa_ec, "EC dS/m"), (self.wa_tds, "TDS ppm"), (self.wa_sar, "SAR")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); wa_row.addWidget(x)
        el.addLayout(wa_row)
        so = ex.get("soil") or {}; so_row = QHBoxLayout()
        self.so_tex, self.so_ph, self.so_ec, self.so_om, self.so_npk = QLineEdit(str(so.get("texture") or "")), QLineEdit(str(so.get("ph") or "")), QLineEdit(str(so.get("ec") or "")), QLineEdit(str(so.get("om_pct") or "")), QLineEdit(str(so.get("npk") or ""))
        for x, ph in ((self.so_tex, "Soil Texture"), (self.so_ph, "Soil pH"), (self.so_ec, "Soil EC"), (self.so_om, "OM %"), (self.so_npk, "N-P-K")):
            x.setPlaceholderText(ph); x.setFixedHeight(32); so_row.addWidget(x)
        el.addLayout(so_row)
        ch = QHBoxLayout(); lc = QLabel(i18n.t("lbl_env_custom")); lc.setObjectName("FieldLabel"); ch.addWidget(lc, 1)
        b_cm = QPushButton(i18n.t("btn_add_metric")); b_cm.setObjectName("SecondaryBtn"); b_cm.clicked.connect(lambda: self._add_env_metric_row("", "", "", ""))
        ch.addWidget(b_cm); el.addLayout(ch)
        self._env_metric_rows = []; self._env_metric_host = QVBoxLayout(); self._env_metric_host.setSpacing(4); el.addLayout(self._env_metric_host)
        for m in ex.get("custom_metrics") or []:
            self._add_env_metric_row(str(m.get("name") or ""), str(m.get("value") or ""), str(m.get("unit") or ""), str(m.get("ref_limit") or ""))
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

    def _on_fetch_weather(self) -> None:
        lid, lat, lng = self.env_loc_cb.currentData(), 29.9602, 31.2569
        if lid:
            for ln in self._linkable_notes:
                if int(ln["id"]) == int(lid) and ln.get("location_data"):
                    m = ln["location_data"].get("metrics") or {}
                    if m.get("center_lat") is not None and m.get("center_lng") is not None:
                        lat, lng = float(m["center_lat"]), float(m["center_lng"])
                    break
        try:
            res = fetch_weather_for_coords(lat, lng)
            for k, ed in (("temp_max", self.w_tmax), ("temp_min", self.w_tmin), ("humidity_pct", self.w_hum), ("wind_kmh", self.w_wind), ("rain_mm", self.w_rain)):
                if res.get(k) is not None:
                    ed.setText(str(res[k]))
        except Exception:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("rates_updated_fail"))

    def _build_bio_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.bio_panel = QFrame(); self.bio_panel.setObjectName("EditorSectionPanel")
        bl = QVBoxLayout(self.bio_panel); bl.setContentsMargins(10, 8, 10, 8); bl.setSpacing(6)
        lbl = QLabel(f"🧬 {i18n.t('lbl_bio_details')}"); lbl.setObjectName("PanelTitle"); bl.addWidget(lbl)
        tr = QHBoxLayout()
        self.bio_tpl_cb = QComboBox(); self.bio_tpl_cb.setFixedHeight(34); self.bio_tpl_cb.addItem(f"— {i18n.t('lbl_bio_template')} —", None)
        for t in (self._service.list_bio_templates() if self._service else DEFAULT_BIO_TEMPLATES):
            self.bio_tpl_cb.addItem(t["name"], t)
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
            self._add_bio_measurement_row(str(m.get("name") or ""), str(m.get("value_text") or m.get("value") or ""), str(m.get("unit") or ""), str(m.get("category") or ""), str(m.get("note") or ""))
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
                self.bio_tpl_cb.addItem(saved["name"], saved)

    def _build_engineering_panel(self, body_lay: QVBoxLayout, ex: dict[str, Any]) -> None:
        i18n = self.i18n
        self.engineering_panel = QFrame(); self.engineering_panel.setObjectName("EditorSectionPanel")
        gl = QVBoxLayout(self.engineering_panel); gl.setContentsMargins(10, 8, 10, 8); gl.setSpacing(6)
        lbl = QLabel(f"📐 {i18n.t('lbl_eng_details')}"); lbl.setObjectName("PanelTitle"); gl.addWidget(lbl)
        cfg = QHBoxLayout(); cfg.setSpacing(6)
        self.eng_unit_cb = QComboBox(); self.eng_unit_cb.setFixedHeight(34)
        for u in ("m", "cm", "mm", "ft", "in"):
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
        ed = QLineEdit(val)
        ed.setFixedHeight(34)
        if ph:
            ed.setPlaceholderText(ph)
        lay.addWidget(ed)
        return ed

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
        si = sp_cb.findData(max(1, int(splits)))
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

    @staticmethod
    def _remove_row(store: list, entry: tuple, widget: QWidget) -> None:
        if entry in store:
            store.remove(entry)
        widget.setParent(None)
        widget.deleteLater()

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
        self.body_ed.setFixedHeight(110 if is_simple else 56)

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
        self._update_word_counter()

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
                pts.append({"latitude": float(la.text().strip()), "longitude": float(ln.text().strip()), "label": lb.text().strip()})
            except ValueError:
                continue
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
        dlg.exec()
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

    def _remove_image(self, idx: int) -> None:
        if 0 <= idx < len(self._images):
            self._images.pop(idx)
            self._refresh_images_list()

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

        if nt == "location":
            pts = self._collect_location_points()
            gtype = str(self.geom_combo.currentData() or "point")
            req = 1 if gtype == "point" else (2 if gtype in ("path", "rectangle") else 3)
            if len(pts) < req:
                QMessageBox.warning(self, self.i18n.t("err_title"), f"Requires at least {req} coordinate point(s).")
                return
        elif nt == "bookmark":
            if not self.bm_url_ed.text().strip():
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
        if nt == "contact":
            lat_v = self.c_lat_ed.text().strip()
            lng_v = self.c_lng_ed.text().strip()
            payload["contact_data"] = {
                "full_name": self.c_name_ed.text().strip(),
                "email": self.c_email_ed.text().strip(),
                "home_address": self.c_home_ed.text().strip(),
                "work_address": self.c_work_ed.text().strip(),
                "latitude": float(lat_v) if lat_v else None,
                "longitude": float(lng_v) if lng_v else None,
                "phones": [{"label": l.text().strip(), "phone_number": n.text().strip()} for _w, l, n in self._phone_rows if n.text().strip()],
                "websites": [{"label": l.text().strip(), "url": u.text().strip()} for _w, l, u in self._website_rows if u.text().strip()],
            }
        elif nt == "location":
            payload["location_data"] = {
                "geometry_type": str(self.geom_combo.currentData() or "point"),
                "address_text": self.loc_addr_ed.text().strip(),
                "contact_note_id": self.loc_contact_combo.currentData(),
                "address_slot": str(self.loc_slot_combo.currentData() or "none"),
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
            payload["meter_data"] = {"meter_type": str(self.m_type_cb.currentData() or "electricity"), "meter_number": self.m_num_ed.text().strip(), "unit": self.m_unit_ed.text().strip() or "kWh", "unit_price": up, "currency": str(self.m_cur_cb.currentData() or "EGP"), "readings": readings}
        elif nt == "product":
            prices = []
            for _w, st, pr, c_cb, dt in self._prod_price_rows:
                if pr.text().strip():
                    try:
                        prices.append({"store_name": st.text().strip(), "price": float(pr.text().strip()), "currency": str(c_cb.currentData() or "EGP"), "price_date": dt.text().strip()})
                    except ValueError:
                        pass
            specs = [{"spec_name": n.text().strip(), "spec_value": v.text().strip(), "unit": u.text().strip()} for _w, n, v, u in self._prod_spec_rows if n.text().strip()]
            payload["product_data"] = {"category": self.p_cat_ed.text().strip(), "brand": self.p_brand_ed.text().strip(), "currency": str(self.p_cur_cb.currentData() or "EGP"), "prices": prices, "specs": specs}
        elif nt == "comparison":
            items = []
            for _w, n, p, c_cb, r, chk in self._comp_item_rows:
                if n.text().strip():
                    try:
                        pv = float(p.text().strip() or 0.0)
                    except ValueError:
                        pv = 0.0
                    try:
                        rv = float(r.text().strip() or 0.0)
                    except ValueError:
                        rv = 0.0
                    items.append({"name": n.text().strip(), "price": pv, "currency": str(c_cb.currentData() or "USD"), "rating": rv, "is_recommended": chk.isChecked()})
            rows = [{"criterion": c.text().strip(), "values": [x.strip() for x in v.text().split("|")]} for _w, c, v in self._comp_crit_rows if c.text().strip()]
            payload["comparison_data"] = {"display_currency": str(self.comp_cur_cb.currentData() or "USD"), "items": items, "rows": rows}
        elif nt == "environment":
            payload["environment_data"] = {
                "env_kind": str(self.env_kind_cb.currentData() or "combined"), "measured_at": self.env_date_ed.text().strip(),
                "station_or_lab": self.env_station_ed.text().strip(), "location_note_id": self.env_loc_cb.currentData(),
                "weather": {"temp_max": self.w_tmax.text().strip(), "temp_min": self.w_tmin.text().strip(), "humidity_pct": self.w_hum.text().strip(), "wind_kmh": self.w_wind.text().strip(), "rain_mm": self.w_rain.text().strip()},
                "water": {"source": self.wa_src.text().strip(), "ph": self.wa_ph.text().strip(), "ec": self.wa_ec.text().strip(), "tds": self.wa_tds.text().strip(), "sar": self.wa_sar.text().strip()},
                "soil": {"texture": self.so_tex.text().strip(), "ph": self.so_ph.text().strip(), "ec": self.so_ec.text().strip(), "om_pct": self.so_om.text().strip(), "npk": self.so_npk.text().strip()},
                "custom_metrics": [{"name": n.text().strip(), "value": v.text().strip(), "unit": u.text().strip(), "ref_limit": r.text().strip()} for _w, n, v, u, r in self._env_metric_rows if n.text().strip()],
            }
        elif nt == "bio":
            ms = [{"name": n.text().strip(), "value": v.text().strip(), "unit": u.text().strip(), "category": c.text().strip(), "note": nt_ed.text().strip()} for _w, n, v, u, c, nt_ed in self._bio_rows if n.text().strip()]
            payload["bio_data"] = {"experiment_code": self.b_code_ed.text().strip(), "replicate": self.b_rep_ed.text().strip(), "species": self.b_sp_ed.text().strip(), "stage": self.b_stage_ed.text().strip(), "template_name": self.bio_tpl_cb.currentText() if self.bio_tpl_cb.currentIndex() > 0 else "", "measurements": ms}
        elif nt == "engineering":
            try:
                ppu = float(self.eng_ppu_ed.text().strip() or 40.0)
            except ValueError:
                ppu = 40.0
            try:
                depth = float(self.eng_depth_ed.text().strip() or 0.0)
            except ValueError:
                depth = 0.0
            payload["engineering_data"] = {"scale_unit": str(self.eng_unit_cb.currentData() or "m"), "pixels_per_unit": ppu, "depth_or_height": depth, "shape_3d": str(self.eng_shape3d_cb.currentData() or "prism"), "sketch": self.eng_canvas.get_sketch_dict()}
        return payload
