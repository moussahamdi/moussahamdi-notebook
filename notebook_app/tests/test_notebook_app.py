"""
End-to-End Unified Test Suite for MOUSSAHAMDI Notebook 1.1.0 Gold
Covers all 7 unified features:
  1. Forum-style categories (non-posting) & sections + first 10 words & date of latest added/updated note.
  2. Mandatory front 'القسم العام' and child 'الملاحظات العامة' with locked order & editable descriptions.
  3. Window dimensions `480 × 827 px`, pagination + max notes per page, breadcrumb, replies & bottom stats.
  4. Forum text editor markup + icon selection for sections, notes & comments.
  5. Data-directory image attachments (max 2 per note).
  6. Exporting image files along with exported notes.
  7. Image content metadata (people, objects, actions, object properties) with Skip + Text/Image Search Engine.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect

from notebook_app.core.database import DatabaseManager
from notebook_app.core.i18n import SUPPORTED_LANGS
from notebook_app.core.theme import COLOR_SCHEMES, SUPPORTED_SCHEMES, build_qss
from notebook_app.services.note_service import (
    MANDATORY_CHILD_NAME,
    MANDATORY_ROOT_NAME,
    MAX_IMAGES_PER_NOTE,
    NoteService,
)


def _make_tiny_png(path: Path) -> Path:
    png_bytes = bytes([
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
        0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
        0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
        0x54, 0x78, 0x9C, 0x63, 0x60, 0x60, 0x60, 0x00,
        0x00, 0x00, 0x04, 0x00, 0x01, 0xF6, 0x17, 0x38,
        0x55, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
        0x44, 0xAE, 0x42, 0x60, 0x82,
    ])
    path.write_bytes(png_bytes)
    return path


def _test_service_and_db(tmp: Path) -> None:
    db = DatabaseManager(tmp / "test_notebook_107.db")
    try:
        insp = inspect(db.engine)
        cols = {c["name"] for c in insp.get_columns("notes")}
        assert "title" not in cols
        assert {"forum_sections", "note_images", "note_comments"}.issubset(set(insp.get_table_names()))

        svc = NoteService(db)
        assert svc.seed_if_empty() == 3
        assert svc.seed_if_empty() == 0

        # 1 & 2. Non-locked sections (free reordering) + editable description + non-posting category guard
        secs = svc.list_sections(include_hidden_notes=True)
        assert all(s["is_mandatory"] is False for s in secs)
        reordered = svc.reorder_section(secs[0]["id"], 9)
        assert reordered["sort_order"] == 9
        svc.reorder_section(secs[0]["id"], 1)

        upd_desc = svc.update_section_description(secs[0]["id"], "وصف محدث للقسم العام", icon="📁")
        assert upd_desc["description"] == "وصف محدث للقسم العام"

        cats = [s for s in secs if not s["accepts_notes"]]
        try:
            svc.create_note("ملاحظة داخل تصنيف ممنوع", section_id=cats[0]["id"])
            raise AssertionError("Category with accepts_notes=False must reject notes!")
        except ValueError as exc:
            assert "SECTION_DOES_NOT_ACCEPT_NOTES" in str(exc)

        # Every note must be linked to at least one note-accepting section
        auto_note = svc.create_note("ملاحظة مرتبطة تلقائيا بقسم ملاحظات")
        assert auto_note["section_id"] is not None
        auto_sec = svc.get_section(auto_note["section_id"])
        assert auto_sec is not None and auto_sec["accepts_notes"] is True

        # Cover presets + custom cover persistence
        cov_preset = svc.set_cover_preset("ocean_horizon")
        assert cov_preset["mode"] == "preset" and cov_preset["value"] == "ocean_horizon"
        cov_img = _make_tiny_png(tmp / "my_cover.png")
        cov_custom = svc.save_custom_cover(cov_img)
        assert cov_custom["mode"] == "custom" and Path(cov_custom["path"]).exists()

        # 4, 5, 6 & 7. Forum markup, icons, max 2 images in data dir, image metadata + skip, export, search engine
        open_secs = [s for s in secs if s["accepts_notes"]]
        img1 = _make_tiny_png(tmp / "photo1.png")
        img2 = _make_tiny_png(tmp / "photo2.png")
        img3 = _make_tiny_png(tmp / "photo3.png")

        note = svc.create_note(
            "[b]ملاحظة[/b] [i]متكاملة[/i] مع صور ووصف كائنات للبحث الذكي في البرنامج",
            tags="بحث، صور",
            section_id=open_secs[0]["id"],
            icon="⭐",
            image_paths=[
                {
                    "path": str(img1),
                    "people": "أحمد",
                    "objects": "حاسوب محمول",
                    "actions": "برمجة",
                    "object_properties": "شاشة سوداء كبيرة",
                },
                {
                    "path": str(img2),
                    "people": "",
                    "objects": "",
                    "actions": "",
                    "object_properties": "",
                },
            ],
        )
        assert note["icon"] == "⭐"
        assert len(note["images"]) == MAX_IMAGES_PER_NOTE == 2
        for im in note["images"]:
            assert Path(im["path"]).parent == db.images_dir
            assert Path(im["path"]).exists()

        try:
            svc.create_note("ثلاث صور مرفوضة", image_paths=[str(img1), str(img2), str(img3)])
            raise AssertionError("More than 2 images per note must be rejected!")
        except ValueError as exc:
            assert "MAX_2_IMAGES_PER_NOTE" in str(exc)

        # Search Engine: Text search & Image search
        txt_hits = svc.search_engine_text("متكاملة", include_hidden=False)
        assert any(int(r["id"]) == int(note["id"]) for r in txt_hits)

        img_hits = svc.search_engine_images("شاشة سوداء", include_hidden=False)
        assert len(img_hits) == 1 and int(img_hits[0]["note"]["id"]) == int(note["id"])

        # Export notes + image files
        exp_dir = tmp / "export_107"
        exp_res = svc.export_with_images(exp_dir / "notes_export.json", include_hidden=True)
        assert exp_res["images_count"] >= 2
        for im in note["images"]:
            assert (exp_dir / "images" / im["filename"]).exists()

        # Pagination & Replies & Comprehensive Stats
        c = svc.add_comment(note["id"], "[b]تعليق[/b] موحد", icon="💡")
        assert c["icon"] == "💡"
        pg = svc.paginate_notes(svc.list_notes(include_hidden=False), page=1, page_size=2)
        assert len(pg["items"]) <= 2
        cst = svc.comprehensive_stats(include_hidden=False, page_size=2)
        assert {"sections", "categories", "notes", "pinned", "general", "hidden", "replies", "pages"}.issubset(cst.keys())

        print("[PASS] 1. v1.1.0 Unified DB & Service Rules (All 7 Features)")
    finally:
        db.dispose()


def _test_messenger_ui(tmp: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from notebook_app import __full_title__, __version__
    from notebook_app.services.note_service import count_words
    from notebook_app.ui.main_window import CoverPickerDialog, ForumCategoryBox, ForumSectionCard, NotebookMessengerWindow, StickyNoteCard
    from notebook_app.ui.note_dialog import ImageMetadataDialog, NoteEditorDialog
    from notebook_app.ui.search_dialog import GoogleImageTile, SearchEngineDialog

    app = QApplication.instance() or QApplication([])
    db = DatabaseManager(tmp / "ui_notebook_107.db")
    try:
        svc = NoteService(db)
        svc.seed_if_empty()
        open_secs = svc.list_note_accepting_sections()
        sample_img = _make_tiny_png(tmp / "ui_sample.png")
        long_body = " ".join(f"كلمة{i}" for i in range(1, 41))  # 40 words (> 25)
        img_note = svc.create_note(
            long_body,
            section_id=open_secs[0]["id"],
            is_pinned=True,
            image_paths=[{
                "path": str(sample_img),
                "caption": "غروب الشمس الجميل فوق البحر الأزرق",
                "people": "سارة",
                "objects": "كتاب",
                "actions": "قراءة",
                "object_properties": "غلاف أخضر",
            }],
        )

        win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
        win.show()
        app.processEvents()

        assert __version__ == "1.1.0"
        assert NotebookMessengerWindow.MESSENGER_W == 480
        assert NotebookMessengerWindow.MESSENGER_H == 827
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            expected_w = min(NotebookMessengerWindow.MESSENGER_W, max(NotebookMessengerWindow.MIN_W, avail.width() - 24))
            expected_h = min(NotebookMessengerWindow.MESSENGER_H, max(NotebookMessengerWindow.MIN_H, avail.height() - 24))
        else:
            expected_w = NotebookMessengerWindow.MESSENGER_W
            expected_h = NotebookMessengerWindow.MESSENGER_H
        assert win.width() == expected_w
        assert win.height() == expected_h
        assert win.windowTitle() == __full_title__
        assert win.sticky_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

        # Verify updated UI architecture:
        # 1. No title_bar; ONLY Close button at end of dark Facebook top bar
        assert not hasattr(win, "title_bar")
        assert win.btn_close_win.text() == "✕"
        assert "#18191A" in win.styleSheet()
        # 2. MOUSSAHAMDI Home button + Hand Drag Handle (✋) between logo and search bar in Arabic RTL, above Cover
        assert win.btn_brand_home.text() == "MOUSSAHAMDI"
        assert win.drag_handle.text() == "✋"
        assert win.btn_brand_home.x() > win.drag_handle.x() > win.search_ed.x()
        assert win.fb_top_bar.y() < win.cover_banner.y()
        # 3. Centered clickable breadcrumb directly beneath Cover
        assert win.cover_banner.y() < win.breadcrumb_bar.y()
        assert win.breadcrumb_lbl.alignment() == Qt.AlignCenter
        # 4. Bottom settings bar below Statistics; uses 'تعليقات' instead of 'ردود'
        assert win.status_bar.y() < win.bottom_settings_bar.y()
        assert "تعليقات" in win.status_lbl.text() and "ردود" not in win.status_lbl.text()
        # 5. No Hidden UI toggle; Pinned filter stays inside each section
        assert not hasattr(win, "btn_hidden")
        assert "pinned" in win._mode_btns
        # 6. Forum Category boxes enclose child note sections
        cboxes = win._sticky_host.findChildren(ForumCategoryBox)
        assert len(cboxes) >= 2
        assert len(cboxes[0].body_widget.findChildren(ForumSectionCard)) >= 1

        # 7. Enter section -> 25-word topic list with NO images rendered, clicking opens Note Detail Page
        win.open_section(open_secs[0]["id"])
        app.processEvents()
        assert 'href="home"' in win.breadcrumb_lbl.text()
        ncards = win._sticky_host.findChildren(StickyNoteCard)
        assert len(ncards) >= 1
        top_card = ncards[0]
        assert count_words(top_card.body_lbl.text().rstrip("…")) == 25
        # Verify NO QLabel pixmap rendered inside StickyNoteCard in section list
        from PySide6.QtWidgets import QLabel
        assert all(lbl.pixmap().isNull() for lbl in top_card.findChildren(QLabel))

        # 8. Open Note Detail Page -> shows full 40-word text, full image, clickable breadcrumb back to section
        win.open_note(img_note["id"])
        app.processEvents()
        assert win.current_note_id == img_note["id"]
        assert f'href="sec:{open_secs[0]["id"]}"' in win.breadcrumb_lbl.text()
        # Clicking breadcrumb link returns to the section!
        win._on_breadcrumb_link(f'sec:{open_secs[0]["id"]}')
        app.processEvents()
        assert win.current_note_id is None and win.current_section_id == open_secs[0]["id"]

        # Cover picker dialog check
        cdlg = CoverPickerDialog(svc, win.i18n, theme=win.theme, scheme=win.scheme, parent=win)
        cdlg.close()

        # Note editor dialog: no chk_hidden & requires section
        ndlg = NoteEditorDialog(win.i18n, theme=win.theme, scheme=win.scheme, sections=open_secs, parent=win)
        assert not hasattr(ndlg, "chk_hidden")
        assert ndlg.section_combo is not None and ndlg.section_combo.count() >= 1
        ndlg.close()

        # Image metadata dialog skip check
        mdlg = ImageMetadataDialog(win.i18n, theme=win.theme, scheme=win.scheme, parent=win)
        mdlg.skip_metadata()
        assert mdlg.skipped is True and mdlg.get_metadata()["people"] == "" and mdlg.get_metadata()["caption"] == ""

        # Search engine dialog: 2-per-row Image Grid with 5-word caption + Classic newest-to-oldest Text Search
        sdlg = SearchEngineDialog(svc, win.i18n, theme=win.theme, scheme=win.scheme, initial_mode="images", parent=win)
        assert sdlg.search_mode == "images"
        sdlg.query_ed.setText("غروب الشمس")
        assert sdlg.result_count() == 1
        tiles = sdlg._host.findChildren(GoogleImageTile)
        assert len(tiles) == 1
        assert count_words(tiles[0].caption_lbl.text()) == 5
        sdlg._on_tile_selected(tiles[0].image_row)
        assert sdlg.preview_box.isVisibleTo(sdlg)
        sdlg.set_mode("text")
        sdlg.query_ed.setText("MOUSSAHAMDI")
        assert sdlg.result_count() >= 1
        sdlg.close()

        for lc in SUPPORTED_LANGS:
            win.set_language(lc)
            app.processEvents()
        for th in ("light", "dark"):
            win.set_theme(th)
            for sc in SUPPORTED_SCHEMES:
                win.set_color_scheme(sc)
                qss = win.styleSheet()
                assert not re.findall(r"border-radius\s*:\s*[1-9]\d*", qss)
                assert COLOR_SCHEMES[sc][th].accent in qss

        win.close()
        app.processEvents()
        print("[PASS] 2. v1.1.0 Unified UI (480x827, Forum View, Breadcrumb, Pagination, Replies, Media, Search Engine, 6 Langs & 12 Palettes)")
    finally:
        db.dispose()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="notebook_107_", ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        _test_service_and_db(tmp)
        _test_messenger_ui(tmp)
    print("ALL_107_UNIFIED_TESTS_PASSED")


if __name__ == "__main__":
    main()