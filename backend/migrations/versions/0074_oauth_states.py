"""0074 oauth_states — CSRF `state` OAuth2 flow přežije restart backendu

CO TAHLE MIGRACE DĚLÁ
---------------------
Zakládá **novou, čistě aditivní** tabulku ``oauth_states``. Nesahá na žádnou
existující tabulku ani sloupec, takže je bezpečně reverzibilní
(``downgrade`` = ``DROP TABLE``) a starý kód o ní neví.

PROČ (E2, 2026-08-26)
---------------------
``routers/oura.py`` držel rozdělané OAuth2 ``state`` hodnoty v obyčejném dictu
v paměti procesu (``_pending_states``). Důsledky:

* **restart backendu uprostřed přihlašování** (deploy, `docker compose up -d`,
  OOM) mapu vyprázdnil → callback z Oury skončil hláškou „odkaz je neplatný
  nebo vypršel" a uživatel neměl jak zjistit proč,
* při víc než jednom workeru (``uvicorn --workers``) to selhávalo i **bez**
  restartu: ``/login-url`` obsloužil worker A, ``/callback`` worker B.

BEZPEČNOST — CO SE NESMÍ ZTRATIT
--------------------------------
``state`` je ochrana proti CSRF a zároveň JEDINÝ nosič identity uživatele
v callbacku (ten chodí bez přihlášení). Schéma to drží takto:

* ``state_hash`` = **SHA-256 hex**, plaintext ``state`` se do DB nikdy nedostane
  (prochází Ourou, URL řádkem a přístupovými logy),
* ``UNIQUE`` na ``state_hash`` + konzumace přes ``DELETE ... RETURNING``
  = **jednorázovost** i při dvou souběžných callbacích,
* ``expires_at NOT NULL`` (aplikace nastavuje +10 min) — expirace se kontroluje
  až PO smazání řádku, takže prošlý ``state`` nejde uplatnit „na druhý pokus",
* ``provider`` odděluje jmenné prostory integrací (Oura vs. budoucí Dexcom…),
* FK ``user_id`` s ``ON DELETE CASCADE`` — smazání účtu (GDPR hard-delete)
  uklidí i rozdělaná přihlášení.

Řádek žije nejvýš 10 minut a neobsahuje žádná zdravotní data (jen ``user_id``
a hash náhodného čísla). Expirované řádky uklízí aplikace při každém zahájení
přihlášení; index nad ``expires_at`` je právě pro tenhle úklid.

POŘADÍ NASAZENÍ
---------------
Aplikace je vůči CHYBĚJÍCÍ tabulce odolná: když DB vrstva selže, spadne se na
původní chování (in-memory mapa) a zaloguje varování ``oura.state_db_fallback``
— přihlášení tedy funguje i mezi nasazením kódu a spuštěním této migrace, jen
bez odolnosti proti restartu. Migraci přesto pouštět co nejdřív.

Revision ID: 0074
Revises: 0073
"""
from alembic import op
import sqlalchemy as sa

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oauth_states",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # SHA-256 hex hodnoty `state` — nikdy plaintext.
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        # "oura" / do budoucna "dexcom", "garmin"…
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_oauth_states_user_id",
            ondelete="CASCADE",
        ),
    )
    # Lookup při callbacku + pojistka proti dvojímu vydání téhož `state`.
    op.create_index(
        "ix_oauth_states_state_hash", "oauth_states", ["state_hash"], unique=True
    )
    # Úklid prošlých řádků.
    op.create_index(
        "ix_oauth_states_expires_at", "oauth_states", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_oauth_states_expires_at", table_name="oauth_states")
    op.drop_index("ix_oauth_states_state_hash", table_name="oauth_states")
    op.drop_table("oauth_states")
