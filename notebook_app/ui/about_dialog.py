"""
MOUSSAHAMDI Notebook 1.0.0 Gold — Zero-Radius About Dialog (`ui/about_dialog.py`)
Displays official Gold release branding, Freeware license, clickable www.moussahamdi.com link,
and direct access to the local SQLite database folder.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from notebook_app import (
    __author__,
    __full_title__,
    __license__,
    __website__,
    __website_display__,
)
from notebook_app.core.database import get_asset_path
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.title_bar import MessengerTitleBar


class AboutDialog(QDialog):
    """Sharp-cornered About window for MOUSSAHAMDI Notebook 1.0.0 Gold."""

    def __init__(
        self,
        i18n: I18n,
        db_path: Path,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.i18n = i18n
        self.db_path = db_path
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(350, 355)
        self.setMinimumSize(320, 320)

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
        tb.set_title(i18n.t("about_title"), badge="1.0.0 Gold")
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        body = QVBoxLayout()
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(9)

        # App Icon + Title Header
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        icon_lbl = QLabel()
        icon_path = get_asset_path("icon.png")
        if icon_path.exists():
            pm = QPixmap(str(icon_path)).scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            icon_lbl.setPixmap(pm)
        else:
            icon_lbl.setText("📝")
            icon_lbl.setStyleSheet("font-size: 36px;")
        icon_lbl.setFixedSize(54, 54)
        hdr.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel(__full_title__)
        t_lbl.setWordWrap(True)
        t_lbl.setStyleSheet("font-size: 14px; font-weight: 800;")
        sub_lbl = QLabel(i18n.t("about_free_badge"))
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        title_col.addWidget(t_lbl)
        title_col.addWidget(sub_lbl)
        hdr.addLayout(title_col, 1)
        body.addLayout(hdr)

        desc = QLabel(i18n.t("about_desc"))
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 12px;")
        body.addWidget(desc)

        # Official Website Link Button
        btn_web = QPushButton(f"🌐  {__website_display__}")
        btn_web.setCursor(Qt.PointingHandCursor)
        btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__website__)))
        body.addWidget(btn_web)

        # Data Directory Info + Open Folder Button
        data_box = QFrame()
        data_box.setObjectName("StickyNoteCard")
        dl = QVBoxLayout(data_box)
        dl.setContentsMargins(9, 7, 9, 7)
        dl.setSpacing(4)
        db_hdr = QLabel(i18n.t("about_data_lbl"))
        db_hdr.setStyleSheet("font-size: 11px; font-weight: 800;")
        db_val = QLabel(str(self.db_path))
        db_val.setWordWrap(True)
        db_val.setTextInteractionFlags(Qt.TextSelectableByMouse)
        db_val.setStyleSheet("font-size: 10.5px;")
        dl.addWidget(db_hdr)
        dl.addWidget(db_val)
        body.addWidget(data_box)

        foot = QLabel(f"© {__author__}  •  {__license__}")
        foot.setWordWrap(True)
        foot.setStyleSheet("font-size: 11px; font-weight: 600;")
        body.addWidget(foot)

        body.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        btn_open_dir = QPushButton(i18n.t("about_open_data"))
        btn_open_dir.setObjectName("SecondaryBtn")
        btn_open_dir.setCursor(Qt.PointingHandCursor)
        btn_open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.db_path.parent))))
        btns.addWidget(btn_open_dir)
        btns.addStretch(1)
        btn_ok = QPushButton(i18n.t("btn_close"))
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)
        body.addLayout(btns)

        slay.addLayout(body, 1)
        root.addWidget(shell)
