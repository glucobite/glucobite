"""K9 (F9, 23. 10. 2026): append-only historie parametrů profilu + poctivý backfill.

Revision ID: 0104
Revises: 0103

PROČ
----
ICR, ruční ISF, cíle a další parametry profilu se v ``user_profiles`` drží
JEN jako aktuální hodnota (``updated_at`` společné pro všechna pole) ⇒ historie
nastavení neexistuje a ⛔ nejde zrekonstruovat. Majitel 23. 10. 2026 (K9):
*„plná historie rovnou"* — darování dat (F9) i výzkum potřebují vědět, jaké
nastavení platilo kdy. Od teď každou změnu zapíše háček ORM
(``models/user_profile_history.py``); tahle migrace založí tabulku a zapíše
„stav při zavedení".

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ (aditivní, nic se nemaže ani nepřepisuje):

1. tabulka ``user_profile_history`` + index ``(user_id, entity, field, changed_at)``;
2. backfill ``change_kind='stav_pri_zavedeni'``, ``source='migrace_0104'``:
   * každý řádek ``user_profiles`` × každé sledované pole (hodnota přímo z DB,
     i NULL = „nebylo nastaveno");
   * ``user_app_settings`` po top-level klíčích (``jsonb_each``);
   * ``valid_from = created_at`` JEN když ``updated_at = created_at`` (profil
     se nikdy neměnil ⇒ hodnota platí od založení — doložitelné); jinak
     ``valid_from = NULL`` + ``reason='historie_pred_0104_nezaznamenana'``
     a ``known_valid_since = updated_at`` (platí NEJPOZDĚJI od). ⛔ Nic se nevymýšlí.

⛔ DIA/peak se nekopírují (``user_iob_settings`` historii už má, 0101).
⛔ ``isf_used`` / ``target_used`` z návrhů sem nepatří (jiná veličina).
⛔ Migrace neimportuje aplikační kód; seznam polí je opsaný z
``models.user_profile_history.SLEDOVANA_POLE_PROFILU`` (shodu hlídá test K9).

Idempotentní oběma směry (tabulka jen když chybí; backfill jen kde řádek
``stav_pri_zavedeni`` pro uživatele + pole ještě není).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0104"
down_revision = "0103"
branch_labels = None
depends_on = None

TABLE = "user_profile_history"
INDEX = "ix_user_profile_history_user_field_time"
DUVOD = "historie_pred_0104_nezaznamenana"

#: Kopie ``SLEDOVANA_POLE_PROFILU`` (⛔ import aplikačního kódu v migraci).
SLEDOVANA_POLE_PROFILU = (
    "icr",
    "isf_manual",
    "target_low",
    "target_high",
    "target_postmeal",
    "post_meal_threshold",
    "carbs_max_g",
    "eating_window_start",
    "eating_window_end",
    "timezone",
    "data_source_preferences",
)


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("entity", sa.String(32), nullable=False),
            sa.Column("field", sa.String(64), nullable=False),
            sa.Column("old_value", postgresql.JSONB(), nullable=True),
            sa.Column("new_value", postgresql.JSONB(), nullable=True),
            sa.Column("change_kind", sa.String(24), nullable=False),
            sa.Column("source", sa.String(32), nullable=False),
            sa.Column("changed_by_user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("changed_at", sa.DateTime(timezone=True),
                      server_default=sa.func.now(), nullable=False),
            sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
            sa.Column("known_valid_since", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reason", sa.String(64), nullable=True),
            sa.Column("backend_version", sa.String(20), nullable=True),
        )
        op.create_index(INDEX, TABLE, ["user_id", "entity", "field", "changed_at"])

    bind = op.get_bind()
    if _has_table("user_profiles"):
        for pole in SLEDOVANA_POLE_PROFILU:
            # `pole` je konstanta z tohoto souboru (⛔ vstup zvenku) ⇒ jméno
            # sloupce v SQL je bezpečné; hodnoty jdou parametry.
            bind.execute(
                sa.text(
                    f"INSERT INTO {TABLE} (user_id, entity, field, old_value, new_value, "
                    "change_kind, source, changed_by_user_id, changed_at, valid_from, "
                    "known_valid_since, reason) "
                    f"SELECT p.user_id, 'user_profiles', CAST(:pole AS VARCHAR(64)), NULL, "
                    f"to_jsonb(p.{pole}), 'stav_pri_zavedeni', 'migrace_0104', NULL, now(), "
                    "CASE WHEN p.updated_at = p.created_at THEN p.created_at ELSE NULL END, "
                    "p.updated_at, "
                    "CASE WHEN p.updated_at = p.created_at THEN NULL "
                    "ELSE CAST(:duvod AS VARCHAR(64)) END "
                    "FROM user_profiles p "
                    f"WHERE NOT EXISTS (SELECT 1 FROM {TABLE} h WHERE h.user_id = p.user_id "
                    "AND h.entity = 'user_profiles' AND h.field = CAST(:pole AS VARCHAR(64)) "
                    "AND h.change_kind = 'stav_pri_zavedeni')"
                ),
                {"pole": pole, "duvod": DUVOD},
            )
    if _has_table("user_app_settings"):
        bind.execute(
            sa.text(
                f"INSERT INTO {TABLE} (user_id, entity, field, old_value, new_value, "
                "change_kind, source, changed_by_user_id, changed_at, valid_from, "
                "known_valid_since, reason) "
                "SELECT s.user_id, 'user_app_settings', LEFT(e.key, 64), NULL, e.value, "
                "'stav_pri_zavedeni', 'migrace_0104', NULL, now(), "
                "CASE WHEN s.updated_at = s.created_at THEN s.created_at ELSE NULL END, "
                "s.updated_at, "
                "CASE WHEN s.updated_at = s.created_at THEN NULL "
                "ELSE CAST(:duvod AS VARCHAR(64)) END "
                "FROM user_app_settings s "
                "CROSS JOIN LATERAL jsonb_each("
                "CASE WHEN jsonb_typeof(s.settings) = 'object' THEN s.settings "
                "ELSE '{}'::jsonb END) e "
                f"WHERE NOT EXISTS (SELECT 1 FROM {TABLE} h WHERE h.user_id = s.user_id "
                "AND h.entity = 'user_app_settings' AND h.field = LEFT(e.key, 64) "
                "AND h.change_kind = 'stav_pri_zavedeni')"
            ),
            {"duvod": DUVOD},
        )


def downgrade() -> None:
    if _has_table(TABLE):
        insp = sa.inspect(op.get_bind())
        if any(ix["name"] == INDEX for ix in insp.get_indexes(TABLE)):
            op.drop_index(INDEX, table_name=TABLE)
        op.drop_table(TABLE)


# EOF buffer for OneDrive integrity.
# ..............................................
