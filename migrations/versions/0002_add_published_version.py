"""Add the explicitly approved sketch version.

Revision ID: 0002_published_version
Revises: 0001_initial
Create Date: 2026-07-23
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_published_version"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sketches") as batch_op:
        batch_op.add_column(
            sa.Column(
                "published_version_id",
                sa.String(length=36),
                nullable=True,
            )
        )
        batch_op.create_foreign_key(
            "fk_sketches_published_version_id_sketch_versions",
            "sketch_versions",
            ["published_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_sketches_published_version_id",
            ["published_version_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("sketches") as batch_op:
        batch_op.drop_index("ix_sketches_published_version_id")
        batch_op.drop_constraint(
            "fk_sketches_published_version_id_sketch_versions",
            type_="foreignkey",
        )
        batch_op.drop_column("published_version_id")
