"""B30.2 fáze 1 (medicínský audit 2026-10, O6 kola 32–33): odhad doby náběhu
rychlého inzulinu z vlastních čistých korekcí uživatele — NANEČISTO.

Revision ID: 0102
Revises: 0101

PROČ
----
Majitel (kolo 32): „Výchozí ať je konzervativní … a když bude dost dat na
vyhodnocení, ať se mu to přepočítá a nastaví podle jeho těla." Fáze 1 jen
SPOČÍTÁ odhad (ruční skript ``scripts/prepocet_nabehu_inzulinu.py``) a appka
ho ukáže s 🔬 v „Aktivní inzulin (pokročilé)". ⛔ Nic se nemění ve výpočtu
dávky ani IOB (``user_iob_settings`` beze změny); nabídka s potvrzením je až
fáze 2.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ (runbook kap. 0 bod 9): novou tabulku ``iob_nabeh_odhady``
(každý běh skriptu s ``--apply`` = nové řádky; nejnovější řádek subtypu =
platný odhad). Žádná data se nemažou ani nepřepisují.

⚠️ ČÍSLO: 0101 B7 ⇒ B30.2 f1 = **0102**.

Idempotentní (tabulka jen když chybí).
"""
from alembic import op
import sqlalchemy as sa

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("iob_nabeh_odhady"):
        return
    op.create_table(
        "iob_nabeh_odhady",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("insulin_subtype", sa.String(50), nullable=False),
        sa.Column("stav", sa.String(20), nullable=False),
        sa.Column("duvod", sa.String(50), nullable=True),
        sa.Column("dia_min", sa.Integer(), nullable=False),
        sa.Column("peak_aktualni_min", sa.Integer(), nullable=False),
        sa.Column("zdroj_nastaveni", sa.String(20), nullable=True),
        sa.Column("n_korekci", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("n_dni", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("nabeh_fit_min", sa.Integer(), nullable=True),
        sa.Column("interval_od_min", sa.Integer(), nullable=True),
        sa.Column("interval_do_min", sa.Integer(), nullable=True),
        sa.Column("navrh_min", sa.Integer(), nullable=True),
        sa.Column("na_hrane_mrizky", sa.Boolean(), nullable=True),
        sa.Column("sse", sa.Float(), nullable=True),
        sa.Column("bootstrap_platnych", sa.Integer(), nullable=True),
        sa.Column("krivka", sa.JSON(), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("verze_vypoctu", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_iob_nabeh_odhady_user_subtype",
        "iob_nabeh_odhady",
        ["user_id", "insulin_subtype", "created_at"],
    )


def downgrade() -> None:
    if _has_table("iob_nabeh_odhady"):
        op.drop_index("ix_iob_nabeh_odhady_user_subtype", table_name="iob_nabeh_odhady")
        op.drop_table("iob_nabeh_odhady")


# EOF buffer for OneDrive integrity.
# ..............................................
