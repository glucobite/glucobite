"""0059 training_suppressions + dataset_artifacts (K7 — GDPR výmaz z modelů)

Dvě aditivní tabulky pro odvolání ``model_training`` souhlasu:
  * ``training_suppressions`` — tombstone/suppression list (pseudonym subjektu,
    ``superseded`` flag). ``build_deid_dataset`` je konzultuje jako 2. bránu →
    odvolaný subjekt zůstane venku i po obnově ``user_consents`` ze zálohy.
  * ``dataset_artifacts`` — registr persistovaných de-id kopií (cesta + pseudonymy
    v souboru) pro cílený SLA výmaz při odvolání souhlasu.

Čistě aditivní — žádná změna existujících tabulek / klinických funkcí. Oba
registry jsou de-identifikované (jen pseudonymy, žádné user_id / PII).

Revision ID: 0059
Revises: 0058
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "training_suppressions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column(
            "reason", sa.String(length=50),
            server_default="consent_revoked", nullable=False,
        ),
        sa.Column(
            "superseded", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    # Jeden tombstone per subjekt (upsert v suppress_subject).
    op.create_index(
        "ix_training_suppressions_subject",
        "training_suppressions",
        ["subject_id"],
        unique=True,
    )

    op.create_table(
        "dataset_artifacts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("artifact_id", sa.String(length=64), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column(
            "subject_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Purge job čte jen živé artefakty → parciální index.
    op.create_index(
        "ix_dataset_artifacts_live",
        "dataset_artifacts",
        ["id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_dataset_artifacts_live", table_name="dataset_artifacts")
    op.drop_table("dataset_artifacts")
    op.drop_index(
        "ix_training_suppressions_subject", table_name="training_suppressions"
    )
    op.drop_table("training_suppressions")
