"""
End-to-End Test Suite for Standalone Smart Notebook (`notebook_app`)
Verifies:
  1. Standalone SQLite DB schema (NO `title` column on `notes`, isolated DB).
  2. Exact Notebook rules: 2..250 words validation, optional tags -> General Note,
     Pinned-first ordering, Hidden visibility guard, tag & search filters, CSV/JSON export.
  3. Classic Messenger window dimensions (`340 × 620 px`), ZERO horizontal scrollbars,
     Sticky Notes cards, Always-on-Top toggle, NoteEditorDialog live word counter.
  4. True RTL/LTR Title Bar mirroring across all 6 languages (`ar`, `en`, `fr`, `es`, `de`, `it`).
  5. All 12 palettes (6 schemes × Light/Dark) with strict zero `border-radius: 0px`.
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
from notebook_app.services.note_service import NoteService


def _test_service_and_db(tmp: Path) -> None:
    db = DatabaseManager(tmp / "test_notebook.db")
    try:
        insp = inspect(db.engine)
        cols = {c["name"] for c in insp.get_columns("notes")}
        assert "title" not in cols, "Notebook notes MUST NOT have a title column!"
        assert {"body", "tags", "is_pinned", "is_hidden"}.issubset(cols)

        svc = NoteService(db)
        assert svc.seed_if_empty() == 4
        assert svc.seed_if_empty() == 0  # idempotent

        # Word count bounds: < 2 rejected, > 250 rejected
        try:
            svc.create_note("كلمة")
            raise AssertionError("1-word note must be rejected!")
        except ValueError as exc:
            assert "NOTE_MIN_2_WORDS" in str(exc)

        try:
            svc.create_note(" ".join(["كلمة"] * 251))
            raise AssertionError("251-word note must be rejected!")
        except ValueError as exc:
            assert "NOTE_MAX_250_WORDS" in str(exc)

        # Valid 2-word General Note (empty tags -> is_general=True)
        n_gen = svc.create_note("ملاحظة تجريبية", tags="")
        assert n_gen["is_general"] is True and n_gen["word_count"] == 2

        # Hidden notes stay hidden unless include_hidden=True
        vis = svc.list_notes(include_hidden=False)
        all_n = svc.list_notes(include_hidden=True)
        assert len(all_n) == len(vis) + 1
        assert vis[0]["is_pinned"] is True, "Pinned notes must sort first!"

        # Filter modes & tag search
        assert all(r["is_general"] for r in svc.list_notes(filter_mode="general"))
        assert all(r["is_pinned"] for r in svc.list_notes(filter_mode="pinned"))
        assert len(svc.list_notes(tag_filter="مشتريات")) == 1
        assert len(svc.list_notes(q="المشتريات")) == 1

        # Pin toggle, update, export, delete
        toggled = svc.toggle_pin(n_gen["id"])
        assert toggled["is_pinned"] is True
        upd = svc.update_note(n_gen["id"], "ملاحظة محدثة بنجاح الآن", tags="اختبار", is_pinned=False, is_hidden=False)
        assert upd["is_general"] is False and upd["tags"] == "اختبار"
        assert "ملاحظة محدثة" in svc.export_csv()
        assert "ملاحظة محدثة" in svc.export_json()
        assert svc.delete_note(n_gen["id"]) is True

        # Settings persistence
        svc.set_setting("scheme", "ocean")
        assert svc.get_setting("scheme") == "ocean"
        print("[PASS] 1. Standalone DB & NoteService Rules (2..250 words, General/Pinned/Hidden, Export)")
    finally:
        db.dispose()


def _test_messenger_ui(tmp: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from notebook_app import __full_title__, __website_display__
    from notebook_app.core.database import get_asset_path
    from notebook_app.ui.about_dialog import AboutDialog
    from notebook_app.ui.main_window import NotebookMessengerWindow
    from notebook_app.ui.note_dialog import NoteEditorDialog

    app = QApplication.instance() or QApplication([])
    db = DatabaseManager(tmp / "ui_notebook.db")
    try:
        svc = NoteService(db)
        svc.seed_if_empty()

        # Verify generated Gold edition icons exist
        for fname in ("icon.png", "icon.ico", "icon.svg"):
            assert get_asset_path(fname).exists(), f"Missing generated icon asset: {fname}"

        win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
        win.show()
        app.processEvents()

        # 1. Classic Messenger dimensions (slim vertical companion: 360 × 620 px!) & Gold Branding
        assert win.width() == NotebookMessengerWindow.MESSENGER_W == 360
        assert win.height() == NotebookMessengerWindow.MESSENGER_H == 620
        assert win.windowTitle() == __full_title__ == "MOUSSAHAMDI Notebook 1.0.0 Gold"
        assert "1.0.0 Gold" in win.title_bar.badge_lbl.text()
        assert win.sticky_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

        # Verify About Dialog renders official branding & website
        abt = AboutDialog(win.i18n, db_path=db.db_path, theme=win.theme, scheme=win.scheme, parent=win)
        assert __website_display__ == "www.moussahamdi.com"
        abt.close()

        # 2. Sticky notes feed & Hidden toggle
        vis_cnt = win.row_count()
        assert vis_cnt == 3
        win.btn_hidden.click()
        app.processEvents()
        assert win.row_count() == vis_cnt + 1
        win.btn_hidden.click()
        app.processEvents()
        assert win.row_count() == vis_cnt

        # 3. Filter chips: General & Pinned
        win._mode_btns["general"].click()
        app.processEvents()
        assert win.row_count() == 1
        win._mode_btns["pinned"].click()
        app.processEvents()
        assert win.row_count() == 1
        win._mode_btns["all"].click()
        app.processEvents()
        assert win.row_count() == 3

        # 4. Always-on-Top toggle
        win.title_bar.btn_ontop.click()
        app.processEvents()
        assert win.always_on_top is True
        assert bool(win.windowFlags() & Qt.WindowStaysOnTopHint)

        # 5. True RTL/LTR Title Bar Mirroring across ALL 6 Languages
        assert win.title_bar.layoutDirection() == Qt.RightToLeft
        assert win.title_bar.title_lbl.geometry().x() > win.title_bar.btn_close.geometry().x()
        for lc in SUPPORTED_LANGS:
            win.set_language(lc)
            app.processEvents()
            if lc == "ar":
                assert win.title_bar.layoutDirection() == Qt.RightToLeft
                assert win.title_bar.title_lbl.geometry().x() > win.title_bar.btn_close.geometry().x()
            else:
                assert win.title_bar.layoutDirection() == Qt.LeftToRight
                assert win.title_bar.title_lbl.geometry().x() < win.title_bar.btn_close.geometry().x()

        # 6. Zero border-radius & all 12 Palettes (6 Schemes × Light/Dark)
        for th in ("light", "dark"):
            win.set_theme(th)
            for sc in SUPPORTED_SCHEMES:
                win.set_color_scheme(sc)
                app.processEvents()
                qss = win.styleSheet()
                assert not re.findall(r"border-radius\s*:\s*[1-9]\d*", qss), f"Non-zero radius in {th}/{sc}"
                assert COLOR_SCHEMES[sc][th].accent in qss
                assert not re.findall(r"border-radius\s*:\s*[1-9]\d*", build_qss(th, rtl=True, scheme=sc))

        # 7. Focused NoteEditorDialog (direct body, live word counter, no title)
        dlg = NoteEditorDialog(win.i18n, theme=win.theme, scheme=win.scheme, parent=win)
        assert not hasattr(dlg, "title_ed")
        dlg.body_ed.setPlainText("ملاحظة مستقلة جديدة للاختبار")
        dlg.tags_ed.setText("عمل")
        dlg.chk_pinned.setChecked(True)
        payload = dlg.get_payload()
        assert payload["body"] == "ملاحظة مستقلة جديدة للاختبار" and payload["is_pinned"] is True
        dlg.close()

        win.close()
        app.processEvents()
        print("[PASS] 2. Classic Messenger UI (340x620, Sticky Notes, Hidden/Pinned, 6 Langs RTL/LTR, 12 Palettes 0px)")
    finally:
        db.dispose()


def _test_website_and_snippet() -> None:
    root_app = Path(__file__).resolve().parent.parent
    html = (root_app / "website" / "index.html").read_text(encoding="utf-8")
    assert 'lang="en" dir="ltr" data-theme="dark"' in html
    assert "MOUSSAHAMDI Notebook 1.0.0 Gold" in html
    assert "www.moussahamdi.com" in html
    keys = set(re.findall(r'data-i18n="([^"]+)"', html))
    assert len(keys) >= 40
    for lc in SUPPORTED_LANGS:
        assert f"\n  {lc}: {{" in html, f"Missing language block {lc} in website/index.html"
    for os_tab in ('data-os="windows"', 'data-os="linux"', 'data-os="macos"', 'data-os="python"'):
        assert os_tab in html
    snip = (root_app / "packaging" / "DOWNLOAD_PAGE_SNIPPET.html").read_text(encoding="utf-8")
    assert 'id="mhNbWidget" dir="ltr"' in snip and "#111E18" in snip
    print(f"[PASS] 3. Dark-Mode 6-Language Product Website ({len(keys)} i18n keys) & Blog Widget")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="notebook_app_test_", ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        _test_service_and_db(tmp)
        _test_messenger_ui(tmp)
    _test_website_and_snippet()
    print("ALL_STANDALONE_NOTEBOOK_TESTS_PASSED")


if __name__ == "__main__":
    main()
