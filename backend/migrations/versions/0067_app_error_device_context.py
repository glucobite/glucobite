"""0067 app_error_log: kontext zařízení (výrobce + SDK level)

PROČ
----
Diagnostická telemetrie (0065) sbírala ``app_version`` / ``platform`` /
``os_version`` / ``device_model``, ale mobil ve skutečnosti ``device_model``
NEPOSÍLAL (chyběl balíček, který model umí zjistit) a verze appky byla ručně
zrcadlená konstanta. Bez toho nejde odpovědět na otázky, kvůli kterým
telemetrie vznikla:

  * „padá to jen na Samsungu?"      → ``device_manufacturer``
  * „rozbilo se to od Androidu 15?" → ``os_sdk`` (15 = SDK 35)
  * „od které verze APK?"           → ``app_version`` (už existoval)

Ta prostřední otázka není teoretická: Android 15 ořízl ``dataSync`` foreground
službu na ~6 h/den, služba přes noc umřela a zjistilo se to až po nocích bez
alarmů (FGS A15). Přesně tohle má být z dat vidět DŘÍV.

``os_sdk`` je vedle textového ``os_version`` schválně: řetězec „Android 15
(SDK 35)" je pro člověka, číslo je pro dotaz („všechno od SDK 35 výš").

⛔ SOUKROMÍ
----------
Oba sloupce nesou jen KATEGORICKÉ hodnoty, které sdílí desetitisíce telefonů
(``samsung``, ``35``). Žádný identifikátor zařízení (androidId, IMEI, sériové
číslo, hostname) do téhle tabulky nesmí — vynucuje to tvar payloadu
(``schemas/app_error.AppErrorDeviceContext`` = pevný seznam polí) a testy
``tests/test_app_error_telemetry_2026_08.py`` (sekce J).

ADITIVNÍ migrace: dva NULLABLE sloupce do jediné tabulky, žádný index, žádný
backfill, žádná změna existujících sloupců. Staré řádky zůstanou s NULL (což
je pravda — u nich se kontext neposílal). **Nulový dopad na CGM / alarmy /
IOB / bolus.** Downgrade = drop v opačném pořadí (round-trip test
tests/test_migrations.py).

Revision ID: 0067
Revises: 0066
Create Date: 2026-08-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # "samsung" / "xiaomi" / "google" — lowercase, aby se skupiny netříštily.
    op.add_column(
        "app_error_log",
        sa.Column("device_manufacturer", sa.String(length=40), nullable=True),
    )
    # Android SDK level (35 = Android 15). SmallInteger stačí do roku ∞.
    op.add_column(
        "app_error_log",
        sa.Column("os_sdk", sa.SmallInteger(), nullable=True),
    )


def downgrade() -> None:
    # Přesně opačné pořadí kvůli round-trip testu (tests/test_migrations.py).
    op.drop_column("app_error_log", "os_sdk")
    op.drop_column("app_error_log", "device_manufacturer")
