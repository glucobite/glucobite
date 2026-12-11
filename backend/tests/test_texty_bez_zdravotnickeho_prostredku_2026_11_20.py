"""Veřejné texty serveru bez „zdravotnický prostředek“ a „nebezpečí“ (20. 11. 2026, backend 1.56.3).

🗣️ Pravidlo majitele: ve veřejných textech ⛔ nikdy „zdravotnický prostředek“ ani „nebezpečí“;
místo toho styl „GlucoBite je aplikace ve vývoji, používáte ji na vlastní odpovědnost“.

Zpráva pro lékaře větu nevykresluje od D6-7 (5. 10. 2026, hlídá
``test_d6_7_wellness_upozorneni_2026_10_05.py``), ale katalog textů zprávy ji pořád nesl ve dvou
starých klíčích (``report.not_medical_device.v1``,
``report.p3b.they_do_not_replace_clinical_judgement``) — a katalog je zdrojový kód, který jde ven.
Tenhle test hlídá **všechny** hodnoty katalogů (cs i en), nejen vykreslenou zprávu.

dnes spadne → po opravě projde.
"""
from __future__ import annotations

import re

import pytest

from locales import cs, en

_ZAKAZANE_CS = re.compile(r"zdravotnick\w*\s+prost[řr]ed|nebezpe[čc][íi]\b", re.IGNORECASE)
_ZAKAZANE_EN = re.compile(r"medical device", re.IGNORECASE)


def _hodnoty(katalog: dict) -> list[tuple[str, str]]:
    return [(k, v) for k, v in katalog.items() if isinstance(v, str)]


@pytest.mark.parametrize("katalog", ["MESSAGES", "REPORT_TEXTS"])
def test_cesky_katalog_bez_zakazanych_slov(katalog):
    spatne = [k for k, v in _hodnoty(getattr(cs, katalog)) if _ZAKAZANE_CS.search(v)]
    assert spatne == []


@pytest.mark.parametrize("katalog", ["MESSAGES", "REPORT_TEXTS"])
def test_anglicky_katalog_bez_medical_device(katalog):
    spatne = [k for k, v in _hodnoty(getattr(en, katalog)) if _ZAKAZANE_EN.search(v)]
    assert spatne == []


@pytest.mark.parametrize("klic", [
    "report.not_medical_device.v1",
    "report.p3b.they_do_not_replace_clinical_judgement",
])
def test_stare_klice_maji_styl_aplikace_ve_vyvoji(klic):
    assert "GlucoBite je aplikace ve vývoji, používáte ji na vlastní odpovědnost." in cs.REPORT_TEXTS[klic]
    assert "GlucoBite is an app in development; you use it at your own risk." in en.REPORT_TEXTS[klic]
