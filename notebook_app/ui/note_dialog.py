"""
Standalone Smart Notebook — Focused Zero-Radius Add/Edit Note Dialog (`ui/note_dialog.py`)
Enforces the exact Notebook rules:
  - NO Title field — direct note body ONLY (`2..250 words`) with live word counter.
  - Optional tags (empty = General Note).
  - Pin (`📌`) and Hidden (`👁️`) checkboxes.
  - `Ctrl+Enter` saves immediately.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.note_service import NOTE_MAX_WORDS, NOTE_MIN_WORDS, count_words
from notebook_app.ui.title_bar import MessengerTitleBar


class NoteEditorDialog(QDialog):
    """Compact sharp-cornered sticky note editor with live 2..250 word counter."""

    def __init__(
        self,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        existing: dict[str, Any] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.existing = existing
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(360, 400)
        self.setMinimumSize(320, 350)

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
        body_lay.setSpacing(8)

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
        body_lay.addWidget(self.body_ed, 1)

        self.counter_lbl = QLabel("")
        self.counter_lbl.setObjectName("WordCounter")
        body_lay.addWidget(self.counter_lbl)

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

        self.chk_hidden = QCheckBox(i18n.t("chk_hidden"))
        self.chk_hidden.setChecked(bool(existing.get("is_hidden")) if existing else False)
        body_lay.addWidget(self.chk_hidden)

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
        self._update_word_counter()
        self.body_ed.setFocus()

    def _update_word_counter(self) -> None:
        n = count_words(self.body_ed.toPlainText())
        valid = NOTE_MIN_WORDS <= n <= NOTE_MAX_WORDS
        self.counter_lbl.setText(self.i18n.t("words_counter", count=n))
        self.counter_lbl.setProperty("valid", "true" if valid else "false")
        self.counter_lbl.style().unpolish(self.counter_lbl)
        self.counter_lbl.style().polish(self.counter_lbl)

    def _on_save(self) -> None:
        n = count_words(self.body_ed.toPlainText())
        if n < NOTE_MIN_WORDS:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_min_words", count=n))
            return
        if n > NOTE_MAX_WORDS:
            QMessageBox.warning(self, self.i18n.t("err_title"), self.i18n.t("err_max_words", count=n))
            return
        self.accept()

    def get_payload(self) -> dict[str, Any]:
        return {
            "body": self.body_ed.toPlainText().strip(),
            "tags": self.tags_ed.text().strip(),
            "is_pinned": self.chk_pinned.isChecked(),
            "is_hidden": self.chk_hidden.isChecked(),
        }
