"""MOUSSAHAMDI Notebook 1.8.5 Gold — Automated test suite (run: pytest  or  python tests/test_notebook_app.py)."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_HERE = Path(__file__).resolve().parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from notebook_app import __full_title__, __version__  # noqa: E402
from notebook_app.core.database import DatabaseManager  # noqa: E402
from notebook_app.core.i18n import I18n, SUPPORTED_LANGS  # noqa: E402
from notebook_app.core.theme import (  # noqa: E402
    ALLOWED_RADII,
    NOTE_TYPES,
    SUPPORTED_SCHEMES,
    build_qss,
    get_palette,
    mix,
    note_type_colors,
)
from notebook_app.services.note_service import NoteService  # noqa: E402
from notebook_app.services.validators import SUPPORTED_CALENDAR_VIEWS, parse_copied_coordinates  # noqa: E402
from notebook_app.ui.dialogs.calendar_dialog import CalendarDialog  # noqa: E402
from notebook_app.ui.dialogs.search_dialog import SearchEngineDialog  # noqa: E402
from notebook_app.ui.views.main_window import NotebookMessengerWindow  # noqa: E402




def _write_dummy_png(path: Path) -> Path:
    # Minimal valid 1x1 PNG
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
        b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    path.write_bytes(png_bytes)
    return path


def test_domain_and_all_v117_features() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "test_v117.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()

            open_secs = svc.list_note_accepting_sections()
            assert len(open_secs) >= 2
            sec_id = open_secs[0]["id"]

            # 1. Simple note + image (5-word caption) + comment
            img_file = _write_dummy_png(tmp_dir / "sample.png")
            simple = svc.create_note(
                "هذه ملاحظة بسيطة اختبارية للتأكد من عمل النظام بشكل كامل.",
                tags="اختبار، بسيط",
                section_id=sec_id,
                image_paths=[{"path": str(img_file), "caption": "صورة اختبارية توضيحية قصيرة جدًا جدًا", "objects": "شاشة"}],
            )
            assert simple["note_type"] == "simple"
            assert len(simple["images"]) == 1
            assert len(simple["images"][0]["caption"].split()) <= 5
            svc.add_comment(simple["id"], "تعليق مدمج أول")

            # 2. Type 1 Compound Note: Contact
            contact = svc.create_note(
                "بطاقة اتصال المهندس أحمد محمود",
                tags="اتصال",
                section_id=sec_id,
                note_type="contact",
                contact_data={
                    "full_name": "أحمد محمود",
                    "email": "ahmed@example.com",
                    "home_address": "المعادي، القاهرة",
                    "work_address": "القرية الذكية",
                    "latitude": 29.9602,
                    "longitude": 31.2569,
                    "phones": [{"label": "Mobile", "phone_number": "+201000000001"}],
                    "websites": [{"label": "Site", "url": "www.moussahamdi.com"}],
                },
            )
            assert contact["note_type"] == "contact"
            assert contact["contact_data"]["full_name"] == "أحمد محمود"

            # 3. Type 2 Compound Note: Location (rectangle + linked to contact)
            loc = svc.create_note(
                "مساحة قطعة أرض تجريبية بالمعادي",
                section_id=sec_id,
                note_type="location",
                location_data={
                    "geometry_type": "rectangle",
                    "contact_note_id": contact["id"],
                    "address_slot": "home",
                    "points": [
                        {"latitude": 29.9600, "longitude": 31.2560, "label": "NW"},
                        {"latitude": 29.9610, "longitude": 31.2570, "label": "SE"},
                    ],
                },
            )
            assert loc["location_data"]["metrics"]["area_m2"] > 0
            assert loc["location_data"]["resolved_address"] == "المعادي، القاهرة"

            # 4. v1.1.3 Clipboard Coordinate Parser
            pts_gm = parse_copied_coordinates("https://www.google.com/maps/@29.9602,31.2569,16z")
            assert len(pts_gm) == 1 and abs(pts_gm[0]["latitude"] - 29.9602) < 1e-4
            pts_dms = parse_copied_coordinates("""29°57'36.7"N 31°15'24.8"E""")
            assert len(pts_dms) == 1 and pts_dms[0]["latitude"] > 29.9

            # 5. Type 3 Compound Note: Bookmark
            bm = svc.create_note(
                "الموقع الرسمي لمفكرة موسى حمدي",
                section_id=sec_id,
                note_type="bookmark",
                bookmark_data={"url": "www.moussahamdi.com", "site_name": "MOUSSAHAMDI"},
            )
            assert bm["bookmark_data"]["url"] == "https://www.moussahamdi.com"

            # 6. Type 4 Compound Note: Citation + custom details
            cit = svc.create_note(
                "اقتباس حول تنظيم المعرفة الشخصية",
                section_id=sec_id,
                note_type="citation",
                citation_data={
                    "quote_text": "المعرفة المنظمة هي أساس الإبداع المستمر.",
                    "source_kind": "printed",
                    "reference_name": "مقدمة في إدارة المعرفة",
                    "author": "د. علي حسن",
                    "publication_year": "2025",
                    "custom_details": [{"field_name": "الناشر", "field_value": "دار الفكر"}],
                },
            )
            assert len(cit["citation_data"]["custom_details"]) == 1

            # 7. Type 5 Compound Note: Procedure (split parts + timed steps)
            proc = svc.create_note(
                "برنامج تسميد أسبوعي للأشجار",
                section_id=sec_id,
                note_type="procedure",
                procedure_data={
                    "domain": "fertilization",
                    "ingredients": [{"name": "NPK", "quantity": 300, "unit": "g", "split_parts": 3}],
                    "steps": [
                        {"instruction": "تجهيز المحلول", "duration_value": 30, "duration_unit": "minutes"},
                        {"instruction": "الري الأول", "duration_value": 2, "duration_unit": "hours"},
                        {"instruction": "المتابعة", "duration_value": 1, "duration_unit": "days"},
                    ],
                },
            )
            assert proc["procedure_data"]["ingredients"][0]["per_part_quantity"] == 100.0
            assert proc["procedure_data"]["total_duration_minutes"] == 1590.0

            # 8. v1.1.7 Calendar Appointment in any section + linked note as title
            base_note = svc.create_note(
                "اجتماع مناقشة خطة التطوير السنوية للمشروع",
                tags="اجتماع",
                section_id=sec_id,
            )
            appt = svc.create_note(
                body="",
                tags="مواعيد",
                section_id=sec_id,
                note_type="appointment",
                appointment_data={
                    "linked_note_id": base_note["id"],
                    "start_at": "2026-12-04T14:00:00+00:00",
                    "end_at": "2026-12-04T15:30:00+00:00",
                    "is_all_day": False,
                    "location_text": "قاعة الاجتماعات - المعادي",
                    "status": "scheduled",
                },
            )
            assert appt["note_type"] == "appointment"
            assert appt["appointment_data"]["linked_note_id"] == base_note["id"]
            assert "خطة التطوير" in appt["plain_body"]

            in_day = svc.list_appointments_in_range(
                datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc),
                datetime(2026, 12, 4, 23, 59, tzinfo=timezone.utc),
            )
            assert any(r["id"] == appt["id"] for r in in_day)

            # 9. Multi-select type filter, Stats, Search & Export
            filtered = svc.list_notes(section_id=sec_id, note_types=["contact", "appointment"])
            assert {r["note_type"] for r in filtered} == {"contact", "appointment"}

            stats = svc.comprehensive_stats()
            assert stats["contacts"] >= 1
            assert stats["locations"] >= 1
            assert stats["bookmarks"] >= 1
            assert stats["citations"] >= 1
            assert stats["procedures"] >= 1
            assert stats["appointments"] >= 1

            assert len(svc.search_engine_text("NPK")) >= 1
            assert len(svc.search_engine_images("شاشة")) >= 1

            exp = svc.export_with_images(tmp_dir / "export" / "notes.json")
            assert exp["notes_count"] >= 7 and exp["images_count"] >= 1
            print("[PASS] 1. Domain, 5 Compound Types, Appointments, Search & Export")
        finally:
            db.dispose()


def test_ui_and_calendar_views() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "ui_v117.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()
            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            app.processEvents()

            assert __version__ == "1.8.5"
            assert win.windowTitle() == __full_title__

            # Verify 6-View CalendarDialog
            cal_dlg = CalendarDialog(svc, win.i18n, initial_view="year", anchor_date=date(2026, 12, 4), parent=win)
            for vmode in SUPPORTED_CALENDAR_VIEWS:
                cal_dlg.set_view_mode(vmode)
                app.processEvents()
                assert cal_dlg.view_mode == vmode
            cal_dlg.close()

            # Verify Multi-Select Type Filters in UI
            open_secs = svc.list_note_accepting_sections()
            win.open_section(open_secs[0]["id"])
            app.processEvents()
            win.set_note_type_filters(["simple", "appointment"])
            app.processEvents()
            assert win.selected_note_types == {"simple", "appointment"}
            win.set_note_type_filters(None)
            app.processEvents()
            assert win.selected_note_types == set() and win.btn_type_all.isChecked()

            # Verify SearchEngineDialog
            sd = SearchEngineDialog(svc, win.i18n, initial_mode="text", parent=win)
            app.processEvents()
            sd.set_mode("images")
            app.processEvents()
            sd.close()

            win.close()
            print("[PASS] 2. UI Window, 6-View CalendarDialog, Multi-Select Filters & Search Dialog")
        finally:
            db.dispose()


def test_qss_themes_and_object_names() -> None:
    ui_dir = Path(__file__).resolve().parent.parent / "notebook_app" / "ui"
    obj_names: set[str] = set()
    for py_file in ui_dir.rglob("*.py"):
        obj_names.update(re.findall(r'setObjectName\("([^"]+)"\)', py_file.read_text(encoding="utf-8")))
    assert obj_names, "Expected UI object names to be discovered"

    required_widgets = ("QDateTimeEdit", "QMenu", "QCalendarWidget")
    for scheme in SUPPORTED_SCHEMES:
        for mode in ("light", "dark"):
            qss = build_qss(theme=mode, rtl=True, scheme=scheme)
            # Verify every border-radius comes from the design-token radius scale (no ad-hoc corner values)
            radii = re.findall(r"border-radius\s*:\s*([^;]+);", qss)
            assert radii, f"Expected rounded design tokens in {scheme}/{mode}"
            for r in radii:
                m = re.fullmatch(r"(\d+)(?:px)?", r.strip())
                assert m and int(m.group(1)) in ALLOWED_RADII, f"Radius outside design scale in {scheme}/{mode}: {r}"
            # Verify every UI setObjectName(...) has a matching QSS selector
            missing = sorted(name for name in obj_names if f"#{name}" not in qss)
            assert not missing, f"Missing QSS selectors in {scheme}/{mode}: {missing}"
            for w_sel in required_widgets:
                assert w_sel in qss, f"Missing widget rule {w_sel} in {scheme}/{mode}"
    print("[PASS] 3. All 12 QSS Themes, Design-Token Radius Scale & UI Selector Coverage")


def _luminance(color_hex: str) -> float:
    h = color_hex.lstrip("#")
    chans = []
    for i in (0, 2, 4):
        c = int(h[i : i + 2], 16) / 255
        chans.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * chans[0] + 0.7152 * chans[1] + 0.0722 * chans[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_palette_contrast_and_type_colors() -> None:
    for scheme in SUPPORTED_SCHEMES:
        for mode in ("light", "dark"):
            p = get_palette(mode, scheme)
            checks = [
                (p.accent_fg, p.accent, 4.5, "primary button text"),
                (p.accent_fg, p.accent_hover, 4.5, "primary button hover text"),
                (p.accent, p.accent_soft, 4.5, "active nav item"),
                (p.text_primary, p.bg_surface, 7.0, "body text"),
                (p.text_secondary, p.bg_surface_alt, 4.5, "secondary text on panels"),
                (p.text_muted, p.bg_surface, 4.5, "muted text on card"),
                (p.text_muted, p.bg_canvas, 4.5, "muted text on canvas"),
                (p.border_strong, p.bg_input, 3.0, "input boundary"),
                (p.danger, p.danger_soft, 4.5, "danger text"),
            ]
            for key, (bg, fg) in note_type_colors(p).items():
                checks.append((fg, bg, 4.5, f"{key} type badge"))
            assert set(note_type_colors(p)) == set(NOTE_TYPES)
            for fg, bg, need, label in checks:
                ratio = _contrast(fg, bg)
                assert ratio >= need, f"{scheme}/{mode}: {label} contrast {ratio:.2f} < {need}"
    assert mix("#000000", "#FFFFFF", 0.5) == "#808080"
    print("[PASS] 4. WCAG Contrast of 12 Palettes & 7 Note-Type Badge Colours")


def test_redesigned_shell_sidebar_palette_and_chips() -> None:
    from PySide6.QtWidgets import QPushButton, QScrollArea

    from notebook_app.ui.dialogs.command_palette import CommandPaletteDialog
    from notebook_app.ui.views.main_window import SidebarItem
    from notebook_app.ui.dialogs.note_dialog import NoteEditorDialog

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "redesign.db")
        svc = NoteService(db)
        svc.seed_if_empty()
        try:
            accepting = svc.list_note_accepting_sections()
            sec_id = accepting[0]["id"]
            ids: dict[str, int] = {}
            ids["contact"] = svc.create_note(
                "Contact card for the redesign test", section_id=sec_id, note_type="contact",
                contact_data={"full_name": "Test Person", "email": "t@example.com", "phones": [{"label": "M", "phone_number": "+20100"}]},
            )["id"]
            ids["location"] = svc.create_note(
                "Rectangle plot for the redesign test", section_id=sec_id, note_type="location",
                location_data={"geometry_type": "polygon", "points": [
                    {"latitude": 29.96, "longitude": 31.25, "label": "A"},
                    {"latitude": 29.97, "longitude": 31.26, "label": "B"},
                    {"latitude": 29.95, "longitude": 31.27, "label": "C"}]},
            )["id"]
            ids["bookmark"] = svc.create_note(
                "Bookmark for the redesign test", section_id=sec_id, note_type="bookmark",
                bookmark_data={"url": "www.example.com", "site_name": "Example"},
            )["id"]
            ids["citation"] = svc.create_note(
                "Citation for the redesign test", section_id=sec_id, note_type="citation",
                citation_data={"quote_text": "Organised knowledge fuels creativity.", "source_kind": "printed",
                               "reference_name": "Knowledge", "author": "A. Author", "publication_year": "2025"},
            )["id"]
            ids["procedure"] = svc.create_note(
                "Procedure for the redesign test", section_id=sec_id, note_type="procedure",
                procedure_data={"domain": "general", "ingredients": [{"name": "Water", "quantity": 2, "unit": "l"}],
                                "steps": [{"instruction": "Boil", "duration_value": 10, "duration_unit": "minutes"}]},
            )["id"]
            today = datetime.now(timezone.utc).date().isoformat()
            ids["appointment"] = svc.create_note(
                body="Appointment for the redesign test", section_id=sec_id, note_type="appointment",
                appointment_data={"start_at": f"{today}T10:00:00+00:00", "end_at": f"{today}T11:00:00+00:00",
                                  "is_all_day": False, "location_text": "Room 1", "status": "scheduled"},
            )["id"]

            # --- window chrome, sidebar, direction switching
            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win.show()
            app.processEvents()
            shell = win.centralWidget()
            assert shell.objectName() == "MessengerWindowShell" and shell.property("surface") == "main"
            assert shell.property("chrome") in ("round", "solid")
            assert win.layoutDirection() == Qt.RightToLeft

            # Compact icons-only vertical tabs sidebar + prominent Written Notes Add buttons + 4 themes
            assert 48 <= win.sidebar.width() <= 68, f"Expected compact icon-only tabs sidebar, got width={win.sidebar.width()}"
            assert SUPPORTED_SCHEMES == ("white", "red", "brown", "black")
            assert hasattr(win, "btn_notes_add_note") and win.btn_notes_add_note.isVisible()
            assert hasattr(win, "btn_notes_add_section") and win.btn_notes_add_section.isVisible()
            assert win.btn_new_tab in win.sidebar.findChildren(QPushButton)
            assert win.btn_settings_gear in win.sidebar.findChildren(QPushButton)
            assert win.btn_settings_gear.y() > win.btn_new_tab.y(), "Options button must sit at the bottom of the vertical tabs sidebar"
            assert win._open_items_strip in win.sidebar.findChildren(QScrollArea)
            assert not win.status_bar.findChildren(QPushButton, "TaskbarBtn")
            assert not win.status_bar.findChildren(QPushButton, "TaskbarStatsBtn")
            assert not win.status_bar.findChildren(QPushButton, "TaskbarActiveItem"), "Tabs must live in the Edge vertical sidebar, not status_bar"

            # Top categories navbar is removed; Home navigation relies on the bottom breadcrumb path
            assert not hasattr(win, "_cat_nav_strip"), "Top categories navbar strip must be removed"
            assert win.top_bar.isHidden(), "NbTopBar must stay hidden on Home with zero wasted vertical space"
            assert win.nav_home in win.bc_bar.findChildren(QPushButton)
            assert win.btn_sidebar_toggle in win.status_bar.findChildren(QPushButton)
            top_cats = [s for s in svc.list_sections() if s.get("parent_id") is None and not s.get("accepts_notes")]
            if top_cats:
                win.open_category(top_cats[0]["id"])
                app.processEvents()
                assert win.current_view == "forum" and win.current_category_id == top_cats[0]["id"]

            win.open_section(accepting[0]["id"])
            app.processEvents()
            assert win.current_view == "section" and win.current_section_id == accepting[0]["id"]
            assert win.top_bar.isVisible() and win._top_actions_host.isVisible()
            win.nav_home.click()
            app.processEvents()
            assert win.current_view == "forum" and win.current_category_id is None
            assert win.nav_home.property("active") == "true" and win.top_bar.isHidden()

            was_hidden = win.sidebar.isHidden()
            win._on_toggle_sidebar()
            assert win.sidebar.isHidden() != was_hidden and win.btn_quick_add.isHidden() == (not win.sidebar.isHidden())
            win._on_toggle_sidebar()

            # every note type renders its detail page in every UI language
            for idx in range(win.lang_combo.count()):
                win.lang_combo.setCurrentIndex(idx)
                app.processEvents()
                expect_rtl = win.lang_combo.currentData() == "ar"
                assert (win.layoutDirection() == Qt.RightToLeft) == expect_rtl
                for nt, nid in ids.items():
                    win.open_note_detail(nid)
                    app.processEvents()
                    assert win.current_view == "note" and win.current_note_id == nid, nt
                win.go_home()
            win.lang_combo.setCurrentIndex(win.lang_combo.findData("ar"))

            # switching through all 4 themes (white, red, brown, black) keeps the window functional
            for sc in SUPPORTED_SCHEMES:
                win.scheme_combo.setCurrentIndex(win.scheme_combo.findData(sc))
                app.processEvents()
                assert win.scheme == sc
            assert win.scheme == SUPPORTED_SCHEMES[-1] and win.theme == "dark"

            # responsive columns
            win.resize(1300, 800)
            app.processEvents()
            wide = (win._section_columns(), win._note_columns())
            win.resize(760, 640)
            app.processEvents()
            narrow = (win._section_columns(), win._note_columns())
            assert wide[0] >= narrow[0] and wide[1] >= narrow[1] and narrow[0] >= 1 and narrow[1] >= 1

            # --- command palette
            cmds = win.build_palette_commands()
            assert len(cmds) >= len(NOTE_TYPES) + len(accepting)
            searched: list[str] = []
            pal = CommandPaletteDialog(win.i18n, cmds, on_search=searched.append, theme="light", scheme="emerald", parent=win)
            assert len(pal.visible_commands()) == len(cmds)
            pal.input.setText("zzzz-no-match")
            assert len(pal.visible_commands()) == 1, "Only the 'search notes for…' entry should remain"
            pal._run_current()
            assert pal.chosen is not None
            pal.chosen()
            assert searched == ["zzzz-no-match"]
            pal.input.setText("")
            assert len(pal.visible_commands()) == len(cmds)
            pal.close()

            # --- note editor: visible type chips stay in sync with the combo (source of truth)
            ed = NoteEditorDialog(win.i18n, theme="light", scheme="emerald", sections=accepting,
                                  contacts=svc.list_notes(note_types=["contact"]), linkable_notes=svc.list_notes(), parent=win)
            assert set(ed._type_chip_btns) == set(NOTE_TYPES)
            assert ed._type_chip_btns["simple"].isChecked()
            for nt in NOTE_TYPES:
                ed._type_chip_btns[nt].click()
                app.processEvents()
                assert ed._current_note_type() == nt and ed._type_chip_btns[nt].isChecked()
            ed.note_type_combo.setCurrentIndex(ed.note_type_combo.findData("location"))
            assert ed._type_chip_btns["location"].isChecked()
            ed.close()

            win.close()
            print("[PASS] 5. Redesigned Shell: Sidebar Tree, Palette (Ctrl+K), Type Chips, 6 Languages, Themes & Responsive Columns")
        finally:
            db.dispose()


def test_calendar_week_and_two_week_grid() -> None:
    """v1.1.9 — weekday names across the top, each day's appointments beneath its own column."""
    from PySide6.QtWidgets import QFrame, QGridLayout

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "week.db")
        svc = NoteService(db)
        svc.seed_if_empty()
        try:
            sec_id = svc.list_note_accepting_sections()[0]["id"]
            today = datetime.now(timezone.utc).date()
            tomorrow = today + timedelta(days=1)
            later = today + timedelta(days=9)
            svc.create_note(
                body="Standup meeting", section_id=sec_id, note_type="appointment",
                appointment_data={"start_at": f"{today.isoformat()}T09:00:00+00:00", "end_at": f"{today.isoformat()}T09:30:00+00:00",
                                  "is_all_day": False, "status": "scheduled"},
            )
            svc.create_note(
                body="Conference day", section_id=sec_id, note_type="appointment",
                appointment_data={"start_at": f"{tomorrow.isoformat()}T00:00:00+00:00", "end_at": f"{tomorrow.isoformat()}T23:59:00+00:00",
                                  "is_all_day": True, "status": "scheduled"},
            )
            svc.create_note(
                body="Follow-up review", section_id=sec_id, note_type="appointment",
                appointment_data={"start_at": f"{later.isoformat()}T15:00:00+00:00", "end_at": f"{later.isoformat()}T16:00:00+00:00",
                                  "is_all_day": False, "status": "scheduled"},
            )

            def parts(dlg: CalendarDialog):
                host = dlg._v.itemAt(0).widget()
                grid = host.layout()
                assert isinstance(grid, QGridLayout)
                by_name = lambda n: [f for f in host.findChildren(QFrame) if f.objectName() == n]  # noqa: E731
                return grid, by_name("CalHead"), by_name("CalCell"), by_name("CalApptCard")

            def pos(grid: QGridLayout, widget) -> tuple[int, int]:
                row, col, _, _ = grid.getItemPosition(grid.indexOf(widget))
                return row, col

            for lang in ("en", "ar"):
                i18n = I18n(lang)
                # ---- single week: 1 header row + 1 row of 7 day cells
                week = CalendarDialog(svc, i18n, initial_view="week", anchor_date=today)
                grid, heads, cells, cards = parts(week)
                assert len(heads) == 7 and len(cells) == 7
                assert sorted(pos(grid, h) for h in heads) == [(0, c) for c in range(7)]
                assert sorted(pos(grid, c) for c in cells) == [(1, c) for c in range(7)]
                today_col = (today.weekday() + 2) % 7  # weeks start on Saturday
                expected_week_cards = 1 if today_col == 6 else 2  # tomorrow falls in next week when today is Friday
                assert len(cards) == expected_week_cards, f"Expected {expected_week_cards} cards for weekday col {today_col}, got {len(cards)}"
                today_cards = [c for c in cards if "09:00" in " ".join(lbl.text() for lbl in c.findChildren(QLabel))]
                assert len(today_cards) == 1
                assert pos(grid, today_cards[0].parentWidget())[1] == today_col, "Card must sit under its own weekday"
                assert all(h.property("today") in ("true", "false") for h in heads)
                assert sum(1 for h in heads if h.property("today") == "true") == 1
                assert week.appointment_count() >= 1
                week.close()

                # ---- two weeks: same 7 headers, two rows of day cells
                two = CalendarDialog(svc, i18n, initial_view="two_weeks", anchor_date=today)
                grid, heads, cells, cards = parts(two)
                assert len(heads) == 7 and len(cells) == 14
                assert sorted({pos(grid, c)[0] for c in cells}) == [1, 2]
                assert all(pos(grid, h)[0] == 0 for h in heads)
                assert len(cards) >= 2
                two.close()

            # week header names are localized full weekday names
            ar = CalendarDialog(svc, I18n("ar"), initial_view="week", anchor_date=today)
            names = [lbl.text() for lbl in ar._v.itemAt(0).widget().findChildren(QLabel) if lbl.objectName() == "CalWeekdayFull"]
            assert len(names) == 7 and len(set(names)) == 7 and all(len(n) > 3 for n in names)
            assert names[0] == "السبت" and names[6] == "الجمعة", names
            ar.close()
            app.processEvents()
            print("[PASS] 6. Calendar Week & Two-Week Grid: Weekday Headers on Top, Appointments Under Each Day")
        finally:
            db.dispose()


def test_splash_screen_bootstrap_and_release_version() -> None:
    """v1.2.0 — splash before the main window, progress behaviour, opt-out, localization, version consistency."""
    import os

    from PySide6.QtTest import QTest

    from notebook_app import __full_title__, __release_tag__
    from notebook_app import run as app_run
    from notebook_app.ui.components.splash_screen import NotebookSplashScreen

    app = QApplication.instance() or QApplication(sys.argv)
    saved_env = os.environ.pop("NOTEBOOK_NO_SPLASH", None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = ["--db", str(Path(tmp) / "splash.db"), "--lang", "en", "--theme", "dark", "--scheme", "black"]

            # 1. splash is created and visible while the window is built (but not yet shown)
            args = app_run.build_parser().parse_args(base)
            assert app_run.splash_enabled(args)
            session = app_run.bootstrap(args)
            assert session.splash is not None and session.splash.isVisible()
            assert not session.window.isVisible(), "Main window must stay hidden until the splash reveals it"
            assert session.splash.target_progress >= 90
            assert session.window.windowTitle() == __full_title__
            before = session.splash.target_progress
            session.splash.set_progress(10)  # never moves backwards
            assert session.splash.target_progress == before

            # 2. reveal: the window appears and the splash is finished (instant path for tests)
            session.reveal(min_visible_ms=0, fade_ms=0)
            app.processEvents()
            assert session.splash.is_closed and session.splash.displayed_progress == 100
            assert session.window.isVisible()
            session.window.close()
            session.db.dispose()

            # 3. timed path: eased progress, minimum visible time, then fade-out
            args = app_run.build_parser().parse_args(base)
            session = app_run.bootstrap(args)
            session.reveal(min_visible_ms=60, fade_ms=60)
            for _ in range(60):
                QTest.qWait(25)
                if session.splash.is_closed:
                    break
            assert session.splash.is_closed and session.window.isVisible()
            session.window.close()
            session.db.dispose()

            # 4. opt-out through the flag and through the environment variable
            args = app_run.build_parser().parse_args(base + ["--no-splash"])
            assert not app_run.splash_enabled(args)
            session = app_run.bootstrap(args)
            assert session.splash is None
            session.reveal()
            assert session.window.isVisible()
            session.window.close()
            session.db.dispose()
            os.environ["NOTEBOOK_NO_SPLASH"] = "1"
            assert not app_run.splash_enabled(app_run.build_parser().parse_args(base))
            os.environ.pop("NOTEBOOK_NO_SPLASH", None)

        # 5. every language has all splash texts; the splash builds in RTL and LTR for all themes
        for lg in SUPPORTED_LANGS:
            i18n = I18n(lg)
            for key in ("splash_tagline", "splash_step_start", "splash_step_db", "splash_step_data", "splash_step_ui", "splash_step_ready"):
                assert i18n.t(key) and i18n.t(key) != key, (lg, key)
            for theme in ("light", "dark"):
                sp = NotebookSplashScreen(i18n, theme=theme, scheme="emerald", cover_config={"mode": "preset", "preset": "royal_night"})
                assert sp.layoutDirection() == (Qt.RightToLeft if i18n.is_rtl else Qt.LeftToRight)
                sp.set_progress(40, "splash_step_data")
                assert sp.status_lbl.text() == i18n.t("splash_step_data")
                sp.finish(None, min_visible_ms=0, fade_ms=0)
                assert sp.is_closed
        app.processEvents()

        # 6. release 1.8.5: version constants agree everywhere
        assert __version__ == "1.8.5" and __release_tag__ == "1.8.5 Gold" and __full_title__ == "MOUSSAHAMDI Notebook 1.8.5 Gold"
        # (pyproject.toml / CHANGELOG.md / packaging files are not part of the flat bundle)
        print("[PASS] 7. Splash Screen, Start-up Bootstrap, Opt-out, 6 Languages & Release 1.2.0 Consistency")
    finally:
        if saved_env is not None:
            os.environ["NOTEBOOK_NO_SPLASH"] = saved_env




def test_v127_specialized_notes_currency_units_and_engineering() -> None:
    """v1.3.0 — Meters, Products, Comparisons, Currency Engine, Environment, Bio/Templates, Units & Engineering Sketch."""
    from notebook_app.services.unit_service import UnitService
    from notebook_app.services.validators import compute_engineering_metrics

    assert abs(UnitService.convert(1.0, "h", "min") - 60.0) < 1e-6
    assert abs(UnitService.convert(2500.0, "g", "kg") - 2.5) < 1e-6
    assert abs(UnitService.convert(1.0, "m3", "L") - 1000.0) < 1e-6
    assert abs(UnitService.convert(1.0, "ha", "m2") - 10000.0) < 1e-6
    assert abs(UnitService.convert(100.0, "C", "F") - 212.0) < 1e-4

    em = compute_engineering_metrics({"shapes": [{"type": "rect", "points": [[0, 0], [240, 160]]}]}, 40.0, 2.5, "prism")
    assert em["perimeter"] == 20.0 and em["area"] == 24.0 and em["volume"] == 60.0

    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "v127.db")
        try:
            svc = NoteService(db); svc.seed_if_empty()
            sec_id = svc.list_note_accepting_sections()[0]["id"]
            assert svc.get_reference_currency() == "USD"
            svc.set_manual_rate("EGP", 50.0)
            assert svc.convert_currency(100.0, "USD", "EGP") == 5000.0
            rel = svc.get_rate_relative_to_reference("EGP")
            assert rel["ref"] == "USD" and rel["rate_per_ref"] == 50.0 and rel["ref_per_unit"] == 0.02

            m_note = svc.create_note("عداد مياه رئيسي", section_id=sec_id, note_type="meter", meter_data={"meter_type": "water", "meter_number": "W-101", "unit": "m3", "unit_price": 4.0, "currency": "EGP", "readings": [{"reading_date": "2026-11-01", "value": 100}, {"reading_date": "2026-11-11", "value": 150}]})
            assert m_note["meter_data"]["total_consumption"] == 50.0 and m_note["meter_data"]["avg_daily"] == 5.0 and m_note["meter_data"]["estimated_cost"] == 200.0

            p_note = svc.create_note("سماد NPK عضوي", section_id=sec_id, note_type="product", product_data={"category": "أسمدة", "brand": "Agro", "currency": "USD", "prices": [{"store_name": "محلي", "price": 500, "currency": "EGP", "price_date": "2026-11-01"}, {"store_name": "مستورد", "price": 12, "currency": "USD", "price_date": "2026-11-10"}], "specs": [{"spec_name": "الوزن", "spec_value": "25", "unit": "kg"}]})
            assert p_note["product_data"]["min_price"] == 10.0 and p_note["product_data"]["max_price"] == 12.0 and p_note["product_data"]["price_change_pct"] == 20.0

            c_note = svc.create_note("مقارنة موردين", section_id=sec_id, note_type="comparison", comparison_data={"display_currency": "USD", "items": [{"name": "عرض A", "price": 15, "currency": "USD", "rating": 4.5, "is_recommended": True}, {"name": "عرض B", "price": 600, "currency": "EGP", "rating": 4.0, "is_recommended": False}], "rows": [{"criterion": "التوصيل", "values": ["مجاني", "مدفوع"]}]})
            assert c_note["comparison_data"]["cheapest_index"] == 1 and c_note["comparison_data"]["items"][1]["converted_price"] == 12.0

            e_note = svc.create_note("تحليل بئر رقم 2", section_id=sec_id, note_type="environment", environment_data={"env_kind": "water", "measured_at": "2026-12-06", "station_or_lab": "Lab A", "water": {"source": "Well 2", "ph": "7.2", "ec": "0.65", "tds": "416"}})
            assert e_note["environment_data"]["water_suitability"]["level"] == "ok"

            tpl = svc.save_bio_template("قالب نخيل مخصص", [{"name": "وزن الثمرة", "unit": "g", "category": "yield"}])
            assert tpl["name"] == "قالب نخيل مخصص"
            b_note = svc.create_note("تجربة جودة التمر", section_id=sec_id, note_type="bio", bio_data={"experiment_code": "T1", "species": "Siwi Date", "measurements": [{"name": "وزن الثمرة", "value": 10.0, "unit": "g"}, {"name": "وزن الثمرة", "value": 14.0, "unit": "g"}]})
            st = b_note["bio_data"]["stats"][0]
            assert st["count"] == 2 and st["mean"] == 12.0 and st["min"] == 10.0 and st["max"] == 14.0

            g_note = svc.create_note("حوض ري خرساني", section_id=sec_id, note_type="engineering", engineering_data={"scale_unit": "m", "pixels_per_unit": 40.0, "depth_or_height": 2.0, "shape_3d": "prism", "sketch": {"shapes": [{"type": "rect", "points": [[0, 0], [160, 120]]}]}})
            assert g_note["engineering_data"]["area"] == 12.0 and g_note["engineering_data"]["volume"] == 24.0
            print("[PASS] 8. v1.3.0 Specialized Notes, Currency & Units")
        finally:
            db.dispose()


def test_window_pattern_single_line_chips_and_home_breadcrumb() -> None:
    """Verify full-window pattern shell, single-line chip strips, and untruncated Arabic Home breadcrumb."""
    from PySide6.QtWidgets import QFrame, QLabel
    from notebook_app.services.validators import WINDOW_PATTERNS
    from notebook_app.ui.components.widgets import HorizontalChipStrip, PatternShellFrame
    from notebook_app.ui.views.main_window import CrumbButton

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "pattern_ui.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()

            # 1. Pattern settings persistence (presets + custom image)
            cfg = svc.get_pattern_config()
            assert cfg["mode"] == "preset" and cfg["preset"] == "geometric"
            for pat in WINDOW_PATTERNS:
                updated = svc.set_pattern_preset(pat)
                assert updated["mode"] == "preset" and updated["preset"] == pat
            custom_img = _write_dummy_png(tmp_dir / "pat.png")
            custom_cfg = svc.set_custom_pattern(custom_img)
            assert custom_cfg["mode"] == "custom" and Path(custom_cfg["custom_path"]).exists()
            svc.set_pattern_preset("geometric")

            # 2. Main window uses PatternShellFrame (no top CoverBanner)
            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win.resize(1120, 760)
            win.show()
            for _ in range(4):
                app.processEvents()
            assert isinstance(win.centralWidget(), PatternShellFrame)
            assert not hasattr(win, "cover_banner")

            # 3. Arabic Home breadcrumb ("🏠 الرئيسية") lives in the bottom status bar and top bar is hidden on Home
            assert win.bc_bar.parentWidget() is win.status_bar, "Notes breadcrumb path must reside in status_bar"
            crumbs = [w for w in win.bc_bar.findChildren(CrumbButton)]
            assert len(crumbs) == 1 and crumbs[0].text() == "🏠 الرئيسية", f"Unexpected home crumbs: {[c.text() for c in crumbs]}"
            assert not win._content_host.findChildren(QFrame, "NbPageHeader"), "Home must start directly at the top"
            top_bar = win.findChild(QFrame, "NbTopBar")
            assert win.bc_bar not in top_bar.findChildren(QFrame), "Breadcrumb must no longer be inside NbTopBar"
            assert top_bar.isHidden(), "Top bar must be hidden on Home when there are no contextual view actions"

            # Category descriptions must not add vertical height (rendered inline on the single header row)
            cat_plain = svc.create_section("تصنيف بلا وصف", icon="📂", accepts_notes=False, description="")
            cat_desc = svc.create_section(
                "تصنيف بوصف",
                icon="📂",
                accepts_notes=False,
                description="وصف طويل للتصنيف لا يأخذ أي ارتفاع إضافي من الشاشة بل يندمج بسطر العنوان",
            )
            svc.create_section("قسم اختبار أ", icon="📁", parent_id=cat_plain["id"], accepts_notes=True)
            svc.create_section("قسم اختبار ب", icon="📁", parent_id=cat_desc["id"], accepts_notes=True)
            win.reload()
            for _ in range(4):
                app.processEvents()
            cat_boxes = win._content_host.findChildren(QFrame, "ForumCategoryBox")
            assert len(cat_boxes) >= 3, "Expected ForumCategoryBox widgets on Home"
            voice_banners = win._content_host.findChildren(QFrame, "HomeVoiceSyncBanner")
            assert len(voice_banners) == 0, "Quick Voice Note banner should be removed from Desktop Home"
            first_top = cat_boxes[0].mapTo(win.content_card, cat_boxes[0].rect().topLeft()).y()
            assert first_top <= 16, f"Home category box must start immediately at top of content_card, y={first_top}"
            b_plain = next(b for b in cat_boxes if any("تصنيف بلا وصف" in l.text() for l in b.findChildren(QLabel)))
            b_desc = next(b for b in cat_boxes if any("تصنيف بوصف" in l.text() for l in b.findChildren(QLabel)))
            assert b_desc.height() == b_plain.height(), f"Category description must not add height: {b_desc.height()} vs {b_plain.height()}"

            # Multi-section independent collapse / expand + persistence across reload & restart
            pid1, pid2 = int(cat_plain["id"]), int(cat_desc["id"])
            box1, btn1, kids1 = win._category_widgets[pid1]
            box2, btn2, kids2 = win._category_widgets[pid2]
            assert kids1 is not None and kids2 is not None and not kids1.isHidden() and not kids2.isHidden()
            btn1.click()
            app.processEvents()
            assert win.is_section_collapsed(pid1) and kids1.isHidden() and box1.property("collapsed") == "true"
            assert not win.is_section_collapsed(pid2) and not kids2.isHidden(), "Collapsing one section must not affect others"
            btn2.click()
            app.processEvents()
            assert win.is_section_collapsed(pid1) and win.is_section_collapsed(pid2), "Multiple sections must stay collapsed simultaneously"
            assert kids1.isHidden() and kids2.isHidden()
            # Reload preserves both collapsed sections
            win.reload()
            app.processEvents()
            assert win._category_widgets[pid1][2].isHidden() and win._category_widgets[pid2][2].isHidden()
            # Expanding section 1 keeps section 2 collapsed
            win._category_widgets[pid1][1].click()
            app.processEvents()
            assert not win.is_section_collapsed(pid1) and not win._category_widgets[pid1][2].isHidden()
            assert win.is_section_collapsed(pid2) and win._category_widgets[pid2][2].isHidden()
            # Persistence across a brand new window instance
            win2 = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win2.show()
            app.processEvents()
            assert not win2.is_section_collapsed(pid1) and win2.is_section_collapsed(pid2)
            assert win2._category_widgets[pid2][2].isHidden()
            win2.collapse_all_sections()
            app.processEvents()
            assert all(win2.is_section_collapsed(cid) for cid in win2._category_widgets)
            win2.expand_all_sections()
            app.processEvents()
            assert all(not win2.is_section_collapsed(cid) for cid in win2._category_widgets)
            win2.close()
            win.expand_all_sections()
            app.processEvents()

            # 4. Section view: single-line type filter chips & note tag chips, untruncated Home crumb
            sec_id = svc.list_note_accepting_sections()[0]["id"]
            n_test = svc.create_note(
                "ملاحظة اختبارية بعدة أوسمة للتأكد من بقائها في سطر واحد.",
                tags="وسم1، وسم2، وسم3، وسم4، وسم5، وسم6، وسم7",
                section_id=sec_id,
            )
            win.open_section(sec_id)
            for _ in range(4):
                app.processEvents()

            sec_crumbs = [w for w in win.bc_bar.findChildren(CrumbButton)]
            assert sec_crumbs and sec_crumbs[0].text() == "🏠 الرئيسية", [c.text() for c in sec_crumbs]
            assert not win._content_host.findChildren(QFrame, "NbPageHeader"), "Section must start directly after breadcrumb/chips"

            assert isinstance(win._type_chip_strip, HorizontalChipStrip)
            assert win._type_chip_strip.height() <= 36
            assert win.btn_type_all.height() == 28 and win.btn_type_all.height() < win._type_chip_strip._scroll.height()
            assert all(b.height() == 28 for b in win._type_filter_btns.values()), "Type chips must fit cleanly without vertical clipping"
            assert win.type_filter_bar.parentWidget() is win.top_bar, "Note-type chips must sit inside NbTopBar next to Edit Section"
            assert win._top_actions_lay.count() == 1, "Duplicate Add Note button must be removed from Section view top actions"
            sec_action_btn = win._top_actions_lay.itemAt(0).widget()
            assert sec_action_btn is not None and sec_action_btn.text() == "✎"
            sb = win._type_chip_strip._scroll.horizontalScrollBar()
            assert sb.value() == sb.minimum(), "RTL single-line chip strip must start at the right edge (الكل)"

            assert not hasattr(win, "_cat_nav_strip")
            assert win._open_items_strip.parentWidget() is win.sidebar

            # 5. Note detail view: NoteDetailCard starts immediately after contextual top actions bar
            win.open_note_detail(n_test["id"])
            for _ in range(4):
                app.processEvents()
            detail_cards = win._content_host.findChildren(QFrame, "NoteDetailCard")
            assert detail_cards
            assert top_bar.isVisible()
            tb_bottom = top_bar.mapTo(win.content_card, top_bar.rect().bottomLeft()).y()
            detail_top = detail_cards[0].mapTo(win.content_card, detail_cards[0].rect().topLeft()).y()
            assert detail_top - tb_bottom <= 12, f"Note detail must start right after top actions bar, gap={detail_top - tb_bottom}"
            assert win._top_actions_host.isVisible() and win._top_actions_lay.count() >= 6

            win.close()
            print("[PASS] 9. Full-Window Pattern Shell, Single-Line Chips & Untruncated Home Breadcrumb")
        finally:
            db.dispose()


def _write_dummy_wav(path: Path, seconds: float = 0.25) -> Path:
    import wave

    rate = 8000
    n_frames = max(1, int(rate * seconds))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return path


def test_v140_taskbar_favorites_search_copy_comments_and_audio() -> None:
    """v1.4.0 — Taskbar buttons, Favorites bar, Open-items switcher, Narrative stats, Inline search, 5% fullscreen, Copy/Edit/Hashtags/Tooltips & Audio Radio."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QFrame, QPushButton

    from notebook_app.core.i18n import icon_tooltip
    from notebook_app.ui.components.title_bar import compute_fullscreen_margins, compute_fullscreen_rect
    from notebook_app.ui.dialogs.about_dialog import AboutDialog
    from notebook_app.ui.dialogs.note_dialog import _build_icon_combo
    from notebook_app.ui.dialogs.statistics_dialog import StatisticsDialog, build_narrative_statistics

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "v140.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()

            # 1. Centered 95%-of-screen fullscreen rect & Wayland symmetric margins
            fs = compute_fullscreen_rect(QRect(0, 0, 1920, 1080), margin_ratio=0.05)
            assert fs == QRect(48, 27, 1824, 1026), fs
            assert compute_fullscreen_margins(QRect(0, 0, 1920, 1080), margin_ratio=0.05) == (48, 27, 48, 27)

            # 2. About dialog displays 1.8.5 Gold
            ar_i18n = I18n("ar")
            about = AboutDialog(ar_i18n, db.db_path, theme="light", scheme="emerald")
            about_texts = " ".join(lbl.text() for lbl in about.findChildren(QLabel))
            assert "1.8.5" in about_texts
            about.close()

            # 3. Fixed icon combo: wide enough, dedicated objectName, non-empty tooltips
            ic_cb = _build_icon_combo("💬", lang="ar")
            assert ic_cb.objectName() == "IconCombo" and ic_cb.width() >= 88
            assert ic_cb.toolTip() and "💬" in ic_cb.toolTip()
            assert icon_tooltip("ar", "💬") != icon_tooltip("en", "💬")

            # 4. Favorites lists holding heterogeneous note types
            sec_id = svc.list_note_accepting_sections()[0]["id"]
            n_simple = svc.create_note("ملاحظة بسيطة لاختبار المفضلة والهاشتاج", tags="برمجة، تطوير", section_id=sec_id)
            n_bm = svc.create_note(
                "مرجع توثيق بايثون",
                tags="برمجة",
                section_id=sec_id,
                note_type="bookmark",
                bookmark_data={"url": "https://docs.python.org", "site_name": "Python Docs"},
            )
            fav_folder = svc.create_favorite_list("مجلد التطوير", icon="📁", node_kind="folder")
            fav_sub = svc.create_favorite_list("مجلد فرعي", icon="📁", parent_id=fav_folder["id"], node_kind="folder")
            fav = svc.create_favorite_list(
                "قائمة التطوير", icon="📄", description="تجميع متعدد الأنواع", parent_id=fav_sub["id"], node_kind="page"
            )
            assert fav_folder["node_kind"] == "folder" and fav_sub["parent_id"] == fav_folder["id"]
            assert fav["node_kind"] == "page" and fav["parent_id"] == fav_sub["id"]
            fav_bc = svc.get_favorite_breadcrumb(fav["id"])
            assert [b["id"] for b in fav_bc] == [fav_folder["id"], fav_sub["id"], fav["id"]]
            # Guard: cannot place folder/page inside a page, nor create a folder cycle
            try:
                svc.create_favorite_list("خطأ", parent_id=fav["id"], node_kind="page")
                raise AssertionError("Expected error when parent is a page")
            except ValueError as exc:
                assert "FAVORITE_PARENT_MUST_BE_FOLDER" in str(exc)
            try:
                svc.update_favorite_list(fav_folder["id"], parent_id=fav_sub["id"], update_parent=True)
                raise AssertionError("Expected cycle guard error")
            except ValueError as exc:
                assert "FAVORITE_CYCLE_NOT_ALLOWED" in str(exc)
            assert svc.add_note_to_favorite_list(fav["id"], n_simple["id"])
            assert svc.add_note_to_favorite_list(fav["id"], n_bm["id"])
            fav_notes = svc.get_favorite_list_notes(fav["id"])
            assert {r["note_type"] for r in fav_notes} == {"simple", "bookmark"}

            # 5. Comment editing + multi-comment consecutive selection & batch copy
            c1 = svc.add_comment(n_simple["id"], "التعليق الأول للاختبار", icon="💬")
            c2 = svc.add_comment(n_simple["id"], "التعليق الثاني قبل التعديل", icon="💡")
            c3 = svc.add_comment(n_simple["id"], "التعليق الثالث للاختبار", icon="✅")
            c2_upd = svc.update_comment(c2["id"], "التعليق الثاني بعد التعديل", icon="⭐")
            assert c2_upd["body"] == "التعليق الثاني بعد التعديل" and c2_upd["icon"] == "⭐"

            # 6. Voice recordings on note & comment + newest-to-oldest Radio feed
            w1 = _write_dummy_wav(tmp_dir / "clip1.wav", 0.3)
            w2 = _write_dummy_wav(tmp_dir / "clip2.wav", 0.5)
            au_note = svc.add_audio_attachment(n_simple["id"], w1, title="تسجيل قديم", duration_ms=300)
            c_voice = svc.add_comment(n_simple["id"], "", icon="🎙️", audio_path=w2, audio_duration_ms=500, audio_title="تسجيل أحدث")
            assert c_voice["audio_attachments"] and len(c_voice["audio_attachments"]) == 1
            feed = svc.get_audio_radio_feed()
            assert len(feed) >= 2
            assert feed[0]["title"] == "تسجيل أحدث" and feed[1]["id"] == au_note["id"]

            # 7. Main window UI verification: taskbar, open items, stats RTL placement, favorites view, inline search, hashtags, comments, Radio & auto-pause
            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win.resize(1160, 780)
            win.show()
            for _ in range(5):
                app.processEvents()

            # Options button at bottom of Edge vertical tabs sidebar holds all tools & settings
            assert hasattr(win, "btn_settings_gear") and win.btn_settings_gear.isVisible()
            assert win.btn_settings_gear.y() > win.btn_new_tab.y(), "Options button must sit at the bottom of the vertical tabs sidebar"
            assert not win.status_bar.findChildren(QPushButton, "TaskbarBtn")
            assert not win.status_bar.findChildren(QPushButton, "TaskbarStatsBtn")
            gear_menu = win._build_settings_gear_menu()
            gear_keys = {
                (a.menu().property("tool_key") if a.menu() is not None else a.data())
                for a in gear_menu.actions()
                if not a.isSeparator()
            }
            assert gear_keys == {
                "search", "img_search", "calendar", "units", "currencies", "new_section",
                "appearance", "theme", "language", "radio", "statistics", "export",
                "export_voice", "import_voice", "usb_sync", "about",
            }, gear_keys
            # Verify toggling theme via the gear menu action works cleanly
            theme_act = next(a for a in gear_menu.actions() if a.data() == "theme")
            prev_theme = win.theme
            theme_act.trigger()
            app.processEvents()
            assert win.theme != prev_theme
            win._on_toggle_theme()
            app.processEvents()
            assert win.theme == prev_theme

            # Narrative statistics dialog
            narrative = build_narrative_statistics(svc, win.i18n)
            assert "ملاحظة" in narrative and "تسجيلًا صوتيًا" in narrative
            sdlg = StatisticsDialog(svc, win.i18n, theme="light", scheme="emerald", parent=win)
            assert sdlg.report_view.toPlainText().strip()
            sdlg.close()

            # Browser-style tabs: normal navigation stays in the active tab; new_tab() keeps prior tab open
            win.open_favorite_list(fav["id"])
            app.processEvents()
            assert win.current_view == "favorites"
            win.open_note_detail(n_simple["id"])
            app.processEvents()
            assert win.current_view == "note"
            open_btns = [b for b in win._open_items_strip.findChildren(QPushButton) if b.objectName() == "TaskbarActiveItem"]
            assert len(open_btns) == 1, f"Navigating in active tab must not leave extra tabs behind, got {len(open_btns)}"
            assert open_btns[0].property("active") == "true"

            # Open a second tab (+) and navigate to a section -> first tab remains intact on n_simple
            win.new_tab()
            app.processEvents()
            assert win.current_view == "forum"
            win.open_section(sec_id)
            app.processEvents()
            open_btns = [b for b in win._open_items_strip.findChildren(QPushButton) if b.objectName() == "TaskbarActiveItem"]
            assert len(open_btns) == 2
            assert sum(1 for b in open_btns if b.property("active") == "true") == 1
            win.switch_to_tab(0)
            app.processEvents()
            assert win.current_view == "note" and win.current_note_id == n_simple["id"]
            win.close_tab(1)
            app.processEvents()
            open_btns = [b for b in win._open_items_strip.findChildren(QPushButton) if b.objectName() == "TaskbarActiveItem"]
            assert len(open_btns) == 1

            # Consecutive comment selection & batch copy
            win.select_consecutive_comments(0, 1)
            app.processEvents()
            assert win._comment_sel_bar is not None and win._comment_sel_bar.isVisible()
            win._on_copy_selected_comments()
            clip_txt = app.clipboard().text()
            assert "التعليق الأول للاختبار" in clip_txt and "التعليق الثاني بعد التعديل" in clip_txt

            # Clickable hashtag opens Tag View
            win.open_tag_view("برمجة")
            app.processEvents()
            assert win.current_view == "tag" and win.current_tag == "برمجة"

            # Branded Facebook-style Emerald & Gold title bar: wordmark, no version badge, 3 action icons & stretching search
            assert win.title_bar.property("branded") == "true"
            assert win.title_bar.title_lbl.property("wordmark") == "true"
            assert win.title_bar.title_lbl.pixmap() is not None and not win.title_bar.title_lbl.pixmap().isNull()
            assert not win.title_bar.badge_lbl.isVisible() and win.title_bar.badge_lbl.text() == ""
            for tb_btn in (win.btn_favorites_menu, win.btn_title_add, win.btn_calendar, win.btn_title_radio):
                assert tb_btn.objectName() == "TitleActionBtn" and tb_btn.isVisible() and tb_btn.toolTip()
            assert win.btn_favorites_menu.text() == "🗂️", f"Favorites icon must be folders, got {win.btn_favorites_menu.text()!r}"
            assert win.btn_title_add.text() == "📝", f"Add icon must be note & pen, got {win.btn_title_add.text()!r}"
            assert win.btn_title_add.menu() is not None and len(win.btn_title_add.menu().actions()) >= len(NOTE_TYPES) + 3

            # Right sidebar vertical tabs are compact icon-only tiles in RTL with rich tooltip
            tab_rows = [f for f in win._open_items_strip.findChildren(QFrame) if f.objectName() == "EdgeVerticalTab"]
            assert tab_rows and tab_rows[0].layoutDirection() == Qt.RightToLeft
            tab_ic = tab_rows[0].findChild(QLabel, "NbItemIcon")
            tab_tx = tab_rows[0].findChild(QLabel, "NbItemText")
            assert tab_ic is not None and tab_tx is None and tab_rows[0].width() <= 44, "Tabs sidebar must be compact icon-only"

            # Opening a Favorites Folder shows nested sub-folders/pages; opening nested page shows hierarchical breadcrumb
            win.open_favorite_list(fav_folder["id"])
            app.processEvents()
            assert win.current_view == "favorites" and win.current_fav_list_id == fav_folder["id"]
            assert any(
                "مجلد فرعي" in lbl.text()
                for lbl in win._content_host.findChildren(QLabel)
            ), "Favorites folder view must render nested sub-folders"
            win.open_favorite_list(fav["id"])
            app.processEvents()
            bc_texts = " ".join(w.text() for w in [*win.bc_bar.findChildren(QPushButton), *win.bc_bar.findChildren(QLabel)])
            assert "مجلد التطوير" in bc_texts and "مجلد فرعي" in bc_texts and "قائمة التطوير" in bc_texts, bc_texts
            win.resize(900, 720)
            app.processEvents()
            w_narrow = win.title_search_input.width()
            win.resize(1260, 780)
            app.processEvents()
            w_wide = win.title_search_input.width()
            assert w_wide > w_narrow + 200, f"Title search bar must stretch across title bar ({w_narrow} -> {w_wide})"
            # Radio icon toggles radio bar and highlights active
            win.btn_title_radio.click()
            app.processEvents()
            assert win.radio_bar.isVisible() and win.btn_title_radio.property("active") == "true"
            win.btn_title_radio.click()
            app.processEvents()
            assert not win.radio_bar.isVisible() and win.btn_title_radio.property("active") == "false"

            # Inline live search in title bar populates dropdown and jumps directly to result
            win.title_search_input.setText("بايثون")
            win._run_inline_search()
            app.processEvents()
            assert win._search_popup.list_widget.count() >= 1
            win._search_popup.activate_current()
            app.processEvents()
            assert win.current_view in ("note", "tag", "section")

            # Audio Radio playback + auto-pause-on-typing toggle
            assert win.audio.start_radio(feed, 0)
            assert win.audio.is_playing
            win.audio.set_pause_on_typing(True)
            win.audio.notify_user_typing()
            assert not win.audio.is_playing, "Playback must auto-pause when typing is detected"
            win.audio.resume()
            assert win.audio.is_playing
            win.audio.set_pause_on_typing(False)
            win.audio.notify_user_typing()
            assert win.audio.is_playing, "Playback must continue when auto-pause-on-typing is disabled"
            win.audio.stop()

            # Always-on-Top pin preserves exact geometry/position/state and never re-centers or resizes
            from unittest.mock import patch
            from notebook_app.ui.components import title_bar as tb_mod

            win.setGeometry(140, 90, 980, 680)
            app.processEvents()
            geo_before = QRect(win.geometry())
            win.title_bar.btn_ontop.click()
            app.processEvents()
            assert win.title_bar.btn_ontop.isChecked() and win.title_bar.btn_ontop.property("active") == "true"
            assert win.geometry() == geo_before, f"Pinning must preserve geometry: {geo_before} != {win.geometry()}"
            win.title_bar.btn_ontop.click()
            app.processEvents()
            assert not win.title_bar.btn_ontop.isChecked() and win.title_bar.btn_ontop.property("active") == "false"
            assert win.geometry() == geo_before, f"Unpinning must preserve geometry: {geo_before} != {win.geometry()}"

            # Wayland KWin script generator & non-destructive DBus routing
            js_on = tb_mod._build_kwin_keep_above_js(4242, 'MOUSSAHAMDI "Gold"', True)
            assert "targetPid = 4242;" in js_on and "want = true;" in js_on and "workspace.windowList" in js_on
            js_off = tb_mod._build_kwin_keep_above_js(4242, "Title", False)
            assert "want = false;" in js_off
            kwin_calls: list[bool] = []
            with patch.object(tb_mod, "_is_wayland_platform", return_value=True), patch.object(
                tb_mod, "_set_ontop_kwin_dbus", side_effect=lambda _w, en: (kwin_calls.append(en) or True)
            ):
                win.title_bar.btn_ontop.click()
                app.processEvents()
                assert kwin_calls == [True] and win.title_bar.btn_ontop.isChecked() and win.geometry() == geo_before
                win.title_bar.btn_ontop.click()
                app.processEvents()
                assert kwin_calls == [True, False] and not win.title_bar.btn_ontop.isChecked() and win.geometry() == geo_before
            # Unsupported Wayland compositor reverts toggle cleanly without changing window geometry
            with patch.object(tb_mod, "_is_wayland_platform", return_value=True), patch.object(
                tb_mod, "_set_ontop_kwin_dbus", return_value=False
            ):
                win.title_bar.btn_ontop.click()
                app.processEvents()
                assert not win.title_bar.btn_ontop.isChecked() and win.geometry() == geo_before

            # Toggle 5%-margin fullscreen
            win.title_bar.toggle_maximize()
            app.processEvents()
            assert win.title_bar.is_expanded_fullscreen
            win.title_bar.toggle_maximize()
            app.processEvents()
            assert not win.title_bar.is_expanded_fullscreen

            # Verify LTR flips the vertical tabs sidebar (and its bottom gear) to the left side of the window
            win.lang_combo.setCurrentIndex(win.lang_combo.findData("en"))
            for _ in range(4):
                app.processEvents()
            assert win.sidebar.x() < win.content_card.x(), "Vertical tabs sidebar must sit on the left in LTR"
            assert win.btn_settings_gear.y() > win.btn_new_tab.y()

            win.close()
            print("[PASS] 10. v1.4.0 Taskbar, Favorites, Narrative Stats, Inline Search, 5% Fullscreen, Copy/Edit/Hashtags & Audio Radio")
        finally:
            db.dispose()


def test_bugfix_regressions() -> None:
    """Regression suite covering critical data-integrity, security, UI, calendar, audio, and script fixes."""
    import csv
    import math
    import sqlite3

    from PySide6.QtWidgets import QPushButton

    from notebook_app.core.database import _INDEX_DDL
    from notebook_app.core.i18n import icon_tooltip
    from notebook_app.services.unit_service import UnitService
    from notebook_app.services.validators import (
        compute_engineering_metrics,
        compute_meter_metrics,
        format_offset_minutes,
        parse_copied_coordinates,
        validate_bio_payload,
        validate_bookmark_payload,
        validate_contact_payload,
    )
    from notebook_app.services.weather_service import assess_water_suitability
    from notebook_app.ui.components.sketch_canvas import TouchSketchCanvas
    from notebook_app.ui.dialogs.note_dialog import NoteEditorDialog, SectionEditorDialog

    app = QApplication.instance() or QApplication(sys.argv)

    # 1. URL scheme security & host validation
    for bad_url in ("file:///etc/passwd", "javascript:alert(1)", "smb://host/share.exe", ".", "not a url"):
        try:
            validate_bookmark_payload({"url": bad_url})
            raise AssertionError(f"Expected rejection for {bad_url!r}")
        except ValueError:
            pass
    assert validate_bookmark_payload({"url": "http://localhost:8000"})["url"] == "http://localhost:8000"
    assert validate_bookmark_payload({"url": "www.example.com"})["url"] == "https://www.example.com"

    # 2. Units precision & validation, meter chronological sorting, bio round-trip, offset rounding, coords parser
    assert UnitService.convert(1.0, "mg", "t") == 1e-9
    try:
        UnitService.convert(10.0, "bogus", "bogus")
        raise AssertionError("Expected ValueError for unknown units")
    except ValueError:
        pass
    assert format_offset_minutes(59.6) == "1h"
    assert format_offset_minutes(1439.7) == "1d"
    mm = compute_meter_metrics(
        [{"reading_date": "2026-04-01", "value": 150.0}, {"reading_date": "2026-03-01", "value": 100.0}],
        unit_price=2.0,
    )
    assert mm["total_consumption"] == 50.0 and mm["estimated_cost"] == 100.0
    bio1 = validate_bio_payload({"measurements": [{"name": "Color", "value": "Dark Green"}]})
    bio2 = validate_bio_payload(bio1)
    assert bio2["measurements"][0]["value_text"] == "Dark Green"
    assert compute_engineering_metrics("[]", 40.0, 2.0, "prism")["area"] == 0.0
    assert parse_copied_coordinates("https://www.openstreetmap.org/?mlon=31.25&mlat=29.96") == [
        {"latitude": 29.96, "longitude": 31.25, "label": ""}
    ]
    assert parse_copied_coordinates("15 N Main St, 20 W Oak Ave") == []
    assert assess_water_suitability(-2.0, 7.0)["level"] == "danger"
    assert icon_tooltip("en", "🏠") == "🏠"

    # 3. Database / NoteService regressions
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "reg?100%20.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()
            secs = svc.list_note_accepting_sections()
            sec_id = secs[0]["id"]

            # 3a. Rolled-back update_note must NOT unlink existing image
            img_p = _write_dummy_png(tmp_dir / "keep.png")
            n_img = svc.create_note(
                "بطاقة اتصال اختبارية لحماية الصور",
                section_id=sec_id,
                note_type="contact",
                contact_data={"full_name": "Tester"},
                image_paths=[{"path": str(img_p), "caption": "keep"}],
            )
            stored_img = Path(n_img["images"][0]["path"])
            assert stored_img.exists()
            try:
                svc.update_note(
                    n_img["id"],
                    body="بطاقة اتصال اختبارية لحماية الصور",
                    note_type="contact",
                    contact_data={"full_name": "Tester", "latitude": "not-a-number"},
                    image_paths=[],
                )
                raise AssertionError("Expected ValueError for invalid contact latitude")
            except ValueError:
                pass
            assert stored_img.exists(), "Rolled-back update_note must not delete image file from disk"

            # 3b. Appointment timezone conversion to UTC
            appt = svc.create_note(
                body="موعد بتوقيت محلي",
                section_id=sec_id,
                note_type="appointment",
                appointment_data={
                    "start_at": "2026-06-01T10:00:00+02:00",
                    "end_at": "2026-06-01T11:00:00+02:00",
                },
            )
            assert appt["appointment_data"]["start_time"] == "08:00"
            hits = svc.list_appointments_in_range(
                datetime(2026, 6, 1, 7, 30, tzinfo=timezone.utc),
                datetime(2026, 6, 1, 8, 30, tzinfo=timezone.utc),
            )
            assert any(h["id"] == appt["id"] for h in hits)

            # 3c. Export keyset pagination on non-microsecond timestamps + SameFileError guard + 6 CSV columns
            con = sqlite3.connect(db.db_path)
            con.execute(
                "INSERT INTO notes (section_id, note_type, icon, body, tags, is_pinned, created_at, updated_at) "
                "VALUES (?, 'simple', '📝', 'ملاحظة بطابع زمني بدون ميكروثانية', '', 0, '2025-01-01 12:00:00', '2025-01-01 12:00:00')",
                (sec_id,),
            )
            con.commit()
            con.close()
            svc.db.data_version += 1
            same_dir_json = db.data_dir / "in_place_backup.json"
            exp_j = svc.export_with_images(same_dir_json)
            assert exp_j["notes_count"] >= 4
            exp_c = svc.export_with_images(tmp_dir / "out.csv")
            with (tmp_dir / "out.csv").open("r", encoding="utf-8-sig") as fh:
                header = next(csv.reader(fh))
            for col in ("meter_summary", "product_summary", "comparison_summary", "environment_summary", "bio_summary", "engineering_summary"):
                assert col in header

            # 3d. Audio atomicity, cross-note comment rejection, and orphan cleanup on delete
            wav = _write_dummy_wav(tmp_dir / "voice.wav", 0.2)
            n_a = svc.create_note("ملاحظة صوتية أولى لاختبار الحذف", section_id=sec_id)
            n_b = svc.create_note("ملاحظة صوتية ثانية لاختبار الربط", section_id=sec_id)
            cm_b = svc.add_comment(n_b["id"], "تعليق على الملاحظة الثانية")
            try:
                svc.add_audio_attachment(n_a["id"], wav, comment_id=cm_b["id"])
                raise AssertionError("Expected ValueError on cross-note comment audio attachment")
            except ValueError:
                pass
            before_cm_cnt = len(svc.list_comments(n_a["id"]))
            try:
                svc.add_comment(n_a["id"], "", audio_path=tmp_dir / "does_not_exist.wav")
                raise AssertionError("Expected ValueError on missing audio file")
            except ValueError:
                pass
            assert len(svc.list_comments(n_a["id"])) == before_cm_cnt
            au_a = svc.add_audio_attachment(n_a["id"], wav)
            au_path = Path(au_a["path"])
            assert au_path.exists()
            svc.delete_note(n_a["id"])
            assert not au_path.exists(), "delete_note must clean up orphaned audio files"

            # 3e. Currency NaN/Inf/USD validation, section cycle guard, empty note_types & #tag filter
            for bad_rate in (float("nan"), float("inf"), -5.0):
                try:
                    svc.set_manual_rate("EGP", bad_rate)
                    raise AssertionError("Expected ValueError for non-finite/non-positive rate")
                except ValueError:
                    pass
            try:
                svc.set_manual_rate("USD", 2.0)
                raise AssertionError("Expected ValueError when overriding USD base rate")
            except ValueError:
                pass
            parent_sec = svc.create_section("قسم أب", accepts_notes=False)
            child_sec = svc.create_section("قسم ابن", parent_id=parent_sec["id"], accepts_notes=True)
            try:
                svc.update_section(parent_sec["id"], parent_id=child_sec["id"], update_parent=True)
                raise AssertionError("Expected SECTION_CYCLE_NOT_ALLOWED")
            except ValueError:
                pass
            assert svc.list_notes(note_types=[]) == []
            n_tag = svc.create_note("ملاحظة اختبار وسم بهاشتاج", tags="تطوير", section_id=sec_id)
            assert any(r["id"] == n_tag["id"] for r in svc.list_notes(tag_filter="#تطوير"))

            # 3f. UI Dialog data-preservation, RTL alignment, sketch auto-commit, Calendar cross-year
            meter_n = svc.create_note(
                "عداد بصفر ابتدائي",
                section_id=sec_id,
                note_type="meter",
                meter_data={"meter_type": "water", "readings": [{"reading_date": "2026-01-01", "value": 0.0, "note": "بداية"}]},
            )
            ed = NoteEditorDialog(I18n("ar"), existing=meter_n, sections=secs, service=svc)
            assert bool(ed.body_ed.alignment() & Qt.AlignAbsolute)
            pl = ed.get_payload()
            assert len(pl["meter_data"]["readings"]) == 1 and pl["meter_data"]["readings"][0]["value"] == 0.0
            ed.close()

            sec_dlg = SectionEditorDialog(I18n("ar"), svc.list_sections(), existing=parent_sec)
            combo_ids = [sec_dlg.parent_combo.itemData(i) for i in range(sec_dlg.parent_combo.count())]
            assert child_sec["id"] not in combo_ids and parent_sec["id"] not in combo_ids
            sec_dlg.close()

            canvas = TouchSketchCanvas(interactive=True)
            canvas.set_tool("polygon")
            canvas._active_pts = [[0.0, 0.0], [40.0, 0.0], [40.0, 40.0]]
            sk = canvas.get_sketch_dict()
            assert len(sk["shapes"]) == 1 and sk["shapes"][0]["type"] == "polygon"

            # Cross-year appointment must not be counted in December of the next year
            svc.create_note(
                body="فعالية رأس السنة",
                section_id=sec_id,
                note_type="appointment",
                appointment_data={"start_at": "2025-12-30T10:00:00+00:00", "end_at": "2026-01-02T10:00:00+00:00"},
            )
            cal_2026 = CalendarDialog(svc, I18n("ar"), initial_view="year", anchor_date=date(2026, 6, 1))
            assert "12 • ديسمبر (1)" not in " ".join(b.text() for b in cal_2026.findChildren(QPushButton))
            cal_2026.close()

            # MainWindow safety: empty select_consecutive_comments, case-insensitive type filters,
            # and non-focus-stealing in-window search overlay (no Wayland/X11 flicker loop)
            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win.resize(1100, 740)
            win.show()
            app.processEvents()
            assert not win._search_popup.isWindow(), "Search popup must be an in-window overlay, not a Qt.Tool window"
            win.title_search_input.setFocus(Qt.MouseFocusReason)
            win.title_search_input.setText("تطوير")
            win._run_inline_search()
            for _ in range(5):
                app.processEvents()
            assert win._search_popup.isVisible()
            assert win.title_search_input.hasFocus()
            win.select_consecutive_comments(0, 5)
            win.set_note_type_filters(["Contact"])
            assert win.selected_note_types == {"contact"}
            win.close()

            # Script index drop parsing handles UNIQUE indexes cleanly
            for _table, _ddl in _INDEX_DDL:
                tokens = _ddl.split()
                idx_name = tokens[tokens.index("ON") - 1]
                assert idx_name != "EXISTS" and idx_name.isidentifier()

            app.processEvents()
            print("[PASS] 11. Comprehensive Bug-Fix Regressions (Security, Atomicity, Export, TZ, UI, Calendar, Scripts)")
        finally:
            db.dispose()


def test_radio_reliability_and_ffmpeg_log_suppression() -> None:
    """Verify silent FFmpeg startup (lazy init + log rules) and end-to-end Audio Radio reliability."""
    import subprocess
    from PySide6.QtCore import QEventLoop, QTimer

    app = QApplication.instance() or QApplication([])

    # 1. Subprocess startup must NOT print the qt.multimedia.ffmpeg banner
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    repo_root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, str(repo_root / "main.py"), "--demo", "--no-splash", "--smoke-test"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    assert proc.returncode == 0, f"Smoke test failed ({proc.returncode}): {combined}"
    assert "SMOKE_TEST_OK" in proc.stdout, combined
    assert "qt.multimedia.ffmpeg" not in combined, f"FFmpeg startup banner leaked:\n{combined}"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "radio_test.db")
        try:
            svc = NoteService(db)
            svc.seed_if_empty()
            sec_id = svc.list_note_accepting_sections()[0]["id"]
            n1 = svc.create_note("ملاحظة راديو أولى", section_id=sec_id, icon="🎵")
            n2 = svc.create_note("ملاحظة راديو ثانية", section_id=sec_id, icon="🎙️")

            w_old = _write_dummy_wav(tmp_dir / "old.wav", 0.25)
            w_bad = tmp_dir / "corrupt.wav"
            w_bad.write_bytes(b"NOT_A_VALID_WAV_STREAM")
            w_new = _write_dummy_wav(tmp_dir / "new.wav", 0.25)

            au_old = svc.add_audio_attachment(n1["id"], w_old, title="مقطع قديم", duration_ms=0)
            au_bad = svc.add_audio_attachment(n2["id"], w_bad, title="مقطع تالف", duration_ms=0)
            au_new = svc.add_audio_attachment(n2["id"], w_new, title="مقطع جديد", duration_ms=250)

            win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win.resize(1120, 720)
            win.show()
            app.processEvents()

            # 2. Lazy multimedia initialization: player is not created until playback starts
            assert win.audio._player is None, "QMediaPlayer must be initialized lazily, not on window startup"

            # 3. Opening Radio bar does NOT falsely highlight btn_settings_gear; transport controls stay LTR & non-overlapping
            win.btn_title_radio.click()
            app.processEvents()
            assert win.radio_bar.isVisible()
            assert win.radio_bar.minimumSizeHint().width() <= 600, f"Radio bar too wide: {win.radio_bar.minimumSizeHint()}"
            assert hasattr(win, "btn_radio_playlist") and win.btn_radio_playlist.isVisible()
            assert win.btn_title_radio.property("active") == "true"
            assert win.btn_settings_gear.property("active") != "true"
            assert (
                win.btn_radio_prev.geometry().right() < win.btn_radio_play.geometry().left()
                and win.btn_radio_play.geometry().right() < win.btn_radio_next.geometry().left()
                and win.btn_radio_next.geometry().right() < win.btn_radio_stop.geometry().left()
            ), "Transport controls must stay in standard LTR order [⏮ ▶ ⏭ ⏹] with zero overlap"
            win.audio.stop()

            # 4. Queue index must be updated BEFORE playback_changed fires on play_next / play_prev
            clean_feed = [it for it in svc.get_audio_radio_feed() if it["id"] != au_bad["id"]]
            assert len(clean_feed) == 2
            seen_states: list[tuple[bool, int | None, int]] = []
            win.audio.playback_changed.connect(
                lambda playing, it: seen_states.append((playing, it["id"] if it else None, win.audio.queue_index))
            )
            assert win.audio.start_radio(clean_feed, 0)
            assert win.audio.play_next()
            assert (True, clean_feed[1]["id"], 1) in seen_states, f"queue_index lagged behind playback_changed: {seen_states}"
            assert win.audio.play_prev()
            assert (True, clean_feed[0]["id"], 0) in seen_states, seen_states
            win.audio.stop()

            # 5. Corrupt clip in Radio queue emits playback_error and auto-skips to the next valid clip
            full_feed = svc.get_audio_radio_feed()
            assert [x["id"] for x in full_feed] == [au_new["id"], au_bad["id"], au_old["id"]]
            errors: list[str] = []
            discovered: list[tuple[int, int]] = []
            win.audio.playback_error.connect(lambda msg, _it: errors.append(msg))
            win.audio.duration_discovered.connect(lambda aid, d: discovered.append((aid, d)))

            import time as _time

            def _wait_until(pred, timeout_ms: int = 4000) -> bool:
                deadline = _time.monotonic() + (timeout_ms / 1000.0)
                while _time.monotonic() < deadline:
                    app.processEvents()
                    if pred():
                        return True
                    loop_w = QEventLoop()
                    QTimer.singleShot(30, loop_w.quit)
                    loop_w.exec()
                app.processEvents()
                return bool(pred())

            assert win.audio.start_radio(full_feed, 1)  # start directly on corrupt clip
            _wait_until(
                lambda: bool(errors)
                and win.audio.current_item is not None
                and win.audio.current_item["id"] == au_old["id"],
                timeout_ms=4000,
            )
            assert errors, "Corrupt clip must emit playback_error"
            assert win.audio.current_item is not None and win.audio.current_item["id"] == au_old["id"], (
                f"Radio must auto-skip corrupt clip to next valid clip, got {win.audio.current_item}"
            )
            # Wait for au_old to finish and verify end-of-queue + duration discovery
            _wait_until(
                lambda: win.audio.finished_queue
                and not win.audio.is_playing
                and any(aid == au_old["id"] and dur > 0 for aid, dur in discovered),
                timeout_ms=4000,
            )
            assert win.audio.finished_queue and not win.audio.is_playing
            assert any(aid == au_old["id"] and dur > 0 for aid, dur in discovered), discovered
            # Pressing Play on Radio bar after end-of-queue restarts cleanly from track 0 (newest)
            win._on_radio_play_pause()
            app.processEvents()
            assert win.audio.is_playing and win.audio.queue_index == 0 and win.audio.current_item["id"] == au_new["id"]

            # 6. Deleting the currently playing clip in Radio advances smoothly instead of showing radio_empty
            win.audio.remove_matching_items(audio_id=au_new["id"])
            app.processEvents()
            assert win.audio.is_playing and win.audio.current_item is not None
            assert win.audio.current_item["id"] != au_new["id"]
            assert win.btn_radio_track.text() != win.i18n.t("radio_empty")
            win.audio.stop()

            # 7. Single-clip playback syncs queue & enriches metadata so Next/Prev work relative to that clip
            win._on_play_single_clip(au_old)
            app.processEvents()
            assert win.audio.queue_index == len(win.audio.queue) - 1
            assert win.audio.current_item is not None and win.audio.current_item.get("note_excerpt")
            assert win.audio.play_prev()

            # 8. Seek, Volume & Mute controls + Open Tabs persistence across restart
            win.audio.seek(100)
            assert win.audio.position_ms == 100
            win.audio.set_volume(0.5)
            assert abs(win.audio.volume - 0.5) < 1e-6 and win.slider_radio_vol.value() == 50
            win.audio.toggle_mute()
            assert win.audio.is_muted and win.btn_radio_mute.text() == "🔇"
            win.audio.toggle_mute()
            assert not win.audio.is_muted and win.btn_radio_mute.text() == "🔊"

            # Open multiple tabs (Home, Section with filter, Note) -> close -> restore cleanly on new window
            win.go_home()
            win.new_tab("section", sec_id, switch=True)
            win.set_note_type_filters(["simple"])
            win.new_tab("note", n2["id"], switch=True)
            win.switch_to_tab(1)  # stay active on the filtered Section tab
            app.processEvents()
            assert len(win._open_items) == 3 and win._active_tab_idx == 1
            win.close()
            app.processEvents()

            win_restored = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
            win_restored.show()
            app.processEvents()
            assert len(win_restored._open_items) == 3, f"Expected 3 restored tabs, got {win_restored._open_items}"
            assert win_restored._active_tab_idx == 1
            assert win_restored.current_view == "section" and win_restored.current_section_id == sec_id
            assert win_restored.selected_note_types == {"simple"}
            assert [t["kind"] for t in win_restored._open_items] == ["forum", "section", "note"]
            win_restored.close()
            app.processEvents()

            # 9. Voice recording denoising (DC offset + 50/60Hz hum + background static reduction) & PCM converters
            import array as _array
            import math as _math
            import random as _random
            import struct as _struct
            import wave as _wave
            from notebook_app.services.audio_service import _pcm_bytes_to_mono_int16, clean_recorded_wav

            sr = 24000
            rng = _random.Random(42)
            noisy = _array.array("h")
            # 0.4s background static/hum + 0.4s speech tone + 0.4s background static/hum
            for i in range(int(sr * 1.2)):
                t = i / float(sr)
                hum = 900.0 * _math.sin(2.0 * _math.pi * 50.0 * t)
                hiss = rng.uniform(-650.0, 650.0)
                dc = 1200.0
                voice = 11000.0 * _math.sin(2.0 * _math.pi * 440.0 * t) if 0.4 <= t <= 0.8 else 0.0
                sample = max(-32767, min(32767, int(round(dc + hum + hiss + voice))))
                noisy.append(sample)
            noisy_path = tmp_dir / "noisy_voice.wav"
            with _wave.open(str(noisy_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(noisy.tobytes())

            def _rms(seg) -> float:
                return _math.sqrt(sum(v * v for v in seg) / float(max(1, len(seg))))

            before_quiet = _rms(noisy[: int(sr * 0.35)])
            assert clean_recorded_wav(noisy_path)
            with _wave.open(str(noisy_path), "rb") as wf:
                assert wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == sr
                cleaned = _array.array("h")
                cleaned.frombytes(wf.readframes(wf.getnframes()))
            assert len(cleaned) == len(noisy)
            assert abs(sum(cleaned) / float(len(cleaned))) < 40.0, "DC offset must be removed"
            after_quiet = _rms(cleaned[int(sr * 0.05) : int(sr * 0.32)])
            after_speech = _rms(cleaned[int(sr * 0.45) : int(sr * 0.75)])
            assert after_quiet < before_quiet * 0.45, f"Quiet static floor not reduced enough: {before_quiet:.1f} -> {after_quiet:.1f}"
            assert after_speech > after_quiet * 10.0, f"Speech SNR too low: speech={after_speech:.1f}, quiet={after_quiet:.1f}"

            # PCM format converters (float32 stereo & int32 mono)
            f32_stereo = _struct.pack("<4f", 0.5, 0.5, -0.5, -0.5)
            conv_f32 = _pcm_bytes_to_mono_int16(f32_stereo, channels=2, sample_format="float32")
            assert len(conv_f32) == 2 and abs(conv_f32[0] - 16384) <= 2 and abs(conv_f32[1] + 16384) <= 2
            i32_mono = _struct.pack("<2i", 16384 << 16, -(16384 << 16))
            conv_i32 = _pcm_bytes_to_mono_int16(i32_mono, channels=1, sample_format="int32")
            assert list(conv_i32) == [16384, -16384]

            print("[PASS] 12. Radio Reliability, Corrupt-Clip Recovery, Voice Denoising & Silent FFmpeg Startup")
        finally:
            db.dispose()


def test_suggested_tags_200_six_languages_and_editor_ui() -> None:
    from notebook_app.core.suggested_tags import (
        COMMON_TAGS,
        COMMON_TAGS_COUNT,
        DEFAULT_SUGGESTION_BATCH_SIZE,
        SuggestedTagDeck,
        get_common_tags,
    )
    from notebook_app.services.validators import split_tags
    from notebook_app.ui.dialogs.note_dialog import NoteEditorDialog

    # 1. Catalog verification: exactly 200 unique, clean tags in all 6 languages + translations
    assert COMMON_TAGS_COUNT == 200
    for lang in SUPPORTED_LANGS:
        tags = get_common_tags(lang)
        assert lang in COMMON_TAGS
        assert len(tags) == 200, f"Expected 200 tags for {lang}, got {len(tags)}"
        lowered = [t.lower() for t in tags]
        assert len(set(lowered)) == 200, f"Duplicate tags found in {lang}"
        for tg in tags:
            assert tg == tg.strip() and tg, f"Blank tag in {lang}"
            assert split_tags(tg) == [tg], f"Tag contains invalid delimiter in {lang}: {tg!r}"

        i18n = I18n(lang)
        for key in ("lbl_suggested_tags", "btn_shuffle_tags", "tip_shuffle_tags"):
            txt = i18n.t(key)
            assert txt and txt != key, f"Missing translation {key} for {lang}"
        assert "test" in i18n.t("tip_toggle_suggested_tag", tag="test")

        # Deck covers all 200 tags cleanly across 20 consecutive batches of 10
        deck = SuggestedTagDeck(lang)
        covered: set[str] = set()
        prev_batch: list[str] = []
        for _ in range(20):
            batch = deck.next_batch(10, avoid=prev_batch)
            assert len(batch) == 10
            assert not (set(x.lower() for x in batch) & set(x.lower() for x in prev_batch))
            covered.update(x.lower() for x in batch)
            prev_batch = batch
        assert len(covered) == 200, f"Deck did not cover all 200 tags for {lang}"

    # 2. NoteEditorDialog UI verification across all 6 languages (add/remove/sync/shuffle)
    app = QApplication.instance() or QApplication([])
    sections = [{"id": 1, "name": "General", "icon": "📝"}]
    for lang in SUPPORTED_LANGS:
        i18n = I18n(lang)
        catalog_set = set(get_common_tags(lang))
        dlg = NoteEditorDialog(i18n, theme="light", scheme="emerald", sections=sections, default_section_id=1)
        try:
            assert dlg.btn_shuffle_tags.text() == i18n.t("btn_shuffle_tags")
            first_batch = list(dlg._current_suggested_tags)
            assert len(first_batch) == DEFAULT_SUGGESTION_BATCH_SIZE
            assert set(first_batch).issubset(catalog_set)

            # Click first two suggested chips -> added to tags_ed & marked checked
            t0, t1 = first_batch[0], first_batch[1]
            dlg._tag_suggestion_btns[t0].click()
            app.processEvents()
            assert split_tags(dlg.tags_ed.text()) == [t0]
            assert dlg._tag_suggestion_btns[t0].isChecked()

            dlg._tag_suggestion_btns[t1].click()
            app.processEvents()
            assert split_tags(dlg.tags_ed.text()) == [t0, t1]
            assert dlg._tag_suggestion_btns[t1].isChecked()

            # Click first chip again -> removed from tags_ed & unchecked
            dlg._tag_suggestion_btns[t0].click()
            app.processEvents()
            assert split_tags(dlg.tags_ed.text()) == [t1]
            assert not dlg._tag_suggestion_btns[t0].isChecked()

            # Manual text edit syncs chip checked state
            t2 = first_batch[2]
            dlg.tags_ed.setText(f"{t1}, {t2}")
            app.processEvents()
            assert dlg._tag_suggestion_btns[t1].isChecked()
            assert dlg._tag_suggestion_btns[t2].isChecked()

            # Click "Change suggestions" -> fresh batch, excluding already selected & previous batch
            dlg.btn_shuffle_tags.click()
            app.processEvents()
            second_batch = list(dlg._current_suggested_tags)
            assert len(second_batch) == DEFAULT_SUGGESTION_BATCH_SIZE
            assert set(second_batch).issubset(catalog_set)
            assert not (set(second_batch) & set(first_batch)), f"Shuffle repeated previous batch in {lang}"
            assert t1 not in second_batch and t2 not in second_batch
            # Already-entered tags remain preserved in tags_ed and get_payload()
            assert split_tags(dlg.get_payload()["tags"]) == [t1, t2]
        finally:
            dlg.close()
            dlg.deleteLater()
            app.processEvents()

    print("[PASS] 13. 200 Common Suggested Tags in All 6 Languages & NoteEditorDialog Shuffle/Toggle UI")


def test_compound_two_column_layout_and_keyboard_navigation() -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QPushButton, QTextEdit

    from notebook_app.ui.dialogs.about_dialog import AboutDialog
    from notebook_app.ui.dialogs.currency_dialog import CurrencyRatesDialog
    from notebook_app.ui.dialogs.note_dialog import (
        DescriptionEditorDialog,
        ImageDescriptorDialog,
        NoteEditorDialog,
        SectionEditorDialog,
    )
    from notebook_app.ui.dialogs.unit_converter_dialog import UnitConverterDialog

    app = QApplication.instance() or QApplication([])
    sections = [{"id": 1, "name": "عام", "icon": "📝"}]

    # 1. RTL (Arabic): Simple = 1 column; All 12 Compound Types = 2 columns (Col1 Right -> Col2 Left)
    dlg_ar = NoteEditorDialog(I18n("ar"), theme="light", scheme="emerald", sections=sections, default_section_id=1)
    try:
        dlg_ar.show()
        app.processEvents()
        # Simple note uses 1 column
        assert dlg_ar._col2_widget.isHidden()
        assert dlg_ar._meta_panel.parentWidget() is dlg_ar._col1_widget
        assert dlg_ar.body_ed.tabChangesFocus()

        # Every compound type switches cleanly to 2 columns with Col1 on the right and Col2 on the left
        for nt in NOTE_TYPES:
            if nt == "simple":
                continue
            dlg_ar._on_type_chip_clicked(nt)
            app.processEvents()
            assert not dlg_ar._col2_widget.isHidden(), f"Expected 2-column mode for compound type {nt}"
            assert dlg_ar._meta_panel.parentWidget() is dlg_ar._col2_widget
            assert dlg_ar._col1_widget.x() > dlg_ar._col2_widget.x(), (
                f"In RTL, Col1 must be on the right of Col2 for {nt}: "
                f"col1.x={dlg_ar._col1_widget.x()}, col2.x={dlg_ar._col2_widget.x()}"
            )
            assert abs(dlg_ar._col1_widget.y() - dlg_ar._col2_widget.y()) <= 6
            assert dlg_ar.height() <= 700, f"Compound dialog too tall for {nt}: {dlg_ar.height()}px"

        # Verify Citation QTextEdit also passes Tab focus
        dlg_ar._on_type_chip_clicked("citation")
        app.processEvents()
        assert dlg_ar.cit_quote_ed.tabChangesFocus()

        # Verify exact keyboard tab order on Contact compound form:
        # Header -> Col1 (Right, top->bottom) -> Col2 (Left, top->bottom) -> Footer buttons
        dlg_ar._on_type_chip_clicked("contact")
        app.processEvents()
        chain = dlg_ar._kb_nav.chain
        assert dlg_ar.sec_combo in chain
        assert dlg_ar.body_ed in chain
        assert dlg_ar.c_name_ed in chain
        assert dlg_ar.c_email_ed in chain
        assert dlg_ar.c_lng_ed in chain
        assert dlg_ar.tags_ed in chain
        assert dlg_ar.btn_shuffle_tags in chain
        assert dlg_ar.chk_pinned in chain
        assert dlg_ar.btn_add_img in chain
        assert dlg_ar.btn_cancel in chain
        assert dlg_ar.btn_save in chain

        idx = chain.index
        assert (
            idx(dlg_ar.sec_combo)
            < idx(dlg_ar.body_ed)
            < idx(dlg_ar.c_name_ed)
            < idx(dlg_ar.c_email_ed)
            < idx(dlg_ar.c_lng_ed)
            < idx(dlg_ar.tags_ed)
            < idx(dlg_ar.btn_shuffle_tags)
            < idx(dlg_ar.chk_pinned)
            < idx(dlg_ar.btn_add_img)
            < idx(dlg_ar.btn_cancel)
            < idx(dlg_ar.btn_save)
        ), "Tab order must flow Header -> Col1 -> Col2 -> Footer buttons"

        for w in chain:
            assert w.focusPolicy() == Qt.StrongFocus, f"Widget {w} missing StrongFocus"

        # Pressing Enter on focused btn_shuffle_tags clicks it and rotates suggested tags
        before_tags = list(dlg_ar._current_suggested_tags)
        dlg_ar.btn_shuffle_tags.setFocus(Qt.TabFocusReason)
        app.processEvents()
        ev_enter = QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier)
        QApplication.sendEvent(dlg_ar.btn_shuffle_tags, ev_enter)
        app.processEvents()
        assert list(dlg_ar._current_suggested_tags) != before_tags

        # Pressing Left arrow in RTL on btn_cancel advances focus to btn_save; Right moves back
        dlg_ar.btn_cancel.setFocus(Qt.TabFocusReason)
        app.processEvents()
        QApplication.sendEvent(dlg_ar.btn_cancel, QKeyEvent(QEvent.KeyPress, Qt.Key_Left, Qt.NoModifier))
        app.processEvents()
        assert app.focusWidget() is dlg_ar.btn_save
        QApplication.sendEvent(dlg_ar.btn_save, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
        app.processEvents()
        assert app.focusWidget() is dlg_ar.btn_cancel

        # Dynamic row addition updates keyboard chain to include newly added inputs & delete button
        dlg_ar._add_phone_row("Work", "+201000000000")
        app.processEvents()
        new_chain = dlg_ar._kb_nav.chain
        _pw, l_ed, n_ed = dlg_ar._phone_rows[-1]
        assert l_ed in new_chain and n_ed in new_chain
        assert new_chain.index(l_ed) < new_chain.index(n_ed) < new_chain.index(dlg_ar.tags_ed)
    finally:
        dlg_ar.close()
        dlg_ar.deleteLater()
        app.processEvents()

    # 2. LTR (English): Col1 on LEFT, Col2 on RIGHT
    dlg_en = NoteEditorDialog(I18n("en"), theme="dark", scheme="ocean", sections=sections, default_section_id=1)
    try:
        dlg_en.show()
        dlg_en._on_type_chip_clicked("appointment")
        app.processEvents()
        assert not dlg_en._col2_widget.isHidden()
        assert dlg_en._col1_widget.x() < dlg_en._col2_widget.x(), "In LTR, Col1 must be on the left of Col2"
        chain_en = dlg_en._kb_nav.chain
        assert chain_en.index(dlg_en.appt_start_ed) < chain_en.index(dlg_en.appt_end_ed) < chain_en.index(dlg_en.tags_ed)
    finally:
        dlg_en.close()
        dlg_en.deleteLater()
        app.processEvents()

    # 3. Other form dialogs all have keyboard navigation reaching inputs, QTextEdits, and buttons
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db = DatabaseManager(tmp_dir / "kb_nav.db")
        try:
            svc = NoteService(db)
            other_dialogs = [
                SectionEditorDialog(I18n("ar"), sections=sections),
                ImageDescriptorDialog(I18n("ar"), filename="test.png"),
                DescriptionEditorDialog(I18n("ar"), current_desc="وصف"),
                UnitConverterDialog(I18n("ar")),
                CurrencyRatesDialog(svc, I18n("ar")),
                AboutDialog(I18n("ar"), db_path=tmp_dir / "kb_nav.db"),
            ]
            for d in other_dialogs:
                try:
                    nav = getattr(d, "_keyboard_nav", None)
                    assert nav is not None, f"{type(d).__name__} missing FormKeyboardNavigator"
                    ch = nav.chain
                    assert ch, f"{type(d).__name__} has empty focus chain"
                    assert any(isinstance(w, QPushButton) for w in ch), f"{type(d).__name__} buttons not in tab chain"
                    for te in d.findChildren(QTextEdit):
                        assert te.tabChangesFocus(), f"{type(d).__name__} QTextEdit still traps Tab"
                finally:
                    d.close()
                    d.deleteLater()
            app.processEvents()
        finally:
            db.dispose()

    print("[PASS] 14. Two-Column Compound Note Editor Layout (RTL/LTR) & Full Keyboard Navigation Across All Forms")


def test_voice_notes_export_and_import() -> None:
    import wave as _wave
    import zipfile as _zipfile

    def _make_wav(path: Path, seconds: float = 0.25, sr: int = 16000) -> Path:
        n = int(sr * seconds)
        with _wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(b"\x10\x00" * n)
        return path

    # 1. Verify all 6 languages have all voice export/import i18n keys
    for lang in SUPPORTED_LANGS:
        i18n = I18n(lang)
        for key in (
            "btn_export_voice_notes",
            "btn_import_voice_notes",
            "tip_audio_export",
            "voice_export_empty",
            "voice_clip_export_success",
            "voice_import_empty",
        ):
            assert i18n.t(key) != key and i18n.t(key).strip()
        assert "3" in i18n.t("voice_export_success", clips=3, notes=2)
        assert "3" in i18n.t("voice_import_success", clips=3, notes=2)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_src = DatabaseManager(tmp_dir / "src.db")
        db_dst = DatabaseManager(tmp_dir / "dst.db")
        try:
            svc_src = NoteService(db_src)
            svc_src.seed_if_empty()
            sec_id = svc_src.list_note_accepting_sections()[0]["id"]

            wav1 = _make_wav(tmp_dir / "meeting_memo.wav", 0.30)
            wav2 = _make_wav(tmp_dir / "comment_reply.wav", 0.20)
            wav3 = _make_wav(tmp_dir / "standalone_idea.wav", 0.15)

            n1 = svc_src.create_note(
                "ملاحظة صوتية مهمة حول خطة العمل الأسبوعية",
                tags="عمل، صوت",
                is_pinned=True,
                section_id=sec_id,
                icon="🎙️",
            )
            au1 = svc_src.add_audio_attachment(n1["id"], wav1, title="تسجيل الاجتماع", duration_ms=300)
            cm1 = svc_src.add_comment(
                n1["id"],
                "تعليق صوتي إضافي على الاجتماع",
                icon="💬",
                audio_path=wav2,
                audio_duration_ms=200,
                audio_title="رد صوتي",
            )
            assert cm1["audio_attachments"]

            # 2. Export single voice clip and verify exact byte fidelity
            single_out = tmp_dir / "exported_single" / "clip_copy.wav"
            res_single = svc_src.export_audio_clip(au1["id"], single_out)
            assert Path(res_single["export_file"]).read_bytes() == wav1.read_bytes()

            # 3. Full export_with_images also exports audio/ files
            json_out = tmp_dir / "full_export" / "notes.json"
            exp_full = svc_src.export_with_images(json_out)
            assert exp_full["audio_count"] >= 1
            assert (tmp_dir / "full_export" / "audio").is_dir()

            # 4. Export all voice notes to portable .zip archive
            archive_zip = tmp_dir / "voice_backup.zip"
            res_exp = svc_src.export_voice_notes(archive_zip)
            assert res_exp["clips_count"] == 2
            assert res_exp["notes_count"] == 1
            assert archive_zip.is_file()

            # 5. Import .zip archive into brand-new empty DB and verify full restoration
            svc_dst = NoteService(db_dst)
            res_imp = svc_dst.import_voice_notes(archive_zip)
            assert res_imp["clips_count"] == 2
            assert res_imp["notes_count"] == 1
            imported_note = svc_dst.get_note(res_imp["note_ids"][0])
            assert imported_note is not None
            assert "خطة العمل" in imported_note["body"]
            assert imported_note["is_pinned"] is True
            assert "عمل" in imported_note["tags_list"]
            assert len(imported_note["audio_attachments"]) == 1
            assert imported_note["audio_attachments"][0]["title"] == "تسجيل الاجتماع"
            assert imported_note["audio_attachments"][0]["duration_ms"] == 300
            assert Path(imported_note["audio_attachments"][0]["path"]).read_bytes() == wav1.read_bytes()
            imported_comments = svc_dst.list_comments(imported_note["id"])
            assert len(imported_comments) == 1
            assert len(imported_comments[0]["audio_attachments"]) == 1
            assert imported_comments[0]["audio_attachments"][0]["title"] == "رد صوتي"
            assert Path(imported_comments[0]["audio_attachments"][0]["path"]).read_bytes() == wav2.read_bytes()

            # 6. Import standalone audio file directly
            res_raw = svc_dst.import_voice_notes([wav3])
            assert res_raw["clips_count"] == 1 and res_raw["notes_count"] == 1
            n_raw = svc_dst.get_note(res_raw["note_ids"][0])
            assert n_raw is not None and len(n_raw["audio_attachments"]) == 1
            assert Path(n_raw["audio_attachments"][0]["path"]).read_bytes() == wav3.read_bytes()

            # 7. Plain zip (without manifest) + zip-slip rejection
            plain_zip = tmp_dir / "plain_audio.zip"
            with _zipfile.ZipFile(plain_zip, "w") as zf:
                zf.write(wav3, arcname="folder/safe_clip.wav")
                zf.writestr("../evil.wav", b"RIFF0000WAVE")
            res_plain = svc_dst.import_voice_notes(plain_zip)
            assert res_plain["clips_count"] == 1 and res_plain["notes_count"] == 1
            assert not (db_dst.audio_dir.parent / "evil.wav").exists()

            # 8. UI integration checks: AudioClipWidget export btn, Radio Bar buttons, Settings Menu & Palette
            app = QApplication.instance() or QApplication([])
            win = NotebookMessengerWindow(svc_dst, lang="ar", theme="light", scheme="emerald")
            try:
                app.processEvents()
                menu = win._build_settings_gear_menu()
                menu_keys = {a.data() for a in menu.actions() if a.data()}
                assert "export_voice" in menu_keys and "import_voice" in menu_keys
                assert win.btn_radio_export_voice.toolTip() == win.i18n.t("btn_export_voice_notes")
                assert win.btn_radio_import_voice.toolTip() == win.i18n.t("btn_import_voice_notes")
                pal_titles = {c.title for c in win.build_palette_commands()}
                assert win.i18n.t("btn_export_voice_notes") in pal_titles
                assert win.i18n.t("btn_import_voice_notes") in pal_titles

                win.open_note_detail(imported_note["id"])
                app.processEvents()
                assert win._audio_widgets, "Expected AudioClipWidget on note detail"
                aw = win._audio_widgets[0]
                assert aw.btn_export is not None
                aw.export_requested.disconnect(win._on_export_single_audio_clip)
                fired: list[dict] = []
                aw.export_requested.connect(lambda c: fired.append(c))
                aw.btn_export.click()
                assert len(fired) == 1 and fired[0]["id"] == aw.clip["id"]
            finally:
                win.close()
                win.deleteLater()
                app.processEvents()
        finally:
            db_src.dispose()
            db_dst.dispose()

    print("[PASS] 15. Voice Notes Export & Import (Single Clip, Portable ZIP Archive, Standalone Audio, Zip-Slip Guard & UI)")


def test_spectral_noise_reduction_and_low_mic_handling() -> None:
    import array as _array
    import math as _math
    import random as _random
    import wave as _wave

    from notebook_app.services.audio_service import LOW_MIC_LEVEL, clean_recorded_wav, recorded_speech_level
    from notebook_app.services.noise_reduction import reduce_noise

    def _rms(seg) -> float:
        return _math.sqrt(sum(v * v for v in seg) / float(max(1, len(seg))))

    def _bursts(sr: int, seconds: float = 3.0) -> list[float]:
        out = []
        for i in range(int(sr * seconds)):
            t = i / sr
            on = int(t / 0.3) % 2 == 1
            out.append(sum(3000.0 / h * _math.sin(2 * _math.pi * 180 * h * t) for h in (1, 2, 3, 5)) if on else 0.0)
        return out

    # 1. Spectral noise reduction works during speech AND pauses across sample rates
    for sr in (16000, 44100, 48000):
        clean = _bursts(sr)
        rng = _random.Random(7)
        noisy = [v + rng.gauss(0.0, 400.0) for v in clean]
        out = reduce_noise(noisy, sr)
        assert len(out) == len(noisy)
        pause = slice(int(sr * 0.65), int(sr * 0.85))
        speech = slice(int(sr * 0.95), int(sr * 1.15))
        assert _rms(out[pause]) < 0.3 * _rms(noisy[pause])
        err_before = _rms([a - b for a, b in zip(noisy[speech], clean[speech])])
        err_after = _rms([a - b for a, b in zip(out[speech], clean[speech])])
        assert err_after < 0.6 * err_before

    # 2. Clean speech preserved & edge inputs safe
    clean48 = _bursts(48000)
    out48 = reduce_noise(clean48, 48000)
    assert _rms([a - b for a, b in zip(out48, clean48)]) < 0.08 * _rms(clean48)
    assert reduce_noise([1.0, -1.0] * 50, 48000) == [1.0, -1.0] * 50
    assert reduce_noise([0.0] * 48000, 48000) == [0.0] * 48000
    assert len(reduce_noise([100.0] * 12345, 8000)) == 12345

    # 3. Weak microphone levels + mouse-click spike still normalize to audible speech
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, (voice, noise) in enumerate(((0.06, 8.0), (0.2, 60.0), (1.0, 100.0), (2.5, 30.0))):
            sr = 48000
            rng = _random.Random(3)
            samples = [v * voice + rng.gauss(0.0, noise) for v in _bursts(sr)]
            samples[100] = 20000.0
            wav_p = tmp_dir / f"mic_{idx}.wav"
            with _wave.open(str(wav_p), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(_array.array("h", (max(-32767, min(32767, int(v))) for v in samples)).tobytes())
            assert clean_recorded_wav(wav_p)
            assert recorded_speech_level(wav_p) > 1500

        # Near-silent clip triggers LOW_MIC_LEVEL detection
        silent_p = tmp_dir / "dead_mic.wav"
        with _wave.open(str(silent_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(_array.array("h", [5] * 16000).tobytes())
        assert 0.0 <= recorded_speech_level(silent_p) < LOW_MIC_LEVEL

    # 4. All 6 languages have err_mic_level_low
    for lang in SUPPORTED_LANGS:
        txt = I18n(lang).t("err_mic_level_low")
        assert txt and txt != "err_mic_level_low"

    print("[PASS] 16. Spectral Noise Reduction (voice_fix_v2), Weak-Mic Normalization & Low-Mic Warning")


def test_v160_gold_languages_voice_first_random_icons_and_sync():
    """Verify v1.6.5 Gold: 10 languages (+zh/ja/ru/tr), Voice-First UI, random voice icons & prominent USB Sync."""
    from notebook_app import __full_title__, __release_tag__, __version__
    from notebook_app.core.i18n import LANG_LABELS, TRANSLATIONS
    from notebook_app.core.suggested_tags import COMMON_TAGS, COMMON_TAGS_COUNT
    from notebook_app.core.theme import SUPPORTED_SCHEMES, scheme_label
    from notebook_app.core.voice_icons import VOICE_NOTE_ICONS
    from notebook_app.ui.dialogs.quick_voice_dialog import QuickVoiceNoteDialog
    from notebook_app.ui.dialogs.usb_sync_dialog import UsbSyncDialog

    assert __version__ == "1.8.5"
    assert __release_tag__ == "1.8.5 Gold"
    assert __full_title__ == "MOUSSAHAMDI Notebook 1.8.5 Gold"

    # 1. All 10 languages including zh, ja, ru, tr
    for req_lang in ("ar", "en", "fr", "es", "de", "it", "zh", "ja", "ru", "tr"):
        assert req_lang in SUPPORTED_LANGS
        assert req_lang in LANG_LABELS
        assert req_lang in TRANSLATIONS
        assert len(COMMON_TAGS[req_lang]) == COMMON_TAGS_COUNT
        tr = I18n(req_lang)
        assert tr.t("btn_quick_voice_note") != "btn_quick_voice_note"
        assert tr.t("btn_usb_sync") != "btn_usb_sync"
        assert tr.t("usb_sync_title") != "usb_sync_title"
        for sc in SUPPORTED_SCHEMES:
            assert scheme_label(sc, req_lang)

    # 2. Random voice icons avoid recent repeats and persist on Quick Voice Notes
    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "v160.db")
        try:
            svc = NoteService(db)
            wav1 = _write_dummy_wav(Path(tmp) / "v1.wav", 0.4)
            wav2 = _write_dummy_wav(Path(tmp) / "v2.wav", 0.4)

            res1 = svc.create_quick_voice_note(wav1, duration_ms=400, title="First Voice")
            res2 = svc.create_quick_voice_note(wav2, duration_ms=400, title="Second Voice")
            assert res1["icon"] in VOICE_NOTE_ICONS
            assert res2["icon"] in VOICE_NOTE_ICONS
            assert res1["icon"] != res2["icon"], "Consecutive quick voice notes should get distinct random icons"
            assert res1["audio"]["icon"] == res1["icon"]
            assert res1["note"]["icon"] == res1["icon"]

            # Re-rolling clip icon updates DB
            rerolled = svc.update_audio_icon(res1["audio"]["id"])
            assert rerolled is not None and rerolled["icon"] in VOICE_NOTE_ICONS

            # Voice filter returns only notes with audio
            sec_id = res1["note"]["section_id"]
            svc.create_note(body="Plain text note without voice clip", section_id=sec_id)
            voice_page = svc.list_notes_page(section_id=sec_id, note_types=["voice"])
            assert len(voice_page["items"]) == 2

            # 3. MainWindow exposes Prominent USB Sync buttons (Quick Voice Note UI removed in favor of Radio Hub)
            win = NotebookMessengerWindow(svc)
            win.show()
            app.processEvents()
            assert not hasattr(win, "btn_title_voice")
            assert hasattr(win, "btn_title_usb_sync") and win.btn_title_usb_sync.isVisible()
            assert not hasattr(win, "btn_sidebar_voice")
            assert hasattr(win, "btn_sidebar_usb_sync")
            assert "voice" in win._type_filter_btns

            # Switch to Chinese, Japanese, Russian, Turkish cleanly
            for lg in ("zh", "ja", "ru", "tr"):
                win._set_lang_direct(lg)
                app.processEvents()
                assert win.i18n.lang == lg

            # Quick Voice Dialog & USB Sync Dialog open cleanly
            qdlg = QuickVoiceNoteDialog(svc, win.audio, win.i18n, parent=win)
            assert qdlg.lbl_icon_preview.text() in VOICE_NOTE_ICONS
            qdlg.close()

            sdlg = UsbSyncDialog(db, win.i18n, parent=win)
            sdlg.close()

            win.close()
        finally:
            db.dispose()
    print("[PASS] 17. v1.8.5 Gold: 10 Languages (+zh/ja/ru/tr), Voice-First Random Icons & Prominent USB Sync")


def test_v185_gold_four_hub_order_photos_reels_and_radio_markers():
    """Verify v1.8.5 Gold Desktop:
    1. Exact 4-hub order: Written Notes -> Photos -> Videos (8s Reels) -> Radio
    2. Photo Album + Document Scanner + Visual Properties (flower color) + Contact Linking
    3. 8s Video Reels + Daily Like (max 1/day cumulative) + Daily Views (max 5/day) + Carpet/Wall properties
    4. Radio Second-by-Second Timestamp Markers & comment search
    """
    from datetime import datetime
    from PySide6.QtGui import QColor, QImage
    from notebook_app import __full_title__, __release_tag__, __version__
    from notebook_app.services.media_hub_service import (
        DOCUMENT_SCAN_MODES,
        DocumentScannerEngine,
        ReelRules,
    )

    assert __version__ == "1.8.5"
    assert __release_tag__ == "1.8.5 Gold"
    assert __full_title__ == "MOUSSAHAMDI Notebook 1.8.5 Gold"

    # 1. All 4 hub labels exist across all 10 languages
    for lg in SUPPORTED_LANGS:
        tr = I18n(lg)
        for k in ("hub_notes", "hub_photos", "hub_videos", "hub_radio", "tip_radio_add_marker"):
            assert tr.t(k) != k and tr.t(k).strip()

    # 2. Pure-Qt Document Scanner Engine (all 5 modes + 90° rotation + crop)
    src_img = QImage(120, 80, QImage.Format_RGB888)
    src_img.fill(QColor(235, 232, 222))
    for x in range(20, 100):
        for y in range(32, 38):
            src_img.setPixelColor(x, y, QColor(25, 25, 40))
    for mode in DOCUMENT_SCAN_MODES:
        out_img = DocumentScannerEngine.process_qimage(
            src_img,
            mode=mode,
            rotation_turns=1,
            crop_left=0.1,
            crop_right=0.1,
        )
        assert not out_img.isNull()
        assert 62 <= out_img.width() <= 66
        assert out_img.height() == 120

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseManager(Path(tmp) / "v185.db")
        try:
            svc = NoteService(db)
            mh = svc.media_hub

            # Create a contact to link to photos & video memories
            contact = mh.create_quick_contact("أحمد محمود", "+201001234567")
            cid = contact["note_id"]

            # 3. Photo Album + Document Scanner + Visual Properties (flower color)
            img_path = Path(tmp) / "flower_doc.jpg"
            src_img.save(str(img_path), "JPG", 90)
            p_doc = mh.create_photo_note(
                img_path,
                caption="محاضرة النباتات الأسبوعية",
                media_kind="document",
                category="محاضرات",
                properties=[{"key": "لون الزهرة", "value": "أحمر"}],
                contact_note_ids=[cid],
            )
            p_hand = mh.create_photo_note(
                img_path,
                caption="ملخص بخط اليد للدرس",
                media_kind="handwritten",
                category="ملاحظات يدوية",
                properties=[{"key": "المادة", "value": "أحياء"}],
            )
            assert p_doc["media_kind"] == "document"
            assert p_hand["media_kind"] == "handwritten"
            found_flower = mh.list_album_images(query="لون الزهرة")
            assert len(found_flower) == 1 and found_flower[0]["id"] == p_doc["id"]
            found_by_contact = mh.list_album_images(contact_note_id=cid)
            assert len(found_by_contact) == 1 and found_by_contact[0]["id"] == p_doc["id"]

            # 4. 8-second Video Reels: Daily Like (max 1/day cumulative) & Daily Views (max 5/day)
            vid_path = Path(tmp) / "clip8s.mp4"
            vid_path.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
            reel = mh.create_video_reel(
                vid_path,
                caption="ذكرى عائلية في الصالة",
                category="ذكريات",
                duration_ms=14000,
                properties=[
                    {"key": "لون السجادة", "value": "أزرق"},
                    {"key": "لون الحائط", "value": "أبيض"},
                ],
                contact_note_ids=[cid],
            )
            rid = reel["id"]
            assert reel["duration_ms"] == ReelRules.MAX_REEL_DURATION_MS == 8000

            # Search video reel by carpet/wall color and linked contact
            assert len(mh.list_video_reels(query="لون السجادة")) == 1
            assert len(mh.list_video_reels(query="أبيض")) == 1
            assert len(mh.list_video_reels(contact_note_id=cid)) == 1

            day1 = datetime(2026, 12, 18, 12, 0, 0)
            day2 = datetime(2026, 12, 19, 12, 0, 0)

            # Daily Like rule
            l1 = mh.record_reel_like(rid, now=day1)
            assert l1["added"] is True and l1["total_likes"] == 1 and l1["liked_today"] is True
            l2 = mh.record_reel_like(rid, now=day1)
            assert l2["added"] is False and l2["total_likes"] == 1 and l2["liked_today"] is True
            l3 = mh.record_reel_like(rid, now=day2)
            assert l3["added"] is True and l3["total_likes"] == 2 and l3["liked_today"] is True

            # Daily View rule (max 5 counted/day, unlimited replays allowed)
            for expected in range(1, 6):
                vr = mh.record_reel_view(rid, now=day1)
                assert vr["counted"] is True
                assert vr["views_today"] == expected
                assert vr["total_views"] == expected
            for _ in range(3):
                vr_extra = mh.record_reel_view(rid, now=day1)
                assert vr_extra["counted"] is False
                assert vr_extra["views_today"] == 5
                assert vr_extra["total_views"] == 5
            vr_next_day = mh.record_reel_view(rid, now=day2)
            assert vr_next_day["counted"] is True
            assert vr_next_day["views_today"] == 1
            assert vr_next_day["total_views"] == 6

            # 5. Radio Second-by-Second Audio Timestamp Markers
            wav = _write_dummy_wav(Path(tmp) / "lecture.wav", 1.2)
            vnote = svc.create_quick_voice_note(wav, duration_ms=95000, title="محاضرة صوتية")
            aid = vnote["audio"]["id"]
            m1 = mh.add_audio_marker(aid, 8000, "بداية شرح المعادلة")
            m2 = mh.add_audio_marker(aid, 85000, "سؤال مهم للامتحان")
            assert m1["timestamp"] == "00:08"
            assert m2["timestamp"] == "01:25"
            markers = mh.list_audio_markers(aid)
            assert len(markers) == 2 and markers[0]["position_seconds"] == 8 and markers[1]["position_seconds"] == 85
            assert len(mh.list_radio_clips_with_markers(query="للامتحان")) == 1
            mh.update_audio_marker(m1["id"], position_ms=10000, comment="تم تحديث التعليق")
            assert mh.list_audio_markers(aid)[0]["timestamp"] == "00:10"
            mh.delete_audio_marker(m2["id"])
            assert len(mh.list_audio_markers(aid)) == 1

            # 6. MainWindow starts on Written Notes first, and hubs follow exact order: Notes -> Photos -> Videos -> Radio
            win = NotebookMessengerWindow(svc)
            win.show()
            app.processEvents()
            assert win.active_hub == "notes"
            assert win.hub_stack.currentIndex() == 0
            assert list(win._hub_buttons.keys()) == ["notes", "photos", "videos", "radio"]

            win.set_active_hub("photos")
            app.processEvents()
            assert win.hub_stack.currentIndex() == 1

            win.set_active_hub("videos")
            app.processEvents()
            assert win.hub_stack.currentIndex() == 2

            win.set_active_hub("radio")
            app.processEvents()
            assert win.hub_stack.currentIndex() == 3

            win.set_active_hub("notes")
            app.processEvents()
            assert win.hub_stack.currentIndex() == 0
            win.close()
        finally:
            db.dispose()
    print("[PASS] 18. v1.8.5 Gold Desktop: 4-Hub Order (Notes->Photos->Videos->Radio), Document Scanner, 8s Reels & Radio Markers")


if __name__ == "__main__":
    test_domain_and_all_v117_features()
    test_ui_and_calendar_views()
    test_qss_themes_and_object_names()
    test_palette_contrast_and_type_colors()
    test_redesigned_shell_sidebar_palette_and_chips()
    test_calendar_week_and_two_week_grid()
    test_splash_screen_bootstrap_and_release_version()
    test_v127_specialized_notes_currency_units_and_engineering()
    test_window_pattern_single_line_chips_and_home_breadcrumb()
    test_v140_taskbar_favorites_search_copy_comments_and_audio()
    test_bugfix_regressions()
    test_radio_reliability_and_ffmpeg_log_suppression()
    test_suggested_tags_200_six_languages_and_editor_ui()
    test_compound_two_column_layout_and_keyboard_navigation()
    test_voice_notes_export_and_import()
    test_spectral_noise_reduction_and_low_mic_handling()
    test_v160_gold_languages_voice_first_random_icons_and_sync()
    test_v185_gold_four_hub_order_photos_reels_and_radio_markers()
    print("ALL_185_GOLD_TESTS_PASSED")
