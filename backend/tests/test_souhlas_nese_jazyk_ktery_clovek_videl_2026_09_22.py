"""⚖️🔴 DOKLAD O SOUHLASU MUSÍ ŘÍCT, **CO ČLOVĚK VIDĚL** — ⛔ ne co si přál vidět.

═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ 22. 9. 2026
═══════════════════════════════════════════════════════════════════════════

``ConsentService.grant()`` ukládal do ``user_consents.locale`` hodnotu
z **těla požadavku** — tedy jazyk, který si **klient přál**.
``backend/consent_texts.json`` má přitom ⛔ jen ``locales.cs`` ⇒ Slovákovi se
zobrazí **český** právní text (server to od 18. 9. poctivě přiznává polem
``fallback_locale`` v ``/consents/texts``), ⛔ ale v databázi vznikl řádek
*„souhlas udělen v `sk`"* nad **českým** zněním.

⭐⭐ *Souhlas v jazyce, kterému člověk nerozumí, není informovaný souhlas —
a doklad, který o tom jazyce lže, je ⛔ horší než žádný doklad.*

⇒ Od 22. 9. se ukládá **obojí**, do dvou různých sloupců:
  * ``locale``       → co si klient **vyžádal**,
  * ``shown_locale`` → co se člověku **skutečně ukázalo** (migrace 0086).

═══════════════════════════════════════════════════════════════════════════
⛔ CO TENHLE SOUBOR ⛔ NEDĚLÁ
═══════════════════════════════════════════════════════════════════════════

⛔ **Neposuzuje kvalitu ani správnost překladu.** To ⛔ neumí stroj.
⛔ **Netvrdí, že se něco stalo se starými řádky.** Ty mají ``shown_locale``
``NULL`` = ❔ **nevíme**, a ⭐ tak to má zůstat: dohad zapsaný do dokladu
o souhlasu je k nerozeznání od zjištěného faktu.

📎 ``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`` (rozhodnutí 7) ·
``docs/BACKLOG.md`` · migrace ``0086_user_consent_shown_locale.py``
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import pytest_asyncio

from models.user import User
from models.user_consent import UserConsent
from services import consent_katalog as katalog
from services.consent_service import ConsentService
from utils.security import hash_password

_PW = "ConsentLocale123!"
_BACKEND = Path(__file__).resolve().parents[1]
_MIGRACE = (
    _BACKEND / "migrations" / "versions" / "0086_user_consent_shown_locale.py"
)

#: Účel, který text ⭐ **má** (jinak by grant skončil 409 a test by měřil
#: úplně jinou větev, než si myslí).
UCEL = "care_analytics"


# ═══════════════════════════════════════════════════════════════════════════
# 1) ČISTÁ ČÁST — ⛔ bez databáze. ⭐ Rozhodování o jazyku samo o sobě.
# ═══════════════════════════════════════════════════════════════════════════


def test_pouzity_locale_vraci_jazyk_ktery_v_katalogu_OPRAVDU_je():
    """⭐ MĚŘÍ: požádám o jazyk, který katalog **má** ⇒ dostanu **ten**.

    🪤 Bez tohohle by následující test prošel i nad funkcí, která vrací
    ``"cs"`` **vždycky** — a to by bylo zeleně nepravdivé: netvrdila by
    „použil se fallback", tvrdila by „umím jen češtinu".
    """
    data = {"locales": {"cs": {}, "sk": {}}}
    assert katalog.pouzity_locale("sk", data) == "sk"
    assert katalog.pouzity_locale("cs", data) == "cs"


def test_pouzity_locale_prizna_fallback_na_cestinu():
    """⭐ MĚŘÍ: požádám o jazyk, který katalog ⛔ **nemá** ⇒ dostanu ``cs``.

    ⇒ Tohle je ta dnešní skutečnost: katalog má jen ``cs``, appka umí tři
    jazyky. ⛔ Hodnota ``sk`` se sem ⛔ nesmí propsat — jinak se do dokladu
    zapíše jazyk, který člověk ⛔ nikdy neviděl.
    """
    data = {"locales": {"cs": {}}}
    assert katalog.pouzity_locale("sk", data) == "cs"
    assert katalog.pouzity_locale("en", data) == "cs"
    assert katalog.pouzity_locale(None, data) == "cs"


def test_pouzity_locale_se_shoduje_s_tim_co_dela_vyber_textu():
    """🔴 MĚŘÍ: ⛔ **dvě cesty, jedna odpověď.**

    ⭐⭐ *Číslo (ani jazyk), které někde žije podruhé, se dřív nebo později
    rozejde.* ``_polozka`` vybírá **text**, ``pouzity_locale`` vybírá
    **jméno jazyka**, který se u toho textu zapíše do dokladu.
    ⇒ Kdyby se rozešly, doklad by tvrdil jiný jazyk, než jaký si člověk
    přečetl — ⛔ a ⛔ nic by to neohlásilo.
    """
    data = {
        "locales": {
            "cs": {UCEL: {"title": "CZ", "body": "české znění"}},
            "sk": {UCEL: {"title": "SK", "body": "slovenské znenie"}},
        }
    }
    for zadany in ("cs", "sk", "en", None):
        vybrany = katalog.pouzity_locale(zadany, data)
        # ⭐ Text, který by člověk doopravdy dostal…
        polozka = katalog._polozka(data, UCEL, zadany or "cs")
        # …a text z jazyka, který si zapíšeme do dokladu. ⛔ Musí to být TÝŽ.
        assert polozka is data["locales"][vybrany][UCEL], (
            f"⛔ Pro požadavek {zadany!r} se zapíše jazyk {vybrany!r}, "
            "ale text přijde z jiného. ⇒ Doklad by lhal."
        )


def test_migrace_0086_je_aditivni_nullable_a_bez_backfillu():
    """⚠️ MĚŘÍ: migrace ⛔ **nesahá na existující řádky**.

    🔴 Stará data ❔ **nevíme** — a dohad (``UPDATE … SET shown_locale='cs'``)
    by v dokladu o souhlasu vypadal úplně stejně jako zjištěný fakt.
    ⇒ Tenhle test padne, kdyby někdo backfill „pro pořádek" doplnil.
    """
    cely = _MIGRACE.read_text(encoding="utf-8")
    # 🪤 ⛔ Hledá se ⛔ JEN ve **spustitelné části**, ⛔ ne v hlavičce:
    # docstring té migrace slovo „UPDATE" schválně obsahuje — vysvětluje,
    # proč se backfill ⛔ NEDĚLÁ. ⭐ Test, který by spadl na vysvětlení,
    # by nutil vysvětlení smazat.
    _, _, zdroj = cely.partition("from alembic import op")
    assert zdroj, "⛔ Migrace nemá spustitelnou část — test měří prázdno."
    assert "nullable=True" in zdroj, "⛔ Sloupec musí být nullable."
    assert "op.add_column" in zdroj
    for zakazane in ("op.execute", "UPDATE ", "server_default"):
        assert zakazane not in zdroj, (
            f"⛔ Migrace 0086 obsahuje {zakazane!r}. ⭐ Má být čistě "
            "aditivní: ⛔ žádný backfill, ⛔ žádný default — ❔ stará data "
            "prostě nevíme."
        )
    assert re.search(r'down_revision\s*=\s*"0085"', zdroj), (
        "⛔ Migrace se musí řadit za 0085, jinak Alembic dostane dvě hlavy."
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2) PŘES DATABÁZI — ⭐ co se doopravdy uloží.
# ═══════════════════════════════════════════════════════════════════════════


@pytest_asyncio.fixture
async def uzivatel(db) -> User:
    u = User(
        email="consent_locale@glucobite.local",
        username="consent_locale",
        hashed_password=hash_password(_PW),
        is_active=True,
        is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _radek(db, user_id: int, purpose: str = UCEL) -> UserConsent:
    from sqlalchemy import select

    return (
        await db.execute(
            select(UserConsent).where(
                UserConsent.user_id == user_id, UserConsent.purpose == purpose
            )
        )
    ).scalar_one()


async def test_grant_ulozi_jazyk_ktery_se_OPRAVDU_zobrazil(db, uzivatel):
    """🔴🔴 TA CHYBA: klient si řekne o ``sk``, katalog má jen ``cs``.

    ⭐ MĚŘÍ, že v databázi vznikne doklad *„četl `cs`"* — ⛔ ne *„souhlas
    v `sk`"* nad českým textem.
    ⚠️ Zároveň se ⛔ **nesmí ztratit**, o co klient požádal: rozdíl těch dvou
    sloupců je měřitelný důkaz, že appka mluví jazykem, který server neumí.
    """
    await ConsentService(db).grant(
        uzivatel.id, UCEL, locale="sk", source="test"
    )
    row = await _radek(db, uzivatel.id)

    assert row.shown_locale == "cs", (
        "🔴 Doklad o souhlasu nese jiný jazyk, než jaký člověk četl. "
        f"shown_locale={row.shown_locale!r}, katalog má "
        f"{sorted((katalog.nacti_katalog() or {}).get('locales', {}))}."
    )
    assert row.locale == "sk", (
        "⛔ Požadovaný jazyk se ⛔ nesmí přepsat — bez něj se ⛔ nedá "
        "doložit, že appka mluví jazykem, který server neumí."
    )


async def test_grant_v_cestine_ulozi_cestinu_do_obou(db, uzivatel):
    """⭐ MĚŘÍ: u běžného českého souhlasu se ⛔ nic nemění.

    🪤 Bez tohohle by test výš prošel i nad kódem, který do ``shown_locale``
    píše ``"cs"`` **natvrdo** — tedy nad funkcí, která ⛔ nic nerozhoduje.
    """
    await ConsentService(db).grant(
        uzivatel.id, UCEL, locale="cs", source="test"
    )
    row = await _radek(db, uzivatel.id)
    assert (row.locale, row.shown_locale) == ("cs", "cs")


async def test_stary_radek_zustane_NEVIME(db, uzivatel):
    """❔ MĚŘÍ: řádek, který vznikl před 0086, se ⛔ **nedoplňuje domněnkou**.

    ⭐⭐ *Naměřená hodnota je VÝSLEDEK; chybějící údaj je NEZNALOST.*
    ⇒ ``NULL`` musí zůstat ``NULL``, dokud člověk souhlas znovu neudělí.
    ⚠️ ⛔ Odvolání ⛔ **není** nové zobrazení textu ⇒ ⛔ nesmí nic dopsat.
    """
    db.add(
        UserConsent(
            user_id=uzivatel.id,
            purpose=UCEL,
            status="granted",
            consent_version=4,
            locale="sk",
            shown_locale=None,  # ❔ jako by řádek vznikl před 22. 9. 2026
        )
    )
    await db.flush()

    await ConsentService(db).revoke(uzivatel.id, UCEL, source="test")
    row = await _radek(db, uzivatel.id)

    assert row.status == "revoked"
    assert row.shown_locale is None, (
        "⛔ Odvolání ⛔ nesmí doplnit jazyk, který nikdo nezjistil — "
        "❔ nevíme se ⛔ nesmí tiše změnit na „cs\"."
    )


async def test_odpoved_serveru_nese_oba_jazyky(client, db, uzivatel):
    """⭐ MĚŘÍ, že se ten doklad dá i **přečíst zvenčí** (dohled, export).

    🪤 Údaj, který je jen v databázi a ⛔ nikam nevede, se u kontroly
    ⛔ nedohledá — a přesně proto se tenhle sloupec zaváděl.
    """
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": uzivatel.email, "password": _PW},
    )
    assert r.status_code == 200, r.text
    hlavicky = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = await client.post(
        "/api/v1/consents",
        json={"purpose": UCEL, "locale": "sk"},
        headers=hlavicky,
    )
    assert r.status_code == 200, r.text
    assert r.json()["shown_locale"] == "cs"
    assert r.json()["locale"] == "sk"

    r = await client.get("/api/v1/consents", headers=hlavicky)
    assert r.status_code == 200, r.text
    polozka = next(
        c for c in r.json()["consents"] if c["purpose"] == UCEL
    )
    assert polozka["shown_locale"] == "cs", (
        "⛔ Stav souhlasů neříká, v jakém jazyce ho člověk viděl."
    )


async def test_auditni_stopa_nese_oba_jazyky(db, uzivatel):
    """⚖️ MĚŘÍ: i ``audit_logs`` unese otázku „⛔ proč se ty dva liší?".

    ⭐ ``user_consents`` drží **aktuální stav** (grant/revoke ho přepisují
    in-place) — historie žije ⛔ jen v auditu. Kdyby v něm zobrazený jazyk
    chyběl, u starších souhlasů se ⛔ už nikdy nedohledá.
    """
    from sqlalchemy import select

    from models.audit_log import AuditLog

    await ConsentService(db).grant(
        uzivatel.id, UCEL, locale="sk", source="test"
    )
    zaznam = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.action == "consent.granted")
            .order_by(AuditLog.id.desc())
        )
    ).scalars().first()
    assert zaznam is not None, "⛔ Grant se nezapsal do auditu."
    assert zaznam.new_value.get("shown_locale") == "cs"
    assert zaznam.new_value.get("locale") == "sk"


@pytest.mark.parametrize("zadany", ["sk", "en", "cs", None])
async def test_shown_locale_je_VZDY_jazyk_ktery_katalog_ma(
    db, uzivatel, zadany
):
    """⭐ POZITIVNÍ DETEKCE: ⛔ do dokladu se ⛔ **nikdy** nedostane jazyk,
    který katalog ⛔ nemá — ať klient pošle cokoli.

    ⚠️ Seznam jazyků se bere **z katalogu**, ⛔ ne natvrdo z testu: až
    přibude ``sk``, tenhle test ⭐ sám začne měřit novou skutečnost.
    """
    data = katalog.nacti_katalog() or {}
    dostupne = set(data.get("locales", {}))
    assert dostupne, "⛔ Katalog nejde přečíst — test by měřil prázdno."

    await ConsentService(db).grant(
        uzivatel.id, UCEL, locale=zadany, source="test"
    )
    row = await _radek(db, uzivatel.id)
    assert row.shown_locale in dostupne, (
        f"⛔ Doklad tvrdí jazyk {row.shown_locale!r}, který katalog nemá "
        f"({sorted(dostupne)}) ⇒ text v něm člověk ⛔ vidět nemohl."
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
