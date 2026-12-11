"""F9-S (25. 10. 2026): odeslání balíčků darování do přijímací schránky.

Revision ID: 0106
Revises: 0105

PROČ
----
Majitel 25. 10. 2026: data dárců se mají posílat do „úložiště“ (přijímací
schránka, Cloudflare Worker ``darovani-schranka/``), ne přímo na server
výzkumníka; a odesílání je AUTOMATICKÉ po jednorázovém souhlasu (H1).
Kontrakt ``docs/open-source-master-public-2026-10-16/priprava/
F9-S-SCHRANKA-KONTRAKT-2026-10-25.md``.

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ (bez backfillu) — do ``donation_packages`` dva nullable sloupce:

* ``sent_at`` (timestamptz) — kdy balíček (data i odvolání — odvolání je řádek
  ``kind='revocation'`` v téže tabulce) přijala schránka;
* ``send_error`` (varchar 48) — poslední chyba odeslání (jen kód).

⭐ Doplněk 25. 10. (majitel: „server = rodina“, dárce může darovat i „neanonymně“):

* ``donation_settings`` + ``contact_email`` (varchar 254 null), ``contact_opt_in``
  (bool, výchozí false), ``share_household`` (bool, výchozí false);
* nová tabulka ``donation_server`` (1 řádek ``id=1``: náhodné ``household_id``,
  32 hex; vznikne líně v aplikaci, ⛔ migrace ho negeneruje).

⭐ Druhá vlna 25. 10. (F9-M, majitel: „vek pacienta aspon -> pripadne dalsi zakladni
data cloveka jako vyska a vaha“; 0106 nebyla nikde nasazená ⇒ ⛔ nová 0107):

* ``user_profiles`` + ``sex``, ``pregnancy_status`` (varchar 16 null = neuvedeno);
* ``donation_identity`` + ``age_band_at_start``, ``diabetes_duration_band_at_start``
  (varchar 8 null), ``bands_missing`` (JSONB null, důvody DK11), ``bands_frozen_at``.

⛔ Klíč objektu ve schránce ani mazací token se NEUKLÁDAJÍ (rozhodnutí majitele
25. 10. „co nejvíc čisté“) — odvodí se z tajemství dárce + ``donation_id``.
⛔ Výpočet dávky / IOB / alarmy se nemění. Idempotentní oběma směry.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0106"
down_revision = "0105"
branch_labels = None
depends_on = None

TABLE = "donation_packages"
SETTINGS = "donation_settings"
SERVER = "donation_server"
PROFILES = "user_profiles"
IDENTITY = "donation_identity"


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    cols = _columns(TABLE)
    if cols:
        if "sent_at" not in cols:
            op.add_column(TABLE, sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True))
        if "send_error" not in cols:
            op.add_column(TABLE, sa.Column("send_error", sa.String(48), nullable=True))
    cols = _columns(SETTINGS)
    if cols:
        if "contact_email" not in cols:
            op.add_column(SETTINGS, sa.Column("contact_email", sa.String(254), nullable=True))
        if "contact_opt_in" not in cols:
            op.add_column(SETTINGS, sa.Column("contact_opt_in", sa.Boolean(), nullable=False,
                                              server_default="false"))
        if "share_household" not in cols:
            op.add_column(SETTINGS, sa.Column("share_household", sa.Boolean(), nullable=False,
                                              server_default="false"))
    cols = _columns(PROFILES)
    if cols:
        for c in ("sex", "pregnancy_status"):
            if c not in cols:
                op.add_column(PROFILES, sa.Column(c, sa.String(16), nullable=True))
    cols = _columns(IDENTITY)
    if cols:
        for c in ("age_band_at_start", "diabetes_duration_band_at_start"):
            if c not in cols:
                op.add_column(IDENTITY, sa.Column(c, sa.String(8), nullable=True))
        if "bands_missing" not in cols:
            op.add_column(IDENTITY, sa.Column("bands_missing", postgresql.JSONB(),
                                              nullable=True))
        if "bands_frozen_at" not in cols:
            op.add_column(IDENTITY, sa.Column("bands_frozen_at", sa.DateTime(timezone=True),
                                              nullable=True))
    if not _has_table(SERVER):
        op.create_table(
            SERVER,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("household_id", sa.String(32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True),
                      server_default=sa.func.now(), nullable=False),
        )


def downgrade() -> None:
    if _has_table(SERVER):
        op.drop_table(SERVER)
    cols = _columns(IDENTITY)
    for c in ("bands_frozen_at", "bands_missing", "diabetes_duration_band_at_start",
              "age_band_at_start"):
        if c in cols:
            op.drop_column(IDENTITY, c)
    cols = _columns(PROFILES)
    for c in ("pregnancy_status", "sex"):
        if c in cols:
            op.drop_column(PROFILES, c)
    cols = _columns(SETTINGS)
    for c in ("share_household", "contact_opt_in", "contact_email"):
        if c in cols:
            op.drop_column(SETTINGS, c)
    cols = _columns(TABLE)
    if "send_error" in cols:
        op.drop_column(TABLE, "send_error")
    if "sent_at" in cols:
        op.drop_column(TABLE, "sent_at")


# EOF buffer for OneDrive integrity.
# ..............................................
