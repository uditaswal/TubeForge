"""Creator presets, the frozen preset snapshot of each clip job, and per-clip posting-copy overrides.

Kept apart from ``db/models.py`` so the presets feature stays self-contained; importing this module registers the tables.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from tubeforge.db.models import Base


class ClipPresetRecord(Base):
    __tablename__ = "clip_presets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    defaults_json: Mapped[str] = mapped_column(Text, nullable=False)
    copy_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ClipJobPresetRecord(Base):
    """What a clip job was started with. Written in the same transaction as the job; never updated afterwards."""
    __tablename__ = "clip_job_presets"
    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    preset_id: Mapped[str | None] = mapped_column(String(32), index=True)
    preset_version: Mapped[int | None] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ClipPostCopyRecord(Base):
    """Operator-edited posting copy for one published clip job. Fields left null fall back to the preset template."""
    __tablename__ = "clip_post_copy"
    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    copy_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
