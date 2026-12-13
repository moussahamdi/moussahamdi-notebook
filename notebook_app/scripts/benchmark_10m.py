#!/usr/bin/env python3
"""
MOUSSAHAMDI Notebook 1.5.0 Gold — 10-Million Notes Stress-Test & Benchmark Generator
(`benchmark_10m.py`)

يستخدم sqlite3 الخام مع إدراج مجمّع (executemany) وإعدادات أداء قصوى (WAL / synchronous=OFF)
لتوليد 10,000,000 ملاحظة موزعة على 20 تصنيفًا و180 منتدى و13 نوع ملاحظات بأقصى سرعة ممكنة،
ثم ينشئ الفهارس (Indexes) ويقيس أزمنة الاستعلام والترقيم والإحصاءات.

الاستخدام:
    python benchmark_10m.py                             # توليد 10 مليون ملاحظة في demo_10m.db
    python benchmark_10m.py --notes 1000000 --reset     # تجربة سريعة بـ 1 مليون ملاحظة أولًا
    python benchmark_10m.py --notes 10000000 --reset    # اختبار الحمل الكامل (10 مليون)
    python benchmark_10m.py --benchmark-only --db demo_10m.db
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from notebook_app.core.database import _INDEX_DDL, DatabaseManager
from notebook_app.core.theme import NOTE_TYPE_ICONS, NOTE_TYPES


CATEGORIES = [
    ("الأعمال والإدارة", "💼"), ("التكنولوجيا والبرمجة", "💻"), ("العلوم والأبحاث", "🔬"),
    ("الزراعة واستصلاح الأراضي", "🌾"), ("الهندسة والإنشاءات", "🏗️"), ("الاقتصاد والمالية", "💰"),
    ("الصحة والطب", "🩺"), ("التعليم واللغات", "🎓"), ("الطاقة والبيئة والاستدامة", "☀️"),
    ("الصناعة والإنتاج", "🏭"), ("القانون والسياسات العامة", "⚖️"), ("التسويق والمبيعات", "📣"),
    ("السفر والجغرافيا والنقل", "✈️"), ("المنزل والأسرة", "🏠"), ("الغذاء والطهي", "🍳"),
    ("الثقافة والأدب والإعلام", "📖"), ("التاريخ والتراث", "🏺"), ("الفنون والتصميم", "🎨"),
    ("الرياضة واللياقة", "🏃"), ("التطوير الشخصي والإنتاجية", "🌟"),
]


def _fmt_size(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.2f} TB"


def generate_10m(db_path: Path, total_notes: int = 10_000_000, chunk_size: int = 50_000, with_indexes: bool = True) -> None:
    # 1. إنشاء مخطط الجداول الرسمي عبر DatabaseManager ثم إغلاقه فورًا
    dm = DatabaseManager(db_path)
    dm.dispose()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()

    # الفهارس يُنشئها التطبيق نفسه (DatabaseManager)؛ نحذفها مؤقتًا أثناء الإدراج المجمّع لأن بناءها
    # بعد التحميل أسرع بكثير من صيانتها مع كل صف، ثم يعيد DatabaseManager بناءها في الخطوة 3.
    for _table, _ddl in _INDEX_DDL:
        tokens = _ddl.split()
        idx_name = tokens[tokens.index("ON") - 1]
        cur.execute(f"DROP INDEX IF EXISTS {idx_name}")
    conn.commit()

    # إعدادات أقصى سرعة للكتابة المجمّعة
    cur.execute("PRAGMA journal_mode = OFF;")
    cur.execute("PRAGMA synchronous = OFF;")
    cur.execute("PRAGMA temp_store = MEMORY;")
    cur.execute("PRAGMA cache_size = -256000;")  # ~256 MB cache
    cur.execute("PRAGMA locking_mode = EXCLUSIVE;")

    now = datetime.now(timezone.utc)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")

    # 2. إنشاء 20 تصنيفًا × 9 منتديات = 180 منتدى
    forum_ids: list[int] = []
    cur.execute("BEGIN TRANSACTION;")
    for c_idx, (c_name, c_icon) in enumerate(CATEGORIES):
        cur.execute(
            "INSERT INTO forum_sections (name, description, parent_id, accepts_notes, icon, sort_order, is_mandatory, created_at, updated_at) "
            "VALUES (?, ?, NULL, 0, ?, ?, 0, ?, ?)",
            (c_name, f"تصنيف {c_name}", c_icon, c_idx, now_str, now_str),
        )
        cat_id = cur.lastrowid
        for f_idx in range(9):
            cur.execute(
                "INSERT INTO forum_sections (name, description, parent_id, accepts_notes, icon, sort_order, is_mandatory, created_at, updated_at) "
                "VALUES (?, ?, ?, 1, ?, ?, 0, ?, ?)",
                (f"{c_name} — منتدى {f_idx + 1}", f"منتدى تجريبي رقم {f_idx + 1}", cat_id, "📁", f_idx, now_str, now_str),
            )
            forum_ids.append(int(cur.lastrowid))
    conn.commit()
    print(f"[1/3] تم إنشاء 20 تصنيفًا و {len(forum_ids)} منتدى.")

    # 3. إدراج 10 مليون ملاحظة بدفعات سريعة (chunk_size صف في كل دفعة)
    n_forums = len(forum_ids)
    n_types = len(NOTE_TYPES)
    icons = [NOTE_TYPE_ICONS.get(t, "📝") for t in NOTE_TYPES]
    dates_pool = [(now - timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S") for d in range(365)]

    t0 = time.perf_counter()
    inserted = 0
    sql_insert = (
        "INSERT INTO notes (section_id, note_type, icon, body, tags, is_pinned, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    )

    print(f"[2/3] بدء إدراج {total_notes:,} ملاحظة (حجم الدفعة: {chunk_size:,})...")
    while inserted < total_notes:
        batch_n = min(chunk_size, total_notes - inserted)
        rows = []
        base = inserted
        for j in range(batch_n):
            idx = base + j
            nt_i = idx % n_types
            sec_id = forum_ids[idx % n_forums]
            ts = dates_pool[idx % 365]
            pinned = 1 if (idx % 200 == 0) else 0
            rows.append((
                sec_id,
                NOTE_TYPES[nt_i],
                icons[nt_i],
                f"ملاحظة اختبار حمل رقم {idx + 1} من نوع {NOTE_TYPES[nt_i]} ضمن منتدى {sec_id}",
                f"اختبار، {NOTE_TYPES[nt_i]}",
                pinned,
                ts,
                ts,
            ))
        cur.execute("BEGIN TRANSACTION;")
        cur.executemany(sql_insert, rows)
        conn.commit()
        inserted += batch_n

        elapsed = time.perf_counter() - t0
        rate = inserted / max(elapsed, 1e-6)
        eta = (total_notes - inserted) / max(rate, 1e-6)
        pct = (inserted / total_notes) * 100.0
        print(f"    {pct:5.1f}% | {inserted:>10,} / {total_notes:,} | {rate:,.0f} ملاحظة/ث | المتبقي: {eta:.1f}ث", flush=True)

    # استعادة الوضع الآمن WAL
    cur.execute("PRAGMA locking_mode = NORMAL;")
    cur.execute("PRAGMA journal_mode = WAL;")
    cur.execute("PRAGMA synchronous = NORMAL;")
    conn.close()

    # 4. بناء الفهارس بنفس التعريفات التي يستخدمها التطبيق (لا نسخة مكررة منها)
    if with_indexes:
        t_idx = time.perf_counter()
        print("[3/3] جارٍ بناء الفهارس (Indexes)...")
        DatabaseManager(db_path).dispose()
        print(f"    تم بناء الفهارس خلال {time.perf_counter() - t_idx:.2f} ثانية.")

    total_time = time.perf_counter() - t0
    size_bytes = db_path.stat().st_size if db_path.exists() else 0
    print("=" * 68)
    print(f"اكتمل التوليد: {total_notes:,} ملاحظة خلال {total_time:.2f} ثانية | حجم الملف: {_fmt_size(size_bytes)}")
    print("=" * 68)


def run_benchmark(db_path: Path) -> None:
    """قياس أزمنة الاستعلامات الأساسية على قاعدة البيانات الضخمة."""
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    print("\n--- نتائج اختبار أداء الاستعلامات (SQL Benchmark) ---")

    queries = [
        ("إجمالي عدد الملاحظات (COUNT)", "SELECT COUNT(*) FROM notes"),
        ("إحصاء حسب النوع (GROUP BY note_type)", "SELECT note_type, COUNT(*) FROM notes GROUP BY note_type"),
        ("صفحة واحدة من منتدى (LIMIT 20)", "SELECT id, body FROM notes WHERE section_id = 22 ORDER BY is_pinned DESC, updated_at DESC, id DESC LIMIT 20 OFFSET 0"),
        ("صفحة متأخرة (OFFSET 10000)", "SELECT id, body FROM notes WHERE section_id = 22 ORDER BY is_pinned DESC, updated_at DESC, id DESC LIMIT 20 OFFSET 10000"),
        ("عدد الملاحظات المثبّتة", "SELECT COUNT(*) FROM notes WHERE is_pinned = 1"),
    ]
    for label, sql in queries:
        t0 = time.perf_counter()
        res = cur.fetchall() if cur.execute(sql) else []
        ms = (time.perf_counter() - t0) * 1000.0
        preview = res[0][0] if (len(res) == 1 and len(res[0]) == 1) else f"{len(res)} صف"
        print(f"  • {label:<42s}: {ms:8.2f} ms  ({preview})")
    conn.close()
    run_service_benchmark(db_path)


def run_service_benchmark(db_path: Path) -> None:
    """قياس الشاشات الفعلية للتطبيق عبر طبقة الخدمة (ORM) — وهذا ما يشعر به المستخدم فعلًا."""
    from notebook_app.services.note_service import NoteService

    svc = NoteService(DatabaseManager(db_path))
    print("\n--- أزمنة طبقة الخدمة (ما يراه المستخدم) ---")

    def timed(label: str, fn):
        t0 = time.perf_counter()
        res = fn()
        print(f"  • {label:<42s}: {(time.perf_counter() - t0) * 1000.0:9.1f} ms")
        return res

    secs = timed("الصفحة الرئيسية: list_sections()", svc.list_sections)
    sid = next(x["id"] for x in secs if x["accepts_notes"])
    timed("الإحصاءات: comprehensive_stats()", svc.comprehensive_stats)
    page = timed("صفحة منتدى: list_notes_page()", lambda: svc.list_notes_page(page=1, section_id=sid))
    timed("صفحة متأخرة (رقم 500)", lambda: svc.list_notes_page(page=500, section_id=sid))
    if page["items"]:
        timed("فتح ملاحظة: get_note()", lambda: svc.get_note(page["items"][0]["id"]))
    timed("قائمة الوسوم: list_all_tags()", svc.list_all_tags)
    timed("بحث نصي: search_engine_text()", lambda: svc.search_engine_text("اختبار حمل"))
    svc.db.dispose()


def main() -> int:
    p = argparse.ArgumentParser(description="مولّد واختبار حمل 10 مليون ملاحظة لبرنامج MOUSSAHAMDI Notebook 1.3.0 Gold")
    p.add_argument("--db", default="demo_10m.db", help="مسار ملف قاعدة البيانات (افتراضيًا: demo_10m.db)")
    p.add_argument("--notes", type=int, default=10_000_000, help="عدد الملاحظات (افتراضيًا: 10,000,000)")
    p.add_argument("--chunk", type=int, default=50_000, help="حجم الدفعة لكل معاملة (افتراضيًا: 50,000)")
    p.add_argument("--reset", action="store_true", help="حذف قاعدة البيانات السابقة قبل التوليد")
    p.add_argument("--no-index", action="store_true", help="تخطي إنشاء الفهارس")
    p.add_argument("--benchmark-only", action="store_true", help="تشغيل قياس الأداء فقط دون توليد")
    args = p.parse_args()

    db_path = Path(args.db).expanduser().resolve()
    if not args.benchmark_only:
        if args.reset and db_path.exists():
            db_path.unlink()
            for suffix in ("-wal", "-shm"):
                aux = Path(str(db_path) + suffix)
                if aux.exists():
                    aux.unlink()
        generate_10m(db_path, total_notes=args.notes, chunk_size=args.chunk, with_indexes=not args.no_index)

    if db_path.exists():
        run_benchmark(db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
