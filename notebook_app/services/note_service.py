"""
Standalone Smart Notebook — Domain & Persistence Service (`services/note_service.py`)
Enforces the exact Notebook specifications:
  - Direct note text ONLY (NO title column!).
  - Word-count bounds: strictly 2..250 words (`NOTE_MIN_2_WORDS` / `NOTE_MAX_250_WORDS`).
  - Optional tags (comma / Arabic-comma / semicolon separated); empty tags -> General Note (`is_general`).
  - Hidden notes (`is_hidden=True`) remain completely hidden unless explicitly revealed (`include_hidden=True`).
  - Pinned notes (`is_pinned=True`) stay pinned to the top.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from notebook_app.core.database import AppSetting, DatabaseManager, Note

NOTE_MIN_WORDS = 2
NOTE_MAX_WORDS = 250


def count_words(text: str) -> int:
    return len([w for w in (text or "").strip().split() if w])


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
    """Clean CRUD, search, filtering, settings & export engine for Sticky Notes."""

    def __init__(self, db: DatabaseManager):
        self.db = db

    @staticmethod
    def _serialize(n: Note) -> dict[str, Any]:
        tags_list = split_tags(n.tags or "")
        ts = n.updated_at or n.created_at
        ts_str = ts.strftime("%Y-%m-%d %H:%M") if ts else ""
        return {
            "id": int(n.id),
            "body": n.body,
            "word_count": count_words(n.body),
            "tags": n.tags or "",
            "tags_list": tags_list,
            "is_general": len(tags_list) == 0,
            "is_pinned": bool(n.is_pinned),
            "is_hidden": bool(n.is_hidden),
            "updated_at": ts_str,
        }

    # ------------------------------------------------------------------
    # Notes CRUD & Queries
    # ------------------------------------------------------------------
    def list_notes(
        self,
        q: str = "",
        filter_mode: str = "all",
        tag_filter: str = "",
        include_hidden: bool = False,
    ) -> list[dict[str, Any]]:
        query_l = (q or "").strip().lower()
        t_filter = (tag_filter or "").strip().lower()
        with self.db.session() as s:
            stmt = select(Note).order_by(Note.is_pinned.desc(), Note.updated_at.desc(), Note.id.desc())
            rows = [self._serialize(n) for n in s.scalars(stmt).all()]

        out: list[dict[str, Any]] = []
        for r in rows:
            if not include_hidden and r["is_hidden"]:
                continue
            if filter_mode == "general" and not r["is_general"]:
                continue
            if filter_mode == "pinned" and not r["is_pinned"]:
                continue
            if t_filter and not any(t.lower() == t_filter for t in r["tags_list"]):
                continue
            if query_l:
                hay = f"{r['body']} {r['tags']}".lower()
                if query_l not in hay:
                    continue
            out.append(r)
        return out

    def stats(self, include_hidden: bool = False) -> dict[str, int]:
        with self.db.session() as s:
            all_rows = s.scalars(select(Note)).all()
        visible = [n for n in all_rows if include_hidden or not n.is_hidden]
        return {
            "total": len(visible),
            "pinned": sum(1 for n in visible if n.is_pinned),
            "hidden": sum(1 for n in all_rows if n.is_hidden),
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

    def create_note(
        self,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        is_hidden: bool = False,
    ) -> dict[str, Any]:
        clean_body = validate_note_body(body)
        clean_tags = normalize_tags(tags)
        now = datetime.now(timezone.utc)
        with self.db.session() as s:
            note = Note(
                body=clean_body,
                tags=clean_tags,
                is_pinned=bool(is_pinned),
                is_hidden=bool(is_hidden),
                created_at=now,
                updated_at=now,
            )
            s.add(note)
            s.flush()
            return self._serialize(note)

    def update_note(
        self,
        note_id: int,
        body: str,
        tags: str = "",
        is_pinned: bool = False,
        is_hidden: bool = False,
    ) -> dict[str, Any]:
        clean_body = validate_note_body(body)
        clean_tags = normalize_tags(tags)
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                raise ValueError("NOTE_NOT_FOUND")
            note.body = clean_body
            note.tags = clean_tags
            note.is_pinned = bool(is_pinned)
            note.is_hidden = bool(is_hidden)
            note.updated_at = datetime.now(timezone.utc)
            s.flush()
            return self._serialize(note)

    def toggle_pin(self, note_id: int) -> dict[str, Any]:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                raise ValueError("NOTE_NOT_FOUND")
            note.is_pinned = not bool(note.is_pinned)
            note.updated_at = datetime.now(timezone.utc)
            s.flush()
            return self._serialize(note)

    def delete_note(self, note_id: int) -> bool:
        with self.db.session() as s:
            note = s.get(Note, int(note_id))
            if note is None:
                return False
            s.delete(note)
            return True

    # ------------------------------------------------------------------
    # Export (CSV / JSON)
    # ------------------------------------------------------------------
    def export_csv(self, include_hidden: bool = False) -> str:
        rows = self.list_notes(include_hidden=include_hidden)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "body", "tags", "is_general", "is_pinned", "is_hidden", "updated_at"])
        for r in rows:
            writer.writerow([r["id"], r["body"], r["tags"], r["is_general"], r["is_pinned"], r["is_hidden"], r["updated_at"]])
        return "\ufeff" + buf.getvalue()

    def export_json(self, include_hidden: bool = False) -> str:
        rows = self.list_notes(include_hidden=include_hidden)
        return json.dumps(rows, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # Settings Persistence & Initial Demo Seeding
    # ------------------------------------------------------------------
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
        """Seeds a handful of realistic starter sticky notes ONLY on a brand-new empty DB."""
        with self.db.session() as s:
            if s.scalar(select(Note.id).limit(1)) is not None:
                return 0
        samples = [
            (
                "مرحباً بك في MOUSSAHAMDI Notebook 1.0.0 Gold المجاني (www.moussahamdi.com)! اكتب ملاحظاتك مباشرة بدون عناوين من كلمتين وحتى 250 كلمة، وثبّت الأهم في الأعلى.",
                "ترحيب، إرشادات",
                True,
                False,
            ),
            (
                "مراجعة قائمة المشتريات الأسبوعية ومقارنة عروض الأسعار قبل اعتماد الطلب النهائي صباح الغد.",
                "متابعة، مشتريات",
                False,
                False,
            ),
            (
                "ملحوظة سريعة عامة بدون كلمات دلالية تُصنّف تلقائياً كملحوظة عامة لسهولة الرجوع إليها لاحقاً.",
                "",
                False,
                False,
            ),
            (
                "ملحوظة خاصة مخفية لا تظهر في القائمة الافتراضية إلا عند الضغط على زر إظهار المخفي.",
                "خاص",
                False,
                True,
            ),
        ]
        for body, tags, pinned, hidden in samples:
            self.create_note(body=body, tags=tags, is_pinned=pinned, is_hidden=hidden)
        return len(samples)
