"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Cross-Platform SQLite + SQLAlchemy Layer (`core/database.py`)
Supports:
  - Hierarchical forum sections & categories (`forum_sections`) with `icon`, `accepts_notes`,
    and mandatory front nodes (`القسم العام` and child `الملاحظات العامة`).
  - Direct sticky notes (`notes`, NO title column, body strictly 2..250 words) with `icon` and `section_id`.
  - Image attachments (`note_images`, max 2 per note) stored inside `<data_dir>/images/` with semantic
    content metadata (`people`, `objects`, `actions`, `object_properties`) for smart image search.
  - Forum-style replies/comments (`note_comments`) with `icon` and `note_id`.
  - Key-value settings (`app_settings`).
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class ForumSection(Base):
    """Category (accepts_notes=False) / Main Section / Subsection (accepts_notes=True) with icon."""

    __tablename__ = "forum_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forum_sections.id", ondelete="CASCADE"), nullable=True)
    system_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str] = mapped_column(String(32), default="💬")
    accepts_notes: Mapped[bool] = mapped_column(Boolean, default=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class Note(Base):
    """Direct sticky-note record — NO title column, body strictly 2..250 words, with icon."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    section_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forum_sections.id", ondelete="SET NULL"), nullable=True)
    icon: Mapped[str] = mapped_column(String(32), default="📝")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[str] = mapped_column(String(250), default="")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class NoteImage(Base):
    """Image attachment stored inside the data directory (max 2 per note) with semantic descriptors."""

    __tablename__ = "note_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    caption: Mapped[str] = mapped_column(Text, default="")
    people: Mapped[str] = mapped_column(Text, default="")
    objects: Mapped[str] = mapped_column(Text, default="")
    actions: Mapped[str] = mapped_column(Text, default="")
    object_properties: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class NoteComment(Base):
    """Forum-style comment / reply attached to a sticky note, with icon."""

    __tablename__ = "note_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    icon: Mapped[str] = mapped_column(String(32), default="💬")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)


class AppSetting(Base):
    """Key-value UI preference store (language, theme, color scheme, always-on-top, page_size)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(256), default="")


def get_user_data_dir() -> Path:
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
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "portable.flag").exists():
            p = exe_dir / "data"
            p.mkdir(parents=True, exist_ok=True)
            return p / "notebook.db"
        return get_user_data_dir() / "notebook.db"
    return get_user_data_dir() / "notebook.db"


def get_images_dir_for_db(db_path: Path) -> Path:
    img_dir = db_path.resolve().parent / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    return img_dir


def get_covers_dir_for_db(db_path: Path) -> Path:
    cov_dir = db_path.resolve().parent / "covers"
    cov_dir.mkdir(parents=True, exist_ok=True)
    return cov_dir


def get_asset_path(filename: str) -> Path:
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
        self.images_dir = get_images_dir_for_db(path)
        self.covers_dir = get_covers_dir_for_db(path)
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
        self._migrate_schema()
        self._Session = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def _migrate_schema(self) -> None:
        """Safely upgrade existing pre-1.1.0 SQLite databases in-place without losing user notes."""
        migrations: dict[str, list[tuple[str, str]]] = {
            "forum_sections": [
                ("parent_id", "INTEGER REFERENCES forum_sections(id) ON DELETE CASCADE"),
                ("system_key", "VARCHAR(64)"),
                ("description", "TEXT DEFAULT ''"),
                ("icon", "VARCHAR(32) DEFAULT '💬'"),
                ("accepts_notes", "BOOLEAN DEFAULT 1"),
                ("is_mandatory", "BOOLEAN DEFAULT 0"),
                ("sort_order", "INTEGER DEFAULT 100"),
                ("created_at", "DATETIME"),
                ("updated_at", "DATETIME"),
            ],
            "notes": [
                ("section_id", "INTEGER REFERENCES forum_sections(id) ON DELETE SET NULL"),
                ("icon", "VARCHAR(32) DEFAULT '📝'"),
                ("tags", "VARCHAR(250) DEFAULT ''"),
                ("is_pinned", "BOOLEAN DEFAULT 0"),
                ("is_hidden", "BOOLEAN DEFAULT 0"),
                ("created_at", "DATETIME"),
                ("updated_at", "DATETIME"),
            ],
            "note_images": [
                ("caption", "TEXT DEFAULT ''"),
                ("people", "TEXT DEFAULT ''"),
                ("objects", "TEXT DEFAULT ''"),
                ("actions", "TEXT DEFAULT ''"),
                ("object_properties", "TEXT DEFAULT ''"),
                ("sort_order", "INTEGER DEFAULT 0"),
                ("created_at", "DATETIME"),
            ],
            "note_comments": [
                ("icon", "VARCHAR(32) DEFAULT '💬'"),
                ("created_at", "DATETIME"),
                ("updated_at", "DATETIME"),
            ],
        }

        with self.engine.begin() as conn:
            for table, cols in migrations.items():
                existing = {
                    row[1]
                    for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                }
                if not existing:
                    continue
                for col_name, col_def in cols:
                    if col_name not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))
                        if table == "forum_sections" and col_name == "system_key":
                            conn.execute(
                                text(
                                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_forum_sections_system_key "
                                    "ON forum_sections(system_key)"
                                )
                            )

            note_cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(notes)")).fetchall()
            }
            if "title" in note_cols:
                try:
                    for idx_row in conn.execute(text("PRAGMA index_list(notes)")).fetchall():
                        idx_name = idx_row[1]
                        idx_cols = [r[2] for r in conn.execute(text(f"PRAGMA index_info('{idx_name}')")).fetchall()]
                        if "title" in idx_cols:
                            conn.execute(text(f'DROP INDEX IF EXISTS "{idx_name}"'))
                    conn.execute(text("ALTER TABLE notes DROP COLUMN title"))
                except Exception:
                    pass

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