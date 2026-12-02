# MOUSSAHAMDI Notebook 1.0.0 Gold (الإصدار المجاني)

**الموقع الرسمي:** [www.moussahamdi.com](https://www.moussahamdi.com)  
**الترخيص:** مجاني بالكامل (Freeware — Free Gold Edition)

برنامج ملاحظات لاصقة ذكي ومستقل، مصمم بنافذة رئيسية **بحجم نافذة الماسنجر القديم (`360 × 620 px`)** ليكون رفيقًا عمليًا خفيفًا بجانب أعمالك اليومية على **ويندوز ولينكس بأنواعه وماك**.

## المزايا الأساسية
- **حجم نافذة الماسنجر القديم**: نافذة عمودية رشيقة (`360 × 620 px`) مع شريط عنوان ملوّن وزر **تثبيت في المقدمة (`📌 Always on Top`)** وتصغير وتكبير وتغيير حجم سلس.
- **ملاحظات لاصقة (`Sticky Notes`) بدون عنوان**: نص مباشر فقط (**من 2 إلى 250 كلمة**) مع عدّاد كلمات لحظي، التفاف نص كامل، ومنع تام لأي شريط تمرير أفقي.
- **وسوم ذكية وملحوظات عامة**: ترك الوسوم فارغًا يصنّف الملاحظة تلقائيًا كـ **[ملحوظة عامة]**.
- **تثبيت وإخفاء خاص**: الملاحظات المثبّتة (`📌`) في الأعلى دائمًا، والملاحظات المخفية (`👁️`) لا تظهر إلا عند الضغط على زر `👁️ المخفي`.
- **12 لوحة ألوان عالية التباين (WCAG) بزاوية `0px`**: 6 مخططات ألوان × وضع نهاري وليلي.
- **6 لغات مع انعكاس `RTL/LTR`**: العربية، الإنجليزية، الفرنسية، الإسبانية، الألمانية، والإيطالية.
- **حفظ محلي آمن في مسار النظام القياسي**:
  - **Windows**: `%APPDATA%\MOUSSAHAMDI\Notebook\notebook.db`
  - **Linux**: `~/.local/share/moussahamdi-notebook/notebook.db`
  - **macOS**: `~/Library/Application Support/MOUSSAHAMDI Notebook/notebook.db`

## بناء ملفات التثبيت لجميع الأنظمة
| النظام | الأمر / السكربت | المخرجات |
| :--- | :--- | :--- |
| **Windows (x64)** | `.\notebook_app\packaging\build_windows.ps1` | `Setup-Windows-x64.exe` (مع Inno Setup) + `Windows-x64-Portable.zip` (يتضمن مثبت سريع `Install-MOUSSAHAMDI-Notebook.bat`) |
| **Linux (جميع التوزيعات)** | `./notebook_app/packaging/build_linux.sh` | `.AppImage` (لكل التوزيعات) + `.deb` (Ubuntu/Debian/Mint) + `.rpm` (Fedora/openSUSE) + `.tar.gz` |
| **macOS (Apple Silicon & Intel)** | `./notebook_app/packaging/build_macos.sh` | `MOUSSAHAMDI Notebook.app` + ملف التثبيت `.dmg` |
| **البناء التلقائي للأنظمة الثلاثة معًا** | رفع المشروع إلى GitHub وإطلاق Tag `v1.0.0-gold` | ملف `.github/workflows/release.yml` يبني ويرفع جميع مثبتات Windows + Linux + macOS تلقائيًا مع `SHA256SUMS.txt` |

## التثبيت عبر Python (`pip`) على أي نظام
```bash
pip install ./notebook_app
moussahamdi-notebook
```

## كود صندوق التحميل لمدونتك (`www.moussahamdi.com`)
يمكنك نسخ كود HTML الجاهز من `packaging/DOWNLOAD_PAGE_SNIPPET.html` ولصقه مباشرة في صفحة التحميل بمدونتك واستبدال روابط الملفات.
