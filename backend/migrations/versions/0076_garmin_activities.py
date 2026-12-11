"""0076 garmin_activities — intervaly dokončených aktivit z Connect IQ widgetu

CO TAHLE MIGRACE DĚLÁ
---------------------
Zakládá **jednu novou, čistě aditivní tabulku**. Nesahá na žádnou existující
tabulku ani sloupec, takže je bezpečně reverzibilní (``downgrade`` = jeden
``DROP TABLE``) a starý kód o ní neví.

PROČ
----
Cílový uživatel s DM1 sportuje. Aerobní zátěž glykémii typicky sráží
(hypo umí přijít i hodiny po skončení), anaerobní ji zvedá, a citlivost na
inzulín zůstává zvýšená dlouho po cvičení. Bez dat o tom, KDY a JAK dlouho se
cvičilo, to z CGM křivky nejde oddělit — chybí osa, podle které křivku nakrájet.

Hodinky ten interval umí dodat prakticky zadarmo: ~120 bajtů na aktivitu proti
tisícům bajtů za vzorky. Zdroj je dvojí (``UserProfile.getUserActivityHistory``
+ ``ServiceDelegate.onActivityCompleted``) — viz
``garmin-widget/source/GlucoBiteActivities.mc``.

⛔ Z ničeho nad touhle tabulkou nesmí vzniknout doporučení k dávkování.

IDEMPOTENCE
-----------
``UNIQUE (user_id, device_id, started_at)`` přesně dle kontraktu v2.
Opakované odeslání téže aktivity (ztracená odpověď, doslání po výpadku)
**nikdy** nevytvoří druhý řádek — ``ON CONFLICT DO UPDATE`` jen doplní
``sub_sport``/``distance_m``, které při prvním hlášení chyběly.

``device_id`` je v klíči záměrně: dvoje hodinky jednoho uživatele mohou nahrát
tutéž aktivitu a nesmí si přepisovat řádky.

⚠️ ČAS JE VÝHRADNĚ UTC
----------------------
Obě časová razítka jsou ``TIMESTAMPTZ``. Lokální čas se počítá až při
zobrazení (report má vlastní per-user zónu, ``_report_tz``). V projektu už
jednou timezone bug v reportu byl a v auditu #8 visí ``tz CGM dedup``, takže
se sem naivní ani lokální čas nedostane.

⚠️ ODVOZENÉ SLOUPCE (avg_hr, max_hr, samples_in_window) TU ZÁMĚRNĚ NEJSOU
-------------------------------------------------------------------------
Research je navrhoval; vědomě se počítají až při čtení
(``services/activity_glucose_service.py``). Krátce: tep i CGM dorazí na server
POZDĚJI než samotná aktivita (Libre/Dexcom poller má odstup minut až hodin),
takže snímek pořízený při ingestu by byl nejhorší přesně u té nejčerstvější
aktivity — a protože hodinky ji po potvrzení znovu nepošlou, nikdy by se
neopravil. Delší odůvodnění je v docstringu ``models/garmin_activity.py``.

RETENCE
-------
Řádek má ~60 B a přibývají jednotky denně — retence zatím není potřeba
(``garmin_ciq_samples`` ji má na 365 dní kvůli řádovému rozdílu v objemu).
Pro korelaci sport↔glykémie je dlouhá historie naopak hodnota.

POŘADÍ NASAZENÍ
---------------
Kód nasazený PŘED migrací: ``/batch`` bez ``activities`` funguje beze změny;
s ``activities`` by zápis selhal na chybějící tabulce. Widget s aktivitami
v té chvíli ještě není v obchodě, ale migraci pouštět hned po nasazení kódu.

Revision ID: 0076
Revises: 0075
"""
from alembic import op
import sqlalchemy as sa

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "garmin_activities",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        # NOT NULL: v unikátním indexu by NULL znamenal „nikdy se nerovná",
        # tedy ŽÁDNOU idempotenci. Neznámé zařízení dostane zástupnou hodnotu.
        sa.Column("device_id", sa.String(length=64), nullable=False),
        # ⚠️ UTC. `started_at` je klíč idempotence a NIKDY se nemění.
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        # `started_at + duration_s`. Přepsat se smí — novější hlášení vyhrává.
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_s", sa.Integer(), nullable=False),
        # Toybox.Activity.Sport — číselný enum (1=běh, 2=kolo, 10=trénink,
        # 11=chůze, 17=turistika, 62=HIIT…). Číslo, ne text: menší,
        # jednoznačné a nezávislé na jazyku hodinek.
        sa.Column("sport", sa.SmallInteger(), nullable=False),
        # Toybox.Activity.SubSport. ⚠️ ČASTO NULL — chodí jen z události
        # `onActivityCompleted`, ve zpětné historii `UserActivity` vůbec není.
        # Přitom je to jediný rozdíl mezi „posilovna" a „běh na pásu".
        sa.Column("sub_sport", sa.SmallInteger(), nullable=True),
        # Metry. NULL u posilovny, jógy apod. — normální stav, ne chyba.
        sa.Column("distance_m", sa.Integer(), nullable=True),
        sa.Column(
            "source", sa.String(length=24),
            nullable=False, server_default="ciq_widget",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_garmin_activities_user_id", ondelete="CASCADE",
        ),
    )
    # ⭐ Idempotenční klíč z kontraktu v2.
    op.create_index(
        "ux_garmin_activities_key", "garmin_activities",
        ["user_id", "device_id", "started_at"], unique=True,
    )
    # „Aktivity uživatele v období" — bez tohohle indexu sken celé tabulky.
    op.create_index(
        "ix_garmin_activities_user_started", "garmin_activities",
        ["user_id", "started_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_garmin_activities_user_started", table_name="garmin_activities"
    )
    op.drop_index("ux_garmin_activities_key", table_name="garmin_activities")
    op.drop_table("garmin_activities")
