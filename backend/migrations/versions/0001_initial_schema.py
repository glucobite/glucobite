"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-03-23

Creates tables: users, refresh_tokens, meal_categories, meals, meal_aliases,
meal_events, audit_logs.

All datetime columns use TIMESTAMPTZ (timezone=True).
Backward-compatible: this is the first migration, no downgrade risk.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ users
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_username", "users", ["username"])

    # --------------------------------------------------------- refresh_tokens
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(512), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_revoked", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_token", "refresh_tokens", ["token"])

    # ------------------------------------------------------ meal_categories
    op.create_table(
        "meal_categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_normalized", sa.String(100), nullable=False),
        sa.Column("color", sa.String(7), nullable=True),
        sa.Column("icon", sa.String(50), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name_normalized", name="uq_categories_user_name"),
    )
    op.create_index("ix_meal_categories_user_id", "meal_categories", ["user_id"])

    # ----------------------------------------------------------------- meals
    op.create_table(
        "meals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("category_snapshot", sa.String(100), nullable=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("name_normalized", sa.String(255), nullable=False),
        sa.Column(
            "default_portion_unit", sa.String(50), nullable=False, server_default="porce"
        ),
        sa.Column(
            "default_portion_value", sa.Float(), nullable=False, server_default="1.0"
        ),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("is_favorite", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("char_length(name) >= 2", name="ck_meals_name_min"),
        sa.CheckConstraint("char_length(name) <= 255", name="ck_meals_name_max"),
        sa.CheckConstraint("key ~ '^[a-z0-9_]+$'", name="ck_meals_key_format"),
        sa.CheckConstraint(
            "default_portion_value >= 0.01 AND default_portion_value <= 2000",
            name="ck_meals_portion_range",
        ),
        sa.ForeignKeyConstraint(["category_id"], ["meal_categories.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key", name="uq_meals_user_key"),
    )
    op.create_index("ix_meals_user_id", "meals", ["user_id"])
    op.create_index("ix_meals_name_normalized", "meals", ["name_normalized"])
    op.create_index("ix_meals_category_id", "meals", ["category_id"])

    # ------------------------------------------------------------- meal_aliases
    op.create_table(
        "meal_aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("meal_id", sa.Integer(), nullable=False),
        sa.Column("alias", sa.String(255), nullable=False),
        sa.Column("alias_normalized", sa.String(255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["meal_id"], ["meals.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_meal_aliases_meal_id", "meal_aliases", ["meal_id"])
    op.create_index("ix_meal_aliases_normalized", "meal_aliases", ["alias_normalized"])

    # ------------------------------------------------------------- meal_events
    op.create_table(
        "meal_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("meal_id", sa.Integer(), nullable=True),
        sa.Column("meal_name_snapshot", sa.String(255), nullable=False),
        sa.Column("category_snapshot", sa.String(100), nullable=True),
        sa.Column("idempotency_key", sa.String(36), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("portion_value", sa.Float(), nullable=False),
        sa.Column("portion_unit", sa.String(50), nullable=False),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("photo_path", sa.String(500), nullable=True),  # Phase 2 STUB
        sa.Column("source", sa.String(50), nullable=False, server_default="web"),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # AI columns — STUB ONLY, no runtime logic until Phase 3
        sa.Column("estimated_carbs", sa.Float(), nullable=True),
        sa.Column("ai_confidence", sa.Float(), nullable=True),
        sa.Column("photo_analysis_status", sa.String(50), nullable=True),
        sa.Column("pre_meal_glucose", sa.Float(), nullable=True),
        sa.Column("post_meal_peak_glucose", sa.Float(), nullable=True),
        sa.Column("glycemic_response_score", sa.Float(), nullable=True),
        sa.Column("linked_insulin_event_ids", sa.JSON(), nullable=True),
        sa.CheckConstraint(
            "portion_value >= 0.01 AND portion_value <= 2000", name="ck_events_portion_range"
        ),
        sa.CheckConstraint("char_length(note) <= 1000", name="ck_events_note_max"),
        sa.ForeignKeyConstraint(["meal_id"], ["meals.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_meal_events_idempotency"),
    )
    op.create_index("ix_meal_events_user_id", "meal_events", ["user_id"])
    op.create_index("ix_meal_events_timestamp", "meal_events", ["timestamp"])
    op.create_index("ix_meal_events_user_timestamp", "meal_events", ["user_id", "timestamp"])
    op.create_index("ix_meal_events_deleted_at", "meal_events", ["deleted_at"])
    op.create_index("ix_meal_events_meal_id", "meal_events", ["meal_id"])

    # ------------------------------------------------------------ audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("old_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    # Drop in reverse FK order
    op.drop_table("audit_logs")
    op.drop_table("meal_events")
    op.drop_table("meal_aliases")
    op.drop_table("meals")
    op.drop_table("meal_categories")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
