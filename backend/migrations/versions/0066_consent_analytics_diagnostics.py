"""0066 consent účel ``analytics_diagnostics`` — katalogový text souhlasu

PROČ MIGRACE (a ne „stačí seed skript")
---------------------------------------
Účel sám (enum ``ConsentPurpose``) je kód a migraci nepotřebuje — ``purpose`` je
v DB obyčejný ``String(50)``, žádný PG enum, žádný check constraint. Co migraci
potřebuje, je **katalogový řádek v ``consent_versions``**, protože na něm visí
serverová integrita souhlasu:

  * ``ConsentService._active_version`` bez řádku vrátí ``None`` → grant přijme
    ``version``/``text_hash`` od KLIENTA bez ověření (akceptační test 7 by pro
    tenhle účel neplatil),
  * ``needs_reconsent`` (test 8) by nikdy nezareagoval na změnu textu,
  * ostatních pět účelů řádek dostalo migrací 0045 → stejný vzor, ne výjimka.

Nechat to jen na ``scripts/seed_consent_versions.py`` by znamenalo, že po
``alembic upgrade head`` je DB v jiném stavu podle toho, jestli si někdo
vzpomněl skript spustit. Migrace to dělá deterministicky; skript zůstává
idempotentní nadstavbou (spočítá týž hash a nic nezmění).

**Data-only, idempotentní.** Žádná tabulka, sloupec, index ani constraint se
nemění. Vkládá se JEDEN řádek do ``consent_versions``
(purpose='analytics_diagnostics', version=1, locale='cs', is_active=true) —
a to jen když tam ještě není. Nulový dopad na CGM / alarmy / IOB / bolus.

⚠️ Účel je **opt-in, default VYPNUTO**: migrace ZÁMĚRNĚ nezakládá žádný řádek
v ``user_consents``. Založit ho = někomu udělit souhlas, který nedal.

``text_hash`` = sha256 z ``title + "\\n\\n" + body`` — přesně tak, jak ho počítá
``routers/consents.get_consent_texts`` i ``scripts/seed_consent_versions``.
Text je tady zapsaný natvrdo (kopie ``consent_texts.json``), aby migrace
nezávisela na souboru v image; shodu obou kopií hlídá test
``tests/test_consent_analytics_diagnostics_2026_08.py``.

Revision ID: 0066
Revises: 0065
Create Date: 2026-08-03
"""
import hashlib
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None


PURPOSE = "analytics_diagnostics"
VERSION = 1
LOCALE = "cs"

# ⚠️ MUSÍ být znak po znaku shodné s backend/consent_texts.json (locales.cs).
TITLE = "Automatické hlášení technických chyb aplikace"
BODY = (
    "Když se v aplikaci něco pokazí, smí nám s tímto souhlasem sama odeslat "
    "technický popis té chyby — abychom ji našli a opravili, i když nám ji sám "
    "nenahlásíš. Odesílá se: druh chyby a chybová hláška, výpis místa v kódu "
    "(stack), obrazovka, na které k chybě došlo, adresa a návratový kód "
    "serverového požadavku, verze aplikace, verze systému, model telefonu, kdy "
    "chyba nastala a kolikrát se opakovala. NEODESÍLAJÍ se žádná zdravotní data "
    "— žádné glykémie, sacharidy, jídla, dávky inzulinu, poznámky ani hodnoty ze "
    "senzoru či hodinek. Neposílají se ani hesla, přihlašovací tokeny a sériová "
    "čísla senzoru nebo pera; volný text chybové hlášky se před uložením ještě "
    "filtruje a na serveru leží zašifrovaný. Záznam je připojený k tvému účtu, "
    "abychom ho uměli na tvou žádost smazat, a po 30 dnech se maže sám. Proč to "
    "po tobě chceme: GlucoBite se vyvíjí a chyba, o které nevíme, se neopraví. "
    "Když aplikace v noci spadne, přestane stahovat data ze senzoru nebo se "
    "rozbije po aktualizaci, potřebujeme vidět, co přesně selhalo, na jakém "
    "telefonu a od které verze. U aplikace pro diabetes 1. typu je to zároveň "
    "otázka bezpečnosti: pokud se neukáže upozornění na hypoglykémii, chceme tu "
    "chybu najít dřív, než potká někoho dalšího. Souhlas je dobrovolný a ve "
    "výchozím stavu VYPNUTÝ — dokud ho sám nezapneš, neodesílá se nic. Kdykoli "
    "ho můžeš odvolat v Nastavení → Souhlasy a soukromí dat a odvoláním se "
    "navíc smaže technická diagnostika, kterou už na serveru máme. Aplikace "
    "funguje úplně stejně, ať ho zapneš, nebo ne."
)


def text_hash() -> str:
    """sha256 zobrazeného textu (title + prázdný řádek + body). Bez pepperu —
    text je veřejný, hash slouží k auditu „na jakou verzi kdo kývl"."""
    return hashlib.sha256(f"{TITLE}\n\n{BODY}".strip().encode("utf-8")).hexdigest()


def upgrade() -> None:
    conn = op.get_bind()
    exists = conn.execute(
        sa.text(
            "SELECT 1 FROM consent_versions "
            "WHERE purpose = :p AND version = :v AND locale = :l"
        ),
        {"p": PURPOSE, "v": VERSION, "l": LOCALE},
    ).first()
    if exists:
        # Seed skript už řádek založil (nebo migrace běží podruhé) — nech ho být.
        return
    conn.execute(
        sa.text(
            "INSERT INTO consent_versions "
            "(purpose, version, text_hash, locale, is_active, created_at) "
            "VALUES (:p, :v, :h, :l, true, :now)"
        ),
        {
            "p": PURPOSE,
            "v": VERSION,
            "h": text_hash(),
            "l": LOCALE,
            "now": datetime.now(timezone.utc),
        },
    )


def downgrade() -> None:
    # Smaže JEN katalogový text. ``user_consents`` se NEMAŽOU — rozhodnutí
    # uživatele („nechci sbírat diagnostiku") nesmí zmizet kvůli downgradu
    # schématu; jinak by po návratu nahoru vypadal odmítnutý účel jako
    # „nikdy neřešený" (což je sice taky revoked, ale ztratí se granted_at
    # /revoked_at a auditní stopa). Data v ``app_error_log`` řeší 0065.
    op.get_bind().execute(
        sa.text(
            "DELETE FROM consent_versions "
            "WHERE purpose = :p AND version = :v AND locale = :l"
        ),
        {"p": PURPOSE, "v": VERSION, "l": LOCALE},
    )
