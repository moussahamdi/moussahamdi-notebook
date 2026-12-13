# MOUSSAHAMDI Notebook 1.5.0 Gold

**تطبيق سطح مكتب مجاني ومستقل لتنظيم المعرفة والملاحظات بأسلوب المنتديات (Python + PySide6 + SQLAlchemy + SQLite)**  
**Official Website:** https://www.moussahamdi.com  
**Releases:** https://github.com/moussahamdi/moussahamdi-notebook/releases

---

## نظرة عامة | Overview

**MOUSSAHAMDI Notebook 1.5.0 Gold** هو تطبيق سطح مكتب متعدد المنصات (`Windows`, `Linux`, `macOS`) مبني بهيكلة **Clean Code & OOP** ويدعم **13 نوعًا متخصصًا من الملاحظات** و**6 لغات** (`العربية RTL`، الإنجليزية، الفرنسية، الإسبانية، الألمانية، الإيطالية) و**12 سمة لونية** متوافقة مع WCAG، مع محرك SQLite مفهرس (WAL + 31 فهرسًا) يتعامل بسلاسة مع مئات الآلاف وملايين الملاحظات دون بطء.

### أبرز المزايا
- **13 نوعًا من الملاحظات:** البسيطة، جهات الاتصال، المواقع والخرائط التفاعلية (نقاط/مسارات/مضلعات وحساب المساحة)، الروابط المرجعية، الاقتباسات والمراجع، الإجراءات والخطوات، المواعيد مع **تقويم بـ 6 طرق عرض**، العدادات، المنتجات وتاريخ الأسعار، المقارنات متعددة العملات، البيئة (طقس/مياه/تربة)، التجارب الحيوية والقوالب، والكروكي الهندسي 2D/3D.
- **تبويبات جانبية دائمة وأقسام قابلة للطي المتعدد:** شريط تبويبات جانبي بأسلوب المتصفح يُحفظ تلقائيًا ويُستعاد عند إعادة الفتح، وطيّ مستقل لأي قسم أو عدة أقسام مع حفظ الحالة.
- **الملاحظات الصوتية النقية ومشغّل الراديو المتسلسل:** تسجيل صوتي نقي بتقنية PCM المباشرة مع تنقية تلقائية من الشوشرة، ومشغّل راديو متسلسل من الأحدث إلى الأقدم مع قائمة تشغيل سريعة وشريط تقديم/ترجيع وإيقاف تلقائي عند الكتابة.
- **أدوات مدمجة:** لوحة الأوامر السريعة (`Ctrl+K`)، قوائم ومجلدات المفضلة المتداخلة، محرك العملات وأسعار الصرف (المرجع USD)، محول الوحدات الشامل، محرك البحث النصي وبحث الصور الفوري، والتصدير المتدفق (`JSON`/`CSV`).
- **أداء فائق للبيانات الضخمة:** 31 فهرسًا + وضع WAL + ترقيم وتصفية وعدّ داخل SQL (< 0.6 ثانية على 200K–1M ملاحظة). راجع [CHANGES_PERFORMANCE_RTL.md](CHANGES_PERFORMANCE_RTL.md).
- **دعم كامل للعربية وRTL:** اتجاه تطبيق شامل، عكس الأسهم والتقويم، عزل الأرقام والعملات والوحدات داخل النص العربي.

---

## لقطات من البرنامج | Screenshots

### شاشة الترحيب | Splash Screen
<p align="center">
  <img src="docs/screenshots/01_splash_screen.jpg" alt="MOUSSAHAMDI Notebook 1.5.0 Gold — Splash Screen" width="760" />
</p>

### الواجهة الرئيسية وطيّ الأقسام المتعدد والتبويبات الجانبية | Home, Collapsible Sections & Persistent Tabs
<p align="center">
  <img src="docs/screenshots/02_home_collapsible_sections.png" alt="Home view with collapsible sections, vertical tabs, and bottom breadcrumb" width="900" />
</p>

### شريط العنوان وقائمة المفضلة والتبويبات المفتوحة | Branded Title Bar, Favorites & Vertical Tabs
<p align="center">
  <img src="docs/screenshots/03_titlebar_favorites_tabs.png" alt="Branded emerald & gold title bar with favorites dropdown and open tabs" width="620" />
</p>

### محرك البحث السريع (عرض فوري ضمن 200,000+ ملاحظة) | Instant Search Engine (200K+ Notes)
<p align="center">
  <img src="docs/screenshots/04_search_engine_200k.png" alt="Fast SQL text and image search across 200,000 notes" width="760" />
</p>

### التقويم والمواعيد (6 طرق عرض: شهر، أسبوعين، يوم، أسبوع، سنة، ساعات) | 6-View Calendar
| العرض الشهري (Month View) | عرض الأسبوعين (Two-Week View) |
| :---: | :---: |
| <img src="docs/screenshots/05_calendar_month_view.png" alt="Calendar Month View" width="440" /> | <img src="docs/screenshots/06_calendar_twoweek_view.png" alt="Calendar Two-Week View" width="440" /> |

<p align="center">
  <img src="docs/screenshots/07_calendar_day_view.png" alt="Calendar Day View" width="760" />
</p>

---

## التحميل الرسمي | Official Downloads

تُبنى الحزم الجاهزة تلقائيًا لجميع الأنظمة عبر GitHub Actions عند نشر كل إصدار:
- **Windows (x64):** معالج التثبيت (`.exe`) والنسخة المحمولة (`.zip`)
- **Linux:** حزمة `.AppImage` الشاملة، `.deb` (Ubuntu/Debian/Mint)، `.rpm` (Fedora/openSUSE)، و`.tar.gz` المحمولة
- **macOS:** حزم `.dmg` لمعالجات Apple Silicon (`arm64`) وIntel (`x86_64`)
- **التحقق الأمني:** ملف `SHA256SUMS.txt` مرفق مع كل إصدار في [صفحة الإصدارات](https://github.com/moussahamdi/moussahamdi-notebook/releases).

---

## الهيكلية المعمارية (Clean Code & OOP)
```text
moussahamdi-notebook/
├── main.py                              # نقطة الدخول المختصرة (CLI Entry Point)
├── pyproject.toml                       # تعريف الحزمة (v1.5.0)
├── requirements.txt                     # المتطلبات الأساسية
├── LICENSE.txt                          # رخصة الإصدار المجاني الذهبي
├── CHANGELOG.md                         # سجل التغييرات الكامل
├── CHANGES_PERFORMANCE_RTL.md           # تفاصيل تحسينات الأداء وRTL
├── .github/workflows/release.yml        # خط البناء والنشر الآلي لـ Windows/Linux/macOS
├── notebook_app/
│   ├── __init__.py                      # ثوابت الإصدار والهوية
│   ├── run.py                           # تهيئة التطبيق ودورة حياة الجلسة (Session)
│   ├── assets/                          # أيقونات التطبيق (icon.png, icon.ico, icon.svg)
│   ├── core/                            # البنية التحتية الأساسية
│   │   ├── config.py                    # مسارات البيانات والأصول
│   │   ├── database.py                  # مدير قاعدة البيانات والفهارس الـ 31 والهجرات
│   │   ├── i18n.py                      # محرك الترجمة للغات الست
│   │   └── theme.py                     # نظام التصميم (12 سمة لونية + QSS)
│   ├── models/                          # طبقة نماذج البيانات (ORM Models)
│   │   ├── base.py                      # DeclarativeBase + UTC helper
│   │   ├── core_models.py               # الأقسام، الملاحظات، التعليقات، الصور
│   │   ├── compound_models.py           # جهات الاتصال، المواقع، الروابط، الاقتباسات، الخطوات، المواعيد
│   │   └── specialized_models.py        # العملات، العدادات، المنتجات، المقارنات، البيئة، الحيوية، الهندسة
│   ├── services/                        # طبقة منطق الأعمال (SRP Services)
│   │   ├── audio_service.py             # تسجيل PCM النقي، تنقية الصوت، ومشغّل الراديو المتسلسل
│   │   ├── currency_service.py          # محرك أسعار الصرف والعملة المرجعية (USD افتراضيًا)
│   │   ├── unit_service.py              # محرك تحويل الوحدات (الزمن، الكتلة، الحجم، المساحة، الطول، الحرارة)
│   │   ├── weather_service.py           # جلب الطقس (Open-Meteo) وتقييم جودة مياه الري
│   │   ├── validators.py                # قواعد التحقق وحسابات المساحة والحجم والإحصاءات
│   │   └── note_service.py              # الخدمة الرئيسية المنسّقة للعمليات والبحث والتصدير
│   ├── ui/                              # طبقة الواجهة الرسومية
│   │   ├── components/                  # مكونات قابلة لإعادة الاستخدام (شريط العنوان، لوحة الرسم، شاشة الترحيب)
│   │   ├── dialogs/                     # النوافذ الحوارية (المحرر، التقويم، البحث، الخرائط، العملات، الوحدات، الإحصائيات، لوحة الأوامر)
│   │   └── views/                       # النافذة الرئيسية وعرض المنتديات والملاحظات
│   ├── packaging/                       # ملفات التغليف وبناء المثبتات (PyInstaller, Inno Setup, DEB/RPM/AppImage, DMG)
│   ├── website/                         # صفحة الهبوط المبسطة
│   └── scripts/                         # سكربتات التوليد واختبار الحمل
│       ├── seed_demo_5000.py            # توليد 20 تصنيفًا، 180 منتدى، 5000 ملاحظة
│       ├── seed_stress_200k.py          # توليد 200 ألف ملاحظة لاختبار الإجهاد
│       └── benchmark_10m.py             # اختبار حمل 10 مليون ملاحظة وقياس أداء SQL
├── docs/
│   └── screenshots/                     # لقطات شاشة الإصدار 1.5.0 Gold
└── tests/
    ├── test_notebook_app.py             # الاختبارات الآلية الشاملة (12 مجموعة اختبار)
    └── test_performance_and_rtl.py      # اختبارات الأداء والفهارس وRTL (14 اختبارًا)
```

---

## التشغيل والاختبار | Running & Testing

```bash
pip install -r requirements.txt

# تشغيل عادي
python main.py

# تشغيل ببيانات تجريبية مؤقتة لكل الأنواع الـ 13 (لا تمس بياناتك الحقيقية)
python main.py --demo

# خيارات اللغة والسمة ومسار قاعدة البيانات
python main.py --lang ar --theme dark --scheme emerald --db "/path/to/notebook.db"

# توليد قاعدة بيانات ضخمة (20 تصنيفًا، 180 منتدى، 5000 ملاحظة) وفتحها
python -m notebook_app.scripts.seed_demo_5000 --reset --launch

# تشغيل الاختبارات الآلية
python tests/test_notebook_app.py
# أو عبر pytest لتشغيل كامل المجموعتين
pytest -q
```

### اختبار الحمل على البيانات الضخمة
```bash
python notebook_app/scripts/benchmark_10m.py --notes 1000000 --reset
```

---

## البناء والتغليف المحلي | Building Installers Locally

### Windows (`.exe` Setup + Portable `.zip`)
```powershell
pip install -r requirements.txt pyinstaller
.\notebook_app\packaging\build_windows.ps1
```

### Linux (`.AppImage`, `.deb`, `.rpm`, `.tar.gz`)
```bash
pip install -r requirements.txt pyinstaller
chmod +x notebook_app/packaging/build_linux.sh notebook_app/packaging/install_linux.sh
./notebook_app/packaging/build_linux.sh
```

### macOS (`.app` + `.dmg`)
```bash
pip install -r requirements.txt pyinstaller
chmod +x notebook_app/packaging/build_macos.sh
./notebook_app/packaging/build_macos.sh
```

---

## التوثيق والترخيص
- سجل التغييرات الكامل: [CHANGELOG.md](CHANGELOG.md)
- تفاصيل إصلاحات الأداء والـ RTL: [CHANGES_PERFORMANCE_RTL.md](CHANGES_PERFORMANCE_RTL.md)
- الترخيص: [LICENSE.txt](LICENSE.txt)
