"""0058 model_a_shadow_predictions.is_rapid_change (rapid-breakdown FÁZE 2)

Kanonický rapid flag tagovaný v ``run_shadow_cycle`` při vzniku predikce:
``|OLS slope za 30 min CGM| ≥ 0.10 mmol/L/min`` (services.cgm_backtest.linear_slope +
RAPID_RATE_MMOL_PER_MIN — TÝŽ helper jako Model B contract / A-v2 ablace). NULL =
netagováno (staré řádky před migrací / slope neurčitelný). Čte dashboard
rapid-breakdown agregát (dohled).

Revision ID: 0058
Revises: 0057
"""
from alembic import op
import sqlalchemy as sa

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_a_shadow_predictions",
        sa.Column("is_rapid_change", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("model_a_shadow_predictions", "is_rapid_change")
