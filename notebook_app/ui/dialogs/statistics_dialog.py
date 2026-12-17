"""Detailed narrative statistics dialog presenting notebook insights in structured prose."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from notebook_app import __release_tag__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import NOTE_TYPES, build_qss
from notebook_app.services.note_service import NoteService
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import bidi_text, copy_to_clipboard, install_form_keyboard_nav


def build_narrative_statistics(service: NoteService, i18n: I18n) -> str:
    """Build a clear, structured narrative prose statistics report in the active language."""
    st = service.comprehensive_stats()
    secs = [s for s in service.list_sections() if s.get("accepts_notes")]
    top_secs = sorted(secs, key=lambda x: (-int(x.get("notes_count", 0)), x.get("name", "")))[:5]
    tags = service.list_all_tags()
    total_notes = max(0, int(st.get("notes", 0)))

    type_stat_map = {
        "simple": "simple",
        "contact": "contacts",
        "location": "locations",
        "bookmark": "bookmarks",
        "citation": "citations",
        "procedure": "procedures",
        "appointment": "appointments",
        "meter": "meters",
        "product": "products",
        "comparison": "comparisons",
        "environment": "environments",
        "bio": "bios",
        "engineering": "engineerings",
    }

    if i18n.lang == "ar":
        lines: list[str] = []
        lines.append("أولًا — النظرة العامة على المفكرة:")
        lines.append(
            f"تحتوي مفكرتك حاليًا على {total_notes} ملاحظة موزّعة داخل {st.get('sections', 0)} قسمًا "
            f"و{st.get('categories', 0)} تصنيفًا حاويًا، من بينها {st.get('pinned', 0)} ملاحظة مثبّتة "
            f"و{st.get('general', 0)} ملاحظة عامة بدون وسوم، بينما ترتبط بقية الملاحظات بعدد {st.get('tags', len(tags))} وسمًا مميزًا."
        )
        lines.append("")
        lines.append("ثانيًا — التفاعل والوسائط والمفضلة:")
        lines.append(
            f"سُجّل في المفكرة {st.get('comments', 0)} تعليقًا مدمجًا، و{st.get('images', 0)} صورة مرفقة، "
            f"و{st.get('audio', 0)} تسجيلًا صوتيًا متاحًا للاستماع المتسلسل عبر الراديو الصوتي، "
            f"كما تم تنظيم الملاحظات المختارة داخل {st.get('favorites', 0)} قائمة مفضلة."
        )
        lines.append("")
        lines.append("ثالثًا — توزيع الملاحظات حسب النوع:")
        active_types = []
        for nt in NOTE_TYPES:
            cnt = int(st.get(type_stat_map[nt], 0))
            if cnt > 0:
                pct = (cnt * 100.0 / total_notes) if total_notes else 0.0
                active_types.append(f"• {i18n.t(f'type_filter_{nt}')}: {cnt} ملاحظة ({pct:.1f}%)")
        if active_types:
            lines.extend(active_types)
        else:
            lines.append("• لا توجد ملاحظات مسجّلة حتى الآن.")

        if top_secs:
            lines.append("")
            lines.append("رابعًا — أكثر الأقسام نشاطًا:")
            for idx, sec in enumerate(top_secs, start=1):
                lines.append(f"{idx}. {sec.get('icon', '📁')} {sec['name']} — {sec.get('notes_count', 0)} ملاحظة")

        if tags:
            lines.append("")
            lines.append("خامسًا — أبرز الوسوم المستخدمة:")
            lines.append("، ".join(f"#{t}" for t in tags[:12]))
        return "\n".join(lines)

    # English & other Latin languages
    lines = [
        "1. Workspace Overview:",
        (
            f"Your notebook currently holds {total_notes} notes across {st.get('sections', 0)} active sections "
            f"and {st.get('categories', 0)} parent categories. Out of these, {st.get('pinned', 0)} are pinned "
            f"for quick access, {st.get('general', 0)} have no tags yet, and {st.get('tags', len(tags))} unique "
            f"tags organize your knowledge base."
        ),
        "",
        "2. Collaboration, Media & Favorites:",
        (
            f"Across all notes, you have recorded {st.get('comments', 0)} integrated comments, "
            f"{st.get('images', 0)} attached images, {st.get('audio', 0)} voice clips available in Audio Radio, "
            f"and {st.get('favorites', 0)} curated Favorites lists."
        ),
        "",
        "3. Distribution by Note Type:",
    ]
    active_types = []
    for nt in NOTE_TYPES:
        cnt = int(st.get(type_stat_map[nt], 0))
        if cnt > 0:
            pct = (cnt * 100.0 / total_notes) if total_notes else 0.0
            active_types.append(f"• {i18n.t(f'type_filter_{nt}')}: {cnt} ({pct:.1f}%)")
    lines.extend(active_types or ["• No notes created yet."])

    if top_secs:
        lines.append("")
        lines.append("4. Most Active Sections:")
        for idx, sec in enumerate(top_secs, start=1):
            lines.append(f"{idx}. {sec.get('icon', '📁')} {sec['name']} — {sec.get('notes_count', 0)}")

    if tags:
        lines.append("")
        lines.append("5. Top Hashtags:")
        lines.append(", ".join(f"#{t}" for t in tags[:12]))
    return "\n".join(lines)


class StatisticsDialog(QDialog):
    """Narrative detailed statistics window launched from the bottom status bar."""

    def __init__(
        self,
        service: NoteService,
        i18n: I18n,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(640, 560)
        self.setMinimumSize(480, 440)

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
        tb.set_title(i18n.t("stats_dlg_title"), badge=__release_tag__)
        tb.apply_direction(i18n.is_rtl, close_tip=i18n.t("win_close"))
        slay.addWidget(tb)

        body = QVBoxLayout()
        body.setContentsMargins(20, 12, 20, 18)
        body.setSpacing(12)

        st = service.comprehensive_stats()
        grid = QGridLayout()
        grid.setSpacing(8)
        highlights = [
            ("📝", i18n.t("stat_notes"), st.get("notes", 0)),
            ("📁", i18n.t("stat_sections"), st.get("sections", 0)),
            ("💬", i18n.t("stat_comments"), st.get("comments", 0)),
            ("🎙️", i18n.t("btn_radio").split(" ", 1)[-1], st.get("audio", 0)),
            ("⭐", i18n.t("favorites_title"), st.get("favorites", 0)),
            ("📌", i18n.t("stat_pinned"), st.get("pinned", 0)),
        ]
        for i, (ic, label, val) in enumerate(highlights):
            card = QFrame()
            card.setObjectName("StatsMetricCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(2)
            v_lbl = QLabel(f"{ic}  {val}")
            v_lbl.setObjectName("SectionTitle")
            v_lbl.setAlignment(Qt.AlignCenter)
            l_lbl = QLabel(label)
            l_lbl.setObjectName("PageSubtitle")
            l_lbl.setAlignment(Qt.AlignCenter)
            cl.addWidget(v_lbl)
            cl.addWidget(l_lbl)
            grid.addWidget(card, i // 3, i % 3)
        body.addLayout(grid)

        self.narrative_text = build_narrative_statistics(service, i18n)
        self.report_view = QTextEdit()
        self.report_view.setObjectName("NarrativeStatsText")
        self.report_view.setReadOnly(True)
        opt = self.report_view.document().defaultTextOption()
        opt.setTextDirection(direction)
        opt.setAlignment(Qt.AlignRight | Qt.AlignAbsolute if i18n.is_rtl else Qt.AlignLeft | Qt.AlignAbsolute)
        self.report_view.document().setDefaultTextOption(opt)
        self.report_view.setPlainText(bidi_text(self.narrative_text))
        self.report_view.selectAll()
        self.report_view.setAlignment(Qt.AlignRight | Qt.AlignAbsolute if i18n.is_rtl else Qt.AlignLeft | Qt.AlignAbsolute)
        cur = self.report_view.textCursor()
        cur.movePosition(cur.MoveOperation.Start)
        self.report_view.setTextCursor(cur)
        self.report_view.verticalScrollBar().setValue(0)
        body.addWidget(self.report_view, 1)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_copy = QPushButton(i18n.t("stats_copy_report"))
        self.btn_copy.setObjectName("SecondaryBtn")
        self.btn_copy.setCursor(Qt.PointingHandCursor)
        self.btn_copy.clicked.connect(
            lambda: copy_to_clipboard(self.narrative_text, self.btn_copy, i18n.t("copied_feedback"))
        )
        btns.addWidget(self.btn_copy)
        btns.addStretch(1)
        btn_close = QPushButton(i18n.t("btn_close"))
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        btns.addWidget(btn_close)
        body.addLayout(btns)

        slay.addLayout(body, 1)
        root.addWidget(shell)
        install_form_keyboard_nav(self)
