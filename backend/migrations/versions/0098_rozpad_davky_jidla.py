"""B3 + B30.1 fáze 1 (medicínský audit 2026-10, M-003, M-004, M-015):
rozpad dávky k jídlu a B+ NANEČISTO; sloupce B14.2 / B14.8.

Revision ID: 0098
Revises: 0097

PROČ
----
„Z historie" bere průměr CELÝCH prvních dávek — ty už obsahovaly tehdejší
korekci (dvojí korekce, M-003) a byly snížené o tehdejší aktivní inzulin
(dvojí odečet, M-004). B3 u každého protokolu uloží ROZPAD první dávky
(jídlo / korekce / IOB / trend) a u návrhu nový základ nanečisto
(``midi_avg_new``). B30.1 fáze 1 u návrhu uloží dávku podle pravidla B+
(``davka_bplus``) a použité složky aktivního inzulinu. ⛔ Výpočet dávky se
NEMĚNÍ — vše se jen počítá a ukládá vedle (runbook B3, B30.1; O15).

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupce (runbook kap. 0 bod 9: aditivní, nullable, bez
defaultu, bez backfillu — rozpad historie doplní skript
``scripts/prestavba_rozpadu_historie.py`` až ho pustí majitel):

``bolus_suggestions``
  * ``isf_used FLOAT``, ``target_used FLOAT`` — s čím návrh počítal (B3)
  * ``midi_avg_new FLOAT`` — nový základ nanečisto (B3)
  * ``kdy_pichnout_kod VARCHAR(16)``, ``kdy_pichnout_min INT``,
    ``kontext_aktivity JSONB`` — B14.2 / B14.8 (plní až B14)
  * ``davka_bplus FLOAT``, ``iob_jidlo_pouzity FLOAT``,
    ``iob_korekce_pouzity FLOAT`` — B30.1 fáze 1

``meal_protocols``
  * ``meal_part_u``, ``correction_part_u``, ``iob_part_u``, ``trend_part_u``,
    ``split_isf``, ``split_target`` FLOAT; ``split_source VARCHAR(16)`` (B3)
    ⚠️ runbook psal VARCHAR(12) — ``dopocet_bez_cgm`` má 15 znaků ⇒ 16.
  * ``prvni_davka_offset_min INT``, ``kontext_aktivity JSONB`` — B14.2 / B14.8

⛔ Sloupce B22 / B23 / B25 / B26.5 sem nepatří (NOC-OTAZKY B2).
⚠️ ČÍSLO: 0095 = T2-B, 0096 = B2.1, 0097 = B8 ⇒ B3 = **0098** (NOC-OTAZKY B1);
B7 dostane další volné (0099+).

Idempotentní oběma směry (sloupec se přidá / odebere jen když (ne)existuje).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None

_SLOUPCE = (
    # (tabulka, sloupec, typ, komentář)
    ("bolus_suggestions", "isf_used", sa.Float(), "B3: ISF pouzity v navrhu"),
    ("bolus_suggestions", "target_used", sa.Float(), "B3: korekcni cil pouzity v navrhu"),
    ("bolus_suggestions", "midi_avg_new", sa.Float(),
     "B3 NANECISTO: novy zaklad Z historie (median casti jidlo); do davky nevstupuje"),
    ("bolus_suggestions", "kdy_pichnout_kod", sa.String(16), "B14.2: kod rady kdy pichnout"),
    ("bolus_suggestions", "kdy_pichnout_min", sa.Integer(), "B14.2: minut pred jidlem"),
    ("bolus_suggestions", "kontext_aktivity", JSONB(), "B14.8: kontext pohybu 2 h pred navrhem"),
    ("bolus_suggestions", "davka_bplus", sa.Float(),
     "B30.1 f1 NANECISTO: davka podle B+; do davky nevstupuje"),
    ("bolus_suggestions", "iob_jidlo_pouzity", sa.Float(), "B30.1 f1: IOB z davek k jidlu"),
    ("bolus_suggestions", "iob_korekce_pouzity", sa.Float(), "B30.1 f1: IOB ostatni (korekce)"),
    ("meal_protocols", "meal_part_u", sa.Float(), "B3: cast jidlo prvni davky (skutecna porce)"),
    ("meal_protocols", "correction_part_u", sa.Float(), "B3: cast korekce"),
    ("meal_protocols", "iob_part_u", sa.Float(), "B3: o kolik byla davka snizena kvuli IOB (kladne)"),
    ("meal_protocols", "trend_part_u", sa.Float(), "B3: cast trend"),
    ("meal_protocols", "split_source", sa.String(16),
     "B3: navrh / dopocet / dopocet_bez_cgm / dopocet_bez_isf"),
    ("meal_protocols", "split_isf", sa.Float(), "B3: ISF pouzity v rozpadu"),
    ("meal_protocols", "split_target", sa.Float(), "B3: korekcni cil pouzity v rozpadu"),
    ("meal_protocols", "prvni_davka_offset_min", sa.Integer(),
     "B14.2: odstup prvni davky od jidla (min, zaporne = pred)"),
    ("meal_protocols", "kontext_aktivity", JSONB(), "B14.8: kontext pohybu -1 h .. +4 h"),
)


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    for tabulka, sloupec, typ, komentar in _SLOUPCE:
        if not _column_exists(tabulka, sloupec):
            op.add_column(
                tabulka,
                sa.Column(sloupec, typ, nullable=True, comment=komentar),
            )


def downgrade() -> None:
    for tabulka, sloupec, _typ, _komentar in reversed(_SLOUPCE):
        if _column_exists(tabulka, sloupec):
            op.drop_column(tabulka, sloupec)


# EOF buffer for OneDrive integrity.
# ..............................................
