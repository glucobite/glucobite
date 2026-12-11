"""Crash report se posílá přes aiosmtplib + SMTP_* (backlog 21. 9. 2026).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Do 21. 9. 2026 šel e-mail s hlášením pádu přes blokující
``smtplib.SMTP("localhost", 25)``. V kontejneru na portu 25 nic neposlouchá,
takže se KAŽDÉ hlášení tiše ztratilo: uživatel dostal 200 „díky", do logu šlo
jen ``crash_report.smtp_unavailable`` a nikomu nic nepřišlo. Konfigurace
``SMTP_*`` (kterou reset hesla používá už od M15) se ignorovala.

Co se tu hlídá:
  1. ``smtplib`` v routeru už není — pošta jde stejnou cestou jako reset hesla.
  2. Bez ``SMTP_USER``/``SMTP_PASSWORD`` se NIC neposílá a do logu jde
     ``crash_report.smtp_not_configured`` (pozitivní detekce: chybějící
     konfigurace musí být vidět, ne se tvářit jako doručeno).
  3. S konfigurací se volá ``aiosmtplib.send`` se SMTP_* parametry a zpráva
     jde na ``CRASH_EMAIL_TO`` od ``SMTP_FROM`` a nese sanitizovaný obsah.
  4. Selhání pošty endpoint NESHODÍ — klient už report odeslal, 200 je
     správná odpověď; chyba se zaloguje jako ``crash_report.email_failed``.

🪤 Router chyby pošty polyká (``except Exception``) — proto kontrolní výjimky
v testech dědí z ``BaseException``, aby je fail-open kód nespolkl a test
opravdu uměl spadnout.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import routers.crash_report as cr

_ROUTER_SRC = Path(cr.__file__).read_text(encoding="utf-8")


class _Recorder:
    """Náhrada za structlog logger — jen zapisuje (úroveň, událost, kwargs)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict]] = []

    def _rec(self, level):
        def _log(event, *args, **kwargs):
            self.events.append((level, event, kwargs))
        return _log

    def __getattr__(self, name):
        if name in {"info", "warning", "error", "exception", "debug"}:
            return self._rec(name)
        raise AttributeError(name)

    def names(self) -> list[str]:
        return [e for _lvl, e, _kw in self.events]


class _SendCalled(BaseException):
    """⛔ BaseException — router má fail-open ``except Exception``."""


def _report(**kw) -> cr.CrashReportRequest:
    d = dict(app_version="1.2.3", platform="android", device="Pixel",
             error="NullPointer", stack_trace="at foo.dart:1", extra="")
    d.update(kw)
    return cr.CrashReportRequest(**d)


# ── 1) žádný smtplib, stejná cesta jako reset hesla ─────────────────────────

def test_router_uz_nepouziva_blokujici_smtplib_na_localhost():
    """Regrese: návrat k ``smtplib.SMTP("localhost", 25)`` = pošta zase do
    prázdna. Musí to být aiosmtplib a SMTP_* z prostředí."""
    assert "import smtplib" not in _ROUTER_SRC
    assert 'SMTP("localhost"' not in _ROUTER_SRC
    assert "aiosmtplib.send(" in _ROUTER_SRC
    for env in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
        assert f'os.getenv("{env}"' in _ROUTER_SRC, f"router nečte {env} z prostředí"


def test_smtp_vychozi_hodnoty_jsou_stejne_jako_u_resetu_hesla():
    """Jeden účet pro odchozí poštu, ne dva: výchozí host/port musí být
    totožné s ``routers/password_reset.py`` (kde SMTP_* už funguje)."""
    import routers.password_reset as pr

    assert cr.SMTP_HOST == pr.SMTP_HOST
    assert cr.SMTP_PORT == pr.SMTP_PORT
    assert cr.SMTP_FROM == pr.SMTP_FROM


# ── 2) bez konfigurace: nic neposílat, ale říct to ──────────────────────────

@pytest.mark.asyncio
async def test_bez_smtp_konfigurace_se_neposila_a_loguje_se(monkeypatch):
    rec = _Recorder()
    monkeypatch.setattr(cr, "logger", rec)
    monkeypatch.setattr(cr, "SMTP_USER", "")
    monkeypatch.setattr(cr, "SMTP_PASSWORD", "")

    async def _forbidden_send(*a, **kw):
        raise _SendCalled("aiosmtplib.send se bez konfigurace volat NESMÍ")

    monkeypatch.setattr(cr.aiosmtplib, "send", _forbidden_send)

    await cr._send_crash_email(_report())

    # důkaz, že log není prázdný, a teprve pak co v něm je / není
    assert rec.events, "bez konfigurace se musí zalogovat, že pošta nešla"
    assert "crash_report.smtp_not_configured" in rec.names()
    assert "crash_report.email_sent" not in rec.names()


# ── 3) s konfigurací: aiosmtplib se SMTP_* parametry ────────────────────────

@pytest.mark.asyncio
async def test_s_konfiguraci_jde_zprava_pres_aiosmtplib_se_smtp_parametry(monkeypatch):
    # 🔴 21. 9. 2026 — pojistka proti odeslání pošty z testů
    # (`crash_report.bezi_testy`) se tu vypíná **vědomě**: tenhle test
    # ověřuje právě ODESLÁNÍ. ⚠️ `aiosmtplib.send` je dál
    # zapíchnutý špionem, takže ⛔ nic po síti neodejde.
    # ⭐ *Pojistku smí vypnout jen ten, kdo ví, proč tam je.*
    monkeypatch.setattr(cr, "bezi_testy", lambda: False)
    rec = _Recorder()
    monkeypatch.setattr(cr, "logger", rec)
    monkeypatch.setattr(cr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(cr, "SMTP_PORT", 4650)
    monkeypatch.setattr(cr, "SMTP_USER", "odesilatel@example.test")
    monkeypatch.setattr(cr, "SMTP_PASSWORD", "tajne-heslo")
    monkeypatch.setattr(cr, "SMTP_FROM", "noreply@example.test")
    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "pady@example.test")

    captured: dict = {}

    async def _fake_send(msg, **kwargs):
        captured["msg"] = msg
        captured["kwargs"] = kwargs

    monkeypatch.setattr(cr.aiosmtplib, "send", _fake_send)

    await cr._send_crash_email(_report(error="Boom <b>x</b>", stack_trace="trace-42"))

    assert captured, "aiosmtplib.send se s konfigurací musí zavolat"
    kw = captured["kwargs"]
    assert kw["hostname"] == "smtp.example.test"
    assert kw["port"] == 4650
    assert kw["username"] == "odesilatel@example.test"
    assert kw["password"] == "tajne-heslo"
    assert kw["use_tls"] is True            # SSL on connect (465) — jako reset hesla
    msg = captured["msg"]
    assert msg["To"] == "pady@example.test"
    assert msg["From"] == "noreply@example.test"
    assert "1.2.3" in msg["Subject"]
    body = msg.get_content()
    assert "Boom <b>x</b>" in body and "trace-42" in body
    assert "crash_report.email_sent" in rec.names()


def test_adresat_jde_z_prostredi_bez_vychozi_adresy_majitele():
    """``CRASH_REPORT_EMAIL_TO`` z .env.

    ⭐ VV-S1 (28. 10. 2026, vědomá změna): dřív fallback na osobní adresu
    majitele; teď ⛔ žádný fallback — prázdné = e-mail s pády vypnutý
    (majitel adresu 28. 10. nastavil v `.env` na serveru). Pokrývá
    `tests/test_vv_s1_s2_bez_udaju_majitele_2026_10_28.py`."""
    assert 'os.getenv("CRASH_REPORT_EMAIL_TO"' in _ROUTER_SRC
    # doména dřívějšího výchozího poskytovatele, složená za běhu (tripwire T12)
    assert ".".join(("seznam", "cz")) not in _ROUTER_SRC


# ── 4) endpoint: selhání pošty = 200 + log, ne 500 ──────────────────────────

@pytest.mark.asyncio
async def test_endpoint_vrati_200_i_kdyz_smtp_selze_a_zaloguje_to(client, monkeypatch):
    # 🔴 21. 9. 2026 — pojistka proti odeslání pošty z testů
    # (`crash_report.bezi_testy`) se tu vypíná **vědomě**: tenhle test
    # ověřuje právě ODESLÁNÍ. ⚠️ `aiosmtplib.send` je dál
    # zapíchnutý špionem, takže ⛔ nic po síti neodejde.
    # ⭐ *Pojistku smí vypnout jen ten, kdo ví, proč tam je.*
    monkeypatch.setattr(cr, "bezi_testy", lambda: False)
    rec = _Recorder()
    monkeypatch.setattr(cr, "logger", rec)
    # ⭐ VV-S1 (28. 10. 2026): host i adresát už nemají výchozí hodnotu majitele.
    monkeypatch.setattr(cr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "pady@example.test")
    monkeypatch.setattr(cr, "SMTP_USER", "u@example.test")
    monkeypatch.setattr(cr, "SMTP_PASSWORD", "p")

    async def _broken_send(msg, **kwargs):
        raise ConnectionRefusedError("SMTP down")

    monkeypatch.setattr(cr.aiosmtplib, "send", _broken_send)

    r = await client.post("/api/v1/crash-report",
                          json={"app_version": "9.9.9", "error": "boom"})
    assert r.status_code == 200, r.text
    assert rec.events, "log je prázdný — selhání pošty se nikam nezapsalo"
    assert "crash_report.email_failed" in rec.names()
    assert "crash_report.email_sent" not in rec.names()


@pytest.mark.asyncio
async def test_endpoint_posle_sanitizovany_report(client, monkeypatch):
    """Celá cesta: POST → aiosmtplib.send dostane zprávu se sanitizovaným
    obsahem (HTML pryč), verze v předmětu."""
    # 🔴 21. 9. 2026 — pojistka proti odeslání pošty z testů
    # (`crash_report.bezi_testy`) se tu vypíná **vědomě**: tenhle test
    # ověřuje právě ODESLÁNÍ. ⚠️ `aiosmtplib.send` je dál
    # zapíchnutý špionem, takže ⛔ nic po síti neodejde.
    # ⭐ *Pojistku smí vypnout jen ten, kdo ví, proč tam je.*
    monkeypatch.setattr(cr, "bezi_testy", lambda: False)
    # ⭐ VV-S1 (28. 10. 2026): host i adresát už nemají výchozí hodnotu majitele.
    monkeypatch.setattr(cr, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(cr, "CRASH_EMAIL_TO", "pady@example.test")
    monkeypatch.setattr(cr, "SMTP_USER", "u@example.test")
    monkeypatch.setattr(cr, "SMTP_PASSWORD", "p")
    captured: dict = {}

    async def _fake_send(msg, **kwargs):
        captured["msg"] = msg

    monkeypatch.setattr(cr.aiosmtplib, "send", _fake_send)

    r = await client.post("/api/v1/crash-report", json={
        "app_version": "7.7.7", "error": "<script>alert(1)</script>chyba",
    })
    assert r.status_code == 200, r.text
    assert "msg" in captured, "endpoint s konfigurací musí poštu odeslat"
    body = captured["msg"].get_content()
    assert "<script>" not in body           # bleach sanitizace zůstala
    assert "chyba" in body
    assert "7.7.7" in captured["msg"]["Subject"]
