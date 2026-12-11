"""RUN8 B1 (5. 11. 2026, majitel „B1 a“): slovenština ⇒ čeština pro texty ze serveru.

Server slovensky neumí (``utils.i18n.SUPPORTED_LOCALES`` = cs / en). Slovenský
telefon dřív posílal do profilu „en“ (anglické reporty / hlášky); nově posílá
„cs“. Kdyby přesto přišlo „sk“ (starší APK, jiný klient), profil ho uloží jako
„cs“ — ⛔ ne None (dřív se zahodilo) a ⛔ ne „en“.

⛔ ``SUPPORTED_LOCALES`` se NEMĚNÍ (GOTCHAS: přidat „sk“ by změnilo fallback
i bolusových hlášek) — mění se jen normalizace hodnoty profilu.
"""
from __future__ import annotations

import pytest

from routers.profile import ProfileUpdateRequest
from utils import i18n


@pytest.mark.parametrize("vstup, ocekavam", [
    ("sk", "cs"), ("SK", "cs"), ("sk_SK", "cs"), ("sk-SK", "cs"), (" sk ", "cs"),
    ("cs", "cs"), ("cs_CZ", "cs"), ("en", "en"), ("en-GB", "en"),
    ("de", None), ("", None), ("   ", None), (None, None),
])
def test_b1_profil_sk_se_ulozi_jako_cs_2026_11_05(vstup, ocekavam):
    assert ProfileUpdateRequest(locale=vstup).locale == ocekavam


def test_b1_pomocnik_jazyka_profilu_2026_11_05():
    assert i18n.jazyk_profilu("sk") == "cs"
    assert i18n.jazyk_profilu("cs") == "cs"
    assert i18n.jazyk_profilu("en_US") == "en"
    assert i18n.jazyk_profilu("pl") is None
    assert i18n.jazyk_profilu(None) is None


def test_b1_server_dal_umi_jen_cs_en_2026_11_05():
    """⛔ slovenština se do katalogů serveru nepřidává (fallback bolusových hlášek)."""
    assert i18n.SUPPORTED_LOCALES == frozenset({"cs", "en"})
    assert i18n.normalize_locale("sk") == "cs"
