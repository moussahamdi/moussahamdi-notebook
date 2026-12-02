"""
MOUSSAHAMDI Notebook 1.0.0 Gold — Cross-Platform SQLite + SQLAlchemy Layer (`core/database.py`)
Automatically chooses the OS-standard writable per-user data directory when installed/frozen:
  - Windows: `%APPDATA%\\MOUSSAHAMDI\\Notebook\\notebook.db`
  - macOS:   `~/Library/Application Support/MOUSSAHAMDI Notebook/notebook.db`
  - Linux:   `$XDG_DATA_HOME/moussahamdi-notebook/notebook.db` (default `~/.local/share/moussahamdi-notebook/notebook.db`)
Override anytime with environment variable `MOUSSAHAMDI_NOTEBOOK_DATA_DIR` or `--db <path>`.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Note(Base):
    """Direct sticky-note record — NO title column, body strictly 2..250 words."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[str] = mapped_column(String(250), default="")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class AppSetting(Base):
    """Key-value UI preference store (language, theme, color scheme, always-on-top)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(256), default="")


def get_user_data_dir() -> Path:
    """Returns the OS-standard writable per-user data directory across Windows, macOS & Linux."""
    env_override = os.environ.get("MOUSSAHAMDI_NOTEBOOK_DATA_DIR", "").strip()
    if env_override:
        p = Path(env_override).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p

    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        p = base / "MOUSSAHAMDI" / "Notebook"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "MOUSSAHAMDI Notebook"
    else:
        xdg = os.environ.get("XDG_DATA_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
        p = base / "moussahamdi-notebook"

    p.mkdir(parents=True, exist_ok=True)
    return p


def default_db_path() -> Path:
    """
    Uses the OS-standard per-user data folder when frozen/installed (safe under Program Files,
    /usr, /Applications), and falls back cleanly to local `data/` only if explicitly portable.
    """
    if getattr(sys, "frozen", False):
        # Portable mode if user creates `portable.flag` beside the executable
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.flag").exists():
            p = exe_dir / "data"
            p.mkdir(parents=True, exist_ok=True)
            return p / "notebook.db"
        return get_user_data_dir() / "notebook.db"
    return get_user_data_dir() / "notebook.db"


def get_asset_path(filename: str) -> Path:
    """Resolves bundled assets cleanly both in source mode and inside PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "notebook_app" / "assets" / filename  # type: ignore[attr-defined]
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent.parent / "assets" / filename


class DatabaseManager:
    """Isolated SQLite database engine with WAL mode & clean session context."""

    def __init__(self, db_path: Path | str | None = None):
        if db_path is None:
            path = default_db_path()
        else:
            path = Path(db_path).expanduser()
            path.parent.mkdir(parents=True, exist_ok=True)

        self.db_path = path
        self.db_url = f"sqlite:///{path.as_posix()}"
        self.engine = create_engine(
            self.db_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.close()

        Base.metadata.create_all(self.engine)
        self._Session = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._Session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    def dispose(self) -> None:
        self.engine.dispose()
