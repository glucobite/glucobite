"""0090 — nová tabulka ``isf_korekce``: každá čistá korekce pro ISF JEN JEDNOU

⭐⭐ ČISTĚ PŘIDÁVAJÍCÍ (DK9): jedna NOVÁ tabulka + jeden index. Na žádnou
existující tabulku ⛔ nesahá, nic nemaže, nepřejmenovává, ⛔ nemá backfill.
Tabulku naplní první přepočet ISF (``recalc_monitor`` / ``POST
/statistics/recalculate-isf``) z dat za posledních 97 dní.

PROČ (C10 + K5-1, rozhodnutí majitele 25. 9. 2026)
-------------------------------------------------
Dnes se ISF ukládá jen jako DENNÍ snímek po blocích (``isf_estimates``, klíč
uživatel + den + blok) a kalkulačka bere ``AVG``/``COUNT`` přes VŠECHNY řádky.
Stejná korekce je v každém denním snímku znovu ⇒ jedna korekce přes 5 dní
= „5 vzorků" (C10). K5-1: *„každá korekce jen jednou"*, medián, blok ≥ 5 /
den ≥ 10 korekcí za 90 dní. ⇒ tabulka s klíčem **``insulin_dose_id``
(UNIQUE)**, ze které se medián a počty počítají (``isf_service.odhad_isf``).

POŘADÍ NASAZENÍ
---------------
⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0089): nový kód do tabulky při
přepočtu ISF zapisuje. Bez migrace by přepočet ISF spadl (``UndefinedTable``)
— ⚠️ to by NEshodilo návrh dávky (přepočet běží na pozadí a chyby loguje),
jen by se ISF nepřepočítal. Starý kód tabulku nezná ⇒ migrace je bezpečná
i samostatně.

IDEMPOTENCE / ROLLBACK
----------------------
``upgrade`` tabulku nevytváří, pokud existuje; ``downgrade`` ji nemaže, pokud
neexistuje. ``downgrade`` zahodí jen vypočtené korekce — jsou to ODVOZENÁ data
(kdykoli znovu spočitatelná z dávek, jídel a CGM), ⛔ žádná data pacienta.

Revision ID: 0090
Revises: 0089
"""
from alembic import op
import sqlalchemy as sa

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None


TABLE = "isf_korekce"
INDEX = "ix_isf_korekce_user_ts"


def _table_exists() -> bool:
    return sa.inspect(op.get_bind()).has_table(TABLE)


def upgrade() -> None:
    if _table_exists():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("insulin_dose_id", sa.Integer(),
                  sa.ForeignKey("insulin_doses.id", ondelete="CASCADE"),
                  nullable=False,
                  comment="C10: korekce = davka; UNIQUE => kazda korekce jen jednou."),
        sa.Column("dose_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("time_block", sa.String(20), nullable=False,
                  comment="NEW07: blok dne v MISTNIM case pacienta (user_profiles.timezone)."),
        sa.Column("isf_value", sa.Float(), nullable=False,
                  comment="K5-1: pokles po 3 h / inzulin, ktery za 3 h opravdu zapusobil."),
        sa.Column("cgm_drop", sa.Float(), nullable=False),
        sa.Column("insulin_acted", sa.Float(), nullable=False,
                  comment="U zapusobene v 3h okne z krivky IOB (vc. jineho rychleho inzulinu, bez prostriku)."),
        sa.Column("dose_amount", sa.Float(), nullable=False),
        sa.Column("baseline_cgm", sa.Float(), nullable=False),
        sa.Column("end_cgm", sa.Float(), nullable=False),
        sa.Column("cgm_coverage", sa.Float(), nullable=False,
                  comment="Podil CASU 3h okna pokryty CGM (0-1), K5-1 >= 0,8."),
        sa.Column("cgm_source", sa.String(50), nullable=True),
        sa.Column("calculated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("insulin_dose_id", name="uq_isf_korekce_dose"),
    )
    op.create_index(INDEX, TABLE, ["user_id", "dose_timestamp"])


def downgrade() -> None:
    if not _table_exists():
        return
    op.drop_index(INDEX, table_name=TABLE)
    op.drop_table(TABLE)


# EOF buffer for OneDrive integrity.
# ..............................................
