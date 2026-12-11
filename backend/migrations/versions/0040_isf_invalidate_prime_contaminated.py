"""A4 (AUDIT-CODEX-2 2026-07): invalidace prime-kontaminovaných ISF odhadů.

`isf_service.calculate_isf_from_corrections` dříve NEfiltrovalo `is_prime`,
takže priming dávka ("průtok pera", 0.5-2 U) mohla projít jako "izolovaná
korekce" a zkreslit vypočtený ISF uložený v `isf_estimates`. Tabulka se navíc
v čase HROMADÍ (každý běh zapisuje `date=today`, staré dny se nemažou) a bolus
kalkulačka odhady průměruje přes VŠECHNY řádky uživatele → kontaminace
persistuje i po opravě producenta.

Tato data-only migrace SMAŽE všechny `isf_estimates`. Background `recalc_monitor`
je do 12 h přepočítá už s opravou (is_prime vyloučeno), takže odhady budou čisté.
Dočasně (než se nasbírá >=5 vzorků) použije kalkulačka manuální ISF nebo
Rule-of-100 fallback — bezpečné.

Žádná schema změna. Downgrade = no-op (smazané odhady nelze obnovit; přepočítají
se automaticky).

Revision ID: 0040
Revises: 0039
Create Date: 2026-07-09
"""
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Vyčistí kontaminované odhady; recalc_monitor je přepočítá bez prime dávek.
    op.execute("DELETE FROM isf_estimates")


def downgrade() -> None:
    # Smazané odhady nelze obnovit; přepočítají se automaticky. No-op.
    pass
