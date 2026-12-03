# هيكل مشروع MOUSSAHAMDI Notebook 1.1.0 Gold

```text
moussahamdi-notebook/
├── .gitattributes
├── .gitignore
├── CHANGELOG.md
├── LICENSE.txt
├── PROJECT_STRUCTURE_v1.1.0.md
├── pyproject.toml
├── README.md
├── requirements.txt
├── .github/
│   └── workflows/
│       └── release.yml
└── notebook_app/
    ├── __init__.py               # بيانات التطبيق ورقم الإصدار (1.1.0 Gold)
    ├── run.py                    # نقطة تشغيل التطبيق وخيارات سطر الأوامر (CLI)
    ├── assets/
    │   ├── generate_icons.py     # مولّد أيقونات PNG/ICO/SVG الهندسية
    │   └── icon.svg              # الأيقونة المتجهية الرسمية
    ├── core/
    │   ├── __init__.py
    │   ├── database.py           # نماذج SQLAlchemy + إدارة SQLite (WAL) + الترقية التلقائية _migrate_schema
    │   ├── i18n.py               # نظام الترجمة لـ 6 لغات (ar, en, fr, es, de, it)
    │   └── theme.py              # محرك الثيمات لـ 12 لوحة WCAG بدون حواف دائرية (0px)
    ├── services/
    │   ├── __init__.py
    │   └── note_service.py       # منطق الأقسام المتشعبة، الملاحظات، التعليقات، الصور، الأغلفة، التصدير، والبحث
    ├── ui/
    │   ├── __init__.py
    │   ├── about_dialog.py       # نافذة حول البرنامج
    │   ├── main_window.py        # النافذة الرئيسية (شريط فيسبوك الغامق + مقبض اليد + الغلاف + المسار + المنتدى + صفحة الملاحظة)
    │   ├── note_dialog.py        # محرر الملاحظات، الأقسام، التعليقات، ووصف الصور (5 كلمات + وسوم دلالية)
    │   ├── search_dialog.py      # محرك البحث النصي (الأحدث للأقدم) وبحث الصور (صورتان في الصف بنمط Google Images)
    │   └── title_bar.py          # شريط العنوان للنوافذ الحوارية الفرعية
    ├── packaging/
    │   ├── build_linux.sh        # سكربت بناء Linux (.AppImage, .deb, .rpm, .tar.gz)
    │   ├── build_macos.sh        # سكربت بناء macOS (.app, .dmg)
    │   ├── build_windows.ps1     # سكربت بناء Windows (Portable ZIP + Inno Setup EXE)
    │   ├── DOWNLOAD_PAGE_SNIPPET.html
    │   ├── install_linux.sh
    │   ├── moussahamdi-notebook.desktop
    │   ├── moussahamdi_notebook.spec
    │   ├── windows_installer.iss
    │   └── windows_version_info.txt
    ├── tests/
    │   ├── __init__.py
    │   └── test_notebook_app.py  # الاختبارات الشاملة لقاعدة البيانات والخدمات والواجهة
    └── website/
        └── index.html            # صفحة الموقع الرسمي
```
