#!/usr/bin/env python3
"""
MOUSSAHAMDI Notebook 1.3.0 Gold — 200K Full-Profile Stress-Test Generator
(`seed_stress_200k.py`)

يولّد قاعدة بيانات SQLite متكاملة لاختبار سرعة البرنامج تحتوي على:
  • 15 فئة (تصنيف رئيسي)
  • 50 قسمًا فرعيًا (موزعة على الـ 15 فئة)
  • 200,000 ملاحظة موزعة بالتساوي على جميع أنواع الملاحظات الـ 13
  • سجلات الجداول المتخصصة كاملة لكل نوع (جهات اتصال، مواقع، روابط، اقتباسات، إجراءات،
    مواعيد، عدادات، منتجات، مقارنات، بيئة، تجارب حيوية، كروكي هندسي) + تعليقات

الاستخدام:
    python notebook_app/scripts/seed_stress_200k.py --reset
    python main.py --db stress_200k.db
"""

from __future__ import annotations

import argparse
import json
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
from notebook_app.services.note_service import NoteService

CATEGORIES_15: list[tuple[str, str, str, list[tuple[str, str]]]] = [
    ("الأعمال والإدارة", "💼", "إدارة الشركات، التخطيط الاستراتيجي، والموارد البشرية.", [
        ("التخطيط الاستراتيجي", "🎯"), ("إدارة المشاريع", "📋"), ("الموارد البشرية", "👥"), ("سلاسل الإمداد", "🚚"),
    ]),
    ("التكنولوجيا والبرمجة", "💻", "تطوير البرمجيات، البنية التحتية، والأمن السيبراني.", [
        ("تطوير الويب", "🌐"), ("تطبيقات سطح المكتب", "🖥️"), ("قواعد البيانات", "🗄️"), ("الذكاء الاصطناعي", "🤖"),
    ]),
    ("العلوم والأبحاث", "🔬", "البحث العلمي، المختبرات، والمنهجية الأكاديمية.", [
        ("الفيزياء التطبيقية", "⚛️"), ("الكيمياء التحليلية", "🧪"), ("علم الأحياء", "🧬"), ("تحليل البيانات", "📊"),
    ]),
    ("الزراعة واستصلاح الأراضي", "🌾", "الإنتاج الزراعي، التشجير، وأنظمة الري الحديثة.", [
        ("المحاصيل الحقلية", "🌿"), ("البساتين والأشجار", "🌳"), ("أنظمة الري الحديث", "💧"), ("التسميد وتغذية النبات", "🌱"),
    ]),
    ("الهندسة والإنشاءات", "🏗️", "الهندسة المدنية، المعمارية، والميكانيكية.", [
        ("الهندسة المدنية", "🧱"), ("التصميم المعماري", "🏛️"), ("المساحة والخرائط", "🗺️"), ("الهندسة الكهربائية", "⚡"),
    ]),
    ("الاقتصاد والمالية", "💰", "الأسواق، الميزانيات، المحاسبة، والاستثمار.", [
        ("الميزانيات والتخطيط", "📑"), ("المحاسبة والمراجعة", "🧮"), ("الأسواق والأسعار", "📈"),
    ]),
    ("الصحة والطب", "🩺", "الرعاية الصحية، التغذية، والوقاية الطبية.", [
        ("الطب العام والوقاية", "🏥"), ("التغذية العلاجية", "🥗"), ("الصيدلة والأدوية", "💊"),
    ]),
    ("التعليم واللغات", "🎓", "المناهج، الدورات التدريبية، وتعلم اللغات.", [
        ("الدورات والتدريب", "📘"), ("اللغة العربية", "✒️"), ("اللغات الأجنبية", "🗣️"),
    ]),
    ("الطاقة والبيئة", "☀️", "الطاقة المتجددة، المناخ، وإدارة الموارد الطبيعية.", [
        ("الطاقة الشمسية", "🔆"), ("كفاءة الطاقة والعدادات", "🔋"), ("الموارد المائية", "🌊"),
    ]),
    ("الصناعة والإنتاج", "🏭", "خطوط الإنتاج، التصنيع الغذائي، وضبط الجودة.", [
        ("خطوط الإنتاج", "⚙️"), ("الصناعات الغذائية", "🥫"), ("مراقبة الجودة", "🔍"),
    ]),
    ("القانون والسياسات", "⚖️", "العقود، اللوائح التنظيمية، والاستشارات القانونية.", [
        ("العقود والاتفاقيات", "📜"), ("الملكية الفكرية", "©️"), ("اللوائح والأنظمة", "🏛️"),
    ]),
    ("التسويق والمبيعات", "📣", "الحملات الإعلانية، التسويق الرقمي، وإدارة المبيعات.", [
        ("التسويق الرقمي", "📱"), ("إدارة المبيعات", "🤝"), ("أبحاث السوق", "📊"),
    ]),
    ("السفر والجغرافيا", "✈️", "الرحلات، الخرائط، والخدمات اللوجستية والنقل.", [
        ("الرحلات والمسارات", "🧭"), ("النقل والشحن", "🚛"), ("المعالم والمواقع", "📍"),
    ]),
    ("المنزل والأسرة", "🏠", "تنظيم المنزل، الصيانة الدورية، وميزانية الأسرة.", [
        ("الصيانة المنزلية", "🔧"), ("مشتريات المنزل", "🛒"), ("تنظيم المواعيد الأسرية", "🗓️"),
    ]),
    ("الثقافة والتطوير الشخصي", "🌟", "القراءة، الملخصات، وإدارة الوقت والأهداف.", [
        ("المكتبة والملخصات", "📖"), ("إدارة الوقت والأهداف", "⏱️"), ("الفنون والتصميم", "🎨"),
    ]),
]

_PEOPLE = (
    "أحمد محمود", "محمد عبد الله", "سارة علي", "خالد إبراهيم",
    "فاطمة حسن", "يوسف مصطفى", "نور الهدى", "عمر الشريف",
    "د. طارق منصور", "م. ليلى رشيد",
)
_CITIES = (
    ("القاهرة", 30.0444, 31.2357),
    ("الإسكندرية", 31.2001, 29.9187),
    ("الرياض", 24.7136, 46.6753),
    ("دبي", 25.2048, 55.2708),
    ("عمّان", 31.9454, 35.9284),
    ("الدار البيضاء", 33.5731, -7.5898),
)
_BRANDS = ("Pedrollo", "Bosch", "Siemens", "Makita", "Grundfos", "Schneider", "LG", "Dell")
_STORES = ("وكيل القاهرة", "المتجر الهندسي", "مورد دولي", "سوق المعدات", "المركز الفني")
_SPECIES = ("Moringa oleifera", "Olea europaea", "Phoenix dactylifera", "Triticum aestivum", "Citrus sinensis")
_STAGES = ("إنبات", "نمو خضري", "إزهار", "عقد ثمار", "نضج")

_DEFAULT_RATES = (
    ("USD", 1.0), ("EGP", 50.0), ("EUR", 0.92), ("GBP", 0.79),
    ("SAR", 3.75), ("AED", 3.67), ("KWD", 0.31), ("QAR", 3.64),
    ("JOD", 0.71), ("MAD", 10.0), ("TRY", 36.0), ("JPY", 150.0),
)


def _fmt_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.2f} TB"


def generate_dataset(
    db_path: Path,
    total_notes: int = 200_000,
    chunk_size: int = 20_000,
    lang: str = "ar",
) -> dict[str, int]:
    t_total = time.perf_counter()

    # 1. إنشاء المخطط الرسمي عبر DatabaseManager
    dm = DatabaseManager(db_path)
    dm.dispose()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()

    # حذف الفهارس مؤقتًا لتسريع الإدراج المجمّع ثم إعادة بنائها في النهاية
    for _table, _ddl in _INDEX_DDL:
        tokens = _ddl.split()
        idx_name = tokens[tokens.index("ON") - 1]
        cur.execute(f"DROP INDEX IF EXISTS {idx_name}")
    conn.commit()

    cur.execute("PRAGMA foreign_keys = OFF;")
    cur.execute("PRAGMA journal_mode = OFF;")
    cur.execute("PRAGMA synchronous = OFF;")
    cur.execute("PRAGMA temp_store = MEMORY;")
    cur.execute("PRAGMA cache_size = -256000;")
    cur.execute("PRAGMA locking_mode = EXCLUSIVE;")

    now = datetime.now(timezone.utc)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    today = now.date()

    # إعدادات افتراضية وأسعار صرف
    cur.execute("BEGIN TRANSACTION;")
    cur.executemany(
        'INSERT OR REPLACE INTO app_settings ("key", value) VALUES (?, ?)',
        [("lang", lang), ("theme", "light"), ("scheme", "emerald")],
    )
    cur.executemany(
        "INSERT OR REPLACE INTO currency_rates (code, rate_to_usd, is_manual, updated_at) VALUES (?, ?, 0, ?)",
        [(c, r, now_str) for c, r in _DEFAULT_RATES],
    )

    # 2. إنشاء 15 فئة + 50 قسمًا
    sections: list[tuple[int, str, str]] = []  # (section_id, sec_name, cat_name)
    next_sec_id = 1
    for c_idx, (cat_name, cat_icon, cat_desc, sub_list) in enumerate(CATEGORIES_15):
        cat_id = next_sec_id
        next_sec_id += 1
        cur.execute(
            "INSERT INTO forum_sections (id, name, description, parent_id, accepts_notes, icon, sort_order, is_mandatory, created_at, updated_at) "
            "VALUES (?, ?, ?, NULL, 0, ?, ?, 0, ?, ?)",
            (cat_id, cat_name, cat_desc, cat_icon, c_idx, now_str, now_str),
        )
        for s_idx, (sec_name, sec_icon) in enumerate(sub_list):
            sec_id = next_sec_id
            next_sec_id += 1
            cur.execute(
                "INSERT INTO forum_sections (id, name, description, parent_id, accepts_notes, icon, sort_order, is_mandatory, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?, 0, ?, ?)",
                (sec_id, sec_name, f"قسم متخصص في {sec_name} ضمن فئة {cat_name}.", cat_id, sec_icon, s_idx, now_str, now_str),
            )
            sections.append((sec_id, sec_name, cat_name))
    conn.commit()
    assert len(CATEGORIES_15) == 15 and len(sections) == 50
    print(f"[1/3] تم إنشاء {len(CATEGORIES_15)} فئة و {len(sections)} قسمًا.", flush=True)

    # تجهيز قوالب JSON جاهزة لتسريع التوليد
    weather_jsons = [
        json.dumps({"temp_max": str(24 + d), "temp_min": str(11 + (d % 8)), "humidity_pct": str(35 + (d * 3) % 45), "wind_kmh": str(10 + d % 20), "rain_mm": "0" if d % 4 else "3.5"}, ensure_ascii=False)
        for d in range(16)
    ]
    water_jsons = [
        json.dumps({"source": ("بئر ارتوازي", "نهر", "خزان ري")[d % 3], "ph": f"{6.8 + (d % 12) * 0.1:.1f}", "ec": f"{0.6 + (d % 10) * 0.2:.2f}", "tds": str(420 + d * 85), "sar": f"{1.8 + (d % 6) * 0.4:.1f}"}, ensure_ascii=False)
        for d in range(16)
    ]
    soil_jsons = [
        json.dumps({"texture": ("رملية", "طميية", "طينية", "رملية طميية")[d % 4], "ph": f"{7.0 + (d % 9) * 0.1:.1f}", "ec": f"{0.9 + (d % 8) * 0.2:.2f}", "om_pct": f"{1.1 + (d % 6) * 0.3:.1f}", "npk": f"{35 + d * 2}-{16 + d}-{140 + d * 4}"}, ensure_ascii=False)
        for d in range(16)
    ]
    custom_env_json = json.dumps([{"name": "الحديد Fe", "value": "0.14", "unit": "ppm", "ref_limit": "< 0.3"}], ensure_ascii=False)
    bio_ms_jsons = [
        json.dumps([
            {"name": "مساحة مسطح الورقة", "value": 38.0 + d, "value_text": f"{38.0 + d:.1f}", "unit": "cm2", "category": "vegetative", "note": "R1"},
            {"name": "نسبة الرطوبة", "value": 11.2 + (d % 5) * 0.6, "value_text": f"{11.2 + (d % 5) * 0.6:.1f}", "unit": "%", "category": "quality", "note": ""},
            {"name": "عدد الأزهار / م²", "value": 28 + d * 2, "value_text": str(28 + d * 2), "unit": "count/m2", "category": "floral", "note": ""},
        ], ensure_ascii=False)
        for d in range(16)
    ]
    comp_row_q = json.dumps(["ممتازة", "جيدة جدًا"], ensure_ascii=False)
    comp_row_w = json.dumps(["سنتان", "سنة واحدة"], ensure_ascii=False)
    sketch_rect_json = json.dumps({"shapes": [{"type": "rect", "points": [[40, 40], [280, 200]], "color": "#0A7456", "width": 2.4}]}, ensure_ascii=False)
    sketch_circ_json = json.dumps({"shapes": [{"type": "circle", "points": [[160, 120], [240, 120]], "color": "#5B3BC4", "width": 2.4}]}, ensure_ascii=False)
    sketch_poly_json = json.dumps({"shapes": [{"type": "polygon", "points": [[40, 40], [220, 40], [260, 160], [120, 200], [40, 140]], "color": "#B03E17", "width": 2.4}]}, ensure_ascii=False)

    dates_ts = [(now - timedelta(days=d % 365, minutes=(d * 17) % 1440)).strftime("%Y-%m-%d %H:%M:%S") for d in range(1024)]
    dates_iso = [(today - timedelta(days=d % 365)).isoformat() for d in range(365)]
    appt_starts = [(datetime(today.year, today.month, today.day, 8 + (d % 10), 0, tzinfo=timezone.utc) + timedelta(days=(d % 120) - 30)) for d in range(512)]
    appt_pairs = [(dt.strftime("%Y-%m-%d %H:%M:%S"), (dt + timedelta(hours=1 + (i % 2))).strftime("%Y-%m-%d %H:%M:%S")) for i, dt in enumerate(appt_starts)]

    n_types = len(NOTE_TYPES)
    n_secs = len(sections)
    icons = [NOTE_TYPE_ICONS.get(t, "📝") for t in NOTE_TYPES]
    type_counts: dict[str, int] = {t: 0 for t in NOTE_TYPES}

    # عدادات مفاتيح الجداول المتخصصة
    id_contact = 0
    id_location = 0
    id_citation = 0
    id_procedure = 0
    id_meter = 0
    id_product = 0
    id_comparison = 0

    t_ins = time.perf_counter()
    print(f"[2/3] بدء إدراج {total_notes:,} ملاحظة بكل الأنواع الـ {n_types} (دفعات {chunk_size:,})...", flush=True)

    for start in range(0, total_notes, chunk_size):
        end = min(total_notes, start + chunk_size)

        notes_rows = []
        comments_rows = []
        contact_rows, phone_rows, web_rows = [], [], []
        loc_rows, loc_pt_rows = [], []
        bm_rows = []
        cit_rows, cit_det_rows = [], []
        proc_rows, proc_ing_rows, proc_step_rows = [], [], []
        appt_rows = []
        meter_rows, reading_rows = [], []
        prod_rows, price_rows, spec_rows = [], [], []
        comp_rows, comp_item_rows, comp_cr_rows = [], [], []
        env_rows = []
        bio_rows = []
        eng_rows = []

        for idx in range(start, end):
            nid = idx + 1
            nt_i = idx % n_types
            nt = NOTE_TYPES[nt_i]
            type_counts[nt] += 1
            sec_id, sec_name, cat_name = sections[idx % n_secs]
            ts = dates_ts[idx & 1023]
            d_iso = dates_iso[idx % 365]
            pinned = 1 if (idx % 250 == 0) else 0
            tags = f"{cat_name.split()[0]}، {sec_name.split()[0]}، {nt}"

            if nt == "simple":
                body = f"[b]ملاحظة عمل رقم {nid} — {sec_name}[/b]\nمتابعة تفصيلية لموضوع {sec_name} ضمن فئة {cat_name}."
            elif nt == "contact":
                person = _PEOPLE[idx % len(_PEOPLE)]
                city, clat, clng = _CITIES[idx % len(_CITIES)]
                body = f"بطاقة اتصال: {person} — {sec_name} #{nid}"
                id_contact += 1
                contact_rows.append((
                    id_contact, nid, f"{person} #{nid}", f"user{nid}@example.com",
                    f"حي {sec_name}، {city}", f"مقر {cat_name}، {city}",
                    round(clat + ((idx % 20) - 10) * 0.002, 6), round(clng + ((idx % 20) - 10) * 0.002, 6),
                    f"تخصص: {sec_name}", ts, ts,
                ))
                phone_rows.append((id_contact, "Mobile", f"+2010{10000000 + (idx % 89999999)}", 0))
                web_rows.append((id_contact, "Website", "https://www.moussahamdi.com", 0))
            elif nt == "location":
                city, clat, clng = _CITIES[idx % len(_CITIES)]
                gtype = ("point", "path", "rectangle", "polygon")[idx % 4]
                body = f"موقع وإحداثيات ({gtype}) في {city} — {sec_name} #{nid}"
                id_location += 1
                loc_rows.append((id_location, nid, gtype, f"{city} — قطاع {sec_name}", None, "none", "", ts, ts))
                off = ((idx % 15) - 7) * 0.0015
                if gtype == "point":
                    loc_pt_rows.append((id_location, round(clat + off, 6), round(clng + off, 6), "P1", 0))
                elif gtype in ("path", "rectangle"):
                    loc_pt_rows.append((id_location, round(clat + off, 6), round(clng + off, 6), "A", 0))
                    loc_pt_rows.append((id_location, round(clat + off + 0.0025, 6), round(clng + off + 0.003, 6), "B", 1))
                else:
                    loc_pt_rows.append((id_location, round(clat + off, 6), round(clng + off, 6), "A", 0))
                    loc_pt_rows.append((id_location, round(clat + off + 0.002, 6), round(clng + off + 0.003, 6), "B", 1))
                    loc_pt_rows.append((id_location, round(clat + off - 0.001, 6), round(clng + off + 0.004, 6), "C", 2))
            elif nt == "bookmark":
                body = f"مرجع إلكتروني في {sec_name} #{nid}"
                bm_rows.append((nid, f"https://www.moussahamdi.com/ref/{nid}", f"بوابة {sec_name}", f"رابط مرجعي ضمن {cat_name}.", ts, ts))
            elif nt == "citation":
                body = f"اقتباس موثق في {sec_name} #{nid}"
                id_citation += 1
                cit_rows.append((
                    id_citation, nid,
                    f"تنظيم المعرفة وتوثيق البيانات في {sec_name} يرفع كفاءة العمل والقرار.",
                    ("printed", "electronic", "website")[idx % 3],
                    f"المرجع الشامل في {cat_name}", _PEOPLE[idx % len(_PEOPLE)],
                    str(2018 + (idx % 9)), "https://www.moussahamdi.com", f"ص {10 + (idx % 300)}", ts, ts,
                ))
                cit_det_rows.append((id_citation, "الناشر", "دار المعرفة العلمية", 0))
            elif nt == "procedure":
                body = f"برنامج خطوات ومكونات — {sec_name} #{nid}"
                id_procedure += 1
                proc_rows.append((id_procedure, nid, ("general", "cooking", "fertilization", "pest_control")[idx % 4], 1 + (idx % 3), f"إجراء قياسي ضمن {sec_name}.", ts, ts))
                proc_ing_rows.append((id_procedure, "مادة أساسية A", float(100 + (idx % 400)), "g", 1 + (idx % 3), "", 0))
                proc_ing_rows.append((id_procedure, "محلول مساعد B", float(200 + (idx % 600)), "ml", 1, "", 1))
                proc_step_rows.append((id_procedure, "تجهيز المكونات ومعايرة الكميات", 20.0, "minutes", 0))
                proc_step_rows.append((id_procedure, "التنفيذ والمتابعة المرحلية", 2.0, "hours", 1))
            elif nt == "appointment":
                body = f"موعد متابعة: {sec_name} #{nid}"
                st_s, en_s = appt_pairs[idx & 511]
                appt_rows.append((nid, None, st_s, en_s, 1 if (idx % 10 == 0) else 0, f"قاعة {cat_name}", ("scheduled", "completed", "cancelled")[idx % 3], ts, ts))
            elif nt == "meter":
                mtype, unit = (("electricity", "kWh"), ("water", "m3"), ("gas", "m3"), ("fuel", "L"), ("internet", "GB"))[idx % 5]
                cur_code = ("EGP", "USD", "SAR")[idx % 3]
                body = f"سجل عداد ({mtype}) — {sec_name} #{nid}"
                id_meter += 1
                meter_rows.append((id_meter, nid, mtype, f"MTR-{100000 + nid}", unit, round(1.5 + (idx % 10) * 0.5, 2), cur_code, f"متابعة استهلاك {sec_name}", ts, ts))
                base_v = float(1000 + (idx % 9000))
                reading_rows.append((id_meter, dates_iso[(idx + 30) % 365], base_v, "قراءة سابقة", 0))
                reading_rows.append((id_meter, d_iso, base_v + 185.0, "قراءة حالية", 1))
            elif nt == "product":
                brand = _BRANDS[idx % len(_BRANDS)]
                cur_code = ("EGP", "USD", "EUR", "SAR")[idx % 4]
                base_p = float(150 + (idx % 2400))
                body = f"منتج {brand} — {sec_name} #{nid}"
                id_product += 1
                prod_rows.append((id_product, nid, sec_name, brand, cur_code, "", ts, ts))
                price_rows.append((id_product, _STORES[idx % len(_STORES)], base_p, cur_code, dates_iso[(idx + 15) % 365], "", 0))
                price_rows.append((id_product, _STORES[(idx + 1) % len(_STORES)], round(base_p * 1.06, 2), cur_code, d_iso, "", 1))
                spec_rows.append((id_product, "الضمان", str(12 * (1 + (idx % 3))), "شهر", 0))
            elif nt == "comparison":
                disp_cur = ("USD", "EGP", "EUR", "SAR")[idx % 4]
                body = f"مقارنة عروض ومواصفات — {sec_name} #{nid}"
                id_comparison += 1
                comp_rows.append((id_comparison, nid, disp_cur, f"مقارنة عروض {sec_name}", ts, ts))
                comp_item_rows.append((id_comparison, None, f"خيار A ({_BRANDS[idx % len(_BRANDS)]})", float(220 + (idx % 400)), "USD", 4.7, 1, 0))
                comp_item_rows.append((id_comparison, None, f"خيار B ({_BRANDS[(idx + 1) % len(_BRANDS)]})", float(11500 + (idx % 8000)), "EGP", 4.1, 0, 1))
                comp_cr_rows.append((id_comparison, "الجودة", comp_row_q, 0))
                comp_cr_rows.append((id_comparison, "الضمان", comp_row_w, 1))
            elif nt == "environment":
                ekind = ("weather", "water", "soil", "combined")[idx % 4]
                body = f"تقرير بيئي ({ekind}) — {sec_name} #{nid}"
                env_rows.append((
                    nid, ekind, d_iso, f"محطة رصد {sec_name}", None,
                    weather_jsons[idx & 15], water_jsons[idx & 15], soil_jsons[idx & 15],
                    custom_env_json, "", ts, ts,
                ))
            elif nt == "bio":
                body = f"تجربة حيوية وجودة عينات — {sec_name} #{nid}"
                bio_rows.append((
                    nid, f"EXP-2026-{nid:06d}", ("R1-R2", "R1-R3", "Batch-A")[idx % 3],
                    _SPECIES[idx % len(_SPECIES)], _STAGES[idx % len(_STAGES)],
                    d_iso, "قالب تجارب علمية", None, None, None,
                    bio_ms_jsons[idx & 15], "", ts, ts,
                ))
            else:  # engineering
                sk = idx % 3
                depth = round(1.0 + (idx % 8) * 0.5, 2)
                if sk == 0:
                    sketch_j, s3d, perim, area = sketch_rect_json, "prism", 20.0, 24.0
                elif sk == 1:
                    sketch_j, s3d, perim, area = sketch_circ_json, "cylinder", 12.57, 12.57
                else:
                    sketch_j, s3d, perim, area = sketch_poly_json, "prism", 18.4, 19.2
                body = f"كروكي هندسي وحسابات ({s3d}) — {sec_name} #{nid}"
                eng_rows.append((nid, "m", 40.0, depth, s3d, sketch_j, perim, area, round(area * depth, 2), f"تصميم هندسي ضمن {sec_name}", ts, ts))

            notes_rows.append((nid, sec_id, nt, icons[nt_i], body, tags, pinned, ts, ts))

            if idx % 10 == 0:
                comments_rows.append((nid, "💬", f"تعليق متابعة على {sec_name} — مراجعة بتاريخ {d_iso}.", ts, ts))

        cur.execute("BEGIN TRANSACTION;")
        cur.executemany(
            "INSERT INTO notes (id, section_id, note_type, icon, body, tags, is_pinned, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            notes_rows,
        )
        if comments_rows:
            cur.executemany(
                "INSERT INTO note_comments (note_id, icon, body, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                comments_rows,
            )
        if contact_rows:
            cur.executemany(
                "INSERT INTO contact_profiles (id, note_id, full_name, email, home_address, work_address, latitude, longitude, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                contact_rows,
            )
            cur.executemany("INSERT INTO contact_phones (contact_id, label, phone_number, sort_order) VALUES (?, ?, ?, ?)", phone_rows)
            cur.executemany("INSERT INTO contact_websites (contact_id, label, url, sort_order) VALUES (?, ?, ?, ?)", web_rows)
        if loc_rows:
            cur.executemany(
                "INSERT INTO location_profiles (id, note_id, geometry_type, address_text, contact_note_id, address_slot, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                loc_rows,
            )
            cur.executemany("INSERT INTO location_points (location_id, latitude, longitude, label, sort_order) VALUES (?, ?, ?, ?, ?)", loc_pt_rows)
        if bm_rows:
            cur.executemany(
                "INSERT INTO bookmark_profiles (note_id, url, site_name, notes_summary, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                bm_rows,
            )
        if cit_rows:
            cur.executemany(
                "INSERT INTO citation_profiles (id, note_id, quote_text, source_kind, reference_name, author, publication_year, source_url, page_or_location, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                cit_rows,
            )
            cur.executemany("INSERT INTO citation_custom_details (citation_id, field_name, field_value, sort_order) VALUES (?, ?, ?, ?)", cit_det_rows)
        if proc_rows:
            cur.executemany(
                "INSERT INTO procedure_profiles (id, note_id, domain, default_splits, summary_notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                proc_rows,
            )
            cur.executemany("INSERT INTO procedure_ingredients (procedure_id, name, quantity, unit, split_parts, notes, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?)", proc_ing_rows)
            cur.executemany("INSERT INTO procedure_steps (procedure_id, instruction, duration_value, duration_unit, sort_order) VALUES (?, ?, ?, ?, ?)", proc_step_rows)
        if appt_rows:
            cur.executemany(
                "INSERT INTO appointment_profiles (note_id, linked_note_id, start_at, end_at, is_all_day, location_text, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                appt_rows,
            )
        if meter_rows:
            cur.executemany(
                "INSERT INTO meter_profiles (id, note_id, meter_type, meter_number, unit, unit_price, currency, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                meter_rows,
            )
            cur.executemany("INSERT INTO meter_readings (meter_id, reading_date, value, note, sort_order) VALUES (?, ?, ?, ?, ?)", reading_rows)
        if prod_rows:
            cur.executemany(
                "INSERT INTO product_profiles (id, note_id, category, brand, currency, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                prod_rows,
            )
            cur.executemany("INSERT INTO product_prices (product_id, store_name, price, currency, price_date, note, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?)", price_rows)
            cur.executemany("INSERT INTO product_specs (product_id, spec_name, spec_value, unit, sort_order) VALUES (?, ?, ?, ?, ?)", spec_rows)
        if comp_rows:
            cur.executemany(
                "INSERT INTO comparison_profiles (id, note_id, display_currency, summary_notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                comp_rows,
            )
            cur.executemany("INSERT INTO comparison_items (comparison_id, product_note_id, name, price, currency, rating, is_recommended, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", comp_item_rows)
            cur.executemany("INSERT INTO comparison_rows (comparison_id, criterion, values_json, sort_order) VALUES (?, ?, ?, ?)", comp_cr_rows)
        if env_rows:
            cur.executemany(
                "INSERT INTO environment_profiles (note_id, env_kind, measured_at, station_or_lab, location_note_id, weather_json, water_json, soil_json, custom_metrics_json, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                env_rows,
            )
        if bio_rows:
            cur.executemany(
                "INSERT INTO bio_profiles (note_id, experiment_code, replicate, species, stage, measured_at, template_name, location_note_id, env_note_id, procedure_note_id, measurements_json, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                bio_rows,
            )
        if eng_rows:
            cur.executemany(
                "INSERT INTO engineering_profiles (note_id, scale_unit, pixels_per_unit, depth_or_height, shape_3d, sketch_json, perimeter, area, volume, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                eng_rows,
            )
        conn.commit()

        elapsed = time.perf_counter() - t_ins
        pct = (end / total_notes) * 100.0
        print(f"    {pct:5.1f}% | {end:>7,} / {total_notes:,} | {end / max(elapsed, 1e-6):,.0f} ملاحظة/ث", flush=True)

    # استعادة الوضع الآمن WAL وتشغيل ANALYZE
    cur.execute("PRAGMA locking_mode = NORMAL;")
    cur.execute("PRAGMA journal_mode = WAL;")
    cur.execute("PRAGMA synchronous = NORMAL;")
    cur.execute("PRAGMA foreign_keys = ON;")
    conn.close()

    t_idx = time.perf_counter()
    print("[3/3] جارٍ بناء جميع الفهارس (Indexes) وتحديث الإحصاءات...", flush=True)
    dm = DatabaseManager(db_path)
    dm.dispose()
    print(f"    تم بناء الفهارس خلال {time.perf_counter() - t_idx:.2f} ثانية.", flush=True)

    size_bytes = db_path.stat().st_size if db_path.exists() else 0
    print("=" * 72)
    print(f"اكتمل التوليد: {total_notes:,} ملاحظة + 15 فئة + 50 قسمًا خلال {time.perf_counter() - t_total:.2f} ثانية | الحجم: {_fmt_size(size_bytes)}")
    print("=" * 72)
    return type_counts


def run_benchmark(db_path: Path) -> None:
    svc = NoteService(DatabaseManager(db_path))
    try:
        print("\n--- نتائج اختبار سرعة البرنامج على 200,000 ملاحظة ---")

        def timed(label: str, fn):
            t0 = time.perf_counter()
            res = fn()
            ms = (time.perf_counter() - t0) * 1000.0
            print(f"  • {label:<44s}: {ms:8.2f} ms")
            return res

        secs = timed("list_sections() (15 فئة + 50 قسم)", svc.list_sections)
        cats = [x for x in secs if not x["accepts_notes"]]
        forums = [x for x in secs if x["accepts_notes"]]
        print(f"    -> الفئات: {len(cats)} | الأقسام: {len(forums)}")

        stats = timed("comprehensive_stats() (جميع الأنواع)", svc.comprehensive_stats)
        print(f"    -> إجمالي الملاحظات: {stats.get('notes', 0):,} | التعليقات: {stats.get('comments', 0):,}")

        sid = forums[0]["id"]
        page1 = timed("list_notes_page(page=1, section_id)", lambda: svc.list_notes_page(page=1, section_id=sid))
        timed("list_notes_page(page=100, section_id)", lambda: svc.list_notes_page(page=100, section_id=sid))
        timed("list_all_tags()", svc.list_all_tags)
        timed("search_engine_text('الذكاء الاصطناعي')", lambda: svc.search_engine_text("الذكاء الاصطناعي"))

        # التحقق من فتح ملاحظة من كل نوع من الأنواع الـ 13
        t0 = time.perf_counter()
        loaded = 0
        for nid in range(1, len(NOTE_TYPES) + 1):
            note = svc.get_note(nid)
            assert note is not None and note["note_type"] == NOTE_TYPES[nid - 1], f"Failed note {nid}"
            loaded += 1
        print(f"  • {'get_note() لجميع الأنواع الـ 13 مجتمعة':<44s}: {(time.perf_counter() - t0) * 1000.0:8.2f} ms ({loaded}/13)")
        if page1["items"]:
            timed("get_note() لملاحظة واحدة", lambda: svc.get_note(page1["items"][0]["id"]))
    finally:
        svc.db.dispose()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="توليد 200,000 ملاحظة بكل الأنواع و50 قسمًا تحت 15 فئة لاختبار السرعة")
    p.add_argument("--db", default="stress_200k.db", help="مسار ملف قاعدة البيانات (افتراضيًا: stress_200k.db)")
    p.add_argument("--notes", type=int, default=200_000, help="عدد الملاحظات (افتراضيًا: 200000)")
    p.add_argument("--lang", default="ar", choices=["ar", "en", "fr", "es", "de", "it"])
    p.add_argument("--reset", action="store_true", help="حذف قاعدة البيانات السابقة قبل التوليد")
    p.add_argument("--benchmark-only", action="store_true", help="تشغيل قياس السرعة فقط")
    args = p.parse_args(argv)

    db_path = Path(args.db).expanduser().resolve()
    if not args.benchmark_only:
        if args.reset and db_path.exists():
            db_path.unlink()
            for suffix in ("-wal", "-shm"):
                aux = Path(str(db_path) + suffix)
                if aux.exists():
                    aux.unlink()
        generate_dataset(db_path, total_notes=max(len(NOTE_TYPES), args.notes), lang=args.lang)

    if db_path.exists():
        run_benchmark(db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
