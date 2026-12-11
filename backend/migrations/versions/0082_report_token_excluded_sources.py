"""0082 — ``report_tokens.excluded_sources``: co pacient z JEDNOHO exportu vynechal

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **jeden nullable JSONB sloupec** na existující ``report_tokens``.
Nic nepřepisuje, nemaže, nemá backfill, nemá default. Na tabulce s daty je
to metadatová operace (``ADD COLUMN`` bez ``NOT NULL`` a bez ``DEFAULT``
netvoří novou verzi řádků). Stávající tokeny dostanou ``NULL`` = „nic
vynecháno" = přesně dnešní chování.

⭐ **Migrovat PŘED nasazením kódu** (stejně jako 0079/0081): nový ORM model
sloupec při ``INSERT`` uvádí, takže nový kód bez migrace by na
``POST /export/generate`` padal (``UndefinedColumn``). Starý kód nový sloupec
nezná a nesáhne na něj → ⭐ migrace je bezpečná i před nasazením kódu.

PROČ
----
Export pro lékaře dostal volbu „zahrnout / vynechat" data ze zařízení,
která pacient označil jako nepoužívaná (``user_data_sources.intent`` =
``dont_use`` / ``pause``), ale v období z nich přesto data jsou. Volba platí
⛔ JEN pro ten jeden export — ⛔ NENÍ to preference (trvalá volba je
``intent`` v ``user_data_sources`` a druhá pravda nesmí vzniknout).

Jenže report se NEstaví v okamžiku ``generate``: ``POST /export/generate``
jen založí token a HTML/PDF se renderuje až při otevření ``/report/{token}``
(klidně o hodiny později, i na pozadí, i po restartu). Volba proto MUSÍ
cestovat s tokenem — jinak by se tiše ztratila a lékařka by viděla data,
která pacient vynechat chtěl, aniž by o tom kdokoli věděl. Sloupec na
tokenu je zároveň přesně ta správná sémantika: „co platilo pro tuhle jednu
zprávu" — a s tokenem to i vyprší.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Pole klíčů typu ``["garmin"]`` (klíče z ``services/wearable_source_registry``).
⛔ Žádné hodnoty měření, ⛔ žádné tokeny. ⚠️ Klíče se v DB NEvalidují (žádný
CHECK) — ze stejného důvodu jako u 0081: nový wearable nesmí vyžadovat
migraci; branou je router (``is_valid_source_key`` → 422).

IDEMPOTENCE
-----------
``upgrade`` sloupec nepřidává, pokud už existuje; ``downgrade`` ho nemaže,
pokud neexistuje.

ROLLBACK
--------
``downgrade`` sloupec zahodí. Ztratí se tím jen „co bylo vynecháno" u
tokenů, které ještě žijí (TTL 48 h) — takový odkaz by po rollbacku ukázal
report se VŠEMI daty. Zpráva to ale nezamlčí špatně (věta o vynechání se
generuje z téhož sloupce, takže zmizí spolu s vynecháním — nikdy nevznikne
zpráva, která tvrdí vynechání a přitom data ukazuje).

Revision ID: 0082
Revises: 0081
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None


TABLE = "report_tokens"
COLUMN = "excluded_sources"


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
            postgresql.JSONB(),
            nullable=True,
            comment=(
                "Klice wearable zdroju (services/wearable_source_registry) "
                "vynechane z TOHOTO JEDNOHO exportu na prani pacienta. NULL = "
                "nic (dnesni chovani). Neni to preference — ta je v "
                "user_data_sources.intent."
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
