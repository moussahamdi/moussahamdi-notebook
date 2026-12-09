"""Specialized v1.3 ORM models (currencies, meters, products, comparisons, environment, bio, engineering)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from notebook_app.models.base import Base, utc_now


class CurrencyRate(Base):
    __tablename__ = "currency_rates"

    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    rate_to_usd: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class BioTemplate(Base):
    __tablename__ = "bio_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(64), default="research")
    fields_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class MeterProfile(Base):
    __tablename__ = "meter_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    meter_type: Mapped[str] = mapped_column(String(48), default="electricity")
    meter_number: Mapped[str] = mapped_column(String(120), default="")
    unit: Mapped[str] = mapped_column(String(32), default="kWh")
    unit_price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(12), default="EGP")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class MeterReading(Base):
    __tablename__ = "meter_readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(Integer, ForeignKey("meter_profiles.id", ondelete="CASCADE"), nullable=False)
    reading_date: Mapped[str] = mapped_column(String(32), default="")
    value: Mapped[float] = mapped_column(Float, default=0.0)
    note: Mapped[str] = mapped_column(String(250), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ProductProfile(Base):
    __tablename__ = "product_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(120), default="")
    brand: Mapped[str] = mapped_column(String(120), default="")
    currency: Mapped[str] = mapped_column(String(12), default="EGP")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ProductPrice(Base):
    __tablename__ = "product_prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("product_profiles.id", ondelete="CASCADE"), nullable=False)
    store_name: Mapped[str] = mapped_column(String(160), default="")
    price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(12), default="EGP")
    price_date: Mapped[str] = mapped_column(String(32), default="")
    note: Mapped[str] = mapped_column(String(250), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ProductSpec(Base):
    __tablename__ = "product_specs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("product_profiles.id", ondelete="CASCADE"), nullable=False)
    spec_name: Mapped[str] = mapped_column(String(160), nullable=False)
    spec_value: Mapped[str] = mapped_column(String(300), default="")
    unit: Mapped[str] = mapped_column(String(32), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ComparisonProfile(Base):
    __tablename__ = "comparison_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    display_currency: Mapped[str] = mapped_column(String(12), default="USD")
    summary_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ComparisonItem(Base):
    __tablename__ = "comparison_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comparison_id: Mapped[int] = mapped_column(Integer, ForeignKey("comparison_profiles.id", ondelete="CASCADE"), nullable=False)
    product_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(12), default="USD")
    rating: Mapped[float] = mapped_column(Float, default=0.0)
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ComparisonRow(Base):
    __tablename__ = "comparison_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comparison_id: Mapped[int] = mapped_column(Integer, ForeignKey("comparison_profiles.id", ondelete="CASCADE"), nullable=False)
    criterion: Mapped[str] = mapped_column(String(160), nullable=False)
    values_json: Mapped[str] = mapped_column(Text, default="[]")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class EnvironmentProfile(Base):
    __tablename__ = "environment_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    env_kind: Mapped[str] = mapped_column(String(24), default="combined")
    measured_at: Mapped[str] = mapped_column(String(32), default="")
    station_or_lab: Mapped[str] = mapped_column(String(200), default="")
    location_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    weather_json: Mapped[str] = mapped_column(Text, default="{}")
    water_json: Mapped[str] = mapped_column(Text, default="{}")
    soil_json: Mapped[str] = mapped_column(Text, default="{}")
    custom_metrics_json: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class BioProfile(Base):
    __tablename__ = "bio_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    experiment_code: Mapped[str] = mapped_column(String(120), default="")
    replicate: Mapped[str] = mapped_column(String(64), default="")
    species: Mapped[str] = mapped_column(String(160), default="")
    stage: Mapped[str] = mapped_column(String(120), default="")
    measured_at: Mapped[str] = mapped_column(String(32), default="")
    template_name: Mapped[str] = mapped_column(String(160), default="")
    location_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    env_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    procedure_note_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("notes.id", ondelete="SET NULL"), nullable=True)
    measurements_json: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class EngineeringProfile(Base):
    __tablename__ = "engineering_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(Integer, ForeignKey("notes.id", ondelete="CASCADE"), unique=True, nullable=False)
    scale_unit: Mapped[str] = mapped_column(String(16), default="m")
    pixels_per_unit: Mapped[float] = mapped_column(Float, default=40.0)
    depth_or_height: Mapped[float] = mapped_column(Float, default=0.0)
    shape_3d: Mapped[str] = mapped_column(String(24), default="prism")
    sketch_json: Mapped[str] = mapped_column(Text, default="{}")
    perimeter: Mapped[float] = mapped_column(Float, default=0.0)
    area: Mapped[float] = mapped_column(Float, default=0.0)
    volume: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
