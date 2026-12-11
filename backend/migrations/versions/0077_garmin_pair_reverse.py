"""0077 Garmin párování OTOČENĚ — hodinky vydají kód, appka ho potvrdí

CO TAHLE MIGRACE DĚLÁ
---------------------
Rozšiřuje **jednu existující tabulku** ``garmin_pair_codes`` o sloupce, které
potřebuje otočený směr párování. Nezakládá ani neruší žádnou jinou tabulku.

PROČ SE SMĚR OTÁČÍ (⛔ hlavní důvod, ať se to za půl roku nezapomene)
---------------------------------------------------------------------
Dosud vydávala kód **appka** (``POST /garmin-ciq/pair-code``) a hodinky ho
konzumovaly (``POST /garmin-ciq/pair``). Kód se zadával v **App Settings
widgetu v Garmin Connect Mobile**.

To u **sideloadované** Connect IQ aplikace **vůbec nejde**: nepublikovaná
appka se v Garmin Connect Mobile neobjeví, takže žádné App Settings nemá.
Párování bylo tím pádem pro testera nepoužitelné — a i po vydání v obchodě je
opisování osmi znaků *na hodinkách* horší než opisování v telefonu.

Nový směr je stejný jako u párování televize:
  1. hodinky (bez autentizace) požádají o kód → zobrazí ho na displeji,
  2. uživatel kód opíše **v mobilní appce**,
  3. appka (uživatelský JWT) kód potvrdí → server sváže ``device_id``
     s ``user_id``,
  4. hodinky se doptávají a vyzvednou si device token.

⚠️ EXISTUJÍCÍ ŘÁDKY SE PŘI MIGRACI **ZÁMĚRNĚ SMAŽOU**
------------------------------------------------------
``DELETE FROM garmin_pair_codes`` je tu **naschvál a explicitně**, ne jako
vedlejší efekt. Důvody:

* Řádek je ze své podstaty **krátkodobý** (10 minut) a **jednorázový** —
  po restartu backendu při nasazení stejně nikdo nemá co uplatňovat.
* Neobsahuje žádná zdravotní data ani nic, co by šlo znovu získat: jen hash
  náhodného osmiznakového kódu, ``user_id`` a expiraci. Smazáním se nic
  neztrácí; v nejhorším si uživatel nechá vydat kód znovu.
* ``device_id`` je NOT NULL a pro staré řádky by nešlo vyplnit ničím
  pravdivým. Vymyšlená hodnota by v ``ix_garmin_pair_codes_device_id`` jen
  matoucí balast.
* Tabulka je v praxi prázdná nebo má jednotky řádků, takže je to O(nic).

``downgrade`` maže ze stejného důvodu **a navíc musí**: řádky z nové cesty
mají ``user_id = NULL`` a ten se do NOT NULL sloupce nevejde.

ZMĚNY SCHÉMATU
--------------
* ``user_id`` → **NULLABLE** (kód vzniká dřív, než se ví, komu patří),
* ``device_id`` VARCHAR(64) **NOT NULL** — kdo o kód požádal,
* ``device_model`` VARCHAR(40) NULL — appka ho ukáže uživateli PŘED
  potvrzením (obrana proti podstrčenému kódu, viz níž),
* ``claimed_at`` TIMESTAMPTZ NULL — kdy uživatel kód potvrdil,
* index ``ix_garmin_pair_codes_device_id``.

⚠️ ``server_default='legacy-app'`` NA ``device_id`` ZŮSTÁVÁ NATRVALO
---------------------------------------------------------------------
Nedropuje se schválně. Dělá migraci **nezávislou na pořadí nasazení**: kdyby
migrace doběhla dřív než nový kód, starý ``/pair-code`` (který ``device_id``
neposílá) by jinak spadl na NOT NULL a majitel by si nemohl vydat kód.
Nový kód vkládá ``device_id`` vždy explicitně, takže default nikdy nepoužije.

⚠️ ÚTOK PODSTRČENÝM KÓDEM
--------------------------
Otočený směr má riziko, které původní neměl: útočník si nechá vygenerovat kód
na SVÝCH hodinkách a podstrčí ho oběti k potvrzení („zadej si tohle") → jeho
hodinky dostanou device token k jejím datům. Proto ``device_model`` — appka
model hodinek uživateli **ukáže a vyžádá explicitní potvrzení** — a proto
zkrácená platnost na 5 minut. Stejný model jako u párování televizí.

Revision ID: 0077
Revises: 0076
"""
from alembic import op
import sqlalchemy as sa

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 0. ZÁMĚRNÉ smazání rozdělaných párování (odůvodnění v hlavičce) ─────
    # Musí být PŘED přidáním NOT NULL sloupce: díky tomu nemá ALTER co
    # doplňovat a nevzniknou řádky s vymyšleným `device_id`.
    op.execute("DELETE FROM garmin_pair_codes")

    # ── 1. Nové sloupce ─────────────────────────────────────────────────────
    op.add_column(
        "garmin_pair_codes",
        sa.Column(
            "device_id",
            sa.String(length=64),
            nullable=False,
            # ⚠️ ZŮSTÁVÁ natrvalo — viz hlavička (nezávislost na pořadí
            # nasazení). Nový kód `device_id` vždy vyplňuje explicitně.
            server_default="legacy-app",
        ),
    )
    op.add_column(
        "garmin_pair_codes",
        sa.Column("device_model", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "garmin_pair_codes",
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── 2. user_id → NULLABLE ───────────────────────────────────────────────
    # Kód z hodinek vzniká dřív, než se ví, komu bude patřit. FK ani
    # ON DELETE CASCADE se nemění — jen se povolí NULL.
    op.alter_column(
        "garmin_pair_codes",
        "user_id",
        existing_type=sa.Integer(),
        nullable=True,
    )

    # ── 3. Index na device_id ───────────────────────────────────────────────
    # Používá ho `/pair-init`, když ruší předchozí NEPOTVRZENÝ kód téhož
    # zařízení (aby na displeji nevisel kód, který server už nezná).
    op.create_index(
        "ix_garmin_pair_codes_device_id", "garmin_pair_codes", ["device_id"]
    )


def downgrade() -> None:
    # ⚠️ MUSÍ být první: řádky z otočené cesty mají `user_id = NULL` a do
    # NOT NULL sloupce se nevejdou. Ztráta je nulová — kódy žijí minuty.
    op.execute("DELETE FROM garmin_pair_codes")

    op.drop_index(
        "ix_garmin_pair_codes_device_id", table_name="garmin_pair_codes"
    )
    op.alter_column(
        "garmin_pair_codes",
        "user_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.drop_column("garmin_pair_codes", "claimed_at")
    op.drop_column("garmin_pair_codes", "device_model")
    op.drop_column("garmin_pair_codes", "device_id")
