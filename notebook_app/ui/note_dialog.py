"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Dialogs, Forum Editor & Image Descriptor (`ui/note_dialog.py`)
Includes:
  - ForumEditorToolbar ([b], [i], [u], [quote], [list], [code])
  - ImageMetadataDialog (prompts for People, Objects, Actions & Object Properties with Skip button)
  - SectionEditorDialog, DescriptionEditorDialog, NoteEditorDialog (with max 2 images), NoteRepliesDialog
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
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
from notebook_app.core.theme import build_qss
from notebook_app.services.note_service import (
    AVAILABLE_ICONS,
    MAX_IMAGES_PER_NOTE,
    NOTE_MAX_WORDS,
    NOTE_MIN_WORDS,
    NoteService,
    count_words,
)
from notebook_app.ui.title_bar import MessengerTitleBar


class ForumEditorToolbar(QFrame):
    """Forum-style formatting toolbar that wraps selected text (or inserts tags) in a QTextEdit."""

    def __init__(self, target_edit: QTextEdit, i18n: I18n, parent: QWidget | None = None):
        super().__init__(parent)
        self._edit = target_edit
        self.setObjectName("FilterBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(3)

        tools = [
            ("B", "b", i18n.t("tip_fmt_bold"), True),
            ("I", "i", i18n.t("tip_fmt_italic"), False),
            ("U", "u", i18n.t("tip_fmt_underline"), False),
            ("❝", "quote", i18n.t("tip_fmt_quote"), False),
            ("•≡", "list", i18n.t("tip_fmt_bullet"), False),
            ("</>", "code", i18n.t("tip_fmt_code"), False),
        ]
        for label, tag, tip, is_bold in tools:
            btn = QPushButton(label)
            btn.setObjectName("SecondaryBtn")
            btn.setFixedSize(30, 24)
            btn.setToolTip(tip)
            if is_bold:
                btn.setStyleSheet("font-weight: 900;")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, t=tag: self._wrap_tag(t))
            lay.addWidget(btn)
        lay.addStretch(1)

    def _wrap_tag(self, tag: str) -> None:
        cursor = self._edit.textCursor()
        selected = cursor.selectedText()
        if selected:
            replacement = f"[{tag}]{selected}[/{tag}]"
        else:
            replacement = f"[{tag}][/{tag}]"
        cursor.insertText(replacement)
        self._edit.setFocus()


def _build_icon_combo(i18n: I18n, current_icon: str | None = None, default_icon: str = "📝") -> QComboBox:
    combo = QComboBox()
    combo.setFixedHeight(26)
    seen: list[str] = []
    for ic in (current_icon, *AVAILABLE_ICONS, default_icon):
        if ic and ic.strip() and ic.strip() not in seen:
            seen.append(ic.strip())
    for ic in seen:
        combo.addItem(f"{ic}  {i18n.t('lbl_icon_pick')}", ic)
    target = (current_icon or "").strip() or default_icon
    idx = combo.findData(target)
    combo.setCurrentIndex(max(0, idx))
    return combo


class ImageMetadataDialog(QDialog):
    """
    Asks the user what an attached image contains (`People`, `Objects`, `Actions`)
    and `Properties of each object` inside the image, with a direct `Skip` option.
    """

    def __init__(
        self,
        i18n: I18n,
        existing_meta: dict[str, str] | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.skipped = False
        meta = existing_meta or {}

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(410, 390)
        self.setMinimumSize(340, 340)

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
        tb.set_title(i18n.t("img_meta_dlg_title"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(7)

        hint = QLabel(i18n.t("img_meta_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(hint)

        lbl_c = QLabel(i18n.t("lbl_img_caption"))
        lbl_c.setWordWrap(True)
        lbl_c.setStyleSheet("font-size: 11px; font-weight: 800;")
        lay.addWidget(lbl_c)
        self.caption_ed = QLineEdit(str(meta.get("caption") or ""))
        self.caption_ed.setPlaceholderText(i18n.t("ph_img_caption"))
        lay.addWidget(self.caption_ed)

        lbl_p = QLabel(i18n.t("lbl_img_people"))
        lbl_p.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_p)
        self.people_ed = QLineEdit(str(meta.get("people") or ""))
        self.people_ed.setPlaceholderText(i18n.t("ph_img_people"))
        lay.addWidget(self.people_ed)

        lbl_o = QLabel(i18n.t("lbl_img_objects"))
        lbl_o.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_o)
        self.objects_ed = QLineEdit(str(meta.get("objects") or ""))
        self.objects_ed.setPlaceholderText(i18n.t("ph_img_objects"))
        lay.addWidget(self.objects_ed)

        lbl_a = QLabel(i18n.t("lbl_img_actions"))
        lbl_a.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_a)
        self.actions_ed = QLineEdit(str(meta.get("actions") or ""))
        self.actions_ed.setPlaceholderText(i18n.t("ph_img_actions"))
        lay.addWidget(self.actions_ed)

        lbl_pr = QLabel(i18n.t("lbl_img_props"))
        lbl_pr.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_pr)
        self.props_ed = QLineEdit(str(meta.get("object_properties") or ""))
        self.props_ed.setPlaceholderText(i18n.t("ph_img_props"))
        lay.addWidget(self.props_ed)

        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(6)

        self.btn_skip = QPushButton(i18n.t("btn_skip"))
        self.btn_skip.setObjectName("SecondaryBtn")
        self.btn_skip.setCursor(Qt.PointingHandCursor)
        self.btn_skip.clicked.connect(self.skip_metadata)
        btns.addWidget(self.btn_skip)

        btns.addStretch(1)

        self.btn_save = QPushButton(i18n.t("btn_save"))
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self.accept)
        btns.addWidget(self.btn_save)
        lay.addLayout(btns)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self.caption_ed.setFocus()

    def skip_metadata(self) -> None:
        self.skipped = True
        self.caption_ed.clear()
        self.people_ed.clear()
        self.objects_ed.clear()
        self.actions_ed.clear()
        self.props_ed.clear()
        self.accept()

    def get_metadata(self) -> dict[str, str]:
        if self.skipped:
            return {"caption": "", "people": "", "objects": "", "actions": "", "object_properties": ""}
        return {
            "caption": self.caption_ed.text().strip(),
            "people": self.people_ed.text().strip(),
            "objects": self.objects_ed.text().strip(),
            "actions": self.actions_ed.text().strip(),
            "object_properties": self.props_ed.text().strip(),
        }


class DescriptionEditorDialog(QDialog):
    """Dialog to edit description & icon of a section while keeping order fixed."""

    def __init__(
        self,
        i18n: I18n,
        title_text: str,
        current_description: str = "",
        current_icon: str = "💬",
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(380, 290)
        self.setMinimumSize(320, 240)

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
        tb.set_title(title_text)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        lbl_ic = QLabel(i18n.t("lbl_icon_pick"))
        lbl_ic.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_ic)
        self.icon_combo = _build_icon_combo(i18n, current_icon=current_icon, default_icon="💬")
        lay.addWidget(self.icon_combo)

        lbl = QLabel(i18n.t("desc_lbl"))
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        lay.addWidget(lbl)

        self.desc_ed = QTextEdit()
        self.desc_ed.setPlaceholderText(i18n.t("desc_ph"))
        self.desc_ed.setAcceptRichText(False)
        self.desc_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.desc_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.desc_ed.setPlainText(current_description or "")
        lay.addWidget(self.desc_ed, 1)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        btns.addStretch(1)

        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btn_save = QPushButton(i18n.t("btn_save"))
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self.accept)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self.desc_ed.setFocus()

    def get_description(self) -> str:
        return self.desc_ed.toPlainText().strip()

    def get_icon(self) -> str:
        return str(self.icon_combo.currentData() or "💬")


class SectionEditorDialog(QDialog):
    """Dialog for creating a category or section with icon selection."""

    def __init__(
        self,
        i18n: I18n,
        sections: list[dict[str, Any]],
        default_parent_id: int | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(400, 440)
        self.setMinimumSize(340, 380)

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

        self.title_bar = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        self.title_bar.set_title(i18n.t("sec_dlg_title"))
        self.title_bar.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(self.title_bar)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        lbl_ic = QLabel(i18n.t("lbl_icon_pick"))
        lbl_ic.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_ic)
        self.icon_combo = _build_icon_combo(i18n, current_icon="💬", default_icon="💬")
        lay.addWidget(self.icon_combo)

        lbl_name = QLabel(i18n.t("sec_name_lbl"))
        lbl_name.setWordWrap(True)
        lbl_name.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        lay.addWidget(lbl_name)

        self.name_ed = QLineEdit()
        self.name_ed.setPlaceholderText(i18n.t("sec_name_ph"))
        lay.addWidget(self.name_ed)

        lbl_desc = QLabel(i18n.t("sec_desc_lbl"))
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        lay.addWidget(lbl_desc)

        self.desc_ed = QTextEdit()
        self.desc_ed.setPlaceholderText(i18n.t("sec_desc_ph"))
        self.desc_ed.setAcceptRichText(False)
        self.desc_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.desc_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.desc_ed.setFixedHeight(80)
        lay.addWidget(self.desc_ed)

        lbl_parent = QLabel(i18n.t("sec_parent_lbl"))
        lbl_parent.setWordWrap(True)
        lbl_parent.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_parent)

        self.parent_combo = QComboBox()
        self.parent_combo.addItem(i18n.t("sec_root_option"), None)
        for sec in sections:
            indent = "  " * int(sec.get("depth", 0))
            self.parent_combo.addItem(f"{indent}{sec.get('icon', '💬')} {sec['name']}", int(sec["id"]))
        if default_parent_id is not None:
            idx = self.parent_combo.findData(int(default_parent_id))
            if idx >= 0:
                self.parent_combo.setCurrentIndex(idx)
        lay.addWidget(self.parent_combo)

        self.chk_accepts = QCheckBox(i18n.t("sec_accepts_chk"))
        self.chk_accepts.setChecked(True)
        lay.addWidget(self.chk_accepts)

        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        btns.addStretch(1)

        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btn_save = QPushButton(i18n.t("btn_save"))
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.clicked.connect(self._on_save)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self.name_ed.setFocus()

    def _on_save(self) -> None:
        if not self.name_ed.text().strip():
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_sec_name"))
            return
        self.accept()

    def get_payload(self) -> dict[str, Any]:
        pid = self.parent_combo.currentData()
        accepts = self.chk_accepts.isChecked()
        chosen_ic = str(self.icon_combo.currentData() or ("💬" if accepts else "📁"))
        return {
            "name": self.name_ed.text().strip(),
            "description": self.desc_ed.toPlainText().strip(),
            "parent_id": int(pid) if pid is not None else None,
            "accepts_notes": accepts,
            "icon": chosen_ic,
        }


class NoteEditorDialog(QDialog):
    """Forum-style note editor with icon selector, max-2 images (with semantic metadata) & live 2..250 word counter."""

    def __init__(
        self,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        existing: dict[str, Any] | None = None,
        sections: list[dict[str, Any]] | None = None,
        default_section_id: int | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.theme = theme
        self.scheme = scheme
        self.existing = existing
        self._sections = sections or []
        self._image_specs: list[dict[str, str]] = []
        for im in (existing.get("images") if existing else [])[:MAX_IMAGES_PER_NOTE]:
            if im.get("path"):
                self._image_specs.append({
                    "path": str(im.get("path") or ""),
                    "caption": str(im.get("caption") or ""),
                    "people": str(im.get("people") or ""),
                    "objects": str(im.get("objects") or ""),
                    "actions": str(im.get("actions") or ""),
                    "object_properties": str(im.get("object_properties") or ""),
                })

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(450, 580)
        self.setMinimumSize(360, 460)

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

        self.title_bar = MessengerTitleBar(self, show_max_min=False, show_ontop=False, parent=shell)
        dlg_title = i18n.t("dlg_edit_title") if existing else i18n.t("dlg_add_title")
        self.title_bar.set_title(dlg_title)
        self.title_bar.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(self.title_bar)

        body_lay = QVBoxLayout()
        body_lay.setContentsMargins(12, 10, 12, 12)
        body_lay.setSpacing(6)

        icon_sec_row = QHBoxLayout()
        icon_sec_row.setSpacing(6)

        lbl_ic = QLabel(i18n.t("lbl_icon_pick"))
        lbl_ic.setStyleSheet("font-size: 11px; font-weight: 700;")
        icon_sec_row.addWidget(lbl_ic)
        self.icon_combo = _build_icon_combo(
            i18n,
            current_icon=(existing.get("icon") if existing else "📝"),
            default_icon="📝",
        )
        icon_sec_row.addWidget(self.icon_combo)

        self.section_combo: QComboBox | None = None
        if self._sections:
            self.section_combo = QComboBox()
            self.section_combo.setFixedHeight(26)
            for sec in self._sections:
                indent = "  " * int(sec.get("depth", 0))
                self.section_combo.addItem(f"{indent}{sec.get('icon', '💬')} {sec['name']}", int(sec["id"]))
            chosen_sid = existing.get("section_id") if existing else default_section_id
            if chosen_sid is not None:
                idx = self.section_combo.findData(int(chosen_sid))
                if idx >= 0:
                    self.section_combo.setCurrentIndex(idx)
            icon_sec_row.addWidget(self.section_combo, 1)

        body_lay.addLayout(icon_sec_row)

        lbl_body = QLabel(i18n.t("lbl_body"))
        lbl_body.setWordWrap(True)
        lbl_body.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        body_lay.addWidget(lbl_body)

        self.body_ed = QTextEdit()
        self.body_ed.setPlaceholderText(i18n.t("body_ph"))
        self.body_ed.setAcceptRichText(False)
        self.body_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.body_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        if existing:
            self.body_ed.setPlainText(str(existing.get("body") or ""))
        self.body_ed.textChanged.connect(self._update_word_counter)

        self.fmt_toolbar = ForumEditorToolbar(self.body_ed, i18n, parent=shell)
        body_lay.addWidget(self.fmt_toolbar)
        body_lay.addWidget(self.body_ed, 1)

        self.counter_lbl = QLabel("")
        self.counter_lbl.setObjectName("WordCounter")
        body_lay.addWidget(self.counter_lbl)

        img_hdr = QHBoxLayout()
        img_hdr.setSpacing(6)
        self.lbl_imgs = QLabel(i18n.t("lbl_images"))
        self.lbl_imgs.setWordWrap(True)
        self.lbl_imgs.setStyleSheet("font-size: 11px; font-weight: 700;")
        img_hdr.addWidget(self.lbl_imgs, 1)

        self.btn_add_img = QPushButton(i18n.t("btn_add_image"))
        self.btn_add_img.setObjectName("SecondaryBtn")
        self.btn_add_img.setCursor(Qt.PointingHandCursor)
        self.btn_add_img.clicked.connect(self._on_pick_image)
        img_hdr.addWidget(self.btn_add_img)
        body_lay.addLayout(img_hdr)

        self.img_list_box = QFrame()
        self.img_list_box.setObjectName("FilterBar")
        self._img_lay = QVBoxLayout(self.img_list_box)
        self._img_lay.setContentsMargins(6, 4, 6, 4)
        self._img_lay.setSpacing(4)
        body_lay.addWidget(self.img_list_box)

        lbl_tags = QLabel(i18n.t("lbl_tags"))
        lbl_tags.setWordWrap(True)
        lbl_tags.setStyleSheet("font-size: 11px; font-weight: 700;")
        body_lay.addWidget(lbl_tags)

        self.tags_ed = QLineEdit()
        self.tags_ed.setPlaceholderText(i18n.t("tags_ph"))
        if existing:
            self.tags_ed.setText(str(existing.get("tags") or ""))
        body_lay.addWidget(self.tags_ed)

        self.chk_pinned = QCheckBox(i18n.t("chk_pinned"))
        self.chk_pinned.setChecked(bool(existing.get("is_pinned")) if existing else False)
        body_lay.addWidget(self.chk_pinned)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        btns.addStretch(1)

        btn_cancel = QPushButton(i18n.t("btn_cancel"))
        btn_cancel.setObjectName("SecondaryBtn")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        self.btn_save = QPushButton(i18n.t("btn_save"))
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save)
        btns.addWidget(self.btn_save)
        body_lay.addLayout(btns)

        slay.addLayout(body_lay, 1)
        root.addWidget(shell)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._on_save)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._on_save)
        self._refresh_image_chips()
        self._update_word_counter()
        self.body_ed.setFocus()

    def add_image_spec(
        self,
        p: str,
        prompt_metadata: bool = True,
        preset_meta: dict[str, str] | None = None,
    ) -> None:
        if len(self._image_specs) >= MAX_IMAGES_PER_NOTE:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_max_images"))
            return
        meta = dict(preset_meta or {"caption": "", "people": "", "objects": "", "actions": "", "object_properties": ""})
        if prompt_metadata:
            mdlg = ImageMetadataDialog(
                self.i18n,
                existing_meta=meta,
                theme=self.theme,
                scheme=self.scheme,
                parent=self,
            )
            if mdlg.exec() == ImageMetadataDialog.Accepted:
                meta = mdlg.get_metadata()
        self._image_specs.append({
            "path": str(p),
            "caption": meta.get("caption", ""),
            "people": meta.get("people", ""),
            "objects": meta.get("objects", ""),
            "actions": meta.get("actions", ""),
            "object_properties": meta.get("object_properties", ""),
        })
        self._refresh_image_chips()

    def _on_pick_image(self) -> None:
        if len(self._image_specs) >= MAX_IMAGES_PER_NOTE:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_max_images"))
            return
        p_str, _ = QFileDialog.getOpenFileName(
            self,
            self.i18n.t("btn_add_image"),
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",
        )
        if p_str:
            self.add_image_spec(p_str, prompt_metadata=True)

    def _edit_image_meta_at(self, idx: int) -> None:
        if not (0 <= idx < len(self._image_specs)):
            return
        cur = self._image_specs[idx]
        mdlg = ImageMetadataDialog(
            self.i18n,
            existing_meta=cur,
            theme=self.theme,
            scheme=self.scheme,
            parent=self,
        )
        if mdlg.exec() == ImageMetadataDialog.Accepted:
            m = mdlg.get_metadata()
            cur.update(m)
            self._refresh_image_chips()

    def _remove_image_at(self, idx: int) -> None:
        if 0 <= idx < len(self._image_specs):
            self._image_specs.pop(idx)
            self._refresh_image_chips()

    def _refresh_image_chips(self) -> None:
        while self._img_lay.count():
            item = self._img_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.btn_add_img.setEnabled(len(self._image_specs) < MAX_IMAGES_PER_NOTE)
        for idx, spec in enumerate(self._image_specs):
            row = QHBoxLayout()
            row.setSpacing(4)
            tags_preview = [x for x in (spec.get("people"), spec.get("objects"), spec.get("actions"), spec.get("object_properties")) if x]
            suffix = f" ({', '.join(tags_preview[:3])})" if tags_preview else ""
            lbl = QLabel(f"🖼️ {Path(spec['path']).name}{suffix}")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("font-size: 10.5px; font-weight: 700;")
            row.addWidget(lbl, 1)

            btn_desc = QPushButton(self.i18n.t("btn_edit_img_meta"))
            btn_desc.setObjectName("SecondaryBtn")
            btn_desc.setCursor(Qt.PointingHandCursor)
            btn_desc.clicked.connect(lambda _=False, i=idx: self._edit_image_meta_at(i))
            row.addWidget(btn_desc)

            btn_rm = QPushButton(self.i18n.t("btn_remove_image"))
            btn_rm.setObjectName("DangerBtn")
            btn_rm.setCursor(Qt.PointingHandCursor)
            btn_rm.clicked.connect(lambda _=False, i=idx: self._remove_image_at(i))
            row.addWidget(btn_rm)

            wrap = QWidget()
            wrap.setLayout(row)
            self._img_lay.addWidget(wrap)

    def _update_word_counter(self) -> None:
        n = count_words(self.body_ed.toPlainText())
        valid = NOTE_MIN_WORDS <= n <= NOTE_MAX_WORDS
        self.counter_lbl.setText(self.i18n.t("words_counter", count=n))
        self.counter_lbl.setProperty("valid", "true" if valid else "false")
        self.counter_lbl.style().unpolish(self.counter_lbl)
        self.counter_lbl.style().polish(self.counter_lbl)

    def _on_save(self) -> None:
        if self.section_combo is None or self.section_combo.currentData() is None:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_sec_required"))
            return
        if len(self._image_specs) > MAX_IMAGES_PER_NOTE:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_max_images"))
            return
        n = count_words(self.body_ed.toPlainText())
        if n < NOTE_MIN_WORDS:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_min_words", count=n))
            return
        if n > NOTE_MAX_WORDS:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_max_words", count=n))
            return
        self.accept()

    def get_payload(self) -> dict[str, Any]:
        sid = self.section_combo.currentData() if self.section_combo is not None else None
        return {
            "body": self.body_ed.toPlainText().strip(),
            "tags": self.tags_ed.text().strip(),
            "icon": str(self.icon_combo.currentData() or "📝"),
            "image_paths": [dict(x) for x in self._image_specs[:MAX_IMAGES_PER_NOTE]],
            "is_pinned": self.chk_pinned.isChecked(),
            "is_hidden": False,
            "section_id": int(sid) if sid is not None else None,
        }


class NoteRepliesDialog(QDialog):
    """Forum-style comments/replies thread with icon selector & forum editor."""

    def __init__(
        self,
        service: NoteService,
        note_row: dict[str, Any],
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.note_row = note_row
        self.i18n = i18n
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(450, 560)
        self.setMinimumSize(360, 440)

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
        tb.set_title(i18n.t("replies_dlg_title"))
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(7)

        note_box = QFrame()
        note_box.setObjectName("StickyNoteCard")
        nl = QVBoxLayout(note_box)
        nl.setContentsMargins(8, 6, 8, 6)
        nb = QLabel(f"{note_row.get('icon', '📝')}  {str(note_row.get('body') or '')}")
        nb.setWordWrap(True)
        nl.addWidget(nb)
        lay.addWidget(note_box)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._host = QWidget()
        self._v = QVBoxLayout(self._host)
        self._v.setContentsMargins(2, 2, 2, 2)
        self._v.setSpacing(6)
        self.scroll.setWidget(self._host)
        lay.addWidget(self.scroll, 1)

        lbl_rep = QLabel(i18n.t("replies_lbl"))
        lbl_rep.setWordWrap(True)
        lbl_rep.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl_rep)

        self.reply_ed = QTextEdit()
        self.reply_ed.setPlaceholderText(i18n.t("replies_ph"))
        self.reply_ed.setAcceptRichText(False)
        self.reply_ed.setLineWrapMode(QTextEdit.WidgetWidth)
        self.reply_ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.reply_ed.setFixedHeight(75)

        self.reply_toolbar = ForumEditorToolbar(self.reply_ed, i18n, parent=shell)
        lay.addWidget(self.reply_toolbar)
        lay.addWidget(self.reply_ed)

        in_row = QHBoxLayout()
        in_row.setSpacing(5)
        self.reply_icon_combo = _build_icon_combo(i18n, current_icon="💬", default_icon="💬")
        in_row.addWidget(self.reply_icon_combo)

        btn_post = QPushButton(i18n.t("btn_add_reply"))
        btn_post.setCursor(Qt.PointingHandCursor)
        btn_post.clicked.connect(self._on_post)
        in_row.addWidget(btn_post)
        lay.addLayout(in_row)

        btn_close = QPushButton(i18n.t("btn_close"))
        btn_close.setObjectName("SecondaryBtn")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, 0, Qt.AlignRight)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self._reload_replies()

    def _reload_replies(self) -> None:
        while self._v.count():
            item = self._v.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        comments = self.service.list_comments(int(self.note_row["id"]))
        if not comments:
            empty = QLabel(self.i18n.t("no_replies"))
            empty.setWordWrap(True)
            self._v.addWidget(empty)
        else:
            for c in comments:
                card = QFrame()
                card.setObjectName("ForumSectionCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(3)

                top = QHBoxLayout()
                c_icon = c.get("icon") or "💬"
                dt_lbl = QLabel(f"{c_icon} #{c['id']}  •  {c['updated_at']}")
                dt_lbl.setObjectName("LatestNoteDate")
                top.addWidget(dt_lbl, 1)

                b_del = QPushButton("✕")
                b_del.setObjectName("DangerBtn")
                b_del.setFixedSize(22, 20)
                b_del.clicked.connect(lambda _=False, cid=int(c["id"]): self._on_del_reply(cid))
                top.addWidget(b_del)
                cl.addLayout(top)

                body_lbl = QLabel(str(c["body"] or ""))
                body_lbl.setWordWrap(True)
                cl.addWidget(body_lbl)
                self._v.addWidget(card)
        self._v.addStretch(1)

    def _on_post(self) -> None:
        txt = self.reply_ed.toPlainText().strip()
        if not txt:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_empty_reply"))
            return
        ic = str(self.reply_icon_combo.currentData() or "💬")
        self.service.add_comment(int(self.note_row["id"]), txt, icon=ic)
        self.reply_ed.clear()
        self._reload_replies()

    def _on_del_reply(self, comment_id: int) -> None:
        self.service.delete_comment(comment_id)
        self._reload_replies()