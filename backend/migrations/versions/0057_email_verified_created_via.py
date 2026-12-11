"""users.email_verified + created_via (K0 severka — příprava registrace)

Additivní: 2 sloupce na `users`. `email_verified` NOT NULL DEFAULT false, ale
BACKFILL na true pro VŠECHNY existující řádky (majitel/admin/stávající se nesmí
stát „neověřenými"). `created_via` nullable (seed|self_signup|admin) pro beta
analytiku; existující řádky označíme 'seed'. Nic nerozbít — registrace je za
flagem `enable_registration=false` a tyhle sloupce zatím nikdo nečte v klinické cestě.

Revision ID: 0057
Revises: 0056
Create Date: 2026-07-22
"""
from alembic import op
import sqlalchemy as sa

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # email_verified: přidat se server_default false, backfill existující na true,
    # sloupec zůstává NOT NULL (existující řádky už mají hodnotu z backfillu).
    op.add_column(
        "users",
        sa.Column(
            "email_verified", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.execute("UPDATE users SET email_verified = true")

    op.add_column(
        "users",
        sa.Column("created_via", sa.String(length=20), nullable=True),
    )
    # Stávající účty (admin/majitel) informativně označit jako 'seed'.
    op.execute("UPDATE users SET created_via = 'seed' WHERE created_via IS NULL")


def downgrade() -> None:
    op.drop_column("users", "created_via")
    op.drop_column("users", "email_verified")
