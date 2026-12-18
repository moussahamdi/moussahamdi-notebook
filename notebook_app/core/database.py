"""SQLite / SQLAlchemy engine, directory layout, schema migrations, and session manager."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from notebook_app.core.config import get_asset_path, get_data_dir
from notebook_app.models import (  # noqa: F401 — ensure all tables are registered on Base.metadata
    AppointmentProfile,
    AppSetting,
    AudioAttachment,
    AudioMarker,
    Base,
    BioProfile,
    BioTemplate,
    BookmarkProfile,
    CitationCustomDetail,
    CitationProfile,
    ComparisonItem,
    ComparisonProfile,
    ComparisonRow,
    CompoundNoteLink,
    ContactPhone,
    ContactProfile,
    ContactWebsite,
    CurrencyRate,
    EngineeringProfile,
    EnvironmentProfile,
    FavoriteList,
    FavoriteListItem,
    ForumSection,
    LocationPoint,
    LocationProfile,
    MeterProfile,
    MeterReading,
    Note,
    NoteComment,
    NoteImage,
    ProcedureIngredient,
    ProcedureProfile,
    ProcedureStep,
    ProductPrice,
    ProductProfile,
    ProductSpec,
    ReelDailyLike,
    ReelDailyView,
    VideoReel,
)


# Indexes for every hot lookup path (section page, counters, cascades, joins).
# Without them SQLite does a full table scan for each query — fatal with millions of notes.
# `CREATE INDEX IF NOT EXISTS` makes this idempotent, so existing databases are upgraded in place.
_INDEX_DDL: tuple[tuple[str, str], ...] = (
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_section_order ON notes (section_id, is_pinned, updated_at, id)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_order ON notes (is_pinned, updated_at, id)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_type_order ON notes (note_type, is_pinned, updated_at, id)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_section_type ON notes (section_id, note_type)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_section_recent ON notes (section_id, updated_at, id)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_recent ON notes (updated_at, id)"),
    ("notes", "CREATE INDEX IF NOT EXISTS ix_notes_tags ON notes (tags)"),
    ("forum_sections", "CREATE INDEX IF NOT EXISTS ix_sections_parent ON forum_sections (parent_id, sort_order, id)"),
    ("note_comments", "CREATE INDEX IF NOT EXISTS ix_comments_note ON note_comments (note_id, created_at, id)"),
    ("note_images", "CREATE INDEX IF NOT EXISTS ix_images_note ON note_images (note_id, sort_order, id)"),
    ("compound_note_links", "CREATE INDEX IF NOT EXISTS ix_links_source ON compound_note_links (source_note_id)"),
    ("compound_note_links", "CREATE INDEX IF NOT EXISTS ix_links_target ON compound_note_links (target_note_id)"),
    ("contact_phones", "CREATE INDEX IF NOT EXISTS ix_contact_phones_contact ON contact_phones (contact_id)"),
    ("contact_websites", "CREATE INDEX IF NOT EXISTS ix_contact_sites_contact ON contact_websites (contact_id)"),
    ("location_profiles", "CREATE INDEX IF NOT EXISTS ix_location_contact ON location_profiles (contact_note_id)"),
    ("location_points", "CREATE INDEX IF NOT EXISTS ix_location_points_loc ON location_points (location_id)"),
    ("citation_custom_details", "CREATE INDEX IF NOT EXISTS ix_citation_details_cit ON citation_custom_details (citation_id)"),
    ("procedure_ingredients", "CREATE INDEX IF NOT EXISTS ix_proc_ingredients_proc ON procedure_ingredients (procedure_id)"),
    ("procedure_steps", "CREATE INDEX IF NOT EXISTS ix_proc_steps_proc ON procedure_steps (procedure_id)"),
    ("appointment_profiles", "CREATE INDEX IF NOT EXISTS ix_appt_range ON appointment_profiles (start_at, end_at)"),
    ("appointment_profiles", "CREATE INDEX IF NOT EXISTS ix_appt_linked ON appointment_profiles (linked_note_id)"),
    ("meter_readings", "CREATE INDEX IF NOT EXISTS ix_meter_readings_meter ON meter_readings (meter_id)"),
    ("product_prices", "CREATE INDEX IF NOT EXISTS ix_product_prices_prod ON product_prices (product_id)"),
    ("product_specs", "CREATE INDEX IF NOT EXISTS ix_product_specs_prod ON product_specs (product_id)"),
    ("comparison_items", "CREATE INDEX IF NOT EXISTS ix_cmp_items_cmp ON comparison_items (comparison_id)"),
    ("comparison_items", "CREATE INDEX IF NOT EXISTS ix_cmp_items_product ON comparison_items (product_note_id)"),
    ("comparison_rows", "CREATE INDEX IF NOT EXISTS ix_cmp_rows_cmp ON comparison_rows (comparison_id)"),
    ("environment_profiles", "CREATE INDEX IF NOT EXISTS ix_env_location ON environment_profiles (location_note_id)"),
    ("bio_profiles", "CREATE INDEX IF NOT EXISTS ix_bio_location ON bio_profiles (location_note_id)"),
    ("bio_profiles", "CREATE INDEX IF NOT EXISTS ix_bio_env ON bio_profiles (env_note_id)"),
    ("bio_profiles", "CREATE INDEX IF NOT EXISTS ix_bio_procedure ON bio_profiles (procedure_note_id)"),
    ("favorite_lists", "CREATE INDEX IF NOT EXISTS ix_fav_lists_parent ON favorite_lists (parent_id, sort_order, id)"),
    ("favorite_list_items", "CREATE UNIQUE INDEX IF NOT EXISTS uq_fav_list_note ON favorite_list_items (list_id, note_id)"),
    ("favorite_list_items", "CREATE INDEX IF NOT EXISTS ix_fav_items_list ON favorite_list_items (list_id, sort_order, id)"),
    ("favorite_list_items", "CREATE INDEX IF NOT EXISTS ix_fav_items_note ON favorite_list_items (note_id)"),
    ("audio_attachments", "CREATE INDEX IF NOT EXISTS ix_audio_note ON audio_attachments (note_id, created_at DESC, id DESC)"),
    ("audio_attachments", "CREATE INDEX IF NOT EXISTS ix_audio_comment ON audio_attachments (comment_id, created_at DESC, id DESC)"),
    ("audio_attachments", "CREATE INDEX IF NOT EXISTS ix_audio_created ON audio_attachments (created_at DESC, id DESC)"),
    ("video_reels", "CREATE INDEX IF NOT EXISTS ix_reels_created ON video_reels (created_at DESC, id DESC)"),
    ("reel_daily_likes", "CREATE INDEX IF NOT EXISTS ix_reel_likes_reel_date ON reel_daily_likes (reel_id, like_date)"),
    ("reel_daily_views", "CREATE INDEX IF NOT EXISTS ix_reel_views_reel_date ON reel_daily_views (reel_id, view_date)"),
    ("audio_markers", "CREATE INDEX IF NOT EXISTS ix_audio_markers_audio ON audio_markers (audio_id, position_ms ASC, id ASC)"),
)


def _py_lower(value):
    return value.lower() if isinstance(value, str) else value


class DatabaseManager:
    """Manages SQLite engine, directory layout, schema migrations, and sessions."""

    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            self.data_dir = get_data_dir()
            self.db_path = self.data_dir / "notebook.db"
        else:
            p = Path(db_path).expanduser().resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            self.db_path = p
            self.data_dir = p.parent

        self.images_dir = self.data_dir / "images"
        self.covers_dir = self.data_dir / "covers"
        self.map_tiles_dir = self.data_dir / "map_tiles"
        self.audio_dir = self.data_dir / "audio"
        self.videos_dir = self.data_dir / "videos"
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.covers_dir.mkdir(parents=True, exist_ok=True)
        self.map_tiles_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.videos_dir.mkdir(parents=True, exist_ok=True)

        self.engine = create_engine(
            URL.create("sqlite", database=str(self.db_path)),
            future=True,
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            # Unicode-aware lower() for case-insensitive search of é, Ü, Я … (SQLite's own lower() is ASCII-only)
            dbapi_connection.create_function("py_lower", 1, _py_lower, deterministic=True)
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            # Performance profile for a local desktop database:
            #  - WAL: readers never block the writer (and vice-versa), far fewer fsyncs
            #  - synchronous=NORMAL: safe with WAL, ~3-10x faster commits than FULL
            #  - big page cache + memory-mapped I/O + in-memory temp b-trees for ORDER BY / GROUP BY
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA temp_store=MEMORY")
            cursor.execute("PRAGMA cache_size=-65536")  # 64 MB
            cursor.execute("PRAGMA mmap_size=268435456")  # 256 MB
            cursor.close()

        Base.metadata.create_all(self.engine)
        self._migrate_schema()
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

        # Monotonic counter bumped after every committed write; the service layer uses it to
        # invalidate its small read caches (section tree, statistics, tag list).
        self.data_version: int = 0

        @event.listens_for(self._session_factory, "after_flush")
        def _mark_dirty(session, _ctx) -> None:
            session.info["_had_writes"] = True

        @event.listens_for(self._session_factory, "do_orm_execute")
        def _mark_dml(execute_state) -> None:
            if execute_state.is_update or execute_state.is_delete:
                execute_state.session.info["_had_writes"] = True

        @event.listens_for(self._session_factory, "after_commit")
        def _bump_version_on_commit(session) -> None:
            if session.info.pop("_had_writes", False):
                self.data_version += 1

        @event.listens_for(self._session_factory, "after_rollback")
        def _clear_dirty_on_rollback(session) -> None:
            session.info.pop("_had_writes", None)

    def _migrate_schema(self) -> None:
        insp = inspect(self.engine)
        existing_tables = set(insp.get_table_names())

        def _ensure_column(table: str, col: str, ddl: str) -> None:
            if table not in existing_tables:
                return
            cols = {c["name"] for c in insp.get_columns(table)}
            if col not in cols:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))

        _ensure_column("notes", "section_id", "INTEGER REFERENCES forum_sections(id) ON DELETE SET NULL")
        _ensure_column("notes", "note_type", "VARCHAR(24) DEFAULT 'simple'")
        _ensure_column("notes", "icon", "VARCHAR(16) DEFAULT '📝'")
        _ensure_column("notes", "tags", "VARCHAR(300) DEFAULT ''")
        _ensure_column("notes", "is_pinned", "BOOLEAN DEFAULT 0")
        _ensure_column("note_images", "caption", "VARCHAR(200) DEFAULT ''")
        _ensure_column("note_images", "people", "VARCHAR(300) DEFAULT ''")
        _ensure_column("note_images", "objects", "VARCHAR(300) DEFAULT ''")
        _ensure_column("note_images", "actions", "VARCHAR(300) DEFAULT ''")
        _ensure_column("note_images", "object_properties", "VARCHAR(300) DEFAULT ''")
        _ensure_column("note_images", "media_kind", "VARCHAR(32) DEFAULT 'photo'")
        _ensure_column("note_images", "category", "VARCHAR(120) DEFAULT ''")
        _ensure_column("note_images", "properties_json", "TEXT DEFAULT '[]'")
        _ensure_column("note_images", "contact_ids_json", "TEXT DEFAULT '[]'")
        _ensure_column("forum_sections", "is_mandatory", "BOOLEAN DEFAULT 0")
        _ensure_column("forum_sections", "accepts_notes", "BOOLEAN DEFAULT 1")
        _ensure_column("forum_sections", "icon", "VARCHAR(16) DEFAULT '📁'")
        _ensure_column("favorite_lists", "parent_id", "INTEGER REFERENCES favorite_lists(id) ON DELETE CASCADE")
        _ensure_column("favorite_lists", "node_kind", "VARCHAR(16) DEFAULT 'page'")
        _ensure_column("audio_attachments", "icon", "VARCHAR(16) DEFAULT ''")

        # Indexes first: the clean-up UPDATEs below must not full-scan a multi-million-row table on every start.
        self._ensure_indexes()

        with self.engine.begin() as conn:
            if "forum_sections" in existing_tables:
                conn.execute(text("UPDATE forum_sections SET is_mandatory = 0 WHERE is_mandatory = 1"))
            if "notes" in existing_tables:
                conn.execute(text("UPDATE notes SET note_type = 'simple' WHERE note_type IS NULL OR note_type = ''"))
            if "favorite_lists" in existing_tables:
                conn.execute(text("UPDATE favorite_lists SET node_kind = 'page' WHERE node_kind IS NULL OR node_kind = ''"))

        # Ensure bidirectional USB sync metadata (sync_uuid columns, tombstones, delete triggers).
        from notebook_app.services.usb_sync_service import ensure_sync_schema
        ensure_sync_schema(self.db_path)

    def _ensure_indexes(self) -> None:
        """Create any missing performance index (no-op when they already exist)."""
        existing_tables = set(inspect(self.engine).get_table_names())
        with self.engine.begin() as conn:
            for table, ddl in _INDEX_DDL:
                if table in existing_tables:
                    conn.execute(text(ddl))

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._session_factory()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    def dispose(self) -> None:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("PRAGMA optimize"))  # refresh query-planner statistics cheaply
        except Exception:
            pass
        self.engine.dispose()
