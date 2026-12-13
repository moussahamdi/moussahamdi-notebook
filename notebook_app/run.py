"""Application bootstrap, CLI parser, demo seeder, and Qt session lifecycle."""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QThreadPool, QTimer
from PySide6.QtWidgets import QApplication

from notebook_app import __app_name__, __domain__, __full_title__, __organization__, __version__
from notebook_app.core.database import DatabaseManager
from notebook_app.core.i18n import I18n
from notebook_app.core.theme import configure_linux_emoji_fontconfig, normalize_scheme
from notebook_app.services.audio_service import configure_qt_multimedia_logging
from notebook_app.services.note_service import NoteService
from notebook_app.ui.components.splash_screen import DEFAULT_FADE_MS, DEFAULT_MIN_VISIBLE_MS, NotebookSplashScreen
from notebook_app.ui.components.title_bar import load_app_icon

# Flat bundle: every module lives in this folder, so no sys.path manipulation is needed.



if TYPE_CHECKING:  # the heavy UI module is imported lazily, behind the splash screen
    from notebook_app.ui.views.main_window import NotebookMessengerWindow


@dataclass
class Session:
    """Everything created during start-up; `reveal()` shows the window (through the splash if any)."""

    db: DatabaseManager
    service: NoteService
    window: "NotebookMessengerWindow"
    splash: NotebookSplashScreen | None = None
    demo_dir: Path | None = None

    def reveal(self, min_visible_ms: int = DEFAULT_MIN_VISIBLE_MS, fade_ms: int = DEFAULT_FADE_MS) -> None:
        if self.splash is not None:
            self.splash.finish(self.window, min_visible_ms=min_visible_ms, fade_ms=fade_ms)
        else:
            self.window.show()


def _configure_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"com.moussahamdi.notebook.{__version__}")
        except Exception:
            pass


def _has_linux_desktop_entry(desktop_id: str) -> bool:
    """True when `<desktop_id>.desktop` is installed in standard XDG application directories."""
    if not sys.platform.startswith("linux"):
        return False
    xdg_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    xdg_dirs = [Path(d) for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    filename = f"{desktop_id}.desktop"
    for base in (xdg_home, *xdg_dirs):
        try:
            if (base / "applications" / filename).is_file():
                return True
        except OSError:
            continue
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=f"{__full_title__} — www.moussahamdi.com")
    parser.add_argument("--db", default=None, help="Optional custom SQLite path")
    parser.add_argument("--lang", default=None, choices=["ar", "en", "fr", "es", "de", "it"])
    parser.add_argument("--theme", default=None, choices=["light", "dark"])
    parser.add_argument("--scheme", default=None, choices=["emerald", "forest", "ocean", "harvest", "terracotta", "royal"])
    parser.add_argument("--no-seed", action="store_true", help="Do not seed starter notes on an empty database")
    parser.add_argument("--no-splash", action="store_true", help="Skip the start-up splash screen")
    parser.add_argument("--demo", action="store_true",
                        help="Use a temporary database filled with sample data of every note type (real data untouched)")
    parser.add_argument("--smoke-test", action="store_true",
                        help="Start, show the window, then exit automatically (quick run check / CI)")
    return parser


def splash_enabled(args: argparse.Namespace) -> bool:
    env = os.environ.get("NOTEBOOK_NO_SPLASH", "").strip().lower()
    return not args.no_splash and env not in ("1", "true", "yes", "on")


def bootstrap(args: argparse.Namespace) -> Session:
    """Open the database, show the splash, build the main window (not yet visible)."""
    demo_dir: Path | None = None
    if getattr(args, "demo", False) and not args.db:
        demo_dir = Path(tempfile.mkdtemp(prefix="nb_demo_"))
        args.db = str(demo_dir / "demo.db")
    db = DatabaseManager(args.db)
    svc = NoteService(db)

    lang = args.lang or svc.get_setting("lang", "ar")
    theme = "dark" if (args.theme or svc.get_setting("theme", "light")) == "dark" else "light"
    scheme = normalize_scheme(args.scheme or svc.get_setting("scheme", "emerald"))

    from notebook_app.ui.components.widgets import apply_app_layout_direction

    apply_app_layout_direction(I18n(lang).is_rtl)  # whole-app direction (text paragraphs, popups, tooltips)

    splash: NotebookSplashScreen | None = None
    if splash_enabled(args):
        splash = NotebookSplashScreen(I18n(lang), theme=theme, scheme=scheme, cover_config=svc.get_cover_config())
        splash.present()
        splash.set_progress(14, "splash_step_db")

    if not args.no_seed:
        if splash is not None:
            splash.set_progress(34, "splash_step_data")
        svc.seed_if_empty()
    if getattr(args, "demo", False):
        seed_demo_data(svc)

    if splash is not None:
        splash.set_progress(52, "splash_step_ui")
    from notebook_app.ui.views.main_window import NotebookMessengerWindow  # heavy import, behind the splash

    if splash is not None:
        splash.set_progress(72)
    win = NotebookMessengerWindow(svc, lang=args.lang, theme=args.theme, scheme=args.scheme)
    if splash is not None:
        splash.set_progress(94)
    return Session(db=db, service=svc, window=win, splash=splash, demo_dir=demo_dir)


def seed_demo_data(svc: NoteService) -> None:
    """Flat-bundle helper: one sample of every note type + a spread of appointments around today."""
    accepting = svc.list_note_accepting_sections()
    if not accepting:
        return
    sec = accepting[0]["id"]
    today = datetime.now(timezone.utc).date()

    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    svc.create_note(
        "بطاقة اتصال المهندس أحمد محمود", section_id=sec, note_type="contact", tags="اتصال، موردين",
        contact_data={"full_name": "أحمد محمود", "email": "ahmed@example.com", "home_address": "المعادي، القاهرة",
                      "phones": [{"label": "Mobile", "phone_number": "+201000000001"}], "websites": []},
    )
    svc.create_note(
        "مساحة قطعة أرض تجريبية بالمعادي", section_id=sec, note_type="location",
        location_data={"geometry_type": "polygon", "points": [
            {"latitude": 29.960, "longitude": 31.256, "label": "A"},
            {"latitude": 29.961, "longitude": 31.258, "label": "B"},
            {"latitude": 29.9595, "longitude": 31.259, "label": "C"}]},
    )
    svc.create_note(
        "الموقع الرسمي لمفكرة موسى حمدي", section_id=sec, note_type="bookmark",
        bookmark_data={"url": "www.moussahamdi.com", "site_name": "MOUSSAHAMDI"},
    )
    svc.create_note(
        "اقتباس حول تنظيم المعرفة الشخصية والإبداع", section_id=sec, note_type="citation",
        citation_data={"quote_text": "المعرفة المنظمة هي أساس الإبداع المستمر.", "source_kind": "printed",
                       "reference_name": "مقدمة في إدارة المعرفة", "author": "د. علي حسن", "publication_year": "2025",
                       "custom_details": [{"field_name": "الناشر", "field_value": "دار الفكر"}]},
    )
    svc.create_note(
        "برنامج تسميد أسبوعي للأشجار في مزرعة الواحات", section_id=sec, note_type="procedure", tags="تسميد، أشجار",
        procedure_data={"domain": "fertilization",
                        "ingredients": [{"name": "NPK", "quantity": 300, "unit": "g", "split_parts": 3}],
                        "steps": [{"instruction": "تجهيز المحلول", "duration_value": 30, "duration_unit": "minutes"},
                                  {"instruction": "الري الأول", "duration_value": 2, "duration_unit": "hours"}]},
    )
    appointments = [
        ("اجتماع مناقشة خطة التطوير السنوية", 0, "09:00", "10:30", False),
        ("زيارة حقل الأشجار وفحص الري بالتنقيط", 0, "14:00", "16:00", False),
        ("مؤتمر المزارعين", 1, "00:00", "23:59", True),
        ("مراجعة تقرير التسميد", 2, "11:00", "12:00", False),
        ("Team sync", 3, "08:30", "09:00", False),
        ("اجتماع الموردين", 9, "13:00", "14:00", False),
    ]
    svc.create_note("عداد كهرباء المزرعة الرئيسي", section_id=sec, note_type="meter", tags="عداد، كهرباء", meter_data={"meter_type": "electricity", "meter_number": "EL-90421", "unit": "kWh", "unit_price": 1.85, "currency": "EGP", "readings": [{"reading_date": day(-30), "value": 12400, "note": "الشهر الماضي"}, {"reading_date": day(0), "value": 12860, "note": "اليوم"}]})
    svc.create_note("مضخة ري غاطسة 5 حصان — أسعار ومواصفات", section_id=sec, note_type="product", tags="معدات، أسعار", product_data={"category": "مضخات ري", "brand": "Pedrollo", "currency": "EGP", "prices": [{"store_name": "وكيل القاهرة", "price": 24500, "currency": "EGP", "price_date": day(-15)}, {"store_name": "مورد دولي", "price": 470, "currency": "USD", "price_date": day(0)}], "specs": [{"spec_name": "القدرة", "spec_value": "5", "unit": "HP"}, {"spec_name": "الضمان", "spec_value": "24", "unit": "شهر"}]})
    svc.create_note("مقارنة مضخات الري الشمسية", section_id=sec, note_type="comparison", tags="مقارنة", comparison_data={"display_currency": "USD", "items": [{"name": "مضخة A (إيطالي)", "price": 480, "currency": "USD", "rating": 4.7, "is_recommended": True}, {"name": "مضخة B (محلي)", "price": 21500, "currency": "EGP", "rating": 4.1, "is_recommended": False}], "rows": [{"criterion": "الكفاءة", "values": ["92%", "84%"]}, {"criterion": "الضمان", "values": ["سنتان", "سنة"]}]})
    svc.create_note("تحليل مياه البئر وتربة القطاع الشمالي", section_id=sec, note_type="environment", tags="بيئة، مياه، تربة", environment_data={"env_kind": "combined", "measured_at": day(0), "station_or_lab": "معمل الواحات", "weather": {"temp_max": "26", "temp_min": "12", "humidity_pct": "42", "wind_kmh": "14", "rain_mm": "0"}, "water": {"source": "بئر عميق 180م", "ph": "7.3", "ec": "0.68", "tds": "435", "sar": "2.1"}, "soil": {"texture": "رملية طميية", "ph": "7.6", "ec": "1.1", "om_pct": "1.4", "npk": "45-18-160"}, "custom_metrics": [{"name": "الحديد Fe", "value": "0.12", "unit": "ppm", "ref_limit": "< 0.3"}]})
    svc.create_note("تجربة نمو وجودة أشجار المورينجا", section_id=sec, note_type="bio", tags="تجارب، حيوية", bio_data={"experiment_code": "EXP-2026-M1", "replicate": "R1-R2", "species": "Moringa oleifera", "stage": "إزهار", "measurements": [{"name": "مساحة مسطح الورقة", "value": 42.5, "unit": "cm2", "category": "vegetative", "note": "R1"}, {"name": "مساحة مسطح الورقة", "value": 45.0, "unit": "cm2", "category": "vegetative", "note": "R2"}, {"name": "نسبة الرطوبة", "value": 11.8, "unit": "%", "category": "quality", "note": ""}, {"name": "عدد الأزهار / م²", "value": 34, "unit": "count/m2", "category": "floral", "note": ""}]})
    svc.create_note("كروكي خزان مياه خرساني 6×4×2.5 م", section_id=sec, note_type="engineering", tags="هندسة، خزان", engineering_data={"scale_unit": "m", "pixels_per_unit": 40.0, "depth_or_height": 2.5, "shape_3d": "prism", "sketch": {"shapes": [{"type": "rect", "points": [[40, 40], [280, 200]], "color": "#0A7456", "width": 2.4}]}})
    for title, offset, start, end, all_day in appointments:
        svc.create_note(
            body=title, section_id=sec, note_type="appointment",
            appointment_data={"start_at": f"{day(offset)}T{start}:00+00:00", "end_at": f"{day(offset)}T{end}:00+00:00",
                              "is_all_day": all_day, "location_text": "—", "status": "scheduled"},
        )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    _configure_windows_app_id()
    configure_linux_emoji_fontconfig()
    configure_qt_multimedia_logging()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__full_title__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__organization__)
    app.setOrganizationDomain(__domain__)
    if _has_linux_desktop_entry("moussahamdi-notebook"):
        app.setDesktopFileName("moussahamdi-notebook")

    app_icon = load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    session = bootstrap(args)
    if not app_icon.isNull():
        session.window.setWindowIcon(app_icon)

    def _on_main_window_closed() -> None:
        if session.splash is not None and not session.splash.is_closed:
            session.splash._finalize()
        app.quit()

    session.window.closed.connect(_on_main_window_closed)
    session.reveal()
    if args.smoke_test:
        QTimer.singleShot(3600, session.window.close)  # splash (1.5s) + a short look at the window
    rc = app.exec()
    if session.window.isVisible():
        session.window.close()
    QThreadPool.globalInstance().clear()
    QThreadPool.globalInstance().waitForDone(3000)
    if session.splash is not None and not session.splash.is_closed:
        session.splash._finalize()
    session.window.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    session.db.dispose()
    if session.demo_dir is not None:
        shutil.rmtree(session.demo_dir, ignore_errors=True)
    if args.smoke_test and rc == 0:
        print("SMOKE_TEST_OK")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
