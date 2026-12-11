"""🪤 P3 NEW-INT-01-01 (audit `docs/audit-overeni-2026-10-01/`, 1. 10. 2026) —
diakritika v `OFF_CONTACT` / `OFF_USER_AGENT` shodila hledání v Open Food Facts.

`_bezpecna_hlavicka` pouštěla **latin-1**, ale `httpx` textovou hlavičku kóduje
jako **ASCII** ⇒ `André <…>` prošel kontrolou a požadavek pak spadl ještě před
sítí (hledání i sken EAN přes OFF). Znak mimo latin-1 (`Č`) se naopak tiše
zahodil ⇒ ven šlo „contact not configured" (riziko banu IP u OFF).

⭐ Testy jdou přes **skutečné** sestavení požadavku v `httpx`
(`MockTransport`) — ⛔ ne přes náhradu celého klienta, ta by chybu skryla.

Proti kódu PŘED opravou: padají `test_kontakt_s_diakritikou_projde_skutecnym_httpx`,
`test_cesky_kontakt_se_nezahodi`, `test_off_user_agent_s_diakritikou`,
`test_neplatny_kontakt_hlasi_varovani`; dvě pojistky (`test_ascii_kontakt_beze_zmeny`,
`test_cr_lf_se_dal_odstrani`) procházejí i předtím — hlídají, že oprava nerozbila
platné nastavení.

Statické (bez DB, bez sítě):
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \
        tests/test_off_kontakt_diakritika_2026_10_01.py
"""
from __future__ import annotations

import logging
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from build_info import BACKEND_VERSION  # noqa: E402
from config import settings  # noqa: E402
from services import food_lookup_service as fls  # noqa: E402


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    monkeypatch.setattr(settings, "off_contact", "")
    monkeypatch.setattr(settings, "off_user_agent", "")
    # `raising=False`: proti kódu PŘED opravou atribut neexistuje — ať každý
    # test padá na svém tvrzení, ⛔ ne všechny na fixtuře.
    monkeypatch.setattr(fls, "_ua_neplatne_vypsano", set(), raising=False)
    monkeypatch.setattr(fls, "_ua_varovani_vypsano", False)


async def _posli_jako_off(ua: str) -> list[httpx.Request]:
    """Pošle požadavek skutečným `httpx` klientem (jen paměťový transport)."""
    prijato: list[httpx.Request] = []

    def _obsluha(request: httpx.Request) -> httpx.Response:
        prijato.append(request)
        return httpx.Response(200, json={"products": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_obsluha)) as klient:
        await klient.get(f"{fls.OFF_BASE}/cgi/search.pl", headers={"User-Agent": ua})
    return prijato


async def test_kontakt_s_diakritikou_projde_skutecnym_httpx(monkeypatch):
    """⭐ Původní scénář auditu: `é` ⇒ dřív nula volání a chyba."""
    monkeypatch.setattr(settings, "off_contact", "André <operator@example.test>")
    prijato = await _posli_jako_off(fls.user_agent())
    assert len(prijato) == 1
    assert prijato[0].headers["User-Agent"] == (
        f"GlucoBite/{BACKEND_VERSION} (Andre <operator@example.test>)")


async def test_cesky_kontakt_se_nezahodi(monkeypatch):
    """⭐ `Č` (mimo latin-1) se dřív tiše zahodil ⇒ „contact not configured"."""
    monkeypatch.setattr(settings, "off_contact", "Jiří Čermák <provoz@example.test>")
    prijato = await _posli_jako_off(fls.user_agent())
    assert prijato[0].headers["User-Agent"] == (
        f"GlucoBite/{BACKEND_VERSION} (Jiri Cermak <provoz@example.test>)")


async def test_off_user_agent_s_diakritikou(monkeypatch):
    """Totéž pro celé přebití `OFF_USER_AGENT`."""
    monkeypatch.setattr(settings, "off_user_agent", "GlucoBite/9.9 (Jiří <x@example.test>)")
    prijato = await _posli_jako_off(fls.user_agent())
    assert prijato[0].headers["User-Agent"] == "GlucoBite/9.9 (Jiri <x@example.test>)"


def test_neplatny_kontakt_hlasi_varovani(monkeypatch, caplog):
    """⛔ DK11: nastavený, ale nepoužitelný kontakt nesmí zmizet potichu —
    a log nesmí tvrdit „nastav OFF_CONTACT", když nastavený je.
    ⛔ Hodnota kontaktu do logu nejde."""
    monkeypatch.setattr(settings, "off_contact", "kontakt 🍞")
    with caplog.at_level(logging.WARNING, logger="glucobite.food_lookup"):
        ua = fls.user_agent()
    assert ua.endswith("(contact not configured)")
    zpravy = [r.getMessage() for r in caplog.records]
    assert any("off.user_agent_neplatny_znak" in z and "OFF_CONTACT" in z for z in zpravy)
    assert not any("🍞" in z for z in zpravy)


async def test_ascii_kontakt_beze_zmeny(monkeypatch):
    """Pojistka: platný ASCII kontakt jde ven přesně, jak je nastavený."""
    monkeypatch.setattr(settings, "off_contact", "Provoz GlucoBite <provoz@example.org>")
    prijato = await _posli_jako_off(fls.user_agent())
    assert prijato[0].headers["User-Agent"] == (
        f"GlucoBite/{BACKEND_VERSION} (Provoz GlucoBite <provoz@example.org>)")


async def test_cr_lf_se_dal_odstrani(monkeypatch):
    """Pojistka: vložení další hlavičky přes CR/LF dál nejde."""
    monkeypatch.setattr(settings, "off_contact", "a@example.org\r\nX-Evil: 1")
    prijato = await _posli_jako_off(fls.user_agent())
    assert "X-Evil" not in prijato[0].headers
    assert "\r" not in prijato[0].headers["User-Agent"]
    assert "\n" not in prijato[0].headers["User-Agent"]
