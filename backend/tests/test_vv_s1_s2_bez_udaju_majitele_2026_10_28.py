"""⭐ VV-S1 / VV-S2 (28. 10. 2026) — ⛔ žádné osobní údaje / server majitele jako výchozí hodnoty.

Majitel 28. 10. 2026 doplnil do `.env` na serveru ``CRASH_REPORT_EMAIL_TO``,
``SUPPORT_CONTACT_EMAIL`` a ``PUBLIC_BASE_URL`` ⇒ výchozí hodnoty v kódu se
mohou odstranit („GlucoBite Open": cizí server nesmí posílat pády ani reset
hesla přes účet majitele). Prázdná hodnota = funkce vypnutá + vysvětlení (DK11).

Dnes spadne (výchozí SMTP poskytovatel, osobní e-mail a doména majitele v kódu)
→ po opravě projde.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from tests import _otisky_majitele as om

_BACKEND = Path(__file__).resolve().parents[1]

#: ⭐ F0 A (majitel 3. 11. 2026): jen osolené OTISKY (doména, SMTP poskytovatel,
#: e-mail majitele) — ⛔ hodnoty v testu (`tests/_otisky_majitele.py`).
_VLASTNI_HODNOTY = frozenset({om.DOMENA_ZACATEK, om.SMTP, om.EMAIL_JMENO})


def _kod_bez_komentaru(text: str) -> str:
    """Hrubě: zahodí řádky komentářů a docstringy (trojité uvozovky)."""
    text = re.sub(r'"""[\s\S]*?"""', "", text)
    return "\n".join(
        radek for radek in text.splitlines() if not radek.lstrip().startswith("#")
    )


def test_backend_kod_nema_vychozi_udaje_majitele_2026_10_28():
    nalezy = []
    soubory = list(_BACKEND.glob("*.py"))
    for slozka in ("routers", "services", "repositories", "models", "utils",
                   "tasks", "middleware", "schemas", "scripts"):
        soubory += [p for p in (_BACKEND / slozka).rglob("*.py")
                    if "__pycache__" not in p.parts]
    for soubor in soubory:
        rel = soubor.relative_to(_BACKEND).as_posix()
        kod = _kod_bez_komentaru(soubor.read_text(encoding="utf-8", errors="replace"))
        for i, radek in enumerate(kod.splitlines(), 1):
            nalezene = om.najdi(radek, _VLASTNI_HODNOTY)
            if nalezene:
                # ⛔ do hlášky ne řádek (nesl by hodnotu), jen místo a co to je
                nalezy.append(f"{rel}:{i}: {om.popis(nalezene)}")
    assert nalezy == [], "výchozí údaje majitele v kódu:\n" + "\n".join(nalezy)


def test_vychozi_hodnoty_jsou_prazdne_2026_10_28():
    from config import Settings

    assert Settings.model_fields["support_contact_email"].default == ""
    src_cr = (_BACKEND / "routers" / "crash_report.py").read_text(encoding="utf-8")
    src_pr = (_BACKEND / "routers" / "password_reset.py").read_text(encoding="utf-8")
    for src in (src_cr, src_pr):
        assert 'os.getenv("SMTP_HOST", "")' in src
        assert 'os.getenv("SMTP_FROM", "")' in src
    assert 'os.getenv("CRASH_REPORT_EMAIL_TO", "")' in src_cr
    assert 'os.getenv("PUBLIC_BASE_URL", "")' in src_pr


def test_crash_bez_adresata_je_vypnuto_2026_10_28(monkeypatch):
    import routers.crash_report as cr

    monkeypatch.setattr(cr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(cr, "SMTP_USER", "u@example.test")
    monkeypatch.setattr(cr, "SMTP_PASSWORD", "p")
    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "")
    assert cr.email_nastaven() is False
    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "pady@example.test")
    assert cr.email_nastaven() is True
    monkeypatch.setattr(cr, "SMTP_HOST", "")
    assert cr.email_nastaven() is False


@pytest.mark.asyncio
async def test_crash_endpoint_bez_emailu_rekne_proc_2026_10_28(client, monkeypatch):
    """DK11: 200 (⛔ opakování klienta) + zpráva, že e-mail není nastavený."""
    import routers.crash_report as cr

    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "")

    async def _zakazano(*a, **kw):
        raise AssertionError("bez adresáta se nesmí nic posílat")

    monkeypatch.setattr(cr.aiosmtplib, "send", _zakazano)
    r = await client.post("/api/v1/crash-report", json={"app_version": "1.0", "error": "x"})
    assert r.status_code == 200, r.text
    assert r.json()["message"] == cr.ZPRAVA_BEZ_EMAILU


def test_version_info_crash_report_email_2026_10_28(monkeypatch):
    import routers.crash_report as cr
    from routers import version_info as vi

    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "")
    assert vi.server_modules()["crash_report_email"] is False


def test_reset_bez_public_base_url_jen_kod_a_custom_scheme_2026_10_28(monkeypatch):
    import routers.password_reset as pr

    zachyceno: dict = {}

    async def _fake_send(msg, **kwargs):
        zachyceno["msg"] = msg

    monkeypatch.setattr(pr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(pr, "SMTP_USER", "u@example.test")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "p")
    monkeypatch.setattr(pr, "PUBLIC_BASE_URL", "")
    monkeypatch.setattr(pr.aiosmtplib, "send", _fake_send)
    asyncio.run(pr._send_reset_email("pacient@example.test", "KOD123"))
    body = zachyceno["msg"].get_content()
    assert "https://" not in body          # ⛔ žádný vymyšlený odkaz
    assert "glucobite://reset-password?token=KOD123" in body
    assert "manually" in body and "KOD123" in body


def test_reset_bez_smtp_host_neodesila_2026_10_28(monkeypatch):
    import routers.password_reset as pr

    monkeypatch.setattr(pr, "SMTP_HOST", "")
    monkeypatch.setattr(pr, "SMTP_USER", "u@example.test")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "p")

    async def _zakazano(*a, **kw):
        raise AssertionError("bez SMTP_HOST se nesmí nic posílat")

    monkeypatch.setattr(pr.aiosmtplib, "send", _zakazano)
    assert pr.smtp_nastaveno() is False
    asyncio.run(pr._send_reset_email("pacient@example.test", "KOD123"))


async def test_kontakt_bez_konfigurace_rekne_proc_2026_10_28(monkeypatch):
    from types import SimpleNamespace

    from config import settings
    from routers import app_kontakt

    monkeypatch.setattr(settings, "support_contact_email", "")
    out = await app_kontakt.app_kontakt(_user=SimpleNamespace(id=1))
    assert out.email is None
    assert out.reason == "not_configured"
    assert out.message == "Správce serveru nenastavil kontakt."
