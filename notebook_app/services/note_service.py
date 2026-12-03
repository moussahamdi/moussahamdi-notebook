"""
MOUSSAHAMDI Notebook 1.1.0 Gold — Unified Domain & Persistence Service (`services/note_service.py`)
Supports all 7 features:
  1. Forum-style categories (non-posting), main sections & subsections + first 10 words & date of latest note.
  2. Mandatory front 'القسم العام' and mandatory child 'الملاحظات العامة' with editable descriptions & locked front order.
  3. Proportional window (`480 × 827 px`), pagination + max notes per page, breadcrumb path, replies & comprehensive stats.
  4. Forum text editor markup stripping + icon selection for every section, note & comment.
  5. Image attachments in `<data_dir>/images/` (max 2 per note).
  6. Exporting image files along with exported notes (`export_with_images`).
  7. Image content metadata (`people`, `objects`, `actions`, `object_properties`) with skip support + Text/Image Search Engine.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from notebook_app.core.database import AppSetting, DatabaseManager, ForumSection, Note, NoteComment, NoteImage

NOTE_MIN_WORDS = 2
NOTE_MAX_WORDS = 250
MAX_IMAGES_PER_NOTE = 2
LATEST_EXCERPT_MAX_WORDS = 10
DEFAULT_PAGE_SIZE = 5

AVAILABLE_ICONS: tuple[str, ...] = (
    "📝", "💬", "📁", "📌", "💡", "⭐", "🔥", "🎯", "✅", "⚠️", "🛠️",
)

COVER_PRESETS: tuple[str, ...] = (
    "emerald_gold",
    "ocean_horizon",
    "sunset_amber",
    "olive_canopy",
    "royal_midnight",
    "slate_grid",
)

DEFAULT_ROOT_NAME = "القسم العام"
DEFAULT_ROOT_DESC = "تصنيف يضم أقسام الملاحظات."
DEFAULT_NOTES_SEC_NAME = "الملاحظات العامة"
DEFAULT_NOTES_SEC_DESC = "قسم ملاحظات يمكن تعديله أو إعادة ترتيبه بحرية."

# Legacy aliases kept for compatibility
MANDATORY_ROOT_KEY = "general_root"
MANDATORY_ROOT_NAME = DEFAULT_ROOT_NAME
MANDATORY_ROOT_DEFAULT_DESC = DEFAULT_ROOT_DESC
MANDATORY_CHILD_KEY = "general_notes"
MANDATORY_CHILD_NAME = DEFAULT_NOTES_SEC_NAME
MANDATORY_CHILD_DEFAULT_DESC = DEFAULT_NOTES_SEC_DESC


def strip_forum_markup(text: str) -> str:
    cleaned = re.sub(r"\[/?(?:b|i|u|quote|list|code)\]", " ", str(text or ""), flags=re.IGNORECASE)
    return " ".join(cleaned.strip().split())


def count_words(text: str) -> int:
    plain = strip_forum_markup(text)
    return len([w for w in plain.split() if w])


def first_n_words(text: str, n: int = LATEST_EXCERPT_MAX_WORDS) -> str:
    plain = strip_forum_markup(text)
    words = [w for w in plain.split() if w]
    return " ".join(words[: max(1, n)]) if words else ""


def validate_note_body(text: str) -> str:
    body = (text or "").strip()
    n = count_words(body)
    if n < NOTE_MIN_WORDS:
        raise ValueError(f"NOTE_MIN_2_WORDS:got={n}")
    if n > NOTE_MAX_WORDS:
        raise ValueError(f"NOTE_MAX_250_WORDS:got={n}")
    return body


def split_tags(raw: str) -> list[str]:
    if not raw:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for part in re.split(r"[,،;]+", str(raw)):
        tok = part.strip()
        if tok and tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    return out


def normalize_tags(raw: str) -> str:
    return "، ".join(split_tags(raw))


class NoteService:
    """Unified Forum Notebook service covering all v1.1.0 features."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.ensure_mandatory_sections()

    @staticmethod
    def _format_ts(dt: datetime | None) -> str:
        return dt.strftime("%Y-%m-%d %H:%M") if dt else ""

    def _serialize_comment(self, c: NoteComment) -> dict[str, Any]:
        ts = c.updated_at or c.created_at
        return {
            "id": int(c.id),
            "note_id": int(c.note_id),
            "icon": c.icon or "💬",
            "body": c.body,
            "updated_at": self._format_ts(ts),
        }

    def _serialize_image(self, img: NoteImage) -> dict[str, Any]:
        full_path = self.db.images_dir / img.filename
        caption = (getattr(img, "caption", None) or "").strip()
        people = (img.people or "").strip()
        objects = (img.objects or "").strip()
        actions = (img.actions or "").strip()
        props = (img.object_properties or "").strip()
        summary_parts = [x for x in (caption, people, objects, actions, props) if x]
        short_base = caption or " ".join(x for x in (people, objects, actions, props) if x)
        short_caption = first_n_words(short_base, 5) if short_base else ""
        return {
            "id": int(img.id),
            "note_id": int(img.note_id),
            "filename": img.filename,
            "path": str(full_path),
            "export_rel_path": f"images/{img.filename}",
            "caption": caption,
            "short_caption": short_caption,
            "people": people,
            "objects": objects,
            "actions": actions,
            "object_properties": props,
            "descriptor_summary": " • ".join(summary_parts),
        }

    def _serialize_note(
        self,
        n: Note,
        section_name: str = "",
        replies_count: int = 0,
        images: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        tags_list = split_tags(n.tags or "")
        ts = n.updated_at or n.created_at
        imgs = images if images is not None else []
        return {
            "id": int(n.id),
            "section_id": int(n.section_id) if n.section_id is not None else None,
            "section_name": section_name,
            "icon": n.icon or "📝",
            "body": n.body,
            "plain_body": strip_forum_markup(n.body),
            "word_count": count_words(n.body),
            "tags": n.tags or "",
            "tags_list": tags_list,
            "is_general": len(tags_list) == 0,
            "is_pinned": bool(n.is_pinned),
            "is_hidden": bool(n.is_hidden),
            "replies_count": int(replies_count),
            "images": imgs,
            "image_files": [x["filename"] for x in imgs],
            "updated_at": self._format_ts(ts),
        }

    # ------------------------------------------------------------------
    # Images inside Data Directory (Max 2 per Note) + Semantic Descriptors
    # ------------------------------------------------------------------
    def _copy_image_into_data_dir(self, source_path: Path | str) -> str:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"IMAGE_FILE_NOT_FOUND:{src}")
        ext = src.suffix.lower() if src.suffix else ".png"
        if ext not in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            ext = ".png"
        dest_name = f"note_img_{uuid.uuid4().hex[:12]}{ext}"
        dest_path = self.db.images_dir / dest_name
        shutil.copy2(src, dest_path)
        return dest_name

    def _cleanup_orphan_image_file(self, filename: str) -> None:
        if not filename:
            return
        with self.db.session() as s:
            still_used = s.scalars(select(NoteImage).where(NoteImage.filename == filename)).first()
        if still_used is None:
            p = self.db.images_dir / filename
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def list_note_images(self, note_id: int) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.scalars(
                select(NoteImage)
                .where(NoteImage.note_id == int(note_id))
                .order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())
            ).all()
            return [self._serialize_image(x) for x in rows]

    def add_image_to_note(
        self,
        note_id: int,
        source_path: Path | str,
        people: str = "",
        objects: str = "",
        actions: str = "",
        object_properties: str = "",
    ) -> dict[str, Any]:
        with self.db.session() as s:
            if s.get(Note, int(note_id)) is None:
                raise ValueError("NOTE_NOT_FOUND")
            existing = s.scalars(select(NoteImage).where(NoteImage.note_id == int(note_id))).all()
            if len(existing) >= MAX_IMAGES_PER_NOTE:
                raise ValueError("MAX_2_IMAGES_PER_NOTE")
        stored_name = self._copy_image_into_data_dir(source_path)
        with self.db.session() as s:
            existing = s.scalars(select(NoteImage).where(NoteImage.note_id == int(note_id))).all()
            if len(existing) >= MAX_IMAGES_PER_NOTE:
                raise ValueError("MAX_2_IMAGES_PER_NOTE")
            order_idx = max([int(x.sort_order) for x in existing], default=-1) + 1
            rec = NoteImage(
                note_id=int(note_id),
                filename=stored_name,
                people=(people or "").strip(),
                objects=(objects or "").strip(),
                actions=(actions or "").strip(),
                object_properties=(object_properties or "").strip(),
                sort_order=order_idx,
                created_at=datetime.now(timezone.utc),
            )
            s.add(rec)
            s.flush()
            return self._serialize_image(rec)

    def update_image_metadata(
        self,
        image_id: int,
        people: str = "",
        objects: str = "",
        actions: str = "",
        object_properties: str = "",
    ) -> dict[str, Any]:
        with self.db.session() as s:
            rec = s.get(NoteImage, int(image_id))
            if rec is None:
                raise ValueError("IMAGE_NOT_FOUND")
            rec.people = (people or "").strip()
            rec.objects = (objects or "").strip()
            rec.actions = (actions or "").strip()
            rec.object_properties = (object_properties or "").strip()
            s.flush()
            return self._serialize_image(rec)

    def remove_note_image(self, image_id: int) -> bool:
        fname = ""
        with self.db.session() as s:
            rec = s.get(NoteImage, int(image_id))
            if rec is None:
                return False
            fname = rec.filename
            s.delete(rec)
        self._cleanup_orphan_image_file(fname)
        return True

    def _normalize_image_specs(self, image_specs: list[Any] | None) -> list[dict[str, str]] | None:
        if image_specs is None:
            return None
        if len(image_specs) > MAX_IMAGES_PER_NOTE:
            raise ValueError("MAX_2_IMAGES_PER_NOTE")
        out: list[dict[str, str]] = []
        for item in image_specs:
            if isinstance(item, dict):
                out.append({
                    "path": str(item.get("path") or "").strip(),
                    "caption": str(item.get("caption") or "").strip(),
                    "people": str(item.get("people") or "").strip(),
                    "objects": str(item.get("objects") or "").strip(),
                    "actions": str(item.get("actions") or "").strip(),
                    "object_properties": str(item.get("object_properties") or "").strip(),
                })
            else:
                out.append({
                    "path": str(item).strip(),
                    "caption": "",
                    "people": "",
                    "objects": "",
                    "actions": "",
                    "object_properties": "",
                })
        return out

    def _sync_note_images(self, s, note_id: int, specs: list[dict[str, str]] | None) -> None:
        if specs is None:
            return
        if len(specs) > MAX_IMAGES_PER_NOTE:
            raise ValueError("MAX_2_IMAGES_PER_NOTE")

        current_rows = s.scalars(
            select(NoteImage).where(NoteImage.note_id == int(note_id)).order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())
        ).all()
        current_by_path = {str((self.db.images_dir / r.filename).resolve()): r for r in current_rows}
        current_by_name = {r.filename: r for r in current_rows}

        kept_ids: set[int] = set()
        resolved_entries: list[tuple[str, dict[str, str]]] = []
        for spec in specs:
            raw_src = spec["path"]
            sp = Path(raw_src).expanduser()
            res_str = str(sp.resolve()) if sp.exists() else ""
            if res_str in current_by_path:
                row = current_by_path[res_str]
                kept_ids.add(int(row.id))
                row.caption = spec["caption"]
                row.people = spec["people"]
                row.objects = spec["objects"]
                row.actions = spec["actions"]
                row.object_properties = spec["object_properties"]
                resolved_entries.append((row.filename, spec))
            elif sp.name in current_by_name:
                row = current_by_name[sp.name]
                kept_ids.add(int(row.id))
                row.caption = spec["caption"]
                row.people = spec["people"]
                row.objects = spec["objects"]
                row.actions = spec["actions"]
                row.object_properties = spec["object_properties"]
                resolved_entries.append((row.filename, spec))
            else:
                fname = self._copy_image_into_data_dir(sp)
                resolved_entries.append((fname, spec))

        removed_names: list[str] = []
        for r in current_rows:
            if int(r.id) not in kept_ids:
                removed_names.append(r.filename)
                s.delete(r)

        existing_names = {r.filename for r in current_rows if int(r.id) in kept_ids}
        for order_idx, (fname, spec) in enumerate(resolved_entries):
            if fname not in existing_names:
                s.add(
                    NoteImage(
                        note_id=int(note_id),
                        filename=fname,
                        caption=spec["caption"],
                        people=spec["people"],
                        objects=spec["objects"],
                        actions=spec["actions"],
                        object_properties=spec["object_properties"],
                        sort_order=order_idx,
                        created_at=datetime.now(timezone.utc),
                    )
                )

        s.flush()
        for rn in removed_names:
            self._cleanup_orphan_image_file(rn)

    # ------------------------------------------------------------------
    # Search Engine (Text Search & Image Search)
    # ------------------------------------------------------------------
    def search_engine_text(self, query: str, include_hidden: bool = False) -> list[dict[str, Any]]:
        q_l = (query or "").strip().lower()
        notes = self.list_notes(include_hidden=include_hidden)
        with self.db.session() as s:
            comments = s.scalars(select(NoteComment)).all()
        comments_by_note: dict[int, list[str]] = {}
        for c in comments:
            comments_by_note.setdefault(int(c.note_id), []).append(strip_forum_markup(c.body))

        results: list[dict[str, Any]] = []
        for r in notes:
            nid = int(r["id"])
            replies_joined = " ".join(comments_by_note.get(nid, []))
            hay = f"{r['plain_body']} {r['tags']} {r['section_name']} {replies_joined}".lower()
            if q_l and q_l not in hay:
                continue
            results.append(r)
        # Always order newest to oldest in Search Results
        results.sort(key=lambda r: (r.get("updated_at") or "", int(r["id"])), reverse=True)
        return results

    def get_note(self, note_id: int) -> dict[str, Any] | None:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                return None
            sec_name = ""
            if note.section_id is not None:
                sec = s.get(ForumSection, int(note.section_id))
                if sec is not None:
                    sec_name = sec.name
            rc = len(s.scalars(select(NoteComment).where(NoteComment.note_id == int(note_id))).all())
            im_rows = s.scalars(
                select(NoteImage).where(NoteImage.note_id == int(note_id)).order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())
            ).all()
            imgs = [self._serialize_image(x) for x in im_rows]
            return self._serialize_note(note, section_name=sec_name, replies_count=rc, images=imgs)

    def search_engine_images(self, query: str, include_hidden: bool = False) -> list[dict[str, Any]]:
        q_l = (query or "").strip().lower()
        notes_by_id = {int(n["id"]): n for n in self.list_notes(include_hidden=include_hidden)}
        with self.db.session() as s:
            imgs = s.scalars(select(NoteImage).order_by(NoteImage.id.desc())).all()

        results: list[dict[str, Any]] = []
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
            ser["note_excerpt"] = first_n_words(note_row["body"], LATEST_EXCERPT_MAX_WORDS)
            ser["section_id"] = note_row["section_id"]
            ser["section_name"] = note_row["section_name"]
            results.append(ser)
        return results

    # ------------------------------------------------------------------
    # Hierarchical Forum Sections (No Forced/Locked Front Sections)
    # ------------------------------------------------------------------
    def ensure_at_least_one_notes_section(self) -> dict[str, Any]:
        """Ensure at least one note-accepting section exists and every note belongs to one.
        Does NOT lock or pin any section as mandatory."""
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            all_secs = s.scalars(
                select(ForumSection).order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
            ).all()
            # Clear legacy mandatory locks so all sections can be freely ordered/edited
            for sec in all_secs:
                if sec.is_mandatory:
                    sec.is_mandatory = False

            accepting = [sec for sec in all_secs if sec.accepts_notes]
            if accepting:
                first_notes_sec = accepting[0]
            else:
                root_cat = next((sec for sec in all_secs if not sec.accepts_notes), None)
                if root_cat is None:
                    root_cat = ForumSection(
                        parent_id=None,
                        system_key=None,
                        name=DEFAULT_ROOT_NAME,
                        description=DEFAULT_ROOT_DESC,
                        icon="📁",
                        accepts_notes=False,
                        is_mandatory=False,
                        sort_order=1,
                        created_at=now,
                        updated_at=now,
                    )
                    s.add(root_cat)
                    s.flush()
                first_notes_sec = ForumSection(
                    parent_id=int(root_cat.id),
                    system_key=None,
                    name=DEFAULT_NOTES_SEC_NAME,
                    description=DEFAULT_NOTES_SEC_DESC,
                    icon="📝",
                    accepts_notes=True,
                    is_mandatory=False,
                    sort_order=2,
                    created_at=now,
                    updated_at=now,
                )
                s.add(first_notes_sec)
                s.flush()

            orphans = s.scalars(select(Note).where(Note.section_id.is_(None))).all()
            for orphan in orphans:
                orphan.section_id = int(first_notes_sec.id)

            return {"id": int(first_notes_sec.id), "name": first_notes_sec.name}

    def ensure_mandatory_sections(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Backwards-compatible helper: guarantees at least one notes section without locking order."""
        sec = self.ensure_at_least_one_notes_section()
        return sec, sec

    def get_general_notes_section_id(self) -> int:
        return int(self.ensure_at_least_one_notes_section()["id"])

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

    def list_sections(self, q: str = "", include_hidden_notes: bool = False) -> list[dict[str, Any]]:
        self.ensure_mandatory_sections()
        query_l = (q or "").strip().lower()
        with self.db.session() as s:
            secs = s.scalars(select(ForumSection).order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())).all()
            notes = s.scalars(select(Note)).all()

        sec_by_id = {int(x.id): x for x in secs}
        visible_notes = [n for n in notes if include_hidden_notes or not n.is_hidden]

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
            if not sec.accepts_notes:
                kind = "category"
            elif depth == 0:
                kind = "main"
            else:
                kind = "sub"

            if sec.accepts_notes:
                matching = [n for n in visible_notes if n.section_id == sid]
            else:
                desc_ids = self._collect_descendant_ids(sid, list(secs))
                matching = [n for n in visible_notes if n.section_id in desc_ids]

            latest_note = None
            if matching:
                latest_note = max(
                    matching,
                    key=lambda n: ((n.updated_at or n.created_at or datetime.min.replace(tzinfo=timezone.utc)), int(n.id)),
                )

            latest_excerpt = first_n_words(latest_note.body, LATEST_EXCERPT_MAX_WORDS) if latest_note else ""
            latest_ts = (latest_note.updated_at or latest_note.created_at) if latest_note else None
            latest_date = self._format_ts(latest_ts) if latest_ts else ""

            row = {
                "id": sid,
                "parent_id": int(sec.parent_id) if sec.parent_id is not None else None,
                "system_key": sec.system_key,
                "name": sec.name,
                "description": sec.description or "",
                "icon": sec.icon or ("📁" if not sec.accepts_notes else "💬"),
                "accepts_notes": bool(sec.accepts_notes),
                "is_mandatory": bool(sec.is_mandatory),
                "kind": kind,
                "depth": depth,
                "sort_order": int(sec.sort_order),
                "latest_note_excerpt": latest_excerpt,
                "latest_note_date": latest_date,
            }
            if query_l:
                hay = f"{row['name']} {row['description']} {row['latest_note_excerpt']}".lower()
                if query_l not in hay:
                    continue
            out.append(row)
        return out

    def list_note_accepting_sections(self) -> list[dict[str, Any]]:
        return [s for s in self.list_sections(include_hidden_notes=True) if s["accepts_notes"]]

    def get_section(self, section_id: int) -> dict[str, Any] | None:
        for s in self.list_sections(include_hidden_notes=True):
            if int(s["id"]) == int(section_id):
                return s
        return None

    def get_section_breadcrumb(self, section_id: int | None) -> list[dict[str, Any]]:
        if section_id is None:
            return []
        all_secs = {int(s["id"]): s for s in self.list_sections(include_hidden_notes=True)}
        chain: list[dict[str, Any]] = []
        cur_id: int | None = int(section_id)
        seen: set[int] = set()
        while cur_id is not None and cur_id in all_secs and cur_id not in seen:
            seen.add(cur_id)
            item = all_secs[cur_id]
            chain.append(item)
            cur_id = item.get("parent_id")
        chain.reverse()
        return chain

    def create_section(
        self,
        name: str,
        description: str = "",
        parent_id: int | None = None,
        accepts_notes: bool = True,
        icon: str = "💬",
    ) -> dict[str, Any]:
        self.ensure_mandatory_sections()
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("SECTION_NAME_REQUIRED")
        clean_desc = (description or "").strip()
        clean_icon = (icon or "").strip() or ("💬" if accepts_notes else "📁")
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            if parent_id is not None and s.get(ForumSection, int(parent_id)) is None:
                raise ValueError("PARENT_SECTION_NOT_FOUND")
            existing = s.scalars(select(ForumSection)).all()
            next_order = max([int(x.sort_order) for x in existing if not x.is_mandatory], default=1) + 1
            sec = ForumSection(
                parent_id=int(parent_id) if parent_id is not None else None,
                system_key=None,
                name=clean_name,
                description=clean_desc,
                icon=clean_icon,
                accepts_notes=bool(accepts_notes),
                is_mandatory=False,
                sort_order=next_order,
                created_at=now,
                updated_at=now,
            )
            s.add(sec)
            s.flush()
            sid = int(sec.id)
        created = self.get_section(sid)
        assert created is not None
        return created

    def update_section_description(self, section_id: int, description: str, icon: str | None = None) -> dict[str, Any]:
        self.ensure_mandatory_sections()
        clean_desc = (description or "").strip()
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                raise ValueError("SECTION_NOT_FOUND")
            sec.description = clean_desc
            if icon is not None and icon.strip():
                sec.icon = icon.strip()
            sec.updated_at = datetime.now(timezone.utc)
            s.flush()
            sid = int(sec.id)
        updated = self.get_section(sid)
        assert updated is not None
        return updated

    def reorder_section(self, section_id: int, new_sort_order: int) -> dict[str, Any]:
        self.ensure_at_least_one_notes_section()
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                raise ValueError("SECTION_NOT_FOUND")
            sec.sort_order = max(0, int(new_sort_order))
            sec.updated_at = datetime.now(timezone.utc)
            s.flush()
            sid = int(sec.id)
        updated = self.get_section(sid)
        assert updated is not None
        return updated

    def delete_section(self, section_id: int) -> bool:
        self.ensure_mandatory_sections()
        with self.db.session() as s:
            sec = s.get(ForumSection, int(section_id))
            if sec is None:
                return False
            if sec.is_mandatory:
                raise ValueError("MANDATORY_SECTION_LOCKED")
            s.delete(sec)
            return True

    def list_notes(
        self,
        q: str = "",
        filter_mode: str = "all",
        tag_filter: str = "",
        section_id: int | None = None,
        include_hidden: bool = False,
    ) -> list[dict[str, Any]]:
        query_l = (q or "").strip().lower()
        t_filter = (tag_filter or "").strip().lower()
        with self.db.session() as s:
            stmt = select(Note).order_by(Note.is_pinned.desc(), Note.updated_at.desc(), Note.id.desc())
            notes = s.scalars(stmt).all()
            sec_names = {int(sec.id): sec.name for sec in s.scalars(select(ForumSection)).all()}
            comments = s.scalars(select(NoteComment)).all()
            imgs = s.scalars(select(NoteImage).order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())).all()

        reply_counts: dict[int, int] = {}
        for c in comments:
            reply_counts[int(c.note_id)] = reply_counts.get(int(c.note_id), 0) + 1

        imgs_by_note: dict[int, list[dict[str, Any]]] = {}
        for im in imgs:
            imgs_by_note.setdefault(int(im.note_id), []).append(self._serialize_image(im))

        rows = [
            self._serialize_note(
                n,
                section_name=sec_names.get(int(n.section_id), "") if n.section_id else "",
                replies_count=reply_counts.get(int(n.id), 0),
                images=imgs_by_note.get(int(n.id), []),
            )
            for n in notes
        ]
        out: list[dict[str, Any]] = []
        for r in rows:
            if not include_hidden and r["is_hidden"]:
                continue
            if section_id is not None and r["section_id"] != int(section_id):
                continue
            if filter_mode == "general" and not r["is_general"]:
                continue
            if filter_mode == "pinned" and not r["is_pinned"]:
                continue
            if t_filter and not any(t.lower() == t_filter for t in r["tags_list"]):
                continue
            if query_l:
                img_hay = " ".join(x.get("descriptor_summary", "") for x in r["images"])
                hay = f"{r['plain_body']} {r['tags']} {r['section_name']} {img_hay}".lower()
                if query_l not in hay:
                    continue
            out.append(r)
        return out

    def get_page_size(self) -> int:
        raw = self.get_setting("page_size", str(DEFAULT_PAGE_SIZE))
        try:
            val = int(raw)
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
        end = start + size
        return {
            "items": items[start:end],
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
            return [self._serialize_comment(c) for c in rows]

    def add_comment(self, note_id: int, body: str, icon: str = "💬") -> dict[str, Any]:
        clean_body = (body or "").strip()
        if not clean_body:
            raise ValueError("EMPTY_COMMENT_BODY")
        clean_icon = (icon or "").strip() or "💬"
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            if s.get(Note, int(note_id)) is None:
                raise ValueError("NOTE_NOT_FOUND")
            c = NoteComment(note_id=int(note_id), icon=clean_icon, body=clean_body, created_at=now, updated_at=now)
            s.add(c)
            s.flush()
            return self._serialize_comment(c)

    def delete_comment(self, comment_id: int) -> bool:
        with self.db.session() as s:
            c = s.get(NoteComment, int(comment_id))
            if c is None:
                return False
            s.delete(c)
            return True

    def stats(self, include_hidden: bool = False, section_id: int | None = None) -> dict[str, int]:
        with self.db.session() as s:
            all_rows = s.scalars(select(Note)).all()
        if section_id is not None:
            all_rows = [n for n in all_rows if n.section_id == int(section_id)]
        visible = [n for n in all_rows if include_hidden or not n.is_hidden]
        return {
            "total": len(visible),
            "pinned": sum(1 for n in visible if n.is_pinned),
            "hidden": sum(1 for n in all_rows if n.is_hidden),
        }

    def comprehensive_stats(self, include_hidden: bool = False, page_size: int | None = None) -> dict[str, int]:
        secs = self.list_sections(include_hidden_notes=include_hidden)
        cats = sum(1 for x in secs if not x["accepts_notes"])
        note_secs = sum(1 for x in secs if x["accepts_notes"])
        with self.db.session() as s:
            all_notes = s.scalars(select(Note)).all()
            all_comments = s.scalars(select(NoteComment)).all()

        visible_notes = [n for n in all_notes if include_hidden or not n.is_hidden]
        pinned_cnt = sum(1 for n in visible_notes if n.is_pinned)
        general_cnt = sum(1 for n in visible_notes if len(split_tags(n.tags or "")) == 0)
        hidden_cnt = sum(1 for n in all_notes if n.is_hidden)
        size = max(1, int(page_size if page_size is not None else self.get_page_size()))
        total_pages = max(1, math.ceil(len(visible_notes) / size)) if visible_notes else 1

        return {
            "sections": note_secs,
            "categories": cats,
            "notes": len(visible_notes),
            "pinned": pinned_cnt,
            "general": general_cnt,
            "hidden": hidden_cnt,
            "replies": len(all_comments),
            "pages": total_pages,
        }

    def list_all_tags(self, include_hidden: bool = False) -> list[str]:
        with self.db.session() as s:
            all_rows = s.scalars(select(Note)).all()
        counts: dict[str, tuple[str, int]] = {}
        for n in all_rows:
            if not include_hidden and n.is_hidden:
                continue
            for tok in split_tags(n.tags or ""):
                kl = tok.lower()
                if kl not in counts:
                    counts[kl] = (tok, 1)
                else:
                    counts[kl] = (counts[kl][0], counts[kl][1] + 1)
        return [v[0] for v in sorted(counts.values(), key=lambda x: (-x[1], x[0]))]

    def _get_single_note(self, note_id: int, sec_name: str = "") -> dict[str, Any]:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            assert note is not None
            if not sec_name and note.section_id is not None:
                sec = s.get(ForumSection, int(note.section_id))
                sec_name = sec.name if sec else ""
            rc = len(s.scalars(select(NoteComment).where(NoteComment.note_id == int(note.id))).all())
            im_rows = s.scalars(
                select(NoteImage).where(NoteImage.note_id == int(note.id)).order_by(NoteImage.sort_order.asc(), NoteImage.id.asc())
            ).all()
            imgs = [self._serialize_image(x) for x in im_rows]
            return self._serialize_note(note, section_name=sec_name, replies_count=rc, images=imgs)

    def create_note(
        self,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        is_hidden: bool = False,
        section_id: int | None = None,
        icon: str = "📝",
        image_paths: list[Any] | None = None,
    ) -> dict[str, Any]:
        norm_specs = self._normalize_image_specs(image_paths)
        clean_body = validate_note_body(body)
        clean_tags = normalize_tags(tags)
        clean_icon = (icon or "").strip() or "📝"
        now = datetime.now(timezone.utc)
        self.ensure_at_least_one_notes_section()
        with self.db.session() as s:
            target_sec_id: int | None = None
            sec_name = ""
            if section_id is not None:
                sec = s.get(ForumSection, int(section_id))
                if sec is None:
                    raise ValueError("SECTION_NOT_FOUND")
                if not sec.accepts_notes:
                    raise ValueError("SECTION_DOES_NOT_ACCEPT_NOTES")
                target_sec_id = int(sec.id)
                sec_name = sec.name
            else:
                first_open = s.scalars(
                    select(ForumSection)
                    .where(ForumSection.accepts_notes.is_(True))
                    .order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
                ).first()
                if first_open is None:
                    raise ValueError("SECTION_REQUIRED")
                target_sec_id = int(first_open.id)
                sec_name = first_open.name

            note = Note(
                section_id=target_sec_id,
                icon=clean_icon,
                body=clean_body,
                tags=clean_tags,
                is_pinned=bool(is_pinned),
                is_hidden=bool(is_hidden),
                created_at=now,
                updated_at=now,
            )
            s.add(note)
            s.flush()
            nid = int(note.id)
            if norm_specs:
                self._sync_note_images(s, nid, norm_specs)
        return self._get_single_note(nid, sec_name)

    def update_note(
        self,
        note_id: int,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        is_hidden: bool = False,
        section_id: int | None = None,
        icon: str | None = None,
        image_paths: list[Any] | None = None,
    ) -> dict[str, Any]:
        norm_specs = self._normalize_image_specs(image_paths)
        clean_body = validate_note_body(body)
        clean_tags = normalize_tags(tags)
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                raise ValueError("NOTE_NOT_FOUND")
            sec_name = ""
            if section_id is not None:
                sec = s.get(ForumSection, int(section_id))
                if sec is None:
                    raise ValueError("SECTION_NOT_FOUND")
                if not sec.accepts_notes:
                    raise ValueError("SECTION_DOES_NOT_ACCEPT_NOTES")
                note.section_id = int(sec.id)
                sec_name = sec.name
            elif note.section_id is not None:
                esec = s.get(ForumSection, int(note.section_id))
                if esec is not None and esec.accepts_notes:
                    sec_name = esec.name
                else:
                    first_open = s.scalars(
                        select(ForumSection)
                        .where(ForumSection.accepts_notes.is_(True))
                        .order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
                    ).first()
                    if first_open is None:
                        raise ValueError("SECTION_REQUIRED")
                    note.section_id = int(first_open.id)
                    sec_name = first_open.name
            else:
                first_open = s.scalars(
                    select(ForumSection)
                    .where(ForumSection.accepts_notes.is_(True))
                    .order_by(ForumSection.sort_order.asc(), ForumSection.id.asc())
                ).first()
                if first_open is None:
                    raise ValueError("SECTION_REQUIRED")
                note.section_id = int(first_open.id)
                sec_name = first_open.name

            note.body = clean_body
            note.tags = clean_tags
            if icon is not None and icon.strip():
                note.icon = icon.strip()
            note.is_pinned = bool(is_pinned)
            note.is_hidden = bool(is_hidden)
            note.updated_at = datetime.now(timezone.utc)
            if norm_specs is not None:
                self._sync_note_images(s, int(note.id), norm_specs)
            s.flush()
        return self._get_single_note(int(note_id), sec_name)

    def toggle_pin(self, note_id: int) -> dict[str, Any]:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                raise ValueError("NOTE_NOT_FOUND")
            note.is_pinned = not bool(note.is_pinned)
            note.updated_at = datetime.now(timezone.utc)
            s.flush()
        return self._get_single_note(int(note_id))

    def delete_note(self, note_id: int) -> bool:
        orphan_names: list[str] = []
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                return False
            imgs = s.scalars(select(NoteImage).where(NoteImage.note_id == int(note_id))).all()
            orphan_names = [im.filename for im in imgs]
            s.delete(note)
        for fn in orphan_names:
            self._cleanup_orphan_image_file(fn)
        return True

    def export_with_images(self, target_file: Path | str, include_hidden: bool = False) -> dict[str, Any]:
        out_path = Path(target_file).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        export_img_dir = out_path.parent / "images"
        export_img_dir.mkdir(parents=True, exist_ok=True)

        rows = self.list_notes(include_hidden=include_hidden)
        exported_images: list[str] = []
        for r in rows:
            rel_list: list[str] = []
            meta_list: list[dict[str, str]] = []
            for im in r.get("images") or []:
                src_p = Path(im["path"])
                if src_p.exists() and src_p.is_file():
                    dst_p = export_img_dir / im["filename"]
                    shutil.copy2(src_p, dst_p)
                    if im["filename"] not in exported_images:
                        exported_images.append(im["filename"])
                    rel_list.append(im["export_rel_path"])
                    meta_list.append({
                        "file": im["export_rel_path"],
                        "people": im.get("people", ""),
                        "objects": im.get("objects", ""),
                        "actions": im.get("actions", ""),
                        "object_properties": im.get("object_properties", ""),
                    })
            r["exported_images"] = rel_list
            r["exported_images_meta"] = meta_list

        is_json = out_path.suffix.lower() == ".json"
        if is_json:
            payload = [{k: v for k, v in r.items() if k != "images"} for r in rows]
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([
                "id", "section_id", "section_name", "icon", "body", "tags",
                "is_general", "is_pinned", "is_hidden", "replies_count", "image_files", "updated_at",
            ])
            for r in rows:
                writer.writerow([
                    r["id"], r["section_id"], r["section_name"], r["icon"], r["body"], r["tags"],
                    r["is_general"], r["is_pinned"], r["is_hidden"], r["replies_count"],
                    " | ".join(r.get("exported_images") or []), r["updated_at"],
                ])
            out_path.write_text("\ufeff" + buf.getvalue(), encoding="utf-8")

        return {
            "notes_count": len(rows),
            "images_count": len(exported_images),
            "images_dir": str(export_img_dir),
            "export_file": str(out_path),
        }

    def export_csv(self, include_hidden: bool = False) -> str:
        rows = self.list_notes(include_hidden=include_hidden)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "section_id", "section_name", "icon", "body", "tags", "is_general", "is_pinned", "is_hidden", "replies_count", "image_files", "updated_at"])
        for r in rows:
            writer.writerow([
                r["id"], r["section_id"], r["section_name"], r["icon"], r["body"], r["tags"],
                r["is_general"], r["is_pinned"], r["is_hidden"], r["replies_count"],
                " | ".join(r.get("image_files") or []), r["updated_at"],
            ])
        return "\ufeff" + buf.getvalue()

    def export_json(self, include_hidden: bool = False) -> str:
        rows = self.list_notes(include_hidden=include_hidden)
        return json.dumps(rows, ensure_ascii=False, indent=2)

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

    # ------------------------------------------------------------------
    # Cover Banner Persistence (Ready-Made Presets + User Custom Image)
    # ------------------------------------------------------------------
    def get_cover_config(self) -> dict[str, str]:
        mode = self.get_setting("cover_mode", "preset")
        val = self.get_setting("cover_value", COVER_PRESETS[0])
        if mode == "custom" and val:
            custom_path = self.db.covers_dir / val
            if custom_path.exists() and custom_path.is_file():
                return {"mode": "custom", "value": val, "path": str(custom_path)}
        if val not in COVER_PRESETS:
            val = COVER_PRESETS[0]
        return {"mode": "preset", "value": val, "path": ""}

    def set_cover_preset(self, preset_id: str) -> dict[str, str]:
        pid = preset_id if preset_id in COVER_PRESETS else COVER_PRESETS[0]
        self.set_setting("cover_mode", "preset")
        self.set_setting("cover_value", pid)
        return self.get_cover_config()

    def save_custom_cover(self, source_path: str | Path) -> dict[str, str]:
        src = Path(source_path)
        if not src.exists() or not src.is_file():
            raise ValueError("COVER_FILE_NOT_FOUND")
        ext = src.suffix.lower() if src.suffix else ".png"
        if ext not in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            ext = ".png"
        fname = f"cover_{uuid.uuid4().hex[:12]}{ext}"
        dest = self.db.covers_dir / fname
        shutil.copy2(src, dest)
        self.set_setting("cover_mode", "custom")
        self.set_setting("cover_value", fname)
        return self.get_cover_config()

    def seed_if_empty(self) -> int:
        gen_sec = self.ensure_at_least_one_notes_section()
        gen_sid = int(gen_sec["id"])
        with self.db.session() as s:
            if s.scalar(select(Note.id).limit(1)) is not None:
                return 0

        cat_main = self.create_section(
            name="تصنيف الأقسام الرئيسية",
            description="تصنيف حاوٍ لا يقبل إضافة الملاحظات مباشرة ويضم الأقسام الرئيسية والفرعية.",
            parent_id=None,
            accepts_notes=False,
            icon="📁",
        )
        sec_main = self.create_section(
            name="القسم الرئيسي للملاحظات",
            description="قسم رئيسي مخصص لتدوين الملاحظات المباشرة من كلمتين حتى 250 كلمة.",
            parent_id=cat_main["id"],
            accepts_notes=True,
            icon="💬",
        )
        sec_sub = self.create_section(
            name="قسم فرعي للمتابعة",
            description="قسم فرعي تابع للقسم الرئيسي لمتابعة المهام والأفكار السريعة.",
            parent_id=sec_main["id"],
            accepts_notes=True,
            icon="🎯",
        )

        samples = [
            (
                sec_main["id"],
                "💡",
                "مرحباً بك في MOUSSAHAMDI Notebook 1.1.0 Gold! يجمع هذا الإصدار الموحد كافة المزايا من واجهة المنتديات والصفحات والردود والمحرر والصور ومحرك البحث.",
                "ترحيب، منتدى",
                True,
                False,
            ),
            (
                sec_sub["id"],
                "📌",
                "مراجعة قائمة المشتريات الأسبوعية ومقارنة عروض الأسعار قبل اعتماد الطلب النهائي صباح الغد.",
                "متابعة، مشتريات",
                True,
                False,
            ),
            (
                gen_sid,
                "📝",
                "ملحوظة سريعة عامة بدون كلمات دلالية مرتبطة بقسم الملاحظات العامة.",
                "",
                False,
                False,
            ),
        ]
        created_notes = []
        for sid, ic, body, tags, pinned, hidden in samples:
            created_notes.append(self.create_note(body=body, tags=tags, is_pinned=pinned, is_hidden=hidden, section_id=sid, icon=ic))
        if created_notes:
            self.add_comment(created_notes[0]["id"], "رد تجريبي أول على الملاحظة المثبّتة في المنتدى.", icon="✅")
        return len(samples)