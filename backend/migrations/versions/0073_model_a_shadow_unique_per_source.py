"""0073 shadow unikát per CGM zdroj — ``(user_id, decision_at, sensor_source)``

CO TAHLE MIGRACE DĚLÁ
---------------------
A) ``model_a_shadow_predictions.sensor_source`` NULL → ``'unknown'`` (backfill),
   pak ``NOT NULL`` + ``server_default 'unknown'``.
B) Nový unikát ``uq_model_a_shadow_user_decision_source``
   nad ``(user_id, decision_at, sensor_source)``.
C) Zahození starého unikátu ``uq_model_a_shadow_user_decision``
   nad ``(user_id, decision_at)``.

PROČ
----
Shadow řádek vzniká z JEDNOHO CGM readingu a sloupec ``sensor_source`` říká,
ze kterého zdroje ten reading byl (``libre_api`` / ``dexcom_g7`` / …). Od
srpna 2026 běží dva CGM zdroje současně. Když oba pošlou hodnotu se **stejným
``timestamp``** (na vteřinu — u pětiminutových mřížek se to trefí pravidelně),
starý unikát ``(user_id, decision_at)`` prohlásí druhý řádek za duplicitu a
``ON CONFLICT DO NOTHING`` ho **TIŠE zahodí**. Přijdeme o měření zdroje, který
dorazil druhý, a nikde po tom nezůstane stopa — přesně ten typ ztráty, který
shadow vrstva má naopak měřit.

Kolize je navíc pravděpodobnější právě teď: ``services/model_shadow_service``
přechází z jedné globální „vysoké čáry" na čáru **per zdroj** (jinak Libre,
které zapisuje s ``timestamp ≈ now``, tlačilo čáru před ``timestamp`` Dexcomu,
který se do DB dostane se zpožděním — a každý takový Dexcom reading se navždy
přeskočil). Se samostatnými čárami se oba zdroje zpracují nezávisle, takže
souběh na stejné vteřině přestává být výjimka.

PROČ NOT NULL A NE ``COALESCE`` VE VÝRAZOVÉM INDEXU
---------------------------------------------------
V Postgresu se ``NULL`` v unikátním indexu nerovná ničemu — ani sám sobě
(``NULLS DISTINCT`` je default až do PG 14 včetně; ``NULLS NOT DISTINCT``
umí teprve PG 15+ a na tu verzi se tady nechceme upsat). Kdyby
``sensor_source`` zůstal nullable, řádky ``(1, T, NULL)`` by šly vložit
libovolněkrát a unikát by pro ně neplatil vůbec.

Zvažované řešení „výrazový index nad ``COALESCE(sensor_source, '')``" jsem
zamítl ze tří důvodů:

1. ``ON CONFLICT`` musí arbitr index **odvodit**. U výrazového indexu se to
   dělá opsáním téhož výrazu do INSERTu, tedy textovou shodou mezi
   SQLAlchemy a plánovačem PG. To je křehké spojení na horké zápisové cestě —
   jakýkoli rozjezd (jiné uvozování, jiný default) skončí chybou
   ``no unique or exclusion constraint matching the ON CONFLICT`` a shadow
   cyklus přestane zapisovat. Se seznamem obyčejných sloupců je odvození
   triviální a stabilní.
2. Výrazový index nejde vyjádřit jako ``UniqueConstraint`` v modelu
   (``models/model_shadow_prediction.py``) → schéma v kódu by přestalo
   odpovídat schématu v DB.
3. ``NOT NULL`` říká pravdu o datech. Zapisovatel je jediný
   (``run_shadow_cycle``) a plní ``sensor_source`` z ``glucose_readings.source``,
   což je samo ``NOT NULL``. NULL v tomhle sloupci nikdy legitimně nevznikl;
   sloupec byl nullable jen setrvačností. ``server_default 'unknown'`` navíc
   drží fail-safe: kdyby budoucí zapisovatel sloupec vynechal, dostane
   čitelnou značku místo pádu (shadow je nekritická vrstva, nesmí shazovat tik).

PROČ POŘADÍ SLOUPCŮ ``(user_id, decision_at, sensor_source)``
--------------------------------------------------------------
Unikátnost na pořadí sloupců NEZÁVISÍ — ``(user_id, sensor_source, decision_at)``
by vynucovalo přesně totéž. Pořadí ale rozhoduje o tom, k čemu je backing index
navíc použitelný ke ČTENÍ, a to je tady podstatné: starý unikát obsluhoval i
dotaz routeru (``routers/model_shadow.py``)

    WHERE user_id = ? AND decision_at >= ?  ORDER BY decision_at DESC

Kdyby byl ``sensor_source`` uprostřed, prefix ``(user_id, decision_at)`` by
zanikl a plánovač by musel řadit zvlášť (PG neumí skip-scan napříč všemi
podporovanými verzemi). S pořadím ``(user_id, decision_at, sensor_source)``
zůstává prefix ``(user_id, decision_at)`` netknutý, takže **doplňkový index
NENÍ potřeba** a write-path zůstává stejně levná jako dosud (v tabulce dál
drží jen dva indexy + PK).

Pozn.: agregační dotazy dashboardu (``services/admin_dashboard_service``)
filtrují jen ``decision_at >= since`` bez ``user_id`` — ty tenhle index
nepoužívaly ani před migrací a nic se pro ně nemění.

MŮŽE ROZŠÍŘENÍ KLÍČE SELHAT NA EXISTUJÍCÍCH DATECH? NE — A JE TO DOKAZATELNÉ
-----------------------------------------------------------------------------
Nový klíč je **nadmnožinou** starého. Když je dvojice ``(user_id, decision_at)``
unikátní, je unikátní i trojice ``(user_id, decision_at, sensor_source)`` —
přidáním sloupce se unikát může jen uvolnit, nikdy zpřísnit. Starý unikát je
v DB vynucený od migrace 0055, takže duplicitní dvojice v tabulce být nemůže.

Sedí i backfill: obava „řádek s ``NULL`` a řádek s ``'unknown'`` na stejném
``(user_id, decision_at)`` po backfillu splynou" je vyloučená stejným
argumentem — dva řádky se stejným ``(user_id, decision_at)`` neexistují bez
ohledu na ``sensor_source``.

Proto pořadí kroků: **nejdřív se vytvoří nový unikát, teprve pak se ruší
starý**. V okamžiku vzniku nového indexu tedy pořád platí starý (silnější)
a garantuje, že vznik nemůže selhat. (DDL v PG je transakční, takže případný
pád stejně vše vrátí — tohle je pás i šle.)

⚠️ POŘADÍ NASAZENÍ
------------------
Nejdřív ``alembic upgrade``, TEPRVE PAK restart aplikace. Nový kód posílá
``ON CONFLICT (user_id, decision_at, sensor_source)``; proti staré DB by
takový INSERT skončil chybou a ``run_shadow_cycle`` by přestal zapisovat
(tik to spolkne v try/except → tichý výpadek sběru).

⚠️ DOWNGRADE
------------
``downgrade()`` je plnohodnotný, ale **může legitimně selhat** — a to je
záměr. Jakmile nový kód zaloguje dva zdroje na stejnou vteřinu, obnovení
starého unikátu ``(user_id, decision_at)`` už není možné bez zahození dat.
Migrace v takovém případě padne s čitelnou českou hláškou a spočítaným
počtem kolizí místo kryptické chyby z PG; data NEMAŽE (mazat řádky uvnitř
migrace by byla tichá ztráta měření — přesně to, co tahle změna řeší).
Ruční řešení je v textu výjimky.

Revision ID: 0073
Revises: 0072
Create Date: 2026-08-26
"""
from alembic import op
import sqlalchemy as sa

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None

TABLE = "model_a_shadow_predictions"

OLD_UQ = "uq_model_a_shadow_user_decision"
NEW_UQ = "uq_model_a_shadow_user_decision_source"

# Značka pro řádky, kterým zdroj chybí. Držet v souladu s
# `services.model_shadow_service.UNKNOWN_SENSOR_SOURCE`
# (migrace zásadně neimportují moduly aplikace — ty se v čase mění).
UNKNOWN_SOURCE = "unknown"


def upgrade() -> None:
    # ── A) sensor_source: backfill NULL → 'unknown', pak NOT NULL ────────────
    # V praxi 0 řádků (zapisovatel plní z glucose_readings.source, což je samo
    # NOT NULL), ale nespoléháme na to — sloupec byl nullable od 0055.
    # Jména tabulky i značky jsou modulové konstanty (žádný vstup zvenčí);
    # bind parametry se tu záměrně nepoužívají, aby šel příkaz vyrenderovat
    # i v offline (`--sql`) režimu alembicu.
    op.execute(
        sa.text(
            f"UPDATE {TABLE} SET sensor_source = '{UNKNOWN_SOURCE}' "
            "WHERE sensor_source IS NULL"
        )
    )
    op.alter_column(
        TABLE,
        "sensor_source",
        existing_type=sa.String(length=50),
        nullable=False,
        server_default=sa.text(f"'{UNKNOWN_SOURCE}'"),
    )

    # ── B) nový unikát (vzniká, dokud ještě platí starý — viz docstring) ─────
    op.create_unique_constraint(
        NEW_UQ, TABLE, ["user_id", "decision_at", "sensor_source"]
    )

    # ── C) starý unikát pryč ────────────────────────────────────────────────
    op.drop_constraint(OLD_UQ, TABLE, type_="unique")


def downgrade() -> None:
    # Pojistka s čitelnou hláškou: po běhu nového kódu můžou existovat dva
    # zdroje na stejné vteřině a starý unikát pak prostě obnovit NEJDE.
    conn = op.get_bind()
    collisions = conn.execute(
        sa.text(
            "SELECT count(*) FROM ("
            f"  SELECT user_id, decision_at FROM {TABLE} "
            "   GROUP BY user_id, decision_at HAVING count(*) > 1"
            ") AS d"
        )
    ).scalar()
    if collisions:
        raise RuntimeError(
            f"Downgrade 0073 nelze provést: {collisions} dvojic "
            "(user_id, decision_at) má víc než jeden shadow řádek (víc CGM "
            "zdrojů na stejnou vteřinu). Starý unikát (user_id, decision_at) "
            "by je musel zahodit. Migrace data NEMAŽE — rozhodni ručně: buď "
            "kolizní řádky nejdřív archivuj a smaž, nebo zůstaň na revizi 0073."
        )

    op.create_unique_constraint(OLD_UQ, TABLE, ["user_id", "decision_at"])
    op.drop_constraint(NEW_UQ, TABLE, type_="unique")

    # Zpět na nullable + bez server_default. Hodnoty 'unknown' zůstávají —
    # zpětný převod na NULL by nešel odlišit od řádků, které 'unknown'
    # dostaly legitimně přes server_default (a tichá ztráta informace je
    # přesně to, čemu se tady vyhýbáme).
    op.alter_column(
        TABLE,
        "sensor_source",
        existing_type=sa.String(length=50),
        nullable=True,
        server_default=None,
    )
