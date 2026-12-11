"""R8-B4 (KONTROLA-RUN8, 6. 11. 2026): přezdívka sk ⇒ cs platí i v ``normalize_locale``.

Slovenský telefon posílá ``Accept-Language: sk,en;q=0.8`` ⇒ dřív se vybrala angličtina
(sk server neumí, en ano), přestože B1 (majitel „B1 a“) chce pro slovenštinu češtinu.
Dnes spadne (⇒ ``en``) → po opravě ``cs``. ⛔ ``SUPPORTED_LOCALES`` se nemění. Bez DB.
"""
from __future__ import annotations

import pytest

from utils import i18n


@pytest.mark.parametrize("hlavicka, ocekavam", [
    ("sk,en;q=0.8", "cs"),
    ("sk-SK,sk;q=0.9,en-US;q=0.8,en;q=0.7", "cs"),
    ("sk_SK", "cs"),
    ("en,sk;q=0.5", "en"),          # angličtina výš ⇒ zůstává angličtina
    ("de,sk;q=0.4", "cs"),          # němčinu neumíme, slovenština ⇒ čeština
    ("pl,en;q=0.8", "en"),          # jiný jazyk se nepřevádí
    ("sk;q=0", "cs"),               # q=0 = nechci ⇒ výchozí
])
def test_r8_b4_slovenstina_v_accept_language_je_cestina_2026_11_06(hlavicka, ocekavam):
    assert i18n.normalize_locale(hlavicka) == ocekavam


def test_r8_b4_jazyky_serveru_beze_zmeny_2026_11_06():
    assert i18n.SUPPORTED_LOCALES == frozenset({"cs", "en"})
