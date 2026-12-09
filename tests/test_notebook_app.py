"""MOUSSAHAMDI Notebook 1.3.0 Gold — Automated test suite (run: pytest  or  python tests/test_notebook_app.py)."""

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

            assert __version__ == "1.3.0"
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
    from PySide6.QtWidgets import QPushButton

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

            tree_items = [b for b in win.sidebar.findChildren(QPushButton) if b.objectName() == "NbTreeBtn"]
            assert len(tree_items) == len(accepting), "Sidebar must list every note-accepting section"
            tree_items[0].click()
            app.processEvents()
            assert win.current_view == "section" and win.current_section_id == accepting[0]["id"]
            # the tree is rebuilt on every reload: re-query it and check the active highlight
            fresh = [b for b in win.sidebar.findChildren(QPushButton) if b.objectName() == "NbTreeBtn"]
            assert any(isinstance(b, SidebarItem) and b.property("active") == "true" for b in fresh)
            win.nav_home.click()
            app.processEvents()
            assert win.current_view == "forum" and win.nav_home.property("active") == "true"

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

            # theme + scheme switching keeps the window functional
            for sc in SUPPORTED_SCHEMES:
                win.scheme_combo.setCurrentIndex(win.scheme_combo.findData(sc))
                win._on_toggle_theme()
                app.processEvents()
            assert win.scheme == SUPPORTED_SCHEMES[-1]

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
                assert len(cards) == 2 or len(cards) == 3  # tomorrow may fall in next week when today is the last day of the week
                today_col = (today.weekday() + 2) % 7  # weeks start on Saturday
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
            base = ["--db", str(Path(tmp) / "splash.db"), "--lang", "en", "--theme", "dark", "--scheme", "royal"]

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

        # 6. release 1.2.0: version constants agree everywhere
        assert __version__ == "1.3.0" and __release_tag__ == "1.3.0 Gold" and __full_title__ == "MOUSSAHAMDI Notebook 1.3.0 Gold"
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


if __name__ == "__main__":
    test_domain_and_all_v117_features()
    test_ui_and_calendar_views()
    test_qss_themes_and_object_names()
    test_palette_contrast_and_type_colors()
    test_redesigned_shell_sidebar_palette_and_chips()
    test_calendar_week_and_two_week_grid()
    test_splash_screen_bootstrap_and_release_version()
    test_v127_specialized_notes_currency_units_and_engineering()
    print("ALL_130_GOLD_TESTS_PASSED")
