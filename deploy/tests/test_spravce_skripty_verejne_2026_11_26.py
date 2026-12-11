"""Majitel 26. 11. 2026 ("skripty a jednoznacne"): skripty pro spravce serveru jsou ve VEREJNE slozce deploy/spravce/
(dřív scripts/ = soukrome, uzivatel na serveru je po git clone nemel). Hlida: ciste ASCII, zadne interni udaje autora,
spousteci prikaz pro Linux v hlavicce, ucet_znovu_aktivovat jen is_active + audit.
"""
import re
from pathlib import Path

_D = Path(__file__).resolve().parents[1] / "spravce"
_STITEK = re.compile(r"P-[0-9a-f]{6}")


def test_skripty_jsou_verejne_ascii_bez_internich_udaju():
    for jmeno in ("ucet_znovu_aktivovat.py", "pacient_pocty_jen_cteni.py"):
        t = (_D / jmeno).read_text(encoding="ascii")
        cesta_autora = "/".join(("", "opt", "docker", "glucobite"))  # nenese ji v textu (export T4)
        for zakazane in (cesta_autora, "Get-Content", "ssh <server>", "@glucobite.app"):
            assert zakazane not in t, (jmeno, zakazane)
        assert f"< deploy/spravce/{jmeno}" in t, jmeno
        # Z-3 (auditor): zadny skutecny stitek P-hhhhhh, jen vzor P-xxxxxx
        assert not _STITEK.findall(t), (jmeno, len(_STITEK.findall(t)))


def test_znovu_aktivovat_meni_jen_is_active():
    t = (_D / "ucet_znovu_aktivovat.py").read_text(encoding="ascii")
    for zakazane in ("hard_delete", ".delete(", "hashed_password", "DROP"):
        assert zakazane not in t, zakazane
    assert "account.reactivated" in t


def test_z3_mutace_skutecny_stitek_spadne():
    """Mutace: text se stitkem tvaru P-1a2b3c musi kontrola chytit, vzor P-xxxxxx ne."""
    assert _STITEK.findall("... python3 - P-1a2b3c < deploy/spravce/x.py")
    assert not _STITEK.findall("... python3 - P-xxxxxx < deploy/spravce/x.py")
