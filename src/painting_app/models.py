"""Durable domain models for sketches and editable painting projects."""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from painting_app.extensions import db

ASSET_SCHEMA_VERSION = 1
PROJECT_DOCUMENT_SCHEMA_VERSION = 1


def _uuid_string() -> str:
    return str(uuid.uuid4())


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SketchStatus(enum.StrEnum):
    """Publication state for a sketch."""

    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class Sketch(db.Model):
    """A catalog entry whose image assets may have multiple versions."""

    __tablename__ = "sketches"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=_uuid_string,
    )
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    title_en: Mapped[str] = mapped_column(String(200), nullable=False)
    title_he: Mapped[str | None] = mapped_column(String(200))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_he: Mapped[str | None] = mapped_column(Text)
    status: Mapped[SketchStatus] = mapped_column(
        Enum(
            SketchStatus,
            native_enum=False,
            values_callable=lambda choices: [choice.value for choice in choices],
            create_constraint=True,
            name="sketch_status",
        ),
        default=SketchStatus.DRAFT,
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
        nullable=False,
    )
    published_version_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "sketch_versions.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_sketches_published_version_id_sketch_versions",
        ),
        index=True,
    )

    versions: Mapped[list[SketchVersion]] = relationship(
        back_populates="sketch",
        cascade="all, delete-orphan",
        foreign_keys="SketchVersion.sketch_id",
        order_by="SketchVersion.version_number",
    )
    published_version: Mapped[SketchVersion | None] = relationship(
        foreign_keys=[published_version_id],
        post_update=True,
    )


class SketchVersion(db.Model):
    """One immutable processing result for a sketch source image."""

    __tablename__ = "sketch_versions"
    __table_args__ = (
        UniqueConstraint(
            "sketch_id",
            "version_number",
            name="uq_sketch_versions_sketch_version",
        ),
        CheckConstraint(
            "version_number > 0",
            name="positive_version_number",
        ),
        CheckConstraint("width > 0", name="positive_width"),
        CheckConstraint("height > 0", name="positive_height"),
        CheckConstraint(
            "asset_schema_version > 0",
            name="positive_asset_schema_version",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=_uuid_string,
    )
    sketch_id: Mapped[str] = mapped_column(
        ForeignKey("sketches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    asset_schema_version: Mapped[int] = mapped_column(
        Integer,
        default=ASSET_SCHEMA_VERSION,
        nullable=False,
    )
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    normalized_path: Mapped[str] = mapped_column(String(500), nullable=False)
    line_art_path: Mapped[str] = mapped_column(String(500), nullable=False)
    region_map_path: Mapped[str] = mapped_column(String(500), nullable=False)
    processing_manifest_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    processing_config: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        nullable=False,
    )

    sketch: Mapped[Sketch] = relationship(
        back_populates="versions",
        foreign_keys=[sketch_id],
    )
    regions: Mapped[list[Region]] = relationship(
        back_populates="sketch_version",
        cascade="all, delete-orphan",
        order_by="Region.region_id",
    )
    projects: Mapped[list[Project]] = relationship(
        back_populates="sketch_version",
    )


class Region(db.Model):
    """One stable paintable region within a processed sketch version."""

    __tablename__ = "regions"
    __table_args__ = (
        UniqueConstraint(
            "sketch_version_id",
            "region_id",
            name="uq_regions_sketch_version_region",
        ),
        CheckConstraint("region_id > 0", name="positive_region_id"),
        CheckConstraint("pixel_count > 0", name="positive_pixel_count"),
        CheckConstraint("width > 0", name="positive_width"),
        CheckConstraint("height > 0", name="positive_height"),
        CheckConstraint("x >= 0", name="nonnegative_x"),
        CheckConstraint("y >= 0", name="nonnegative_y"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=_uuid_string,
    )
    sketch_version_id: Mapped[str] = mapped_column(
        ForeignKey("sketch_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    region_id: Mapped[int] = mapped_column(Integer, nullable=False)
    pixel_count: Mapped[int] = mapped_column(Integer, nullable=False)
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    name_he: Mapped[str | None] = mapped_column(String(200))

    sketch_version: Mapped[SketchVersion] = relationship(
        back_populates="regions"
    )


class Project(db.Model):
    """An editable painting owned by one opaque browser session."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "document_schema_version > 0",
            name="positive_document_schema_version",
        ),
        CheckConstraint(
            "current_revision_number >= 0",
            name="nonnegative_current_revision",
        ),
        Index("ix_projects_owner_updated", "owner_session_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=_uuid_string,
    )
    owner_session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sketch_version_id: Mapped[str] = mapped_column(
        ForeignKey("sketch_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str | None] = mapped_column(String(200))
    document_schema_version: Mapped[int] = mapped_column(
        Integer,
        default=PROJECT_DOCUMENT_SCHEMA_VERSION,
        nullable=False,
    )
    current_revision_number: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    thumbnail_path: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
        nullable=False,
    )

    sketch_version: Mapped[SketchVersion] = relationship(
        back_populates="projects"
    )
    revisions: Mapped[list[ProjectRevision]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectRevision.revision_number",
    )


class ProjectRevision(db.Model):
    """An immutable versioned painting document."""

    __tablename__ = "project_revisions"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "revision_number",
            name="uq_project_revisions_project_revision",
        ),
        CheckConstraint(
            "revision_number > 0",
            name="positive_revision_number",
        ),
        CheckConstraint(
            "document_schema_version > 0",
            name="positive_document_schema_version",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=_uuid_string,
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    document_schema_version: Mapped[int] = mapped_column(
        Integer,
        default=PROJECT_DOCUMENT_SCHEMA_VERSION,
        nullable=False,
    )
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        nullable=False,
    )

    project: Mapped[Project] = relationship(back_populates="revisions")
