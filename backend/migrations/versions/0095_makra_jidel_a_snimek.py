"""T2-B (T1-09, O4a A, O4b A, T1-34): makroživiny v katalogu jídel + snímek
výživy u zapsaného jídla + původ položky katalogu.

Revision ID: 0095
Revises: 0094

PROČ
----
Tester chce u jídel kromě sacharidů i kcal, bílkoviny, tuky a vlákninu
(majitel: volitelně, O4a A). Při zápisu jídla se má uložit SNÍMEK výživy
(O4b A), aby pozdější oprava položky v katalogu nepřepsala minulé dny.
Import katalogu z JSON (T1-34) potřebuje značku původu „z importu".

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ sloupce (DK9), všechny nullable, bez defaultu, bez backfillu.
⛔ NULL = „nevím" — nikdy 0 (0 g je platná ZNÁMÁ hodnota, např. káva bez cukru).

``meals`` (hodnoty na VÝCHOZÍ porci, stejně jako ``carbs_grams``):
  kcal, protein_g, fat_g, fiber_g, portion_grams (kolik gramů váží výchozí
  porce u ks/porce; u jednotky g je to prostě velikost porce), source
  ('manual' | 'import' | 'barcode' | 'food_db'; NULL = neznámý / staré APK).

``meal_events`` (SNÍMEK pro SNĚDENOU porci, už přepočtený):
  nutrition_carbs_g, nutrition_kcal, nutrition_protein_g, nutrition_fat_g,
  nutrition_fiber_g, nutrition_snapshot_at, nutrition_source
  ('catalog' = spočítal server z katalogu v čase zápisu, 'client' = poslal
  telefon). Staré záznamy zůstanou NULL = výživa neznámá (⛔ žádný zpětný
  dopočet — historie se nevymýšlí).

⛔ Do výpočtu dávky nic z toho NEVSTUPUJE (bolus router čte z ``meals`` jen
``default_portion_*`` a ``carbs_grams``).

Idempotentní oběma směry (sloupec / CHECK se přidá či odebere jen když
(ne)existuje). Downgrade data v nových sloupcích zahodí — nic jiného.

⚠️ ČÍSLO: runbook medicínského auditu si v PLAN-VLN rezervoval 0095/0096.
Vlna T2 jde podle rozhodnutí majitele (O17 „T1 + T2 hned") PŘED runbookem
a koordinátor T2 přidělil 0095 ⇒ rezervace runbooku se posouvá na další
volná čísla (0096+). Zapsáno v docs/tester1/zaznamy/T2-B.md (PŘEDAT).
"""
from alembic import op
import sqlalchemy as sa

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None

#: (tabulka, sloupec, typ, komentář)
COLUMNS = (
    ("meals", "kcal", sa.Float(),
     "T2-B: kcal na vychozi porci; NULL = nevim."),
    ("meals", "protein_g", sa.Float(),
     "T2-B: bilkoviny g na vychozi porci; NULL = nevim."),
    ("meals", "fat_g", sa.Float(),
     "T2-B: tuky g na vychozi porci; NULL = nevim."),
    ("meals", "fiber_g", sa.Float(),
     "T2-B: vlaknina g na vychozi porci; NULL = nevim."),
    ("meals", "portion_grams", sa.Float(),
     "T2-B: hmotnost vychozi porce v g (u ks/porce); NULL = nevim."),
    ("meals", "source", sa.String(20),
     "T2-B: puvod polozky (manual/import/barcode/food_db); NULL = nevim."),
    ("meal_events", "nutrition_carbs_g", sa.Float(),
     "T2-B O4b: snimek sacharidu za snedenou porci; NULL = nevim."),
    ("meal_events", "nutrition_kcal", sa.Float(),
     "T2-B O4b: snimek kcal za snedenou porci; NULL = nevim."),
    ("meal_events", "nutrition_protein_g", sa.Float(),
     "T2-B O4b: snimek bilkovin za snedenou porci; NULL = nevim."),
    ("meal_events", "nutrition_fat_g", sa.Float(),
     "T2-B O4b: snimek tuku za snedenou porci; NULL = nevim."),
    ("meal_events", "nutrition_fiber_g", sa.Float(),
     "T2-B O4b: snimek vlakniny za snedenou porci; NULL = nevim."),
    ("meal_events", "nutrition_snapshot_at", sa.DateTime(timezone=True),
     "T2-B O4b: kdy snimek vznikl; NULL = bez snimku."),
    ("meal_events", "nutrition_source", sa.String(12),
     "T2-B O4b: 'catalog' (server z katalogu) / 'client' (telefon); NULL = bez snimku."),
)

#: (tabulka, název, podmínka) — jen meze NOVÝCH sloupců (staré řádky = NULL ⇒ projdou).
CHECKS = (
    ("meals", "ck_meals_kcal_nonneg", "kcal IS NULL OR kcal >= 0"),
    ("meals", "ck_meals_protein_nonneg", "protein_g IS NULL OR protein_g >= 0"),
    ("meals", "ck_meals_fat_nonneg", "fat_g IS NULL OR fat_g >= 0"),
    ("meals", "ck_meals_fiber_nonneg", "fiber_g IS NULL OR fiber_g >= 0"),
    ("meals", "ck_meals_portion_grams_pos", "portion_grams IS NULL OR portion_grams > 0"),
    ("meal_events", "ck_events_nutrition_nonneg",
     "(nutrition_carbs_g IS NULL OR nutrition_carbs_g >= 0) AND "
     "(nutrition_kcal IS NULL OR nutrition_kcal >= 0) AND "
     "(nutrition_protein_g IS NULL OR nutrition_protein_g >= 0) AND "
     "(nutrition_fat_g IS NULL OR nutrition_fat_g >= 0) AND "
     "(nutrition_fiber_g IS NULL OR nutrition_fiber_g >= 0)"),
)


def _insp():
    return sa.inspect(op.get_bind())


def _column_exists(table: str, column: str) -> bool:
    insp = _insp()
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def _check_exists(table: str, name: str) -> bool:
    insp = _insp()
    if not insp.has_table(table):
        return False
    return any(c.get("name") == name for c in insp.get_check_constraints(table))


def upgrade() -> None:
    for table, column, type_, comment in COLUMNS:
        if not _column_exists(table, column):
            op.add_column(
                table,
                sa.Column(column, type_, nullable=True, comment=comment),
            )
    for table, name, condition in CHECKS:
        if not _check_exists(table, name):
            op.create_check_constraint(name, table, condition)


def downgrade() -> None:
    for table, name, _condition in reversed(CHECKS):
        if _check_exists(table, name):
            op.drop_constraint(name, table, type_="check")
    for table, column, _type, _comment in reversed(COLUMNS):
        if _column_exists(table, column):
            op.drop_column(table, column)


# EOF buffer for OneDrive integrity.
# ..............................................
