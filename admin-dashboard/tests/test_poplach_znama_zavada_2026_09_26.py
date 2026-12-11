"""V3-OPRAVY (26. 9. 2026) — text poplachu „potřebuje novou APK" u ⛔ známé závady.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
V3-E (UX01) zavedl verdikt matice ``VERDICT_KNOWN_ISSUE`` (⛔ „známá závada"
— APK < 1.4.0: výpadek sítě může zastavit hypo alarmy bez varování, AUD-02/03/04).
Poplach do HA ale u takové verze dál psal jen „{verze} funguje jen
s omezeními" — slabé a zavádějící (V3-REVIZE L6).

🗣️ Majitel 26. 9. 2026: „ok ty opravy co navrhujes na konci zpravy udelej".
⇒ u ``known_issue`` jasně „⛔ známá závada — …, pošli novou APK";
u ``older_ok`` text beze změny. Počet poplachů se ⛔ nemění (jen text).

    cd admin-dashboard && python -m pytest tests/test_poplach_znama_zavada_2026_09_26.py -q
"""
from __future__ import annotations

import asyncio

from app.versions import APP_COMPATIBILITY, VERDICT_KNOWN_ISSUE, VERDICT_OLDER_OK
from tests.test_stara_apk_poplach_2026_09_24 import (
    _LATEST,
    _Client,
    _Clock,
    _o_apk,
    _pacient,
    _SYNTETICKA_OMEZENA,
    _synteticky_radek_older_ok,  # noqa: F401 — autouse fixture (U12 / D2 A)
    _system_s_apk,
    _watcher,
)

_ZAVADA = next(v for v, e in APP_COMPATIBILITY.items() if e["verdict"] == VERDICT_KNOWN_ISSUE)
_OMEZENA = _SYNTETICKA_OMEZENA  # U12 / D2 A: reálný `older_ok` už v matici není


def _zprava(verze: str) -> str:
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[_pacient("P-dddd44", f"{verze}+1")])
    asyncio.run(_watcher(client, sent, _Clock()).run_cycle())
    apk = _o_apk(sent)
    assert len(apk) == 1, sent  # ⭐ poplach chodí dál (DK5 — nic neztišit)
    return apk[0]["message"]


def test_znama_zavada_rika_zavadu_a_co_s_tim():
    """⭐ Dnes spadne: zpráva u APK se známou závadou říká jen „funguje jen
    s omezeními"."""
    zprava = _zprava(_ZAVADA)
    assert "⛔ známá závada" in zprava, zprava
    assert "pošlete novou APK" in zprava
    assert "funguje jen s omezeními" not in zprava
    assert "P-dddd44" in zprava and _ZAVADA in zprava and _LATEST in zprava
    assert "@" not in zprava and "http" not in zprava


def test_starsi_s_omezenimi_text_beze_zmeny():
    """Pojistka: ``older_ok`` (bez známé závady) dál „funguje jen s omezeními"."""
    zprava = _zprava(_OMEZENA)
    assert "funguje jen s omezeními" in zprava
    assert "známá závada" not in zprava
    assert "pošlete mu APK" in zprava
