"""0081 — ``user_data_sources``: záměr uživatele u wearable zdrojů (ne fakt „připojeno")

CO TAHLE MIGRACE DĚLÁ
---------------------
Zakládá **jednu novou, prázdnou tabulku**. Nemění, nepřepisuje ani nemaže
žádnou existující. ⛔ Žádný seed, ⛔ žádný ENUM, ⛔ žádný seznam zdrojů —
schválně (viz níže). Stará i nová verze kódu s tímhle schématem fungují:
starý kód tabulku nezná a nesáhne na ni, nový kód bez ní by na endpointu
záměru vracel 500 ⇒ ⭐ **migrovat PŘED nasazením kódu** (stejně jako 0079).

⭐ PRAVIDLO ČTENÍ (jediné místo, kde je celé pohromadě)
-------------------------------------------------------
::

    watch = (intent není 'dont_use' ani 'pause')
    ⭐ ŽÁDNÝ ŘÁDEK = dnešní chování (rozhoduje fakt „připojeno") ⇒ nasazení téhle
       migrace ⛔ NIC NEZMĚNÍ žádnému stávajícímu uživateli. To je záměr.

Řádek vzniká **až projevem vůle** (wizard, nastavení). Kdo se nikdy
nevyjádřil, pro toho platí to, co platilo včera: má token → hlídá se; nemá →
nehlídá. Proto tu není seed „všem stávajícím uživatelům doplň 'use' podle
tokenu" — ⛔ vyrobil by falešný ``set_by='system'`` záměr, který nikdo
neprojevil, a tvářil by se stejně jako ten skutečný.

PROČ
----
Otázka „má uživatel Ouru / Garmin / Health Connect?" se dosud **hádala
z faktu** (existuje token / je spárováno). To selhává ve třech situacích:
Health Connect ⛔ žádnou tabulku faktu nemá; „mám hodinky, ale teď je nechci
hlídat" (servis, nabíječka) nešlo říct; a „nepoužívám" u někoho, kdo token
kdysi měl, nešlo vyjádřit, protože odpojení data nemaže. Celé odůvodnění vč.
toho, proč to ⛔ NENÍ v ``user_app_settings.settings`` (starší APK by celý
JSONB blob přepsalo — 🪤 stejná past jako reset prahů alarmů M3-003) ani
v ``user_profiles.data_source_preferences`` (to je *pořadí*, ne
*vlastnictví*), je v docstringu ``models/user_data_source.py``.

⚠️ ``source_key`` BEZ ENUMU A BEZ CHECKU — VĚDOMĚ
-------------------------------------------------
Platné klíče určuje ``services/wearable_source_registry.source_keys()`` a
validuje je **router**, ne DB. Přidání nového wearable je jeden řádek
v registru a ⛔ nesmí vyžadovat migraci — jinak se registr a schéma rozjedou.
Cena: do sloupce se teoreticky dá zapsat nesmysl ⇒ validace v routeru
⭐ není volitelná. ``intent`` a ``set_by`` naproti tomu ``CHECK`` mají:
jsou to uzavřené množiny, které s novým wearable nerostou.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Tři krátké ``VARCHAR`` a dvě časová razítka. ⛔ Žádný ``Float``, ⛔ žádný token,
⛔ žádný identifikátor zařízení. Je to volba, ne měření. Tabulka MÁ ``user_id``
⇒ je v ``OWNED_TABLES`` (export čl. 20 + hard-delete); hlídá to
``tests/test_owned_tables_registry_2026_08.py``.

IDEMPOTENCE
-----------
``upgrade`` tabulku nezakládá, pokud už existuje (např. po ručním
``CREATE`` při ladění nebo po částečně proběhlém běhu); ``downgrade`` ji
nezahazuje, pokud neexistuje. Indexy/constrainty jdou s tabulkou, takže
stačí jedna brána na tabulku.

ROLLBACK
--------
``downgrade`` tabulku zahodí. Ztratí se tím **projevené záměry uživatelů**
(ne data) — po rollbacku se chování vrátí na „rozhoduje fakt připojeno", což
je přesně stav před touhle migrací. ⚠️ Na rozdíl od 0079/0080 to NENÍ nic,
co by se samo obnovilo příštím cyklem — záměr musí uživatel znovu zaškrtnout.

Revision ID: 0081
Revises: 0080
"""
from alembic import op
import sqlalchemy as sa

revision = "0081"
down_revision = "0080"
branch_labels = None
depends_on = None


TABLE = "user_data_sources"


def _table_exists() -> bool:
    return sa.inspect(op.get_bind()).has_table(TABLE)


def upgrade() -> None:
    if _table_exists():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_key",
            sa.String(32),
            nullable=False,
            comment=(
                "Klic zdroje z services/wearable_source_registry "
                "('oura' | 'garmin' | 'health_connect' ...). ⛔ V DB se "
                "NEvaliduje (zadny ENUM/CHECK) — novy wearable nesmi "
                "vyzadovat migraci; branou je router."
            ),
        ),
        sa.Column(
            "intent",
            sa.String(16),
            nullable=False,
            comment=(
                "'use' | 'dont_use' | 'pause'. watch = intent NOT IN "
                "('dont_use','pause'). Zadny radek = dnesni chovani "
                "(rozhoduje fakt 'pripojeno')."
            ),
        ),
        sa.Column(
            "set_by",
            sa.String(16),
            nullable=False,
            comment=(
                "'user' | 'wizard' | 'system' — KDO zamer zapsal, tedy jak "
                "spolehlivy je ('user' = aktualni projev vule, 'system' = odhad)."
            ),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
            comment="Stari zameru. Kdo pise mimo ORM, musi ho nastavit sam.",
        ),
        sa.UniqueConstraint(
            "user_id", "source_key", name="uq_user_data_sources_user_source"
        ),
        sa.CheckConstraint(
            "intent IN ('use', 'dont_use', 'pause')",
            name="ck_user_data_sources_intent",
        ),
        sa.CheckConstraint(
            "set_by IN ('user', 'wizard', 'system')",
            name="ck_user_data_sources_set_by",
        ),
        comment=(
            "ZAMER uzivatele u wearable zdroju (chce / nechce / pauza), NE fakt "
            "'pripojeno'. ⛔ Zadna zdravotni data, tokeny ani identifikatory "
            "zarizeni. Jeden radek na (uzivatel, zdroj); zadny radek = dnesni "
            "chovani."
        ),
    )
    op.create_index("ix_user_data_sources_user", TABLE, ["user_id"])


def downgrade() -> None:
    if not _table_exists():
        return
    op.drop_index("ix_user_data_sources_user", table_name=TABLE)
    op.drop_table(TABLE)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
