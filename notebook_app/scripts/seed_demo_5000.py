#!/usr/bin/env python3
"""
MOUSSAHAMDI Notebook 1.3.0 Gold — Large-Scale Realistic Demo Data Generator
(`seed_demo_5000.py`)

يولّد قاعدة بيانات SQLite تجريبية واقعية وعالية السرعة تحتوي على:
  • 20 تصنيفًا عامًا (غير مرتبطة بأنواع ملاحظات البرنامج)
  • 180 منتدى (9 منتديات متخصصة داخل كل تصنيف)
  • 5,000 ملاحظة موزّعة بالتساوي على جميع أنواع الملاحظات الـ 13 وعلى المنتديات الـ 180
  • تعليقات، روابط بين الملاحظات، قوالب حيوية مخصصة، وأسعار صرف افتراضية

الاستخدام:
    python seed_demo_5000.py                           # ينشئ demo_5000.db
    python seed_demo_5000.py --db big.db --reset       # حذف وإعادة التوليد
    python seed_demo_5000.py --notes 5000 --launch     # توليد ثم فتح البرنامج مباشرة
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from notebook_app.core.database import DatabaseManager
from notebook_app.core.theme import NOTE_TYPE_ICONS, NOTE_TYPES
from notebook_app.models import (
    AppointmentProfile,
    BioProfile,
    BookmarkProfile,
    CitationCustomDetail,
    CitationProfile,
    ComparisonItem,
    ComparisonProfile,
    ComparisonRow,
    ContactPhone,
    ContactProfile,
    ContactWebsite,
    EngineeringProfile,
    EnvironmentProfile,
    ForumSection,
    LocationPoint,
    LocationProfile,
    MeterProfile,
    MeterReading,
    Note,
    NoteComment,
    ProcedureIngredient,
    ProcedureProfile,
    ProcedureStep,
    ProductPrice,
    ProductProfile,
    ProductSpec,
)
from notebook_app.services.note_service import NoteService
from notebook_app.services.validators import compute_engineering_metrics


# ------------------------------------------------------------------------------
# 20 تصنيفًا عامًا × 9 منتديات لكل تصنيف = 180 منتدى (مستقلة تمامًا عن أنواع الملاحظات)
# ------------------------------------------------------------------------------
CATEGORIES_AND_FORUMS: list[tuple[str, str, str, list[tuple[str, str]]]] = [
    ("الأعمال والإدارة", "💼", "إدارة الشركات، التخطيط الاستراتيجي، والموارد البشرية.", [
        ("التخطيط الاستراتيجي", "🎯"), ("إدارة المشاريع", "📋"), ("الموارد البشرية", "👥"),
        ("سلاسل الإمداد", "🚚"), ("خدمة العملاء", "🎧"), ("إدارة الجودة", "✅"),
        ("الاجتماعات والمحاضر", "🗂️"), ("ريادة الأعمال", "🚀"), ("التحول المؤسسي", "🏢"),
    ]),
    ("التكنولوجيا والبرمجة", "💻", "تطوير البرمجيات، البنية التحتية، والأمن السيبراني.", [
        ("تطوير الويب", "🌐"), ("تطبيقات سطح المكتب", "🖥️"), ("قواعد البيانات", "🗄️"),
        ("الذكاء الاصطناعي", "🤖"), ("الأمن السيبراني", "🛡️"), ("الحوسبة السحابية", "☁️"),
        ("الشبكات والأنظمة", "🔌"), ("هندسة البرمجيات", "⚙️"), ("المصادر المفتوحة", "🔓"),
    ]),
    ("العلوم والأبحاث", "🔬", "البحث العلمي، المختبرات، والمنهجية الأكاديمية.", [
        ("الفيزياء التطبيقية", "⚛️"), ("الكيمياء التحليلية", "🧪"), ("علم الأحياء", "🧬"),
        ("الإحصاء وتحليل البيانات", "📊"), ("منهجية البحث", "📚"), ("الأوراق العلمية", "📄"),
        ("المختبرات والأجهزة", "🔭"), ("الابتكار وبراءات الاختراع", "💡"), ("الرياضيات والنمذجة", "➗"),
    ]),
    ("الزراعة واستصلاح الأراضي", "🌾", "الإنتاج الزراعي، التشجير، وأنظمة الري الحديثة.", [
        ("المحاصيل الحقلية", "🌿"), ("البساتين والأشجار المثمرة", "🌳"), ("أنظمة الري الحديث", "💧"),
        ("التسميد وتغذية النبات", "🌱"), ("وقاية النبات والمكافحة", "🛡️"), ("المشاتل والإكثار", "🪴"),
        ("الزراعة العضوية", "🍃"), ("الميكنة الزراعية", "🚜"), ("الزراعة الصحراوية", "🏜️"),
    ]),
    ("الهندسة والإنشاءات", "🏗️", "الهندسة المدنية، المعمارية، والميكانيكية.", [
        ("الهندسة المدنية", "🧱"), ("التصميم المعماري", "🏛️"), ("المساحة والخرائط", "🗺️"),
        ("الهندسة الكهربائية", "⚡"), ("الهندسة الميكانيكية", "🔧"), ("إدارة المواقع", "👷"),
        ("مواد البناء والمواصفات", "🪨"), ("الصيانة والتشغيل", "🛠️"), ("السلامة المهنية", "🦺"),
    ]),
    ("الاقتصاد والمالية", "💰", "الأسواق، الميزانيات، المحاسبة، والاستثمار.", [
        ("الميزانيات والتخطيط المالي", "📑"), ("المحاسبة والمراجعة", "🧮"), ("الأسواق والأسعار", "📈"),
        ("الاستثمار والأصول", "🏦"), ("العملات وأسعار الصرف", "💱"), ("المشتريات والتوريد", "🛒"),
        ("الضرائب والجمارك", "🧾"), ("التمويل والمصارف", "💳"), ("التجارة الدولية", "🚢"),
    ]),
    ("الصحة والطب", "🩺", "الرعاية الصحية، التغذية، والوقاية الطبية.", [
        ("الطب العام والوقاية", "🏥"), ("التغذية العلاجية", "🥗"), ("الصيدلة والأدوية", "💊"),
        ("التحاليل الطبية", "🩸"), ("الصحة النفسية", "🧠"), ("الإسعافات الأولية", "🚑"),
        ("طب الأسنان والعيون", "👁️"), ("الأجهزة الطبية", "🩻"), ("السجلات الصحية", "📋"),
    ]),
    ("التعليم واللغات", "🎓", "المناهج، الدورات التدريبية، وتعلم اللغات.", [
        ("الدورات والتدريب", "📘"), ("اللغة العربية وبلاغتها", "✒️"), ("اللغة الإنجليزية", "🔤"),
        ("اللغات الأوروبية", "🗣️"), ("التعليم الجامعي", "🏫"), ("التعلم الذاتي", "🎧"),
        ("المكتبة والملخصات", "📖"), ("الاختبارات والشهادات", "🏅"), ("تطوير المناهج", "📝"),
    ]),
    ("الطاقة والبيئة والاستدامة", "☀️", "الطاقة المتجددة، المناخ، وإدارة الموارد الطبيعية.", [
        ("الطاقة الشمسية", "🔆"), ("كفاءة الطاقة والعدادات", "🔋"), ("الموارد المائية", "🌊"),
        ("التغير المناخي والطقس", "🌦️"), ("إعادة التدوير والنفايات", "♻️"), ("التشجير والكربون", "🌲"),
        ("البيئة الصحراوية", "🐪"), ("الأثر البيئي", "🌍"), ("المدن المستدامة", "🏙️"),
    ]),
    ("الصناعة والإنتاج", "🏭", "خطوط الإنتاج، التصنيع الغذائي، وضبط الجودة.", [
        ("خطوط الإنتاج", "⚙️"), ("الصناعات الغذائية", "🥫"), ("التعبئة والتغليف", "📦"),
        ("مراقبة الجودة الصناعية", "🔍"), ("المخازن والمستودعات", "🏬"), ("الصيانة الوقائية", "🔩"),
        ("التصنيع المحلي", "🛠️"), ("المواصفات القياسية", "📏"), ("التكاليف الصناعية", "💲"),
    ]),
    ("القانون والسياسات العامة", "⚖️", "التشريعات، العقود، واللوائح التنظيمية.", [
        ("العقود والاتفاقيات", "📜"), ("القانون التجاري", "🏛️"), ("القانون الإداري", "📁"),
        ("الملكية الفكرية", "©️"), ("السياسات العامة", "🗺️"), ("الحوكمة والامتثال", "✔️"),
        ("اللوائح البيئية", "🌿"), ("التراخيص والتصاريح", "🪪"), ("الاستشارات القانونية", "👨‍⚖️"),
    ]),
    ("التسويق والمبيعات", "📣", "بناء العلامة التجارية، المبيعات، وأبحاث السوق.", [
        ("أبحاث السوق", "🔎"), ("التسويق الرقمي", "📱"), ("المبيعات والتفاوض", "🤝"),
        ("العلامة التجارية", "🏷️"), ("التسعير والمنافسة", "⚖️"), ("التجارة الإلكترونية", "🛍️"),
        ("العلاقات العامة", "🎙️"), ("تحليل سلوك المستهلك", "📊"), ("الحملات الإعلانية", "📢"),
    ]),
    ("السفر والجغرافيا والنقل", "✈️", "الرحلات، الطرق، اللوجستيات، والمدن.", [
        ("تخطيط الرحلات", "🧳"), ("المدن والمعالم", "🗺️"), ("الطرق والمواصلات", "🛣️"),
        ("الفنادق والإقامة", "🏨"), ("الجغرافيا الطبيعية", "⛰️"), ("الواحات والصحارى", "🏝️"),
        ("السياحة البيئية", "🏕️"), ("الشحن والنقل البري", "🚛"), ("الوثائق والتأشيرات", "🛂"),
    ]),
    ("المنزل والأسرة", "🏠", "إدارة شؤون المنزل، الصيانة، والميزانية الأسرية.", [
        ("الصيانة المنزلية", "🔨"), ("فواتير ومرافق المنزل", "💡"), ("الأجهزة الكهربائية", "📺"),
        ("المشتريات المنزلية", "🧺"), ("التنظيم والديكور", "🛋️"), ("الحديقة المنزلية", "🌻"),
        ("شؤون الأسرة والمدارس", "👨‍👩‍👧‍👦"), ("المناسبات العائلية", "🎉"), ("الأمان المنزلي", "🔐"),
    ]),
    ("الغذاء والطهي", "🍳", "الوصفات، التغذية اليومية، والمطابخ العالمية.", [
        ("الأطباق الرئيسية", "🍲"), ("المخبوزات والحلويات", "🥐"), ("المشروبات الساخنة والباردة", "☕"),
        ("الغذاء الصحي", "🥑"), ("حفظ الأغذية والتجفيف", "🫙"), ("التوابل والمكونات", "🌶️"),
        ("قوائم التسوق الأسبوعية", "📝"), ("المطبخ العربي", "🥘"), ("المطبخ العالمي", "🍝"),
    ]),
    ("الثقافة والأدب والإعلام", "📖", "القراءة، الكتابة، الفكر، والإعلام الرقمي.", [
        ("مراجعات الكتب", "📚"), ("الأدب والرواية", "✍️"), ("الفلسفة والفكر", "💭"),
        ("الشعر والبلاغة", "🪶"), ("الصحافة والمقالات", "📰"), ("البودكاست والوثائقيات", "🎧"),
        ("المسرح والسينما", "🎬"), ("الترجمة والنشر", "🌐"), ("المقولات والاقتباسات", "❝"),
    ]),
    ("التاريخ والتراث", "🏺", "التاريخ القديم والحديث، الآثار، والعمارة التراثية.", [
        ("التاريخ المصري القديم", "🐪"), ("التاريخ الإسلامي", "🕌"), ("التاريخ الحديث والمعاصر", "🕰️"),
        ("الآثار والمتاحف", "🏛️"), ("التراث الشعبي", "🪕"), ("السير والتراجم", "👤"),
        ("العمارة التاريخية", "🏰"), ("الخرائط التاريخية", "🧭"), ("المخطوطات والوثائق", "📜"),
    ]),
    ("الفنون والتصميم", "🎨", "التصميم الجرافيكي، التصوير، والحرف اليدوية.", [
        ("التصميم الجرافيكي", "🖌️"), ("تصميم واجهات المستخدم", "📐"), ("التصوير الفوتوغرافي", "📷"),
        ("الخط العربي والزخرفة", "✒️"), ("الرسم والتشكيل", "🖼️"), ("التصميم الصناعي", "⚙️"),
        ("الحرف اليدوية", "🧶"), ("الألوان والهوية البصرية", "🌈"), ("المعارض الفنية", "🏛️"),
    ]),
    ("الرياضة واللياقة", "🏃", "التمارين، اللياقة البدنية، والرياضات الجماعية.", [
        ("برامج اللياقة البدنية", "🏋️"), ("الجري والمشي", "👟"), ("السباحة والرياضات المائية", "🏊"),
        ("كرة القدم والرياضات الجماعية", "⚽"), ("المعدات الرياضية", "🎽"), ("التغذية الرياضية", "🥤"),
        ("الإصابات والتأهيل", "🩹"), ("البطولات والجداول", "🏆"), ("الأنشطة الخارجية والتخييم", "⛺"),
    ]),
    ("التطوير الشخصي والإنتاجية", "🌟", "إدارة الوقت، العادات، والأهداف الشخصية.", [
        ("إدارة الوقت والأولويات", "⏱️"), ("الأهداف السنوية", "🎯"), ("بناء العادات", "🔁"),
        ("التأمل والتركيز", "🧘"), ("مهارات التواصل", "💬"), ("القراءة السريعة والتلخيص", "📑"),
        ("المشاريع الشخصية", "🧩"), ("التقييم والمراجعة الشهرية", "📅"), ("الأفكار والإلهام", "💡"),
    ]),
]

assert len(CATEGORIES_AND_FORUMS) == 20
assert sum(len(f) for _, _, _, f in CATEGORIES_AND_FORUMS) == 180

_PEOPLE = [
    "أحمد محمود", "سارة علي", "خالد حسن", "منى إبراهيم", "طارق عبد الله",
    "نور الهدى سعيد", "يوسف مصطفى", "ليلى منصور", "عمر فاروق", "هدى الشريف",
]
_CITIES = [
    ("القاهرة", 30.0444, 31.2357), ("الإسكندرية", 31.2001, 29.9187),
    ("الواحات البحرية", 28.3489, 28.8620), ("الجيزة", 30.0131, 31.2089),
    ("المنصورة", 31.0409, 31.3785), ("أسوان", 24.0889, 32.8998),
    ("الغردقة", 27.2579, 33.8116), ("الأقصر", 25.6872, 32.6396),
]
_CURRENCIES = ["EGP", "USD", "EUR", "SAR", "AED"]
_BRANDS = ["Pedrollo", "Bosch", "Siemens", "LONGi", "HP", "Dell", "Grundfos", "Makita", "Philips", "AgroTech"]
_STORES = ["وكيل القاهرة", "مورد الإسكندرية", "شركة النور", "المتجر المركزي", "استيراد مباشر", "موزع الخليج"]
_SPECIES = ["Moringa oleifera", "Phoenix dactylifera", "Olea europaea", "Citrus sinensis", "Triticum aestivum", "Solanum lycopersicum"]
_STAGES = ["إنبات", "نمو خضري", "إزهار", "عقد ثمار", "نضج وحصاد"]


def seed_large_dataset(
    db: DatabaseManager,
    total_notes: int = 5000,
    lang: str = "ar",
    seed_val: int = 127,
) -> dict[str, int]:
    """توليد 20 تصنيفًا + 180 منتدى + 5000 ملاحظة موزعة على الأنواع الـ 13 باستخدام إدراجات مجمّعة سريعة."""
    rng = random.Random(seed_val)
    svc = NoteService(db)
    svc.set_setting("lang", lang)
    svc.set_reference_currency("USD")
    svc.set_manual_rate("EGP", 49.50)
    svc.set_manual_rate("SAR", 3.75)
    svc.set_manual_rate("EUR", 0.92)
    svc.set_manual_rate("AED", 3.6725)
    svc.save_bio_template(
        "قالب تجارب علمية مخصص",
        [
            {"name": "مساحة مسطح الورقة", "unit": "cm2", "category": "vegetative"},
            {"name": "عدد الأوراق", "unit": "count", "category": "vegetative"},
            {"name": "عدد الأزهار / م²", "unit": "count/m2", "category": "floral"},
            {"name": "نسبة الرطوبة", "unit": "%", "category": "quality"},
            {"name": "وزن العينة", "unit": "g", "category": "yield"},
        ],
    )

    now = datetime.now(timezone.utc)
    today = now.date()

    # 1. إنشاء 20 تصنيفًا و180 منتدى داخل معاملة واحدة
    forum_ids: list[tuple[int, str, str]] = []  # (id, forum_name, cat_name)
    with db.session() as s:
        for cat_idx, (cat_name, cat_icon, cat_desc, forums) in enumerate(CATEGORIES_AND_FORUMS):
            cat = ForumSection(
                name=cat_name,
                description=cat_desc,
                parent_id=None,
                accepts_notes=False,
                icon=cat_icon,
                sort_order=cat_idx,
                is_mandatory=False,
                created_at=now,
                updated_at=now,
            )
            s.add(cat)
            s.flush()
            for f_idx, (f_name, f_icon) in enumerate(forums):
                sec = ForumSection(
                    name=f_name,
                    description=f"منتدى {f_name} ضمن تصنيف {cat_name}.",
                    parent_id=cat.id,
                    accepts_notes=True,
                    icon=f_icon,
                    sort_order=f_idx,
                    is_mandatory=False,
                    created_at=now,
                    updated_at=now,
                )
                s.add(sec)
                s.flush()
                forum_ids.append((int(sec.id), f_name, cat_name))

    # 2. توزيع متوازن للـ 5000 ملاحظة على الأنواع الـ 13
    n_types = len(NOTE_TYPES)
    base_per_type = total_notes // n_types
    remainder = total_notes % n_types
    type_plan: list[str] = []
    for idx, nt in enumerate(NOTE_TYPES):
        count = base_per_type + (1 if idx < remainder else 0)
        type_plan.extend([nt] * count)

    # نحافظ على إنشاء جهات الاتصال والمواقع والمنتجات مبكرًا لتمكين الربط المرجعي
    priority_order = [
        "simple", "contact", "location", "product", "procedure", "environment",
        "bookmark", "citation", "appointment", "meter", "comparison", "bio", "engineering",
    ]
    type_plan.sort(key=lambda t: priority_order.index(t))

    created_contacts: list[int] = []
    created_locations: list[int] = []
    created_products: list[tuple[int, str, float, str]] = []
    created_procedures: list[int] = []
    created_simple: list[int] = []

    batch_size = 250
    for start in range(0, total_notes, batch_size):
        end = min(total_notes, start + batch_size)
        with db.session() as s:
            for i in range(start, end):
                nt = type_plan[i]
                sec_id, f_name, cat_name = forum_ids[i % len(forum_ids)]
                ts = now - timedelta(days=rng.randint(0, 365), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
                icon = NOTE_TYPE_ICONS.get(nt, "📝")
                pinned = (i % 45 == 0)
                tags = f"{cat_name.split()[0]}، {f_name.split()[0]}، تجريبي"

                # بناء نص/عنوان الملاحظة حسب النوع
                if nt == "simple":
                    body = (
                        f"[b]ملاحظة عمل رقم {i + 1} — {f_name}[/b]\n"
                        f"متابعة تفصيلية لموضوع {f_name} ضمن تصنيف {cat_name}، "
                        f"تشمل مراجعة الخطوات التنفيذية وتوثيق النتائج والتوصيات للفترة القادمة."
                    )
                elif nt == "contact":
                    person = rng.choice(_PEOPLE)
                    body = f"جهة اتصال: {person} ({f_name}) #{i + 1}"
                elif nt == "location":
                    city_name, _, _ = rng.choice(_CITIES)
                    body = f"موقع وإحداثيات في {city_name} — {f_name} #{i + 1}"
                elif nt == "bookmark":
                    body = f"مرجع إلكتروني مفيد حول {f_name} #{i + 1}"
                elif nt == "citation":
                    body = f"اقتباس علمي موثق في مجال {f_name} #{i + 1}"
                elif nt == "procedure":
                    body = f"برنامج خطوات ومكونات زمني — {f_name} #{i + 1}"
                elif nt == "appointment":
                    body = f"موعد متابعة: {f_name} #{i + 1}"
                elif nt == "meter":
                    body = f"سجل عداد واستهلاك دوري — {f_name} #{i + 1}"
                elif nt == "product":
                    brand = rng.choice(_BRANDS)
                    body = f"منتج {brand} — أسعار وخصائص ({f_name}) #{i + 1}"
                elif nt == "comparison":
                    body = f"مقارنة منتجات وعروض أسعار — {f_name} #{i + 1}"
                elif nt == "environment":
                    body = f"تقرير بيئي (طقس/مياه/تربة) — {f_name} #{i + 1}"
                elif nt == "bio":
                    body = f"سجل تجربة حيوية وجودة عينات — {f_name} #{i + 1}"
                else:  # engineering
                    body = f"كروكي هندسي وحسابات مساحة وحجم — {f_name} #{i + 1}"

                note = Note(
                    section_id=sec_id,
                    note_type=nt,
                    icon=icon,
                    body=body,
                    tags=tags,
                    is_pinned=pinned,
                    created_at=ts,
                    updated_at=ts,
                )
                s.add(note)
                s.flush()
                nid = int(note.id)

                # إضافة تعليق تلقائي لـ ~20% من الملاحظات
                if i % 5 == 0:
                    s.add(NoteComment(
                        note_id=nid,
                        icon="💬",
                        body=f"تعليق متابعة على {f_name}: تمت المراجعة والتحديث بتاريخ {ts.strftime('%Y-%m-%d')}.",
                        created_at=ts,
                        updated_at=ts,
                    ))

                # تعبئة الجداول المتخصصة لكل نوع
                if nt == "simple":
                    created_simple.append(nid)

                elif nt == "contact":
                    person = rng.choice(_PEOPLE)
                    city_name, clat, clng = rng.choice(_CITIES)
                    cp = ContactProfile(
                        note_id=nid,
                        full_name=f"{person} ({i + 1})",
                        email=f"user{i + 1}@example.com",
                        home_address=f"حي {f_name}، {city_name}",
                        work_address=f"مقر {cat_name}، {city_name}",
                        latitude=round(clat + rng.uniform(-0.04, 0.04), 6),
                        longitude=round(clng + rng.uniform(-0.04, 0.04), 6),
                        notes=f"تخصص: {f_name}",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(cp)
                    s.flush()
                    s.add(ContactPhone(contact_id=cp.id, label="Mobile", phone_number=f"+2010{rng.randint(10000000, 99999999)}", sort_order=0))
                    s.add(ContactWebsite(contact_id=cp.id, label="Website", url="https://www.moussahamdi.com", sort_order=0))
                    created_contacts.append(nid)

                elif nt == "location":
                    city_name, clat, clng = rng.choice(_CITIES)
                    gtype = rng.choice(["point", "path", "rectangle", "polygon"])
                    cid = rng.choice(created_contacts) if (created_contacts and i % 3 == 0) else None
                    lp = LocationProfile(
                        note_id=nid,
                        geometry_type=gtype,
                        address_text=f"{city_name} — قطاع {f_name}",
                        contact_note_id=cid,
                        address_slot="work" if cid else "none",
                        notes="",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(lp)
                    s.flush()
                    if gtype == "point":
                        pts = [(clat, clng, "P1")]
                    elif gtype in ("path", "rectangle"):
                        pts = [(clat, clng, "A"), (clat + 0.0025, clng + 0.003, "B")]
                    else:
                        pts = [(clat, clng, "A"), (clat + 0.002, clng + 0.003, "B"), (clat - 0.001, clng + 0.004, "C")]
                    for idx_p, (la, ln, lb) in enumerate(pts):
                        s.add(LocationPoint(location_id=lp.id, latitude=round(la + rng.uniform(-0.01, 0.01), 6), longitude=round(ln + rng.uniform(-0.01, 0.01), 6), label=lb, sort_order=idx_p))
                    created_locations.append(nid)

                elif nt == "bookmark":
                    s.add(BookmarkProfile(
                        note_id=nid,
                        url=f"https://www.moussahamdi.com/ref/{i + 1}",
                        site_name=f"بوابة {f_name}",
                        notes_summary=f"رابط مرجعي محفوظ ضمن {cat_name}.",
                        created_at=ts,
                        updated_at=ts,
                    ))

                elif nt == "citation":
                    cp = CitationProfile(
                        note_id=nid,
                        quote_text=f"تنظيم المعرفة وتوثيق البيانات بدقة في مجال {f_name} يرفع كفاءة القرار بنسبة ملموسة.",
                        source_kind=rng.choice(["printed", "electronic", "website"]),
                        reference_name=f"المرجع الشامل في {cat_name}",
                        author=rng.choice(_PEOPLE),
                        publication_year=str(rng.randint(2018, 2026)),
                        source_url="https://www.moussahamdi.com",
                        page_or_location=f"ص {rng.randint(12, 340)}",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(cp)
                    s.flush()
                    s.add(CitationCustomDetail(citation_id=cp.id, field_name="الناشر", field_value="دار المعرفة العلمية", sort_order=0))

                elif nt == "procedure":
                    pp = ProcedureProfile(
                        note_id=nid,
                        domain=rng.choice(["general", "cooking", "fertilization", "pest_control"]),
                        default_splits=rng.choice([1, 2, 3]),
                        summary_notes=f"إجراء قياسي ضمن {f_name}.",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(pp)
                    s.flush()
                    s.add(ProcedureIngredient(procedure_id=pp.id, name="مادة أساسية A", quantity=round(rng.uniform(50, 500), 1), unit="g", split_parts=rng.choice([1, 2, 3]), notes="", sort_order=0))
                    s.add(ProcedureIngredient(procedure_id=pp.id, name="محلول مساعد B", quantity=round(rng.uniform(100, 1000), 1), unit="ml", split_parts=1, notes="", sort_order=1))
                    s.add(ProcedureStep(procedure_id=pp.id, instruction="تجهيز المكونات ومعايرة الكميات", duration_value=rng.choice([15, 20, 30]), duration_unit="minutes", sort_order=0))
                    s.add(ProcedureStep(procedure_id=pp.id, instruction="التنفيذ والمتابعة المرحلية", duration_value=rng.choice([1, 2, 3]), duration_unit="hours", sort_order=1))
                    created_procedures.append(nid)

                elif nt == "appointment":
                    day_off = rng.randint(-45, 90)
                    start_hr = rng.randint(8, 17)
                    st_dt = datetime(today.year, today.month, today.day, start_hr, 0, tzinfo=timezone.utc) + timedelta(days=day_off)
                    en_dt = st_dt + timedelta(hours=rng.choice([1, 2]))
                    ln_id = rng.choice(created_simple) if (created_simple and i % 3 == 0) else None
                    s.add(AppointmentProfile(
                        note_id=nid,
                        linked_note_id=ln_id,
                        start_at=st_dt,
                        end_at=en_dt,
                        is_all_day=(i % 9 == 0),
                        location_text=f"قاعة {cat_name}",
                        status=rng.choice(["scheduled", "completed", "cancelled"]),
                        created_at=ts,
                        updated_at=ts,
                    ))

                elif nt == "meter":
                    mtype, unit = rng.choice([("electricity", "kWh"), ("water", "m3"), ("gas", "m3"), ("fuel", "L"), ("internet", "GB")])
                    cur = rng.choice(["EGP", "USD", "SAR"])
                    mp = MeterProfile(
                        note_id=nid,
                        meter_type=mtype,
                        meter_number=f"MTR-{10000 + i}",
                        unit=unit,
                        unit_price=round(rng.uniform(1.2, 12.0), 2),
                        currency=cur,
                        notes=f"متابعة استهلاك {f_name}",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(mp)
                    s.flush()
                    base_val = round(rng.uniform(500, 15000), 1)
                    for r_idx in range(3):
                        r_date = (today - timedelta(days=30 * (2 - r_idx))).isoformat()
                        s.add(MeterReading(meter_id=mp.id, reading_date=r_date, value=round(base_val, 1), note=f"قراءة #{r_idx + 1}", sort_order=r_idx))
                        base_val += rng.uniform(40, 350)

                elif nt == "product":
                    brand = rng.choice(_BRANDS)
                    cur = rng.choice(_CURRENCIES)
                    base_p = round(rng.uniform(25, 2500), 2)
                    pp = ProductProfile(
                        note_id=nid,
                        category=f_name,
                        brand=brand,
                        currency=cur,
                        notes="",
                        created_at=ts,
                        updated_at=ts,
                    )
                    s.add(pp)
                    s.flush()
                    s.add(ProductPrice(product_id=pp.id, store_name=rng.choice(_STORES), price=base_p, currency=cur, price_date=(today - timedelta(days=20)).isoformat(), note="", sort_order=0))
                    s.add(ProductPrice(product_id=pp.id, store_name=rng.choice(_STORES), price=round(base_p * rng.uniform(0.9, 1.15), 2), currency=cur, price_date=today.isoformat(), note="", sort_order=1))
                    s.add(ProductSpec(product_id=pp.id, spec_name="الضمان", spec_value=str(rng.choice([12, 24, 36])), unit="شهر", sort_order=0))
                    s.add(ProductSpec(product_id=pp.id, spec_name="الوزن", spec_value=str(round(rng.uniform(0.5, 45.0), 1)), unit="kg", sort_order=1))
                    created_products.append((nid, f"{brand} {f_name[:18]}", base_p, cur))

                elif nt == "comparison":
                    disp_cur = rng.choice(["USD", "EGP", "EUR", "SAR"])
                    cp = ComparisonProfile(note_id=nid, display_currency=disp_cur, summary_notes=f"مقارنة عروض {f_name}", created_at=ts, updated_at=ts)
                    s.add(cp)
                    s.flush()
                    if len(created_products) >= 2:
                        p1, p2 = rng.sample(created_products, 2)
                        s.add(ComparisonItem(comparison_id=cp.id, product_note_id=p1[0], name=p1[1], price=p1[2], currency=p1[3], rating=round(rng.uniform(4.0, 5.0), 1), is_recommended=True, sort_order=0))
                        s.add(ComparisonItem(comparison_id=cp.id, product_note_id=p2[0], name=p2[1], price=p2[2], currency=p2[3], rating=round(rng.uniform(3.2, 4.4), 1), is_recommended=False, sort_order=1))
                    else:
                        s.add(ComparisonItem(comparison_id=cp.id, product_note_id=None, name="خيار A", price=120.0, currency="USD", rating=4.6, is_recommended=True, sort_order=0))
                        s.add(ComparisonItem(comparison_id=cp.id, product_note_id=None, name="خيار B", price=5500.0, currency="EGP", rating=4.1, is_recommended=False, sort_order=1))
                    s.add(ComparisonRow(comparison_id=cp.id, criterion="الجودة", values_json=json.dumps(["ممتازة", "جيدة جدًا"], ensure_ascii=False), sort_order=0))
                    s.add(ComparisonRow(comparison_id=cp.id, criterion="الضمان", values_json=json.dumps(["سنتان", "سنة واحدة"], ensure_ascii=False), sort_order=1))

                elif nt == "environment":
                    ekind = rng.choice(["weather", "water", "soil", "combined"])
                    lid = rng.choice(created_locations) if created_locations else None
                    weather = {"temp_max": str(round(rng.uniform(18, 42), 1)), "temp_min": str(round(rng.uniform(6, 22), 1)), "humidity_pct": str(rng.randint(20, 80)), "wind_kmh": str(round(rng.uniform(5, 35), 1)), "rain_mm": str(round(rng.choice([0, 0, 0, 2.5, 8.0]), 1))}
                    water = {"source": rng.choice(["بئر ارتوازي", "نهر", "خزان ري"]), "ph": str(round(rng.uniform(6.4, 8.4), 2)), "ec": str(round(rng.uniform(0.4, 3.6), 2)), "tds": str(rng.randint(250, 2200)), "sar": str(round(rng.uniform(1.0, 6.5), 1))}
                    soil = {"texture": rng.choice(["رملية", "طميية", "طينية", "رملية طميية"]), "ph": str(round(rng.uniform(6.8, 8.2), 2)), "ec": str(round(rng.uniform(0.6, 3.0), 2)), "om_pct": str(round(rng.uniform(0.5, 3.2), 2)), "npk": f"{rng.randint(20, 80)}-{rng.randint(10, 40)}-{rng.randint(90, 220)}"}
                    custom = [{"name": "Fe", "value": str(round(rng.uniform(0.05, 0.4), 2)), "unit": "ppm", "ref_limit": "< 0.3"}]
                    s.add(EnvironmentProfile(
                        note_id=nid,
                        env_kind=ekind,
                        measured_at=ts.strftime("%Y-%m-%d"),
                        station_or_lab=f"محطة رصد {f_name}",
                        location_note_id=lid,
                        weather_json=json.dumps(weather, ensure_ascii=False),
                        water_json=json.dumps(water, ensure_ascii=False),
                        soil_json=json.dumps(soil, ensure_ascii=False),
                        custom_metrics_json=json.dumps(custom, ensure_ascii=False),
                        notes="",
                        created_at=ts,
                        updated_at=ts,
                    ))

                elif nt == "bio":
                    base_la = round(rng.uniform(25.0, 75.0), 1)
                    la_r2 = round(base_la + rng.uniform(-3.0, 4.0), 1)
                    moist_v = round(rng.uniform(9.5, 16.5), 1)
                    fl_v = rng.randint(18, 65)
                    ms = [
                        {"name": "مساحة مسطح الورقة", "value": base_la, "value_text": str(base_la), "unit": "cm2", "category": "vegetative", "note": "R1"},
                        {"name": "مساحة مسطح الورقة", "value": la_r2, "value_text": str(la_r2), "unit": "cm2", "category": "vegetative", "note": "R2"},
                        {"name": "نسبة الرطوبة", "value": moist_v, "value_text": str(moist_v), "unit": "%", "category": "quality", "note": ""},
                        {"name": "عدد الأزهار / م²", "value": fl_v, "value_text": str(fl_v), "unit": "count/m2", "category": "floral", "note": ""},
                    ]
                    s.add(BioProfile(
                        note_id=nid,
                        experiment_code=f"EXP-{2026}-{i + 1:04d}",
                        replicate=rng.choice(["R1-R2", "R1-R3", "Batch-A"]),
                        species=rng.choice(_SPECIES),
                        stage=rng.choice(_STAGES),
                        measured_at=ts.strftime("%Y-%m-%d"),
                        template_name="قالب تجارب علمية مخصص",
                        location_note_id=rng.choice(created_locations) if created_locations else None,
                        procedure_note_id=rng.choice(created_procedures) if created_procedures else None,
                        measurements_json=json.dumps(ms, ensure_ascii=False),
                        notes="",
                        created_at=ts,
                        updated_at=ts,
                    ))

                elif nt == "engineering":
                    shape_kind = rng.choice(["rect", "circle", "polygon"])
                    ppu = 40.0
                    depth = round(rng.uniform(0.5, 4.5), 2)
                    if shape_kind == "rect":
                        w_px, h_px = rng.randint(120, 320), rng.randint(80, 240)
                        sketch = {"shapes": [{"type": "rect", "points": [[40, 40], [40 + w_px, 40 + h_px]], "color": "#0A7456", "width": 2.4}]}
                        s3d = "prism"
                    elif shape_kind == "circle":
                        rad = rng.randint(40, 120)
                        sketch = {"shapes": [{"type": "circle", "points": [[160, 120], [160 + rad, 120]], "color": "#5B3BC4", "width": 2.4}]}
                        s3d = rng.choice(["cylinder", "cone"])
                    else:
                        sketch = {"shapes": [{"type": "polygon", "points": [[40, 40], [220, 40], [260, 160], [120, 200], [40, 140]], "color": "#B03E17", "width": 2.4}]}
                        s3d = "prism"
                    metrics = compute_engineering_metrics(sketch, ppu, depth, s3d)
                    s.add(EngineeringProfile(
                        note_id=nid,
                        scale_unit="m",
                        pixels_per_unit=ppu,
                        depth_or_height=depth,
                        shape_3d=s3d,
                        sketch_json=json.dumps(sketch, ensure_ascii=False),
                        perimeter=metrics["perimeter"],
                        area=metrics["area"],
                        volume=metrics["volume"],
                        notes=f"تصميم هندسي ضمن {f_name}",
                        created_at=ts,
                        updated_at=ts,
                    ))

    return svc.comprehensive_stats()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="مولّد بيانات تجريبية ضخمة (20 تصنيفًا، 180 منتدى، 5000 ملاحظة)")
    p.add_argument("--db", default="demo_5000.db", help="مسار ملف قاعدة البيانات SQLite (افتراضيًا: demo_5000.db)")
    p.add_argument("--reset", action="store_true", help="حذف ملف قاعدة البيانات قبل التوليد إن كان موجودًا")
    p.add_argument("--notes", type=int, default=5000, help="إجمالي عدد الملاحظات المراد توليدها (افتراضيًا: 5000)")
    p.add_argument("--lang", default="ar", choices=["ar", "en", "fr", "es", "de", "it"], help="لغة الواجهة الافتراضية")
    p.add_argument("--launch", action="store_true", help="فتح البرنامج تلقائيًا على قاعدة البيانات بعد التوليد")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = Path(args.db).expanduser().resolve()

    if args.reset and db_path.exists():
        db_path.unlink()
        for suffix in ("-wal", "-shm"):
            aux = Path(str(db_path) + suffix)
            if aux.exists():
                aux.unlink()
        print(f"[INFO] تم حذف قاعدة البيانات السابقة: {db_path}")

    t0 = time.perf_counter()
    db = DatabaseManager(db_path)
    try:
        stats = seed_large_dataset(db, total_notes=max(13, args.notes), lang=args.lang)
    finally:
        db.dispose()
    elapsed = time.perf_counter() - t0

    print("=" * 64)
    print(f"تم توليد البيانات بنجاح خلال {elapsed:.2f} ثانية في: {db_path}")
    print("-" * 64)
    for k, v in stats.items():
        print(f"  • {k:<15s}: {v}")
    print("=" * 64)
    print(f'للتشغيل: python main.py --db "{db_path}"')

    if args.launch:
        main_py = _HERE / "main.py"
        if main_py.exists():
            return subprocess.call([sys.executable, str(main_py), "--db", str(db_path), "--lang", args.lang])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
