"""🔴🔴 Testy ⛔ NESMÍ poslat skutečný e-mail — 21. 9. 2026.

⭐⭐ CO SE STALO (⛔ hypotéza, doloženo):
21. 9. ve **13:12** přišly majiteli **čtyři e-maily** s předmětem
*„GlucoBite Crash Report — 1.0"* a tělem:

    App Version: 1.0
    Error: boom
    Stack Trace:

`boom` je testovací řetězec, verze `1.0` ⛔ neexistuje. Odesílatelem byla
**K2 brána** (`docker/run-k2-gate.sh`), která běží **uvnitř produkčního
kontejneru** se skutečným `.env`. `test_consent_acceptance.py:246` volá
`/api/v1/crash-report` a nový odesílač (backend 1.23.0, `aiosmtplib`)
si vzal skutečné `SMTP_*` z prostředí a poštu **doopravdy odeslal**.

⭐⭐ POUČENÍ: starý kód (`smtplib.SMTP("localhost", 25)`) tiše selhával,
takže to ⛔ nikdo nepoznal. **Oprava odesílání tím zároveň otevřela cestu,
po které teď chodí i to, co chodit nemělo.**
⇒ *Když rozsvítíš cestu, podívej se, KDO všechno po ní teď chodí.*

🔒 Dvě vrstvy, obě se tu měří:
1. `tests/conftest.py` maže `SMTP_*` z prostředí (hlavní pojistka);
2. `routers/crash_report.py::bezi_testy()` odmítne odeslat pod pytestem
   (obrana do hloubky — pro runnery, které conftest obejdou).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from routers import crash_report


# ═══════════════════════════════════════════════════════════════════════════
# 1 · VRSTVA 1 — conftest odstřihne poštu z prostředí
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "promenna", ["SMTP_USER", "SMTP_PASSWORD", "SMTP_HOST", "CRASH_REPORT_EMAIL_TO"]
)
def test_conftest_vymazal_smtp_z_prostredi(promenna: str) -> None:
    """⭐ I uvnitř produkčního kontejneru musí být tahle proměnná prázdná.

    ⛔ Přesně tohle 21. 9. chybělo: K2 brána vidí skutečné `.env`.
    """
    assert os.environ.get(promenna, "") == "", (
        f"{promenna} není v testech prázdná ⇒ testy MŮŽOU poslat skutečnou poštu"
    )


def test_conftest_maze_natvrdo_a_ne_setdefault() -> None:
    """🪤 `setdefault` by uvnitř kontejneru hodnotu NECHAL — přesně ten omyl.

    ⭐ Čte se ZDROJ: chování „proměnná je prázdná" by se dalo splnit i náhodou
    (prostě tam nic není), takže samo o sobě ⛔ netvrdí nic o kódu.
    """
    zdroj = (Path(__file__).resolve().parent / "conftest.py").read_text(encoding="utf-8")
    assert 'os.environ[_promenna] = ""' in zdroj, (
        "conftest nemaže SMTP natvrdo ⇒ v produkčním kontejneru hodnoty přežijí"
    )
    # 🪤 PŮVODNĚ tu stálo `"setdefault" not in zdroj[zacatek:zacatek+300]`.
    #    ⛔ Falešně červené: v tom okolí je KOMENTÁŘ, který vysvětluje, proč se
    #    `setdefault` nepoužívá. ⭐⭐ *Detektor, který křičí na správný kód,
    #    se za měsíc vypne — a s ním i ta pravá kontrola.* (Táž chyba jako
    #    brána na české uvozovky, 19. 9.)
    # ✅ Teď se měří PŘESNĚ to, co je vadné: `setdefault` **na té proměnné**.
    assert "os.environ.setdefault(_promenna" not in zdroj, (
        "SMTP se maže přes setdefault ⇒ v kontejneru se skutečná hodnota zachová"
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2 · VRSTVA 2 — kód sám odmítne odeslat pod pytestem
# ═══════════════════════════════════════════════════════════════════════════


def test_kod_pozna_ze_bezi_pod_pytestem() -> None:
    assert crash_report.bezi_testy() is True


def test_smtp_configured_je_pod_pytestem_vzdy_false(monkeypatch: pytest.MonkeyPatch) -> None:
    """⭐⭐ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    Nastavíme SMTP tak, jak ho vidí produkční kontejner — a stejně
    ⛔ nesmí odejít nic.
    """
    monkeypatch.setattr(crash_report, "SMTP_USER", "glucobite@example.test")
    monkeypatch.setattr(crash_report, "SMTP_PASSWORD", "tajne")
    monkeypatch.setattr(crash_report, "CRASH_EMAIL_TO", "provoz@example.test")
    assert crash_report.smtp_configured() is False, (
        "🔴 S plnou SMTP konfigurací by test poslal SKUTEČNÝ e-mail"
    )


@pytest.mark.asyncio
async def test_odeslani_se_pod_pytestem_ani_nepokusi(monkeypatch: pytest.MonkeyPatch) -> None:
    """⛔ Nejen „nepošle" — ⭐ ani se nepokusí spojit.

    Kdyby se pokusil, byl by to pokus o síťové spojení z testu, a to je
    ⛔ vada i tehdy, když spojení selže.
    """
    monkeypatch.setattr(crash_report, "SMTP_USER", "glucobite@example.test")
    monkeypatch.setattr(crash_report, "SMTP_PASSWORD", "tajne")
    monkeypatch.setattr(crash_report, "CRASH_EMAIL_TO", "provoz@example.test")

    pokusy: list[object] = []

    async def _spion(*args: object, **kwargs: object) -> None:
        pokusy.append(args)

    monkeypatch.setattr(crash_report.aiosmtplib, "send", _spion)

    zprava = crash_report.CrashReportRequest(
        error_message="boom", app_version="1.0"
    )
    await crash_report._send_crash_email(zprava)

    assert pokusy == [], (
        "🔴 `aiosmtplib.send` se pod pytestem zavolal ⇒ to je ten e-mail z 13:12"
    )


# ═══════════════════════════════════════════════════════════════════════════
# 3 · ⭐ A PRODUKCE SE TÍM ⛔ NESMÍ ROZBÍT
# ═══════════════════════════════════════════════════════════════════════════


def test_mimo_pytest_se_konfigurace_pořád_respektuje(monkeypatch: pytest.MonkeyPatch) -> None:
    """⛔ Pojistka nesmí vypnout posílání i v provozu.

    ⭐ Simuluje se prostředí bez pytestu — a tam plná konfigurace
    musí dát `True`, jinak bychom opravili spam tím, že jsme rozbili funkci.
    """
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("PYTEST_VERSION", raising=False)
    # ⭐ VV-S1 (28. 10. 2026): SMTP_HOST už nemá výchozí server majitele ⇒
    # „plná konfigurace" ho musí obsahovat (jako `.env` na serveru).
    monkeypatch.setattr(crash_report, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(crash_report, "SMTP_USER", "glucobite@example.test")
    monkeypatch.setattr(crash_report, "SMTP_PASSWORD", "tajne")
    monkeypatch.setattr(crash_report, "CRASH_EMAIL_TO", "provoz@example.test")

    assert crash_report.bezi_testy() is False
    assert crash_report.smtp_configured() is True, (
        "⛔ V provozu se crash report přestal posílat — to je horší než spam"
    )


def test_mimo_pytest_bez_konfigurace_porad_neposila(monkeypatch: pytest.MonkeyPatch) -> None:
    """❔ Chybějící konfigurace zůstává důvodem neposlat — a říct to nahlas."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("PYTEST_VERSION", raising=False)
    monkeypatch.setattr(crash_report, "SMTP_USER", "")
    monkeypatch.setattr(crash_report, "SMTP_PASSWORD", "")
    assert crash_report.smtp_configured() is False
