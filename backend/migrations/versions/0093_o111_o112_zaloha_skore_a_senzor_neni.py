"""0093 — záloha starého „skóre spánku" Oury (O111 C) + čas prvního „senzor není" u Libre (O112 B)

⭐⭐ ČISTĚ PŘIDÁVAJÍCÍ (DK9): dva NOVÉ NULLABLE sloupce. Na žádná existující
data ⛔ nesahá, nic nemaže, nepřejmenovává, ⛔ nemá backfill — všechny
stávající řádky mají v nových sloupcích NULL.

PROČ — O111 C (V4-H INT02-H, rozhodnutí majitele 26. 9. 2026)
-------------------------------------------------------------
Do 26. 9. se z Oury ukládala do ``oura_daily_sleep.score`` připravenost
(readiness) místo skóre spánku. Modelová situace: 20. 9. spánek **58**,
připravenost **83** ⇒ v historii i reportu „spánek 83". Majitel zvolil **C**:
staré dny přepsat správným skóre z ``/daily_sleep``, ale ⭐ NEJDŘÍV zálohovat
staré číslo ⇒ sloupec ``score_legacy_readiness``. Přepis sám dělá jednorázový
skript ``scripts/oprava_oura_skore_spanku.py`` (nanečisto → ``--zaloha`` →
``--ostre``), ⛔ ne tahle migrace.

  Proč SLOUPEC a ne tabulka záloh:
    * záloha je 1:1 k řádku noci ⇒ žije a umírá s ním (výmaz účtu /
      ``ON DELETE CASCADE`` na ``users`` ji uklidí bez další práce; žádná
      nová tabulka, kterou by musel znát výmaz / export osobních údajů);
    * návrat je jeden ``UPDATE … SET score = score_legacy_readiness``;
    * NULL = řádek skript ještě nezpracoval ⇒ skript je idempotentní
      a sync (``_is_legacy_readiness_score``) pozná zpracovaný řádek.

PROČ — O112 B (V4-H GAP04-b, rozhodnutí majitele 26. 9. 2026)
------------------------------------------------------------
Libre „senzor není" dřív označilo ``sensor_inactive`` celou historii, kterou
Abbott v ``/graph`` pošle (až 12 h zpět) ⇒ reálná měření zmizela ze statistik.
Nově se značí jen měření OD okamžiku, kdy server „není" poprvé uviděl ⇒
sloupec ``libre_connections.sensor_absent_since`` (poller ho zapíše při prvním
„není" a smaže, když se senzor vrátí). ⭐ Hypo se neoznačí nikdy (fail-open
v ``cgm_ingest_guard`` beze změny) ⇒ alarmová cesta nedotčena.

POŘADÍ NASAZENÍ
---------------
⭐ **Migrovat PŘED nasazením kódu** (jako 0079–0092): nový kód oba sloupce
čte i zapisuje (poller Libre každých 60 s ⇒ bez migrace ``UndefinedColumn``
v CGM cestě serveru!). Starý kód sloupce nezná a nevadí mu ⇒ migrace je
bezpečná i samostatně. Kontejner ji pouští sám při startu.

IDEMPOTENCE / ROLLBACK
----------------------
``upgrade`` nic nepřidá, co už existuje; ``downgrade`` nic nemaže, co
neexistuje. ⚠️ ``downgrade`` zahodí ZÁLOHU starých čísel O111 — před ním
buď vrátit skóre (``UPDATE oura_daily_sleep SET score = score_legacy_readiness
WHERE score_legacy_readiness IS NOT NULL``), nebo mít JSON zálohu skriptu
(``data/zalohy-skriptu/zaloha_oprava_oura_skore_spanku_*.json``).
``sensor_absent_since`` je jen technický čas (po rollbacku se vrací původní
plošné značení).

Revision ID: 0093
Revises: 0092
"""
from alembic import op
import sqlalchemy as sa

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None


#: (tabulka, sloupec, typ, komentář)
COLUMNS = (
    (
        "oura_daily_sleep",
        "score_legacy_readiness",
        sa.Integer(),
        "O111: puvodni cislo ve score (= pripravenost) pred opravou; NULL = nezpracovano.",
    ),
    (
        "libre_connections",
        "sensor_absent_since",
        sa.DateTime(timezone=True),
        "O112: kdy server poprve videl 'senzor neni'; NULL = senzor je / nevime.",
    ),
)


def _column_exists(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    for table, column, type_, comment in COLUMNS:
        if not _column_exists(table, column):
            op.add_column(
                table,
                sa.Column(column, type_, nullable=True, comment=comment),
            )


def downgrade() -> None:
    for table, column, _type, _comment in reversed(COLUMNS):
        if _column_exists(table, column):
            op.drop_column(table, column)


# EOF buffer for OneDrive integrity.
# ..............................................
