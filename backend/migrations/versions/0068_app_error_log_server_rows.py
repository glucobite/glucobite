"""0068 app_error_log: systémové (serverové) řádky bez uživatele

PROČ
----
Telemetrie ``app_error_log`` (0065) sbírala jen chyby z MOBILU. Serverové chyby
zůstávaly v docker logu — konkrétní doklad z produkce: při každém generování
reportu ``report.section_degraded · section=nutrition · AttributeError``,
uživateli měsíce tiše chyběl kus reportu a dohled u toho ukazoval prázdno.

Serverové chyby se teď sbírají taky (``utils/logging_telemetry.py``). Aby se
daly uložit do TÉŽE tabulky (a tím i agregovat vedle mobilních), potřebují
jednu strukturální změnu: **řádek bez uživatele**.

⛔ SOUKROMÍ / SOUHLAS — proč ``user_id`` musí umět být NULL
----------------------------------------------------------
Mobilní diagnostika je opt-in pod souhlasem ``analytics_diagnostics``.
Serverová chyba je oproti tomu **provozní log správce infrastruktury** (jiný
právní režim: oprávněný zájem + bezpečnost zpracování, ne souhlas) a sbírá se
bez ohledu na souhlas. Systémová chyba (spadlá migrace, mrtvý poller, 500 na
veřejném endpointu) přitom žádného uživatele nemá.

Proto ``user_id`` NULLABLE, a ne „technický systémový uživatel": ten by byl
skutečný řádek v ``users`` (dal by se přihlásit, počítal by se do statistik
účtů) a hlavně by předstíral vazbu na osobu tam, kde žádná není. NULL je
pravdivé.

Jmenovka je **podmíněná souhlasem** (ROZHODNUTÍ 1b v
``utils/logging_telemetry.py``): má-li uživatel ``analytics_diagnostics``
udělený, serverový řádek jeho ``user_id`` nese; bez souhlasu a při jakékoli
nejistotě zůstává NULL. Odvolání souhlasu řádek NEMAŽE — jen vynuluje
``user_id`` (``services/diagnostics_purge.py``). Schéma na to stačí tak, jak
je: řádky s jmenovkou jedou přes původní constraint
``uq_app_error_log_idem (user_id, idempotency_key)``, řádky bez ní přes
parciální index níž.

CO SE MĚNÍ
----------
1. ``user_id`` → NULLABLE. Existující řádky mají hodnotu, takže se nic
   nepřepisuje ani nebackfilluje.
2. **Parciální unikátní index** ``uq_app_error_log_system_idem`` na
   ``idempotency_key`` ``WHERE user_id IS NULL``. Nutné: stávající constraint
   je ``(user_id, idempotency_key)`` a Postgres bere NULLy jako navzájem různé
   → u systémových řádků by idempotence NEFUNGOVALA a každý flush by vyrobil
   nový řádek. Tenhle index je cíl ``ON CONFLICT`` v ``upsert_system_rows``.
3. Index ``ix_app_error_log_source_occurred`` na ``(source, occurred_at)`` —
   dohled kreslí řez „mobil vs. server" a bez indexu by to byl seq scan přes
   celou tabulku při každém načtení sekce.

DOPAD
-----
Žádná změna klinických tabulek. **Nulový dopad na CGM, alarmy, IOB, bolus ani
report** — tahle tabulka je čistě diagnostická a nic z klinické cesty ji nečte.
Uvolnění NOT NULL a přidání indexů nad tabulkou s ~desítkami tisíc řádků
proběhne v řádu milisekund až sekund. Retenci řeší beze změny
``cleanup_app_error_log`` (30 dní podle ``created_at``).

Downgrade: nejdřív smaž systémové řádky (jinak by NOT NULL neprošel), pak
indexy, pak vrať NOT NULL. Ztráta serverové diagnostiky je při downgradu
přijatelná — je to provozní log s 30denní retencí, ne klinická data.

Revision ID: 0068
Revises: 0067
Create Date: 2026-08-04
"""
from alembic import op
import sqlalchemy as sa

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "app_error_log",
        "user_id",
        existing_type=sa.Integer(),
        nullable=True,
    )
    op.create_index(
        "uq_app_error_log_system_idem",
        "app_error_log",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("user_id IS NULL"),
    )
    op.create_index(
        "ix_app_error_log_source_occurred",
        "app_error_log",
        ["source", "occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_app_error_log_source_occurred", table_name="app_error_log")
    op.drop_index("uq_app_error_log_system_idem", table_name="app_error_log")
    # Systémové řádky nemají uživatele — bez jejich smazání by NOT NULL selhal.
    op.execute(sa.text("DELETE FROM app_error_log WHERE user_id IS NULL"))
    op.alter_column(
        "app_error_log",
        "user_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
