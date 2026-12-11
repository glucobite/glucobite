"""🔒 F9 (23. 10. 2026) — darování dat NESMÍ sáhnout na matematiku dávky ani IOB.

🗣️ Pravidlo majitele: *„pravidlo nesahat na matematiku pořád platí. Oprava matematiky,
když je tam chyba, jedině a pouze tehdy, když to já schválím — nikdy sám od sebe!!!"*

Spec F9 §1 (H-1) slibovala otisky chráněných souborů; tady jsou. Otisky = SHA-256
obsahu (konce řádků sjednocené na ``\\n``) ze stavu ``main`` ``a12ed529`` — tedy
PŘED větví F9. ⇒ Kdokoli soubor změní, test spadne a změna musí jít přes výslovné
schválení majitele (pak se otisk vědomě přepíše s datem a citací).

⛔ Tenhle test NEPŘEPISOVAT „aby prošel" bez rozhodnutí majitele.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]

#: cesta relativně k ``backend/`` → SHA-256 (main ``a12ed529``, 23. 10. 2026)
CHRANENE = {
    # ⭐ 31. 10. 2026 (run5, RUN4-TZ TZ-N1 + TZ-N2): vědomě přepsáno — změnil se
    # JEN VSTUP (dny průměru TDD v pásmu pacienta; záložní pásmo úseku ISF
    # `settings.tz`), vzorce beze změny, golden beze změny; majitel doslova
    # „oprav i TZ-N1 … T2-N2 … respektive oprav VSECHNO“.
    # ⭐ 3. 11. 2026 (run6, K-Z133-1): vědomě přepsáno i s `utils/insulin_types.py`
    # — změnil se JEN VSTUP průměru TDD (14 uzavřených místních dnů, nový
    # `uzavrene_dny`), vzorce beze změny, golden čísla beze změny; majitel
    # 3. 11. 2026 doslova „1 -> jednoznacne A“.
    # ⭐ 5. 11. 2026 (Den D, K7-1): vědomě přepsáno — změnil se JEN komentář
    # (docstring: jméno lékaře studie ⇒ „lékařem studie“), AST kódu bez docstringů
    # beze změny, výpočet beze změny; majitel Q1 (2) 4. 11. 2026 doslova „2 -> ano“.
    # ⭐ 10. 12. 2026 (nezávislý audit A-021/A-001): vědomě přepsáno — změnily se
    # JEN komentáře (bez zmínek o úředním posuzování a bez zdravotních údajů
    # majitele), AST kódu bez docstringů beze změny; majitel 10. 12. 2026:
    # zmínky o úředním posuzování nesmí ven nikdy (schváleno v chatu).
    "services/bolus_calculator_service.py": "226dc92bff8199246a5c6181f5dfd9382d887b5b189c15d3d457de6b9ae6ae83",
    "services/isf_service.py": "be3f220598a2b742d580de7331e019397c51fdf14fd308fc9a79af834e6d8e42",
    "services/insulin_service.py": "36462b397e8726696e32e264e92d002490bb8d095706fdaa8b78c6e9c0722626",
    "utils/insulin_types.py": "3c67c3f54daead6979afac71aacd9d5b8660cafe3c96180ce9648c9da0ea6c71",  # run6 K-Z133-1
    # ⭐ 5. 11. 2026 (RUN8 R1): vědomě přepsáno — změnil se JEN VSTUP párování
    # `cgm_value` časové osy IOB (dotaz na glykémie + `is_deleted.is_(False)`:
    # smazaná ruční glykémie B11 není vstup), vzorce IOB beze změny, AST mimo
    # filtr beze změny; majitel 5. 11. 2026 doslova „ano, R1 -> logicky muze se
    # stat ze se nekdo preklpene nebo podobne a zada rucni glykemii -> ale udela
    # to spatne -> logicky pokud smaze -> dela toto vedome -> tim padem neni
    # spravne tu hodnotu dal uvazovat ve vypoctech“.
    "services/iob_service.py": "67de3350809ce2768f0be83dfbfbe0dd15d18259909e359fa3755544d5e81ed3",
    "services/iob_nabeh.py": "b462a9c81be5396c52f800f5d97bb3949882170738e524e0af58b12bde3272db",
    # ⭐ 29. 10. 2026 (run3, b4d21da0): vědomě přepsáno — změnil se JEN text
    # štítku SABLONA_V1_SCHVALIL (jméno ⇒ „provozovatel instance“), hodnoty šablony
    # IOB beze změny; majitel doslova „ten stitek IOB udelej klidne“.
    # ⭐ 6. 11. 2026 (RUN8 DD-20): vědomě přepsáno — změnil se JEN komentář u
    # SABLONA_V1_SCHVALIL (sjednocen s migrací 0101 / K7-27), AST kódu bez
    # docstringů a komentářů beze změny, hodnoty šablony beze změny; majitel
    # 6. 11. 2026 doslova „DD-20 a DD-17 -> neni hotovo? udelej to prosim!“.
    "services/iob_parametry.py": "93d62ddca81e347e391f4d7faf2588200f651b9632bf2052a0a2bc67b3e7e6f1",
}


@pytest.mark.parametrize("cesta", sorted(CHRANENE))
def test_chraneny_soubor_beze_zmeny_2026_10_23(cesta):
    obsah = (_BACKEND / cesta).read_bytes().replace(b"\r\n", b"\n")
    otisk = hashlib.sha256(obsah).hexdigest()
    assert otisk == CHRANENE[cesta], (
        f"🔴 {cesta} se změnil — matematika dávky / IOB je chráněná. "
        "Změna jen s výslovným schválením majitele (pak vědomě přepsat otisk s datem a citací)."
    )


def test_darovani_neimportuje_vypocty_2026_10_23():
    """F9 jen ČTE data z DB — ⛔ žádný import kalkulačky ani IOB výpočtů."""
    zakazane = ("bolus_calculator_service", "iob_service", "isf_service", "insulin_service")
    for soubor in (_BACKEND / "services" / "donation").rglob("*.py"):
        text = soubor.read_text(encoding="utf-8")
        for z in zakazane:
            assert f"import {z}" not in text and f"{z} import" not in text, f"{soubor.name} importuje {z}"
