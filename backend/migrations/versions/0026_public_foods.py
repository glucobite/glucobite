"""M304: public_foods table — centralized food database cache (OFF + USDA + seed)

Revision ID: 0026
Revises: 0025
Create Date: 2026-04-15
"""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pg_trgm extension for trigram fuzzy search (if available)
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "public_foods",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        # Identification
        sa.Column("barcode", sa.String(20), nullable=True),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("name_cs", sa.String(500), nullable=True),
        sa.Column("brand", sa.String(300), nullable=True),
        # Nutrition per 100g
        sa.Column("carbs_per_100g", sa.Float(), nullable=True),
        sa.Column("fat_per_100g", sa.Float(), nullable=True),
        sa.Column("protein_per_100g", sa.Float(), nullable=True),
        sa.Column("energy_kcal_per_100g", sa.Float(), nullable=True),
        sa.Column("fiber_per_100g", sa.Float(), nullable=True),
        sa.Column("sugar_per_100g", sa.Float(), nullable=True),
        # Serving
        sa.Column("serving_size_g", sa.Float(), nullable=True),
        sa.Column("serving_description", sa.String(200), nullable=True),
        # Source & quality
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_id", sa.String(100), nullable=True),
        sa.Column("confidence", sa.String(1), nullable=False, server_default="C"),
        # Category
        sa.Column("category", sa.String(200), nullable=True),
        # Metadata
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # Indexes
    op.create_index("ix_public_foods_barcode", "public_foods", ["barcode"],
                     postgresql_where=sa.text("barcode IS NOT NULL"))
    op.create_index("ix_public_foods_source", "public_foods", ["source"])

    # Trigram indexes for fuzzy search (uses pg_trgm extension)
    op.execute("CREATE INDEX IF NOT EXISTS ix_public_foods_name_trgm "
               "ON public_foods USING gin(name gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_public_foods_name_cs_trgm "
               "ON public_foods USING gin(name_cs gin_trgm_ops) "
               "WHERE name_cs IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_public_foods_name_cs_trgm")
    op.execute("DROP INDEX IF EXISTS ix_public_foods_name_trgm")
    op.drop_index("ix_public_foods_source", table_name="public_foods")
    op.drop_index("ix_public_foods_barcode", table_name="public_foods")
    op.drop_table("public_foods")
