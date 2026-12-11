"""0084 — ``report_tokens.sharing_acknowledged_at``: potvrzení úkonu sdílení ven

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable timestamptz sloupec** na existující ``report_tokens``.
Nic nepřepisuje, nemaže, nemá backfill, nemá default. Na tabulce s daty je to
metadatová operace (``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT`` netvoří
novou verzi řádků). Stávající tokeny dostanou ``NULL``.

⭐ **Migrovat PŘED nasazením kódu** (jako 0079/0081/0082): nový ORM model
sloupec při ``INSERT`` uvádí, takže nový kód bez migrace by na
``POST /export/generate`` padal (``UndefinedColumn``). Starý kód sloupec nezná
a nesáhne na něj ⇒ ⭐ migrace je bezpečná i samostatně, před nasazením kódu.

PROČ
----
Do 18. 9. 2026 bylo vydání odkazu na report za **souhlasem** ``report_sharing``
(``ConsentPurpose``). Majitel rozhodl (``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md``,
otázka 5), že sdílení se potvrzuje **pokaždé znovu**, ⛔ ne jednou trvalým
přepínačem. ⇒ Účel z výčtu zmizel a nástrojem je **potvrzení úkonu**.

⭐⭐ Jenže *potvrzení, po kterém nezůstane stopa, ⛔ není potvrzení.* Kdyby
se jen ověřilo v routeru a zahodilo, zbyl by přesně dnešní stav: odkaz ven
existuje a ⛔ nikdo nikdy nedoloží, že ho člověk vědomě vydal.

⭐ PROČ NA TOKENU (⛔ ne do ``audit_log``, ⛔ ne do preferencí uživatele):
token JE ten artefakt, který potvrzení ospravedlňuje. Vyprší s ním (TTL 48 h),
zruší se s ním, dá se u konkrétního odkazu doložit jedním SELECTem. Tatáž
úvaha jako u ``excluded_sources`` (0082). ⛔ NENÍ to preference — trvalá volba
uživatele tady ⛔ žádná neexistuje a ⛔ vzniknout nesmí.

❔ NULL ⛔ NENÍ „nepotvrzeno" — JE TO „NEVÍME"
---------------------------------------------
⚠️ ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.* NULL v tomhle
sloupci znamená **jednu ze dvou různých věcí** a ⛔ nesmí se slít v jednu:

1. ⭐ token vydalo **starší APK** (≤ 1.9.0+15), které pole ⛔ neumí poslat —
   ⛔ nikdo nic nezamlčel, ⛔ jen se tehdy nebylo na co ptát;
2. token vydal **jiný klient než appka** (skript, test).

⇒ ⛔ Dohled z NULL ⛔ NESMÍ udělat zelenou ani červenou — patří tam ❔.
⭐ Jediné, co je ČERVENÉ, je ``sharing_acknowledged=false`` v těle požadavku,
a to se sem ⛔ vůbec nedostane: router takový požadavek odmítne **422** a
token ⛔ nezaloží. ⇒ V DB proto ⛔ neexistuje řádek „člověk řekl NE".

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Jeden časový údaj. ⛔ Žádné měření, ⛔ žádný token, ⛔ žádný identifikátor
třetí osoby (komu odkaz šel, se ⛔ neukládá — a ⛔ ani ukládat nemá).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. ⚠️ Ztratí se tím **doklad o potvrzení** u
tokenů, které ještě žijí (TTL 48 h) — odkaz sám funguje dál beze změny.
⭐ Ztráta dokladu ⛔ neudělá z odkazu nic horšího, než čím byl před 18. 9.
2026; jen se o něm přestane vědět, že ho člověk vědomě vydal.

Revision ID: 0084
Revises: 0083
"""
from alembic import op
import sqlalchemy as sa

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


TABLE = "report_tokens"
COLUMN = "sharing_acknowledged_at"


def _column_exists() -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(TABLE):
        return False
    return any(c["name"] == COLUMN for c in insp.get_columns(TABLE))


def upgrade() -> None:
    if _column_exists():
        return
    op.add_column(
        TABLE,
        sa.Column(
            COLUMN,
            sa.DateTime(timezone=True),
            nullable=True,
            comment=(
                "Kdy klient potvrdil vydani verejneho odkazu ven (POST "
                "/export/generate, pole sharing_acknowledged). NULL = NEVIME "
                "(starsi APK <= 1.9.0+15 pole neposila) — NULL NENI "
                "'nepotvrzeno'. Odmitnuti (false) token vubec nezalozi."
            ),
        ),
    )


def downgrade() -> None:
    if not _column_exists():
        return
    op.drop_column(TABLE, COLUMN)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
