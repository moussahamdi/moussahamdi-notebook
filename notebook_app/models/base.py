"""SQLAlchemy DeclarativeBase and UTC timestamp helper."""

from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy.orm import DeclarativeBase


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base ORM class for all database tables."""
