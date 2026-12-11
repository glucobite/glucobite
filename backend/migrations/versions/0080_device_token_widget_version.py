"""0080 — ``device_tokens.widget_version``: hodinky konečně řeknou, co v nich běží

CO TAHLE MIGRACE DĚLÁ
---------------------
Přidává **dva NULLABLE sloupce** do existující tabulky ``device_tokens``.
⛔ Nic nemaže, nic nepřepisuje, ⛔ nemá žádný ``server_default`` ⇒ ⭐ na
PostgreSQL 11+ je to metadatová operace bez přepisu tabulky (a ta tabulka má
i tak jednotky řádků). Stará i nová verze kódu s tímhle schématem fungují —
⭐ **migrace se dá nasadit před kódem i po něm**.

PROČ
----
Garmin widget byl **jediná ze čtyř součástí projektu, jejíž verzi nešlo
zjistit na dálku**. Zjistila se ⛔ výhradně na zápěstí — stránka 16/19
„Zarizeni", řádek ``Verze``. ⇒ Věta *„na hodinkách běží 1.16.0"* byla v celém
projektu **nedoložitelné tvrzení**, a evidence nasazení v
``docs/changelog/CHANGELOG-WIDGET.md`` má proto verze 1.9.0–1.12.0 označené
❓ *neověřeno* — ⛔ ne proto, že by se nenahrály, ale protože to nikdo nezapsal
v okamžiku, kdy to bylo poznat.

Widget verzi posílá od **1.17.0** v těle ``POST /api/v1/garmin-ciq/batch``
(pole ``widget_version``, ~25 B na cyklus). Do téhle migrace ji server
⛔ **zahazoval** — hodinky mluvily do prázdna.

PROČ DVA SLOUPCE A NE JEDEN
---------------------------
⭐⭐ **Hodnota bez stáří je past** — a je to přesně ta past, kterou widget
1.17.0 sám u sebe opravoval: ``IOB 0,0 j`` se kreslilo bílou a bez stáří, takže
údaj **neznámého stáří** vypadal sebevědoměji než ten, o kterém se stáří vědělo.

Kdyby tu byl jen ``widget_version``, dohled by nedokázal odlišit:

* ⭐ „hodinky se ozvaly před 5 minutami a mají 1.17.0"  a
* ⛔ „hodinky mlčí od června, ale tohle je poslední, co řekly"

⇒ ``widget_version_at`` je **serverový** čas posledního hlášení. Serverový
schválně: hodinám na zařízení se nevěří (jdou přestavit) — stejné rozhodnutí
jako u ``device_monitor_heartbeats.received_at`` v 0079.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
``VARCHAR(32)`` na semver a jedno časové razítko. ⛔ Žádný ``Float``, ⛔ žádný
identifikátor zařízení navíc (``device_id`` v téhle tabulce už je a ven se
⛔ neposílá — viz ``patient_ops_service.collect_patient_ops``).

⚠️ Tvar hodnoty **vynucuje aplikace, ⛔ ne schéma**: ``VARCHAR(32)`` by
uložilo cokoli. Filtr na ``\\d+\\.\\d+\\.\\d+`` je v
``services/device_token_service.record_widget_version`` a hlídá ho test —
⭐ ⛔ **do sloupce, který se vykresluje v dohledu, nesmí téct volný text
z cizího zařízení.**

ROLLBACK
--------
``downgrade`` oba sloupce zahodí. Ztratí se tím jen poslední nahlášená verze
widgetu — ⭐ **nic, co by nešlo znovu získat příštím cyklem hodinek (à 5 min)**.

Revision ID: 0080
Revises: 0079
"""
from alembic import op
import sqlalchemy as sa

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None


TABLE = "device_tokens"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column(
            "widget_version",
            sa.String(32),
            nullable=True,
            comment=(
                "Semver widgetu tak, jak ho POSLALY hodinky (napr. '1.17.0'). "
                "NULL = jeste se neozvaly nebo maji verzi starsi nez 1.17.0. "
                "Tvar vynucuje aplikace, NE schema."
            ),
        ),
    )
    op.add_column(
        TABLE,
        sa.Column(
            "widget_version_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=(
                "SERVEROVY cas posledniho hlaseni verze. Bez nej by neslo "
                "odlisit 'hodinky maji 1.17.0' od 'posledni, co rekly, bylo "
                "1.17.0 — v cervnu'."
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column(TABLE, "widget_version_at")
    op.drop_column(TABLE, "widget_version")
