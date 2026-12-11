"""0071 léčba hypoglykémie v GRAMECH + katalog „čím léčím" + dojezd change-seq

CO TAHLE MIGRACE DĚLÁ (tři nezávislé věci, jedna transakce)
-----------------------------------------------------------
A) ``rescue_events`` dostávají GRAMOVOU doménu:
   ``carbs_grams``, ``carbs_source``, ``carb_type``, ``rescue_item_key``.
B) Vzniká ``user_rescue_items`` = katalog „Čím léčím hypoglykémii"
   (název · gramů na kus · typ sacharidu · výchozí).
C) ``rescue_events`` se doplňují do SEKVENČNÍHO kurzoru v2 change-feedu —
   0070 je vynechala, protože model byl vyhrazený paralelní práci.

PROČ GRAMY (A)
--------------
Rescue bylo poslední místo v appce, které gramy neumělo (``meals.carbs_grams``
je tu od migrace 0021, ``meal_carbs_snapshot`` od 0056). Z pseudojednotky
„2 kostky" se nedá spočítat kompenzace hypoglykémie, protože mapovací tabulka
jednotka→gramy nikde neexistovala — žila jako konstanta ``5.0`` uvnitř
reportu. A hlavně: pseudojednotka zahazuje **rychlost nástupu**. Kostka cukru
je sacharóza (tělo ji musí rozštěpit), hroznový cukr je glukóza (vstřebá se
přímo); v hypoglykémii je to podstatný rozdíl. Proto se ukládá i typ cukru.

Rozbor domény, konstanty a jejich zdůvodnění: ``services/rescue_carbs.py``.

BACKFILL HISTORIE — CO SE (NE)PŘEPISUJE
---------------------------------------
``unit_type`` ani ``amount`` se **NEMĚNÍ**. Historickým řádkům se jen dopočte:

* ``carbs_grams``  = ``amount * 5.0``   (jen pro ``kostky`` / ``lzicky``)
* ``carbs_source`` = ``'estimated'``    ← klíčové: je to ODHAD, ne měřená hodnota
* ``carb_type``    = ``sucrose`` (kostky) / ``mixed`` (lžičky medu-džemu)

⚠️ Faktor **5,0 g/jednotku** je VĚDOMĚ tentýž, jakým report počítal od
AUDIT-FIX 2026-07 (``export_report.RESCUE_GRAMS_PER_UNIT``, odvozeno z ADA
15-15: „15 g ≈ 3 kostky cukru ≈ 1 lžíce medu"). Jakékoliv jiné číslo by zpětně
změnilo souhrny ve všech dřív vydaných reportech — historie se má zpřístupnit,
ne přepsat. Reálná kostka bývá 3–6 g podle výrobce, a přesně proto je výsledek
označený ``estimated`` a nová evidence se pořizuje z gramáže opsané z obalu.

Řádky s ``amount IS NULL`` nebo neznámou jednotkou zůstávají bez gramáže
(``NULL``) — prázdno je lepší než vymyšlené číslo.

BACKFILL NEDĚLÁ nic s ``carb_type``, kde ``unit_type IS NULL`` (uživatel
zaznamenal „léčil jsem, doplním později") — to je legitimní stav.

DOJEZD CHANGE-SEQ (C)
---------------------
Přesně stejné kroky jako 0070 pro šest ostatních tabulek: nullable sloupce →
backfill dle ``(updated_at, id)`` → DEFAULT → NOT NULL → trigger → index.
Backfill MUSÍ proběhnout před triggerem, jinak by trigger hodnoty přepsal
a celá historie by dostala jedno ID transakce (= libovolné pořadí).

Kurzor je pro klienta neprůhledný. Server umí přečíst starou (časovou)
i novou (sekvenční) pozici a při prvním pullu ji jednorázově přepočte
(``services/sync_service.py::pull_change_feed``) — mobil se měnit nemusí.

POZNÁMKY K PROVOZU
------------------
* Vyžaduje PostgreSQL 13+ (``pg_current_xact_id``); produkce i CI běží 15.
* Drží ACCESS EXCLUSIVE zámek na ``rescue_events``. Je to nejmenší
  synchronizovaná tabulka v systému (jednotky tisíc řádků) → zlomek sekundy.
* SQL sekvence/triggeru je ZÁMĚRNĚ duplicitní s ``models/change_seq.py``
  (testovací schéma se staví z ORM metadat, ne z migrací). Měníš jedno →
  změň obojí.
* ⚠️ POŘADÍ NASAZENÍ: nejdřív ``alembic upgrade``, pak restart aplikace.
* Katalog ``user_rescue_items`` se ZÁMĚRNĚ NESEEDUJE. Předvyplněné návrhy
  vydává API jako „suggestions" (``services/rescue_carbs.DEFAULT_RESCUE_ITEMS``)
  a řádek vznikne až tím, že si uživatel položku fakt uloží. Seed by vyrobil
  řádky každému účtu — včetně gramáží, které nikdo neověřil.

Revision ID: 0071
Revises: 0070
Create Date: 2026-08-05
"""
from alembic import op
import sqlalchemy as sa

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

TABLE = "rescue_events"
SEQUENCE_NAME = "sync_change_seq"
FUNCTION_NAME = "sync_change_stamp"
TRIGGER_NAME = f"trg_{TABLE}_change_stamp"
CHANGE_SEQ_INDEX = f"ix_{TABLE}_user_change_seq"

# Konverzní faktor pro dopočet historie — viz docstring. Držet v souladu
# s ``services/rescue_carbs.LEGACY_GRAMS_PER_UNIT`` (migrace zásadně
# neimportují moduly aplikace, ty se v čase mění).
LEGACY_GRAMS_PER_UNIT = 5.0


def upgrade() -> None:
    # ── A) gramová doména ────────────────────────────────────────────────────
    op.add_column(TABLE, sa.Column("carbs_grams", sa.Numeric(5, 1), nullable=True))
    op.add_column(TABLE, sa.Column("carbs_source", sa.String(length=12), nullable=True))
    op.add_column(TABLE, sa.Column("carb_type", sa.String(length=12), nullable=True))
    op.add_column(
        TABLE, sa.Column("rescue_item_key", sa.String(length=64), nullable=True)
    )

    # Backfill historie. `amount` i `unit_type` zůstávají BEZE ZMĚNY.
    # Podmínka `carbs_grams IS NULL` dělá migraci idempotentní vůči opakování.
    op.execute(
        f"""
        UPDATE {TABLE}
           SET carbs_grams = ROUND(amount * {LEGACY_GRAMS_PER_UNIT}, 1),
               carbs_source = 'estimated',
               carb_type = CASE unit_type
                               WHEN 'kostky' THEN 'sucrose'
                               WHEN 'lzicky' THEN 'mixed'
                           END
         WHERE carbs_grams IS NULL
           AND amount IS NOT NULL
           AND unit_type IN ('kostky', 'lzicky')
        """
    )

    # ── B) katalog „čím léčím hypoglykémii" ──────────────────────────────────
    op.create_table(
        "user_rescue_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Stabilní identita pro idempotentní upsert (vzor `pen_id`).
        sa.Column("item_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False, server_default=""),
        sa.Column(
            "unit_label", sa.String(length=20), nullable=False, server_default="ks"
        ),
        # NULL = uživatel musí gramáž doplnit. Není to opomenutí — u položek bez
        # doložitelné hodnoty se číslo NESMÍ vymyslet (léčba hypoglykémie).
        sa.Column("grams_per_unit", sa.Float(), nullable=True),
        sa.Column(
            "carb_type", sa.String(length=12), nullable=False, server_default="other"
        ),
        # Potvrdil uživatel gramáž z obalu? False → záznam dostane
        # carbs_source='catalog' (= odhad), ne 'declared'.
        sa.Column(
            "grams_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column(
            "is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_unique_constraint(
        "uq_user_rescue_items_user_key", "user_rescue_items", ["user_id", "item_key"]
    )
    op.create_index("ix_user_rescue_items_user_id", "user_rescue_items", ["user_id"])

    # ── C) dojezd sekvenčního kurzoru (kroky 1:1 s migrací 0070) ─────────────
    op.execute(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE_NAME}")

    # 1) Sloupce zatím NULLABLE a BEZ defaultu = okamžitá operace bez přepisu
    #    tabulky (volatilní default při ADD COLUMN by ji přepsal).
    op.add_column(TABLE, sa.Column("change_txid", sa.BigInteger(), nullable=True))
    op.add_column(TABLE, sa.Column("change_seq", sa.BigInteger(), nullable=True))

    # 2) Backfill PŘED triggerem. Pořadí = přesně to, ve kterém řádky servíroval
    #    starý časový feed → jednorázový přepočet v1 kurzoru sedne na řádek.
    op.execute(
        f"""
        UPDATE {TABLE} AS t
           SET change_txid = 0,
               change_seq = s.rn
          FROM (
                SELECT id, row_number() OVER (ORDER BY updated_at, id) AS rn
                  FROM {TABLE}
               ) AS s
         WHERE t.id = s.id
           AND t.change_seq IS NULL
        """
    )

    # 3) DEFAULT = pojistka pro řádek, který by vznikl mimo trigger (+ shoda
    #    s ORM `server_default` kvůli Alembic autogenerate).
    op.execute(
        f"ALTER TABLE {TABLE} ALTER COLUMN change_txid "
        f"SET DEFAULT pg_current_xact_id()::text::bigint"
    )
    op.execute(
        f"ALTER TABLE {TABLE} ALTER COLUMN change_seq "
        f"SET DEFAULT nextval('{SEQUENCE_NAME}')"
    )

    # 4) NOT NULL — NULL by z keyset dotazu tiše vypadl (= ztracený řádek).
    op.execute(f"ALTER TABLE {TABLE} ALTER COLUMN change_txid SET NOT NULL")
    op.execute(f"ALTER TABLE {TABLE} ALTER COLUMN change_seq SET NOT NULL")

    # 5) Trigger. Funkce už existuje z 0070; CREATE OR REPLACE je idempotentní
    #    a drží obě migrace ve shodě, kdyby se 0071 pouštěla na čisté DB.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {FUNCTION_NAME}() RETURNS trigger AS $$
        BEGIN
            NEW.change_txid := pg_current_xact_id()::text::bigint;
            NEW.change_seq := nextval('{SEQUENCE_NAME}');
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(f"DROP TRIGGER IF EXISTS {TRIGGER_NAME} ON {TABLE}")
    op.execute(
        f"CREATE TRIGGER {TRIGGER_NAME} "
        f"BEFORE INSERT OR UPDATE ON {TABLE} "
        f"FOR EACH ROW EXECUTE FUNCTION {FUNCTION_NAME}()"
    )

    # 6) Index pro keyset paginaci feedu.
    op.create_index(
        CHANGE_SEQ_INDEX, TABLE, ["user_id", "change_txid", "change_seq"]
    )


def downgrade() -> None:
    # C) change-seq zpět (sekvenci ani funkci NEMAŽEME — patří migraci 0070
    #    a používá ji šest dalších tabulek).
    op.drop_index(CHANGE_SEQ_INDEX, table_name=TABLE)
    op.execute(f"DROP TRIGGER IF EXISTS {TRIGGER_NAME} ON {TABLE}")
    op.drop_column(TABLE, "change_seq")
    op.drop_column(TABLE, "change_txid")

    # B) katalog
    op.drop_index("ix_user_rescue_items_user_id", table_name="user_rescue_items")
    op.drop_constraint(
        "uq_user_rescue_items_user_key", "user_rescue_items", type_="unique"
    )
    op.drop_table("user_rescue_items")

    # A) gramová doména. Ztráta dat je vědomá a přijatelná: gramy historických
    #    řádků byly jen dopočet z `amount`/`unit_type`, které downgrade nemaže,
    #    takže se dají kdykoliv dopočítat znovu.
    op.drop_column(TABLE, "rescue_item_key")
    op.drop_column(TABLE, "carb_type")
    op.drop_column(TABLE, "carbs_source")
    op.drop_column(TABLE, "carbs_grams")
