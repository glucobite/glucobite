# VEREJNA NAHRADA (GENERALKA-1, 19. 11. 2026) - v exportu misto soukromeho originalu.
# Ze seznamu vypusteny testy, ktere export vyrazuje (allowlist-core.txt, blok GENERALKA-1);
# kontrola zbylych beze zmeny. Puvod: tools/export/nahrady-core.toml.
"""🛡️ F0 skupina A (3. 11. 2026) — strážní testy bez údajů majitele (jen otisky).

⭐ Majitel 3. 11. 2026: A „ano" — 8 strážních testů mělo údaje majitele (jméno,
e-mail, doménu, LAN IP, název stroje…) doslova, aby hlídaly jejich návrat.
Teď mají jen osolené otisky z pomocníka ``_otisky_majitele`` (Python ×2, Dart ×1).

Dnes spadne (8 souborů nese hodnoty doslova, pomocník neexistuje) → po opravě
projde. Mutace: podvržená hodnota se otiskem najde (test mechanismu), takže
pojistka dál chytá. ⛔ Žádná hodnota majitele v tomhle souboru.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests import _otisky_majitele as om

REPO = Path(__file__).resolve().parents[2]

STRAZNI = (
    # vracen 19. 11. 2026 (G-2: soukroma kontrola redeploy.sh presunuta do *_soukrome_2026_11_19.py)
    "admin-dashboard/tests/test_vv_d_dohled_bez_adres_majitele_2026_10_29.py",
    "backend/tests/test_run3_be_sdileni_2026_10_29.py",
    "backend/tests/test_u14_backend_zbytky_2026_10_18.py",
    "backend/tests/test_vv_s1_s2_bez_udaju_majitele_2026_10_28.py",
    # vraceny 19. 11. 2026 (APK 1.48.0 - test je verejne bezpecny, G-1 KONTROLA-GENERALKA-1)
    "mobile/test/core/u11_zkusebna_adresa_serveru_2026_10_17_test.dart",
    "mobile/test/presentation/run_po_vlne_mobil_2026_10_28_test.dart",
    "mobile/test/presentation/u4_vykani_data_tema_2026_10_11_test.dart",
)
POMOCNICI = (
    "backend/tests/_otisky_majitele.py",
    "admin-dashboard/tests/_otisky_majitele.py",
    "mobile/test/_otisky_majitele.dart",
)
NOVE_TESTY = (
    "backend/tests/test_f0_strazni_testy_otisky_2026_11_03.py",
    "backend/tests/test_f0_otisky_slabych_tajemstvi_2026_11_03.py",
    "backend/tests/test_f0_darovani_navrh_spravce_z_konfigurace_2026_11_03.py",
    "admin-dashboard/tests/test_f0_d_system_z_konfigurace_2026_11_03.py",
    # vracen 19. 11. 2026 (APK 1.48.0 - verejny rezim, G-1 KONTROLA-GENERALKA-1)
    "mobile/test/l10n/f0_b_novejsi_verze_spravce_serveru_2026_11_03_test.dart",
)
VSECHNY_OTISKY = frozenset(om.POPISKY)


#: K7-34 (Den D, 5. 11. 2026): veřejný klon (glucobite) nemá ``docs/BACKLOG.md`` ani nástroj exportu ⇒
#: tam se ověří opak (sůl opravdu chybí) a mechanismus s vymyšlenou testovací solí — nic se nepřeskakuje.
VEREJNY_KLON = not om.ZNACKA_MASTERU.is_file() and not (REPO / "tools" / "export" / "export.py").is_file()


def test_a_repo_masteru_ma_platnou_sul_2026_11_03():
    """V soukromém repu musí pojistka opravdu běžet (⛔ tichý veřejný režim)."""
    if VEREJNY_KLON:
        assert not om.SUL_SOUBOR.is_file(), "⛔ sůl otisků ve veřejném repu"
        assert om.rezim() == "verejne"
        return
    assert om.ZNACKA_MASTERU.is_file()
    assert om.rezim() == "master"
    assert om.otisk("glucobite-otisky-kontrola") == om.KONTROLA


@pytest.mark.parametrize("rel", STRAZNI + POMOCNICI + NOVE_TESTY)
def test_a_strazni_testy_nenesou_udaje_majitele_2026_11_03(rel):
    soubor = REPO / rel
    assert soubor.is_file(), rel
    nalezene = om.najdi(soubor.read_text(encoding="utf-8"), VSECHNY_OTISKY)
    assert not nalezene, f"{rel}: {om.popis(nalezene)}"


def test_a_mechanismus_najde_podvrzenou_hodnotu_2026_11_03(monkeypatch):
    """Mutace bez skutečné hodnoty: vymyšlený údaj → otisk → nález v textu."""
    if VEREJNY_KLON:
        # vymyšlená testovací sůl jen pro tenhle test (ve veřejném repu žádná skutečná není)
        testovaci = b"testovaci-sul-verejneho-klonu"
        monkeypatch.setattr(om, "_sul", lambda: testovaci)
        monkeypatch.setattr(om, "rezim", lambda: "master")
    vymysleny = "Podvrzeny-Server.Example.TEST"
    o = om.otisk(vymysleny)
    assert o is not None and len(o) == 64
    for text in (f"url = 'https://{vymysleny}:8443/api'", f"x@{vymysleny.upper()}",
                 f"/home/{vymysleny}/data", f"{vymysleny}"):
        assert om.najdi(text, {o}) == {o}, text
    assert om.najdi("https://jiny.example.test", {o}) == set()


def test_a_kousky_mezi_oddelovaci_2026_11_03():
    assert {"a", "a.b", "a.b.c", "b", "b.c", "c"} <= om.kousky("a.b.c")
    assert {"x", "y-z", "y", "z", "x@y-z"} <= om.kousky("X@y-z")
    assert "opt/data" in om.kousky("cd /opt/data/")
    assert "bc" not in om.kousky("abc.d")


def _hex_konstanty(text: str) -> dict[str, str]:
    return dict(re.findall(r"\b([A-Z][A-Z_]+)\s*=\s*['\"]([0-9a-f]{64})['\"]", text))


def test_a_tri_kopie_pomocnika_sedi_2026_11_03():
    py_b = (REPO / POMOCNICI[0]).read_bytes()
    assert (REPO / POMOCNICI[1]).read_bytes() == py_b, "kopie pro dohled se rozešla"
    py = _hex_konstanty(py_b.decode("utf-8"))
    dart_text = (REPO / POMOCNICI[2]).read_text(encoding="utf-8")
    dart = {re.sub(r"(?<!^)([A-Z])", r"_\1", k).upper(): v for k, v in re.findall(
        r"const String (\w+)\s*=\s*\n?\s*'([0-9a-f]{64})'", dart_text)}
    assert len(py) == 12, sorted(py)
    for jmeno, hodnota in py.items():
        dart_jmeno = jmeno
        assert dart.get(dart_jmeno) == hodnota, (jmeno, sorted(dart))
    # stejný algoritmus: sůl + 0x00 + hodnota malými, SHA-256; stejné oddělovače
    assert "sha256.convert([...sul, 0, ...utf8.encode(hodnota.toLowerCase())])" in dart_text
    assert "const String _oddelovace = '.@:/-_';" in dart_text
    assert "tools/export/otisky-majitele-sul.txt" in dart_text
