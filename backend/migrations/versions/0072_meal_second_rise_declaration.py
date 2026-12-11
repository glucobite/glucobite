"""0072 pizza efekt zadaný uživatelem (``meals.second_rise_*``) + zdroj v návrhu

CO TAHLE MIGRACE DĚLÁ
---------------------
A) ``meals`` dostávají RUČNÍ ZADÁNÍ druhého vzestupu (pizza efektu):
   ``second_rise_declared`` · ``second_rise_delay_min`` · ``second_rise_source``
   · ``second_rise_declared_at`` · ``second_rise_reviewed_delay_min``
   · ``second_rise_reviewed_at``.
B) ``bolus_suggestions`` dostávají ``delayed_absorption_source`` — čím byl
   pizza příznak v tom konkrétním návrhu podložený.

PROČ (A)
--------
Automatická detekce (``services/meal_protocol_service.detect_delayed_absorption``)
vyžaduje ≥3 VYHODNOCENÉ protokoly na jedno ``meal_id`` a pak ≥50 % s druhým
vzestupem nebo druhou dávkou. Uživatel může mít pizzu rozepsanou do pěti katalogových
položek podle pizzerie — a **má na to právo**, jiná velikost a jiné těsto je
jiné jídlo. Ani jedna položka na práh nedosáhne, takže appka mlčí, přestože
uživatel dávno ví, že „po hodině je nutné kompenzovat znovu". Slučovat položky
do kategorie majitel odmítl (a správně). Zbývá jediná čistá cesta: nechat ho to
prostě říct.

``second_rise_declared`` je ZÁMĚRNĚ tříhodnotové (``NULL`` / ``TRUE`` /
``FALSE``): ``NULL`` = nevyjádřil se, ``FALSE`` = vědomě říká „tohle jídlo
druhý vzestup nemá". To druhé je informace (a smí umlčet připomínku),
to první je nevědomost (a nesmí nic).

PROČ SLOUPEC SE ZDROJEM
-----------------------
Přesně stejný důvod jako u ``rescue_events.carbs_source`` (migrace 0071):
**hodnota bez kontextu lže**. „60 minut" znamená něco jiného, když to uživatel
napsal, a něco jiného, když to appka naměřila z CGM křivek. Slovník je proto
vědomě TENTÝŽ:

* ``declared`` — zadal uživatel
* ``detected`` — spočítala aplikace (do ``meals`` se zapíše, když uživatel
  naměřenou hodnotu při rozporu PŘIJME)

⛔ CO TAHLE MIGRACE NEDĚLÁ — A JE TO PODSTATNÉ
----------------------------------------------
Ručně zadaný pizza efekt **NEVSTUPUJE do výpočtu výše dávky**. Bolus
kalkulačka je klinické jádro projektu (pravidlo nesahat). Deklarace smí spustit
PŘIPOMÍNKU a určit JEJÍ ČAS; počet jednotek druhé dávky
(``bolus_suggestions.suggested_second_dose``) se dál plní **výhradně
z naměřených protokolů** — v deklaraci pro jednotky ani není kam je zapsat.
Rozbor: ``services/delayed_absorption.py``.

BACKFILL
--------
Žádný, a je to úmysl. Všechny nové sloupce jsou ``NULL`` = „uživatel se
nevyjádřil". Dopočítat deklaraci z dat by popřelo celý smysl sloupce (byla by
to detekce převlečená za uživatelův výrok).

``bolus_suggestions.delayed_absorption_source`` zůstává u historických řádků
``NULL``. Čte se jako ``detected`` — před touhle migrací žádný jiný zdroj
neexistoval — a report to tak i interpretuje.

POZNÁMKY K PROVOZU
------------------
* Jen ``ADD COLUMN`` s ``NULL`` výchozí hodnotou + dva ``CHECK``. Na PG 11+ to
  netvoří kopii tabulky; ``meals`` je navíc řádově stovky řádků.
* ``meals`` NEJSOU v change-feedu (``services/sync_service.py``) — mobil čte
  deklaraci přes REST (``/api/v1/meals/{id}/delayed-absorption``), takže
  kurzor sync se téhle migrace netýká.
* ⚠️ POŘADÍ NASAZENÍ: nejdřív ``alembic upgrade``, pak restart aplikace.

Revision ID: 0072
Revises: 0071
Create Date: 2026-08-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

MEALS = "meals"
SUGGESTIONS = "bolus_suggestions"

# Meze ručně zadaného zpoždění. Držet v souladu s
# `services/delayed_absorption.DECLARED_DELAY_{MIN,MAX}_MINUTES`
# (migrace zásadně neimportují moduly aplikace — ty se v čase mění).
DELAY_MIN_MINUTES = 20
DELAY_MAX_MINUTES = 300


def upgrade() -> None:
    # ── A) ruční zadání pizza efektu u jídla ─────────────────────────────────
    op.add_column(
        MEALS, sa.Column("second_rise_declared", sa.Boolean(), nullable=True)
    )
    op.add_column(
        MEALS, sa.Column("second_rise_delay_min", sa.Integer(), nullable=True)
    )
    op.add_column(
        MEALS, sa.Column("second_rise_source", sa.String(length=12), nullable=True)
    )
    op.add_column(
        MEALS,
        sa.Column("second_rise_declared_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        MEALS, sa.Column("second_rise_reviewed_delay_min", sa.Integer(), nullable=True)
    )
    op.add_column(
        MEALS,
        sa.Column("second_rise_reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_check_constraint(
        "ck_meals_second_rise_source",
        MEALS,
        "second_rise_source IS NULL OR second_rise_source IN ('declared', 'detected')",
    )
    op.create_check_constraint(
        "ck_meals_second_rise_delay_range",
        MEALS,
        f"second_rise_delay_min IS NULL OR (second_rise_delay_min >= {DELAY_MIN_MINUTES} "
        f"AND second_rise_delay_min <= {DELAY_MAX_MINUTES})",
    )

    # ── B) čím byl pizza příznak v návrhu podložený ──────────────────────────
    # NULL u historických řádků = 'detected' (jiný zdroj tehdy neexistoval).
    op.add_column(
        SUGGESTIONS,
        sa.Column("delayed_absorption_source", sa.String(length=12), nullable=True),
    )
    op.create_check_constraint(
        "ck_bolus_suggestions_delayed_absorption_source",
        SUGGESTIONS,
        "delayed_absorption_source IS NULL OR "
        "delayed_absorption_source IN ('declared', 'detected', 'both')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_bolus_suggestions_delayed_absorption_source", SUGGESTIONS, type_="check"
    )
    op.drop_column(SUGGESTIONS, "delayed_absorption_source")

    op.drop_constraint("ck_meals_second_rise_delay_range", MEALS, type_="check")
    op.drop_constraint("ck_meals_second_rise_source", MEALS, type_="check")
    op.drop_column(MEALS, "second_rise_reviewed_at")
    op.drop_column(MEALS, "second_rise_reviewed_delay_min")
    op.drop_column(MEALS, "second_rise_declared_at")
    op.drop_column(MEALS, "second_rise_source")
    op.drop_column(MEALS, "second_rise_delay_min")
    op.drop_column(MEALS, "second_rise_declared")
