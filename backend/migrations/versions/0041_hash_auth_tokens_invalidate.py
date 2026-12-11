"""B2 (AUDIT-CODEX-2 2026-07): invalidace plaintext refresh + password-reset tokenu.

Refresh tokeny i password-reset tokeny se driv ukladaly do DB jako PLAINTEXT
bearer secrets — DB leak = prevzeti aktivnich session / reset cizich hesel.
Nove se do DB uklada POUZE sha256(token + pepper) otisk (utils.security.hash_token,
pepper = JWT_SECRET_KEY); volajici dal predavaji plaintext, hashovani resi
repository / router vrstva. Sloupce `token` zustavaji beze zmeny (hash 64 hex
znaku se vejde do String(512)/String(128)), takze ZADNA schema zmena.

Existujici radky jsou ale porad plaintext a lookup uz hleda podle otisku ->
byly by fakticky neplatne a jen by matoucne visely v DB. Nejjednodussi bezpecna
cesta: smazat je.

DOPAD PO NASAZENI:
  - VSICHNI uzivatele se musi znovu prihlasit (stare refresh cookie prestanou
    platit; pristi /refresh vrati 401 -> mobil provede re-login).
  - Rozdelane password-reset odkazy prestanou platit — uzivatel si vyzada novy.

Zadna schema zmena. Downgrade = no-op (smazane tokeny nelze obnovit).

Revision ID: 0041
Revises: 0040
Create Date: 2026-07-09
"""
from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plaintext tokeny uz nejsou dohledatelne (lookup hleda podle hashe) — smazat.
    op.execute("DELETE FROM refresh_tokens")
    op.execute("DELETE FROM password_reset_tokens")


def downgrade() -> None:
    # Smazane tokeny nelze obnovit; uzivatele se znovu prihlasi / vyzadaji reset. No-op.
    pass
