"""report_tokens: bearer token JEN jako SHA-256 hash (AUD7-005).

Audit Codex #7 (AUD7-005): public report token (GET /report/{token}, bez
přihlášení = bearer PHI) byl v `report_tokens.token` uložen v PLAINTEXTU a
validace ho porovnávala rovností. Read-only únik DB/backupu tak dával okamžitě
použitelné veřejné odkazy na zdravotní reporty (až do expirace/revokace).

Tato migrace zavádí hash-at-rest:

  - přidá `token_hash` (VARCHAR(64), nullable, index) — SHA-256 hex bearer tokenu,
  - BACKFILL v Pythonu: pro každý existující řádek token_hash = sha256(token),
    takže EXISTUJÍCÍ odkazy /report/{token} fungují dál (hash z URL tokenu sedí),
  - `token` → nullable a NULL (plaintext se nevratně odstraní).

Generování (export_report.generate_report) od teď ukládá jen token_hash a plaintext
vrací volajícímu POUZE jednou v odpovědi. Validace (report_html._validate_token)
hashuje URL token a hledá podle token_hash. Fail-closed: neznámý hash → 404.

Downgrade jen odstraní `token_hash` (index + sloupec). Plaintext token už
neexistuje (byl v upgrade nevratně smazán), proto ho downgrade NEobnovuje a
`token` ponechává nullable. Po downgrade nejsou aktivní odkazy validovatelné a
je nutné vygenerovat nové — bezpečný, nevratný downgrade security migrace.

Revision ID: 0053
Revises: 0052
Create Date: 2026-07-12
"""
import hashlib

from alembic import op
import sqlalchemy as sa

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1) additivní nullable sloupec + index (viz model ReportToken.token_hash)
    op.add_column(
        "report_tokens",
        sa.Column("token_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_report_tokens_token_hash", "report_tokens", ["token_hash"]
    )

    # 2) backfill: token_hash = sha256(token) pro každý existující řádek
    #    (SHA-256 hex = 64 znaků → přesně String(64)). Existující /report/{token}
    #    odkazy fungují dál, protože hash z URL tokenu se rovná tomuto backfillu.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, token FROM report_tokens WHERE token IS NOT NULL")
    ).fetchall()
    for _id, _token in rows:
        _token_hash = hashlib.sha256(_token.encode("utf-8")).hexdigest()
        bind.execute(
            sa.text("UPDATE report_tokens SET token_hash = :h WHERE id = :i"),
            {"h": _token_hash, "i": _id},
        )

    # 3) plaintext pryč: token → nullable, pak NULL. UNIQUE constraint na `token`
    #    z 0013 zůstává (v PostgreSQL jsou NULL hodnoty pod UNIQUE navzájem
    #    rozdílné, takže vícenásobné NULL nevadí). Index ix_report_tokens_token
    #    ponecháváme (neškodí; indexuje jen NULL).
    op.alter_column(
        "report_tokens", "token",
        existing_type=sa.String(length=64),
        nullable=True,
    )
    op.execute(sa.text("UPDATE report_tokens SET token = NULL"))


def downgrade() -> None:
    # Plaintext token byl v upgrade nevratně odstraněn → downgrade jen zahodí
    # token_hash (index + sloupec) a `token` ponechá nullable. Aktivní odkazy po
    # downgrade nebudou validovatelné (nutná regenerace) — bezpečný, nevratný stav.
    op.drop_index("ix_report_tokens_token_hash", table_name="report_tokens")
    op.drop_column("report_tokens", "token_hash")
