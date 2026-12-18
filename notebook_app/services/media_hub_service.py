"""Media Hub domain service for MOUSSAHAMDI Notebook 1.8.5 Gold.

Covers:
- 8-second Video Note Reels with daily Like (max 1/day, cumulative across days)
  and daily View (unlimited replays, max 5 counted views/day) rules
- Photo Album, Document Scanner & Handwritten Note Enhancement Engine (pure Qt QImage offline)
- Structured Visual Properties (e.g. flower color, carpet color, wall color) & Contact Linking
- Radio Audio Timestamp Markers (second-by-second comments & jump-to-second)
"""

from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTransform
from sqlalchemy import func, select

from notebook_app.models import (
    AudioAttachment,
    AudioMarker,
    ContactPhone,
    ContactProfile,
    Note,
    NoteImage,
    ReelDailyLike,
    ReelDailyView,
    VideoReel,
    utc_now,
)

if TYPE_CHECKING:
    from notebook_app.services.note_service import NoteService


# =============================================================================
# 1. Deterministic 8s Video Reel Business Rules (100% Parity with Mobile 1.2.0)
# =============================================================================

class ReelRules:
    MAX_REEL_DURATION_SECONDS: int = 8
    MAX_REEL_DURATION_MS: int = 8_000
    MAX_DAILY_LIKES_PER_REEL: int = 1
    MAX_DAILY_COUNTED_VIEWS_PER_REEL: int = 5

    @staticmethod
    def local_date_key(dt: datetime | None = None) -> str:
        val = dt if dt is not None else datetime.now()
        if val.tzinfo is not None:
            val = val.astimezone()
        return val.strftime("%Y-%m-%d")

    @classmethod
    def clamp_reel_duration_ms(cls, raw_ms: int) -> int:
        if raw_ms <= 0:
            return cls.MAX_REEL_DURATION_MS
        return min(int(raw_ms), cls.MAX_REEL_DURATION_MS)

    @classmethod
    def evaluate_daily_like(
        cls,
        *,
        liked_dates: set[str],
        date_key: str,
        current_total_likes: int,
    ) -> tuple[bool, int]:
        if date_key in liked_dates:
            return False, int(current_total_likes)
        return True, int(current_total_likes) + 1

    @classmethod
    def evaluate_daily_view(
        cls,
        *,
        current_daily_count: int,
        current_total_views: int,
    ) -> tuple[bool, int, int]:
        if current_daily_count >= cls.MAX_DAILY_COUNTED_VIEWS_PER_REEL:
            return False, int(current_daily_count), int(current_total_views)
        return True, int(current_daily_count) + 1, int(current_total_views) + 1


# =============================================================================
# 2. Visual Properties Serialization Helpers
# =============================================================================

def parse_properties(raw_json: str | None) -> list[dict[str, str]]:
    if not raw_json or not raw_json.strip():
        return []
    try:
        data = json.loads(raw_json)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, str]] = []
    for item in data:
        if isinstance(item, dict):
            k = str(item.get("key") or "").strip()
            v = str(item.get("value") or "").strip()
            if k or v:
                out.append({"key": k, "value": v})
    return out


def encode_properties(props: list[dict[str, str]] | None) -> str:
    clean = []
    for item in (props or []):
        k = str(item.get("key") or "").strip()
        v = str(item.get("value") or "").strip()
        if k or v:
            clean.append({"key": k, "value": v})
    return json.dumps(clean, ensure_ascii=False)


def properties_to_summary(props: list[dict[str, str]] | None) -> str:
    parts = []
    for item in (props or []):
        k = str(item.get("key") or "").strip()
        v = str(item.get("value") or "").strip()
        if k and v:
            parts.append(f"{k}: {v}")
        elif v:
            parts.append(v)
        elif k:
            parts.append(k)
    return " | ".join(parts)


def parse_int_list(raw_json: str | None) -> list[int]:
    if not raw_json or not raw_json.strip():
        return []
    try:
        data = json.loads(raw_json)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out: list[int] = []
    for x in data:
        try:
            out.append(int(x))
        except (TypeError, ValueError):
            pass
    return out


def format_timestamp_sec(ms: int) -> str:
    sec = max(0, int(ms) // 1000)
    return f"{sec // 60:02d}:{sec % 60:02d}"


# =============================================================================
# 3. Pure-Qt Offline Document & Handwritten Note Scanner Engine
# =============================================================================

DOCUMENT_SCAN_MODES: tuple[str, ...] = (
    "document_color",
    "handwritten_boost",
    "black_and_white",
    "grayscale",
    "original",
)


class DocumentScannerEngine:
    """Offline pure-Qt QImage document & handwritten note enhancement engine."""

    @staticmethod
    def process_qimage(
        source: QImage,
        *,
        mode: str = "document_color",
        rotation_turns: int = 0,
        crop_left: float = 0.0,
        crop_top: float = 0.0,
        crop_right: float = 0.0,
        crop_bottom: float = 0.0,
        max_dim: int = 1800,
    ) -> QImage:
        if source.isNull():
            return source

        img = source.convertToFormat(QImage.Format_RGB888)

        # Downscale huge high-MP camera photos for fast crisp scanning
        if img.width() > max_dim or img.height() > max_dim:
            img = img.scaled(max_dim, max_dim, Qt.KeepAspectRatio, Qt.SmoothTransformation)

        # Apply 90° rotation
        turns = int(rotation_turns) % 4
        if turns:
            img = img.transformed(QTransform().rotate(turns * 90), Qt.SmoothTransformation)

        # Apply margin cropping
        cl = max(0.0, min(0.4, float(crop_left)))
        cr = max(0.0, min(0.4, float(crop_right)))
        ct = max(0.0, min(0.4, float(crop_top)))
        cb = max(0.0, min(0.4, float(crop_bottom)))
        if cl > 0 or cr > 0 or ct > 0 or cb > 0:
            w, h = img.width(), img.height()
            x = int(round(w * cl))
            y = int(round(h * ct))
            cw = max(16, min(w - x, int(round(w * (1.0 - cl - cr)))))
            ch = max(16, min(h - y, int(round(h * (1.0 - ct - cb)))))
            img = img.copy(x, y, cw, ch)

        if mode == "original":
            return img

        img = img.convertToFormat(QImage.Format_RGB888)
        w, h = img.width(), img.height()
        bpl = img.bytesPerLine()
        buf = bytearray(img.constBits())

        if mode == "grayscale":
            for y in range(h):
                row_off = y * bpl
                for x in range(w):
                    i = row_off + x * 3
                    g = (buf[i] * 77 + buf[i + 1] * 150 + buf[i + 2] * 29) >> 8
                    # Boost contrast + paper brightness
                    v = int((g - 128) * 1.42 + 140)
                    v = 0 if v < 0 else (255 if v > 255 else v)
                    buf[i] = buf[i + 1] = buf[i + 2] = v
            return QImage(bytes(buf), w, h, bpl, QImage.Format_RGB888).copy()

        if mode == "black_and_white":
            # Integral-image adaptive binarization (removes paper shadows cleanly)
            gray = bytearray(w * h)
            for y in range(h):
                row_off = y * bpl
                g_off = y * w
                for x in range(w):
                    i = row_off + x * 3
                    gray[g_off + x] = (buf[i] * 77 + buf[i + 1] * 150 + buf[i + 2] * 29) >> 8

            stride = w + 1
            integral = [0] * (stride * (h + 1))
            for y in range(h):
                row_sum = 0
                cur_row = (y + 1) * stride
                prev_row = y * stride
                g_off = y * w
                for x in range(w):
                    row_sum += gray[g_off + x]
                    integral[cur_row + x + 1] = integral[prev_row + x + 1] + row_sum

            radius = max(6, min(24, w // 32))
            for y in range(h):
                y1 = max(0, y - radius)
                y2 = min(h - 1, y + radius)
                r1 = y1 * stride
                r2 = (y2 + 1) * stride
                row_off = y * bpl
                g_off = y * w
                for x in range(w):
                    x1 = max(0, x - radius)
                    x2 = min(w - 1, x + radius)
                    cnt = (x2 - x1 + 1) * (y2 - y1 + 1)
                    area_sum = integral[r2 + x2 + 1] - integral[r1 + x2 + 1] - integral[r2 + x1] + integral[r1 + x1]
                    v = 0 if (gray[g_off + x] * cnt * 100) < (area_sum * 87) else 255
                    i = row_off + x * 3
                    buf[i] = buf[i + 1] = buf[i + 2] = v
            return QImage(bytes(buf), w, h, bpl, QImage.Format_RGB888).copy()

        # Color enhancement modes: document_color | handwritten_boost
        contrast = 1.52 if mode == "handwritten_boost" else 1.36
        bright_shift = 16 if mode == "handwritten_boost" else 12
        lut = [
            0 if int((c - 128) * contrast + 128 + bright_shift) < 0
            else (255 if int((c - 128) * contrast + 128 + bright_shift) > 255
                  else int((c - 128) * contrast + 128 + bright_shift))
            for c in range(256)
        ]
        for y in range(h):
            row_off = y * bpl
            end = row_off + w * 3
            for i in range(row_off, end):
                buf[i] = lut[buf[i]]
        return QImage(bytes(buf), w, h, bpl, QImage.Format_RGB888).copy()

    @classmethod
    def process_file_to_temp(
        cls,
        source_path: str | Path,
        *,
        mode: str = "document_color",
        rotation_turns: int = 0,
        crop_left: float = 0.0,
        crop_top: float = 0.0,
        crop_right: float = 0.0,
        crop_bottom: float = 0.0,
    ) -> Path:
        src = QImage(str(source_path))
        out_img = cls.process_qimage(
            src,
            mode=mode,
            rotation_turns=rotation_turns,
            crop_left=crop_left,
            crop_top=crop_top,
            crop_right=crop_right,
            crop_bottom=crop_bottom,
        )
        out_path = Path(tempfile.gettempdir()) / f"mh_doc_scan_{uuid.uuid4().hex[:10]}.jpg"
        out_img.save(str(out_path), "JPG", 90)
        return out_path


# =============================================================================
# 4. MediaHubService (Photos, 8s Video Reels, Contact Linking, Radio Markers)
# =============================================================================

class MediaHubService:
    """High-level service backing the Photos, Video Reels, and Radio Markers hubs."""

    def __init__(self, note_service: NoteService):
        self.notes = note_service
        self.db = note_service.db

    def _resolve_default_section_id(self, section_id: int | None = None) -> int:
        if section_id is not None:
            sec = self.notes.get_section(int(section_id))
            if sec is not None and sec.get("accepts_notes"):
                return int(sec["id"])
        open_secs = self.notes.list_note_accepting_sections()
        if open_secs:
            return int(open_secs[0]["id"])
        created = self.notes.create_section(
            name="الملاحظات العامة",
            description="قسم افتراضي للملاحظات والصور والفيديو والصوتيات.",
            accepts_notes=True,
            icon="📝",
        )
        return int(created["id"])

    # ------------------------------------------------------------------
    # Contacts Linking
    # ------------------------------------------------------------------
    def list_contacts_for_linking(self) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.execute(
                select(ContactProfile, Note.body)
                .join(Note, Note.id == ContactProfile.note_id)
                .order_by(ContactProfile.full_name.asc(), ContactProfile.id.asc())
            ).all()
            out: list[dict[str, Any]] = []
            for cp, body in rows:
                ph = s.scalar(
                    select(ContactPhone.phone_number)
                    .where(ContactPhone.contact_id == cp.id)
                    .order_by(ContactPhone.sort_order.asc(), ContactPhone.id.asc())
                    .limit(1)
                )
                name = (cp.full_name or "").strip() or (body or "").splitlines()[0].strip()
                out.append({
                    "note_id": int(cp.note_id),
                    "full_name": name,
                    "phone": ph or "",
                    "email": cp.email or "",
                })
            return out

    def create_quick_contact(self, full_name: str, phone: str = "") -> dict[str, Any]:
        clean_name = (full_name or "").strip()
        clean_phone = (phone or "").strip()
        if not clean_name:
            raise ValueError("CONTACT_NAME_REQUIRED")
        title = f"{clean_name} — {clean_phone}" if clean_phone else clean_name
        created = self.notes.create_note(
            body=title,
            section_id=self._resolve_default_section_id(),
            note_type="contact",
            contact_data={
                "full_name": clean_name,
                "phones": [{"label": "Mobile", "phone_number": clean_phone}] if clean_phone else [],
            },
        )
        return {
            "note_id": int(created["id"]),
            "full_name": clean_name,
            "phone": clean_phone,
            "email": "",
        }

    def _resolve_contact_names(self, contact_note_ids: list[int]) -> list[str]:
        if not contact_note_ids:
            return []
        with self.db.session() as s:
            rows = s.scalars(
                select(ContactProfile.full_name).where(ContactProfile.note_id.in_(contact_note_ids))
            ).all()
            return [r.strip() for r in rows if r and r.strip()]

    # ------------------------------------------------------------------
    # Photo Album, Document Scanner & Visual Properties
    # ------------------------------------------------------------------
    def list_image_categories(self) -> list[str]:
        with self.db.session() as s:
            rows = s.scalars(
                select(NoteImage.category)
                .where(NoteImage.category.is_not(None))
                .where(NoteImage.category != "")
                .distinct()
                .order_by(NoteImage.category.asc())
            ).all()
            return sorted({r.strip() for r in rows if r and r.strip()})

    def list_album_images(
        self,
        *,
        query: str = "",
        media_kind: str = "all",
        category: str | None = None,
        contact_note_id: int | None = None,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        cat_filter = (category or "").strip().lower()
        kind_filter = (media_kind or "all").strip().lower()

        with self.db.session() as s:
            rows = s.execute(
                select(NoteImage, Note.body)
                .join(Note, Note.id == NoteImage.note_id)
                .order_by(NoteImage.created_at.desc(), NoteImage.id.desc())
                .limit(max(limit, 500))
            ).all()
            out: list[dict[str, Any]] = []
            for img_row, note_body in rows:
                mk = (img_row.media_kind or "photo").strip().lower() or "photo"
                if kind_filter != "all" and mk != kind_filter:
                    continue
                if cat_filter and cat_filter != "all" and (img_row.category or "").strip().lower() != cat_filter:
                    continue
                cids = parse_int_list(img_row.contact_ids_json)
                if contact_note_id is not None and int(contact_note_id) not in cids:
                    continue
                props = parse_properties(img_row.properties_json)
                if q:
                    blob = " ".join([
                        img_row.caption or "",
                        img_row.people or "",
                        img_row.objects or "",
                        img_row.actions or "",
                        img_row.object_properties or "",
                        img_row.category or "",
                        img_row.properties_json or "",
                        note_body or "",
                    ]).lower()
                    if q not in blob:
                        continue
                out.append({
                    "id": int(img_row.id),
                    "note_id": int(img_row.note_id),
                    "filename": img_row.filename,
                    "path": str(self.db.images_dir / img_row.filename),
                    "caption": img_row.caption or "",
                    "people": img_row.people or "",
                    "objects": img_row.objects or "",
                    "actions": img_row.actions or "",
                    "object_properties": img_row.object_properties or "",
                    "media_kind": mk,
                    "category": img_row.category or "",
                    "properties": props,
                    "contact_ids": cids,
                    "note_body": note_body or "",
                    "created_at": self.notes._format_ts(img_row.created_at),
                })
                if len(out) >= limit:
                    break
            return out

    def create_photo_note(
        self,
        source_path: str | Path,
        *,
        caption: str = "",
        media_kind: str = "photo",
        category: str = "",
        properties: list[dict[str, str]] | None = None,
        objects: str = "",
        actions: str = "",
        contact_note_ids: list[int] | None = None,
        extra_people: str = "",
        section_id: int | None = None,
    ) -> dict[str, Any]:
        src = Path(source_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("IMAGE_FILE_NOT_FOUND")

        cids = [int(x) for x in (contact_note_ids or [])]
        linked_names = self._resolve_contact_names(cids)
        people_parts = [*linked_names]
        if (extra_people or "").strip():
            people_parts.append(extra_people.strip())
        all_people = ", ".join(people_parts)

        clean_props = properties or []
        prop_summary = properties_to_summary(clean_props)
        mk = (media_kind or "photo").strip().lower()
        if mk not in ("photo", "document", "handwritten"):
            mk = "photo"
        kind_icon = "📄" if mk == "document" else ("✍️" if mk == "handwritten" else "🖼️")
        default_title = (
            "Scanned Document Note" if mk == "document"
            else ("Handwritten Note" if mk == "handwritten" else "Photo Note")
        )
        title_line = (caption or "").strip() or default_title
        lines = [f"{kind_icon} {title_line}"]
        if (category or "").strip():
            lines.append(f"📂 {category.strip()}")
        if prop_summary:
            lines.append(f"🎨 {prop_summary}")
        if all_people:
            lines.append(f"👥 {all_people}")
        if (objects or "").strip():
            lines.append(f"🔎 {objects.strip()}")

        # Ensure minimum 2 words for simple note validation
        body_text = "\n".join(lines)
        if len(body_text.split()) < 2:
            body_text = f"{kind_icon} {title_line} — {mk}"

        tags_list = [mk]
        if (category or "").strip():
            tags_list.append(category.strip())
        note = self.notes.create_note(
            body=body_text,
            section_id=self._resolve_default_section_id(section_id),
            note_type="simple",
            icon=kind_icon,
            tags=", ".join(tags_list),
        )

        ext = src.suffix.lower() or ".jpg"
        filename = f"img_{uuid.uuid4().hex[:12]}{ext}"
        dest = self.db.images_dir / filename
        shutil.copy2(src, dest)

        with self.db.session() as s:
            row = NoteImage(
                note_id=int(note["id"]),
                filename=filename,
                caption=(caption or "").strip(),
                people=all_people,
                objects=(objects or "").strip(),
                actions=(actions or "").strip(),
                object_properties=prop_summary,
                media_kind=mk,
                category=(category or "").strip(),
                properties_json=encode_properties(clean_props),
                contact_ids_json=json.dumps(cids),
                sort_order=0,
            )
            s.add(row)
            s.flush()
            img_id = int(row.id)
            created_str = self.notes._format_ts(row.created_at)

        return {
            "id": img_id,
            "note_id": int(note["id"]),
            "filename": filename,
            "path": str(dest),
            "caption": (caption or "").strip(),
            "people": all_people,
            "objects": (objects or "").strip(),
            "actions": (actions or "").strip(),
            "object_properties": prop_summary,
            "media_kind": mk,
            "category": (category or "").strip(),
            "properties": clean_props,
            "contact_ids": cids,
            "note_body": body_text,
            "created_at": created_str,
        }

    def update_image_metadata(
        self,
        image_id: int,
        *,
        caption: str = "",
        media_kind: str = "photo",
        category: str = "",
        properties: list[dict[str, str]] | None = None,
        objects: str = "",
        actions: str = "",
        contact_note_ids: list[int] | None = None,
        extra_people: str = "",
    ) -> bool:
        cids = [int(x) for x in (contact_note_ids or [])]
        linked_names = self._resolve_contact_names(cids)
        people_parts = [*linked_names]
        if (extra_people or "").strip():
            people_parts.append(extra_people.strip())
        all_people = ", ".join(people_parts)
        prop_summary = properties_to_summary(properties or [])

        with self.db.session() as s:
            row = s.get(NoteImage, int(image_id))
            if row is None:
                return False
            row.caption = (caption or "").strip()
            row.media_kind = (media_kind or "photo").strip().lower()
            row.category = (category or "").strip()
            row.people = all_people
            row.objects = (objects or "").strip()
            row.actions = (actions or "").strip()
            row.object_properties = prop_summary
            row.properties_json = encode_properties(properties or [])
            row.contact_ids_json = json.dumps(cids)
            note = s.get(Note, row.note_id)
            if note is not None:
                note.updated_at = utc_now()
            return True

    def replace_image_file(self, image_id: int, new_source_path: str | Path) -> bool:
        src = Path(new_source_path).expanduser()
        if not src.exists():
            return False
        with self.db.session() as s:
            row = s.get(NoteImage, int(image_id))
            if row is None:
                return False
            dest = self.db.images_dir / row.filename
            shutil.copy2(src, dest)
            note = s.get(Note, row.note_id)
            if note is not None:
                note.updated_at = utc_now()
            return True

    def delete_album_image(self, image_id: int) -> bool:
        with self.db.session() as s:
            row = s.get(NoteImage, int(image_id))
            if row is None:
                return False
            fn = row.filename
            s.delete(row)
        try:
            (self.db.images_dir / fn).unlink(missing_ok=True)
        except OSError:
            pass
        return True

    # ------------------------------------------------------------------
    # Video Reels (8s clips, max 1 like/day, max 5 counted views/day)
    # ------------------------------------------------------------------
    def list_video_reels(
        self,
        *,
        query: str = "",
        category: str | None = None,
        contact_note_id: int | None = None,
        now: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        today = ReelRules.local_date_key(now)
        q = (query or "").strip().lower()
        cat_filter = (category or "").strip().lower()

        with self.db.session() as s:
            reels = s.scalars(
                select(VideoReel)
                .order_by(VideoReel.created_at.desc(), VideoReel.id.desc())
                .limit(max(limit, 400))
            ).all()
            liked_today_ids = set(
                s.scalars(select(ReelDailyLike.reel_id).where(ReelDailyLike.like_date == today)).all()
            )
            views_today_map = {
                int(rid): int(cnt)
                for rid, cnt in s.execute(
                    select(ReelDailyView.reel_id, ReelDailyView.view_count).where(ReelDailyView.view_date == today)
                ).all()
            }

            out: list[dict[str, Any]] = []
            for r in reels:
                if cat_filter and cat_filter != "all" and (r.category or "").strip().lower() != cat_filter:
                    continue
                cids = parse_int_list(r.contact_ids_json)
                if contact_note_id is not None and int(contact_note_id) not in cids:
                    continue
                props = parse_properties(r.properties_json)
                if q:
                    blob = " ".join([
                        r.caption or "",
                        r.category or "",
                        r.people or "",
                        r.objects or "",
                        r.actions or "",
                        r.object_properties or "",
                        r.properties_json or "",
                    ]).lower()
                    if q not in blob:
                        continue
                rid = int(r.id)
                out.append({
                    "id": rid,
                    "note_id": int(r.note_id) if r.note_id is not None else None,
                    "filename": r.filename,
                    "path": str(self.db.videos_dir / r.filename),
                    "caption": r.caption or "",
                    "category": r.category or "general",
                    "duration_ms": int(r.duration_ms or ReelRules.MAX_REEL_DURATION_MS),
                    "people": r.people or "",
                    "objects": r.objects or "",
                    "actions": r.actions or "",
                    "object_properties": r.object_properties or "",
                    "properties": props,
                    "contact_ids": cids,
                    "total_likes": int(r.total_likes or 0),
                    "total_views": int(r.total_views or 0),
                    "liked_today": rid in liked_today_ids,
                    "views_today": views_today_map.get(rid, 0),
                    "created_at": self.notes._format_ts(r.created_at),
                })
                if len(out) >= limit:
                    break
            return out

    def create_video_reel(
        self,
        source_video_path: str | Path,
        *,
        caption: str = "",
        category: str = "general",
        duration_ms: int = ReelRules.MAX_REEL_DURATION_MS,
        properties: list[dict[str, str]] | None = None,
        objects: str = "",
        actions: str = "",
        contact_note_ids: list[int] | None = None,
        extra_people: str = "",
        section_id: int | None = None,
    ) -> dict[str, Any]:
        src = Path(source_video_path).expanduser()
        if not src.exists() or not src.is_file():
            raise ValueError("VIDEO_FILE_NOT_FOUND")

        ext = src.suffix.lower() or ".mp4"
        filename = f"reel_{uuid.uuid4().hex[:12]}{ext}"
        dest = self.db.videos_dir / filename
        shutil.copy2(src, dest)

        cids = [int(x) for x in (contact_note_ids or [])]
        linked_names = self._resolve_contact_names(cids)
        people_parts = [*linked_names]
        if (extra_people or "").strip():
            people_parts.append(extra_people.strip())
        all_people = ", ".join(people_parts)

        clean_props = properties or []
        prop_summary = properties_to_summary(clean_props)
        clamped_ms = ReelRules.clamp_reel_duration_ms(duration_ms)
        clean_cat = (category or "").strip() or "general"

        title_line = (caption or "").strip() or "Video Note (8s)"
        lines = [f"🎬 {title_line}", f"📂 {clean_cat}"]
        if prop_summary:
            lines.append(f"🎨 {prop_summary}")
        if all_people:
            lines.append(f"👥 {all_people}")
        if (objects or "").strip():
            lines.append(f"🔎 {objects.strip()}")

        note = self.notes.create_note(
            body="\n".join(lines),
            section_id=self._resolve_default_section_id(section_id),
            note_type="simple",
            icon="🎬",
            tags=f"reel, {clean_cat}",
        )

        with self.db.session() as s:
            row = VideoReel(
                note_id=int(note["id"]),
                filename=filename,
                caption=(caption or "").strip(),
                category=clean_cat,
                duration_ms=clamped_ms,
                people=all_people,
                objects=(objects or "").strip(),
                actions=(actions or "").strip(),
                object_properties=prop_summary,
                properties_json=encode_properties(clean_props),
                contact_ids_json=json.dumps(cids),
                total_likes=0,
                total_views=0,
            )
            s.add(row)
            s.flush()
            rid = int(row.id)
            created_str = self.notes._format_ts(row.created_at)

        return {
            "id": rid,
            "note_id": int(note["id"]),
            "filename": filename,
            "path": str(dest),
            "caption": (caption or "").strip(),
            "category": clean_cat,
            "duration_ms": clamped_ms,
            "people": all_people,
            "objects": (objects or "").strip(),
            "actions": (actions or "").strip(),
            "object_properties": prop_summary,
            "properties": clean_props,
            "contact_ids": cids,
            "total_likes": 0,
            "total_views": 0,
            "liked_today": False,
            "views_today": 0,
            "created_at": created_str,
        }

    def update_video_reel_metadata(
        self,
        reel_id: int,
        *,
        caption: str = "",
        category: str = "general",
        properties: list[dict[str, str]] | None = None,
        objects: str = "",
        actions: str = "",
        contact_note_ids: list[int] | None = None,
        extra_people: str = "",
    ) -> bool:
        cids = [int(x) for x in (contact_note_ids or [])]
        linked_names = self._resolve_contact_names(cids)
        people_parts = [*linked_names]
        if (extra_people or "").strip():
            people_parts.append(extra_people.strip())
        all_people = ", ".join(people_parts)
        prop_summary = properties_to_summary(properties or [])
        clean_cat = (category or "").strip() or "general"

        with self.db.session() as s:
            row = s.get(VideoReel, int(reel_id))
            if row is None:
                return False
            row.caption = (caption or "").strip()
            row.category = clean_cat
            row.people = all_people
            row.objects = (objects or "").strip()
            row.actions = (actions or "").strip()
            row.object_properties = prop_summary
            row.properties_json = encode_properties(properties or [])
            row.contact_ids_json = json.dumps(cids)
            row.updated_at = utc_now()
            if row.note_id is not None:
                note = s.get(Note, row.note_id)
                if note is not None:
                    lines = [f"🎬 {row.caption or 'Video Note (8s)'}", f"📂 {clean_cat}"]
                    if prop_summary:
                        lines.append(f"🎨 {prop_summary}")
                    if all_people:
                        lines.append(f"👥 {all_people}")
                    if row.objects:
                        lines.append(f"🔎 {row.objects}")
                    note.body = "\n".join(lines)
                    note.updated_at = utc_now()
            return True

    def delete_video_reel(self, reel_id: int) -> bool:
        with self.db.session() as s:
            row = s.get(VideoReel, int(reel_id))
            if row is None:
                return False
            fn = row.filename
            s.delete(row)
        try:
            (self.db.videos_dir / fn).unlink(missing_ok=True)
        except OSError:
            pass
        return True

    def record_reel_like(self, reel_id: int, *, now: datetime | None = None) -> dict[str, Any]:
        """Record a daily like: cumulative across days, max 1 like per reel per day."""
        today = ReelRules.local_date_key(now)
        with self.db.session() as s:
            reel = s.get(VideoReel, int(reel_id))
            if reel is None:
                return {"added": False, "total_likes": 0, "liked_today": False}
            existing = s.scalar(
                select(ReelDailyLike.id)
                .where(ReelDailyLike.reel_id == int(reel_id))
                .where(ReelDailyLike.like_date == today)
                .limit(1)
            )
            if existing is not None:
                return {"added": False, "total_likes": int(reel.total_likes or 0), "liked_today": True}
            s.add(ReelDailyLike(reel_id=int(reel_id), like_date=today))
            reel.total_likes = int(reel.total_likes or 0) + 1
            reel.updated_at = utc_now()
            return {"added": True, "total_likes": int(reel.total_likes), "liked_today": True}

    def record_reel_view(self, reel_id: int, *, now: datetime | None = None) -> dict[str, Any]:
        """Record a view: unlimited replays allowed, max 5 counted views per reel per day."""
        today = ReelRules.local_date_key(now)
        with self.db.session() as s:
            reel = s.get(VideoReel, int(reel_id))
            if reel is None:
                return {"counted": False, "total_views": 0, "views_today": 0}
            daily = s.get(ReelDailyView, (int(reel_id), today))
            cur_daily = int(daily.view_count) if daily is not None else 0
            cur_total = int(reel.total_views or 0)
            counted, new_daily, new_total = ReelRules.evaluate_daily_view(
                current_daily_count=cur_daily,
                current_total_views=cur_total,
            )
            if not counted:
                return {"counted": False, "total_views": cur_total, "views_today": cur_daily}
            if daily is None:
                s.add(ReelDailyView(reel_id=int(reel_id), view_date=today, view_count=new_daily))
            else:
                daily.view_count = new_daily
                daily.updated_at = utc_now()
            reel.total_views = new_total
            reel.updated_at = utc_now()
            return {"counted": True, "total_views": new_total, "views_today": new_daily}

    def get_reel_engagement_history(self, reel_id: int) -> dict[str, Any]:
        with self.db.session() as s:
            likes = s.scalars(
                select(ReelDailyLike.like_date)
                .where(ReelDailyLike.reel_id == int(reel_id))
                .order_by(ReelDailyLike.like_date.desc())
                .limit(60)
            ).all()
            views = s.execute(
                select(ReelDailyView.view_date, ReelDailyView.view_count)
                .where(ReelDailyView.reel_id == int(reel_id))
                .order_by(ReelDailyView.view_date.desc())
                .limit(60)
            ).all()
            return {
                "like_dates": list(likes),
                "daily_views": [{"view_date": d, "view_count": int(c)} for d, c in views],
            }

    # ------------------------------------------------------------------
    # Radio Audio Timestamp Markers (Second-by-Second Comments)
    # ------------------------------------------------------------------
    def list_audio_markers(self, audio_id: int) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.scalars(
                select(AudioMarker)
                .where(AudioMarker.audio_id == int(audio_id))
                .order_by(AudioMarker.position_ms.asc(), AudioMarker.id.asc())
            ).all()
            return [
                {
                    "id": int(m.id),
                    "audio_id": int(m.audio_id),
                    "position_ms": int(m.position_ms),
                    "position_seconds": int(m.position_ms) // 1000,
                    "timestamp": format_timestamp_sec(int(m.position_ms)),
                    "comment": m.comment or "",
                    "created_at": self.notes._format_ts(m.created_at),
                }
                for m in rows
            ]

    def add_audio_marker(self, audio_id: int, position_ms: int, comment: str) -> dict[str, Any]:
        safe_pos = max(0, int(position_ms))
        clean_comment = (comment or "").strip() or f"Marker @ {format_timestamp_sec(safe_pos)}"
        with self.db.session() as s:
            m = AudioMarker(
                audio_id=int(audio_id),
                position_ms=safe_pos,
                comment=clean_comment,
            )
            s.add(m)
            s.flush()
            return {
                "id": int(m.id),
                "audio_id": int(audio_id),
                "position_ms": safe_pos,
                "position_seconds": safe_pos // 1000,
                "timestamp": format_timestamp_sec(safe_pos),
                "comment": clean_comment,
                "created_at": self.notes._format_ts(m.created_at),
            }

    def update_audio_marker(
        self,
        marker_id: int,
        *,
        position_ms: int | None = None,
        comment: str | None = None,
    ) -> bool:
        with self.db.session() as s:
            m = s.get(AudioMarker, int(marker_id))
            if m is None:
                return False
            if position_ms is not None:
                m.position_ms = max(0, int(position_ms))
            if comment is not None:
                m.comment = comment.strip()
            m.updated_at = utc_now()
            return True

    def delete_audio_marker(self, marker_id: int) -> bool:
        with self.db.session() as s:
            m = s.get(AudioMarker, int(marker_id))
            if m is None:
                return False
            s.delete(m)
            return True

    def list_radio_clips_with_markers(self, *, query: str = "", limit: int = 300) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        with self.db.session() as s:
            rows = s.execute(
                select(AudioAttachment, Note.body)
                .join(Note, Note.id == AudioAttachment.note_id)
                .order_by(AudioAttachment.created_at.desc(), AudioAttachment.id.desc())
                .limit(max(limit, 500))
            ).all()
            marker_counts = {
                int(aid): int(cnt)
                for aid, cnt in s.execute(
                    select(AudioMarker.audio_id, func.count(AudioMarker.id)).group_by(AudioMarker.audio_id)
                ).all()
            }
            markers_by_audio: dict[int, list[str]] = {}
            if q:
                for aid, cmt in s.execute(select(AudioMarker.audio_id, AudioMarker.comment)).all():
                    markers_by_audio.setdefault(int(aid), []).append((cmt or "").lower())

            out: list[dict[str, Any]] = []
            for a, note_body in rows:
                aid = int(a.id)
                if q:
                    blob = " ".join([
                        (a.title or "").lower(),
                        (note_body or "").lower(),
                        " ".join(markers_by_audio.get(aid, [])),
                    ])
                    if q not in blob:
                        continue
                out.append({
                    "id": aid,
                    "note_id": int(a.note_id),
                    "filename": a.filename,
                    "path": str(self.db.audio_dir / a.filename),
                    "title": a.title or "",
                    "icon": a.icon or "",
                    "duration_ms": int(a.duration_ms or 0),
                    "marker_count": marker_counts.get(aid, 0),
                    "note_body": note_body or "",
                    "created_at": self.notes._format_ts(a.created_at),
                })
                if len(out) >= limit:
                    break
            return out

    def get_media_hub_stats(self) -> dict[str, int]:
        with self.db.session() as s:
            reels = int(s.scalar(select(func.count(VideoReel.id))) or 0)
            reel_likes = int(s.scalar(select(func.coalesce(func.sum(VideoReel.total_likes), 0))) or 0)
            reel_views = int(s.scalar(select(func.coalesce(func.sum(VideoReel.total_views), 0))) or 0)
            docs = int(s.scalar(select(func.count(NoteImage.id)).where(NoteImage.media_kind == "document")) or 0)
            handwritten = int(s.scalar(select(func.count(NoteImage.id)).where(NoteImage.media_kind == "handwritten")) or 0)
            markers = int(s.scalar(select(func.count(AudioMarker.id))) or 0)
            return {
                "reels": reels,
                "reel_likes": reel_likes,
                "reel_views": reel_views,
                "documents": docs,
                "handwritten": handwritten,
                "audio_markers": markers,
            }
