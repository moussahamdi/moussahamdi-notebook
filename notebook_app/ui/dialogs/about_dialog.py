"""About dialog displaying version, website, license, and SQLite path."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from notebook_app import __author__, __full_title__, __license__, __release_tag__, __website__, __website_display__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.components.title_bar import MessengerTitleBar, apply_brand_logo, make_window_shell

class AboutDialog(QDialog):
    """Rounded About window for MOUSSAHAMDI Notebook 1.3.0 Gold."""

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
        self.resize(460, 460)
        self.setMinimumSize(400, 420)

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
        tb.set_title(i18n.t("about_title"), badge=__release_tag__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        body = QVBoxLayout()
        body.setContentsMargins(22, 10, 22, 20)
        body.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        icon_lbl = QLabel()
        apply_brand_logo(icon_lbl, 56, "BrandMarkLarge")
        hdr.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel(__full_title__)
        t_lbl.setWordWrap(True)
        t_lbl.setObjectName("PageTitle")
        sub_lbl = QLabel(i18n.t("about_free_badge"))
        sub_lbl.setWordWrap(True)
        sub_lbl.setObjectName("PanelTitle")
        title_col.addWidget(t_lbl)
        title_col.addWidget(sub_lbl)
        hdr.addLayout(title_col, 1)
        body.addLayout(hdr)

        desc = QLabel(i18n.t("about_desc"))
        desc.setWordWrap(True)
        desc.setObjectName("SectionDesc")
        body.addWidget(desc)

        btn_web = QPushButton(f"🌐  {__website_display__}")
        btn_web.setCursor(Qt.PointingHandCursor)
        btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__website__)))
        body.addWidget(btn_web)

        data_box = QFrame()
        data_box.setObjectName("StickyNoteCard")
        dl = QVBoxLayout(data_box)
        dl.setContentsMargins(14, 10, 14, 10)
        dl.setSpacing(4)
        db_hdr = QLabel(i18n.t("about_data_lbl"))
        db_hdr.setObjectName("FieldLabel")
        db_val = QLabel(str(self.db_path))
        db_val.setWordWrap(True)
        db_val.setTextInteractionFlags(Qt.TextSelectableByMouse)
        db_val.setObjectName("MetaLine")
        dl.addWidget(db_hdr)
        dl.addWidget(db_val)
        body.addWidget(data_box)

        foot = QLabel(f"© {__author__}  •  {__license__}")
        foot.setWordWrap(True)
        foot.setObjectName("PageSubtitle")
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
