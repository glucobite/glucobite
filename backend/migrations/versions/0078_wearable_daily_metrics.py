"""0078 — denní domov pro metriky, které widget v2 posílá, ale nikdo nečetl

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jen nullable sloupce** do existující ``garmin_daily_data`` a **jeden
index** nad ``garmin_ciq_samples``. Nezakládá tabulku, nemění typ, nepřepisuje
data, nemá backfill. Na tabulce s daty je to metadatová operace (PostgreSQL
``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT`` netvoří novou verzi řádků),
takže neblokuje zápis déle než na zámek katalogu.

PROČ
----
Widget v2 (nasazen 2026-08-27) posílá do ``garmin_ciq_samples`` devět metrik.
Čtyři z nich (``heart_rate``, ``body_battery``, ``stress``, ``steps``) se
zrcadlí do ``garmin_realtime_readings`` a odtud je denní rollup dostane do
``garmin_daily_data``; pátou (``resting_heart_rate``) si rollup bere přímo
z ``garmin_ciq_samples`` od W24.

⛔ **Zbytek se sbíral nadarmo.** ``respiration``, ``spo2``, ``calories``,
``floors`` (a v ``BATCH_METRICS`` i ``active_minutes`` s ``distance``) se
zapisovaly do ``garmin_ciq_samples``, ale ``garmin_daily_data`` pro ně
NEMĚLA SLOUPEC — takže se nedostaly do reportu, do dashboardu ani do modelu.
Data byla v DB a nikdo je nikdy neviděl; nic to nehlásilo.

PROČ ROZŠÍŘENÍ ``garmin_daily_data`` A NE NOVÁ TABULKA
------------------------------------------------------
Zvažovaly se tři varianty:

1. **Nová „široká" tabulka ``wearable_daily``** — znamenala by DRUHOU denní
   pravdu vedle ``garmin_daily_data``. Přesně tenhle vzor (dvě definice téhož
   čísla) je v projektu zdokumentovaná chyba **AUD8-004** (TIR počítaný dvakrát
   jinak). Zamítnuto.
2. **Dlouhá tabulka ``wearable_daily(user, date, metric, value, source)``** —
   dlouhodobě čistší tvar (nová metrika = nový řádek, ne migrace) a je to
   správná cílová podoba, AŽ bude denních zdrojů víc než tři. Dnes by ale
   znamenala přepsat KAŽDÉHO čtenáře denních dat (report, alerty, dashboard,
   Model B) v jedné vlně. Odloženo do backlogu jako `WEAR-LONG`.
3. **Rozšířit ``garmin_daily_data``** ← ZVOLENO. Je to tabulka, kterou už
   všichni čtenáři znají a kterou plní rollup. Přidání sloupce je aditivní,
   reverzibilní a nic nerozbíjí. Sloučení napříč zdroji (Garmin vs. Oura vs.
   Health Connect) je práce ``services/wearable_source_priority.py``, ne
   tabulky — tabulka drží data JEDNOHO zdroje, resolver rozhoduje, kdo vyhraje.

⚠️ AGREGACE JE ROZHODNUTÍ, NE DETAIL
------------------------------------
Názvy sloupců schválně říkají, JAK vznikly (``avg_``/``min_``/``_count``).
Důvod je čerstvý: do W24 se ``resting_heart_rate`` plnil jako ``MIN(heart_rate)``
a s hustšími daty widgetu v2 systematicky klesal — v reportu pro lékařku tím
vznikl sestupný trend, který na pacientovi neexistoval (nález B2). Sloupec, ze
kterého není poznat agregace, tenhle druh lži umožňuje. Zdůvodnění každé
agregace je u příslušného sloupce níž a v ``services/garmin_service.py``.

⚠️ POZITIVNÍ DETEKCE
--------------------
``active_minutes`` a ``distance_meters`` jsou v ``BATCH_METRICS`` serveru, ale
**widget je dnes neposílá** (``GlucoBiteCursors.METRICS`` je nemá). Sloupce se
zakládají schválně — až se widget rozšíří, data mají kam dojít bez další
migrace. Do té doby zůstanou NULL, což je poctivý stav; ⛔ NIKDY je nedopočítávat
z něčeho jiného (viz nález B2).

POŘADÍ NASAZENÍ
---------------
Migrace může jít PŘED i PO kódu:
  * migrace bez kódu = prázdné sloupce, nikdo je nečte,
  * kód bez migrace = rollup by spadl na neznámém sloupci, proto **migrovat
    dřív** (nebo současně, jde o jeden deploy).

Revision ID: 0078
Revises: 0077
"""
from alembic import op
import sqlalchemy as sa

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


#: (sloupec, typ, komentář PROČ zrovna tahle agregace)
#: ⛔ Komentář se propisuje do PostgreSQL ``COMMENT ON COLUMN`` — aby ho viděl
#: i ten, kdo se dívá jen do DB a ne do repa.
_NEW_COLUMNS = [
    (
        "avg_respiration_rate", sa.Float(),
        "PRUMER dechu/min za prazsky den. Respirace je INTENZIVNI velicina "
        "(rychlost, ne pocet) -> prumer ma vyznam. NE soucet, NE maximum "
        "(mluveni a pohyb zvedaji dech -> maximum je artefakt chovani).",
    ),
    (
        "min_respiration_rate", sa.Float(),
        "MINIMUM dechu/min za den ~ klidova dechova frekvence (spanek). "
        "Klinicky uzitecnejsi nez prumer: vzestup klidove respirace proti "
        "vlastni baseline je casny znak infekce (sick-day -> inzulinova "
        "rezistence). Minimum je tu OPRAVNENE, protoze klid = fyziologicke "
        "minimum teto veliciny; u tepu tatáž uvaha NEPLATI (viz nalez B2).",
    ),
    (
        "min_spo2", sa.Float(),
        "NEJNIZSI namerena saturace za den. Pro screening spankove apnoe je "
        "rozhodujici pokles, ne prumer. NE maximum (strop 100 % = bezcenne).",
    ),
    (
        "spo2_measurements", sa.Integer(),
        "POCET vzorku SpO2 za den. ⚠️ BEZ NEJ JE PRUMER NECITELNY: Venu Sq 2 "
        "meri SpO2 jen obcas (hlavne ve spanku), takze 'prumer 94 %' ze 3 "
        "vzorku a ze 300 vzorku jsou dve uplne jina tvrzeni. Ctenar musi "
        "videt n, jinak nema jak poznat, ze se diva na sum.",
    ),
    (
        "floors_climbed", sa.Integer(),
        "MAXIMUM za prazsky den. Patra jsou KUMULATIVNI denni citac, ktery "
        "se o pulnoci resetuje -> maximum = posledni (nejvyssi) stav dne. "
        "⛔ NE prumer: ten by dal zhruba polovinu skutecnosti.",
    ),
    (
        "active_minutes", sa.Integer(),
        "MAXIMUM za prazsky den (kumulativni citac, viz floors_climbed). "
        "⚠️ Widget tuto metriku dnes NEPOSILA -> sloupec zustava NULL. "
        "Pripraveno, nedopocitavat.",
    ),
    (
        "distance_meters", sa.Integer(),
        "MAXIMUM za prazsky den (kumulativni citac). ⚠️ Widget tuto metriku "
        "dnes NEPOSILA -> sloupec zustava NULL. Pripraveno, nedopocitavat.",
    ),
]


def upgrade() -> None:
    for name, type_, comment in _NEW_COLUMNS:
        # nullable=True + BEZ server_default => v PG je to jen zapis do
        # katalogu, zadny rewrite tabulky. Bezpecne i na tabulce s daty.
        op.add_column(
            "garmin_daily_data",
            sa.Column(name, type_, nullable=True, comment=comment),
        )

    # ``calories`` uz sloupec MA (migrace 0006), jen ho nikdy nic neplnilo
    # z CIQ. Doplnujeme aspon popis agregace, at je z DB videt, co v nem je.
    op.execute(
        "COMMENT ON COLUMN garmin_daily_data.calories IS "
        "'MAXIMUM za prazsky den — kumulativni denni citac (celkove kalorie "
        "vcetne bazalu), resetuje se o pulnoci. NE prumer.'"
    )

    # ⭐ Inkrementalni rollup: ``aggregate_realtime_to_daily`` se nove pta
    # i ``garmin_ciq_samples``, ktere DNY se od watermarku zmenily. Bez tohohle
    # indexu by to byl sken cele historie vzorku uzivatele (radove miliony
    # radku/rok). Zrcadli ``ix_garmin_rt_user_created`` z migrace 0063.
    op.create_index(
        "ix_garmin_ciq_samples_user_created",
        "garmin_ciq_samples",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_garmin_ciq_samples_user_created", table_name="garmin_ciq_samples"
    )
    # ⚠️ Downgrade ZAHAZUJE data v techto sloupcich — jsou ale cista derivace
    # ``garmin_ciq_samples`` (retence 365 dni), takze se po opetovnem upgrade
    # daji obnovit reagregaci: POST /api/v1/garmin/aggregate-daily?full=true.
    for name, _type, _comment in reversed(_NEW_COLUMNS):
        op.drop_column("garmin_daily_data", name)
