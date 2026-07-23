"""Create plan-version and food-catalog tables.

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plan_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source_filename", sa.String(), nullable=False),
        sa.Column("source_pdf_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_pdf_path", sa.String(), nullable=False),
        sa.Column("source_size_bytes", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "version_number > 0",
            name="ck_plan_versions_version_positive",
        ),
        sa.CheckConstraint(
            "source_size_bytes > 0",
            name="ck_plan_versions_size_positive",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'superseded')",
            name="ck_plan_versions_status",
        ),
        sa.CheckConstraint(
            "(status = 'draft' AND activated_at IS NULL) OR "
            "(status IN ('active', 'superseded') AND activated_at IS NOT NULL)",
            name="ck_plan_versions_lifecycle",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_pdf_path"),
        sa.UniqueConstraint("source_pdf_sha256"),
        sa.UniqueConstraint("version_number"),
    )
    op.create_index(
        "uq_plan_versions_one_active",
        "plan_versions",
        ["status"],
        unique=True,
        sqlite_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "food_items",
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("normalized_name", sa.String(), nullable=False),
        sa.Column("preparation", sa.String(), nullable=False),
        sa.Column("normalized_preparation", sa.String(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_reference", sa.String(), nullable=False),
        sa.Column("calories_per_100g", sa.String(), nullable=False),
        sa.Column("protein_per_100g", sa.String(), nullable=False),
        sa.Column("carbohydrates_per_100g", sa.String(), nullable=False),
        sa.Column("fat_per_100g", sa.String(), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(
        "ix_food_items_normalized_name",
        "food_items",
        ["normalized_name"],
        unique=False,
    )
    op.create_index(
        "ix_food_items_normalized_preparation",
        "food_items",
        ["normalized_preparation"],
        unique=False,
    )

    op.create_table(
        "saved_substitutions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plan_version_id", sa.Integer(), nullable=False),
        sa.Column("meal_name", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["plan_version_id"],
            ["plan_versions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_saved_substitutions_plan_created",
        "saved_substitutions",
        ["plan_version_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_saved_substitutions_plan_created",
        table_name="saved_substitutions",
    )
    op.drop_table("saved_substitutions")
    op.drop_index("ix_food_items_normalized_preparation", table_name="food_items")
    op.drop_index("ix_food_items_normalized_name", table_name="food_items")
    op.drop_table("food_items")
    op.drop_index("uq_plan_versions_one_active", table_name="plan_versions")
    op.drop_table("plan_versions")
