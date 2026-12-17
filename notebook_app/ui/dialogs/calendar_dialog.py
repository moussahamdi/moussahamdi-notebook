"""6-View Calendar & Appointments dialog (Year, Month, 2-Weeks, Week, Day, Hours)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
from typing import Any

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from notebook_app import __version__
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import build_qss
from notebook_app.services.note_service import NoteService
from notebook_app.services.validators import SUPPORTED_CALENDAR_VIEWS
from notebook_app.ui.components.title_bar import MessengerTitleBar, make_window_shell
from notebook_app.ui.components.widgets import ClickableFrame, FlowLayout, bidi_text, install_form_keyboard_nav, make_empty_state, range_arrow

_AR_MONTHS: tuple[str, ...] = (
    "",
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
)
_AR_WEEKDAYS_SHORT: tuple[str, ...] = ("س", "ح", "ن", "ث", "ر", "خ", "ج")
_EN_WEEKDAYS_SHORT: tuple[str, ...] = ("Sa", "Su", "Mo", "Tu", "We", "Th", "Fr")


class CalendarDialog(QDialog):
    """Rounded 6-view Calendar dialog (Year with 365/366 days, Month, 2-Weeks, Week, Day, Hours)."""

    note_selected = Signal(dict)
    new_appointment_requested = Signal(str)

    def __init__(
        self,
        service: NoteService,
        i18n: I18n,
        initial_view: str = "month",
        anchor_date: date | None = None,
        theme: str = "light",
        scheme: str = "emerald",
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.i18n = i18n
        self.view_mode: str = initial_view if initial_view in SUPPORTED_CALENDAR_VIEWS else "month"
        self.anchor_date: date = anchor_date or datetime.now(timezone.utc).date()
        self._appts_cache: list[dict[str, Any]] = []
        self._year_day_buttons: list[QPushButton] = []

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(900, 740)
        self.setMinimumSize(560, 560)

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

        tb = MessengerTitleBar(self, show_max_min=True, show_ontop=False, parent=shell)
        tb.set_title(i18n.t("calendar_title"), badge=__version__)
        tb.apply_direction(
            i18n.is_rtl,
            min_tip=i18n.t("win_min"),
            max_tip=i18n.t("win_max"),
            close_tip=i18n.t("win_close"),
        )
        slay.addWidget(tb)

        lay = QVBoxLayout()
        lay.setContentsMargins(18, 6, 18, 16)
        lay.setSpacing(12)

        views_host = QWidget()
        views_row = FlowLayout(views_host, margin=0, h_spacing=6, v_spacing=6)
        self._view_btns: dict[str, QPushButton] = {}
        for vkey in SUPPORTED_CALENDAR_VIEWS:
            b = QPushButton(i18n.t(f"cal_view_{vkey}"))
            b.setObjectName("ToggleChip")
            b.setCheckable(True)
            b.setChecked(vkey == self.view_mode)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, vk=vkey: self.set_view_mode(vk))
            self._view_btns[vkey] = b
            views_row.addWidget(b)
        lay.addWidget(views_host)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)

        btn_prev = QPushButton(i18n.t("cal_btn_prev"))
        btn_prev.setObjectName("SecondaryBtn")
        btn_prev.setCursor(Qt.PointingHandCursor)
        btn_prev.clicked.connect(lambda: self._step_period(-1))
        nav_row.addWidget(btn_prev)

        btn_today = QPushButton(i18n.t("cal_btn_today"))
        btn_today.setObjectName("SecondaryBtn")
        btn_today.setCursor(Qt.PointingHandCursor)
        btn_today.clicked.connect(self._go_today)
        nav_row.addWidget(btn_today)

        btn_next = QPushButton(i18n.t("cal_btn_next"))
        btn_next.setObjectName("SecondaryBtn")
        btn_next.setCursor(Qt.PointingHandCursor)
        btn_next.clicked.connect(lambda: self._step_period(1))
        nav_row.addWidget(btn_next)

        self.period_lbl = QLabel("")
        self.period_lbl.setObjectName("CalPeriod")
        self.period_lbl.setAlignment(Qt.AlignCenter)
        self.period_lbl.setWordWrap(True)
        nav_row.addWidget(self.period_lbl, 1)

        btn_new = QPushButton(i18n.t("cal_btn_new_appt"))
        btn_new.setCursor(Qt.PointingHandCursor)
        btn_new.clicked.connect(self._on_request_new_appt)
        nav_row.addWidget(btn_new)
        lay.addLayout(nav_row)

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

        btn_close = QPushButton(i18n.t("btn_close"))
        btn_close.setObjectName("SecondaryBtn")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, 0, Qt.AlignRight)

        slay.addLayout(lay, 1)
        root.addWidget(shell)
        self._kb_nav = install_form_keyboard_nav(self, scroll_area=self.scroll)
        self.reload()

    def set_view_mode(self, mode: str) -> None:
        if mode not in SUPPORTED_CALENDAR_VIEWS:
            return
        self.view_mode = mode
        for k, b in self._view_btns.items():
            b.setChecked(k == mode)
        self.reload()

    def _go_today(self) -> None:
        self.anchor_date = datetime.now(timezone.utc).date()
        self.reload()

    def _step_period(self, delta: int) -> None:
        d = self.anchor_date
        if self.view_mode == "year":
            self.anchor_date = date(max(1970, min(2100, d.year + delta)), d.month, 1)
        elif self.view_mode == "month":
            m = d.month + delta
            y = d.year
            if m < 1:
                m, y = 12, y - 1
            elif m > 12:
                m, y = 1, y + 1
            self.anchor_date = date(y, m, 1)
        elif self.view_mode == "two_weeks":
            self.anchor_date = d + timedelta(days=14 * delta)
        elif self.view_mode == "week":
            self.anchor_date = d + timedelta(days=7 * delta)
        else:
            self.anchor_date = d + timedelta(days=delta)
        self.reload()

    def _on_request_new_appt(self) -> None:
        self.new_appointment_requested.emit(self.anchor_date.isoformat())
        self.accept()

    def _open_appointment_note(self, appt_row: dict[str, Any]) -> None:
        self.note_selected.emit(appt_row)
        self.accept()

    def _clear_body(self) -> None:
        while self._v.count():
            item = self._v.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _day_range_utc(self, d0: date, d1: date) -> tuple[datetime, datetime]:
        return (
            datetime(d0.year, d0.month, d0.day, 0, 0, 0, tzinfo=timezone.utc),
            datetime(d1.year, d1.month, d1.day, 23, 59, 59, tzinfo=timezone.utc),
        )

    def _make_appt_button(self, row: dict[str, Any], show_time: bool = True, compact: bool = False) -> QPushButton:
        ad = row.get("appointment_data") or {}
        title = str(ad.get("linked_note_title") or row.get("plain_body") or "")
        if compact and len(title) > 14:
            title = title[:13] + "…"
        t_part = "" if ad.get("is_all_day") else f"{ad.get('start_time', '')} "
        prefix = t_part if show_time else ""
        btn = QPushButton(f"{prefix}{title}" if compact else f"📅 {prefix}{title}")
        btn.setObjectName("CalApptChip")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(f"{ad.get('start_display', '')} {range_arrow(self.i18n.is_rtl)} {ad.get('end_display', '')}\n📁 {row.get('section_name', '')}")
        btn.clicked.connect(lambda _=False, r=row: self._open_appointment_note(r))
        return btn

    def appointment_count(self) -> int:
        return len(self._appts_cache)

    def _month_label(self, month: int) -> str:
        if self.i18n.is_rtl and 1 <= month <= 12:
            return _AR_MONTHS[month]
        if 1 <= month <= 12:
            if self.i18n.lang != "en":
                loc_name = QLocale(self.i18n.lang).monthName(month, QLocale.LongFormat)
                if loc_name:
                    return loc_name
            return calendar.month_name[month]
        return ""

    @staticmethod
    def _appt_dates_in_range(row: dict[str, Any], range_start: date, range_end: date) -> list[date]:
        ad = row.get("appointment_data") or {}
        s_raw = str(ad.get("start_date") or str(ad.get("start_at") or "")[:10])
        e_raw = str(ad.get("end_at") or "")[:10] or s_raw
        try:
            sd = date.fromisoformat(s_raw[:10])
        except ValueError:
            return []
        try:
            ed = date.fromisoformat(e_raw[:10])
        except ValueError:
            ed = sd
        if ed < sd:
            ed = sd
        lo = max(range_start, sd)
        hi = min(range_end, ed)
        if hi < lo:
            return []
        days: list[date] = []
        cur = lo
        while cur <= hi:
            days.append(cur)
            cur += timedelta(days=1)
        return days

    def _weekday_headers(self) -> tuple[str, ...]:
        return _AR_WEEKDAYS_SHORT if self.i18n.is_rtl else _EN_WEEKDAYS_SHORT

    def reload(self) -> None:
        self._clear_body()
        self._year_day_buttons = []
        d = self.anchor_date

        if self.view_mode == "year":
            self._render_year_view(d)
        elif self.view_mode == "month":
            self._render_month_view(d)
        elif self.view_mode == "two_weeks":
            self._render_multi_day_grid(d, num_days=14)
        elif self.view_mode == "week":
            self._render_week_view(d)
        elif self.view_mode == "day":
            self._render_day_view(d)
        else:
            self._render_hours_view(d)

        self._v.addStretch(1)
        if getattr(self, "_kb_nav", None) is not None:
            self._kb_nav.refresh()

    def _render_year_view(self, d: date) -> None:
        days_in_year = 366 if calendar.isleap(d.year) else 365
        s_dt, e_dt = self._day_range_utc(date(d.year, 1, 1), date(d.year, 12, 31))
        appts = self.service.list_appointments_in_range(s_dt, e_dt)
        self._appts_cache = appts

        days_word = "يوم" if self.i18n.is_rtl else "days"
        self.period_lbl.setText(
            f"📅 {d.year}  •  {days_in_year} {days_word}  •  {self.i18n.t('cal_appt_count', count=len(appts))}"
        )

        by_day: dict[str, list[dict[str, Any]]] = {}
        by_month: dict[int, list[dict[str, Any]]] = {m: [] for m in range(1, 13)}
        yr_start, yr_end = date(d.year, 1, 1), date(d.year, 12, 31)
        for r in appts:
            months_seen: set[int] = set()
            for day_item in self._appt_dates_in_range(r, yr_start, yr_end):
                by_day.setdefault(day_item.isoformat(), []).append(r)
                if day_item.month not in months_seen:
                    months_seen.add(day_item.month)
                    by_month[day_item.month].append(r)

        today_d = datetime.now(timezone.utc).date()
        cal = calendar.Calendar(firstweekday=5)
        wd_headers = self._weekday_headers()

        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        for m in range(1, 13):
            card = QFrame()
            card.setObjectName("ForumSectionCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 10, 10, 10)
            cl.setSpacing(6)

            m_cnt = len(by_month[m])
            m_title = f"{m:02d} • {self._month_label(m)}" + (f" ({m_cnt})" if m_cnt else "")
            btn_m = QPushButton(m_title)
            btn_m.setObjectName("SecondaryBtn")
            btn_m.setFixedHeight(32)
            btn_m.setCursor(Qt.PointingHandCursor)
            btn_m.clicked.connect(lambda _=False, month_i=m: self._jump_to_month(d.year, month_i))
            cl.addWidget(btn_m)

            days_grid = QGridLayout()
            days_grid.setContentsMargins(0, 0, 0, 0)
            days_grid.setSpacing(3)
            for col in range(7):
                days_grid.setColumnStretch(col, 1)

            for c_idx, wd in enumerate(wd_headers):
                hl = QLabel(wd)
                hl.setAlignment(Qt.AlignCenter)
                hl.setObjectName("CalWeekday")
                days_grid.addWidget(hl, 0, c_idx)

            weeks = cal.monthdatescalendar(d.year, m)
            for r_idx, wk in enumerate(weeks, start=1):
                for c_idx, day_dt in enumerate(wk):
                    if day_dt.month != m:
                        spacer = QLabel("")
                        spacer.setFixedHeight(26)
                        days_grid.addWidget(spacer, r_idx, c_idx)
                        continue

                    iso = day_dt.isoformat()
                    day_appts = by_day.get(iso, [])
                    btn_day = QPushButton(str(day_dt.day))
                    btn_day.setObjectName("CalDayBtn")
                    btn_day.setFixedHeight(26)
                    btn_day.setCursor(Qt.PointingHandCursor)
                    btn_day.setProperty("busy", "true" if day_appts else "false")
                    btn_day.setProperty("today", "true" if day_dt == today_d else "false")
                    if day_appts:
                        tip_lines = [iso]
                        for ar in day_appts[:5]:
                            ad = ar.get("appointment_data") or {}
                            t_lbl = ad.get("linked_note_title") or ar.get("plain_body") or ""
                            tip_lines.append(f"• {ad.get('start_time', '')} {t_lbl}")
                        btn_day.setToolTip("\n".join(tip_lines))
                    else:
                        btn_day.setToolTip(iso)

                    btn_day.clicked.connect(lambda _=False, td=day_dt: self._jump_to_day(td))
                    days_grid.addWidget(btn_day, r_idx, c_idx)
                    self._year_day_buttons.append(btn_day)

            cl.addLayout(days_grid)
            grid.addWidget(card, (m - 1) // 2, (m - 1) % 2)

        self._v.addWidget(host)

    def _jump_to_month(self, year: int, month: int) -> None:
        self.anchor_date = date(year, month, 1)
        self.set_view_mode("month")

    def _jump_to_day(self, target_date: date) -> None:
        self.anchor_date = target_date
        self.set_view_mode("day")

    def _render_month_view(self, d: date) -> None:
        self.period_lbl.setText(bidi_text(f"📅 {self._month_label(d.month)} {d.year}"))
        cal = calendar.Calendar(firstweekday=5)
        weeks = cal.monthdatescalendar(d.year, d.month)
        grid_start, grid_end = weeks[0][0], weeks[-1][-1]
        s_dt, e_dt = self._day_range_utc(grid_start, grid_end)
        appts = self.service.list_appointments_in_range(s_dt, e_dt)
        self._appts_cache = appts

        by_day: dict[str, list[dict[str, Any]]] = {}
        for r in appts:
            for day_item in self._appt_dates_in_range(r, grid_start, grid_end):
                by_day.setdefault(day_item.isoformat(), []).append(r)

        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        for col in range(7):
            grid.setColumnStretch(col, 1)

        today_d = datetime.now(timezone.utc).date()
        day_names = self._weekday_headers()
        for c_idx, dn in enumerate(day_names):
            hl = QLabel(dn)
            hl.setAlignment(Qt.AlignCenter)
            hl.setObjectName("CalWeekday")
            grid.addWidget(hl, 0, c_idx)

        for r_idx, wk in enumerate(weeks, start=1):
            for c_idx, day_dt in enumerate(wk):
                cell = QFrame()
                cell.setObjectName("CalCell")
                cell.setProperty("muted", "false" if day_dt.month == d.month else "true")
                cell.setProperty("today", "true" if day_dt == today_d else "false")
                cell.setMinimumHeight(88)
                cl = QVBoxLayout(cell)
                cl.setContentsMargins(6, 4, 6, 6)
                cl.setSpacing(3)

                iso = day_dt.isoformat()
                day_appts = by_day.get(iso, [])
                btn_d = QPushButton(f"{day_dt.day}" + (f" ({len(day_appts)})" if day_appts else ""))
                btn_d.setObjectName("BreadcrumbLink")
                btn_d.setCursor(Qt.PointingHandCursor)
                btn_d.clicked.connect(lambda _=False, td=day_dt: self._jump_to_day(td))
                cl.addWidget(btn_d)

                for ar in day_appts[:2]:
                    cl.addWidget(self._make_appt_button(ar, show_time=False, compact=True))
                cl.addStretch(1)

                grid.addWidget(cell, r_idx, c_idx)
        self._v.addWidget(host)

    def _weekday_full_name(self, d: date) -> str:
        """Localized full weekday name (Qt: 1 = Monday … 7 = Sunday)."""
        return QLocale(self.i18n.lang).dayName(d.isoweekday(), QLocale.LongFormat)

    def _make_appt_card(self, row: dict[str, Any]) -> ClickableFrame:
        """Small clickable card: time on top, wrapped title below (used in week / two-week columns)."""
        ad = row.get("appointment_data") or {}
        card = ClickableFrame()
        card.setObjectName("CalApptCard")
        card.setToolTip(f"{ad.get('start_display', '')} {range_arrow(self.i18n.is_rtl)} {ad.get('end_display', '')}\n📁 {row.get('section_name', '')}")
        card.clicked.connect(lambda r=row: self._open_appointment_note(r))
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 6, 8, 7)
        lay.setSpacing(2)

        if ad.get("is_all_day"):
            time_txt = f"☀️ {self.i18n.t('cal_all_day')}"
        else:
            start_t, end_t = ad.get("start_time", ""), ad.get("end_time", "")
            time_txt = f"🕒 {start_t} – {end_t}" if end_t else f"🕒 {start_t}"
        t_lbl = QLabel(time_txt)
        t_lbl.setObjectName("CalApptTime")
        lay.addWidget(t_lbl)

        title = QLabel(str(ad.get("linked_note_title") or row.get("plain_body") or ""))
        title.setObjectName("CalApptTitle")
        title.setWordWrap(True)
        title.setAlignment((Qt.AlignRight if self.i18n.is_rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignTop)
        lay.addWidget(title)
        return card

    def _render_multi_day_grid(self, d: date, num_days: int = 14) -> None:
        """Week (7) / two-week (14) view: weekday names across the top, each day's data beneath its column."""
        start_d = d - timedelta(days=(d.weekday() + 2) % 7)  # weeks start on Saturday
        end_d = start_d + timedelta(days=num_days - 1)
        self.period_lbl.setText(bidi_text(f"📅 {start_d.isoformat()}  {range_arrow(self.i18n.is_rtl)}  {end_d.isoformat()}"))
        s_dt, e_dt = self._day_range_utc(start_d, end_d)
        appts = self.service.list_appointments_in_range(s_dt, e_dt)
        self._appts_cache = appts

        by_day: dict[str, list[dict[str, Any]]] = {}
        for r in appts:
            for day_item in self._appt_dates_in_range(r, start_d, end_d):
                by_day.setdefault(day_item.isoformat(), []).append(r)
        for lst in by_day.values():  # all-day first, then by start time
            lst.sort(key=lambda r: (
                not (r.get("appointment_data") or {}).get("is_all_day"),
                str((r.get("appointment_data") or {}).get("start_time") or ""),
            ))

        today_d = datetime.now(timezone.utc).date()
        weeks = max(1, num_days // 7)
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        for col in range(7):
            grid.setColumnStretch(col, 1)
            grid.setColumnMinimumWidth(col, 0)

        # Row 0: weekday headers (day names, plus the date of the first row)
        for col in range(7):
            day0 = start_d + timedelta(days=col)
            head = QFrame()
            head.setObjectName("CalHead")
            head.setProperty("today", "true" if any(day0 + timedelta(days=7 * w) == today_d for w in range(weeks)) else "false")
            hl = QVBoxLayout(head)
            hl.setContentsMargins(6, 6, 6, 6)
            hl.setSpacing(0)
            name = QLabel(self._weekday_full_name(day0))
            name.setObjectName("CalWeekdayFull")
            name.setAlignment(Qt.AlignCenter)
            hl.addWidget(name)
            grid.addWidget(head, 0, col)

        # Rows 1..weeks: one cell per day with its appointments underneath
        min_h = 250 if weeks == 1 else 150
        for i in range(num_days):
            cur = start_d + timedelta(days=i)
            iso = cur.isoformat()
            day_appts = by_day.get(iso, [])
            cell = QFrame()
            cell.setObjectName("CalCell")
            cell.setProperty("today", "true" if cur == today_d else "false")
            cell.setProperty("muted", "false" if day_appts else "true")
            cell.setMinimumHeight(min_h)
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(6, 6, 6, 8)
            cl.setSpacing(5)

            top = QHBoxLayout()
            top.setSpacing(4)
            label = f"{cur.day}" if cur.day != 1 and i != 0 else f"{cur.day} {self._month_label(cur.month)}"
            btn_day = QPushButton(label)
            btn_day.setObjectName("BreadcrumbLink")
            btn_day.setCursor(Qt.PointingHandCursor)
            btn_day.setToolTip(iso)
            btn_day.clicked.connect(lambda _=False, td=cur: self._jump_to_day(td))
            top.addWidget(btn_day)
            top.addStretch(1)
            if day_appts:
                cnt = QLabel(str(len(day_appts)))
                cnt.setObjectName("StatChip")
                cnt.setToolTip(self.i18n.t("cal_appt_count", count=len(day_appts)))
                top.addWidget(cnt)
            cl.addLayout(top)

            for ar in day_appts:
                cl.addWidget(self._make_appt_card(ar))
            cl.addStretch(1)
            grid.addWidget(cell, 1 + i // 7, i % 7)

        grid.setRowStretch(weeks + 1, 1)
        self._v.addWidget(host)

    def _render_week_view(self, d: date) -> None:
        self._render_multi_day_grid(d, num_days=7)

    def _render_day_view(self, d: date) -> None:
        self.period_lbl.setText(bidi_text(f"📅 {self._weekday_full_name(d)} — {d.isoformat()}"))
        s_dt, e_dt = self._day_range_utc(d, d)
        appts = self.service.list_appointments_in_range(s_dt, e_dt)
        self._appts_cache = appts

        if not appts:
            self._v.addWidget(make_empty_state("📅", self.i18n.t("cal_no_appts")))
            return

        for r in appts:
            ad = r.get("appointment_data") or {}
            card = QFrame()
            card.setObjectName("StickyNoteCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(6)

            top = QHBoxLayout()
            time_lbl = QLabel(
                self.i18n.t("chk_appt_all_day") if ad.get("is_all_day")
                else f"🕒 {ad.get('start_time', '')} {range_arrow(self.i18n.is_rtl)} {ad.get('end_time', '')}"
            )
            time_lbl.setObjectName("StickyTagChip")
            top.addWidget(time_lbl)

            sec_lbl = QLabel(f"📁 {r.get('section_name', '')}")
            sec_lbl.setObjectName("LatestNoteDate")
            top.addWidget(sec_lbl, 1)

            btn_open = QPushButton(self.i18n.t("btn_open_note"))
            btn_open.setObjectName("SecondaryBtn")
            btn_open.setCursor(Qt.PointingHandCursor)
            btn_open.clicked.connect(lambda _=False, row=r: self._open_appointment_note(row))
            top.addWidget(btn_open)
            cl.addLayout(top)

            title = ad.get("linked_note_title") or r.get("plain_body") or ""
            t_lbl = QLabel(f"📅 {title}")
            t_lbl.setWordWrap(True)
            t_lbl.setObjectName("CardHeading")
            cl.addWidget(t_lbl)

            if ad.get("location_text"):
                loc_l = QLabel(f"📍 {ad['location_text']}")
                loc_l.setObjectName("SectionDesc")
                cl.addWidget(loc_l)

            self._v.addWidget(card)

    def _render_hours_view(self, d: date) -> None:
        self.period_lbl.setText(bidi_text(f"🕒 {self._weekday_full_name(d)} — {d.isoformat()} (00:00 – 23:00)"))
        s_dt, e_dt = self._day_range_utc(d, d)
        appts = self.service.list_appointments_in_range(s_dt, e_dt)
        self._appts_cache = appts

        by_hour: dict[int, list[dict[str, Any]]] = {h: [] for h in range(24)}
        all_day_list: list[dict[str, Any]] = []
        d_iso = d.isoformat()
        for r in appts:
            ad = r.get("appointment_data") or {}
            s_day = str(ad.get("start_date") or str(ad.get("start_at") or "")[:10])
            e_day = str(ad.get("end_at") or "")[:10] or s_day
            if ad.get("is_all_day") or (s_day < d_iso < e_day):
                all_day_list.append(r)
            elif s_day < d_iso:
                by_hour[0].append(r)
            else:
                st_t = str(ad.get("start_time") or "00:00")
                try:
                    hr = int(st_t.split(":")[0])
                except ValueError:
                    hr = 0
                by_hour[max(0, min(23, hr))].append(r)

        if all_day_list:
            ad_box = QFrame()
            ad_box.setObjectName("ForumCategoryBox")
            al = QVBoxLayout(ad_box)
            al.setContentsMargins(7, 5, 7, 5)
            al.setSpacing(3)
            al.addWidget(QLabel(f"☀️ {self.i18n.t('chk_appt_all_day')}"))
            for r in all_day_list:
                al.addWidget(self._make_appt_button(r, show_time=False))
            self._v.addWidget(ad_box)

        for hr in range(24):
            slot = QFrame()
            slot.setObjectName("CalCell")
            slot.setProperty("muted", "false" if by_hour[hr] else "true")
            hl = QHBoxLayout(slot)
            hl.setContentsMargins(10, 6, 10, 6)
            hl.setSpacing(10)

            hr_lbl = QLabel(f"{hr:02d}:00")
            hr_lbl.setFixedWidth(52)
            hr_lbl.setObjectName("FieldLabel")
            hl.addWidget(hr_lbl, 0, Qt.AlignTop)

            col = QVBoxLayout()
            col.setSpacing(3)
            if by_hour[hr]:
                for r in by_hour[hr]:
                    col.addWidget(self._make_appt_button(r, show_time=True))
            else:
                empty_slot = QLabel("—")
                empty_slot.setObjectName("LatestNoteDate")
                col.addWidget(empty_slot)
            hl.addLayout(col, 1)
            self._v.addWidget(slot)
