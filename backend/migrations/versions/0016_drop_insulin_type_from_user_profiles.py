"""Drop insulin_type from user_profiles — IOB detekuje typ primo z insulin_doses.insulin_name

Revision ID: 0016
Revises: 0015
Create Date: 2026-04-09

M217: insulin_type byl v profilu redundantni — IOB service cte typ inzulinu
primo z insulin_doses.insulin_name (NovoRapid, Fiasp, ...). Udrzovat dvoji
zdroj pravdy zpusobovalo nekonzistence. Sloupec je nullable, takze downgrade
ho muze bezpecne obnovit jako nullable bez ztrary dat.
"""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column('user_profiles', 'insulin_type')


def downgrade():
    op.add_column(
        'user_profiles',
        sa.Column('insulin_type', sa.String(length=50), nullable=True),
    )
