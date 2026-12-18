"""Core notebook ORM models (settings, sections, notes, comments, images)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from notebook_app.models.base import Base, utc_now


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class ForumSection(Base):
    __tablename__ = "forum_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    parent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forum_sections.id", ondelete="SET NULL"), nullable=True)
    accepts_notes: Mapped[bool] = mapped_column(Boolean, default=True)
    icon: Mapped[str] = mapped_column(String(16), default="📁")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    section_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forum_sections.id", ondelete="SET NULL"), nullable=True)
    note_type: Mapped[str] = mapped_column(String(24), default="simple")
    icon: Mapped[str] = mapped_column(String(16), default="📝")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[str] = mapped_column(String(300), default="")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class NoteComment(Base):
    __tablename__ = "note_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    icon: Mapped[str] = mapped_column(String(16), default="💬")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class NoteImage(Base):
    __tablename__ = "note_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(260), nullable=False)
    caption: Mapped[str] = mapped_column(String(200), default="")
    people: Mapped[str] = mapped_column(String(300), default="")
    objects: Mapped[str] = mapped_column(String(300), default="")
    actions: Mapped[str] = mapped_column(String(300), default="")
    object_properties: Mapped[str] = mapped_column(String(300), default="")
    media_kind: Mapped[str] = mapped_column(String(32), default="photo", server_default="photo")  # photo | document | handwritten
    category: Mapped[str] = mapped_column(String(120), default="", server_default="")
    properties_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    contact_ids_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CompoundNoteLink(Base):
    __tablename__ = "compound_note_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    target_note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    relation_label: Mapped[str] = mapped_column(String(80), default="related")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class FavoriteList(Base):
    __tablename__ = "favorite_lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("favorite_lists.id", ondelete="CASCADE"), nullable=True
    )
    node_kind: Mapped[str] = mapped_column(String(16), default="page")  # "folder" | "page"
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    icon: Mapped[str] = mapped_column(String(16), default="📄")
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class FavoriteListItem(Base):
    __tablename__ = "favorite_list_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    list_id: Mapped[int] = mapped_column(Integer, ForeignKey("favorite_lists.id", ondelete="CASCADE"), nullable=False)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AudioAttachment(Base):
    __tablename__ = "audio_attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), nullable=False)
    comment_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("note_comments.id", ondelete="CASCADE"), nullable=True)
    filename: Mapped[str] = mapped_column(String(260), nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="")
    icon: Mapped[str] = mapped_column(String(16), default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class VideoReel(Base):
    """8-second video note reel with visual properties, linked contacts, daily likes & views."""

    __tablename__ = "video_reels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    filename: Mapped[str] = mapped_column(String(260), nullable=False)
    caption: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(120), default="general")
    duration_ms: Mapped[int] = mapped_column(Integer, default=8000)
    people: Mapped[str] = mapped_column(String(400), default="")
    objects: Mapped[str] = mapped_column(String(400), default="")
    actions: Mapped[str] = mapped_column(String(400), default="")
    object_properties: Mapped[str] = mapped_column(Text, default="")
    properties_json: Mapped[str] = mapped_column(Text, default="[]")
    contact_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    total_likes: Mapped[int] = mapped_column(Integer, default=0)
    total_views: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ReelDailyLike(Base):
    """Tracks at most 1 like per reel per calendar day (cumulative across days)."""

    __tablename__ = "reel_daily_likes"
    __table_args__ = (UniqueConstraint("reel_id", "like_date", name="uq_reel_daily_like"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reel_id: Mapped[int] = mapped_column(Integer, ForeignKey("video_reels.id", ondelete="CASCADE"), nullable=False)
    like_date: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ReelDailyView(Base):
    """Tracks counted views per reel per calendar day (capped at 5 views/day)."""

    __tablename__ = "reel_daily_views"

    reel_id: Mapped[int] = mapped_column(Integer, ForeignKey("video_reels.id", ondelete="CASCADE"), primary_key=True)
    view_date: Mapped[str] = mapped_column(String(16), primary_key=True)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class AudioMarker(Base):
    """Timestamped marker and comment on a specific second of a voice note."""

    __tablename__ = "audio_markers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audio_id: Mapped[int] = mapped_column(Integer, ForeignKey("audio_attachments.id", ondelete="CASCADE"), nullable=False)
    position_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
