"""B7 (medicínský audit 2026-10, K6 + K14 kolo 8): parametry aktivního inzulinu
nastavitelné pro každého uživatele.

Revision ID: 0101
Revises: 0100

PROČ
----
Model aktivního inzulinu (exponenciála oref0) měl DIA/peak natvrdo na serveru
i v mobilu (240–300 min — kratší než minimum open-source systémů). Majitel:
„Musí jít reálně nastavit pro každého uživatele jinak. Mně nech, co je
nastavené teď. Novým dej to, co používají jiné appky. Půjdeme konzervativní
cestou."

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ (runbook kap. 0 bod 9: aditivní, žádné mazání dat):

1. ``iob_parameter_sets`` — šablona pro NOVÉ uživatele; seed **verze 1** =
   Loop presety (fiasp 360/55, lyumjev 360/55, ostatní 360/75).
2. ``user_iob_settings`` — skutečné hodnoty uživatele s historií (aktivní =
   poslední neodvolaný řádek pro user + subtyp).
3. **Všem existujícím uživatelům** jejich DNEŠNÍ hodnoty (fiasp 240/55,
   novorapid 300/75, humalog 270/65, apidra 255/60, lyumjev 240/50, other
   300/75), ``source='migrace'`` ⇒ u stávajících uživatelů se výpočet
   **nezmění** (řádek migrace platí i zpětně — NOC-OTAZKY A6).

Hodnoty jsou tu opsané (migrace nesmí importovat aplikační kód, který se může
později změnit); shodu s ``services.iob_parametry`` hlídá
``tests/test_iob_parametry_2026_10_02.py``.

⚠️ ČÍSLO: 0095 T2-B, 0096 B2.1, 0097 B8, 0098 B3, 0099 B6, 0100 B10 ⇒ B7 = **0101**.

Idempotentní oběma směry (tabulky jen když chybí; seed a kopie jen tam, kde
řádky ještě nejsou).
"""
from alembic import op
import sqlalchemy as sa

revision = "0101"
down_revision = "0100"
branch_labels = None
depends_on = None

#: Šablona v1 (runbook B7.3) — Loop (LoopKit ExponentialInsulinModelPreset).
SABLONA_V1 = {
    "fiasp": (360, 55),
    "lyumjev": (360, 55),
    "humalog": (360, 75),
    "apidra": (360, 75),
    "novorapid": (360, 75),
    "other": (360, 75),
}
SABLONA_V1_ZDROJ = (
    "Loop (LoopKit ExponentialInsulinModelPreset), konzervativní volba "
    "majitele 29. 9. 2026"
)
# K7-27 (Den D, 5. 11. 2026, majitel „Neutralizovat“): ve verejne verzi bez jmena osoby. Uz aplikovana
# migrace se znovu nespousti => produkcni DB (approved_by) zustava, jak je; nove instance dostanou tenhle text.
SABLONA_V1_SCHVALIL = "autor projektu, kolo 8, 29. 9. 2026"

#: Dnešní hodnoty (= `iob_service.INSULIN_SUBTYPE_PARAMS` před B7).
DNESNI = {
    "fiasp": (240, 55),
    "novorapid": (300, 75),
    "humalog": (270, 65),
    "apidra": (255, 60),
    "lyumjev": (240, 50),
    "other": (300, 75),
}
MIGRACE_POZNAMKA = "zachování dosavadního výpočtu (rozhodnutí majitele 29. 9. 2026)"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("iob_parameter_sets"):
        op.create_table(
            "iob_parameter_sets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("insulin_subtype", sa.String(50), nullable=False),
            sa.Column("dia_min", sa.Integer(), nullable=False),
            sa.Column("peak_min", sa.Integer(), nullable=False),
            sa.Column("source_note", sa.Text(), nullable=True),
            sa.Column("approved_by", sa.String(100), nullable=True),
            sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True),
                      server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("version", "insulin_subtype",
                                name="uq_iob_parameter_sets_version_subtype"),
        )
    if not _has_table("user_iob_settings"):
        op.create_table(
            "user_iob_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("insulin_subtype", sa.String(50), nullable=False),
            sa.Column("dia_min", sa.Integer(), nullable=False),
            sa.Column("peak_min", sa.Integer(), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),
            sa.Column("changed_by_user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True),
                      server_default=sa.func.now(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "ix_user_iob_settings_user_subtype",
            "user_iob_settings",
            ["user_id", "insulin_subtype", "created_at"],
        )

    bind = op.get_bind()
    # 🪤 OPR-1b (2. 10. 2026, brána G5): parametr `:s` je v dotazu DVAKRÁT
    # (výběr + WHERE) ⇒ asyncpg odvodil dva typy („inconsistent types deduced
    # for parameter $1") a migrace na PostgreSQL spadla. Parametry ve výběru
    # `INSERT … SELECT` navíc nemají typ cílového sloupce ⇒ VŠECHNY se
    # přetypují výslovně na typ sloupce.
    # 1) Seed šablony v1 (jen chybějící subtypy).
    for subtyp, (dia, peak) in SABLONA_V1.items():
        bind.execute(
            sa.text(
                "INSERT INTO iob_parameter_sets "
                "(version, insulin_subtype, dia_min, peak_min, source_note, "
                " approved_by, valid_from) "
                "SELECT 1, CAST(:s AS VARCHAR(50)), CAST(:d AS INTEGER), "
                "CAST(:p AS INTEGER), CAST(:note AS TEXT), "
                "CAST(:by AS VARCHAR(100)), now() "
                "WHERE NOT EXISTS (SELECT 1 FROM iob_parameter_sets "
                "  WHERE version = 1 AND insulin_subtype = CAST(:s AS VARCHAR(50)))"
            ),
            {"s": subtyp, "d": dia, "p": peak,
             "note": SABLONA_V1_ZDROJ, "by": SABLONA_V1_SCHVALIL},
        )
    # 2) Všem existujícím uživatelům dnešní hodnoty (jen kde subtyp chybí).
    for subtyp, (dia, peak) in DNESNI.items():
        bind.execute(
            sa.text(
                "INSERT INTO user_iob_settings "
                "(user_id, insulin_subtype, dia_min, peak_min, source, note, created_at) "
                "SELECT u.id, CAST(:s AS VARCHAR(50)), CAST(:d AS INTEGER), "
                "CAST(:p AS INTEGER), 'migrace', CAST(:note AS TEXT), now() "
                "FROM users u "
                "WHERE NOT EXISTS (SELECT 1 FROM user_iob_settings x "
                "  WHERE x.user_id = u.id "
                "  AND x.insulin_subtype = CAST(:s AS VARCHAR(50)))"
            ),
            {"s": subtyp, "d": dia, "p": peak, "note": MIGRACE_POZNAMKA},
        )


def downgrade() -> None:
    if _has_table("user_iob_settings"):
        op.drop_index("ix_user_iob_settings_user_subtype", table_name="user_iob_settings")
        op.drop_table("user_iob_settings")
    if _has_table("iob_parameter_sets"):
        op.drop_table("iob_parameter_sets")


# EOF buffer for OneDrive integrity.
# ..............................................
