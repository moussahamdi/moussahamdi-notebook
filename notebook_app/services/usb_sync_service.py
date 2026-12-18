"""Bidirectional USB Sync Engine (Protocol v1) for MOUSSAHAMDI Notebook.

Supports two offline USB transports with the Flutter mobile/tablet app (Android & HarmonyOS):
1. Direct 1-click USB sync over ADB TCP port forwarding (`adb forward tcp:18765 tcp:18765`).
2. Shared USB/MTP folder sync (`snapshot.json` + incremental `media/`), requiring no Developer Options.

Design invariants:
- Zero external dependencies beyond Python stdlib (urllib, sqlite3, json, hashlib, shutil, subprocess).
- Non-destructive migration: adds `sync_uuid` columns, `sync_tombstones`, `sync_state`, and
  AFTER DELETE triggers without altering existing integer primary keys or breaking existing queries.
- Always checkpoints WAL and creates a timestamped pre-sync backup before modifying the database.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import platform
import shutil
import socket
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from notebook_app.core.config import get_data_dir

SYNC_PROTOCOL_VERSION = 1
DEFAULT_USB_SYNC_PORT = 18765
MEDIA_FOLDERS: tuple[str, ...] = ("images", "covers", "audio", "videos", "map_tiles")

# Root/entity tables tracked independently via sync_uuid & tombstones.
UUID_TABLES: tuple[str, ...] = (
    "forum_sections",
    "notes",
    "note_comments",
    "note_images",
    "audio_attachments",
    "favorite_lists",
    "bio_templates",
    "video_reels",
    "audio_markers",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_ts(val: Any) -> str:
    """Normalize SQLite / Python datetime strings into comparable ISO-8601 UTC strings."""
    if not val:
        return ""
    s = str(val).strip()
    if not s:
        return ""
    if " " in s and "T" not in s:
        s = s.replace(" ", "T", 1)
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        return s


def _parse_ts(val: Any) -> datetime:
    norm = normalize_ts(val)
    if not norm:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)


def ts_is_newer(candidate: Any, current: Any) -> bool:
    return _parse_ts(candidate) > _parse_ts(current)


@dataclass
class SyncReport:
    peer_id: str = ""
    peer_name: str = ""
    backup_path: str = ""
    sections_added: int = 0
    sections_updated: int = 0
    notes_added: int = 0
    notes_updated: int = 0
    notes_deleted: int = 0
    comments_added: int = 0
    comments_updated: int = 0
    images_added: int = 0
    audio_added: int = 0
    favorites_added: int = 0
    media_pulled: int = 0
    media_pushed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _open_sqlite(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def ensure_sync_schema_sqlite(conn: sqlite3.Connection) -> None:
    """Idempotently add sync_uuid columns, sync tables, triggers, and backfill UUIDs."""
    existing_tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_tombstones (
            entity_table TEXT NOT NULL,
            sync_uuid TEXT NOT NULL,
            deleted_at TEXT NOT NULL,
            PRIMARY KEY (entity_table, sync_uuid)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_state (
            peer_id TEXT PRIMARY KEY,
            peer_name TEXT NOT NULL DEFAULT '',
            last_sync_at TEXT NOT NULL DEFAULT '',
            last_summary TEXT NOT NULL DEFAULT ''
        )
        """
    )

    if "audio_attachments" in existing_tables:
        aud_cols = {r[1] for r in conn.execute("PRAGMA table_info(audio_attachments)").fetchall()}
        if "icon" not in aud_cols:
            conn.execute("ALTER TABLE audio_attachments ADD COLUMN icon VARCHAR(16) DEFAULT ''")

    for table in UUID_TABLES:
        if table not in existing_tables:
            continue
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if "sync_uuid" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN sync_uuid VARCHAR(36)")
        conn.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{table}_sync_uuid "
            f"ON {table} (sync_uuid) WHERE sync_uuid IS NOT NULL AND sync_uuid != ''"
        )
        # Fast in-SQLite UUIDv4 backfill (handles 200k+ rows in < 0.5s)
        conn.execute(
            f"""
            UPDATE {table}
            SET sync_uuid = lower(
                hex(randomblob(4)) || '-' ||
                hex(randomblob(2)) || '-4' ||
                substr(hex(randomblob(2)), 2) || '-' ||
                substr('89ab', abs(random()) % 4 + 1, 1) ||
                substr(hex(randomblob(2)), 2) || '-' ||
                hex(randomblob(6))
            )
            WHERE sync_uuid IS NULL OR sync_uuid = ''
            """
        )
        # Install AFTER DELETE trigger so desktop/mobile deletes auto-log tombstones
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_{table}_sync_delete
            AFTER DELETE ON {table}
            WHEN OLD.sync_uuid IS NOT NULL AND OLD.sync_uuid != ''
            BEGIN
                INSERT OR REPLACE INTO sync_tombstones (entity_table, sync_uuid, deleted_at)
                VALUES ('{table}', OLD.sync_uuid, strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now'));
            END;
            """
        )

    conn.commit()


def ensure_sync_schema(db_path: Path) -> None:
    conn = _open_sqlite(db_path)
    try:
        ensure_sync_schema_sqlite(conn)
    finally:
        conn.close()


def get_or_create_device_id(db_path: Path) -> str:
    conn = _open_sqlite(db_path)
    try:
        ensure_sync_schema_sqlite(conn)
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'sync_device_id'"
        ).fetchone()
        if row and row[0]:
            return str(row[0])
        dev_id = f"desktop-{uuid.uuid4().hex[:12]}"
        conn.execute(
            "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('sync_device_id', ?)",
            (dev_id,),
        )
        conn.commit()
        return dev_id
    finally:
        conn.close()


def create_pre_sync_backup(db_path: Path, data_dir: Path, keep_last: int = 5) -> Path:
    """Checkpoint WAL and write a timestamped safety copy of notebook.db before merging."""
    conn = _open_sqlite(db_path)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = backups_dir / f"notebook_pre_sync_{ts}.db"
    shutil.copy2(db_path, backup_path)

    # Prune old backups
    existing = sorted(backups_dir.glob("notebook_pre_sync_*.db"))
    for old in existing[:-keep_last]:
        try:
            old.unlink()
        except OSError:
            pass
    return backup_path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_media_manifest(data_dir: Path) -> dict[str, dict[str, Any]]:
    """Build relative-path -> {size, sha256} map across images/, covers/, audio/, map_tiles/."""
    manifest: dict[str, dict[str, Any]] = {}
    for folder in MEDIA_FOLDERS:
        root = data_dir / folder
        if not root.is_dir():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(data_dir).as_posix()
            manifest[rel] = {
                "size": p.stat().st_size,
                "sha256": _sha256_file(p),
            }
    return manifest


def _safe_media_path(data_dir: Path, rel_path: str) -> Path:
    norm = Path(rel_path.replace("\\", "/"))
    if norm.is_absolute() or ".." in norm.parts or not norm.parts or norm.parts[0] not in MEDIA_FOLDERS:
        raise ValueError(f"Invalid media path: {rel_path}")
    resolved = (data_dir / norm).resolve()
    if data_dir.resolve() not in resolved.parents:
        raise ValueError(f"Escaped media root: {rel_path}")
    return resolved


def _row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _export_note_profile(
    conn: sqlite3.Connection,
    note_id: int,
    note_type: str,
    note_id_to_uuid: dict[int, str],
) -> dict[str, Any] | None:
    """Serialize the 1-to-1 specialized/compound profile and children for a note."""
    if note_type == "contact":
        p = _row_dict(conn.execute("SELECT * FROM contact_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        phones = [dict(r) for r in conn.execute("SELECT label, phone_number, sort_order FROM contact_phones WHERE contact_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        sites = [dict(r) for r in conn.execute("SELECT label, url, sort_order FROM contact_websites WHERE contact_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "full_name": p["full_name"], "email": p["email"],
            "home_address": p["home_address"], "work_address": p["work_address"],
            "latitude": p["latitude"], "longitude": p["longitude"], "notes": p["notes"],
            "phones": phones, "websites": sites,
        }
    if note_type == "location":
        p = _row_dict(conn.execute("SELECT * FROM location_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        points = [dict(r) for r in conn.execute("SELECT latitude, longitude, label, sort_order FROM location_points WHERE location_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "geometry_type": p["geometry_type"], "address_text": p["address_text"],
            "contact_note_sync_uuid": note_id_to_uuid.get(p["contact_note_id"]) if p["contact_note_id"] else None,
            "address_slot": p["address_slot"], "notes": p["notes"], "points": points,
        }
    if note_type == "bookmark":
        p = _row_dict(conn.execute("SELECT * FROM bookmark_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        return {"url": p["url"], "site_name": p["site_name"], "notes_summary": p["notes_summary"]}
    if note_type == "citation":
        p = _row_dict(conn.execute("SELECT * FROM citation_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        details = [dict(r) for r in conn.execute("SELECT field_name, field_value, sort_order FROM citation_custom_details WHERE citation_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "quote_text": p["quote_text"], "source_kind": p["source_kind"],
            "reference_name": p["reference_name"], "author": p["author"],
            "publication_year": p["publication_year"], "source_url": p["source_url"],
            "page_or_location": p["page_or_location"], "custom_details": details,
        }
    if note_type == "procedure":
        p = _row_dict(conn.execute("SELECT * FROM procedure_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        ings = [dict(r) for r in conn.execute("SELECT name, quantity, unit, split_parts, notes, sort_order FROM procedure_ingredients WHERE procedure_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        steps = [dict(r) for r in conn.execute("SELECT instruction, duration_value, duration_unit, sort_order FROM procedure_steps WHERE procedure_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "domain": p["domain"], "default_splits": p["default_splits"],
            "summary_notes": p["summary_notes"], "ingredients": ings, "steps": steps,
        }
    if note_type == "appointment":
        p = _row_dict(conn.execute("SELECT * FROM appointment_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        return {
            "linked_note_sync_uuid": note_id_to_uuid.get(p["linked_note_id"]) if p["linked_note_id"] else None,
            "start_at": normalize_ts(p["start_at"]), "end_at": normalize_ts(p["end_at"]),
            "is_all_day": bool(p["is_all_day"]), "location_text": p["location_text"], "status": p["status"],
        }
    if note_type == "meter":
        p = _row_dict(conn.execute("SELECT * FROM meter_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        readings = [dict(r) for r in conn.execute("SELECT reading_date, value, note, sort_order FROM meter_readings WHERE meter_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "meter_type": p["meter_type"], "meter_number": p["meter_number"],
            "unit": p["unit"], "unit_price": p["unit_price"],
            "currency": p["currency"], "notes": p["notes"], "readings": readings,
        }
    if note_type == "product":
        p = _row_dict(conn.execute("SELECT * FROM product_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        prices = [dict(r) for r in conn.execute("SELECT store_name, price, currency, price_date, note, sort_order FROM product_prices WHERE product_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        specs = [dict(r) for r in conn.execute("SELECT spec_name, spec_value, unit, sort_order FROM product_specs WHERE product_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "category": p["category"], "brand": p["brand"],
            "currency": p["currency"], "notes": p["notes"],
            "prices": prices, "specs": specs,
        }
    if note_type == "comparison":
        p = _row_dict(conn.execute("SELECT * FROM comparison_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        pid = p["id"]
        raw_items = conn.execute("SELECT product_note_id, name, price, currency, rating, is_recommended, sort_order FROM comparison_items WHERE comparison_id = ? ORDER BY sort_order, id", (pid,)).fetchall()
        items = [
            {
                "product_note_sync_uuid": note_id_to_uuid.get(r["product_note_id"]) if r["product_note_id"] else None,
                "name": r["name"], "price": r["price"], "currency": r["currency"],
                "rating": r["rating"], "is_recommended": bool(r["is_recommended"]), "sort_order": r["sort_order"],
            }
            for r in raw_items
        ]
        rows = [dict(r) for r in conn.execute("SELECT criterion, values_json, sort_order FROM comparison_rows WHERE comparison_id = ? ORDER BY sort_order, id", (pid,)).fetchall()]
        return {
            "display_currency": p["display_currency"], "summary_notes": p["summary_notes"],
            "items": items, "rows": rows,
        }
    if note_type == "environment":
        p = _row_dict(conn.execute("SELECT * FROM environment_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        return {
            "env_kind": p["env_kind"], "measured_at": p["measured_at"],
            "station_or_lab": p["station_or_lab"],
            "location_note_sync_uuid": note_id_to_uuid.get(p["location_note_id"]) if p["location_note_id"] else None,
            "weather_json": p["weather_json"], "water_json": p["water_json"],
            "soil_json": p["soil_json"], "custom_metrics_json": p["custom_metrics_json"], "notes": p["notes"],
        }
    if note_type == "bio":
        p = _row_dict(conn.execute("SELECT * FROM bio_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        return {
            "experiment_code": p["experiment_code"], "replicate": p["replicate"],
            "species": p["species"], "stage": p["stage"],
            "measured_at": p["measured_at"], "template_name": p["template_name"],
            "location_note_sync_uuid": note_id_to_uuid.get(p["location_note_id"]) if p["location_note_id"] else None,
            "env_note_sync_uuid": note_id_to_uuid.get(p["env_note_id"]) if p["env_note_id"] else None,
            "procedure_note_sync_uuid": note_id_to_uuid.get(p["procedure_note_id"]) if p["procedure_note_id"] else None,
            "measurements_json": p["measurements_json"], "notes": p["notes"],
        }
    if note_type == "engineering":
        p = _row_dict(conn.execute("SELECT * FROM engineering_profiles WHERE note_id = ?", (note_id,)).fetchone())
        if not p:
            return None
        return {
            "scale_unit": p["scale_unit"], "pixels_per_unit": p["pixels_per_unit"],
            "depth_or_height": p["depth_or_height"], "shape_3d": p["shape_3d"],
            "sketch_json": p["sketch_json"], "perimeter": p["perimeter"],
            "area": p["area"], "volume": p["volume"], "notes": p["notes"],
        }
    return None


def export_snapshot(
    db_path: Path,
    data_dir: Path,
    device_id: str | None = None,
    device_name: str | None = None,
) -> dict[str, Any]:
    """Export complete database state and media manifest using portable sync_uuid references."""
    dev_id = device_id or get_or_create_device_id(db_path)
    dev_name = device_name or f"{platform.node() or 'Desktop'} ({platform.system()})"

    conn = _open_sqlite(db_path)
    try:
        ensure_sync_schema_sqlite(conn)

        sec_rows = conn.execute("SELECT * FROM forum_sections ORDER BY id").fetchall()
        sec_id_to_uuid = {r["id"]: r["sync_uuid"] for r in sec_rows}
        sections = [
            {
                "sync_uuid": r["sync_uuid"],
                "parent_sync_uuid": sec_id_to_uuid.get(r["parent_id"]) if r["parent_id"] else None,
                "name": r["name"],
                "description": r["description"] or "",
                "accepts_notes": bool(r["accepts_notes"]),
                "icon": r["icon"] or "📁",
                "sort_order": int(r["sort_order"] or 0),
                "is_mandatory": bool(r["is_mandatory"]),
                "created_at": normalize_ts(r["created_at"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in sec_rows
        ]

        note_rows = conn.execute("SELECT * FROM notes ORDER BY id").fetchall()
        note_id_to_uuid = {r["id"]: r["sync_uuid"] for r in note_rows}
        notes = []
        for r in note_rows:
            ntype = (r["note_type"] or "simple").strip().lower()
            notes.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "section_sync_uuid": sec_id_to_uuid.get(r["section_id"]) if r["section_id"] else None,
                    "note_type": ntype,
                    "icon": r["icon"] or "📝",
                    "body": r["body"] or "",
                    "tags": r["tags"] or "",
                    "is_pinned": bool(r["is_pinned"]),
                    "created_at": normalize_ts(r["created_at"]),
                    "updated_at": normalize_ts(r["updated_at"]),
                    "profile": _export_note_profile(conn, r["id"], ntype, note_id_to_uuid),
                }
            )

        comment_rows = conn.execute("SELECT * FROM note_comments ORDER BY id").fetchall()
        comment_id_to_uuid = {r["id"]: r["sync_uuid"] for r in comment_rows}
        comments = [
            {
                "sync_uuid": r["sync_uuid"],
                "note_sync_uuid": note_id_to_uuid.get(r["note_id"]),
                "icon": r["icon"] or "💬",
                "body": r["body"] or "",
                "created_at": normalize_ts(r["created_at"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in comment_rows
            if note_id_to_uuid.get(r["note_id"])
        ]

        image_rows = conn.execute("SELECT * FROM note_images ORDER BY id").fetchall()
        images = [
            {
                "sync_uuid": r["sync_uuid"],
                "note_sync_uuid": note_id_to_uuid.get(r["note_id"]),
                "filename": r["filename"],
                "caption": r["caption"] or "",
                "people": r["people"] or "",
                "objects": r["objects"] or "",
                "actions": r["actions"] or "",
                "object_properties": r["object_properties"] or "",
                "sort_order": int(r["sort_order"] or 0),
                "created_at": normalize_ts(r["created_at"]),
            }
            for r in image_rows
            if note_id_to_uuid.get(r["note_id"])
        ]

        audio_rows = conn.execute("SELECT * FROM audio_attachments ORDER BY id").fetchall()
        audio_attachments = [
            {
                "sync_uuid": r["sync_uuid"],
                "note_sync_uuid": note_id_to_uuid.get(r["note_id"]),
                "comment_sync_uuid": comment_id_to_uuid.get(r["comment_id"]) if r["comment_id"] else None,
                "filename": r["filename"],
                "title": r["title"] or "",
                "icon": (r["icon"] if "icon" in r.keys() else "") or "",
                "duration_ms": int(r["duration_ms"] or 0),
                "created_at": normalize_ts(r["created_at"]),
            }
            for r in audio_rows
            if note_id_to_uuid.get(r["note_id"])
        ]

        link_rows = conn.execute("SELECT * FROM compound_note_links ORDER BY id").fetchall()
        links = [
            {
                "source_note_sync_uuid": note_id_to_uuid.get(r["source_note_id"]),
                "target_note_sync_uuid": note_id_to_uuid.get(r["target_note_id"]),
                "relation_label": r["relation_label"] or "related",
                "created_at": normalize_ts(r["created_at"]),
            }
            for r in link_rows
            if note_id_to_uuid.get(r["source_note_id"]) and note_id_to_uuid.get(r["target_note_id"])
        ]

        fav_rows = conn.execute("SELECT * FROM favorite_lists ORDER BY id").fetchall()
        fav_id_to_uuid = {r["id"]: r["sync_uuid"] for r in fav_rows}
        favorite_lists = []
        for r in fav_rows:
            item_rows = conn.execute(
                "SELECT note_id, sort_order, created_at FROM favorite_list_items WHERE list_id = ? ORDER BY sort_order, id",
                (r["id"],),
            ).fetchall()
            favorite_lists.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "parent_sync_uuid": fav_id_to_uuid.get(r["parent_id"]) if r["parent_id"] else None,
                    "node_kind": r["node_kind"] or "page",
                    "name": r["name"],
                    "icon": r["icon"] or "📄",
                    "description": r["description"] or "",
                    "sort_order": int(r["sort_order"] or 0),
                    "created_at": normalize_ts(r["created_at"]),
                    "updated_at": normalize_ts(r["updated_at"]),
                    "items": [
                        {
                            "note_sync_uuid": note_id_to_uuid.get(it["note_id"]),
                            "sort_order": int(it["sort_order"] or 0),
                            "created_at": normalize_ts(it["created_at"]),
                        }
                        for it in item_rows
                        if note_id_to_uuid.get(it["note_id"])
                    ],
                }
            )

        currency_rates = [
            {
                "code": r["code"],
                "rate_to_usd": float(r["rate_to_usd"]),
                "is_manual": bool(r["is_manual"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in conn.execute("SELECT * FROM currency_rates").fetchall()
        ]

        bio_templates = [
            {
                "sync_uuid": r["sync_uuid"],
                "name": r["name"],
                "domain": r["domain"] or "research",
                "fields_json": r["fields_json"] or "[]",
                "created_at": normalize_ts(r["created_at"]),
            }
            for r in conn.execute("SELECT * FROM bio_templates").fetchall()
        ]

        tombstones = [
            {
                "entity_table": r["entity_table"],
                "sync_uuid": r["sync_uuid"],
                "deleted_at": normalize_ts(r["deleted_at"]),
            }
            for r in conn.execute("SELECT entity_table, sync_uuid, deleted_at FROM sync_tombstones").fetchall()
        ]

        return {
            "protocol_version": SYNC_PROTOCOL_VERSION,
            "device_id": dev_id,
            "device_name": dev_name,
            "exported_at": utc_now_iso(),
            "forum_sections": sections,
            "notes": notes,
            "note_comments": comments,
            "note_images": images,
            "audio_attachments": audio_attachments,
            "compound_note_links": links,
            "favorite_lists": favorite_lists,
            "currency_rates": currency_rates,
            "bio_templates": bio_templates,
            "tombstones": tombstones,
            "media_manifest": build_media_manifest(data_dir),
        }
    finally:
        conn.close()


def _replace_note_profile(
    conn: sqlite3.Connection,
    note_id: int,
    note_type: str,
    profile: dict[str, Any] | None,
    note_uuid_to_id: dict[str, int],
    created_at: str,
    updated_at: str,
    *,
    is_new_note: bool = False,
) -> None:
    """Replace the specialized profile for note_id with remote profile payload."""
    if is_new_note and note_type == "simple" and not profile:
        return
    if not is_new_note:
        for tbl in (
            "contact_profiles", "location_profiles", "bookmark_profiles",
            "citation_profiles", "procedure_profiles", "appointment_profiles",
            "meter_profiles", "product_profiles", "comparison_profiles",
            "environment_profiles", "bio_profiles", "engineering_profiles",
        ):
            conn.execute(f"DELETE FROM {tbl} WHERE note_id = ?", (note_id,))

    if not profile:
        return

    if note_type == "contact":
        cur = conn.execute(
            """INSERT INTO contact_profiles
               (note_id, full_name, email, home_address, work_address, latitude, longitude, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("full_name", ""), profile.get("email", ""),
                profile.get("home_address", ""), profile.get("work_address", ""),
                profile.get("latitude"), profile.get("longitude"), profile.get("notes", ""),
                created_at, updated_at,
            ),
        )
        cid = cur.lastrowid
        for ph in profile.get("phones", []):
            conn.execute(
                "INSERT INTO contact_phones (contact_id, label, phone_number, sort_order) VALUES (?, ?, ?, ?)",
                (cid, ph.get("label", "Mobile"), ph.get("phone_number", ""), int(ph.get("sort_order", 0))),
            )
        for ws in profile.get("websites", []):
            conn.execute(
                "INSERT INTO contact_websites (contact_id, label, url, sort_order) VALUES (?, ?, ?, ?)",
                (cid, ws.get("label", "Website"), ws.get("url", ""), int(ws.get("sort_order", 0))),
            )
    elif note_type == "location":
        contact_nid = note_uuid_to_id.get(profile.get("contact_note_sync_uuid") or "")
        cur = conn.execute(
            """INSERT INTO location_profiles
               (note_id, geometry_type, address_text, contact_note_id, address_slot, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("geometry_type", "point"), profile.get("address_text", ""),
                contact_nid, profile.get("address_slot", "none"), profile.get("notes", ""),
                created_at, updated_at,
            ),
        )
        lid = cur.lastrowid
        for pt in profile.get("points", []):
            conn.execute(
                "INSERT INTO location_points (location_id, latitude, longitude, label, sort_order) VALUES (?, ?, ?, ?, ?)",
                (lid, float(pt["latitude"]), float(pt["longitude"]), pt.get("label", ""), int(pt.get("sort_order", 0))),
            )
    elif note_type == "bookmark":
        conn.execute(
            """INSERT INTO bookmark_profiles (note_id, url, site_name, notes_summary, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (note_id, profile.get("url", ""), profile.get("site_name", ""), profile.get("notes_summary", ""), created_at, updated_at),
        )
    elif note_type == "citation":
        cur = conn.execute(
            """INSERT INTO citation_profiles
               (note_id, quote_text, source_kind, reference_name, author, publication_year, source_url, page_or_location, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("quote_text", ""), profile.get("source_kind", "printed"),
                profile.get("reference_name", ""), profile.get("author", ""),
                profile.get("publication_year", ""), profile.get("source_url", ""),
                profile.get("page_or_location", ""), created_at, updated_at,
            ),
        )
        cid = cur.lastrowid
        for d in profile.get("custom_details", []):
            conn.execute(
                "INSERT INTO citation_custom_details (citation_id, field_name, field_value, sort_order) VALUES (?, ?, ?, ?)",
                (cid, d.get("field_name", ""), d.get("field_value", ""), int(d.get("sort_order", 0))),
            )
    elif note_type == "procedure":
        cur = conn.execute(
            """INSERT INTO procedure_profiles (note_id, domain, default_splits, summary_notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (note_id, profile.get("domain", "general"), int(profile.get("default_splits", 1)), profile.get("summary_notes", ""), created_at, updated_at),
        )
        pid = cur.lastrowid
        for ing in profile.get("ingredients", []):
            conn.execute(
                "INSERT INTO procedure_ingredients (procedure_id, name, quantity, unit, split_parts, notes, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pid, ing.get("name", ""), float(ing.get("quantity", 0.0)), ing.get("unit", ""), int(ing.get("split_parts", 1)), ing.get("notes", ""), int(ing.get("sort_order", 0))),
            )
        for st in profile.get("steps", []):
            conn.execute(
                "INSERT INTO procedure_steps (procedure_id, instruction, duration_value, duration_unit, sort_order) VALUES (?, ?, ?, ?, ?)",
                (pid, st.get("instruction", ""), float(st.get("duration_value", 0.0)), st.get("duration_unit", "minutes"), int(st.get("sort_order", 0))),
            )
    elif note_type == "appointment":
        linked_nid = note_uuid_to_id.get(profile.get("linked_note_sync_uuid") or "")
        conn.execute(
            """INSERT INTO appointment_profiles
               (note_id, linked_note_id, start_at, end_at, is_all_day, location_text, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, linked_nid, profile.get("start_at") or created_at,
                profile.get("end_at") or created_at, 1 if profile.get("is_all_day") else 0,
                profile.get("location_text", ""), profile.get("status", "scheduled"),
                created_at, updated_at,
            ),
        )
    elif note_type == "meter":
        cur = conn.execute(
            """INSERT INTO meter_profiles (note_id, meter_type, meter_number, unit, unit_price, currency, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("meter_type", "electricity"), profile.get("meter_number", ""),
                profile.get("unit", "kWh"), float(profile.get("unit_price", 0.0)),
                profile.get("currency", "EGP"), profile.get("notes", ""), created_at, updated_at,
            ),
        )
        mid = cur.lastrowid
        for rd in profile.get("readings", []):
            conn.execute(
                "INSERT INTO meter_readings (meter_id, reading_date, value, note, sort_order) VALUES (?, ?, ?, ?, ?)",
                (mid, rd.get("reading_date", ""), float(rd.get("value", 0.0)), rd.get("note", ""), int(rd.get("sort_order", 0))),
            )
    elif note_type == "product":
        cur = conn.execute(
            """INSERT INTO product_profiles (note_id, category, brand, currency, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (note_id, profile.get("category", ""), profile.get("brand", ""), profile.get("currency", "EGP"), profile.get("notes", ""), created_at, updated_at),
        )
        pid = cur.lastrowid
        for pr in profile.get("prices", []):
            conn.execute(
                "INSERT INTO product_prices (product_id, store_name, price, currency, price_date, note, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pid, pr.get("store_name", ""), float(pr.get("price", 0.0)), pr.get("currency", "EGP"), pr.get("price_date", ""), pr.get("note", ""), int(pr.get("sort_order", 0))),
            )
        for sp in profile.get("specs", []):
            conn.execute(
                "INSERT INTO product_specs (product_id, spec_name, spec_value, unit, sort_order) VALUES (?, ?, ?, ?, ?)",
                (pid, sp.get("spec_name", ""), sp.get("spec_value", ""), sp.get("unit", ""), int(sp.get("sort_order", 0))),
            )
    elif note_type == "comparison":
        cur = conn.execute(
            """INSERT INTO comparison_profiles (note_id, display_currency, summary_notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (note_id, profile.get("display_currency", "USD"), profile.get("summary_notes", ""), created_at, updated_at),
        )
        cid = cur.lastrowid
        for it in profile.get("items", []):
            prod_nid = note_uuid_to_id.get(it.get("product_note_sync_uuid") or "")
            conn.execute(
                "INSERT INTO comparison_items (comparison_id, product_note_id, name, price, currency, rating, is_recommended, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cid, prod_nid, it.get("name", ""), float(it.get("price", 0.0)), it.get("currency", "USD"), float(it.get("rating", 0.0)), 1 if it.get("is_recommended") else 0, int(it.get("sort_order", 0))),
            )
        for rw in profile.get("rows", []):
            conn.execute(
                "INSERT INTO comparison_rows (comparison_id, criterion, values_json, sort_order) VALUES (?, ?, ?, ?)",
                (cid, rw.get("criterion", ""), rw.get("values_json", "[]"), int(rw.get("sort_order", 0))),
            )
    elif note_type == "environment":
        loc_nid = note_uuid_to_id.get(profile.get("location_note_sync_uuid") or "")
        conn.execute(
            """INSERT INTO environment_profiles
               (note_id, env_kind, measured_at, station_or_lab, location_note_id, weather_json, water_json, soil_json, custom_metrics_json, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("env_kind", "combined"), profile.get("measured_at", ""),
                profile.get("station_or_lab", ""), loc_nid,
                profile.get("weather_json", "{}"), profile.get("water_json", "{}"),
                profile.get("soil_json", "{}"), profile.get("custom_metrics_json", "[]"),
                profile.get("notes", ""), created_at, updated_at,
            ),
        )
    elif note_type == "bio":
        loc_nid = note_uuid_to_id.get(profile.get("location_note_sync_uuid") or "")
        env_nid = note_uuid_to_id.get(profile.get("env_note_sync_uuid") or "")
        proc_nid = note_uuid_to_id.get(profile.get("procedure_note_sync_uuid") or "")
        conn.execute(
            """INSERT INTO bio_profiles
               (note_id, experiment_code, replicate, species, stage, measured_at, template_name, location_note_id, env_note_id, procedure_note_id, measurements_json, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("experiment_code", ""), profile.get("replicate", ""),
                profile.get("species", ""), profile.get("stage", ""),
                profile.get("measured_at", ""), profile.get("template_name", ""),
                loc_nid, env_nid, proc_nid,
                profile.get("measurements_json", "[]"), profile.get("notes", ""),
                created_at, updated_at,
            ),
        )
    elif note_type == "engineering":
        conn.execute(
            """INSERT INTO engineering_profiles
               (note_id, scale_unit, pixels_per_unit, depth_or_height, shape_3d, sketch_json, perimeter, area, volume, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id, profile.get("scale_unit", "m"), float(profile.get("pixels_per_unit", 40.0)),
                float(profile.get("depth_or_height", 0.0)), profile.get("shape_3d", "prism"),
                profile.get("sketch_json", "{}"), float(profile.get("perimeter", 0.0)),
                float(profile.get("area", 0.0)), float(profile.get("volume", 0.0)),
                profile.get("notes", ""), created_at, updated_at,
            ),
        )


def merge_snapshot(
    db_path: Path,
    data_dir: Path,
    remote: dict[str, Any],
    *,
    create_backup: bool = True,
) -> SyncReport:
    """Atomically merge a remote snapshot into the local SQLite database."""
    if int(remote.get("protocol_version", 0)) != SYNC_PROTOCOL_VERSION:
        raise ValueError(f"Unsupported sync protocol_version: {remote.get('protocol_version')}")

    report = SyncReport(
        peer_id=str(remote.get("device_id", "")),
        peer_name=str(remote.get("device_name", "")),
    )

    ensure_sync_schema(db_path)
    if create_backup and db_path.is_file():
        report.backup_path = str(create_pre_sync_backup(db_path, data_dir))

    conn = _open_sqlite(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")

        # 1. Merge tombstones (keep newest deleted_at per entity)
        tombstones: dict[tuple[str, str], str] = {
            (r["entity_table"], r["sync_uuid"]): normalize_ts(r["deleted_at"])
            for r in conn.execute("SELECT entity_table, sync_uuid, deleted_at FROM sync_tombstones").fetchall()
        }
        for tb in remote.get("tombstones", []):
            key = (str(tb["entity_table"]), str(tb["sync_uuid"]))
            del_at = normalize_ts(tb.get("deleted_at"))
            if key not in tombstones or ts_is_newer(del_at, tombstones[key]):
                tombstones[key] = del_at
                conn.execute(
                    "INSERT OR REPLACE INTO sync_tombstones (entity_table, sync_uuid, deleted_at) VALUES (?, ?, ?)",
                    (key[0], key[1], del_at),
                )

        def _is_tombstoned(table: str, suuid: str, item_updated_at: str) -> bool:
            del_at = tombstones.get((table, suuid))
            return bool(del_at and not ts_is_newer(item_updated_at, del_at))

        # 2. Merge forum_sections (topological pass: insert/update without parent first, then link parents)
        local_sections = {
            r["sync_uuid"]: dict(r)
            for r in conn.execute("SELECT * FROM forum_sections WHERE sync_uuid IS NOT NULL").fetchall()
        }
        sec_uuid_to_id: dict[str, int] = {k: v["id"] for k, v in local_sections.items()}

        remote_sections = remote.get("forum_sections", [])
        for sec in remote_sections:
            suuid = str(sec["sync_uuid"])
            rem_upd = normalize_ts(sec.get("updated_at") or sec.get("created_at"))
            if _is_tombstoned("forum_sections", suuid, rem_upd):
                continue
            existing = local_sections.get(suuid)
            if existing is None:
                cur = conn.execute(
                    """INSERT INTO forum_sections
                       (name, description, parent_id, accepts_notes, icon, sort_order, is_mandatory, created_at, updated_at, sync_uuid)
                       VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sec["name"], sec.get("description", ""),
                        1 if sec.get("accepts_notes", True) else 0,
                        sec.get("icon", "📁"), int(sec.get("sort_order", 0)),
                        1 if sec.get("is_mandatory", False) else 0,
                        normalize_ts(sec.get("created_at")) or utc_now_iso(),
                        rem_upd or utc_now_iso(),
                        suuid,
                    ),
                )
                sec_uuid_to_id[suuid] = int(cur.lastrowid)
                report.sections_added += 1
            elif ts_is_newer(rem_upd, existing.get("updated_at")):
                conn.execute(
                    """UPDATE forum_sections
                       SET name = ?, description = ?, accepts_notes = ?, icon = ?, sort_order = ?, is_mandatory = ?, updated_at = ?
                       WHERE id = ?""",
                    (
                        sec["name"], sec.get("description", ""),
                        1 if sec.get("accepts_notes", True) else 0,
                        sec.get("icon", "📁"), int(sec.get("sort_order", 0)),
                        1 if sec.get("is_mandatory", False) else 0,
                        rem_upd, existing["id"],
                    ),
                )
                report.sections_updated += 1

        # Second pass for section parent_id links
        for sec in remote_sections:
            suuid = str(sec["sync_uuid"])
            if suuid not in sec_uuid_to_id:
                continue
            existing = local_sections.get(suuid)
            rem_upd = normalize_ts(sec.get("updated_at") or sec.get("created_at"))
            if existing is None or ts_is_newer(rem_upd, existing.get("updated_at")):
                parent_uuid = sec.get("parent_sync_uuid")
                parent_id = sec_uuid_to_id.get(parent_uuid) if parent_uuid else None
                conn.execute("UPDATE forum_sections SET parent_id = ? WHERE id = ?", (parent_id, sec_uuid_to_id[suuid]))

        # 3. Merge notes core rows (pass 1: insert/update notes so all note_uuid_to_id exist)
        local_notes = {
            r["sync_uuid"]: dict(r)
            for r in conn.execute("SELECT * FROM notes WHERE sync_uuid IS NOT NULL").fetchall()
        }
        note_uuid_to_id: dict[str, int] = {k: v["id"] for k, v in local_notes.items()}
        notes_needing_profile: list[tuple[int, dict[str, Any], bool]] = []

        for n in remote.get("notes", []):
            nuuid = str(n["sync_uuid"])
            rem_upd = normalize_ts(n.get("updated_at") or n.get("created_at"))
            rem_cre = normalize_ts(n.get("created_at")) or rem_upd or utc_now_iso()
            if _is_tombstoned("notes", nuuid, rem_upd):
                continue
            sec_id = sec_uuid_to_id.get(n.get("section_sync_uuid") or "")
            existing = local_notes.get(nuuid)
            if existing is None:
                cur = conn.execute(
                    """INSERT INTO notes
                       (section_id, note_type, icon, body, tags, is_pinned, created_at, updated_at, sync_uuid)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sec_id, (n.get("note_type") or "simple").strip().lower(),
                        n.get("icon", "📝"), n.get("body", ""), n.get("tags", ""),
                        1 if n.get("is_pinned", False) else 0,
                        rem_cre, rem_upd or rem_cre, nuuid,
                    ),
                )
                nid = int(cur.lastrowid)
                note_uuid_to_id[nuuid] = nid
                if n.get("profile") is not None:
                    notes_needing_profile.append((nid, n, True))
                report.notes_added += 1
            elif ts_is_newer(rem_upd, existing.get("updated_at")):
                nid = int(existing["id"])
                conn.execute(
                    """UPDATE notes
                       SET section_id = ?, note_type = ?, icon = ?, body = ?, tags = ?, is_pinned = ?, updated_at = ?
                       WHERE id = ?""",
                    (
                        sec_id, (n.get("note_type") or "simple").strip().lower(),
                        n.get("icon", "📝"), n.get("body", ""), n.get("tags", ""),
                        1 if n.get("is_pinned", False) else 0, rem_upd, nid,
                    ),
                )
                notes_needing_profile.append((nid, n, False))
                report.notes_updated += 1

        # Pass 2: Profiles for newly added / updated notes (all cross-note UUIDs now mapped)
        for nid, n, is_new in notes_needing_profile:
            rem_cre = normalize_ts(n.get("created_at")) or utc_now_iso()
            rem_upd = normalize_ts(n.get("updated_at")) or rem_cre
            _replace_note_profile(
                conn,
                nid,
                (n.get("note_type") or "simple").strip().lower(),
                n.get("profile"),
                note_uuid_to_id,
                rem_cre,
                rem_upd,
                is_new_note=is_new,
            )

        # 4. Merge note_comments
        local_comments = {
            r["sync_uuid"]: dict(r)
            for r in conn.execute("SELECT * FROM note_comments WHERE sync_uuid IS NOT NULL").fetchall()
        }
        comment_uuid_to_id: dict[str, int] = {k: v["id"] for k, v in local_comments.items()}
        for c in remote.get("note_comments", []):
            cuuid = str(c["sync_uuid"])
            rem_upd = normalize_ts(c.get("updated_at") or c.get("created_at"))
            if _is_tombstoned("note_comments", cuuid, rem_upd):
                continue
            nid = note_uuid_to_id.get(c.get("note_sync_uuid") or "")
            if not nid:
                continue
            existing = local_comments.get(cuuid)
            if existing is None:
                cur = conn.execute(
                    """INSERT INTO note_comments (note_id, icon, body, created_at, updated_at, sync_uuid)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        nid, c.get("icon", "💬"), c.get("body", ""),
                        normalize_ts(c.get("created_at")) or utc_now_iso(),
                        rem_upd or utc_now_iso(), cuuid,
                    ),
                )
                comment_uuid_to_id[cuuid] = int(cur.lastrowid)
                report.comments_added += 1
            elif ts_is_newer(rem_upd, existing.get("updated_at")):
                conn.execute(
                    "UPDATE note_comments SET icon = ?, body = ?, updated_at = ? WHERE id = ?",
                    (c.get("icon", "💬"), c.get("body", ""), rem_upd, existing["id"]),
                )
                report.comments_updated += 1

        # 5. Merge note_images
        local_img_uuids = {
            r[0] for r in conn.execute("SELECT sync_uuid FROM note_images WHERE sync_uuid IS NOT NULL").fetchall()
        }
        for img in remote.get("note_images", []):
            iuuid = str(img["sync_uuid"])
            rem_cre = normalize_ts(img.get("created_at"))
            if _is_tombstoned("note_images", iuuid, rem_cre):
                continue
            nid = note_uuid_to_id.get(img.get("note_sync_uuid") or "")
            if not nid or iuuid in local_img_uuids:
                continue
            conn.execute(
                """INSERT INTO note_images
                   (note_id, filename, caption, people, objects, actions, object_properties, sort_order, created_at, sync_uuid)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    nid, img["filename"], img.get("caption", ""),
                    img.get("people", ""), img.get("objects", ""),
                    img.get("actions", ""), img.get("object_properties", ""),
                    int(img.get("sort_order", 0)), rem_cre or utc_now_iso(), iuuid,
                ),
            )
            local_img_uuids.add(iuuid)
            report.images_added += 1

        # 6. Merge audio_attachments
        local_aud_uuids = {
            r[0] for r in conn.execute("SELECT sync_uuid FROM audio_attachments WHERE sync_uuid IS NOT NULL").fetchall()
        }
        for aud in remote.get("audio_attachments", []):
            auuid = str(aud["sync_uuid"])
            rem_cre = normalize_ts(aud.get("created_at"))
            if _is_tombstoned("audio_attachments", auuid, rem_cre):
                continue
            nid = note_uuid_to_id.get(aud.get("note_sync_uuid") or "")
            if not nid or auuid in local_aud_uuids:
                continue
            cid = comment_uuid_to_id.get(aud.get("comment_sync_uuid") or "")
            conn.execute(
                """INSERT INTO audio_attachments
                   (note_id, comment_id, filename, title, icon, duration_ms, created_at, sync_uuid)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    nid, cid, aud["filename"], aud.get("title", ""),
                    str(aud.get("icon") or ""),
                    int(aud.get("duration_ms", 0)), rem_cre or utc_now_iso(), auuid,
                ),
            )
            local_aud_uuids.add(auuid)
            report.audio_added += 1

        # 7. Merge compound_note_links (dedup by source, target, relation_label)
        existing_links = {
            (r[0], r[1], r[2])
            for r in conn.execute("SELECT source_note_id, target_note_id, relation_label FROM compound_note_links").fetchall()
        }
        for lk in remote.get("compound_note_links", []):
            src_id = note_uuid_to_id.get(lk.get("source_note_sync_uuid") or "")
            tgt_id = note_uuid_to_id.get(lk.get("target_note_sync_uuid") or "")
            rel = lk.get("relation_label", "related")
            if src_id and tgt_id and (src_id, tgt_id, rel) not in existing_links:
                conn.execute(
                    "INSERT INTO compound_note_links (source_note_id, target_note_id, relation_label, created_at) VALUES (?, ?, ?, ?)",
                    (src_id, tgt_id, rel, normalize_ts(lk.get("created_at")) or utc_now_iso()),
                )
                existing_links.add((src_id, tgt_id, rel))

        # 8. Merge favorite_lists + items
        local_favs = {
            r["sync_uuid"]: dict(r)
            for r in conn.execute("SELECT * FROM favorite_lists WHERE sync_uuid IS NOT NULL").fetchall()
        }
        fav_uuid_to_id: dict[str, int] = {k: v["id"] for k, v in local_favs.items()}
        remote_favs = remote.get("favorite_lists", [])
        for fl in remote_favs:
            fuuid = str(fl["sync_uuid"])
            rem_upd = normalize_ts(fl.get("updated_at") or fl.get("created_at"))
            if _is_tombstoned("favorite_lists", fuuid, rem_upd):
                continue
            existing = local_favs.get(fuuid)
            if existing is None:
                cur = conn.execute(
                    """INSERT INTO favorite_lists
                       (parent_id, node_kind, name, icon, description, sort_order, created_at, updated_at, sync_uuid)
                       VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        fl.get("node_kind", "page"), fl["name"], fl.get("icon", "📄"),
                        fl.get("description", ""), int(fl.get("sort_order", 0)),
                        normalize_ts(fl.get("created_at")) or utc_now_iso(),
                        rem_upd or utc_now_iso(), fuuid,
                    ),
                )
                fav_uuid_to_id[fuuid] = int(cur.lastrowid)
                report.favorites_added += 1
            elif ts_is_newer(rem_upd, existing.get("updated_at")):
                conn.execute(
                    "UPDATE favorite_lists SET node_kind = ?, name = ?, icon = ?, description = ?, sort_order = ?, updated_at = ? WHERE id = ?",
                    (fl.get("node_kind", "page"), fl["name"], fl.get("icon", "📄"), fl.get("description", ""), int(fl.get("sort_order", 0)), rem_upd, existing["id"]),
                )

        for fl in remote_favs:
            fuuid = str(fl["sync_uuid"])
            lid = fav_uuid_to_id.get(fuuid)
            if not lid:
                continue
            parent_id = fav_uuid_to_id.get(fl.get("parent_sync_uuid") or "")
            existing = local_favs.get(fuuid)
            rem_upd = normalize_ts(fl.get("updated_at") or fl.get("created_at"))
            if existing is None or ts_is_newer(rem_upd, existing.get("updated_at")):
                conn.execute("UPDATE favorite_lists SET parent_id = ? WHERE id = ?", (parent_id, lid))
            for it in fl.get("items", []):
                nid = note_uuid_to_id.get(it.get("note_sync_uuid") or "")
                if nid:
                    conn.execute(
                        "INSERT OR IGNORE INTO favorite_list_items (list_id, note_id, sort_order, created_at) VALUES (?, ?, ?, ?)",
                        (lid, nid, int(it.get("sort_order", 0)), normalize_ts(it.get("created_at")) or utc_now_iso()),
                    )

        # 9. Merge currency_rates & bio_templates
        for cr in remote.get("currency_rates", []):
            code = str(cr["code"])
            rem_upd = normalize_ts(cr.get("updated_at"))
            row = conn.execute("SELECT updated_at FROM currency_rates WHERE code = ?", (code,)).fetchone()
            if row is None or ts_is_newer(rem_upd, row[0]):
                conn.execute(
                    "INSERT OR REPLACE INTO currency_rates (code, rate_to_usd, is_manual, updated_at) VALUES (?, ?, ?, ?)",
                    (code, float(cr["rate_to_usd"]), 1 if cr.get("is_manual") else 0, rem_upd or utc_now_iso()),
                )

        local_bt_names = {r[0] for r in conn.execute("SELECT name FROM bio_templates").fetchall()}
        for bt in remote.get("bio_templates", []):
            buuid = str(bt["sync_uuid"])
            rem_cre = normalize_ts(bt.get("created_at"))
            if _is_tombstoned("bio_templates", buuid, rem_cre):
                continue
            if bt["name"] not in local_bt_names:
                conn.execute(
                    "INSERT OR IGNORE INTO bio_templates (name, domain, fields_json, created_at, sync_uuid) VALUES (?, ?, ?, ?, ?)",
                    (bt["name"], bt.get("domain", "research"), bt.get("fields_json", "[]"), rem_cre or utc_now_iso(), buuid),
                )
                local_bt_names.add(bt["name"])

        # 10. Apply tombstones to local entities older than deleted_at
        for (tbl, suuid), del_at in tombstones.items():
            if tbl not in UUID_TABLES:
                continue
            ts_col = "updated_at" if tbl in ("forum_sections", "notes", "note_comments", "favorite_lists") else "created_at"
            row = conn.execute(f"SELECT id, {ts_col} FROM {tbl} WHERE sync_uuid = ?", (suuid,)).fetchone()
            if row is not None and not ts_is_newer(row[1], del_at):
                conn.execute(f"DELETE FROM {tbl} WHERE id = ?", (row[0],))
                # Restore original tombstone timestamp (AFTER DELETE trigger writes 'now')
                conn.execute(
                    "INSERT OR REPLACE INTO sync_tombstones (entity_table, sync_uuid, deleted_at) VALUES (?, ?, ?)",
                    (tbl, suuid, del_at),
                )
                if tbl == "notes":
                    report.notes_deleted += 1

        # 11. Record peer sync_state
        if report.peer_id:
            conn.execute(
                "INSERT OR REPLACE INTO sync_state (peer_id, peer_name, last_sync_at, last_summary) VALUES (?, ?, ?, ?)",
                (report.peer_id, report.peer_name, utc_now_iso(), json.dumps(report.to_dict(), ensure_ascii=False)),
            )

        conn.commit()
        return report
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ----------------------------------------------------------------------------
# Transport 1: Direct 1-Click USB Sync over ADB (`adb forward`)
# ----------------------------------------------------------------------------

def find_adb_binary() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for candidate in (
        Path.home() / "Android" / "Sdk" / "platform-tools" / "adb",
        Path.home() / "Library" / "Android" / "sdk" / "platform-tools" / "adb",
        Path.home() / "AppData" / "Local" / "Android" / "Sdk" / "platform-tools" / "adb.exe",
    ):
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("adb binary not found in PATH or ~/Android/Sdk/platform-tools")


def list_adb_devices() -> list[dict[str, str]]:
    adb = find_adb_binary()
    proc = subprocess.run([adb, "devices", "-l"], capture_output=True, text=True, check=True, timeout=15)
    devices: list[dict[str, str]] = []
    for line in proc.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        meta = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        devices.append({"serial": serial, "state": state, "model": meta.get("model", serial)})
    return devices


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 60) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_download_file(url: str, dest: Path, timeout: int = 120) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=timeout) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out, length=65536)
    tmp.replace(dest)


def _http_upload_file(url: str, src: Path, timeout: int = 120) -> None:
    raw = src.read_bytes()
    req = urllib.request.Request(url, data=raw, headers={"Content-Type": "application/octet-stream"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()


def _get_peer_last_sync(conn: sqlite3.Connection, peer_id: str) -> str:
    if not peer_id:
        return ""
    row = conn.execute(
        "SELECT last_sync_at FROM sync_state WHERE peer_id = ?", (peer_id,)
    ).fetchone()
    return normalize_ts(row[0]) if row and row[0] else ""


def export_meta(
    db_path: Path,
    data_dir: Path,
    device_id: str | None = None,
    device_name: str | None = None,
) -> dict[str, Any]:
    """Export compact metadata (sections, favorites, rates, templates, tombstones, media manifest)."""
    dev_id = device_id or get_or_create_device_id(db_path)
    dev_name = device_name or f"{platform.node() or 'Desktop'} ({platform.system()})"

    conn = _open_sqlite(db_path)
    try:
        ensure_sync_schema_sqlite(conn)
        sec_rows = conn.execute("SELECT * FROM forum_sections ORDER BY id").fetchall()
        sec_id_to_uuid = {r["id"]: r["sync_uuid"] for r in sec_rows}
        sections = [
            {
                "sync_uuid": r["sync_uuid"],
                "parent_sync_uuid": sec_id_to_uuid.get(r["parent_id"]) if r["parent_id"] else None,
                "name": r["name"],
                "description": r["description"] or "",
                "accepts_notes": bool(r["accepts_notes"]),
                "icon": r["icon"] or "📁",
                "sort_order": int(r["sort_order"] or 0),
                "is_mandatory": bool(r["is_mandatory"]),
                "created_at": normalize_ts(r["created_at"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in sec_rows
        ]

        # Only map note IDs referenced by favorite_list_items (avoids loading 200k rows!)
        fav_rows = conn.execute("SELECT * FROM favorite_lists ORDER BY id").fetchall()
        fav_id_to_uuid = {r["id"]: r["sync_uuid"] for r in fav_rows}
        favorite_lists = []
        for r in fav_rows:
            item_rows = conn.execute(
                """SELECT fi.sort_order, fi.created_at, n.sync_uuid AS note_sync_uuid
                   FROM favorite_list_items fi
                   JOIN notes n ON n.id = fi.note_id
                   WHERE fi.list_id = ?
                   ORDER BY fi.sort_order, fi.id""",
                (r["id"],),
            ).fetchall()
            favorite_lists.append(
                {
                    "sync_uuid": r["sync_uuid"],
                    "parent_sync_uuid": fav_id_to_uuid.get(r["parent_id"]) if r["parent_id"] else None,
                    "node_kind": r["node_kind"] or "page",
                    "name": r["name"],
                    "icon": r["icon"] or "📄",
                    "description": r["description"] or "",
                    "sort_order": int(r["sort_order"] or 0),
                    "created_at": normalize_ts(r["created_at"]),
                    "updated_at": normalize_ts(r["updated_at"]),
                    "items": [
                        {
                            "note_sync_uuid": it["note_sync_uuid"],
                            "sort_order": int(it["sort_order"] or 0),
                            "created_at": normalize_ts(it["created_at"]),
                        }
                        for it in item_rows
                        if it["note_sync_uuid"]
                    ],
                }
            )

        currency_rates = [
            {
                "code": r["code"],
                "rate_to_usd": float(r["rate_to_usd"]),
                "is_manual": bool(r["is_manual"]),
                "updated_at": normalize_ts(r["updated_at"]),
            }
            for r in conn.execute("SELECT * FROM currency_rates").fetchall()
        ]
        bio_templates = [
            {
                "sync_uuid": r["sync_uuid"],
                "name": r["name"],
                "domain": r["domain"] or "research",
                "fields_json": r["fields_json"] or "[]",
                "created_at": normalize_ts(r["created_at"]),
            }
            for r in conn.execute("SELECT * FROM bio_templates").fetchall()
        ]
        tombstones = [
            {
                "entity_table": r["entity_table"],
                "sync_uuid": r["sync_uuid"],
                "deleted_at": normalize_ts(r["deleted_at"]),
            }
            for r in conn.execute("SELECT entity_table, sync_uuid, deleted_at FROM sync_tombstones").fetchall()
        ]
        notes_count = int(conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])

        return {
            "protocol_version": SYNC_PROTOCOL_VERSION,
            "sync_v2": True,
            "device_id": dev_id,
            "device_name": dev_name,
            "exported_at": utc_now_iso(),
            "notes_count": notes_count,
            "forum_sections": sections,
            "favorite_lists": favorite_lists,
            "currency_rates": currency_rates,
            "bio_templates": bio_templates,
            "tombstones": tombstones,
            "media_manifest": build_media_manifest(data_dir),
        }
    finally:
        conn.close()


def _iter_desktop_chunks(
    db_path: Path,
    *,
    since: str = "",
    note_batch: int = 2500,
    child_batch: int = 5000,
):
    """Yield compact chunks of notes, comments, images, audio, and links filtered by `since`."""
    conn = _open_sqlite(db_path)
    try:
        sec_id_to_uuid = {
            r[0]: r[1] for r in conn.execute("SELECT id, sync_uuid FROM forum_sections").fetchall()
        }
        since_dt = _parse_ts(since) if since else None

        # Only build full note_id_to_uuid lazily if any non-simple note exists
        non_simple_count = int(
            conn.execute("SELECT COUNT(*) FROM notes WHERE LOWER(COALESCE(note_type, 'simple')) != 'simple'").fetchone()[0]
        )
        note_id_to_uuid: dict[int, str] = {}
        if non_simple_count > 0:
            note_id_to_uuid = {
                r[0]: r[1] for r in conn.execute("SELECT id, sync_uuid FROM notes").fetchall()
            }

        # 1. Notes in chunks using keyset pagination (WHERE id > last_id) — O(1) per page even at 200K!
        last_id = 0
        while True:
            rows = conn.execute(
                "SELECT * FROM notes WHERE id > ? ORDER BY id ASC LIMIT ?",
                (last_id, note_batch),
            ).fetchall()
            if not rows:
                break
            last_id = int(rows[-1]["id"])
            items = []
            for r in rows:
                upd = normalize_ts(r["updated_at"] or r["created_at"])
                if since_dt is not None and _parse_ts(upd) <= since_dt:
                    continue
                ntype = (r["note_type"] or "simple").strip().lower()
                profile = (
                    _export_note_profile(conn, r["id"], ntype, note_id_to_uuid)
                    if ntype != "simple"
                    else None
                )
                items.append(
                    {
                        "sync_uuid": r["sync_uuid"],
                        "section_sync_uuid": sec_id_to_uuid.get(r["section_id"]) if r["section_id"] else None,
                        "note_type": ntype,
                        "icon": r["icon"] or "📝",
                        "body": r["body"] or "",
                        "tags": r["tags"] or "",
                        "is_pinned": bool(r["is_pinned"]),
                        "created_at": normalize_ts(r["created_at"]),
                        "updated_at": upd,
                        "profile": profile,
                    }
                )
            if items:
                yield "notes", items

        # 2. Comments in chunks
        last_id = 0
        while True:
            rows = conn.execute(
                """SELECT c.*, n.sync_uuid AS note_sync_uuid
                   FROM note_comments c
                   JOIN notes n ON n.id = c.note_id
                   WHERE c.id > ? ORDER BY c.id ASC LIMIT ?""",
                (last_id, child_batch),
            ).fetchall()
            if not rows:
                break
            last_id = int(rows[-1]["id"])
            items = []
            for r in rows:
                upd = normalize_ts(r["updated_at"] or r["created_at"])
                if since_dt is not None and _parse_ts(upd) <= since_dt:
                    continue
                items.append(
                    {
                        "sync_uuid": r["sync_uuid"],
                        "note_sync_uuid": r["note_sync_uuid"],
                        "icon": r["icon"] or "💬",
                        "body": r["body"] or "",
                        "created_at": normalize_ts(r["created_at"]),
                        "updated_at": upd,
                    }
                )
            if items:
                yield "note_comments", items

        # 3. Images in chunks
        last_id = 0
        while True:
            rows = conn.execute(
                """SELECT i.*, n.sync_uuid AS note_sync_uuid
                   FROM note_images i
                   JOIN notes n ON n.id = i.note_id
                   WHERE i.id > ? ORDER BY i.id ASC LIMIT ?""",
                (last_id, child_batch),
            ).fetchall()
            if not rows:
                break
            last_id = int(rows[-1]["id"])
            items = []
            for r in rows:
                cre = normalize_ts(r["created_at"])
                if since_dt is not None and _parse_ts(cre) <= since_dt:
                    continue
                items.append(
                    {
                        "sync_uuid": r["sync_uuid"],
                        "note_sync_uuid": r["note_sync_uuid"],
                        "filename": r["filename"],
                        "caption": r["caption"] or "",
                        "people": r["people"] or "",
                        "objects": r["objects"] or "",
                        "actions": r["actions"] or "",
                        "object_properties": r["object_properties"] or "",
                        "sort_order": int(r["sort_order"] or 0),
                        "created_at": cre,
                    }
                )
            if items:
                yield "note_images", items

        # 4. Audio attachments in chunks
        last_id = 0
        while True:
            rows = conn.execute(
                """SELECT a.*, n.sync_uuid AS note_sync_uuid, c.sync_uuid AS comment_sync_uuid
                   FROM audio_attachments a
                   JOIN notes n ON n.id = a.note_id
                   LEFT JOIN note_comments c ON c.id = a.comment_id
                   WHERE a.id > ? ORDER BY a.id ASC LIMIT ?""",
                (last_id, child_batch),
            ).fetchall()
            if not rows:
                break
            last_id = int(rows[-1]["id"])
            items = []
            for r in rows:
                cre = normalize_ts(r["created_at"])
                if since_dt is not None and _parse_ts(cre) <= since_dt:
                    continue
                items.append(
                    {
                        "sync_uuid": r["sync_uuid"],
                        "note_sync_uuid": r["note_sync_uuid"],
                        "comment_sync_uuid": r["comment_sync_uuid"],
                        "filename": r["filename"],
                        "title": r["title"] or "",
                        "icon": (r["icon"] if "icon" in r.keys() else "") or "",
                        "duration_ms": int(r["duration_ms"] or 0),
                        "created_at": cre,
                    }
                )
            if items:
                yield "audio_attachments", items

        # 5. Compound note links in chunks
        last_id = 0
        while True:
            rows = conn.execute(
                """SELECT l.*, ns.sync_uuid AS src_uuid, nt.sync_uuid AS tgt_uuid
                   FROM compound_note_links l
                   JOIN notes ns ON ns.id = l.source_note_id
                   JOIN notes nt ON nt.id = l.target_note_id
                   WHERE l.id > ? ORDER BY l.id ASC LIMIT ?""",
                (last_id, child_batch),
            ).fetchall()
            if not rows:
                break
            last_id = int(rows[-1]["id"])
            items = []
            for r in rows:
                cre = normalize_ts(r["created_at"])
                if since_dt is not None and _parse_ts(cre) <= since_dt:
                    continue
                items.append(
                    {
                        "source_note_sync_uuid": r["src_uuid"],
                        "target_note_sync_uuid": r["tgt_uuid"],
                        "relation_label": r["relation_label"] or "related",
                        "created_at": cre,
                    }
                )
            if items:
                yield "compound_note_links", items
    finally:
        conn.close()


def _http_stream_upload_file(host: str, port: int, path_with_query: str, src: Path, timeout: int = 300) -> dict[str, Any]:
    """Stream a large file (e.g. 160MB SQLite DB) over loopback USB without loading into RAM."""
    size = src.stat().st_size
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.putrequest("POST", path_with_query)
        conn.putheader("Content-Type", "application/octet-stream")
        conn.putheader("Content-Length", str(size))
        conn.endheaders()
        with src.open("rb") as f:
            while True:
                chunk = f.read(262144)  # 256 KB chunks
                if not chunk:
                    break
                conn.send(chunk)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        if resp.status >= 400:
            raise RuntimeError(f"HTTP {resp.status} during fast-seed upload: {body}")
        return json.loads(body) if body.strip() else {"ok": True}
    finally:
        conn.close()


def _sync_via_adb_v2(
    db_path: Path,
    data_dir: Path,
    base: str,
    remote_meta: dict[str, Any],
    *,
    port: int = DEFAULT_USB_SYNC_PORT,
    progress_cb=None,
) -> SyncReport:
    """Protocol v2 Chunked Batch + Delta USB Sync (scales effortlessly to 200,000+ notes)."""
    ensure_sync_schema(db_path)
    dev_id = get_or_create_device_id(db_path)
    peer_id = str(remote_meta.get("device_id", ""))
    peer_name = str(remote_meta.get("device_name", ""))

    # Determine delta cursor `since`: only use delta when BOTH sides remember each other
    conn = _open_sqlite(db_path)
    try:
        desktop_last_sync = _get_peer_last_sync(conn, peer_id)
    finally:
        conn.close()
    mobile_last_sync = normalize_ts(remote_meta.get("peer_last_sync_at") or "")
    # Use the older of the two cursors (or full sync if either side has never synced with the other)
    if desktop_last_sync and mobile_last_sync:
        since = desktop_last_sync if not ts_is_newer(desktop_last_sync, mobile_last_sync) else mobile_last_sync
    else:
        since = ""

    if progress_cb:
        progress_cb(f"Protocol v2 ({'Delta since ' + since if since else 'Initial Full Chunked Sync'})")

    # 1. Pull remote delta chunks from mobile & assemble remote delta snapshot (mobile changes are small/chunked)
    remote_payload = dict(remote_meta)
    for tbl in ("notes", "note_comments", "note_images", "audio_attachments", "compound_note_links"):
        collected: list[dict[str, Any]] = []
        last_id = 0
        while True:
            q = urllib.parse.urlencode({"table": tbl, "since": since, "after_id": last_id, "limit": 2500})
            resp = _http_json(f"{base}/api/v2/chunk?{q}", timeout=120)
            batch = resp.get("items", [])
            collected.extend(batch)
            if not resp.get("has_more"):
                break
            last_id = int(resp.get("last_id", 0))
        remote_payload[tbl] = collected

    # 2. Merge mobile changes into desktop DB (with automatic pre-sync backup)
    report = merge_snapshot(db_path, data_dir, remote_payload, create_backup=True)

    # 3. Pull missing media from mobile -> desktop
    local_manifest = build_media_manifest(data_dir)
    remote_manifest = remote_meta.get("media_manifest", {})
    for rel_path, meta in remote_manifest.items():
        if local_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
            continue
        dest = _safe_media_path(data_dir, rel_path)
        q = urllib.parse.urlencode({"path": rel_path})
        _http_download_file(f"{base}/api/v1/media?{q}", dest)
        report.media_pulled += 1

    # 4. Push desktop database to mobile:
    #    - Fast-Seed path: if initial sync (no `since` cursor) and > 5,000 notes, checkpoint WAL and
    #      stream the merged SQLite file directly (~10s for 200,000 notes!) then switch to Delta Sync.
    #    - Otherwise: stream chunked JSON batches (2,500 notes / batch).
    desktop_meta = export_meta(db_path, data_dir, device_id=dev_id)
    total_notes = desktop_meta.get("notes_count", 0)
    sync_ts = utc_now_iso()

    if not since and total_notes > 5000:
        if progress_cb:
            progress_cb(f"Binary SQLite Fast-Seed ({total_notes:,} notes, {db_path.stat().st_size / (1024*1024):.1f} MB)...")
        conn = _open_sqlite(db_path)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO sync_state (peer_id, peer_name, last_sync_at, last_summary) VALUES (?, ?, ?, ?)",
                (peer_id, peer_name, sync_ts, json.dumps(report.to_dict(), ensure_ascii=False)),
            )
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()

        q = urllib.parse.urlencode({
            "peer_id": dev_id,
            "peer_name": desktop_meta.get("device_name", "Desktop"),
            "sync_at": sync_ts,
        })
        _http_stream_upload_file("127.0.0.1", port, f"/api/v2/replace-db?{q}", db_path, timeout=300)

        # Push missing media desktop -> mobile
        desktop_manifest = desktop_meta.get("media_manifest", {})
        for rel_path, meta in desktop_manifest.items():
            if remote_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
                continue
            src = _safe_media_path(data_dir, rel_path)
            if src.is_file():
                qm = urllib.parse.urlencode({"path": rel_path})
                _http_upload_file(f"{base}/api/v1/media?{qm}", src)
                report.media_pushed += 1
        return report

    _http_json(f"{base}/api/v2/merge-meta", desktop_meta, timeout=120)

    # 5. Stream desktop chunks (notes, comments, images, audio, links) to mobile in batches!
    pushed_notes = 0
    for tbl, items in _iter_desktop_chunks(db_path, since=since, note_batch=2500, child_batch=5000):
        _http_json(f"{base}/api/v2/merge-chunk", {"table": tbl, "items": items}, timeout=180)
        if tbl == "notes":
            pushed_notes += len(items)
            if progress_cb:
                progress_cb(f"Pushed notes: {pushed_notes:,} / {total_notes:,}")

    # 6. Push missing media desktop -> mobile
    desktop_manifest = desktop_meta.get("media_manifest", {})
    for rel_path, meta in desktop_manifest.items():
        if remote_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
            continue
        src = _safe_media_path(data_dir, rel_path)
        if src.is_file():
            q = urllib.parse.urlencode({"path": rel_path})
            _http_upload_file(f"{base}/api/v1/media?{q}", src)
            report.media_pushed += 1

    # 7. Commit sync on mobile (applies tombstones, saves peer sync_state, refreshes UI)
    _http_json(
        f"{base}/api/v2/commit-sync",
        {
            "peer_id": dev_id,
            "peer_name": desktop_meta.get("device_name", "Desktop"),
            "sync_at": sync_ts,
            "favorite_lists": desktop_meta.get("favorite_lists", []),
            "tombstones": desktop_meta.get("tombstones", []),
        },
        timeout=120,
    )

    # Update desktop sync_state with identical sync_ts
    conn = _open_sqlite(db_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO sync_state (peer_id, peer_name, last_sync_at, last_summary) VALUES (?, ?, ?, ?)",
            (peer_id, peer_name, sync_ts, json.dumps(report.to_dict(), ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()

    return report


def sync_via_adb(
    db_path: Path,
    data_dir: Path,
    *,
    serial: str | None = None,
    port: int = DEFAULT_USB_SYNC_PORT,
    progress_cb=None,
) -> SyncReport:
    """Perform a full two-way DB + incremental media sync with mobile app over USB ADB tunnel."""
    adb = find_adb_binary()
    devices = [d for d in list_adb_devices() if d["state"] == "device"]
    if not devices:
        raise RuntimeError("No authorized USB Android/HarmonyOS device detected via adb.")
    target_serial = serial or devices[0]["serial"]

    subprocess.run(
        [adb, "-s", target_serial, "forward", f"tcp:{port}", f"tcp:{port}"],
        capture_output=True, text=True, check=True, timeout=15,
    )

    base = f"http://127.0.0.1:{port}"
    dev_id = get_or_create_device_id(db_path)

    # Try Protocol v2 (Chunked Batch + Delta Sync) first
    try:
        q = urllib.parse.urlencode({"peer_id": dev_id})
        remote_meta = _http_json(f"{base}/api/v2/meta?{q}", timeout=60)
        if remote_meta.get("sync_v2"):
            return _sync_via_adb_v2(db_path, data_dir, base, remote_meta, port=port, progress_cb=progress_cb)
    except urllib.error.HTTPError as he:
        if he.code != 404:
            raise
    except (urllib.error.URLError, socket.error) as exc:
        raise RuntimeError(
            "Connected device did not respond on USB sync port. "
            "Open MOUSSAHAMDI Notebook Mobile -> USB Sync and enable 'Receive USB Sync'."
        ) from exc

    # Fallback to Protocol v1 single-shot snapshot
    remote_snapshot = _http_json(f"{base}/api/v1/snapshot")
    report = merge_snapshot(db_path, data_dir, remote_snapshot, create_backup=True)

    local_manifest = build_media_manifest(data_dir)
    remote_manifest = remote_snapshot.get("media_manifest", {})
    for rel_path, meta in remote_manifest.items():
        if local_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
            continue
        dest = _safe_media_path(data_dir, rel_path)
        q = urllib.parse.urlencode({"path": rel_path})
        _http_download_file(f"{base}/api/v1/media?{q}", dest)
        report.media_pulled += 1

    desktop_snapshot = export_snapshot(db_path, data_dir)
    _http_json(f"{base}/api/v1/merge", desktop_snapshot)

    desktop_manifest = desktop_snapshot.get("media_manifest", {})
    for rel_path, meta in desktop_manifest.items():
        if remote_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
            continue
        src = _safe_media_path(data_dir, rel_path)
        if src.is_file():
            q = urllib.parse.urlencode({"path": rel_path})
            _http_upload_file(f"{base}/api/v1/media?{q}", src)
            report.media_pushed += 1

    return report


# ----------------------------------------------------------------------------
# Transport 2: Shared USB / MTP Folder Sync (No Developer Options Needed)
# ----------------------------------------------------------------------------

def sync_with_folder(db_path: Path, data_dir: Path, sync_dir: Path) -> SyncReport:
    """Two-way sync using a shared USB/MTP folder containing `snapshot.json` and `media/`."""
    sync_dir = sync_dir.expanduser().resolve()
    sync_dir.mkdir(parents=True, exist_ok=True)
    bundle_media = sync_dir / "media"
    bundle_media.mkdir(parents=True, exist_ok=True)

    snap_file = sync_dir / "snapshot.json"
    if snap_file.is_file():
        remote_snapshot = json.loads(snap_file.read_text(encoding="utf-8"))
        report = merge_snapshot(db_path, data_dir, remote_snapshot, create_backup=True)
        # Pull missing media from bundle_media -> data_dir
        local_manifest = build_media_manifest(data_dir)
        for rel_path, meta in remote_snapshot.get("media_manifest", {}).items():
            if local_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
                continue
            src = _safe_media_path(bundle_media, rel_path)
            if src.is_file():
                dest = _safe_media_path(data_dir, rel_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                report.media_pulled += 1
    else:
        ensure_sync_schema(db_path)
        report = SyncReport(peer_id="usb-folder", peer_name=sync_dir.name)

    # Export updated merged snapshot -> sync_dir/snapshot.json + push missing media
    desktop_snapshot = export_snapshot(db_path, data_dir)
    bundle_manifest = build_media_manifest(bundle_media)
    for rel_path, meta in desktop_snapshot.get("media_manifest", {}).items():
        if bundle_manifest.get(rel_path, {}).get("sha256") == meta.get("sha256"):
            continue
        src = _safe_media_path(data_dir, rel_path)
        if src.is_file():
            dest = _safe_media_path(bundle_media, rel_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            report.media_pushed += 1

    tmp_snap = sync_dir / "snapshot.json.tmp"
    tmp_snap.write_text(json.dumps(desktop_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_snap.replace(snap_file)
    return report


def _resolve_db_and_dir(db_arg: str | None) -> tuple[Path, Path]:
    if db_arg:
        p = Path(db_arg).expanduser().resolve()
        return p, p.parent
    d = get_data_dir()
    return d / "notebook.db", d


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MOUSSAHAMDI Notebook USB Sync CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="List connected USB Android/HarmonyOS devices via ADB")

    p_adb = sub.add_parser("sync-adb", help="Two-way USB sync over ADB cable")
    p_adb.add_argument("--db", default=None, help="Path to desktop notebook.db")
    p_adb.add_argument("--serial", default=None, help="ADB device serial")
    p_adb.add_argument("--port", type=int, default=DEFAULT_USB_SYNC_PORT)

    p_fld = sub.add_parser("sync-folder", help="Two-way sync with a USB/MTP folder")
    p_fld.add_argument("folder", help="Path to shared USB/MTP sync folder")
    p_fld.add_argument("--db", default=None, help="Path to desktop notebook.db")

    args = parser.parse_args(argv)
    if args.cmd == "devices":
        print(json.dumps(list_adb_devices(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "sync-adb":
        db_path, data_dir = _resolve_db_and_dir(args.db)
        rep = sync_via_adb(
            db_path,
            data_dir,
            serial=args.serial,
            port=args.port,
            progress_cb=lambda m: print(m, file=sys.stderr, flush=True),
        )
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "sync-folder":
        db_path, data_dir = _resolve_db_and_dir(args.db)
        rep = sync_with_folder(db_path, data_dir, Path(args.folder))
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
