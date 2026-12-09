"""Regression tests for the v1.3.0 performance pass (huge databases) and the Arabic / RTL pass."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import text

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from notebook_app.core.database import DatabaseManager  # noqa: E402
from notebook_app.core.i18n import I18n  # noqa: E402
from notebook_app.core.theme import build_qss  # noqa: E402
from notebook_app.services.note_service import NoteService  # noqa: E402


@pytest.fixture()
def svc(tmp_path):
    db = DatabaseManager(tmp_path / "perf.db")
    service = NoteService(db)
    service.seed_if_empty()
    yield service
    db.dispose()


def _bulk_insert(db_path: Path, section_ids: list[int], n: int) -> None:
    con = sqlite3.connect(db_path)
    rows = []
    for i in range(n):
        ts = f"2024-01-{1 + i % 28:02d} 10:{i % 60:02d}:00.000000"
        rows.append((section_ids[i % len(section_ids)], "simple", "📝", f"ملاحظة رقم {i} عن الري والتسميد", "ري، مزرعة" if i % 3 == 0 else "", 0, ts, ts))
    con.executemany(
        "INSERT INTO notes (section_id, note_type, icon, body, tags, is_pinned, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        rows,
    )
    con.commit()
    con.close()


# ------------------------------------------------------------------------------ database
def test_indexes_and_pragmas_present(svc):
    with svc.db.engine.connect() as conn:
        names = {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'"))}
        assert {"ix_notes_section_order", "ix_comments_note", "ix_images_note", "ix_links_source", "ix_appt_range"} <= names
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_section_page_query_uses_index_not_table_scan(svc):
    sec = svc.list_note_accepting_sections()[0]["id"]
    with svc.db.engine.connect() as conn:
        plan = " ".join(
            r[3] for r in conn.execute(text(
                "EXPLAIN QUERY PLAN SELECT * FROM notes WHERE section_id = :s "
                "ORDER BY is_pinned DESC, updated_at DESC, id DESC LIMIT 20"), {"s": sec})
        )
    assert "ix_notes_section_order" in plan
    assert "SCAN notes" not in plan and "TEMP B-TREE" not in plan


def test_data_version_changes_on_write_and_invalidates_caches(svc):
    sec = svc.list_note_accepting_sections()[0]["id"]
    before = svc.get_section(sec)["notes_count"]
    v0 = svc.db.data_version
    svc.create_note("ملاحظة جديدة", section_id=sec)
    assert svc.db.data_version > v0
    assert svc.get_section(sec)["notes_count"] == before + 1
    assert svc.comprehensive_stats()["notes"] >= before + 1


# ------------------------------------------------------------------------------ paging / filters
def test_list_notes_page_matches_old_slicing(svc):
    secs = [s["id"] for s in svc.list_note_accepting_sections()]
    _bulk_insert(svc.db.db_path, secs, 250)
    svc.db.data_version += 1  # raw sqlite writes bypass the ORM flush hook
    sid = secs[0]
    everything = svc.list_notes(section_id=sid)
    size = 20
    page3 = svc.list_notes_page(page=3, page_size=size, section_id=sid)
    assert [r["id"] for r in page3["items"]] == [r["id"] for r in everything[2 * size:3 * size]]
    assert page3["total_items"] == len(everything)
    assert page3["total_pages"] == -(-len(everything) // size)
    past_end = svc.list_notes_page(page=999, page_size=size, section_id=sid)
    assert past_end["page"] == past_end["total_pages"] and past_end["items"]


def test_pinned_first_then_newest(svc):
    sec = svc.list_note_accepting_sections()[0]["id"]
    a = svc.create_note("ملاحظة قديمة", section_id=sec)
    svc.create_note("ملاحظة جديدة", section_id=sec)
    svc.update_note(a["id"], body="ملاحظة قديمة", is_pinned=True)
    rows = svc.list_notes_page(section_id=sec, page_size=50)["items"]
    assert rows[0]["id"] == a["id"] and rows[0]["is_pinned"]


def test_search_and_tag_filters(svc):
    sec = svc.list_note_accepting_sections()[0]["id"]
    n1 = svc.create_note("الري بالتنقيط في المزرعة", tags="ري، مزرعة", section_id=sec)
    n2 = svc.create_note("Irrigation Café Été", tags="Water", section_id=sec)
    assert n1["id"] in [r["id"] for r in svc.list_notes(q="التنقيط")]
    assert n2["id"] in [r["id"] for r in svc.list_notes(q="été")]       # non-ASCII case folding
    assert n2["id"] in [r["id"] for r in svc.list_notes(q="CAFÉ")]
    assert [r["id"] for r in svc.list_notes(tag_filter="ري") if r["id"] == n1["id"]]
    assert not svc.list_notes(q="كلمة-غير-موجودة-أبدا")
    assert svc.search_engine_text("التنقيط").total >= 1


def test_search_result_cap_reports_real_total(svc):
    secs = [s["id"] for s in svc.list_note_accepting_sections()]
    _bulk_insert(svc.db.db_path, secs, 400)
    res = svc.search_engine_text("الري", limit=50)
    assert len(res) == 50 and res.total >= 400


def test_link_candidates_keep_already_linked_old_notes(svc):
    secs = [s["id"] for s in svc.list_note_accepting_sections()]
    old = svc.create_note("ملاحظة قديمة مرتبطة", section_id=secs[0])
    _bulk_insert(svc.db.db_path, secs, 120)
    svc.db.data_version += 1
    rows = svc.list_link_candidates(limit=10, include_ids=[old["id"]])
    assert old["id"] in [r["id"] for r in rows]
    assert len(svc.list_link_candidates(limit=10)) == 10


def test_export_streams_json_and_csv(svc, tmp_path):
    n = svc.comprehensive_stats()["notes"]
    out_json = tmp_path / "x" / "notes.json"
    res = svc.export_with_images(out_json)
    assert res["notes_count"] == n
    assert len(json.loads(out_json.read_text(encoding="utf-8"))) == n
    res_csv = svc.export_with_images(tmp_path / "x" / "notes.csv")
    assert res_csv["notes_count"] == n


def test_scales_to_tens_of_thousands_of_notes(svc):
    secs = [s["id"] for s in svc.list_note_accepting_sections()]
    _bulk_insert(svc.db.db_path, secs, 30000)
    svc.db.data_version += 1
    t0 = time.perf_counter()
    svc.list_sections()
    svc.comprehensive_stats()
    svc.list_notes_page(page=1, section_id=secs[0])
    svc.get_note(svc.list_notes_page(page=1, section_id=secs[0])["items"][0]["id"])
    svc.list_all_tags()
    assert time.perf_counter() - t0 < 3.0  # was ~5 s per call before the rewrite


# ------------------------------------------------------------------------------ RTL
def test_qss_is_direction_aware():
    rtl = build_qss("light", rtl=True)
    ltr = build_qss("light", rtl=False)
    assert "padding-left: 26px" in rtl and "padding-right: 26px" not in rtl
    assert "padding-right: 26px" in ltr and "padding-left: 26px" not in ltr
    assert "text-align: left" not in rtl and "text-align: right" in rtl
    assert "text-align: left" in ltr
    assert "letter-spacing: 0px" in rtl and "letter-spacing: 0.6px" in ltr  # tracking breaks cursive Arabic


def test_arabic_navigation_arrows_point_the_right_way():
    ar = I18n("ar")
    # Previous sits on the right in RTL, so its arrow points right and Next's points left.
    assert "▶" in ar.t("page_prev") and "◀" in ar.t("page_next")
    assert "▶" in ar.t("cal_btn_prev") and "◀" in ar.t("cal_btn_next")
    en = I18n("en")
    assert "◀" in en.t("page_prev") and "▶" in en.t("page_next")


def test_bidi_helpers():
    from notebook_app.ui.components.widgets import forward_chevron, isolate_ltr, range_arrow

    assert forward_chevron(True) == "‹" and forward_chevron(False) == "›"
    assert range_arrow(True) == "←" and range_arrow(False) == "→"
    out = isolate_ltr("التغير: -5.04%")
    assert out == "التغير: \u2066-5.04%\u2069"
    assert isolate_ltr("وكيل: 24500.0 EGP  [2026-11-23]") == "وكيل: \u206624500.0 EGP\u2069  [\u20662026-11-23\u2069]"
    assert isolate_ltr("<b>5 HP</b>") == "<b>5 HP</b>"            # never touches rich text
    assert isolate_ltr(isolate_ltr("5 HP")) == isolate_ltr("5 HP")  # idempotent


def test_main_window_sets_application_direction(svc):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from notebook_app.ui.views.main_window import NotebookMessengerWindow

    app = QApplication.instance() or QApplication([])
    win = NotebookMessengerWindow(svc, lang="ar", theme="light", scheme="emerald")
    assert QGuiApplication.layoutDirection() == Qt.RightToLeft
    assert win.layoutDirection() == Qt.RightToLeft
    win.lang_combo.setCurrentIndex(win.lang_combo.findData("en"))  # switching language flips the whole app
    assert QGuiApplication.layoutDirection() == Qt.LeftToRight
    win.close()
    app.processEvents()


def test_linux_emoji_fontconfig_and_icon_visibility(tmp_path):
    import struct
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QLabel
    from notebook_app.core.theme import _is_colrv1_only_font, configure_linux_emoji_fontconfig

    def _make_sfnt(tables: dict[bytes, bytes]) -> bytes:
        header = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0)
        offset = 12 + 16 * len(tables)
        directory = bytearray()
        body = bytearray()
        for tag, data in tables.items():
            directory += struct.pack(">4sIII", tag, 0, offset, len(data))
            body += data
            offset += len(data)
        return bytes(header + directory + body)

    colrv1 = tmp_path / "colrv1.ttf"
    colrv1.write_bytes(_make_sfnt({b"COLR": struct.pack(">H", 1), b"glyf": b"\x00\x00"}))
    assert _is_colrv1_only_font(colrv1)

    colrv1_with_cbdt = tmp_path / "hybrid.ttf"
    colrv1_with_cbdt.write_bytes(_make_sfnt({b"COLR": struct.pack(">H", 1), b"CBDT": b"\x00\x00"}))
    assert not _is_colrv1_only_font(colrv1_with_cbdt)

    plain = tmp_path / "plain.ttf"
    plain.write_bytes(_make_sfnt({b"glyf": b"\x00\x00"}))
    assert not _is_colrv1_only_font(plain)

    configure_linux_emoji_fontconfig()
    app = QApplication.instance() or QApplication([])
    lbl = QLabel("🏠 📅 🔍 📝")
    lbl.setStyleSheet("background-color: #FFFFFF; color: #000000; font-size: 20px;")
    lbl.resize(200, 48)
    lbl.show()
    app.processEvents()
    img = lbl.grab().toImage()
    dark_pixels = sum(
        1
        for y in range(img.height())
        for x in range(img.width())
        if QColor(img.pixel(x, y)).lightness() < 200
    )
    lbl.close()
    assert dark_pixels > 50, f"Expected visible icon pixels, got only {dark_pixels}"
