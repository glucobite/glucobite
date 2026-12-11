"""0069 glucose_readings.quality_flag — příznak kvality CGM hodnoty

PROČ
----
Libre měl od 7/2026 SENSOR-ACTIVE GUARD (bez nalepeného senzoru se neingestovalo),
**Dexcom neměl nic** — a Dexcom je dnes primární zdroj CGM. Fantomové hodnoty ze
senzoru mimo tělo (zamrzlá poslední hodnota, warm-up, senzor po expiraci) se tím
dostávaly do statistik, do reportu pro lékařku i do datasetu pro model.

Sjednocující vrstva ``services/cgm_ingest_guard.py`` (registr CGM zdrojů, vzor
mobilního ``cgm_source_liveness.dart``) hodnoty **označuje, nezahazuje**:

  * projekt má pravidlo „ukládáme VŠE" — zahozená hodnota je nenávratně pryč,
  * model se potřebuje učit i na špinavých úsecích (a vědět, že jsou špinavé),
  * statistiky si označené vyloučí zpětně a bez ztráty dat.

Sloupec drží krátký řetězec: ``sensor_inactive`` | ``sensor_expired`` |
``warmup`` | ``frozen`` | ``trend_unreliable``. NULL = čistá hodnota.

⛔ Hypoglykemické hodnoty (<= 4,0 mmol/L) se ZÁMĚRNĚ neoznačují NIKDY — alarmy
mají přednost před čistotou dat.

ADITIVNÍ migrace: jeden NULLABLE sloupec do jediné tabulky, žádný index, žádný
backfill, žádná změna existujících sloupců ani constraintů. Historické řádky
zůstanou NULL (= projdou všude jako dosud). **Nulový dopad na alarmy / IOB /
bolus** — ty příznak vědomě nečtou. Downgrade = drop sloupce.

⚠️ POŘADÍ NASAZENÍ: migrace MUSÍ proběhnout PŘED startem nového kódu. ORM model
sloupec od teď selectuje; kdyby v DB nebyl, padaly by dotazy na glukózu.
(Standardní pořadí v ``docs/DEPLOY-*``: alembic upgrade → restart aplikace.)

Revision ID: 0069
Revises: 0068
Create Date: 2026-08-05
"""
from alembic import op
import sqlalchemy as sa

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "glucose_readings",
        sa.Column("quality_flag", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("glucose_readings", "quality_flag")
