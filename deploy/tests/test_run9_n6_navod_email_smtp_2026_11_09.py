"""N6 (RUN9, 9. 11. 2026): navod E-mail serveru (SMTP) pro reset hesla a hlaseni padu.

Modelova situace: BFU zapomene heslo, server bez SMTP e-mail neodesle a nikde neni napsane, co nastavit (0x SMTP v navodech).
Test hlida, ze dokument existuje a splnuje pravidla verejnych textu (veta "aplikace ve vyvoji",
zadna zakazana slova, kontakt jen lukas@glucobite.app, zadne jmeno uzivatele Windows, obrazky existuji)
a ze rika klicove veci: nazvy promennych z .env.example, Seznam / Gmail / vlastni domena, odkaz na reset spravcem.

dnes spadne (soubor neexistuje) -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_NAVOD = _REPO / "docs/self-host/NAVOD-EMAIL-SMTP.md"
_ZAKAZANA = ("zdravotnický prostředek", "nebezpečí", "certifikac")
_KLICOVE = ['SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'CRASH_REPORT_EMAIL_TO', 'NAVOD-ZAPOMENUTE-HESLO.md', '465', 'password_reset.smtp_not_configured', 'smtp.gmail.com']


def _text() -> str:
    assert _NAVOD.is_file(), f"chybi {_NAVOD}"
    return _NAVOD.read_text(encoding="utf-8")


def test_pravidla_verejnych_textu_2026_11_09():
    text = _text()
    assert "aplikace ve vývoji" in text and "na vlastní odpovědnost" in text
    nizko = text.lower()
    assert not [s for s in _ZAKAZANA if s in nizko]
    assert {m.rstrip(".") for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)} - {"lukas@glucobite.app"} <= set()
    assert not re.search(r"[a-z]:[\/]users[\/](?![%<])|/users/(?![%<])", nizko)


def test_obrazky_existuji_2026_11_09():
    text = _text()
    for odkaz in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
        assert (_NAVOD.parent / odkaz).is_file(), odkaz


def test_klicove_veci_2026_11_09():
    text = _text()
    chybi = [k for k in _KLICOVE if k not in text]
    assert not chybi, chybi
