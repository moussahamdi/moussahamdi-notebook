"""
MOUSSAHAMDI Notebook 1.0.0 Gold — Application Entry Point (`notebook_app/run.py`)
Official Website: https://www.moussahamdi.com (Free Gold Edition)

Run from source:
    python -m notebook_app.run
or:
    python notebook_app/run.py --lang ar --theme light --scheme emerald
"""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

# Support launching directly via `python notebook_app/run.py`
if not getattr(sys, "frozen", False):
    _ROOT = Path(__file__).resolve().parent.parent
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from notebook_app import (
    __app_name__,
    __domain__,
    __full_title__,
    __organization__,
    __version__,
)
from notebook_app.core.database import DatabaseManager, get_asset_path
from notebook_app.services.note_service import NoteService
from notebook_app.ui.main_window import NotebookMessengerWindow


def _configure_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.moussahamdi.notebook.1.0.0")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{__full_title__} — www.moussahamdi.com")
    parser.add_argument("--db", default=None, help="Optional custom SQLite path")
    parser.add_argument("--lang", default=None, choices=["ar", "en", "fr", "es", "de", "it"])
    parser.add_argument("--theme", default=None, choices=["light", "dark"])
    parser.add_argument("--scheme", default=None, choices=["emerald", "forest", "ocean", "harvest", "terracotta", "royal"])
    parser.add_argument("--no-seed", action="store_true", help="Do not seed starter notes on an empty database")
    args = parser.parse_args(argv)

    _configure_windows_app_id()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__full_title__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__organization__)
    app.setOrganizationDomain(__domain__)

    icon_path = get_asset_path("icon.ico" if sys.platform == "win32" else "icon.png")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    db = DatabaseManager(args.db)
    svc = NoteService(db)
    if not args.no_seed:
        svc.seed_if_empty()

    win = NotebookMessengerWindow(svc, lang=args.lang, theme=args.theme, scheme=args.scheme)
    win.show()
    rc = app.exec()
    db.dispose()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
