"""High-level NoteService orchestrating sections, 13 note types, search, export, and specialized services."""

from __future__ import annotations

import csv
import io
import json
import math
import shutil
import textwrap
import urllib.request
import uuid
import wave
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

from sqlalchemy import Integer, String, Text, and_, cast, func, or_, select, union_all

from notebook_app.core.database import DatabaseManager
from notebook_app.core.voice_icons import fallback_voice_icon, pick_random_voice_icon
from notebook_app.models import (
    AppointmentProfile,
    AppSetting,
    AudioAttachment,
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
)
from notebook_app.services.currency_service import CurrencyService, DEFAULT_CURRENCY_RATES
from notebook_app.services.media_hub_service import MediaHubService
from notebook_app.services.unit_service import UnitService
from notebook_app.services.validators import (
    COMPOUND_TITLE_MAX_WORDS,
    COVER_PRESETS,
    WINDOW_PATTERNS,
    DEFAULT_BIO_TEMPLATES,
    DEFAULT_PAGE_SIZE,
    IMAGE_CAPTION_MAX_WORDS,
    MAX_IMAGES_PER_NOTE,
    NOTE_MAX_WORDS,
    NOTE_MIN_WORDS,
    SECTION_LIST_EXCERPT_WORDS,
    SUPPORTED_CALENDAR_VIEWS,
    SUPPORTED_ENV_KINDS,
    SUPPORTED_METER_TYPES,
    SUPPORTED_NOTE_TYPES,
    SUPPORTED_SHAPES_3D,
    _parse_iso_dt,
    _safe_opt_float,
    _to_minutes,
    clamp_caption_5_words,
    compute_bio_stats,
    compute_engineering_metrics,
    compute_location_metrics,
    compute_meter_metrics,
    count_words,
    first_n_words,
    format_offset_minutes,
    normalize_bookmark_url,
    normalize_rectangle_points,
    normalize_tags,
    parse_copied_coordinates,
    split_tags,
    strip_forum_markup,
    validate_appointment_payload,
    validate_bio_payload,
    validate_bookmark_payload,
    validate_citation_payload,
    validate_comparison_payload,
    validate_contact_payload,
    validate_engineering_payload,
    validate_environment_payload,
    validate_location_payload,
    validate_meter_payload,
    validate_note_body,
    validate_procedure_payload,
    validate_product_payload,
)
from notebook_app.services.weather_service import WeatherService, assess_water_suitability, fetch_weather_for_coords


# ----------------------------------------------------------------------------
# Query helpers (v1.3.1 performance pass)
# ----------------------------------------------------------------------------
_IN_CHUNK = 800            # max ids per `IN (...)` (SQLite variable limit safety)
_CANDIDATE_CAP = 20000     # max rows examined by Python-side verification of text search
SEARCH_RESULT_LIMIT = 300  # max result cards/tiles the search dialog builds

# (profile model, [(child model, fk attribute name), ...]) — every table whose text feeds search blobs.
_PROFILE_SEARCH_SOURCES = (
    (ContactProfile, ((ContactPhone, "contact_id"), (ContactWebsite, "contact_id"))),
    (LocationProfile, ((LocationPoint, "location_id"),)),
    (BookmarkProfile, ()),
    (CitationProfile, ((CitationCustomDetail, "citation_id"),)),
    (ProcedureProfile, ((ProcedureIngredient, "procedure_id"), (ProcedureStep, "procedure_id"))),
    (AppointmentProfile, ()),
    (MeterProfile, ((MeterReading, "meter_id"),)),
    (ProductProfile, ((ProductPrice, "product_id"), (ProductSpec, "product_id"))),
    (ComparisonProfile, ((ComparisonItem, "comparison_id"), (ComparisonRow, "comparison_id"))),
    (EnvironmentProfile, ()),
    (BioProfile, ()),
    (EngineeringProfile, ()),
)
# Profiles whose search blob also contains the *title of another note* they point to.
_PROFILE_LINK_COLUMNS = (
    (AppointmentProfile, "linked_note_id"),
    (LocationProfile, "contact_note_id"),
    (EnvironmentProfile, "location_note_id"),
    (BioProfile, "location_note_id"),
    (BioProfile, "env_note_id"),
    (BioProfile, "procedure_note_id"),
)


class _ResultList(list):
    """A plain list of rows that also remembers how many matches existed before the display cap."""

    total: int = 0


class _NoteLookup:
    """Mapping-like view over notes that fetches rows lazily by primary key.

    Replaces the old `{id: Note}` dict that forced every loader to read the whole notes table.
    """

    def __init__(self, s, seed=()):
        self._s = s
        self._rows: dict[int, Note | None] = {int(n.id): n for n in seed}

    def prefetch(self, ids) -> None:
        need = sorted({int(i) for i in ids if i is not None} - set(self._rows))
        for i in range(0, len(need), _IN_CHUNK):
            chunk = need[i:i + _IN_CHUNK]
            for n in self._s.scalars(select(Note).where(Note.id.in_(chunk))).all():
                self._rows[int(n.id)] = n
            for cid in chunk:
                self._rows.setdefault(cid, None)

    def __contains__(self, key) -> bool:
        k = int(key)
        if k not in self._rows:
            self.prefetch([k])
        return self._rows.get(k) is not None

    def __getitem__(self, key) -> Note:
        k = int(key)
        if k not in self._rows:
            self.prefetch([k])
        n = self._rows.get(k)
        if n is None:
            raise KeyError(k)
        return n


def _like_escape(token: str) -> str:
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _needs_unicode_fold(token: str) -> bool:
    """True when the token holds a non-ASCII *cased* letter (é, Ü, Я …). SQLite's LIKE only folds ASCII."""
    return any(ord(ch) > 127 and ch.isalpha() and ch.lower() != ch.upper() for ch in token)


def _text_match(col, token: str):
    """Case-insensitive 'contains' predicate evaluated inside SQLite (C speed, no ORM objects)."""
    pat = f"%{_like_escape(token.lower())}%"
    if _needs_unicode_fold(token):
        return func.py_lower(col).like(pat, escape="\\")
    return col.like(pat, escape="\\")


def _text_columns(model):
    return [c for c in model.__table__.columns if not c.primary_key and not c.foreign_keys]



class NoteService:
    """High-level domain service for MOUSSAHAMDI Notebook 1.8.5 Gold."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.currency = CurrencyService(db)
        self.units = UnitService()
        self.weather = WeatherService()
        self.media_hub = MediaHubService(self)

    @staticmethod
    def _format_ts(dt: datetime | None) -> str:
        if dt is None:
            return ""
        if isinstance(dt, str):
            return dt[:16].replace("T", " ")
        return dt.strftime("%Y-%m-%d %H:%M")

    @staticmethod
    def _dt_sort_key(dt: Any) -> float:
        """Timezone-safe sortable epoch key for mixed naive/aware SQLite datetimes."""
        if dt is None:
            return 0.0
        if isinstance(dt, str):
            s = dt.strip().replace(" ", "T")
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(s)
            except ValueError:
                return 0.0
        if isinstance(dt, datetime):
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            try:
                return dt.timestamp()
            except (OSError, OverflowError, ValueError):
                return 0.0
        return 0.0

    # ------------------------------------------------------------------
    # Cover Banner Settings
    # ------------------------------------------------------------------
    def get_cover_config(self) -> dict[str, str]:
        mode = self.get_setting("cover_mode", "preset")
        preset = self.get_setting("cover_preset", "emerald_grid")
        if preset not in COVER_PRESETS:
            preset = "emerald_grid"
        custom_fn = self.get_setting("cover_custom_file", "")
        custom_path = str(self.db.covers_dir / custom_fn) if custom_fn else ""
        if mode == "custom" and (not custom_fn or not Path(custom_path).exists()):
            mode = "preset"
        return {"mode": mode, "preset": preset, "custom_path": custom_path}

    def set_cover_preset(self, preset_key: str) -> dict[str, str]:
        if preset_key not in COVER_PRESETS:
            preset_key = "emerald_grid"
        self.set_setting("cover_mode", "preset")
        self.set_setting("cover_preset", preset_key)
        return self.get_cover_config()

    def set_custom_cover(self, source_path: str | Path) -> dict[str, str]:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("COVER_FILE_NOT_FOUND")
        old_fn = self.get_setting("cover_custom_file", "")
        ext = src.suffix.lower() or ".png"
        fn = f"cover_{uuid.uuid4().hex[:10]}{ext}"
        dst = self.db.covers_dir / fn
        shutil.copy2(src, dst)
        self.set_setting("cover_mode", "custom")
        self.set_setting("cover_custom_file", fn)
        if old_fn and old_fn != fn:
            try:
                (self.db.covers_dir / old_fn).unlink(missing_ok=True)
            except OSError:
                pass
        return self.get_cover_config()

    # ------------------------------------------------------------------
    # Full-Window Background Pattern Settings
    # ------------------------------------------------------------------
    def get_pattern_config(self) -> dict[str, str]:
        mode = self.get_setting("window_pattern_mode", "preset")
        preset = self.get_setting("window_pattern_preset", "geometric")
        if preset not in WINDOW_PATTERNS:
            preset = "geometric"
        custom_fn = self.get_setting("window_pattern_custom_file", "")
        custom_path = str(self.db.covers_dir / custom_fn) if custom_fn else ""
        if mode == "custom" and (not custom_fn or not Path(custom_path).exists()):
            mode = "preset"
        return {"mode": mode, "preset": preset, "custom_path": custom_path}

    def set_pattern_preset(self, preset_key: str) -> dict[str, str]:
        if preset_key not in WINDOW_PATTERNS:
            preset_key = "geometric"
        self.set_setting("window_pattern_mode", "preset")
        self.set_setting("window_pattern_preset", preset_key)
        return self.get_pattern_config()

    def set_custom_pattern(self, source_path: str | Path) -> dict[str, str]:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("PATTERN_FILE_NOT_FOUND")
        old_fn = self.get_setting("window_pattern_custom_file", "")
        ext = src.suffix.lower() or ".png"
        fn = f"pattern_{uuid.uuid4().hex[:10]}{ext}"
        dst = self.db.covers_dir / fn
        shutil.copy2(src, dst)
        self.set_setting("window_pattern_mode", "custom")
        self.set_setting("window_pattern_custom_file", fn)
        if old_fn and old_fn != fn:
            try:
                (self.db.covers_dir / old_fn).unlink(missing_ok=True)
            except OSError:
                pass
        return self.get_pattern_config()

    # ------------------------------------------------------------------
    # Images Management (Max 2 per Note, 5-word caption)
    # ------------------------------------------------------------------
    def _normalize_image_specs(self, image_paths: list[Any] | None) -> list[dict[str, str]] | None:
        if image_paths is None:
            return None
        specs: list[dict[str, str]] = []
        for item in image_paths:
            if len(specs) >= MAX_IMAGES_PER_NOTE:
                break
            if isinstance(item, (str, Path)):
                p = str(item).strip()
                if p:
                    specs.append({"path": p, "caption": "", "people": "", "objects": "", "actions": "", "object_properties": ""})
            elif isinstance(item, dict):
                p = str(item.get("path") or item.get("filename") or "").strip()
                if p:
                    specs.append({
                        "path": p,
                        "caption": clamp_caption_5_words(str(item.get("caption") or "")),
                        "people": str(item.get("people") or "").strip(),
                        "objects": str(item.get("objects") or "").strip(),
                        "actions": str(item.get("actions") or "").strip(),
                        "object_properties": str(item.get("object_properties") or "").strip(),
                    })
        return specs

    def _store_image_file(self, raw_path: str) -> tuple[str, bool]:
        p = Path(raw_path).expanduser()
        img_dir_res = self.db.images_dir.resolve()
        try:
            if p.exists() and p.is_file() and p.resolve().parent == img_dir_res:
                return p.name, False
        except OSError:
            pass
        if not p.is_absolute() and p.name == raw_path:
            cand = self.db.images_dir / p.name
            if cand.exists() and cand.is_file():
                return p.name, False
        if p.exists() and p.is_file():
            ext = p.suffix.lower() or ".png"
            fn = f"img_{uuid.uuid4().hex[:12]}{ext}"
            shutil.copy2(p, self.db.images_dir / fn)
            return fn, True
        raise ValueError("IMAGE_FILE_NOT_FOUND")

    def _cleanup_orphan_image_file(self, filename: str) -> None:
        if not filename:
            return
        with self.db.session() as s:
            still_used = s.scalar(select(NoteImage.id).where(NoteImage.filename == filename).limit(1))
        if still_used is None:
            target = self.db.images_dir / filename
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass

    def _cleanup_orphan_audio_file(self, filename: str) -> None:
        if not filename:
            return
        with self.db.session() as s:
            still_used = s.scalar(select(AudioAttachment.id).where(AudioAttachment.filename == filename).limit(1))
        if still_used is None:
            target = self.db.audio_dir / filename
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass

    def _sync_note_images(self, s, note_id: int, specs: list[dict[str, str]]) -> tuple[list[str], list[str]]:
        old_rows = s.scalars(select(NoteImage).where(NoteImage.note_id == int(note_id))).all()
        old_names = {r.filename for r in old_rows}
        for r in old_rows:
            s.delete(r)
        s.flush()
        new_names: set[str] = set()
        newly_created: list[str] = []
        for idx, sp in enumerate(specs[:MAX_IMAGES_PER_NOTE]):
            fn, created = self._store_image_file(sp["path"])
            new_names.add(fn)
            if created:
                newly_created.append(fn)
            s.add(
                NoteImage(
                    note_id=int(note_id),
                    filename=fn,
                    caption=clamp_caption_5_words(sp.get("caption", "")),
                    people=sp.get("people", ""),
                    objects=sp.get("objects", ""),
                    actions=sp.get("actions", ""),
                    object_properties=sp.get("object_properties", ""),
                    sort_order=idx,
                )
            )
        s.flush()
        removed = list(old_names - new_names)
        return removed, newly_created

    def _serialize_image(self, im: NoteImage) -> dict[str, Any]:
        full_p = self.db.images_dir / im.filename
        meta_parts = [im.caption or "", im.people or "", im.objects or "", im.actions or "", im.object_properties or ""]
        return {
            "id": int(im.id),
            "note_id": int(im.note_id),
            "filename": im.filename,
            "path": str(full_p),
            "export_rel_path": f"images/{im.filename}",
            "caption": im.caption or "",
            "people": im.people or "",
            "objects": im.objects or "",
            "actions": im.actions or "",
            "object_properties": im.object_properties or "",
            "descriptor_summary": " • ".join(x for x in meta_parts if x.strip()),
        }

    def _serialize_comment(self, c: NoteComment, audio_attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return {
            "id": int(c.id),
            "note_id": int(c.note_id),
            "icon": c.icon or "💬",
            "body": c.body,
            "audio_attachments": audio_attachments or [],
            "updated_at": self._format_ts(c.updated_at or c.created_at),
        }

    def _pick_fresh_voice_icon(self, session) -> str:
        """Choose a random distinctive voice icon avoiding the most recent 12 clips."""
        recent = [
            ic
            for ic in session.scalars(
                select(AudioAttachment.icon)
                .where(AudioAttachment.icon != "")
                .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
                .limit(12)
            ).all()
            if ic
        ]
        return pick_random_voice_icon(avoid=recent)

    def _serialize_audio(self, a: AudioAttachment) -> dict[str, Any]:
        full_p = self.db.audio_dir / a.filename
        icon = (getattr(a, "icon", "") or "").strip() or fallback_voice_icon(a.id or a.filename)
        return {
            "id": int(a.id),
            "note_id": int(a.note_id),
            "comment_id": int(a.comment_id) if a.comment_id is not None else None,
            "filename": a.filename,
            "path": str(full_p),
            "title": a.title or "",
            "icon": icon,
            "duration_ms": int(a.duration_ms or 0),
            "created_at": self._format_ts(a.created_at),
        }

    # ------------------------------------------------------------------
    # Search Engine (Text newest-first & Google-Images 2-column)
    # ------------------------------------------------------------------
    def search_engine_text(self, query: str, include_hidden: bool = False, limit: int = SEARCH_RESULT_LIMIT) -> list[dict[str, Any]]:
        """Newest-first text search. At most `limit` rows are returned; `.total` holds the real match count."""
        rows, total = self._query_notes(q=query, order="recent", limit=limit, offset=0)
        res = _ResultList(rows)
        res.total = total
        return res

    def search_engine_images(self, query: str, include_hidden: bool = False, limit: int = SEARCH_RESULT_LIMIT) -> list[dict[str, Any]]:
        q_l = (query or "").strip().lower()
        with self.db.session() as s:
            stmt = select(NoteImage).join(Note, Note.id == NoteImage.note_id)
            for tok in q_l.split():
                stmt = stmt.where(or_(
                    *[_text_match(c, tok) for c in (
                        NoteImage.caption, NoteImage.people, NoteImage.objects, NoteImage.actions,
                        NoteImage.object_properties, NoteImage.filename, Note.body, Note.tags,
                    )]
                ))
            cap = max(1, int(limit)) * 5
            imgs = s.scalars(stmt.order_by(NoteImage.id.desc()).limit(cap)).all()
            sql_total = int(s.scalar(select(func.count()).select_from(stmt.subquery())) or 0) if (not q_l or len(imgs) >= cap) else len(imgs)
            note_ids = sorted({int(im.note_id) for im in imgs})
            notes = [n for i in range(0, len(note_ids), _IN_CHUNK)
                     for n in s.scalars(select(Note).where(Note.id.in_(note_ids[i:i + _IN_CHUNK]))).all()]
            notes_by_id = {int(r["id"]): r for r in self._serialize_notes(s, notes)}

        results = _ResultList()
        for im in imgs:
            nid = int(im.note_id)
            if nid not in notes_by_id:
                continue
            note_row = notes_by_id[nid]
            ser = self._serialize_image(im)
            hay = (
                f"{ser['caption']} {ser['people']} {ser['objects']} {ser['actions']} "
                f"{ser['object_properties']} {ser['filename']} {note_row['plain_body']} {note_row['tags']}"
            ).lower()
            if q_l and q_l not in hay:
                continue
            ser["note"] = note_row
            ser["display_caption"] = ser["caption"] or first_n_words(note_row["body"], IMAGE_CAPTION_MAX_WORDS)
            ser["section_id"] = note_row["section_id"]
            ser["section_name"] = note_row["section_name"]
            results.append(ser)
        results.total = sql_total if not q_l else max(len(results), sql_total if len(imgs) >= cap else len(results))
        del results[max(1, int(limit)):]
        return results

    # ------------------------------------------------------------------
    # Forum Sections & Categories (All Freely Reorderable)
    # ------------------------------------------------------------------
    def _collect_descendant_ids(self, sec_id: int, all_secs: list[ForumSection]) -> set[int]:
        children_map: dict[int | None, list[int]] = {}
        for x in all_secs:
            children_map.setdefault(x.parent_id, []).append(int(x.id))
        res: set[int] = set()
        stack = list(children_map.get(sec_id, []))
        while stack:
            cid = stack.pop()
            if cid not in res:
                res.add(cid)
                stack.extend(children_map.get(cid, []))
        return res

    def list_sections(self, q: str = "") -> list[dict[str, Any]]:
        """Section tree (depth-first, with note counters). Cached until the next write."""
        rows = self._sections_cached()
        query_l = (q or "").strip().lower()
        if query_l:
            rows = [r for r in rows if query_l in f"{r['name']} {r['description']}".lower()]
        return [dict(r) for r in rows]

    def _sections_cached(self) -> list[dict[str, Any]]:
        ver = self.db.data_version
        cached = getattr(self, "_sec_cache", None)
        if cached is not None and cached[0] == ver:
            return cached[1]
        rows = self._build_sections()
        self._sec_cache = (ver, rows)
        return rows

    def _build_sections(self) -> list[dict[str, Any]]:
        """Counters and 'latest note' come from SQL aggregates — the notes table is never loaded."""
        with self.db.session() as s:
            secs = s.scalars(select(ForumSection).order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())).all()
            counts = {
                int(sid): int(cnt)
                for sid, cnt in s.execute(
                    select(Note.section_id, func.count()).where(Note.section_id.is_not(None)).group_by(Note.section_id)
                ).all()
            }
            # newest note of every non-empty section: one indexed LIMIT 1 lookup each
            newest: dict[int, tuple[Any, int]] = {}
            for sid, cnt in counts.items():
                if cnt <= 0:
                    continue
                row = s.execute(
                    select(Note.updated_at, Note.created_at, Note.id)
                    .where(Note.section_id == sid)
                    .order_by(Note.updated_at.desc(), Note.id.desc())
                    .limit(1)
                ).first()
                if row is not None:
                    newest[sid] = (row[0] or row[1] or datetime.min, int(row[2]))

            children_ids: dict[int | None, list[int]] = {}
            for x in secs:
                children_ids.setdefault(x.parent_id, []).append(int(x.id))

            def _descendants(root: int) -> set[int]:
                res: set[int] = set()
                stack = list(children_ids.get(root, []))
                while stack:
                    cid = stack.pop()
                    if cid not in res:
                        res.add(cid)
                        stack.extend(children_ids.get(cid, []))
                return res

            sec_by_id = {int(x.id): x for x in secs}

            def _depth(sec: ForumSection) -> int:
                d = 0
                cur_pid = sec.parent_id
                seen_ids: set[int] = set()
                while cur_pid is not None and cur_pid in sec_by_id and cur_pid not in seen_ids:
                    seen_ids.add(cur_pid)
                    d += 1
                    cur_pid = sec_by_id[cur_pid].parent_id
                return d

            children_by_parent: dict[int | None, list[ForumSection]] = {}
            for sec in secs:
                children_by_parent.setdefault(sec.parent_id, []).append(sec)
            for k in children_by_parent:
                children_by_parent[k].sort(key=lambda x: (x.sort_order, x.id))

            ordered: list[ForumSection] = []
            visited: set[int] = set()

            def _walk(pkey: int | None) -> None:
                for item in children_by_parent.get(pkey, []):
                    if int(item.id) not in visited:
                        visited.add(int(item.id))
                        ordered.append(item)
                        _walk(int(item.id))

            _walk(None)
            for item in secs:
                if int(item.id) not in visited:
                    ordered.append(item)

            out: list[dict[str, Any]] = []
            for sec in ordered:
                sid = int(sec.id)
                depth = _depth(sec)
                kind = "category" if not sec.accepts_notes else ("main" if depth == 0 else "sub")
                scope = [sid] if sec.accepts_notes else sorted(_descendants(sid))
                total = sum(counts.get(x, 0) for x in scope)
                best = max(
                    (newest[x] + (x,) for x in scope if x in newest),
                    default=None,
                    key=lambda t: (self._dt_sort_key(t[0]), t[1]),
                )
                excerpt, latest_at = "", ""
                if best is not None:
                    body = s.scalar(select(Note.body).where(Note.id == best[1])) or ""
                    excerpt = first_n_words(body, 10)
                    latest_at = self._format_ts(best[0])
                out.append({
                    "id": sid,
                    "name": sec.name,
                    "description": sec.description or "",
                    "parent_id": int(sec.parent_id) if sec.parent_id is not None else None,
                    "accepts_notes": bool(sec.accepts_notes),
                    "icon": sec.icon or ("📁" if not sec.accepts_notes else "📝"),
                    "sort_order": int(sec.sort_order),
                    "is_mandatory": False,
                    "depth": depth,
                    "kind": kind,
                    "notes_count": total,
                    "latest_note_excerpt": excerpt,
                    "latest_note_at": latest_at,
                })
        return out

    def list_note_accepting_sections(self) -> list[dict[str, Any]]:
        return [s for s in self.list_sections() if s["accepts_notes"]]

    def get_section(self, section_id: int) -> dict[str, Any] | None:
        for row in self._sections_cached():
            if int(row["id"]) == int(section_id):
                return dict(row)
        return None

    def get_section_breadcrumb(self, section_id: int | None) -> list[dict[str, Any]]:
        if section_id is None:
            return []
        all_secs = {int(x["id"]): dict(x) for x in self._sections_cached()}
        chain: list[dict[str, Any]] = []
        cur = all_secs.get(int(section_id))
        seen: set[int] = set()
        while cur is not None and cur["id"] not in seen:
            seen.add(cur["id"])
            chain.append(cur)
            pid = cur.get("parent_id")
            cur = all_secs.get(int(pid)) if pid is not None else None
        chain.reverse()
        return chain

    def create_section(
        self,
        name: str,
        description: str = "",
        parent_id: int | None = None,
        accepts_notes: bool = True,
        icon: str | None = None,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("SECTION_NAME_REQUIRED")
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            pid = int(parent_id) if parent_id is not None else None
            if pid is not None and s.get(ForumSection, pid) is None:
                raise ValueError("SECTION_NOT_FOUND")
            siblings = s.scalars(select(ForumSection).where(ForumSection.parent_id == pid)).all()
            next_order = max((int(x.sort_order) for x in siblings), default=-1) + 1
            sec = ForumSection(
                name=clean_name,
                description=(description or "").strip(),
                parent_id=pid,
                accepts_notes=bool(accepts_notes),
                icon=(icon or "").strip() or ("📝" if accepts_notes else "📁"),
                sort_order=next_order,
                is_mandatory=False,
                created_at=now,
                updated_at=now,
            )
            s.add(sec)
            s.flush()
            sid = int(sec.id)
        created = self.get_section(sid)
        assert created is not None
        return created

    def update_section(
        self,
        section_id: int,
        name: str | None = None,
        description: str | None = None,
        parent_id: int | None = None,
        accepts_notes: bool | None = None,
        icon: str | None = None,
        update_parent: bool = False,
    ) -> dict[str, Any]:
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                raise ValueError("SECTION_NOT_FOUND")
            if name is not None:
                cn = name.strip()
                if not cn:
                    raise ValueError("SECTION_NAME_REQUIRED")
                sec.name = cn
            if description is not None:
                sec.description = description.strip()
            if update_parent:
                if parent_id is not None:
                    pid = int(parent_id)
                    if pid == int(section_id):
                        raise ValueError("SECTION_SELF_PARENT")
                    if s.get(ForumSection, pid) is None:
                        raise ValueError("SECTION_NOT_FOUND")
                    all_secs = s.scalars(select(ForumSection)).all()
                    if pid in self._collect_descendant_ids(int(section_id), all_secs):
                        raise ValueError("SECTION_CYCLE_NOT_ALLOWED")
                    sec.parent_id = pid
                else:
                    sec.parent_id = None
            if accepts_notes is not None:
                sec.accepts_notes = bool(accepts_notes)
            if icon is not None and icon.strip():
                sec.icon = icon.strip()
            sec.updated_at = datetime.now(timezone.utc)
            s.flush()
            sid = int(sec.id)
        updated = self.get_section(sid)
        assert updated is not None
        return updated

    def reorder_section(self, section_id: int, new_sort_order: int) -> dict[str, Any]:
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                raise ValueError("SECTION_NOT_FOUND")
            sec.sort_order = int(new_sort_order)
            sec.updated_at = datetime.now(timezone.utc)
            s.flush()
            sid = int(sec.id)
        updated = self.get_section(sid)
        assert updated is not None
        return updated

    def move_section(self, section_id: int, direction: int) -> bool:
        with self.db.session() as s:
            target = s.get(ForumSection, int(section_id))
            if target is None:
                return False
            siblings = s.scalars(
                select(ForumSection)
                .where(ForumSection.parent_id == target.parent_id)
                .order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
            ).all()
            idx = next((i for i, x in enumerate(siblings) if int(x.id) == int(section_id)), -1)
            swap_idx = idx + (-1 if direction < 0 else 1)
            if idx < 0 or not (0 <= swap_idx < len(siblings)):
                return False
            siblings[idx], siblings[swap_idx] = siblings[swap_idx], siblings[idx]
            for pos, item in enumerate(siblings):
                item.sort_order = pos
        return True

    def delete_section(self, section_id: int) -> bool:
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                return False
            s.delete(sec)
            return True

    # ------------------------------------------------------------------
    # Compound Data Loaders & Sync Helpers (All 5 Types + Appointments)
    # ------------------------------------------------------------------
    @staticmethod
    def _contact_search_blob(cd: dict[str, Any] | None) -> str:
        if not cd:
            return ""
        phones = " ".join(p.get("phone_number", "") for p in cd.get("phones") or [])
        sites = " ".join(w.get("url", "") for w in cd.get("websites") or [])
        return " ".join(x for x in [
            cd.get("full_name", ""), cd.get("email", ""), cd.get("home_address", ""),
            cd.get("work_address", ""), phones, sites, cd.get("notes", ""),
        ] if x).strip()

    @staticmethod
    def _scoped(stmt, col, ids):
        """Restrict a statement to `ids` (None = no restriction, used by full exports only)."""
        return stmt if ids is None else stmt.where(col.in_([int(i) for i in ids]))

    def _load_contact_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(ContactProfile), ContactProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        phones = s.scalars(self._scoped(select(ContactPhone), ContactPhone.contact_id, pids).order_by(ContactPhone.sort_order.asc(), ContactPhone.id.asc())).all()
        sites = s.scalars(self._scoped(select(ContactWebsite), ContactWebsite.contact_id, pids).order_by(ContactWebsite.sort_order.asc(), ContactWebsite.id.asc())).all()
        ph_map: dict[int, list[dict[str, str]]] = {}
        for ph in phones:
            ph_map.setdefault(int(ph.contact_id), []).append({"label": ph.label or "", "phone_number": ph.phone_number})
        ws_map: dict[int, list[dict[str, str]]] = {}
        for ws in sites:
            ws_map.setdefault(int(ws.contact_id), []).append({"label": ws.label or "", "url": ws.url})
        out: dict[int, dict[str, Any]] = {}
        for cp in profiles:
            out[int(cp.note_id)] = {
                "full_name": cp.full_name or "",
                "email": cp.email or "",
                "home_address": cp.home_address or "",
                "work_address": cp.work_address or "",
                "latitude": cp.latitude,
                "longitude": cp.longitude,
                "notes": cp.notes or "",
                "phones": ph_map.get(int(cp.id), []),
                "websites": ws_map.get(int(cp.id), []),
            }
        return out

    def _sync_contact_data(self, s, note_id: int, contact_data: dict[str, Any] | None) -> None:
        if contact_data is None:
            return
        clean = validate_contact_payload(contact_data)
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(ContactProfile).where(ContactProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = ContactProfile(
                note_id=int(note_id),
                full_name=clean["full_name"],
                email=clean["email"],
                home_address=clean["home_address"],
                work_address=clean["work_address"],
                latitude=clean["latitude"],
                longitude=clean["longitude"],
                notes=clean["notes"],
                created_at=now,
                updated_at=now,
            )
            s.add(existing)
            s.flush()
        else:
            existing.full_name = clean["full_name"]
            existing.email = clean["email"]
            existing.home_address = clean["home_address"]
            existing.work_address = clean["work_address"]
            existing.latitude = clean["latitude"]
            existing.longitude = clean["longitude"]
            existing.notes = clean["notes"]
            existing.updated_at = now
            for old_p in s.scalars(select(ContactPhone).where(ContactPhone.contact_id == int(existing.id))).all():
                s.delete(old_p)
            for old_w in s.scalars(select(ContactWebsite).where(ContactWebsite.contact_id == int(existing.id))).all():
                s.delete(old_w)
            s.flush()

        for idx, ph in enumerate(clean["phones"]):
            s.add(ContactPhone(contact_id=int(existing.id), label=ph["label"], phone_number=ph["phone_number"], sort_order=idx))
        for idx, ws in enumerate(clean["websites"]):
            s.add(ContactWebsite(contact_id=int(existing.id), label=ws["label"], url=ws["url"], sort_order=idx))
        s.flush()

    @staticmethod
    def _location_search_blob(ld: dict[str, Any] | None) -> str:
        if not ld:
            return ""
        pts = " ".join(f"{p['latitude']},{p['longitude']} {p['latitude']} {p['longitude']} {p.get('label', '')}" for p in ld.get("points") or [])
        return " ".join(x for x in [
            ld.get("geometry_type", ""), ld.get("address_text", ""),
            ld.get("resolved_address", ""), ld.get("contact_title", ""), ld.get("notes", ""), pts,
        ] if x).strip()

    def _load_location_data_map(
        self, s, notes_by_id, contact_map: dict[int, dict[str, Any]], ids=None
    ) -> tuple[dict[int, dict[str, Any]], dict[int, list[dict[str, Any]]]]:
        if ids is None:
            profiles = s.scalars(select(LocationProfile)).all()
        else:
            id_list = [int(i) for i in ids]
            if not id_list:
                return {}, {}
            seen_lp: dict[int, LocationProfile] = {}
            for i in range(0, len(id_list), _IN_CHUNK):
                chunk_ids = id_list[i:i + _IN_CHUNK]
                for lp in s.scalars(
                    select(LocationProfile).where(
                        or_(LocationProfile.note_id.in_(chunk_ids), LocationProfile.contact_note_id.in_(chunk_ids))
                    )
                ).all():
                    seen_lp[int(lp.id)] = lp
            profiles = list(seen_lp.values())
        if ids is not None:
            need = {int(lp.contact_note_id) for lp in profiles if lp.contact_note_id is not None} - set(contact_map)
            if need:
                contact_map.update(self._load_contact_data_map(s, need))
        ref_nids = {int(lp.note_id) for lp in profiles} | {int(lp.contact_note_id) for lp in profiles if lp.contact_note_id is not None}
        if ref_nids:
            notes_by_id.prefetch(ref_nids)
        pids = None if ids is None else [int(p.id) for p in profiles]
        pts = s.scalars(self._scoped(select(LocationPoint), LocationPoint.location_id, pids).order_by(LocationPoint.sort_order.asc(), LocationPoint.id.asc())).all()
        pts_map: dict[int, list[dict[str, Any]]] = {}
        for p in pts:
            pts_map.setdefault(int(p.location_id), []).append({
                "latitude": float(p.latitude), "longitude": float(p.longitude), "label": p.label or "",
            })

        out: dict[int, dict[str, Any]] = {}
        linked_by_contact: dict[int, list[dict[str, Any]]] = {}
        for lp in profiles:
            p_list = pts_map.get(int(lp.id), [])
            metrics = compute_location_metrics(lp.geometry_type, p_list)
            cid = int(lp.contact_note_id) if lp.contact_note_id is not None else None
            contact_title = ""
            resolved_addr = lp.address_text or ""
            if cid is not None and cid in notes_by_id:
                contact_title = first_n_words(notes_by_id[cid].body, COMPOUND_TITLE_MAX_WORDS)
                c_prof = contact_map.get(cid) or {}
                if not resolved_addr:
                    if lp.address_slot == "home":
                        resolved_addr = c_prof.get("home_address", "")
                    elif lp.address_slot == "work":
                        resolved_addr = c_prof.get("work_address", "")
            gmaps_url = ""
            if metrics["center_lat"] is not None and metrics["center_lng"] is not None:
                gmaps_url = f"https://www.google.com/maps?q={metrics['center_lat']},{metrics['center_lng']}"

            entry = {
                "geometry_type": lp.geometry_type or "point",
                "address_text": lp.address_text or "",
                "resolved_address": resolved_addr,
                "contact_note_id": cid,
                "contact_title": contact_title,
                "address_slot": lp.address_slot or "none",
                "notes": lp.notes or "",
                "points": p_list,
                "metrics": metrics,
                "google_maps_url": gmaps_url,
            }
            out[int(lp.note_id)] = entry
            if cid is not None and int(lp.note_id) in notes_by_id:
                linked_by_contact.setdefault(cid, []).append({
                    "note_id": int(lp.note_id),
                    "title": first_n_words(notes_by_id[int(lp.note_id)].body, COMPOUND_TITLE_MAX_WORDS),
                    "geometry_type": entry["geometry_type"],
                    "address_slot": entry["address_slot"],
                })
        return out, linked_by_contact

    def _valid_note_fk(self, s, owner_note_id: int, target_id: int | None) -> int | None:
        if target_id is None:
            return None
        tid = int(target_id)
        if tid == int(owner_note_id) or s.get(Note, tid) is None:
            return None
        return tid

    def _sync_location_data(self, s, note_id: int, location_data: dict[str, Any] | None) -> None:
        if location_data is None:
            return
        clean = validate_location_payload(location_data)
        cid = self._valid_note_fk(s, note_id, clean["contact_note_id"])
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(LocationProfile).where(LocationProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = LocationProfile(
                note_id=int(note_id),
                geometry_type=clean["geometry_type"],
                address_text=clean["address_text"],
                contact_note_id=cid,
                address_slot=clean["address_slot"],
                notes=clean["notes"],
                created_at=now,
                updated_at=now,
            )
            s.add(existing)
            s.flush()
        else:
            existing.geometry_type = clean["geometry_type"]
            existing.address_text = clean["address_text"]
            existing.contact_note_id = cid
            existing.address_slot = clean["address_slot"]
            existing.notes = clean["notes"]
            existing.updated_at = now
            for old_pt in s.scalars(select(LocationPoint).where(LocationPoint.location_id == int(existing.id))).all():
                s.delete(old_pt)
            s.flush()
        for idx, pt in enumerate(clean["points"]):
            s.add(LocationPoint(location_id=int(existing.id), latitude=pt["latitude"], longitude=pt["longitude"], label=pt["label"], sort_order=idx))
        s.flush()

    @staticmethod
    def _bookmark_search_blob(bd: dict[str, Any] | None) -> str:
        if not bd:
            return ""
        return " ".join(x for x in [bd.get("url", ""), bd.get("site_name", ""), bd.get("notes_summary", "")] if x).strip()

    def _load_bookmark_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for bp in s.scalars(self._scoped(select(BookmarkProfile), BookmarkProfile.note_id, ids)).all():
            out[int(bp.note_id)] = {"url": bp.url, "site_name": bp.site_name or "", "notes_summary": bp.notes_summary or ""}
        return out

    def _sync_bookmark_data(self, s, note_id: int, bookmark_data: dict[str, Any] | None) -> None:
        if bookmark_data is None:
            return
        clean = validate_bookmark_payload(bookmark_data)
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(BookmarkProfile).where(BookmarkProfile.note_id == int(note_id))).first()
        if existing is None:
            s.add(BookmarkProfile(note_id=int(note_id), url=clean["url"], site_name=clean["site_name"], notes_summary=clean["notes_summary"], created_at=now, updated_at=now))
        else:
            existing.url = clean["url"]
            existing.site_name = clean["site_name"]
            existing.notes_summary = clean["notes_summary"]
            existing.updated_at = now
        s.flush()

    @staticmethod
    def _citation_search_blob(cd: dict[str, Any] | None) -> str:
        if not cd:
            return ""
        custom = " ".join(f"{x['field_name']} {x['field_value']}" for x in cd.get("custom_details") or [])
        return " ".join(x for x in [
            cd.get("quote_text", ""), cd.get("reference_name", ""), cd.get("author", ""),
            cd.get("publication_year", ""), cd.get("source_url", ""), cd.get("page_or_location", ""), custom,
        ] if x).strip()

    def _load_citation_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(CitationProfile), CitationProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        details = s.scalars(self._scoped(select(CitationCustomDetail), CitationCustomDetail.citation_id, pids).order_by(CitationCustomDetail.sort_order.asc(), CitationCustomDetail.id.asc())).all()
        d_map: dict[int, list[dict[str, str]]] = {}
        for d in details:
            d_map.setdefault(int(d.citation_id), []).append({"field_name": d.field_name, "field_value": d.field_value or ""})
        out: dict[int, dict[str, Any]] = {}
        for cp in profiles:
            out[int(cp.note_id)] = {
                "quote_text": cp.quote_text,
                "source_kind": cp.source_kind or "printed",
                "reference_name": cp.reference_name or "",
                "author": cp.author or "",
                "publication_year": cp.publication_year or "",
                "source_url": cp.source_url or "",
                "page_or_location": cp.page_or_location or "",
                "custom_details": d_map.get(int(cp.id), []),
            }
        return out

    def _sync_citation_data(self, s, note_id: int, citation_data: dict[str, Any] | None) -> None:
        if citation_data is None:
            return
        clean = validate_citation_payload(citation_data)
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(CitationProfile).where(CitationProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = CitationProfile(
                note_id=int(note_id),
                quote_text=clean["quote_text"],
                source_kind=clean["source_kind"],
                reference_name=clean["reference_name"],
                author=clean["author"],
                publication_year=clean["publication_year"],
                source_url=clean["source_url"],
                page_or_location=clean["page_or_location"],
                created_at=now,
                updated_at=now,
            )
            s.add(existing)
            s.flush()
        else:
            existing.quote_text = clean["quote_text"]
            existing.source_kind = clean["source_kind"]
            existing.reference_name = clean["reference_name"]
            existing.author = clean["author"]
            existing.publication_year = clean["publication_year"]
            existing.source_url = clean["source_url"]
            existing.page_or_location = clean["page_or_location"]
            existing.updated_at = now
            for old_d in s.scalars(select(CitationCustomDetail).where(CitationCustomDetail.citation_id == int(existing.id))).all():
                s.delete(old_d)
            s.flush()
        for idx, cd in enumerate(clean["custom_details"]):
            s.add(CitationCustomDetail(citation_id=int(existing.id), field_name=cd["field_name"], field_value=cd["field_value"], sort_order=idx))
        s.flush()

    @staticmethod
    def _procedure_search_blob(pd: dict[str, Any] | None) -> str:
        if not pd:
            return ""
        ings = " ".join(f"{x['name']} {x.get('unit', '')}" for x in pd.get("ingredients") or [])
        stps = " ".join(x["instruction"] for x in pd.get("steps") or [])
        return " ".join(x for x in [pd.get("domain", ""), pd.get("summary_notes", ""), ings, stps] if x).strip()

    def _load_procedure_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(ProcedureProfile), ProcedureProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        ings = s.scalars(self._scoped(select(ProcedureIngredient), ProcedureIngredient.procedure_id, pids).order_by(ProcedureIngredient.sort_order.asc(), ProcedureIngredient.id.asc())).all()
        stps = s.scalars(self._scoped(select(ProcedureStep), ProcedureStep.procedure_id, pids).order_by(ProcedureStep.sort_order.asc(), ProcedureStep.id.asc())).all()

        ing_map: dict[int, list[dict[str, Any]]] = {}
        for i in ings:
            parts = max(1, int(i.split_parts or 1))
            qty = float(i.quantity or 0.0)
            ing_map.setdefault(int(i.procedure_id), []).append({
                "name": i.name,
                "quantity": qty,
                "unit": i.unit or "",
                "split_parts": parts,
                "per_part_quantity": round(qty / parts, 3) if parts > 1 else qty,
                "notes": i.notes or "",
            })

        stp_map: dict[int, list[dict[str, Any]]] = {}
        for st in stps:
            stp_map.setdefault(int(st.procedure_id), []).append({
                "instruction": st.instruction,
                "duration_value": float(st.duration_value or 0.0),
                "duration_unit": st.duration_unit or "minutes",
            })

        out: dict[int, dict[str, Any]] = {}
        for pp in profiles:
            raw_steps = stp_map.get(int(pp.id), [])
            cursor = 0.0
            timed_steps: list[dict[str, Any]] = []
            for st in raw_steps:
                dur_m = _to_minutes(st["duration_value"], st["duration_unit"])
                start_m = cursor
                end_m = cursor + dur_m
                cursor = end_m
                timed_steps.append({
                    **st,
                    "start_minutes": round(start_m, 2),
                    "end_minutes": round(end_m, 2),
                    "start_display": format_offset_minutes(start_m),
                    "end_display": format_offset_minutes(end_m),
                })
            out[int(pp.note_id)] = {
                "domain": pp.domain or "general",
                "default_splits": int(pp.default_splits or 1),
                "summary_notes": pp.summary_notes or "",
                "ingredients": ing_map.get(int(pp.id), []),
                "steps": timed_steps,
                "total_duration_minutes": round(cursor, 2),
                "total_duration_display": format_offset_minutes(cursor),
            }
        return out

    def _sync_procedure_data(self, s, note_id: int, procedure_data: dict[str, Any] | None) -> None:
        if procedure_data is None:
            return
        clean = validate_procedure_payload(procedure_data)
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(ProcedureProfile).where(ProcedureProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = ProcedureProfile(
                note_id=int(note_id),
                domain=clean["domain"],
                default_splits=clean["default_splits"],
                summary_notes=clean["summary_notes"],
                created_at=now,
                updated_at=now,
            )
            s.add(existing)
            s.flush()
        else:
            existing.domain = clean["domain"]
            existing.default_splits = clean["default_splits"]
            existing.summary_notes = clean["summary_notes"]
            existing.updated_at = now
            for old_i in s.scalars(select(ProcedureIngredient).where(ProcedureIngredient.procedure_id == int(existing.id))).all():
                s.delete(old_i)
            for old_s in s.scalars(select(ProcedureStep).where(ProcedureStep.procedure_id == int(existing.id))).all():
                s.delete(old_s)
            s.flush()
        for idx, ing in enumerate(clean["ingredients"]):
            s.add(ProcedureIngredient(
                procedure_id=int(existing.id), name=ing["name"], quantity=ing["quantity"],
                unit=ing["unit"], split_parts=ing["split_parts"], notes=ing["notes"], sort_order=idx,
            ))
        for idx, st in enumerate(clean["steps"]):
            s.add(ProcedureStep(
                procedure_id=int(existing.id), instruction=st["instruction"],
                duration_value=st["duration_value"], duration_unit=st["duration_unit"], sort_order=idx,
            ))
        s.flush()

    @staticmethod
    def _appointment_search_blob(appt: dict[str, Any] | None) -> str:
        if not appt:
            return ""
        return " ".join(x for x in [
            appt.get("start_display", ""), appt.get("end_display", ""),
            appt.get("location_text", ""), appt.get("status", ""), appt.get("linked_note_title", ""),
        ] if x).strip()

    def _load_appointment_data_map(self, s, notes_by_id, ids=None) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        rows = s.scalars(self._scoped(select(AppointmentProfile), AppointmentProfile.note_id, ids)).all()
        notes_by_id.prefetch(int(ap.linked_note_id) for ap in rows if ap.linked_note_id is not None)
        for ap in rows:
            ln_id = int(ap.linked_note_id) if ap.linked_note_id is not None else None
            ln_title = first_n_words(notes_by_id[ln_id].body, COMPOUND_TITLE_MAX_WORDS) if (ln_id is not None and ln_id in notes_by_id) else ""
            st = ap.start_at if ap.start_at.tzinfo else ap.start_at.replace(tzinfo=timezone.utc)
            en = ap.end_at if ap.end_at.tzinfo else ap.end_at.replace(tzinfo=timezone.utc)
            out[int(ap.note_id)] = {
                "linked_note_id": ln_id,
                "linked_note_title": ln_title,
                "start_at": st.isoformat(),
                "end_at": en.isoformat(),
                "start_display": st.strftime("%Y-%m-%d %H:%M"),
                "end_display": en.strftime("%Y-%m-%d %H:%M"),
                "start_date": st.strftime("%Y-%m-%d"),
                "start_time": st.strftime("%H:%M"),
                "end_time": en.strftime("%H:%M"),
                "is_all_day": bool(ap.is_all_day),
                "location_text": ap.location_text or "",
                "status": ap.status or "scheduled",
            }
        return out

    def _sync_appointment_data(self, s, note_id: int, appointment_data: dict[str, Any] | None) -> None:
        if appointment_data is None:
            return
        clean = validate_appointment_payload(appointment_data)
        ln_id = clean["linked_note_id"]
        if ln_id is not None and (ln_id == int(note_id) or s.get(Note, ln_id) is None):
            ln_id = None
        now = datetime.now(timezone.utc)
        existing = s.scalars(select(AppointmentProfile).where(AppointmentProfile.note_id == int(note_id))).first()
        if existing is None:
            s.add(AppointmentProfile(
                note_id=int(note_id), linked_note_id=ln_id, start_at=clean["start_at"], end_at=clean["end_at"],
                is_all_day=clean["is_all_day"], location_text=clean["location_text"], status=clean["status"],
                created_at=now, updated_at=now,
            ))
        else:
            existing.linked_note_id = ln_id
            existing.start_at = clean["start_at"]
            existing.end_at = clean["end_at"]
            existing.is_all_day = clean["is_all_day"]
            existing.location_text = clean["location_text"]
            existing.status = clean["status"]
            existing.updated_at = now
        s.flush()

    def list_appointments_in_range(
        self, start_dt: datetime, end_dt: datetime, section_id: int | None = None
    ) -> list[dict[str, Any]]:
        s_utc = start_dt if start_dt.tzinfo else start_dt.replace(tzinfo=timezone.utc)
        e_utc = end_dt if end_dt.tzinfo else end_dt.replace(tzinfo=timezone.utc)
        # SQL narrows by the (indexed) start/end columns with a 1-day safety margin; Python then applies the exact rule.
        s_db = (s_utc.astimezone(timezone.utc) - timedelta(days=1)).replace(tzinfo=None)
        e_db = (e_utc.astimezone(timezone.utc) + timedelta(days=1)).replace(tzinfo=None)
        with self.db.session() as s:
            stmt = (
                select(Note)
                .join(AppointmentProfile, AppointmentProfile.note_id == Note.id)
                .where(AppointmentProfile.end_at >= s_db, AppointmentProfile.start_at <= e_db)
            )
            if section_id is not None:
                stmt = stmt.where(Note.section_id == int(section_id))
            appts = self._serialize_notes(s, s.scalars(stmt.order_by(AppointmentProfile.start_at.asc(), Note.id.asc())).all())
        matched: list[dict[str, Any]] = []
        for row in appts:
            ad = row.get("appointment_data")
            if not ad:
                continue
            a_start = _parse_iso_dt(ad["start_at"])
            a_end = _parse_iso_dt(ad["end_at"])
            if a_end >= s_utc and a_start <= e_utc:
                matched.append(row)
        matched.sort(key=lambda r: (r["appointment_data"]["start_at"], int(r["id"])))
        return matched

    def _load_related_notes_map(self, s, notes_by_id, ids=None) -> dict[int, list[dict[str, Any]]]:
        out: dict[int, list[dict[str, Any]]] = {}
        seen_pairs: dict[int, set[int]] = {}
        if ids is None:
            links = s.scalars(select(CompoundNoteLink)).all()
        else:
            id_list = [int(i) for i in ids]
            if not id_list:
                return {}
            seen_lk: dict[int, CompoundNoteLink] = {}
            for i in range(0, len(id_list), _IN_CHUNK):
                chunk_ids = id_list[i:i + _IN_CHUNK]
                for lk in s.scalars(
                    select(CompoundNoteLink).where(
                        or_(CompoundNoteLink.source_note_id.in_(chunk_ids), CompoundNoteLink.target_note_id.in_(chunk_ids))
                    )
                ).all():
                    seen_lk[int(lk.id)] = lk
            links = list(seen_lk.values())
        notes_by_id.prefetch(x for lk in links for x in (int(lk.source_note_id), int(lk.target_note_id)))
        for lk in links:
            a, b = int(lk.source_note_id), int(lk.target_note_id)
            if b in notes_by_id and b not in seen_pairs.setdefault(a, set()):
                seen_pairs[a].add(b)
                out.setdefault(a, []).append({"note_id": b, "title": first_n_words(notes_by_id[b].body, 10), "note_type": notes_by_id[b].note_type})
            if a in notes_by_id and a not in seen_pairs.setdefault(b, set()):
                seen_pairs[b].add(a)
                out.setdefault(b, []).append({"note_id": a, "title": first_n_words(notes_by_id[a].body, 10), "note_type": notes_by_id[a].note_type})
        return out

    def _sync_related_compound_notes(self, s, note_id: int, related_note_ids: list[int] | None) -> None:
        if related_note_ids is None:
            return
        nid = int(note_id)
        for old in s.scalars(
            select(CompoundNoteLink).where(or_(CompoundNoteLink.source_note_id == nid, CompoundNoteLink.target_note_id == nid))
        ).all():
            s.delete(old)
        s.flush()
        seen_tids: set[int] = set()
        for raw_tid in related_note_ids:
            tid = int(raw_tid)
            if tid != nid and tid not in seen_tids and s.get(Note, tid) is not None:
                seen_tids.add(tid)
                s.add(CompoundNoteLink(source_note_id=nid, target_note_id=tid))
        s.flush()


    # ------------------------------------------------------------------
    # v1.3.0 Currency & Exchange Rates (Reference Currency default: USD)
    # ------------------------------------------------------------------
    def get_reference_currency(self) -> str:
        cur = self.get_setting("reference_currency", "USD").strip().upper()
        return cur if cur else "USD"

    def set_reference_currency(self, code: str) -> str:
        clean = (code or "USD").strip().upper() or "USD"
        self.set_setting("reference_currency", clean)
        return clean

    def get_exchange_rates(self) -> dict[str, dict[str, Any]]:
        ver = self.db.data_version
        cached = getattr(self, "_rates_cache", None)
        if cached is not None and cached[0] == ver:
            return dict(cached[1])
        rates = self._read_exchange_rates()
        self._rates_cache = (ver, rates)
        return dict(rates)

    def _read_exchange_rates(self) -> dict[str, dict[str, Any]]:
        rates = {k: {"code": k, "rate_to_usd": float(v), "is_manual": False, "updated_at": ""} for k, v in DEFAULT_CURRENCY_RATES.items()}
        with self.db.session() as s:
            for row in s.scalars(select(CurrencyRate)).all():
                rates[row.code.upper()] = {"code": row.code.upper(), "rate_to_usd": float(row.rate_to_usd), "is_manual": bool(row.is_manual), "updated_at": self._format_ts(row.updated_at)}
        rates["USD"] = {"code": "USD", "rate_to_usd": 1.0, "is_manual": False, "updated_at": rates.get("USD", {}).get("updated_at", "")}
        return rates

    def list_supported_currencies(self) -> list[str]:
        return sorted(self.get_exchange_rates().keys())

    def set_manual_rate(self, code: str, rate_to_usd: float) -> dict[str, Any]:
        c, r = (code or "").strip().upper(), float(rate_to_usd)
        if not c or len(c) > 12 or not math.isfinite(r) or r <= 0:
            raise ValueError("INVALID_CURRENCY_RATE")
        if c == "USD" and abs(r - 1.0) > 1e-9:
            raise ValueError("CANNOT_OVERRIDE_USD_BASE")
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            row = s.get(CurrencyRate, c)
            if row is None:
                s.add(CurrencyRate(code=c, rate_to_usd=r, is_manual=True, updated_at=now))
            else:
                row.rate_to_usd, row.is_manual, row.updated_at = r, True, now
        return {"code": c, "rate_to_usd": r, "is_manual": True, "updated_at": self._format_ts(now)}

    def refresh_rates_online(self, timeout: int = 6) -> dict[str, Any]:
        req = urllib.request.Request("https://open.er-api.com/v6/latest/USD", headers={"User-Agent": "MOUSSAHAMDI-Notebook/1.8.5"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        raw_rates = payload.get("rates") if isinstance(payload, dict) else None
        if not isinstance(raw_rates, dict) or not raw_rates:
            raise ValueError("EMPTY_EXCHANGE_RATES")
        now, count = datetime.now(timezone.utc), 0
        with self.db.session() as s:
            for code, val in raw_rates.items():
                c = str(code).strip().upper()
                try:
                    rv = float(val)
                except (TypeError, ValueError):
                    continue
                if not c or not math.isfinite(rv) or rv <= 0 or len(c) > 10:
                    continue
                row = s.get(CurrencyRate, c)
                if row is None:
                    s.add(CurrencyRate(code=c, rate_to_usd=rv, is_manual=False, updated_at=now))
                else:
                    row.rate_to_usd, row.is_manual, row.updated_at = rv, False, now
                count += 1
        return {"updated_count": count, "updated_at": self._format_ts(now)}

    def convert_currency(self, amount: float, from_code: str, to_code: str) -> float:
        fc, tc = (from_code or "USD").strip().upper(), (to_code or "USD").strip().upper()
        if fc == tc:
            return round(float(amount), 2)
        rates = self.get_exchange_rates()
        r_from = (rates.get(fc) or {}).get("rate_to_usd", 1.0)
        r_to = (rates.get(tc) or {}).get("rate_to_usd", 1.0)
        return round((float(amount) / max(1e-9, float(r_from))) * float(r_to), 2)

    def get_rate_relative_to_reference(self, code: str) -> dict[str, Any]:
        ref = self.get_reference_currency()
        c = (code or ref).strip().upper()
        rates = self.get_exchange_rates()
        r_ref = float((rates.get(ref) or {}).get("rate_to_usd", 1.0))
        r_cur = float((rates.get(c) or {}).get("rate_to_usd", 1.0))
        meta = rates.get(c) or {}
        return {
            "code": c, "ref": ref,
            "rate_per_ref": round(r_cur / max(1e-9, r_ref), 4),
            "ref_per_unit": round(r_ref / max(1e-9, r_cur), 4),
            "updated_at": meta.get("updated_at", ""), "is_manual": bool(meta.get("is_manual", False)),
        }

    # ------------------------------------------------------------------
    # v1.3.0 Bio Templates
    # ------------------------------------------------------------------
    def list_bio_templates(self) -> list[dict[str, Any]]:
        out = [dict(t, is_builtin=True) for t in DEFAULT_BIO_TEMPLATES]
        with self.db.session() as s:
            for row in s.scalars(select(BioTemplate).order_by(BioTemplate.id.asc())).all():
                try:
                    fields = json.loads(row.fields_json or "[]")
                except Exception:
                    fields = []
                out.append({"id": int(row.id), "name": row.name, "domain": row.domain or "custom", "fields": fields, "is_builtin": False})
        return out

    def save_bio_template(self, name: str, fields: list[dict[str, Any]] | None, domain: str | None = "custom") -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("TEMPLATE_NAME_REQUIRED")
        clean_domain = (domain or "custom").strip() or "custom"
        clean_fields = [{"name": str(f.get("name") or "").strip(), "unit": str(f.get("unit") or "").strip(), "category": str(f.get("category") or "").strip()} for f in (fields or []) if str(f.get("name") or "").strip()]
        raw = json.dumps(clean_fields, ensure_ascii=False)
        with self.db.session() as s:
            existing = s.scalars(select(BioTemplate).where(BioTemplate.name == clean_name)).first()
            if existing is None:
                row = BioTemplate(name=clean_name, domain=clean_domain, fields_json=raw)
                s.add(row); s.flush(); tid = int(row.id)
            else:
                existing.domain, existing.fields_json = clean_domain, raw; s.flush(); tid = int(existing.id)
        return {"id": tid, "name": clean_name, "domain": clean_domain, "fields": clean_fields, "is_builtin": False}

    @staticmethod
    def _meter_search_blob(md: dict[str, Any] | None) -> str:
        if not md:
            return ""
        rds = " ".join(f"{r.get('reading_date', '')} {r.get('value', '')} {r.get('note', '')}" for r in md.get("readings") or [])
        return " ".join(x for x in [md.get("meter_type", ""), md.get("meter_number", ""), md.get("unit", ""), md.get("notes", ""), rds] if x).strip()

    def _load_meter_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(MeterProfile), MeterProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        readings = s.scalars(self._scoped(select(MeterReading), MeterReading.meter_id, pids).order_by(MeterReading.sort_order.asc(), MeterReading.id.asc())).all()
        r_map: dict[int, list[dict[str, Any]]] = {}
        for r in readings:
            r_map.setdefault(int(r.meter_id), []).append({"reading_date": r.reading_date or "", "value": float(r.value or 0.0), "note": r.note or ""})
        out: dict[int, dict[str, Any]] = {}
        for mp in profiles:
            metrics = compute_meter_metrics(r_map.get(int(mp.id), []), float(mp.unit_price or 0.0))
            out[int(mp.note_id)] = {
                "meter_type": mp.meter_type or "electricity", "meter_number": mp.meter_number or "", "unit": mp.unit or "kWh",
                "unit_price": float(mp.unit_price or 0.0), "currency": mp.currency or "EGP", "notes": mp.notes or "",
                "readings": metrics["readings_with_delta"], "total_consumption": metrics["total_consumption"],
                "avg_daily": metrics["avg_daily"], "estimated_cost": metrics["estimated_cost"],
            }
        return out

    def _sync_meter_data(self, s, note_id: int, meter_data: dict[str, Any] | None) -> None:
        if meter_data is None:
            return
        clean, now = validate_meter_payload(meter_data), datetime.now(timezone.utc)
        existing = s.scalars(select(MeterProfile).where(MeterProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = MeterProfile(note_id=int(note_id), meter_type=clean["meter_type"], meter_number=clean["meter_number"], unit=clean["unit"], unit_price=clean["unit_price"], currency=clean["currency"], notes=clean["notes"], created_at=now, updated_at=now)
            s.add(existing); s.flush()
        else:
            existing.meter_type, existing.meter_number, existing.unit, existing.unit_price, existing.currency, existing.notes, existing.updated_at = clean["meter_type"], clean["meter_number"], clean["unit"], clean["unit_price"], clean["currency"], clean["notes"], now
            for old_r in s.scalars(select(MeterReading).where(MeterReading.meter_id == int(existing.id))).all():
                s.delete(old_r)
            s.flush()
        for idx, r in enumerate(clean["readings"]):
            s.add(MeterReading(meter_id=int(existing.id), reading_date=r["reading_date"], value=r["value"], note=r["note"], sort_order=idx))
        s.flush()

    @staticmethod
    def _product_search_blob(pd: dict[str, Any] | None) -> str:
        if not pd:
            return ""
        ps = " ".join(f"{p.get('store_name', '')} {p.get('price', '')} {p.get('currency', '')}" for p in pd.get("prices") or [])
        sp = " ".join(f"{x.get('spec_name', '')} {x.get('spec_value', '')}" for x in pd.get("specs") or [])
        return " ".join(x for x in [pd.get("category", ""), pd.get("brand", ""), pd.get("currency", ""), pd.get("notes", ""), ps, sp] if x).strip()

    def _load_product_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(ProductProfile), ProductProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        prices = s.scalars(self._scoped(select(ProductPrice), ProductPrice.product_id, pids).order_by(ProductPrice.sort_order.asc(), ProductPrice.id.asc())).all()
        specs = s.scalars(self._scoped(select(ProductSpec), ProductSpec.product_id, pids).order_by(ProductSpec.sort_order.asc(), ProductSpec.id.asc())).all()
        p_map: dict[int, list[dict[str, Any]]] = {}
        for p in prices:
            p_map.setdefault(int(p.product_id), []).append({"store_name": p.store_name or "", "price": float(p.price or 0.0), "currency": (p.currency or "EGP").upper(), "price_date": p.price_date or "", "note": p.note or ""})
        s_map: dict[int, list[dict[str, str]]] = {}
        for sp in specs:
            s_map.setdefault(int(sp.product_id), []).append({"spec_name": sp.spec_name, "spec_value": sp.spec_value or "", "unit": sp.unit or ""})
        out: dict[int, dict[str, Any]] = {}
        for pp in profiles:
            base_cur, p_list = (pp.currency or "EGP").upper(), p_map.get(int(pp.id), [])
            cvals = [self.convert_currency(x["price"], x["currency"], base_cur) for x in p_list]
            out[int(pp.note_id)] = {
                "category": pp.category or "", "brand": pp.brand or "", "currency": base_cur, "notes": pp.notes or "",
                "prices": p_list, "specs": s_map.get(int(pp.id), []),
                "min_price": min(cvals) if cvals else 0.0, "max_price": max(cvals) if cvals else 0.0,
                "latest_price": cvals[-1] if cvals else 0.0,
                "price_change_pct": round(((cvals[-1] - cvals[0]) / cvals[0]) * 100.0, 2) if (len(cvals) >= 2 and cvals[0] > 0) else 0.0,
            }
        return out

    def _sync_product_data(self, s, note_id: int, product_data: dict[str, Any] | None) -> None:
        if product_data is None:
            return
        clean, now = validate_product_payload(product_data), datetime.now(timezone.utc)
        existing = s.scalars(select(ProductProfile).where(ProductProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = ProductProfile(note_id=int(note_id), category=clean["category"], brand=clean["brand"], currency=clean["currency"], notes=clean["notes"], created_at=now, updated_at=now)
            s.add(existing); s.flush()
        else:
            existing.category, existing.brand, existing.currency, existing.notes, existing.updated_at = clean["category"], clean["brand"], clean["currency"], clean["notes"], now
            for old_p in s.scalars(select(ProductPrice).where(ProductPrice.product_id == int(existing.id))).all():
                s.delete(old_p)
            for old_sp in s.scalars(select(ProductSpec).where(ProductSpec.product_id == int(existing.id))).all():
                s.delete(old_sp)
            s.flush()
        for idx, p in enumerate(clean["prices"]):
            s.add(ProductPrice(product_id=int(existing.id), store_name=p["store_name"], price=p["price"], currency=p["currency"], price_date=p["price_date"], note=p["note"], sort_order=idx))
        for idx, sp in enumerate(clean["specs"]):
            s.add(ProductSpec(product_id=int(existing.id), spec_name=sp["spec_name"], spec_value=sp["spec_value"], unit=sp["unit"], sort_order=idx))
        s.flush()

    @staticmethod
    def _comparison_search_blob(cd: dict[str, Any] | None) -> str:
        if not cd:
            return ""
        its = " ".join(x.get("name", "") for x in cd.get("items") or [])
        rws = " ".join(f"{r.get('criterion', '')} {' '.join(r.get('values') or [])}" for r in cd.get("rows") or [])
        return " ".join(x for x in [cd.get("display_currency", ""), cd.get("summary_notes", ""), its, rws] if x).strip()

    def _load_comparison_data_map(self, s, product_map: dict[int, dict[str, Any]], ids=None) -> dict[int, dict[str, Any]]:
        profiles = s.scalars(self._scoped(select(ComparisonProfile), ComparisonProfile.note_id, ids)).all()
        pids = None if ids is None else [int(p.id) for p in profiles]
        items = s.scalars(self._scoped(select(ComparisonItem), ComparisonItem.comparison_id, pids).order_by(ComparisonItem.sort_order.asc(), ComparisonItem.id.asc())).all()
        rows = s.scalars(self._scoped(select(ComparisonRow), ComparisonRow.comparison_id, pids).order_by(ComparisonRow.sort_order.asc(), ComparisonRow.id.asc())).all()
        if ids is not None:  # products referenced by the comparison rows may live outside the current page
            need = {int(it.product_note_id) for it in items if it.product_note_id is not None} - set(product_map)
            if need:
                product_map.update(self._load_product_data_map(s, need))
        i_map: dict[int, list[dict[str, Any]]] = {}
        for it in items:
            i_map.setdefault(int(it.comparison_id), []).append({"product_note_id": int(it.product_note_id) if it.product_note_id is not None else None, "name": it.name, "price": float(it.price or 0.0), "currency": (it.currency or "USD").upper(), "rating": float(it.rating or 0.0), "is_recommended": bool(it.is_recommended)})
        r_map: dict[int, list[dict[str, Any]]] = {}
        for rw in rows:
            try:
                vals = json.loads(rw.values_json or "[]")
            except Exception:
                vals = []
            r_map.setdefault(int(rw.comparison_id), []).append({"criterion": rw.criterion, "values": vals})
        out: dict[int, dict[str, Any]] = {}
        for cp in profiles:
            disp, resolved = (cp.display_currency or "USD").upper(), []
            for it in i_map.get(int(cp.id), []):
                pv, cv = it["price"], it["currency"]
                if it["product_note_id"] and it["product_note_id"] in product_map and pv == 0.0:
                    pm = product_map[it["product_note_id"]]
                    pv, cv = pm.get("latest_price", 0.0), pm.get("currency", disp)
                resolved.append({**it, "price": pv, "currency": cv, "converted_price": self.convert_currency(pv, cv, disp)})
            pos = [(idx, x["converted_price"]) for idx, x in enumerate(resolved) if x["converted_price"] > 0]
            out[int(cp.note_id)] = {"display_currency": disp, "summary_notes": cp.summary_notes or "", "items": resolved, "rows": r_map.get(int(cp.id), []), "cheapest_index": min(pos, key=lambda t: t[1])[0] if pos else None}
        return out

    def _sync_comparison_data(self, s, note_id: int, comparison_data: dict[str, Any] | None) -> None:
        if comparison_data is None:
            return
        clean, now = validate_comparison_payload(comparison_data), datetime.now(timezone.utc)
        existing = s.scalars(select(ComparisonProfile).where(ComparisonProfile.note_id == int(note_id))).first()
        if existing is None:
            existing = ComparisonProfile(note_id=int(note_id), display_currency=clean["display_currency"], summary_notes=clean["summary_notes"], created_at=now, updated_at=now)
            s.add(existing); s.flush()
        else:
            existing.display_currency, existing.summary_notes, existing.updated_at = clean["display_currency"], clean["summary_notes"], now
            for old_i in s.scalars(select(ComparisonItem).where(ComparisonItem.comparison_id == int(existing.id))).all():
                s.delete(old_i)
            for old_r in s.scalars(select(ComparisonRow).where(ComparisonRow.comparison_id == int(existing.id))).all():
                s.delete(old_r)
            s.flush()
        for idx, it in enumerate(clean["items"]):
            pid = self._valid_note_fk(s, note_id, it["product_note_id"])
            s.add(ComparisonItem(comparison_id=int(existing.id), product_note_id=pid, name=it["name"], price=it["price"], currency=it["currency"], rating=it["rating"], is_recommended=it["is_recommended"], sort_order=idx))
        for idx, rw in enumerate(clean["rows"]):
            s.add(ComparisonRow(comparison_id=int(existing.id), criterion=rw["criterion"], values_json=json.dumps(rw["values"], ensure_ascii=False), sort_order=idx))
        s.flush()

    @staticmethod
    def _environment_search_blob(ed: dict[str, Any] | None) -> str:
        if not ed:
            return ""
        parts = [ed.get("env_kind", ""), ed.get("station_or_lab", ""), ed.get("measured_at", ""), ed.get("location_title", ""), ed.get("notes", ""), json.dumps(ed.get("weather") or {}, ensure_ascii=False), json.dumps(ed.get("water") or {}, ensure_ascii=False), json.dumps(ed.get("soil") or {}, ensure_ascii=False)]
        parts.extend(f"{m.get('name', '')} {m.get('value', '')}" for m in ed.get("custom_metrics") or [])
        return " ".join(str(x) for x in parts if x).strip()

    def _load_environment_data_map(self, s, notes_by_id, ids=None) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        rows = s.scalars(self._scoped(select(EnvironmentProfile), EnvironmentProfile.note_id, ids)).all()
        notes_by_id.prefetch(int(ep.location_note_id) for ep in rows if ep.location_note_id is not None)
        for ep in rows:
            def _j(raw, default):
                try:
                    return json.loads(raw) if raw else default
                except Exception:
                    return default
            weather, water, soil, custom = _j(ep.weather_json, {}), _j(ep.water_json, {}), _j(ep.soil_json, {}), _j(ep.custom_metrics_json, [])
            lid = int(ep.location_note_id) if ep.location_note_id is not None else None
            out[int(ep.note_id)] = {
                "env_kind": ep.env_kind or "combined", "measured_at": ep.measured_at or "", "station_or_lab": ep.station_or_lab or "",
                "location_note_id": lid, "location_title": first_n_words(notes_by_id[lid].body, COMPOUND_TITLE_MAX_WORDS) if (lid and lid in notes_by_id) else "",
                "weather": weather, "water": water, "water_suitability": assess_water_suitability(_safe_opt_float(water.get("ec")), _safe_opt_float(water.get("ph")), _safe_opt_float(water.get("tds"))),
                "soil": soil, "custom_metrics": custom, "notes": ep.notes or "",
            }
        return out

    def _sync_environment_data(self, s, note_id: int, env_data: dict[str, Any] | None) -> None:
        if env_data is None:
            return
        clean, now = validate_environment_payload(env_data), datetime.now(timezone.utc)
        lid = self._valid_note_fk(s, note_id, clean["location_note_id"])
        wj, waj, sj, cj = json.dumps(clean["weather"], ensure_ascii=False), json.dumps(clean["water"], ensure_ascii=False), json.dumps(clean["soil"], ensure_ascii=False), json.dumps(clean["custom_metrics"], ensure_ascii=False)
        existing = s.scalars(select(EnvironmentProfile).where(EnvironmentProfile.note_id == int(note_id))).first()
        if existing is None:
            s.add(EnvironmentProfile(note_id=int(note_id), env_kind=clean["env_kind"], measured_at=clean["measured_at"], station_or_lab=clean["station_or_lab"], location_note_id=lid, weather_json=wj, water_json=waj, soil_json=sj, custom_metrics_json=cj, notes=clean["notes"], created_at=now, updated_at=now))
        else:
            existing.env_kind, existing.measured_at, existing.station_or_lab, existing.location_note_id, existing.weather_json, existing.water_json, existing.soil_json, existing.custom_metrics_json, existing.notes, existing.updated_at = clean["env_kind"], clean["measured_at"], clean["station_or_lab"], lid, wj, waj, sj, cj, clean["notes"], now
        s.flush()

    @staticmethod
    def _bio_search_blob(bd: dict[str, Any] | None) -> str:
        if not bd:
            return ""
        ms = " ".join(f"{m.get('name', '')} {m.get('value_text', '')} {m.get('unit', '')} {m.get('note', '')}" for m in bd.get("measurements") or [])
        return " ".join(x for x in [
            bd.get("experiment_code", ""), bd.get("replicate", ""), bd.get("species", ""),
            bd.get("stage", ""), bd.get("measured_at", ""), bd.get("template_name", ""),
            bd.get("location_title", ""), bd.get("env_title", ""), bd.get("procedure_title", ""),
            bd.get("notes", ""), ms,
        ] if x).strip()

    def _load_bio_data_map(self, s, notes_by_id, ids=None) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        rows = s.scalars(self._scoped(select(BioProfile), BioProfile.note_id, ids)).all()
        notes_by_id.prefetch(
            int(ref) for bp in rows for ref in (bp.location_note_id, bp.env_note_id, bp.procedure_note_id) if ref is not None
        )
        for bp in rows:
            try:
                ms = json.loads(bp.measurements_json or "[]")
            except Exception:
                ms = []
            _t = lambda nid: first_n_words(notes_by_id[int(nid)].body, COMPOUND_TITLE_MAX_WORDS) if (nid and int(nid) in notes_by_id) else ""
            out[int(bp.note_id)] = {
                "experiment_code": bp.experiment_code or "", "replicate": bp.replicate or "", "species": bp.species or "",
                "stage": bp.stage or "", "measured_at": bp.measured_at or "", "template_name": bp.template_name or "",
                "location_note_id": int(bp.location_note_id) if bp.location_note_id is not None else None, "location_title": _t(bp.location_note_id),
                "env_note_id": int(bp.env_note_id) if bp.env_note_id is not None else None, "env_title": _t(bp.env_note_id),
                "procedure_note_id": int(bp.procedure_note_id) if bp.procedure_note_id is not None else None, "procedure_title": _t(bp.procedure_note_id),
                "measurements": ms, "stats": compute_bio_stats(ms), "notes": bp.notes or "",
            }
        return out

    def _sync_bio_data(self, s, note_id: int, bio_data: dict[str, Any] | None) -> None:
        if bio_data is None:
            return
        clean, now = validate_bio_payload(bio_data), datetime.now(timezone.utc)
        lid = self._valid_note_fk(s, note_id, clean["location_note_id"])
        eid = self._valid_note_fk(s, note_id, clean["env_note_id"])
        pid = self._valid_note_fk(s, note_id, clean["procedure_note_id"])
        mj = json.dumps(clean["measurements"], ensure_ascii=False)
        existing = s.scalars(select(BioProfile).where(BioProfile.note_id == int(note_id))).first()
        if existing is None:
            s.add(BioProfile(note_id=int(note_id), experiment_code=clean["experiment_code"], replicate=clean["replicate"], species=clean["species"], stage=clean["stage"], measured_at=clean["measured_at"], template_name=clean["template_name"], location_note_id=lid, env_note_id=eid, procedure_note_id=pid, measurements_json=mj, notes=clean["notes"], created_at=now, updated_at=now))
        else:
            existing.experiment_code, existing.replicate, existing.species, existing.stage, existing.measured_at, existing.template_name, existing.location_note_id, existing.env_note_id, existing.procedure_note_id, existing.measurements_json, existing.notes, existing.updated_at = clean["experiment_code"], clean["replicate"], clean["species"], clean["stage"], clean["measured_at"], clean["template_name"], lid, eid, pid, mj, clean["notes"], now
        s.flush()

    @staticmethod
    def _engineering_search_blob(ed: dict[str, Any] | None) -> str:
        if not ed:
            return ""
        return " ".join(str(x) for x in [ed.get("scale_unit", ""), ed.get("shape_3d", ""), ed.get("perimeter", ""), ed.get("area", ""), ed.get("volume", ""), ed.get("notes", "")] if x).strip()

    def _load_engineering_data_map(self, s, ids=None) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for ep in s.scalars(self._scoped(select(EngineeringProfile), EngineeringProfile.note_id, ids)).all():
            try:
                sk = json.loads(ep.sketch_json or "{}")
            except Exception:
                sk = {"shapes": []}
            out[int(ep.note_id)] = {"scale_unit": ep.scale_unit or "m", "pixels_per_unit": float(ep.pixels_per_unit or 40.0), "depth_or_height": float(ep.depth_or_height or 0.0), "shape_3d": ep.shape_3d or "prism", "sketch": sk, "perimeter": float(ep.perimeter or 0.0), "area": float(ep.area or 0.0), "volume": float(ep.volume or 0.0), "notes": ep.notes or ""}
        return out

    def _sync_engineering_data(self, s, note_id: int, eng_data: dict[str, Any] | None) -> None:
        if eng_data is None:
            return
        clean, now = validate_engineering_payload(eng_data), datetime.now(timezone.utc)
        sj = json.dumps(clean["sketch"], ensure_ascii=False)
        existing = s.scalars(select(EngineeringProfile).where(EngineeringProfile.note_id == int(note_id))).first()
        if existing is None:
            s.add(EngineeringProfile(note_id=int(note_id), scale_unit=clean["scale_unit"], pixels_per_unit=clean["pixels_per_unit"], depth_or_height=clean["depth_or_height"], shape_3d=clean["shape_3d"], sketch_json=sj, perimeter=clean["perimeter"], area=clean["area"], volume=clean["volume"], notes=clean["notes"], created_at=now, updated_at=now))
        else:
            existing.scale_unit, existing.pixels_per_unit, existing.depth_or_height, existing.shape_3d, existing.sketch_json, existing.perimeter, existing.area, existing.volume, existing.notes, existing.updated_at = clean["scale_unit"], clean["pixels_per_unit"], clean["depth_or_height"], clean["shape_3d"], sj, clean["perimeter"], clean["area"], clean["volume"], clean["notes"], now
        s.flush()

    # ------------------------------------------------------------------
    # Notes Serialization, Listing, CRUD & Pagination
    # ------------------------------------------------------------------
    def _serialize_note(
        self,
        n: Note,
        section_name: str = "",
        comments_count: int = 0,
        images: list[dict[str, Any]] | None = None,
        contact_data: dict[str, Any] | None = None,
        location_data: dict[str, Any] | None = None,
        bookmark_data: dict[str, Any] | None = None,
        citation_data: dict[str, Any] | None = None,
        procedure_data: dict[str, Any] | None = None,
        appointment_data: dict[str, Any] | None = None,
        meter_data: dict[str, Any] | None = None,
        product_data: dict[str, Any] | None = None,
        comparison_data: dict[str, Any] | None = None,
        environment_data: dict[str, Any] | None = None,
        bio_data: dict[str, Any] | None = None,
        engineering_data: dict[str, Any] | None = None,
        linked_locations: list[dict[str, Any]] | None = None,
        related_notes: list[dict[str, Any]] | None = None,
        audio_attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        tags_list = split_tags(n.tags or "")
        ts = n.updated_at or n.created_at
        imgs = images if images is not None else []
        ntype = (n.note_type or "simple").strip().lower()
        default_icons = {"contact": "📇", "location": "🗺️", "bookmark": "🔗", "citation": "❝", "procedure": "🧪", "appointment": "📅", "meter": "⚡", "product": "🏷️", "comparison": "⚖️", "environment": "🌦️", "bio": "🧬", "engineering": "📐"}
        return {
            "id": int(n.id),
            "section_id": int(n.section_id) if n.section_id is not None else None,
            "section_name": section_name,
            "note_type": ntype,
            "icon": n.icon or default_icons.get(ntype, "📝"),
            "body": n.body,
            "plain_body": strip_forum_markup(n.body),
            "excerpt_25": first_n_words(n.body, SECTION_LIST_EXCERPT_WORDS),
            "word_count": count_words(n.body),
            "tags": n.tags or "",
            "tags_list": tags_list,
            "is_general": len(tags_list) == 0,
            "is_pinned": bool(n.is_pinned),
            "comments_count": int(comments_count),
            "images": imgs,
            "image_files": [x["filename"] for x in imgs],
            "contact_data": contact_data,
            "location_data": location_data,
            "bookmark_data": bookmark_data,
            "citation_data": citation_data,
            "procedure_data": procedure_data,
            "appointment_data": appointment_data,
            "meter_data": meter_data,
            "product_data": product_data,
            "comparison_data": comparison_data,
            "environment_data": environment_data,
            "bio_data": bio_data,
            "engineering_data": engineering_data,
            "linked_locations": linked_locations or [],
            "related_notes": related_notes or [],
            "audio_attachments": audio_attachments or [],
            "updated_at": self._format_ts(ts),
            "_raw_ts": ts,
        }

    # ------------------------------------------------------------------
    # Note queries (SQL does the filtering/ordering/paging; only visible rows are hydrated)
    # ------------------------------------------------------------------
    def _serialize_notes(self, s, notes: list[Note]) -> list[dict[str, Any]]:
        """Hydrate notes into UI rows, loading profile/child tables only for these notes (chunked)."""
        out: list[dict[str, Any]] = []
        for i in range(0, len(notes), _IN_CHUNK):
            out.extend(self._serialize_chunk(s, notes[i:i + _IN_CHUNK]))
        return out

    def _serialize_chunk(self, s, notes: list[Note]) -> list[dict[str, Any]]:
        if not notes:
            return []
        ids = [int(n.id) for n in notes]
        types = {(n.note_type or "simple").strip().lower() for n in notes}
        sec_ids = sorted({int(n.section_id) for n in notes if n.section_id is not None})
        sec_names = {int(i): nm for i, nm in s.execute(select(ForumSection.id, ForumSection.name).where(ForumSection.id.in_(sec_ids))).all()} if sec_ids else {}
        comment_counts = {
            int(nid): int(c)
            for nid, c in s.execute(
                select(NoteComment.note_id, func.count()).where(NoteComment.note_id.in_(ids)).group_by(NoteComment.note_id)
            ).all()
        }
        imgs_by_note: dict[int, list[dict[str, Any]]] = {}
        for im in s.scalars(
            select(NoteImage).where(NoteImage.note_id.in_(ids)).order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())
        ).all():
            imgs_by_note.setdefault(int(im.note_id), []).append(self._serialize_image(im))

        audio_by_note: dict[int, list[dict[str, Any]]] = {}
        for au in s.scalars(
            select(AudioAttachment)
            .where(AudioAttachment.note_id.in_(ids), AudioAttachment.comment_id.is_(None))
            .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
        ).all():
            audio_by_note.setdefault(int(au.note_id), []).append(self._serialize_audio(au))

        lookup = _NoteLookup(s, notes)
        contact_map = self._load_contact_data_map(s, ids) if types & {"contact", "location"} else {}
        loc_map: dict[int, dict[str, Any]] = {}
        linked_locs_map: dict[int, list[dict[str, Any]]] = {}
        if types & {"location", "contact"}:
            loc_map, linked_locs_map = self._load_location_data_map(s, lookup, contact_map, ids)
        bookmark_map = self._load_bookmark_data_map(s, ids) if "bookmark" in types else {}
        citation_map = self._load_citation_data_map(s, ids) if "citation" in types else {}
        procedure_map = self._load_procedure_data_map(s, ids) if "procedure" in types else {}
        appointment_map = self._load_appointment_data_map(s, lookup, ids) if "appointment" in types else {}
        related_map = self._load_related_notes_map(s, lookup, ids)
        meter_map = self._load_meter_data_map(s, ids) if "meter" in types else {}
        product_map = self._load_product_data_map(s, ids) if types & {"product", "comparison"} else {}
        comparison_map = self._load_comparison_data_map(s, product_map, ids) if "comparison" in types else {}
        environment_map = self._load_environment_data_map(s, lookup, ids) if "environment" in types else {}
        bio_map = self._load_bio_data_map(s, lookup, ids) if "bio" in types else {}
        engineering_map = self._load_engineering_data_map(s, ids) if "engineering" in types else {}

        out: list[dict[str, Any]] = []
        for n in notes:
            nid = int(n.id)
            nt = (n.note_type or "simple").strip().lower()
            out.append(self._serialize_note(
                n,
                section_name=sec_names.get(int(n.section_id), "") if n.section_id else "",
                comments_count=comment_counts.get(nid, 0),
                images=imgs_by_note.get(nid, []),
                contact_data=contact_map.get(nid) if nt == "contact" else None,
                location_data=loc_map.get(nid) if nt == "location" else None,
                bookmark_data=bookmark_map.get(nid) if nt == "bookmark" else None,
                citation_data=citation_map.get(nid) if nt == "citation" else None,
                procedure_data=procedure_map.get(nid) if nt == "procedure" else None,
                appointment_data=appointment_map.get(nid) if nt == "appointment" else None,
                meter_data=meter_map.get(nid) if nt == "meter" else None,
                product_data=product_map.get(nid) if nt == "product" else None,
                comparison_data=comparison_map.get(nid) if nt == "comparison" else None,
                environment_data=environment_map.get(nid) if nt == "environment" else None,
                bio_data=bio_map.get(nid) if nt == "bio" else None,
                engineering_data=engineering_map.get(nid) if nt == "engineering" else None,
                linked_locations=linked_locs_map.get(nid, []),
                related_notes=related_map.get(nid, []),
                audio_attachments=audio_by_note.get(nid, []),
            ))
        return out

    # -- search pre-filter (SQL, superset of the exact Python rule) ------------------------------
    def _profile_hits(self, token: str):
        """Subquery of note ids whose profile/child rows contain `token` in any column (as text)."""
        selects = []
        for prof, kids in _PROFILE_SEARCH_SOURCES:
            cols = [cast(c, String) for c in _text_columns(prof)]
            if cols:
                selects.append(select(prof.note_id).where(or_(*[_text_match(c, token) for c in cols])))
            for kid, fk in kids:
                kcols = [cast(c, String) for c in _text_columns(kid)]
                if kcols:
                    selects.append(
                        select(prof.note_id).join(kid, getattr(kid, fk) == prof.id).where(or_(*[_text_match(c, token) for c in kcols]))
                    )
        # titles of linked notes are part of the blobs (e.g. an appointment shows the linked note's title)
        for prof, link_attr in _PROFILE_LINK_COLUMNS:
            link_col = getattr(prof, link_attr)
            linked_ids = select(link_col).where(link_col.is_not(None))
            hit_ids = select(Note.id).where(Note.id.in_(linked_ids)).where(_text_match(Note.body, token))
            selects.append(select(prof.note_id).where(link_col.in_(hit_ids)))
        # LocationProfile inherits home_address / work_address from its linked ContactProfile
        selects.append(
            select(LocationProfile.note_id)
            .join(ContactProfile, ContactProfile.note_id == LocationProfile.contact_note_id)
            .where(or_(_text_match(ContactProfile.home_address, token), _text_match(ContactProfile.work_address, token)))
        )
        # LocationPoint lat,lng combined string (e.g. "29.96,31.25")
        selects.append(
            select(LocationProfile.note_id)
            .join(LocationPoint, LocationPoint.location_id == LocationProfile.id)
            .where(_text_match(cast(LocationPoint.latitude, String) + "," + cast(LocationPoint.longitude, String), token))
        )
        return union_all(*selects).subquery().select()

    def _token_clause(self, token: str, sec_rows: list[dict[str, Any]]):
        parts = [_text_match(Note.body, token), _text_match(Note.tags, token)]
        sec_ids = [int(r["id"]) for r in sec_rows if token in str(r["name"]).lower()]
        if sec_ids:
            parts.append(Note.section_id.in_(sec_ids))
        parts.append(Note.id.in_(
            select(NoteImage.note_id).where(or_(*[
                _text_match(c, token)
                for c in (NoteImage.caption, NoteImage.people, NoteImage.objects, NoteImage.actions, NoteImage.object_properties)
            ]))
        ))
        parts.append(Note.id.in_(self._profile_hits(token)))
        return or_(*parts)

    def _query_notes(
        self,
        q: str = "",
        filter_mode: str = "all",
        tag_filter: str = "",
        section_id: int | None = None,
        note_types: list[str] | set[str] | None = None,
        offset: int = 0,
        limit: int | None = None,
        order: str = "pinned",
    ) -> tuple[list[dict[str, Any]], int]:
        """Core query: returns (rows for the requested window, total matching rows).

        order="pinned": pinned first then newest (section pages); order="recent": newest first (search).
        Without a text/tag query everything (filter, order, count, window) happens in SQL.
        With a query, SQL narrows to candidates (LIKE superset) and Python applies the exact old rule.
        """
        query_l = (q or "").strip().lower()
        t_filter = (tag_filter or "").strip().lstrip("#").strip().lower()
        if note_types is not None:
            allowed = {str(t).strip().lower() for t in note_types if str(t).strip()}
            if not allowed:
                return [], 0
        else:
            allowed = None

        conds = []
        if section_id is not None:
            conds.append(Note.section_id == int(section_id))
        if allowed:
            want_voice = "voice" in allowed
            other_types = allowed - {"voice"}
            type_clauses = []
            if want_voice:
                type_clauses.append(Note.id.in_(select(AudioAttachment.note_id)))
            if other_types:
                if "simple" in other_types:
                    type_clauses.append(or_(Note.note_type.in_(sorted(other_types)), Note.note_type.is_(None), Note.note_type == ""))
                else:
                    type_clauses.append(Note.note_type.in_(sorted(other_types)))
            if len(type_clauses) == 1:
                conds.append(type_clauses[0])
            elif type_clauses:
                conds.append(or_(*type_clauses))
        if filter_mode == "pinned":
            conds.append(Note.is_pinned.is_(True))
        elif filter_mode == "general":
            conds.append(Note.tags == "")
        if order == "recent":
            order_by = (Note.updated_at.desc(), Note.id.desc())
        else:
            order_by = (Note.is_pinned.desc(), Note.updated_at.desc(), Note.id.desc())

        clean_offset = max(0, int(offset))
        clean_limit = None if limit is None else max(0, int(limit))
        win_end = None if clean_limit is None else clean_offset + clean_limit

        with self.db.session() as s:
            if not query_l and not t_filter:
                total = int(s.scalar(select(func.count()).select_from(Note).where(*conds)) or 0)
                stmt = select(Note).where(*conds).order_by(*order_by)
                if clean_limit is not None:
                    stmt = stmt.limit(clean_limit)
                if clean_offset:
                    stmt = stmt.offset(clean_offset)
                return self._serialize_notes(s, s.scalars(stmt).all()), total

            # ---- candidate path (text / tag search) ----
            sec_rows = self._sections_cached()
            sec_name_by_id = {int(r["id"]): str(r["name"]) for r in sec_rows}
            if t_filter:
                conds.append(_text_match(Note.tags, t_filter))
            if query_l:
                for tok in query_l.split():
                    conds.append(self._token_clause(tok, sec_rows))
            cands = s.scalars(select(Note).where(*conds).order_by(*order_by).limit(_CANDIDATE_CAP)).all()

            kept: list[Note] = []
            serialized_stage2: dict[int, dict[str, Any]] = {}
            if t_filter:
                cands = [n for n in cands if any(t.lower() == t_filter for t in split_tags(n.tags or ""))]
            if not query_l:
                kept = list(cands)
            else:
                # stage 1: cheap check on body/tags/section/image descriptors (no profile loading)
                cand_ids = [int(n.id) for n in cands]
                img_hay: dict[int, list[str]] = {}
                for i in range(0, len(cand_ids), _IN_CHUNK):
                    for im in s.scalars(select(NoteImage).where(NoteImage.note_id.in_(cand_ids[i:i + _IN_CHUNK]))).all():
                        img_hay.setdefault(int(im.note_id), []).append(self._serialize_image(im).get("descriptor_summary", ""))
                undecided: list[Note] = []
                for n in cands:
                    cheap = " ".join([
                        strip_forum_markup(n.body), n.tags or "", sec_name_by_id.get(int(n.section_id), "") if n.section_id else "",
                        " ".join(img_hay.get(int(n.id), [])),
                    ]).lower()
                    (kept if query_l in cheap else undecided).append(n)
                # stage 2: full blob check (profiles, children, linked titles) for the rest
                undecided_by_id = {int(n.id): n for n in undecided}
                for row in self._serialize_notes(s, undecided):
                    hay = " ".join([
                        row["plain_body"], row["tags"], row["section_name"],
                        " ".join(x.get("descriptor_summary", "") for x in row["images"]),
                        self._contact_search_blob(row.get("contact_data")),
                        self._location_search_blob(row.get("location_data")),
                        self._bookmark_search_blob(row.get("bookmark_data")),
                        self._citation_search_blob(row.get("citation_data")),
                        self._procedure_search_blob(row.get("procedure_data")),
                        self._appointment_search_blob(row.get("appointment_data")),
                        self._meter_search_blob(row.get("meter_data")),
                        self._product_search_blob(row.get("product_data")),
                        self._comparison_search_blob(row.get("comparison_data")),
                        self._environment_search_blob(row.get("environment_data")),
                        self._bio_search_blob(row.get("bio_data")),
                        self._engineering_search_blob(row.get("engineering_data")),
                    ]).lower()
                    if query_l in hay:
                        rid = int(row["id"])
                        serialized_stage2[rid] = row
                        kept.append(undecided_by_id[rid])
                if order == "recent":
                    kept.sort(key=lambda n: (self._dt_sort_key(n.updated_at or n.created_at), int(n.id)), reverse=True)
                else:
                    kept.sort(key=lambda n: (bool(n.is_pinned), self._dt_sort_key(n.updated_at or n.created_at), int(n.id)), reverse=True)

            total = len(kept)
            window = kept[clean_offset:win_end]
            to_serialize = [n for n in window if int(n.id) not in serialized_stage2]
            fresh_map = {int(r["id"]): r for r in self._serialize_notes(s, to_serialize)} if to_serialize else {}
            out_rows = [serialized_stage2.get(int(n.id)) or fresh_map[int(n.id)] for n in window]
            return out_rows, total

    def list_notes(
        self,
        q: str = "",
        filter_mode: str = "all",
        tag_filter: str = "",
        section_id: int | None = None,
        note_types: list[str] | set[str] | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Filtered, ordered notes. Pass `limit` (and `offset`) whenever the caller does not need every row."""
        rows, _total = self._query_notes(q, filter_mode, tag_filter, section_id, note_types, offset=offset, limit=limit)
        return rows

    def list_notes_page(
        self,
        page: int = 1,
        page_size: int | None = None,
        q: str = "",
        filter_mode: str = "all",
        tag_filter: str = "",
        section_id: int | None = None,
        note_types: list[str] | set[str] | None = None,
    ) -> dict[str, Any]:
        """One page of notes straight from SQL (count + LIMIT/OFFSET). Same shape as `paginate_notes`."""
        size = max(1, int(page_size if page_size is not None else self.get_page_size()))
        want = max(1, int(page))
        rows, total = self._query_notes(q, filter_mode, tag_filter, section_id, note_types, offset=(want - 1) * size, limit=size)
        total_pages = max(1, math.ceil(total / size)) if total > 0 else 1
        cur = min(want, total_pages)
        if cur != want:  # requested page is past the end (e.g. after deleting the last note of a page)
            rows, total = self._query_notes(q, filter_mode, tag_filter, section_id, note_types, offset=(cur - 1) * size, limit=size)
        return {"items": rows, "page": cur, "total_pages": total_pages, "page_size": size, "total_items": total}

    def list_link_candidates(
        self, note_types: list[str] | None = None, limit: int = 500, include_ids: list[int] | None = None
    ) -> list[dict[str, Any]]:
        """Bounded list for 'link to note' pickers: newest `limit` notes + any ids that are already linked."""
        rows = self.list_notes(note_types=note_types, limit=limit)
        have = {int(r["id"]) for r in rows}
        for nid in include_ids or []:
            if nid is None or int(nid) in have:
                continue
            extra = self.get_note(int(nid))
            if extra is not None and (not note_types or extra["note_type"] in {str(t).lower() for t in note_types}):
                rows.append(extra)
                have.add(int(nid))
        return rows

    def get_note(self, note_id: int) -> dict[str, Any] | None:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                return None
            return self._serialize_chunk(s, [note])[0]

    def _delete_note_profile(self, s, note_id: int, old_type: str) -> None:
        profile_models = {
            "contact": ContactProfile,
            "location": LocationProfile,
            "bookmark": BookmarkProfile,
            "citation": CitationProfile,
            "procedure": ProcedureProfile,
            "appointment": AppointmentProfile,
            "meter": MeterProfile,
            "product": ProductProfile,
            "comparison": ComparisonProfile,
            "environment": EnvironmentProfile,
            "bio": BioProfile,
            "engineering": EngineeringProfile,
        }
        model = profile_models.get((old_type or "").strip().lower())
        if model is None:
            return
        for row in s.scalars(select(model).where(model.note_id == int(note_id))).all():
            s.delete(row)
        s.flush()

    def create_note(
        self,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        section_id: int | None = None,
        icon: str | None = None,
        image_paths: list[Any] | None = None,
        note_type: str = "simple",
        contact_data: dict[str, Any] | None = None,
        location_data: dict[str, Any] | None = None,
        bookmark_data: dict[str, Any] | None = None,
        citation_data: dict[str, Any] | None = None,
        procedure_data: dict[str, Any] | None = None,
        appointment_data: dict[str, Any] | None = None,
        meter_data: dict[str, Any] | None = None,
        product_data: dict[str, Any] | None = None,
        comparison_data: dict[str, Any] | None = None,
        environment_data: dict[str, Any] | None = None,
        bio_data: dict[str, Any] | None = None,
        engineering_data: dict[str, Any] | None = None,
        related_note_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        clean_type = (note_type or "simple").strip().lower()
        if clean_type not in SUPPORTED_NOTE_TYPES:
            raise ValueError(f"UNSUPPORTED_NOTE_TYPE:{clean_type}")
        if clean_type == "contact":
            validate_contact_payload(contact_data)
        elif clean_type == "location":
            validate_location_payload(location_data)
        elif clean_type == "bookmark":
            validate_bookmark_payload(bookmark_data)
        elif clean_type == "citation":
            validate_citation_payload(citation_data)
        elif clean_type == "procedure":
            validate_procedure_payload(procedure_data)
        elif clean_type == "appointment":
            validate_appointment_payload(appointment_data)
            if not (body or "").strip() and appointment_data and appointment_data.get("linked_note_id"):
                ln = self.get_note(int(appointment_data["linked_note_id"]))
                if ln:
                    body = first_n_words(ln["body"], COMPOUND_TITLE_MAX_WORDS)
        elif clean_type == "meter":
            validate_meter_payload(meter_data)
        elif clean_type == "product":
            validate_product_payload(product_data)
        elif clean_type == "comparison":
            validate_comparison_payload(comparison_data)
        elif clean_type == "environment":
            validate_environment_payload(environment_data)
        elif clean_type == "bio":
            validate_bio_payload(bio_data)
        elif clean_type == "engineering":
            validate_engineering_payload(engineering_data)

        norm_specs = self._normalize_image_specs(image_paths)
        clean_body = validate_note_body(body, note_type=clean_type)
        clean_tags = normalize_tags(tags)
        default_icons = {"contact": "📇", "location": "🗺️", "bookmark": "🔗", "citation": "❝", "procedure": "🧪", "appointment": "📅", "meter": "⚡", "product": "🏷️", "comparison": "⚖️", "environment": "🌦️", "bio": "🧬", "engineering": "📐"}
        clean_icon = (icon or "").strip() or default_icons.get(clean_type, "📝")
        now = datetime.now(timezone.utc)

        newly_created_imgs: list[str] = []
        try:
            with self.db.session() as s:
                if section_id is None:
                    first_open = s.scalars(
                        select(ForumSection).where(ForumSection.accepts_notes.is_(True)).order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
                    ).first()
                    if first_open is None:
                        raise ValueError("NOTE_REQUIRES_OPEN_SECTION")
                    target_sec_id = int(first_open.id)
                else:
                    sec = s.get(ForumSection, int(section_id))
                    if sec is None:
                        raise ValueError("SECTION_NOT_FOUND")
                    if not sec.accepts_notes:
                        raise ValueError("SECTION_DOES_NOT_ACCEPT_NOTES")
                    target_sec_id = int(sec.id)

                note = Note(
                    section_id=target_sec_id, note_type=clean_type, icon=clean_icon,
                    body=clean_body, tags=clean_tags, is_pinned=bool(is_pinned),
                    created_at=now, updated_at=now,
                )
                s.add(note)
                s.flush()
                nid = int(note.id)
                if norm_specs:
                    _removed, newly_created_imgs = self._sync_note_images(s, nid, norm_specs)
                if clean_type == "contact":
                    self._sync_contact_data(s, nid, contact_data or {})
                elif clean_type == "location":
                    self._sync_location_data(s, nid, location_data or {})
                elif clean_type == "bookmark":
                    self._sync_bookmark_data(s, nid, bookmark_data or {})
                elif clean_type == "citation":
                    self._sync_citation_data(s, nid, citation_data or {})
                elif clean_type == "procedure":
                    self._sync_procedure_data(s, nid, procedure_data or {})
                elif clean_type == "appointment":
                    self._sync_appointment_data(s, nid, appointment_data or {})
                elif clean_type == "meter":
                    self._sync_meter_data(s, nid, meter_data or {})
                elif clean_type == "product":
                    self._sync_product_data(s, nid, product_data or {})
                elif clean_type == "comparison":
                    self._sync_comparison_data(s, nid, comparison_data or {})
                elif clean_type == "environment":
                    self._sync_environment_data(s, nid, environment_data or {})
                elif clean_type == "bio":
                    self._sync_bio_data(s, nid, bio_data or {})
                elif clean_type == "engineering":
                    self._sync_engineering_data(s, nid, engineering_data or {})
                if clean_type != "simple" and related_note_ids:
                    self._sync_related_compound_notes(s, nid, related_note_ids)
        except Exception:
            for fn in newly_created_imgs:
                try:
                    (self.db.images_dir / fn).unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        created = self.get_note(nid)
        assert created is not None
        return created

    def update_note(
        self,
        note_id: int,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        section_id: int | None = None,
        icon: str | None = None,
        image_paths: list[Any] | None = None,
        note_type: str | None = None,
        contact_data: dict[str, Any] | None = None,
        location_data: dict[str, Any] | None = None,
        bookmark_data: dict[str, Any] | None = None,
        citation_data: dict[str, Any] | None = None,
        procedure_data: dict[str, Any] | None = None,
        appointment_data: dict[str, Any] | None = None,
        meter_data: dict[str, Any] | None = None,
        product_data: dict[str, Any] | None = None,
        comparison_data: dict[str, Any] | None = None,
        environment_data: dict[str, Any] | None = None,
        bio_data: dict[str, Any] | None = None,
        engineering_data: dict[str, Any] | None = None,
        related_note_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        norm_specs = self._normalize_image_specs(image_paths)
        clean_tags = normalize_tags(tags)
        removed_imgs: list[str] = []
        newly_created_imgs: list[str] = []
        try:
            with self.db.session() as s:
                note = s.get(Note, int(note_id))
                if note is None:
                    raise ValueError("NOTE_NOT_FOUND")
                old_type = (note.note_type or "simple").strip().lower()
                effective_type = (note_type or old_type or "simple").strip().lower()
                if effective_type not in SUPPORTED_NOTE_TYPES:
                    raise ValueError(f"UNSUPPORTED_NOTE_TYPE:{effective_type}")
                type_changed = effective_type != old_type

                if effective_type == "contact" and (contact_data is not None or type_changed):
                    validate_contact_payload(contact_data)
                elif effective_type == "location" and (location_data is not None or type_changed):
                    validate_location_payload(location_data)
                elif effective_type == "bookmark" and (bookmark_data is not None or type_changed):
                    validate_bookmark_payload(bookmark_data)
                elif effective_type == "citation" and (citation_data is not None or type_changed):
                    validate_citation_payload(citation_data)
                elif effective_type == "procedure" and (procedure_data is not None or type_changed):
                    validate_procedure_payload(procedure_data)
                elif effective_type == "appointment" and (appointment_data is not None or type_changed):
                    validate_appointment_payload(appointment_data)
                elif effective_type == "meter" and (meter_data is not None or type_changed):
                    validate_meter_payload(meter_data)
                elif effective_type == "product" and (product_data is not None or type_changed):
                    validate_product_payload(product_data)
                elif effective_type == "comparison" and (comparison_data is not None or type_changed):
                    validate_comparison_payload(comparison_data)
                elif effective_type == "environment" and (environment_data is not None or type_changed):
                    validate_environment_payload(environment_data)
                elif effective_type == "bio" and (bio_data is not None or type_changed):
                    validate_bio_payload(bio_data)
                elif effective_type == "engineering" and (engineering_data is not None or type_changed):
                    validate_engineering_payload(engineering_data)

                clean_body = validate_note_body(body, note_type=effective_type)
                if section_id is not None:
                    sec = s.get(ForumSection, int(section_id))
                    if sec is None:
                        raise ValueError("SECTION_NOT_FOUND")
                    if not sec.accepts_notes:
                        raise ValueError("SECTION_DOES_NOT_ACCEPT_NOTES")
                    note.section_id = int(sec.id)
                elif note.section_id is None:
                    raise ValueError("NOTE_REQUIRES_OPEN_SECTION")

                if type_changed:
                    self._delete_note_profile(s, int(note.id), old_type)
                    if effective_type == "simple":
                        self._sync_related_compound_notes(s, int(note.id), [])

                note.note_type = effective_type
                note.body = clean_body
                note.tags = clean_tags
                if icon is not None and icon.strip():
                    note.icon = icon.strip()
                note.is_pinned = bool(is_pinned)
                note.updated_at = datetime.now(timezone.utc)
                if norm_specs is not None:
                    removed_imgs, newly_created_imgs = self._sync_note_images(s, int(note.id), norm_specs)
                if effective_type == "contact":
                    self._sync_contact_data(s, int(note.id), contact_data if contact_data is not None else ({} if type_changed else None))
                elif effective_type == "location":
                    self._sync_location_data(s, int(note.id), location_data if location_data is not None else ({} if type_changed else None))
                elif effective_type == "bookmark":
                    self._sync_bookmark_data(s, int(note.id), bookmark_data if bookmark_data is not None else ({} if type_changed else None))
                elif effective_type == "citation":
                    self._sync_citation_data(s, int(note.id), citation_data if citation_data is not None else ({} if type_changed else None))
                elif effective_type == "procedure":
                    self._sync_procedure_data(s, int(note.id), procedure_data if procedure_data is not None else ({} if type_changed else None))
                elif effective_type == "appointment":
                    self._sync_appointment_data(s, int(note.id), appointment_data if appointment_data is not None else ({} if type_changed else None))
                elif effective_type == "meter":
                    self._sync_meter_data(s, int(note.id), meter_data if meter_data is not None else ({} if type_changed else None))
                elif effective_type == "product":
                    self._sync_product_data(s, int(note.id), product_data if product_data is not None else ({} if type_changed else None))
                elif effective_type == "comparison":
                    self._sync_comparison_data(s, int(note.id), comparison_data if comparison_data is not None else ({} if type_changed else None))
                elif effective_type == "environment":
                    self._sync_environment_data(s, int(note.id), environment_data if environment_data is not None else ({} if type_changed else None))
                elif effective_type == "bio":
                    self._sync_bio_data(s, int(note.id), bio_data if bio_data is not None else ({} if type_changed else None))
                elif effective_type == "engineering":
                    self._sync_engineering_data(s, int(note.id), engineering_data if engineering_data is not None else ({} if type_changed else None))
                if effective_type != "simple" and related_note_ids is not None:
                    self._sync_related_compound_notes(s, int(note.id), related_note_ids)
                s.flush()
        except Exception:
            for fn in newly_created_imgs:
                try:
                    (self.db.images_dir / fn).unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        for fn in removed_imgs:
            self._cleanup_orphan_image_file(fn)
        updated = self.get_note(int(note_id))
        assert updated is not None
        return updated

    def toggle_pin(self, note_id: int) -> dict[str, Any]:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                raise ValueError("NOTE_NOT_FOUND")
            note.is_pinned = not bool(note.is_pinned)
            note.updated_at = datetime.now(timezone.utc)
            s.flush()
        updated = self.get_note(int(note_id))
        assert updated is not None
        return updated

    def delete_note(self, note_id: int) -> bool:
        orphan_imgs: list[str] = []
        orphan_audios: list[str] = []
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                return False
            imgs = s.scalars(select(NoteImage).where(NoteImage.note_id == int(note_id))).all()
            orphan_imgs = [im.filename for im in imgs]
            cids = [int(c.id) for c in s.scalars(select(NoteComment).where(NoteComment.note_id == int(note_id))).all()]
            au_cond = (
                or_(AudioAttachment.note_id == int(note_id), AudioAttachment.comment_id.in_(cids))
                if cids
                else (AudioAttachment.note_id == int(note_id))
            )
            orphan_audios = [a.filename for a in s.scalars(select(AudioAttachment).where(au_cond)).all()]
            s.delete(note)
        for fn in orphan_imgs:
            self._cleanup_orphan_image_file(fn)
        for fn in orphan_audios:
            self._cleanup_orphan_audio_file(fn)
        return True

    def get_page_size(self) -> int:
        try:
            val = int(self.get_setting("page_size", str(DEFAULT_PAGE_SIZE)))
            return val if val >= 1 else DEFAULT_PAGE_SIZE
        except ValueError:
            return DEFAULT_PAGE_SIZE

    def set_page_size(self, page_size: int) -> int:
        clean = max(1, int(page_size))
        self.set_setting("page_size", str(clean))
        return clean

    def paginate_notes(self, items: list[dict[str, Any]], page: int = 1, page_size: int | None = None) -> dict[str, Any]:
        size = max(1, int(page_size if page_size is not None else self.get_page_size()))
        total_items = len(items)
        total_pages = max(1, math.ceil(total_items / size)) if total_items > 0 else 1
        cur_page = min(max(1, int(page)), total_pages)
        start = (cur_page - 1) * size
        return {
            "items": items[start:start + size],
            "page": cur_page,
            "total_pages": total_pages,
            "page_size": size,
            "total_items": total_items,
        }

    def list_comments(self, note_id: int) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.scalars(
                select(NoteComment)
                .where(NoteComment.note_id == int(note_id))
                .order_by(NoteComment.created_at.asc(), NoteComment.id.asc())
            ).all()
            cids = [int(c.id) for c in rows]
            audio_by_comment: dict[int, list[dict[str, Any]]] = {}
            if cids:
                for i in range(0, len(cids), _IN_CHUNK):
                    for au in s.scalars(
                        select(AudioAttachment)
                        .where(AudioAttachment.comment_id.in_(cids[i:i + _IN_CHUNK]))
                        .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
                    ).all():
                        if au.comment_id is not None:
                            audio_by_comment.setdefault(int(au.comment_id), []).append(self._serialize_audio(au))
            return [self._serialize_comment(c, audio_by_comment.get(int(c.id), [])) for c in rows]

    def _prepare_audio_file(self, source_path: str | Path) -> tuple[str, str, bool]:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("AUDIO_FILE_NOT_FOUND")
        ext = src.suffix.lower() or ".wav"
        try:
            in_audio_dir = src.resolve().parent == self.db.audio_dir.resolve()
        except OSError:
            in_audio_dir = False
        if in_audio_dir:
            return src.name, src.stem, False
        fn = f"audio_{uuid.uuid4().hex[:12]}{ext}"
        shutil.copy2(src, self.db.audio_dir / fn)
        return fn, src.stem, True

    def add_comment(
        self,
        note_id: int,
        body: str,
        icon: str | None = None,
        *,
        audio_path: str | Path | None = None,
        audio_duration_ms: int = 0,
        audio_title: str = "",
    ) -> dict[str, Any]:
        clean_body = (body or "").strip()
        if not clean_body and not audio_path:
            raise ValueError("EMPTY_COMMENT_BODY")
        if not clean_body and audio_path:
            clean_body = audio_title.strip() or "🎙️"
        if audio_path:
            ap = Path(audio_path).expanduser()
            if not ap.exists() or not ap.is_file():
                raise ValueError("AUDIO_FILE_NOT_FOUND")
        now = datetime.now(timezone.utc)
        copied_fn: str | None = None
        try:
            with self.db.session() as s:
                if s.get(Note, int(note_id)) is None:
                    raise ValueError("NOTE_NOT_FOUND")
                c = NoteComment(
                    note_id=int(note_id),
                    icon=(icon or "").strip() or ("🎙️" if audio_path else "💬"),
                    body=clean_body,
                    created_at=now,
                    updated_at=now,
                )
                s.add(c)
                s.flush()
                audios: list[dict[str, Any]] = []
                if audio_path:
                    fn, stem, created_file = self._prepare_audio_file(audio_path)
                    if created_file:
                        copied_fn = fn
                    au = AudioAttachment(
                        note_id=int(note_id),
                        comment_id=int(c.id),
                        filename=fn,
                        title=(audio_title or "").strip() or stem,
                        icon=self._pick_fresh_voice_icon(s),
                        duration_ms=max(0, int(audio_duration_ms or 0)),
                        created_at=now,
                    )
                    s.add(au)
                    s.flush()
                    audios.append(self._serialize_audio(au))
                return self._serialize_comment(c, audios)
        except Exception:
            if copied_fn:
                try:
                    (self.db.audio_dir / copied_fn).unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    def update_comment(self, comment_id: int, body: str, icon: str | None = None) -> dict[str, Any]:
        clean_body = (body or "").strip()
        if not clean_body:
            raise ValueError("EMPTY_COMMENT_BODY")
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            c = s.get(NoteComment, int(comment_id))
            if c is None:
                raise ValueError("COMMENT_NOT_FOUND")
            c.body = clean_body
            if icon is not None and icon.strip():
                c.icon = icon.strip()
            c.updated_at = now
            s.flush()
            aus = [
                self._serialize_audio(a)
                for a in s.scalars(
                    select(AudioAttachment)
                    .where(AudioAttachment.comment_id == int(c.id))
                    .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
                ).all()
            ]
            return self._serialize_comment(c, aus)

    def delete_comment(self, comment_id: int) -> bool:
        orphan_audios: list[str] = []
        with self.db.session() as s:
            c = s.get(NoteComment, int(comment_id))
            if c is None:
                return False
            orphan_audios = [
                a.filename
                for a in s.scalars(select(AudioAttachment).where(AudioAttachment.comment_id == int(comment_id))).all()
            ]
            s.delete(c)
        for fn in orphan_audios:
            self._cleanup_orphan_audio_file(fn)
        return True

    # ------------------------------------------------------------------
    # v1.4.0 Hierarchical Favorites (Nested Folders & Pages)
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_fav_kind(node_kind: str | None) -> str:
        return "folder" if str(node_kind or "").strip().lower() == "folder" else "page"

    @staticmethod
    def _default_fav_icon(node_kind: str) -> str:
        return "📁" if node_kind == "folder" else "📄"

    def list_favorite_lists(self, *, parent_id: int | None = None, all_nodes: bool = True) -> list[dict[str, Any]]:
        """Return favorites folders & pages in depth-first tree order (or direct children of `parent_id`)."""
        with self.db.session() as s:
            lists = s.scalars(
                select(FavoriteList).order_by(FavoriteList.sort_order.asc(), FavoriteList.id.asc())
            ).all()
            item_counts = {
                int(lid): int(cnt)
                for lid, cnt in s.execute(
                    select(FavoriteListItem.list_id, func.count()).group_by(FavoriteListItem.list_id)
                ).all()
            }
            by_id: dict[int, FavoriteList] = {int(fl.id): fl for fl in lists}
            children_map: dict[int | None, list[FavoriteList]] = {}
            for fl in lists:
                pid = int(fl.parent_id) if (fl.parent_id is not None and int(fl.parent_id) in by_id) else None
                children_map.setdefault(pid, []).append(fl)

            # Sort folders before pages at the same level while preserving sort_order within each kind
            for pid, grp in children_map.items():
                grp.sort(key=lambda x: (0 if self._normalize_fav_kind(x.node_kind) == "folder" else 1, int(x.sort_order or 0), int(x.id)))

            def _serialize(fl: FavoriteList, depth: int) -> dict[str, Any]:
                fid = int(fl.id)
                kind = self._normalize_fav_kind(fl.node_kind)
                kids = children_map.get(fid, [])
                subfolders_cnt = sum(1 for k in kids if self._normalize_fav_kind(k.node_kind) == "folder")
                pages_cnt = sum(1 for k in kids if self._normalize_fav_kind(k.node_kind) == "page")
                return {
                    "id": fid,
                    "parent_id": int(fl.parent_id) if (fl.parent_id is not None and int(fl.parent_id) in by_id) else None,
                    "node_kind": kind,
                    "name": fl.name,
                    "icon": (fl.icon or "").strip() or self._default_fav_icon(kind),
                    "description": fl.description or "",
                    "sort_order": int(fl.sort_order or 0),
                    "items_count": item_counts.get(fid, 0),
                    "children_count": len(kids),
                    "subfolders_count": subfolders_cnt,
                    "pages_count": pages_cnt,
                    "depth": depth,
                }

            if not all_nodes:
                target_pid = int(parent_id) if parent_id is not None else None
                return [_serialize(fl, 0) for fl in children_map.get(target_pid, [])]

            ordered: list[dict[str, Any]] = []
            visited: set[int] = set()

            def _walk(pid: int | None, depth: int) -> None:
                for fl in children_map.get(pid, []):
                    fid = int(fl.id)
                    if fid in visited:
                        continue
                    visited.add(fid)
                    ordered.append(_serialize(fl, depth))
                    _walk(fid, depth + 1)

            _walk(None, 0)
            for fl in lists:
                fid = int(fl.id)
                if fid not in visited:
                    visited.add(fid)
                    ordered.append(_serialize(fl, 0))
            return ordered

    def get_favorite_list(self, list_id: int) -> dict[str, Any] | None:
        with self.db.session() as s:
            fl = s.get(FavoriteList, int(list_id))
            if fl is None:
                return None
            fid = int(fl.id)
            kind = self._normalize_fav_kind(fl.node_kind)
            cnt = int(
                s.scalar(select(func.count()).select_from(FavoriteListItem).where(FavoriteListItem.list_id == fid)) or 0
            )
            kids = s.scalars(select(FavoriteList).where(FavoriteList.parent_id == fid)).all()
            subfolders_cnt = sum(1 for k in kids if self._normalize_fav_kind(k.node_kind) == "folder")
            pages_cnt = sum(1 for k in kids if self._normalize_fav_kind(k.node_kind) == "page")
            return {
                "id": fid,
                "parent_id": int(fl.parent_id) if fl.parent_id is not None else None,
                "node_kind": kind,
                "name": fl.name,
                "icon": (fl.icon or "").strip() or self._default_fav_icon(kind),
                "description": fl.description or "",
                "sort_order": int(fl.sort_order or 0),
                "items_count": cnt,
                "children_count": len(kids),
                "subfolders_count": subfolders_cnt,
                "pages_count": pages_cnt,
            }

    def get_favorite_breadcrumb(self, list_id: int) -> list[dict[str, Any]]:
        """Return ancestor chain from root favorites folder down to `list_id` (cycle-safe)."""
        chain: list[dict[str, Any]] = []
        seen: set[int] = set()
        cur_id: int | None = int(list_id)
        while cur_id is not None and cur_id not in seen:
            seen.add(cur_id)
            node = self.get_favorite_list(cur_id)
            if node is None:
                break
            chain.append(node)
            cur_id = node.get("parent_id")
        chain.reverse()
        return chain

    def create_favorite_list(
        self,
        name: str,
        icon: str | None = None,
        description: str = "",
        *,
        parent_id: int | None = None,
        node_kind: str = "page",
    ) -> dict[str, Any]:
        clean = (name or "").strip()
        if not clean:
            raise ValueError("FAVORITE_LIST_NAME_REQUIRED")
        kind = self._normalize_fav_kind(node_kind)
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            pid: int | None = None
            if parent_id is not None:
                parent = s.get(FavoriteList, int(parent_id))
                if parent is None:
                    raise ValueError("FAVORITE_PARENT_NOT_FOUND")
                if self._normalize_fav_kind(parent.node_kind) != "folder":
                    raise ValueError("FAVORITE_PARENT_MUST_BE_FOLDER")
                pid = int(parent.id)
            max_order = int(
                s.scalar(select(func.max(FavoriteList.sort_order)).where(FavoriteList.parent_id == pid)) or 0
            )
            fl = FavoriteList(
                parent_id=pid,
                node_kind=kind,
                name=clean,
                icon=(icon or "").strip() or self._default_fav_icon(kind),
                description=(description or "").strip(),
                sort_order=max_order + 1,
                created_at=now,
                updated_at=now,
            )
            s.add(fl)
            s.flush()
            fid = int(fl.id)
        return self.get_favorite_list(fid) or {}

    def update_favorite_list(
        self,
        list_id: int,
        *,
        name: str | None = None,
        icon: str | None = None,
        description: str | None = None,
        parent_id: int | None = None,
        update_parent: bool = False,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            fl = s.get(FavoriteList, int(list_id))
            if fl is None:
                raise ValueError("FAVORITE_LIST_NOT_FOUND")
            if name is not None:
                clean = name.strip()
                if not clean:
                    raise ValueError("FAVORITE_LIST_NAME_REQUIRED")
                fl.name = clean
            if icon is not None and icon.strip():
                fl.icon = icon.strip()
            if description is not None:
                fl.description = description.strip()
            if update_parent:
                if parent_id is None:
                    fl.parent_id = None
                else:
                    pid = int(parent_id)
                    if pid == int(fl.id):
                        raise ValueError("FAVORITE_CYCLE_NOT_ALLOWED")
                    parent = s.get(FavoriteList, pid)
                    if parent is None:
                        raise ValueError("FAVORITE_PARENT_NOT_FOUND")
                    if self._normalize_fav_kind(parent.node_kind) != "folder":
                        raise ValueError("FAVORITE_PARENT_MUST_BE_FOLDER")
                    walk = parent
                    seen = {int(fl.id)}
                    while walk is not None:
                        if int(walk.id) in seen:
                            raise ValueError("FAVORITE_CYCLE_NOT_ALLOWED")
                        seen.add(int(walk.id))
                        walk = s.get(FavoriteList, int(walk.parent_id)) if walk.parent_id is not None else None
                    fl.parent_id = pid
            fl.updated_at = now
            s.flush()
            lid = int(fl.id)
        return self.get_favorite_list(lid) or {}

    def delete_favorite_list(self, list_id: int) -> bool:
        with self.db.session() as s:
            fl = s.get(FavoriteList, int(list_id))
            if fl is None:
                return False
            to_delete: list[int] = []
            stack = [int(fl.id)]
            seen: set[int] = set()
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                to_delete.append(cur)
                for cid in s.scalars(select(FavoriteList.id).where(FavoriteList.parent_id == cur)).all():
                    stack.append(int(cid))
            for fid in reversed(to_delete):
                node = s.get(FavoriteList, fid)
                if node is not None:
                    s.delete(node)
            return True

    def add_note_to_favorite_list(self, list_id: int, note_id: int) -> bool:
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            if s.get(FavoriteList, int(list_id)) is None or s.get(Note, int(note_id)) is None:
                return False
            existing = s.scalar(
                select(FavoriteListItem).where(
                    FavoriteListItem.list_id == int(list_id),
                    FavoriteListItem.note_id == int(note_id),
                )
            )
            if existing is not None:
                return True
            max_order = int(
                s.scalar(select(func.max(FavoriteListItem.sort_order)).where(FavoriteListItem.list_id == int(list_id))) or 0
            )
            s.add(FavoriteListItem(list_id=int(list_id), note_id=int(note_id), sort_order=max_order + 1, created_at=now))
            return True

    def remove_note_from_favorite_list(self, list_id: int, note_id: int) -> bool:
        with self.db.session() as s:
            row = s.scalar(
                select(FavoriteListItem).where(
                    FavoriteListItem.list_id == int(list_id),
                    FavoriteListItem.note_id == int(note_id),
                )
            )
            if row is None:
                return False
            s.delete(row)
            return True

    def get_note_favorite_list_ids(self, note_id: int) -> list[int]:
        with self.db.session() as s:
            return [
                int(lid)
                for lid in s.scalars(
                    select(FavoriteListItem.list_id).where(FavoriteListItem.note_id == int(note_id))
                ).all()
            ]

    def get_favorite_list_notes(self, list_id: int) -> list[dict[str, Any]]:
        with self.db.session() as s:
            note_ids = [
                int(nid)
                for nid in s.scalars(
                    select(FavoriteListItem.note_id)
                    .where(FavoriteListItem.list_id == int(list_id))
                    .order_by(FavoriteListItem.sort_order.asc(), FavoriteListItem.id.asc())
                ).all()
            ]
            if not note_ids:
                return []
            notes_map: dict[int, Note] = {}
            for i in range(0, len(note_ids), _IN_CHUNK):
                for n in s.scalars(select(Note).where(Note.id.in_(note_ids[i:i + _IN_CHUNK]))).all():
                    notes_map[int(n.id)] = n
            ordered = [notes_map[nid] for nid in note_ids if nid in notes_map]
            return self._serialize_notes(s, ordered)

    # ------------------------------------------------------------------
    # v1.4.0 Audio Attachments & Sequential "Radio" Feed (Newest -> Oldest)
    # ------------------------------------------------------------------
    def add_audio_attachment(
        self,
        note_id: int,
        source_path: str | Path,
        *,
        comment_id: int | None = None,
        title: str = "",
        icon: str | None = None,
        duration_ms: int = 0,
    ) -> dict[str, Any]:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("AUDIO_FILE_NOT_FOUND")
        now = datetime.now(timezone.utc)
        copied_fn: str | None = None
        try:
            with self.db.session() as s:
                if s.get(Note, int(note_id)) is None:
                    raise ValueError("NOTE_NOT_FOUND")
                if comment_id is not None:
                    cm = s.get(NoteComment, int(comment_id))
                    if cm is None:
                        raise ValueError("COMMENT_NOT_FOUND")
                    if int(cm.note_id) != int(note_id):
                        raise ValueError("COMMENT_NOTE_MISMATCH")
                fn, stem, created_file = self._prepare_audio_file(src)
                if created_file:
                    copied_fn = fn
                chosen_icon = (icon or "").strip() or self._pick_fresh_voice_icon(s)
                au = AudioAttachment(
                    note_id=int(note_id),
                    comment_id=int(comment_id) if comment_id is not None else None,
                    filename=fn,
                    title=(title or "").strip() or stem,
                    icon=chosen_icon,
                    duration_ms=max(0, int(duration_ms or 0)),
                    created_at=now,
                )
                s.add(au)
                s.flush()
                return self._serialize_audio(au)
        except Exception:
            if copied_fn:
                try:
                    (self.db.audio_dir / copied_fn).unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    def update_audio_icon(self, audio_id: int, icon: str | None = None) -> dict[str, Any] | None:
        """Assign a specific or fresh random visual icon to an existing voice clip."""
        with self.db.session() as s:
            au = s.get(AudioAttachment, int(audio_id))
            if au is None:
                return None
            new_icon = (icon or "").strip() or self._pick_fresh_voice_icon(s)
            au.icon = new_icon
            s.flush()
            return self._serialize_audio(au)

    def create_quick_voice_note(
        self,
        source_path: str | Path,
        *,
        duration_ms: int = 0,
        section_id: int | None = None,
        title: str = "",
        icon: str | None = None,
        section_name: str = "Voice Notes",
    ) -> dict[str, Any]:
        """Create a standalone voice note with zero typing required and a random visual icon."""
        with self.db.session() as s:
            chosen_icon = (icon or "").strip() or self._pick_fresh_voice_icon(s)
            target_sec_id: int | None = None
            if section_id is not None:
                sec = s.get(ForumSection, int(section_id))
                if sec is not None and sec.accepts_notes:
                    target_sec_id = int(sec.id)
            if target_sec_id is None:
                first_acc = s.scalars(
                    select(ForumSection)
                    .where(ForumSection.accepts_notes.is_(True))
                    .order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
                    .limit(1)
                ).first()
                if first_acc is not None:
                    target_sec_id = int(first_acc.id)

        if target_sec_id is None:
            created_sec = self.create_section(
                name=(section_name or "").strip() or "Voice Notes",
                description="",
                parent_id=None,
                accepts_notes=True,
                icon="🎙️",
            )
            target_sec_id = int(created_sec["id"])

        clean_title = (title or "").strip() or "Voice Note"
        ts_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        body = f"{chosen_icon} {clean_title} — {ts_str}"
        note = self.create_note(
            body=body,
            section_id=target_sec_id,
            note_type="simple",
            icon=chosen_icon,
            tags="voice",
        )
        audio = self.add_audio_attachment(
            note["id"],
            source_path,
            title=clean_title,
            icon=chosen_icon,
            duration_ms=duration_ms,
        )
        return {"note": note, "audio": audio, "icon": chosen_icon}

    def list_audio_attachments(
        self,
        *,
        note_id: int | None = None,
        comment_id: int | None = None,
    ) -> list[dict[str, Any]]:
        with self.db.session() as s:
            stmt = select(AudioAttachment).order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
            if note_id is not None:
                stmt = stmt.where(AudioAttachment.note_id == int(note_id))
            if comment_id is not None:
                stmt = stmt.where(AudioAttachment.comment_id == int(comment_id))
            return [self._serialize_audio(a) for a in s.scalars(stmt).all()]

    def delete_audio_attachment(self, audio_id: int) -> bool:
        with self.db.session() as s:
            au = s.get(AudioAttachment, int(audio_id))
            if au is None:
                return False
            fn = au.filename
            s.delete(au)
        self._cleanup_orphan_audio_file(fn)
        return True

    def update_audio_duration(self, audio_id: int, duration_ms: int) -> bool:
        dur = max(0, int(duration_ms or 0))
        if dur <= 0:
            return False
        with self.db.session() as s:
            au = s.get(AudioAttachment, int(audio_id))
            if au is None or int(au.duration_ms or 0) == dur:
                return False
            au.duration_ms = dur
            return True

    def get_audio_radio_feed(self, limit: int = 500) -> list[dict[str, Any]]:
        """All audio clips across notes and comments ordered newest -> oldest for sequential Radio playback."""
        with self.db.session() as s:
            rows = s.scalars(
                select(AudioAttachment)
                .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
                .limit(max(1, int(limit)))
            ).all()
            if not rows:
                return []
            note_ids = sorted({int(a.note_id) for a in rows})
            comment_ids = sorted({int(a.comment_id) for a in rows if a.comment_id is not None})
            notes_map: dict[int, Note] = {}
            for i in range(0, len(note_ids), _IN_CHUNK):
                for n in s.scalars(select(Note).where(Note.id.in_(note_ids[i:i + _IN_CHUNK]))).all():
                    notes_map[int(n.id)] = n
            sec_ids = sorted({int(n.section_id) for n in notes_map.values() if n.section_id is not None})
            sec_names: dict[int, str] = {}
            for i in range(0, len(sec_ids), _IN_CHUNK):
                for sid, nm in s.execute(select(ForumSection.id, ForumSection.name).where(ForumSection.id.in_(sec_ids[i:i + _IN_CHUNK]))).all():
                    sec_names[int(sid)] = nm
            comments_map: dict[int, NoteComment] = {}
            for i in range(0, len(comment_ids), _IN_CHUNK):
                for c in s.scalars(select(NoteComment).where(NoteComment.id.in_(comment_ids[i:i + _IN_CHUNK]))).all():
                    comments_map[int(c.id)] = c

            feed: list[dict[str, Any]] = []
            for a in rows:
                item = self._serialize_audio(a)
                n = notes_map.get(int(a.note_id))
                cm = comments_map.get(int(a.comment_id)) if a.comment_id is not None else None
                item["note_icon"] = (n.icon if n else "📝") or "📝"
                item["note_type"] = (n.note_type if n else "simple") or "simple"
                item["note_excerpt"] = first_n_words(n.body, 12) if n else f"#{a.note_id}"
                item["section_name"] = sec_names.get(int(n.section_id), "") if (n and n.section_id) else ""
                item["comment_excerpt"] = first_n_words(cm.body, 12) if cm else ""
                feed.append(item)
            return feed

    _SUPPORTED_AUDIO_EXTS: tuple[str, ...] = (".wav", ".mp3", ".m4a", ".ogg", ".flac")
    _VOICE_ARCHIVE_FORMAT: str = "moussahamdi_voice_notes_v1"
    _MAX_IMPORT_AUDIO_BYTES: int = 200 * 1024 * 1024

    @staticmethod
    def _probe_wav_duration_ms(path: Path) -> int:
        if path.suffix.lower() != ".wav" or not path.is_file():
            return 0
        try:
            with wave.open(str(path), "rb") as wf:
                sr = wf.getframerate()
                if sr > 0:
                    return int(round((wf.getnframes() / float(sr)) * 1000.0))
        except Exception:
            pass
        return 0

    @classmethod
    def _safe_zip_member(cls, name: str) -> PurePosixPath | None:
        raw = (name or "").replace("\\", "/")
        if not raw or raw.startswith("/"):
            return None
        pp = PurePosixPath(raw)
        if pp.is_absolute() or ".." in pp.parts or not pp.parts:
            return None
        if ":" in pp.parts[0]:
            return None
        return pp

    @staticmethod
    def _ensure_valid_simple_body(text: str, fallback_title: str = "") -> str:
        clean = (text or "").strip()
        if not clean:
            clean = f"🎙️ {(fallback_title or 'Voice Note').strip()}"
        if count_words(clean) < 2:
            clean = f"🎙️ {clean}"
        if count_words(clean) < 2:
            clean = f"🎙️ Voice {clean}"
        words = clean.split()
        if len(words) > 250:
            clean = " ".join(words[:250])
        return clean

    def _resolve_import_section(self, section_id: int | None, section_name: str = "", section_icon: str = "🎙️") -> int:
        accepting = self.list_note_accepting_sections()
        if section_id is not None and any(int(s["id"]) == int(section_id) for s in accepting):
            return int(section_id)
        wanted = (section_name or "").strip().lower()
        if wanted:
            for s in accepting:
                if str(s.get("name") or "").strip().lower() == wanted:
                    return int(s["id"])
        if accepting:
            return int(accepting[0]["id"])
        created = self.create_section(
            name=(section_name or "").strip() or "Voice Notes",
            icon=(section_icon or "").strip() or "🎙️",
            accepts_notes=True,
        )
        return int(created["id"])

    def export_audio_clip(self, audio_id: int, target_file: Path | str) -> dict[str, Any]:
        """Export a single voice attachment file to `target_file`."""
        with self.db.session() as s:
            au = s.get(AudioAttachment, int(audio_id))
            if au is None:
                raise ValueError("AUDIO_NOT_FOUND")
            ser = self._serialize_audio(au)
        src = Path(ser["path"])
        if not src.exists() or not src.is_file():
            raise ValueError("AUDIO_FILE_NOT_FOUND")
        out_path = Path(target_file).expanduser()
        if not out_path.suffix:
            out_path = out_path.with_suffix(src.suffix or ".wav")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            same = src.resolve() == out_path.resolve()
        except OSError:
            same = False
        if not same:
            shutil.copy2(src, out_path)
        return {"audio_id": int(audio_id), "export_file": str(out_path), "title": ser["title"]}

    def export_voice_notes(self, target_zip: Path | str) -> dict[str, Any]:
        """Export all voice notes & voice comments into a portable .zip archive with manifest.json."""
        out_path = Path(target_zip).expanduser()
        if out_path.suffix.lower() != ".zip":
            out_path = out_path.with_suffix(".zip")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        with self.db.session() as s:
            rows = s.scalars(
                select(AudioAttachment).order_by(AudioAttachment.created_at.asc(), AudioAttachment.id.asc())
            ).all()
            note_ids = sorted({int(a.note_id) for a in rows})
            comment_ids = sorted({int(a.comment_id) for a in rows if a.comment_id is not None})
            notes_map: dict[int, Note] = {}
            for i in range(0, len(note_ids), _IN_CHUNK):
                for n in s.scalars(select(Note).where(Note.id.in_(note_ids[i:i + _IN_CHUNK]))).all():
                    notes_map[int(n.id)] = n
            sec_ids = sorted({int(n.section_id) for n in notes_map.values() if n.section_id is not None})
            sec_map: dict[int, tuple[str, str]] = {}
            for i in range(0, len(sec_ids), _IN_CHUNK):
                for sid, nm, ic in s.execute(
                    select(ForumSection.id, ForumSection.name, ForumSection.icon).where(ForumSection.id.in_(sec_ids[i:i + _IN_CHUNK]))
                ).all():
                    sec_map[int(sid)] = (str(nm or ""), str(ic or "📁"))
            comments_map: dict[int, NoteComment] = {}
            for i in range(0, len(comment_ids), _IN_CHUNK):
                for c in s.scalars(select(NoteComment).where(NoteComment.id.in_(comment_ids[i:i + _IN_CHUNK]))).all():
                    comments_map[int(c.id)] = c

            clips_meta: list[dict[str, Any]] = []
            files_to_pack: list[tuple[Path, str]] = []
            exported_note_ids: set[int] = set()
            for idx, a in enumerate(rows, start=1):
                src = self.db.audio_dir / Path(a.filename).name
                if not src.exists() or not src.is_file():
                    continue
                ext = src.suffix.lower() or ".wav"
                safe_stem = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in src.stem)[:40] or "voice"
                arc_name = f"audio/{idx:04d}_{safe_stem}{ext}"
                n = notes_map.get(int(a.note_id))
                cm = comments_map.get(int(a.comment_id)) if a.comment_id is not None else None
                sec_name, sec_icon = sec_map.get(int(n.section_id), ("", "📁")) if (n and n.section_id) else ("", "📁")
                exported_note_ids.add(int(a.note_id))
                files_to_pack.append((src, arc_name))
                clips_meta.append({
                    "audio_id": int(a.id),
                    "note_id": int(a.note_id),
                    "note_body": str(n.body or "") if n else "",
                    "note_icon": str(n.icon or "🎙️") if n else "🎙️",
                    "note_tags": str(n.tags or "") if n else "",
                    "note_is_pinned": bool(n.is_pinned) if n else False,
                    "section_name": sec_name,
                    "section_icon": sec_icon,
                    "comment_id": int(a.comment_id) if a.comment_id is not None else None,
                    "comment_body": str(cm.body or "") if cm else "",
                    "comment_icon": str(cm.icon or "🎙️") if cm else "🎙️",
                    "title": str(a.title or src.stem),
                    "filename": src.name,
                    "archive_path": arc_name,
                    "duration_ms": int(a.duration_ms or 0),
                    "created_at": a.created_at.isoformat() if a.created_at else "",
                })

        manifest = {
            "format": self._VOICE_ARCHIVE_FORMAT,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "clips_count": len(clips_meta),
            "notes_count": len(exported_note_ids),
            "clips": clips_meta,
        }
        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for src, arc_name in files_to_pack:
                zf.write(src, arcname=arc_name)
        return {
            "clips_count": len(clips_meta),
            "notes_count": len(exported_note_ids),
            "export_file": str(out_path),
        }

    def import_voice_notes(
        self,
        source_paths: Path | str | Sequence[Path | str],
        *,
        section_id: int | None = None,
        default_title: str = "",
    ) -> dict[str, Any]:
        """Import voice notes from an exported .zip archive or one/more standalone audio files."""
        if isinstance(source_paths, (str, Path)):
            paths = [Path(source_paths).expanduser()]
        else:
            paths = [Path(p).expanduser() for p in source_paths]

        imported_clips = 0
        imported_note_ids: list[int] = []

        for src in paths:
            if not src.exists() or not src.is_file():
                continue
            ext = src.suffix.lower()
            if ext == ".zip":
                res = self._import_voice_zip(src, section_id=section_id, default_title=default_title)
                imported_clips += res["clips_count"]
                imported_note_ids.extend(res["note_ids"])
            elif ext in self._SUPPORTED_AUDIO_EXTS:
                sid = self._resolve_import_section(section_id)
                stem = src.stem.strip() or (default_title or "Voice Note")
                body = self._ensure_valid_simple_body(f"🎙️ {stem}", stem)
                dur = self._probe_wav_duration_ms(src)
                note = self.create_note(body=body, section_id=sid, icon="🎙️")
                self.add_audio_attachment(note["id"], src, title=stem, duration_ms=dur)
                imported_clips += 1
                imported_note_ids.append(int(note["id"]))

        return {
            "clips_count": imported_clips,
            "notes_count": len(imported_note_ids),
            "note_ids": imported_note_ids,
        }

    def _import_voice_zip(
        self,
        zip_path: Path,
        *,
        section_id: int | None = None,
        default_title: str = "",
    ) -> dict[str, Any]:
        imported_clips = 0
        imported_note_ids: list[int] = []
        with zipfile.ZipFile(zip_path, "r") as zf:
            info_by_norm: dict[str, zipfile.ZipInfo] = {}
            for info in zf.infolist():
                if info.is_dir():
                    continue
                safe = self._safe_zip_member(info.filename)
                if safe is not None:
                    info_by_norm[safe.as_posix()] = info

            manifest: dict[str, Any] | None = None
            if "manifest.json" in info_by_norm:
                try:
                    raw_m = zf.read(info_by_norm["manifest.json"])
                    parsed = json.loads(raw_m.decode("utf-8"))
                    if isinstance(parsed, dict) and parsed.get("format") == self._VOICE_ARCHIVE_FORMAT and isinstance(parsed.get("clips"), list):
                        manifest = parsed
                except Exception:
                    manifest = None

            if manifest is not None:
                # Preserve original grouping by note_id (and comments within each note)
                grouped: dict[str, list[dict[str, Any]]] = {}
                for idx, entry in enumerate(manifest["clips"]):
                    if not isinstance(entry, dict):
                        continue
                    arc = self._safe_zip_member(str(entry.get("archive_path") or ""))
                    if arc is None or arc.as_posix() not in info_by_norm:
                        continue
                    zinfo = info_by_norm[arc.as_posix()]
                    if arc.suffix.lower() not in self._SUPPORTED_AUDIO_EXTS or zinfo.file_size > self._MAX_IMPORT_AUDIO_BYTES:
                        continue
                    gkey = f"note:{entry['note_id']}" if entry.get("note_id") is not None else f"clip:{idx}"
                    grouped.setdefault(gkey, []).append(entry)

                for _gkey, entries in grouped.items():
                    head = entries[0]
                    sid = self._resolve_import_section(
                        section_id,
                        section_name=str(head.get("section_name") or ""),
                        section_icon=str(head.get("section_icon") or "🎙️"),
                    )
                    note_body = self._ensure_valid_simple_body(
                        str(head.get("note_body") or ""),
                        str(head.get("title") or default_title or "Voice Note"),
                    )
                    note = self.create_note(
                        body=note_body,
                        tags=str(head.get("note_tags") or ""),
                        is_pinned=bool(head.get("note_is_pinned", False)),
                        section_id=sid,
                        icon=str(head.get("note_icon") or "🎙️")[:16] or "🎙️",
                    )
                    new_nid = int(note["id"])
                    imported_note_ids.append(new_nid)
                    comment_map: dict[Any, int] = {}

                    for entry in entries:
                        arc = self._safe_zip_member(str(entry.get("archive_path") or ""))
                        if arc is None or arc.as_posix() not in info_by_norm:
                            continue
                        zinfo = info_by_norm[arc.as_posix()]
                        ext = arc.suffix.lower() or ".wav"
                        dest_fn = f"audio_{uuid.uuid4().hex[:12]}{ext}"
                        dest_path = self.db.audio_dir / dest_fn
                        dest_path.write_bytes(zf.read(zinfo))
                        try:
                            dur = int(entry.get("duration_ms") or 0) or self._probe_wav_duration_ms(dest_path)
                            title = str(entry.get("title") or arc.stem).strip() or arc.stem
                            old_cid = entry.get("comment_id")
                            target_cid: int | None = None
                            if old_cid is not None:
                                if old_cid not in comment_map:
                                    cm_body = str(entry.get("comment_body") or "").strip()
                                    cm_icon = str(entry.get("comment_icon") or "🎙️")[:16] or "🎙️"
                                    cm = self.add_comment(
                                        new_nid,
                                        cm_body,
                                        icon=cm_icon,
                                        audio_path=dest_path,
                                        audio_duration_ms=dur,
                                        audio_title=title,
                                    )
                                    comment_map[old_cid] = int(cm["id"])
                                    imported_clips += 1
                                    continue
                                target_cid = comment_map[old_cid]
                            self.add_audio_attachment(
                                new_nid,
                                dest_path,
                                comment_id=target_cid,
                                title=title,
                                duration_ms=dur,
                            )
                            imported_clips += 1
                        except Exception:
                            dest_path.unlink(missing_ok=True)
                            raise
            else:
                # Plain zip archive containing audio files directly
                sid = self._resolve_import_section(section_id)
                for norm_name in sorted(info_by_norm.keys()):
                    zinfo = info_by_norm[norm_name]
                    pp = PurePosixPath(norm_name)
                    ext = pp.suffix.lower()
                    if ext not in self._SUPPORTED_AUDIO_EXTS or zinfo.file_size > self._MAX_IMPORT_AUDIO_BYTES:
                        continue
                    dest_fn = f"audio_{uuid.uuid4().hex[:12]}{ext}"
                    dest_path = self.db.audio_dir / dest_fn
                    dest_path.write_bytes(zf.read(zinfo))
                    try:
                        stem = pp.stem.strip() or (default_title or "Voice Note")
                        dur = self._probe_wav_duration_ms(dest_path)
                        body = self._ensure_valid_simple_body(f"🎙️ {stem}", stem)
                        note = self.create_note(body=body, section_id=sid, icon="🎙️")
                        self.add_audio_attachment(note["id"], dest_path, title=stem, duration_ms=dur)
                        imported_note_ids.append(int(note["id"]))
                        imported_clips += 1
                    except Exception:
                        dest_path.unlink(missing_ok=True)
                        raise

        return {"clips_count": imported_clips, "note_ids": imported_note_ids}

    def comprehensive_stats(self, page_size: int | None = None) -> dict[str, int]:
        ver = self.db.data_version
        cached = getattr(self, "_stats_cache", None)
        if cached is None or cached[0] != ver:
            cached = (ver, self._compute_stats())
            self._stats_cache = cached
        out = dict(cached[1])
        size = max(1, int(page_size if page_size is not None else self.get_page_size()))
        out["pages"] = max(1, math.ceil(out["notes"] / size)) if out["notes"] else 1
        return out

    def _compute_stats(self) -> dict[str, int]:
        secs = self._sections_cached()
        with self.db.session() as s:
            by_type: dict[str, int] = {}
            for t, c in s.execute(select(Note.note_type, func.count()).group_by(Note.note_type)).all():
                key = (t or "simple").strip().lower() or "simple"
                by_type[key] = by_type.get(key, 0) + int(c)
            pinned = int(s.scalar(select(func.count()).select_from(Note).where(Note.is_pinned.is_(True))) or 0)
            general = int(s.scalar(select(func.count()).select_from(Note).where(Note.tags == "")) or 0)
            comments = int(s.scalar(select(func.count()).select_from(NoteComment)) or 0)
            images = int(s.scalar(select(func.count()).select_from(NoteImage)) or 0)
            audio = int(s.scalar(select(func.count()).select_from(AudioAttachment)) or 0)
            favorites = int(s.scalar(select(func.count()).select_from(FavoriteList)) or 0)
        keys = {
            "simple": "simple",
            "contacts": "contact", "locations": "location", "bookmarks": "bookmark", "citations": "citation",
            "procedures": "procedure", "appointments": "appointment", "meters": "meter", "products": "product",
            "comparisons": "comparison", "environments": "environment", "bios": "bio", "engineerings": "engineering",
        }
        stats = {
            "sections": sum(1 for x in secs if x["accepts_notes"]),
            "categories": sum(1 for x in secs if not x["accepts_notes"]),
            "notes": sum(by_type.values()),
        }
        stats.update({k: by_type.get(v, 0) for k, v in keys.items()})
        stats.update({
            "pinned": pinned,
            "general": general,
            "comments": comments,
            "images": images,
            "audio": audio,
            "favorites": favorites,
            "tags": len(self.list_all_tags()),
        })
        return stats

    def list_all_tags(self) -> list[str]:
        ver = self.db.data_version
        cached = getattr(self, "_tags_cache", None)
        if cached is not None and cached[0] == ver:
            return list(cached[1])
        with self.db.session() as s:
            # identical tag strings are grouped inside SQLite first, so Python only tokenises the distinct ones
            groups = s.execute(select(Note.tags, func.count()).where(Note.tags != "").group_by(Note.tags).order_by(Note.tags)).all()
        counts: dict[str, tuple[str, int]] = {}
        for raw, cnt in groups:
            for tok in split_tags(raw or ""):
                kl = tok.lower()
                counts[kl] = (tok, int(cnt)) if kl not in counts else (counts[kl][0], counts[kl][1] + int(cnt))
        result = [v[0] for v in sorted(counts.values(), key=lambda x: (-x[1], x[0]))]
        self._tags_cache = (ver, result)
        return list(result)

    def _iter_notes_detailed(self, chunk: int = 500):
        """Yield every note (same order as `list_notes`) hydrated chunk by chunk — constant memory."""
        last = None
        pin_col = cast(Note.is_pinned, Integer)
        ts_col = cast(Note.updated_at, String)
        ts_label = ts_col.label("_raw_updated_at")
        while True:
            with self.db.session() as s:
                stmt = select(Note, ts_label).order_by(Note.is_pinned.desc(), Note.updated_at.desc(), Note.id.desc())
                if last is not None:
                    pin, ts_str, nid = last
                    if ts_str is None:
                        stmt = stmt.where(or_(
                            pin_col < pin,
                            and_(pin_col == pin, ts_col.is_(None), Note.id < nid),
                        ))
                    else:
                        stmt = stmt.where(or_(
                            pin_col < pin,
                            and_(pin_col == pin, ts_col.is_(None)),
                            and_(pin_col == pin, ts_col < ts_str),
                            and_(pin_col == pin, ts_col == ts_str, Note.id < nid),
                        ))
                pairs = s.execute(stmt.limit(chunk)).all()
                if not pairs:
                    return
                notes = [p[0] for p in pairs]
                rows = self._serialize_notes(s, notes)
                tail_note, tail_ts_str = pairs[-1]
                last = (1 if tail_note.is_pinned else 0, tail_ts_str, int(tail_note.id))
            yield from rows

    def export_with_images(self, target_file: Path | str) -> dict[str, Any]:
        out_path = Path(target_file).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        export_img_dir = out_path.parent / "images"
        export_img_dir.mkdir(parents=True, exist_ok=True)
        export_audio_dir = out_path.parent / "audio"

        exported_images: list[str] = []
        seen_images: set[str] = set()
        exported_audio: list[str] = []
        seen_audio: set[str] = set()
        count = 0

        def _prepare(r: dict[str, Any]) -> dict[str, Any]:
            rel_list: list[str] = []
            for im in r.get("images") or []:
                src_p = Path(im["path"])
                if src_p.exists() and src_p.is_file():
                    fn = Path(im["filename"]).name
                    dst_p = export_img_dir / fn
                    if fn not in seen_images:
                        try:
                            same = src_p.resolve() == dst_p.resolve()
                        except OSError:
                            same = False
                        if not same:
                            shutil.copy2(src_p, dst_p)
                        seen_images.add(fn)
                        exported_images.append(fn)
                    rel_list.append(im["export_rel_path"])
            r["exported_images"] = rel_list
            audio_rel_list: list[str] = []
            for au in r.get("audio_attachments") or []:
                src_a = Path(au["path"])
                if src_a.exists() and src_a.is_file():
                    fn_a = Path(au["filename"]).name
                    dst_a = export_audio_dir / fn_a
                    if fn_a not in seen_audio:
                        export_audio_dir.mkdir(parents=True, exist_ok=True)
                        try:
                            same_a = src_a.resolve() == dst_a.resolve()
                        except OSError:
                            same_a = False
                        if not same_a:
                            shutil.copy2(src_a, dst_a)
                        seen_audio.add(fn_a)
                        exported_audio.append(fn_a)
                    audio_rel_list.append(f"audio/{fn_a}")
            r["exported_audio"] = audio_rel_list
            return r

        if out_path.suffix.lower() == ".json":
            with out_path.open("w", encoding="utf-8") as fh:
                fh.write("[")
                for r in self._iter_notes_detailed():
                    item = {k: v for k, v in _prepare(r).items() if not k.startswith("_") and k != "images"}
                    fh.write(("\n" if count == 0 else ",\n") + textwrap.indent(json.dumps(item, ensure_ascii=False, indent=2), "  "))
                    count += 1
                fh.write("\n]" if count else "]")
        else:
            with out_path.open("w", encoding="utf-8", newline="") as fh:
                fh.write("\ufeff")
                writer = csv.writer(fh)
                writer.writerow([
                    "id", "note_type", "section_id", "section_name", "icon", "body", "tags",
                    "is_general", "is_pinned", "comments_count", "contact_summary", "location_summary",
                    "bookmark_url", "citation_summary", "procedure_summary", "appointment_summary",
                    "meter_summary", "product_summary", "comparison_summary", "environment_summary",
                    "bio_summary", "engineering_summary",
                    "image_files", "updated_at",
                ])
                for r in self._iter_notes_detailed():
                    _prepare(r)
                    writer.writerow([
                        r["id"], r["note_type"], r["section_id"], r["section_name"], r["icon"], r["body"], r["tags"],
                        r["is_general"], r["is_pinned"], r["comments_count"],
                        self._contact_search_blob(r.get("contact_data")),
                        self._location_search_blob(r.get("location_data")),
                        (r.get("bookmark_data") or {}).get("url", ""),
                        self._citation_search_blob(r.get("citation_data")),
                        self._procedure_search_blob(r.get("procedure_data")),
                        self._appointment_search_blob(r.get("appointment_data")),
                        self._meter_search_blob(r.get("meter_data")),
                        self._product_search_blob(r.get("product_data")),
                        self._comparison_search_blob(r.get("comparison_data")),
                        self._environment_search_blob(r.get("environment_data")),
                        self._bio_search_blob(r.get("bio_data")),
                        self._engineering_search_blob(r.get("engineering_data")),
                        " | ".join(r.get("exported_images") or []), r["updated_at"],
                    ])
                    count += 1
        return {
            "notes_count": count,
            "images_count": len(exported_images),
            "audio_count": len(exported_audio),
            "images_dir": str(export_img_dir),
            "audio_dir": str(export_audio_dir),
            "export_file": str(out_path),
        }

    def get_setting(self, key: str, default: str = "") -> str:
        with self.db.session() as s:
            row = s.get(AppSetting, key)
            return row.value if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self.db.session() as s:
            row = s.get(AppSetting, key)
            if row is None:
                s.add(AppSetting(key=key, value=str(value)))
            else:
                row.value = str(value)

    def seed_if_empty(self) -> int:
        with self.db.session() as s:
            if s.scalar(select(Note.id).limit(1)) is not None or s.scalar(select(ForumSection.id).limit(1)) is not None:
                return 0
        cat_general = self.create_section(name="القسم العام", description="تصنيف حاوٍ لأقسام الملاحظات العامة.", parent_id=None, accepts_notes=False, icon="📁")
        sec_general = self.create_section(name="الملاحظات العامة", description="قسم الملاحظات العامة واليومية المنظمة.", parent_id=cat_general["id"], accepts_notes=True, icon="📝")
        sec_projects = self.create_section(name="المشاريع والمتابعة", description="قسم مخصص لمتابعة المهام والأفكار والتطوير.", parent_id=cat_general["id"], accepts_notes=True, icon="🎯")
        samples = [
            (sec_general["id"], "💡", "مرحبًا بك في MOUSSAHAMDI Notebook 1.8.5 Gold! يدعم هذا الإصدار 10 لغات والملاحظات الصوتية كخيار أول بأيقونات مرئية عشوائية ومزامنة USB الفورية و13 نوعًا متخصصًا من الملاحظات والتقويم الشامل.", "ترحيب، منتدى", True),
            (sec_projects["id"], "📌", "مراجعة خطة التطوير الأسبوعية وتحديث جدول المواعيد والمهام ذات الأولوية صباح الغد.", "متابعة، تطوير", False),
        ]
        created = [self.create_note(body=b, tags=t, is_pinned=p, section_id=sid, icon=ic) for sid, ic, b, t, p in samples]
        if created:
            self.add_comment(created[0]["id"], "تعليق تجريبي أول مدمج داخل صفحة الملاحظة الكاملة.", icon="✅")
            fav_root = self.create_favorite_list(
                "مفضلة عامة",
                icon="📁",
                description="مجلد رئيسي لتنظيم صفحات ومجلدات المفضلة.",
                node_kind="folder",
            )
            fav = self.create_favorite_list(
                "مختارات سريعة",
                icon="📄",
                description="صفحة مفضلة لتجميع الملاحظات المهمة بمختلف أنواعها.",
                parent_id=fav_root["id"],
                node_kind="page",
            )
            self.add_note_to_favorite_list(fav["id"], created[0]["id"])
        return len(created)
