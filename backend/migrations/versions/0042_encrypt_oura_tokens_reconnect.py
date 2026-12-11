"""B3 (AUDIT-CODEX-2 2026-07): vynuceni reconnectu Oury po zavedeni sifrovani tokenu.

Oura `access_token` a `refresh_token` se driv ukladaly do DB v plaintextu (na
rozdil od Garminu/Dexcomu, ktere uz Fernet-sifruji). DB leak = cteni citlivych
biometrik (spanek, HRV, SpO2) mimo GlucoBite, dokud plati refresh token.

Nove services.oura_auth_service tokeny Fernet-sifruje (settings.cred_encryption_key)
pred ulozenim a desifruje az tesne pred volanim Oura API. Sloupce zustavaji Text
(ciphertext je delsi), takze ZADNA schema zmena.

Existujici radky jsou ale porad plaintext — desifrovani by na nich vyhodilo
InvalidToken. Nejjednodussi bezpecna cesta: smazat je a nechat uzivatele znovu
autorizovat Ouru (OAuth). Sifrovat stare radky "in place" nema smysl (byly by
zasifrovane az ted, zadny bezpecnostni prinos oproti reconnectu).

DOPAD PO NASAZENI:
  - Uzivatel musi znovu propojit Oura Ring (GET /api/v1/oura/login). Do te doby
    Oura sekce reportu/dashboardu nema nova data; historicka Oura data (sleep,
    readiness, HR, spo2 v samostatnych tabulkach) ZUSTAVAJI, maze se jen token.

Zadna schema zmena. Downgrade = no-op (smazany token nelze obnovit; user re-auth).

Revision ID: 0042
Revises: 0041
Create Date: 2026-07-09
"""
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plaintext Oura tokeny nejsou desifrovatelne novym kodem — smazat, user re-auth.
    op.execute("DELETE FROM oura_tokens")


def downgrade() -> None:
    # Smazany token nelze obnovit; uzivatel znovu propoji Ouru pres OAuth. No-op.
    pass
