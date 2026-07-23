"""Create the initial painting schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-23
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sketches",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("title_en", sa.String(length=200), nullable=False),
        sa.Column("title_he", sa.String(length=200), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("description_he", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "published",
                "archived",
                name="sketch_status",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sketches")),
        sa.UniqueConstraint("slug", name=op.f("uq_sketches_slug")),
    )
    op.create_index(
        op.f("ix_sketches_status"),
        "sketches",
        ["status"],
        unique=False,
    )

    op.create_table(
        "sketch_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sketch_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("asset_schema_version", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("normalized_path", sa.String(length=500), nullable=False),
        sa.Column("line_art_path", sa.String(length=500), nullable=False),
        sa.Column("region_map_path", sa.String(length=500), nullable=False),
        sa.Column(
            "processing_manifest_path",
            sa.String(length=500),
            nullable=False,
        ),
        sa.Column("processing_config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "asset_schema_version > 0",
            name=op.f("ck_sketch_versions_positive_asset_schema_version"),
        ),
        sa.CheckConstraint(
            "height > 0",
            name=op.f("ck_sketch_versions_positive_height"),
        ),
        sa.CheckConstraint(
            "version_number > 0",
            name=op.f("ck_sketch_versions_positive_version_number"),
        ),
        sa.CheckConstraint(
            "width > 0",
            name=op.f("ck_sketch_versions_positive_width"),
        ),
        sa.ForeignKeyConstraint(
            ["sketch_id"],
            ["sketches.id"],
            name=op.f("fk_sketch_versions_sketch_id_sketches"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sketch_versions")),
        sa.UniqueConstraint(
            "sketch_id",
            "version_number",
            name="uq_sketch_versions_sketch_version",
        ),
    )
    op.create_index(
        op.f("ix_sketch_versions_sketch_id"),
        "sketch_versions",
        ["sketch_id"],
        unique=False,
    )

    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_session_id", sa.String(length=64), nullable=False),
        sa.Column("sketch_version_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("document_schema_version", sa.Integer(), nullable=False),
        sa.Column("current_revision_number", sa.Integer(), nullable=False),
        sa.Column("thumbnail_path", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "current_revision_number >= 0",
            name=op.f("ck_projects_nonnegative_current_revision"),
        ),
        sa.CheckConstraint(
            "document_schema_version > 0",
            name=op.f("ck_projects_positive_document_schema_version"),
        ),
        sa.ForeignKeyConstraint(
            ["sketch_version_id"],
            ["sketch_versions.id"],
            name=op.f("fk_projects_sketch_version_id_sketch_versions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index(
        "ix_projects_owner_updated",
        "projects",
        ["owner_session_id", "updated_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_projects_sketch_version_id"),
        "projects",
        ["sketch_version_id"],
        unique=False,
    )

    op.create_table(
        "regions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sketch_version_id", sa.String(length=36), nullable=False),
        sa.Column("region_id", sa.Integer(), nullable=False),
        sa.Column("pixel_count", sa.Integer(), nullable=False),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("name_en", sa.String(length=200), nullable=True),
        sa.Column("name_he", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "height > 0",
            name=op.f("ck_regions_positive_height"),
        ),
        sa.CheckConstraint(
            "pixel_count > 0",
            name=op.f("ck_regions_positive_pixel_count"),
        ),
        sa.CheckConstraint(
            "region_id > 0",
            name=op.f("ck_regions_positive_region_id"),
        ),
        sa.CheckConstraint(
            "width > 0",
            name=op.f("ck_regions_positive_width"),
        ),
        sa.CheckConstraint("x >= 0", name=op.f("ck_regions_nonnegative_x")),
        sa.CheckConstraint("y >= 0", name=op.f("ck_regions_nonnegative_y")),
        sa.ForeignKeyConstraint(
            ["sketch_version_id"],
            ["sketch_versions.id"],
            name=op.f("fk_regions_sketch_version_id_sketch_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_regions")),
        sa.UniqueConstraint(
            "sketch_version_id",
            "region_id",
            name="uq_regions_sketch_version_region",
        ),
    )
    op.create_index(
        op.f("ix_regions_sketch_version_id"),
        "regions",
        ["sketch_version_id"],
        unique=False,
    )

    op.create_table(
        "project_revisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("document_schema_version", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "document_schema_version > 0",
            name=op.f(
                "ck_project_revisions_positive_document_schema_version"
            ),
        ),
        sa.CheckConstraint(
            "revision_number > 0",
            name=op.f("ck_project_revisions_positive_revision_number"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_revisions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_revisions")),
        sa.UniqueConstraint(
            "project_id",
            "revision_number",
            name="uq_project_revisions_project_revision",
        ),
    )
    op.create_index(
        op.f("ix_project_revisions_project_id"),
        "project_revisions",
        ["project_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_project_revisions_project_id"),
        table_name="project_revisions",
    )
    op.drop_table("project_revisions")
    op.drop_index(
        op.f("ix_regions_sketch_version_id"),
        table_name="regions",
    )
    op.drop_table("regions")
    op.drop_index(
        op.f("ix_projects_sketch_version_id"),
        table_name="projects",
    )
    op.drop_index("ix_projects_owner_updated", table_name="projects")
    op.drop_table("projects")
    op.drop_index(
        op.f("ix_sketch_versions_sketch_id"),
        table_name="sketch_versions",
    )
    op.drop_table("sketch_versions")
    op.drop_index(op.f("ix_sketches_status"), table_name="sketches")
    op.drop_table("sketches")
