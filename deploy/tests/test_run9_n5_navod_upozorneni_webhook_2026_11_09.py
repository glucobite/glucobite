"""N5 (RUN9, 9. 11. 2026): navod Upozorneni dohledu pres webhook (Home Assistant), ntfy jen jako nezkouseno.

Modelova situace: spravce cte na webu 'Home Assistant' a ceka integraci glykemii; webhook bez admin-username/admin-password nikdy nic neposle.
Test hlida, ze navod existuje a splnuje pravidla verejnych textu (veta "aplikace ve vyvoji",
zadna zakazana slova, kontakt jen lukas@glucobite.app, zadne jmeno uzivatele Windows, obrazky existuji)
a ze rika klicove veci: tri soubory, HA webhook, ntfy nezkouseno, zadne glykemie.

dnes spadne (soubor neexistuje) -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_NAVOD = _REPO / "docs/self-host/NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md"
_ZAKAZANA = ("zdravotnický prostředek", "nebezpečí", "certifikac")
_KLICOVE = ['admin-username', 'admin-password', 'ha-webhook-url', 'trigger.json.message', 'nezkoušeno',  # Sestava 1.0.0: bez ❔ (majitel 7. 12.)
            'glykémi', 'GB_DOHLED_ALERTING=true']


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
