"""About, Program Info & Built-in User Guide dialog for MOUSSAHAMDI Notebook 1.6.5 Gold."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from notebook_app import (
    __author__,
    __full_title__,
    __license__,
    __release_tag__,
    __website__,
    __website_display__,
)
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.ui.components.title_bar import MessengerTitleBar, apply_brand_logo, make_window_shell
from notebook_app.ui.components.widgets import install_form_keyboard_nav


def _user_guide_text(lang: str) -> str:
    if lang == "ar":
        return (
            "1. الملاحظات الصوتية كأول خيار (سهلة أيضاً لغير القارئين والكتّاب)\n"
            "• اضغط زر الميكروفون (🎙️) في الشريط العلوي أو القائمة الجانبية أو بطاقة البداية.\n"
            "• اضغط الزر الأخضر الكبير للتسجيل مباشرةً دون كتابة أي كلمة، ثم اضغط إيقاف للحفظ فوراً.\n"
            "• يحصل كل تسجيل صوتي تلقائياً على أيقونة مرئية عشوائية مميزة (مثل 🚜 🌻 🔑 🐑 ☀️ 💧) لسهولة التعرّف والوصول، ويمكن تغييرها بزر النرد (🎲).\n\n"
            "2. الأنواع الـ 13 من الملاحظات والأقسام والتقويم\n"
            "• يدعم البرنامج: الملاحظة البسيطة، جهات الاتصال، المواقع والخرائط، الروابط، الاقتباسات، الإجراءات والخطوات، المواعيد مع تقويم بـ 6 طرق عرض، العدادات، المنتجات والأسعار، المقارنات، البيئة والطقس، التجارب الحيوية، والكروكي الهندسي 2D/3D.\n"
            "• نظّم ملاحظاتك في أقسام رئيسية وفرعية ومجلدات المفضلة مع بحث فوري ووسوم مقترحة.\n\n"
            "3. التبادل والمزامنة اللاسلكية (بدون إنترنت — جوال ⇄ جوال ⇄ كمبيوتر)\n"
            "• اربط الأجهزة على نفس شبكة Wi-Fi أو نقطة اتصال (Hotspot).\n"
            "• في الجهاز المستقبِل: افتح نافذة المزامنة (🔄) واضغط «تشغيل استقبال الملاحظات لاسلكياً».\n"
            "• في الجهاز المُرسِل: اضغط زر (📡) على أي ملاحظة صوتية أو نصية أو من نافذة المزامنة، واختر الجهاز القريب أو أدخل عنوان الـ IP لإرسال ملاحظات محددة أو عمل مزامنة شاملة بالاتجاهين.\n\n"
            "4. المزامنة عبر كابل USB أو المجلد المشترك\n"
            "• من تبويب (🔌 كابل USB / مجلد) داخل نافذة المزامنة يمكنك المزامنة السريعة بالاتجاهين مع نسخة الموبايل بضغطة واحدة مع نسخة احتياطية تلقائية.\n\n"
            "5. اللغات الـ 10 والسمات الـ 12\n"
            "• من قائمة الإعدادات (⚙️) يمكنك التبديل بين 10 لغات (العربية، الإنجليزية، الفرنسية، الإسبانية، الألمانية، الإيطالية، الصينية، اليابانية، الروسية، التركية) و12 سمة مريحة للعين.\n\n"
            f"6. الموقع الرسمي والتحديثات والدعم\n"
            f"• هذا البرنامج مجاني ومفتوح المصدر بالكامل (رخصة MIT) — هدية للعالم من موسى حمدي.\n"
            f"• الموقع الشخصي الرسمي للتحميل والتحديثات والأدلة: {__website__}"
        )
    return (
        "1. Voice-First Notes with Random Visual Icons (Accessible for Non-Readers)\n"
        "• Click the Microphone button (🎙️) in the title bar, sidebar, or Home banner.\n"
        "• Tap the large green button to record immediately with zero typing, then tap Stop to save.\n"
        "• Every voice note automatically receives a distinct everyday picture icon (e.g. 🚜 🌻 🔑 🐑 ☀️ 💧) for instant visual recognition; click 🎲 to pick another icon anytime.\n\n"
        "2. 13 Specialized Note Types, Sections & 6-View Calendar\n"
        "• Create Simple Notes, Contacts, Satellite Map Locations, Bookmarks, Citations, Timed Procedures, Appointments (6-view Calendar), Meters, Products, Comparisons, Environment (Weather/Water/Soil), Bio Trials, and 2D/3D Engineering Sketches.\n"
        "• Organize with nested sections, Favorites folders, instant title-bar search, and 200 localized suggested tags.\n\n"
        "3. Offline Wireless Note Exchange & Sync (Phone ⇄ Phone ⇄ Desktop)\n"
        "• Connect devices to the same Wi-Fi network or a phone Hotspot (no internet needed).\n"
        "• On the receiver: click Sync (🔄) and turn ON 'Start Wireless Receiver'.\n"
        "• On the sender: click 📡 on any note or voice clip (or open Sync 🔄), select the nearby device or enter its IP to send specific notes or run a full two-way sync.\n\n"
        "4. Direct USB Cable (ADB) & Shared Folder Sync\n"
        "• Use the USB tab in Sync (🔄) for 1-click offline two-way sync with automatic pre-sync backups.\n\n"
        "5. 10 Languages & 12 Themes\n"
        "• Open Settings (⚙️) to switch between 10 languages (Arabic RTL, English, French, Spanish, German, Italian, Chinese, Japanese, Russian, Turkish) and 12 WCAG themes.\n\n"
        f"6. Official Website, Updates & Open Source\n"
        f"• 100% Free & Open Source (MIT License) — A gift to the world by {__author__}.\n"
        f"• Official Personal Website & Downloads: {__website__}"
    )


class AboutDialog(QDialog):
    """Rounded About, Program Info & User Guide window for MOUSSAHAMDI Notebook 1.6.5 Gold."""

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
        is_ar = i18n.lang == "ar"

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(580, 560)
        self.setMinimumSize(460, 460)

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
        body.setContentsMargins(18, 10, 18, 16)
        body.setSpacing(10)

        tabs = QTabWidget()
        tabs.addTab(
            self._build_about_tab(i18n, is_ar),
            "ℹ️ حول البرنامج ومعلوماته" if is_ar else "ℹ️ About & Program Info",
        )
        tabs.addTab(
            self._build_guide_tab(i18n, is_ar),
            "📖 دليل الاستخدام" if is_ar else "📖 User Guide",
        )
        body.addWidget(tabs, 1)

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
        install_form_keyboard_nav(self)

    def _build_about_tab(self, i18n: I18n, is_ar: bool) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(10)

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
        lay.addLayout(hdr)

        desc = QLabel(i18n.t("about_desc"))
        desc.setWordWrap(True)
        desc.setObjectName("SectionDesc")
        lay.addWidget(desc)

        info_box = QFrame()
        info_box.setObjectName("StickyNoteCard")
        il = QVBoxLayout(info_box)
        il.setContentsMargins(14, 10, 14, 10)
        il.setSpacing(5)
        info_hdr = QLabel("معلومات عن البرنامج" if is_ar else "Program Information")
        info_hdr.setObjectName("FieldLabel")
        info_lines = (
            f"• المؤلف والمطوّر: {__author__}\n"
            f"• الموقع الشخصي الرسمي: {__website__}\n"
            f"• الإصدار: {__release_tag__}  |  الترخيص: {__license__}\n"
            "• اللغات: 10 لغات كاملة (العربية، الإنجليزية، الفرنسية، الإسبانية، الألمانية، الإيطالية، الصينية، اليابانية، الروسية، التركية)\n"
            "• المزايا الأساسية: الملاحظات الصوتية كأول خيار بأيقونات مرئية عشوائية، 13 نوعاً من الملاحظات، التبادل اللاسلكي ومزامنة USB بدون إنترنت."
            if is_ar
            else f"• Author & Developer: {__author__}\n"
            f"• Official Personal Website: {__website__}\n"
            f"• Release: {__release_tag__}  |  License: {__license__}\n"
            "• Languages: 10 languages (Arabic RTL, English, French, Spanish, German, Italian, Chinese, Japanese, Russian, Turkish)\n"
            "• Core Features: Voice-First random picture icons, 13 specialized note types, offline Wi-Fi/Hotspot wireless exchange & USB sync."
        )
        info_val = QLabel(info_lines)
        info_val.setWordWrap(True)
        info_val.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info_val.setObjectName("MetaLine")
        il.addWidget(info_hdr)
        il.addWidget(info_val)
        lay.addWidget(info_box)

        btn_web = QPushButton(f"🌐  {__website_display__}  ({__website__})")
        btn_web.setFixedHeight(38)
        btn_web.setCursor(Qt.PointingHandCursor)
        btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__website__)))
        lay.addWidget(btn_web)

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
        lay.addWidget(data_box)

        foot = QLabel(f"© {__author__}  •  {__website_display__}  •  {__license__}")
        foot.setWordWrap(True)
        foot.setObjectName("PageSubtitle")
        lay.addWidget(foot)
        lay.addStretch(1)
        return w

    def _build_guide_tab(self, i18n: I18n, is_ar: bool) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(6, 4, 6, 8)
        il.setSpacing(10)

        guide_lbl = QLabel(_user_guide_text(i18n.lang))
        guide_lbl.setWordWrap(True)
        guide_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        guide_lbl.setAlignment((Qt.AlignRight if i18n.is_rtl else Qt.AlignLeft) | Qt.AlignTop)
        guide_lbl.setObjectName("StickyBody")
        il.addWidget(guide_lbl)
        il.addStretch(1)
        sc.setWidget(inner)
        outer.addWidget(sc, 1)

        btn_site = QPushButton(
            f"🌐  زيارة الموقع الشخصي الرسمي: {__website_display__}"
            if is_ar
            else f"🌐  Visit Official Website: {__website_display__}"
        )
        btn_site.setFixedHeight(38)
        btn_site.setCursor(Qt.PointingHandCursor)
        btn_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(__website__)))
        outer.addWidget(btn_site)
        return w
