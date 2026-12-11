"""lab_results + medical_documents — karta pacienta (Fáze B foundation).

Strukturované lab hodnoty (plaintext sloupce — dotazovatelné pro pozdější
korelace GMI vs. měřený HbA1c apod.; chráněné disk-šifrováním) + archiv
nahraných dokumentů od doktora (metadata v DB, samotný soubor = ŠIFROVANÝ blob
na disku přes storage_service). Multi-user: user_id FK CASCADE + index.
``medical_documents.linked_lab_id`` → lab_results (SET NULL).

Revision ID: 0050
Revises: 0049
Create Date: 2026-07-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- lab_results ------------------------------------------------------
    op.create_table(
        "lab_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("test_code", sa.String(length=50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=30), nullable=False),
        sa.Column("ref_low", sa.Float(), nullable=True),
        sa.Column("ref_high", sa.Float(), nullable=True),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "source", sa.String(length=20), nullable=False,
            server_default="manual",
        ),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index("ix_lab_results_user_id", "lab_results", ["user_id"])
    op.create_index(
        "ix_lab_results_user_code_taken",
        "lab_results", ["user_id", "test_code", "taken_at"],
    )

    # --- medical_documents ------------------------------------------------
    op.create_table(
        "medical_documents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "kind", sa.String(length=20), nullable=False,
            server_default="other",
        ),
        sa.Column("file_ref", sa.String(length=255), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("taken_at", sa.Date(), nullable=True),
        sa.Column(
            "linked_lab_id", sa.Integer(),
            sa.ForeignKey("lab_results.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "uploaded_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index(
        "ix_medical_documents_user_id", "medical_documents", ["user_id"]
    )
    op.create_index(
        "ix_medical_documents_linked_lab_id",
        "medical_documents", ["linked_lab_id"],
    )


def downgrade() -> None:
    # medical_documents první (FK → lab_results).
    op.drop_index(
        "ix_medical_documents_linked_lab_id", table_name="medical_documents"
    )
    op.drop_index("ix_medical_documents_user_id", table_name="medical_documents")
    op.drop_table("medical_documents")

    op.drop_index("ix_lab_results_user_code_taken", table_name="lab_results")
    op.drop_index("ix_lab_results_user_id", table_name="lab_results")
    op.drop_table("lab_results")
