"""K-G5-1 (24. 10. 2026) — brána testuje novou verzi kódu ve STARÉM prostředí.

Modelová situace: backend 1.46.0 přidal do `requirements.txt` `pyrage==1.4.0`.
Brána G5 ale pouští testy v BĚŽÍCÍM kontejneru 1.45.0 (bez `pyrage`) ⇒ 1 test
`ModuleNotFoundError` a 14 skipů (`importorskip`). Kdyby i ten jeden měl skip,
byla by brána zelená a šifrování balíčků netestované.

Oprava: čistý modul `docker/brana_zavislosti.py` (⛔ síť, jen stdlib) vrátí
řádky `requirements.txt`, které v prostředí NEJSOU splněné; brána
(`docker/_brana-spolecne.sh`) je doinstaluje do DOČASNÉ složky v kopii repa
a pak POZITIVNĚ ověří, že helper vrací prázdno.

Testy si staví vlastní „prostředí" z falešných `*.dist-info` v `tmp_path`
(parametr `cesty`) ⇒ nezávisí na tom, co je nainstalované tady.

Dnes (HEAD 702089ca) padá: modul ani krok v bráně neexistují.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_KOREN = Path(__file__).resolve().parents[2]
_MODUL = _KOREN / "docker" / "brana_zavislosti.py"
_SPOLECNE = _KOREN / "docker" / "_brana-spolecne.sh"
_FULL = _KOREN / "docker" / "run-full-gate.sh"
_K2 = _KOREN / "docker" / "run-k2-gate.sh"


def _bz():
    assert _MODUL.exists(), "⛔ docker/brana_zavislosti.py neexistuje (K-G5-1)"
    spec = importlib.util.spec_from_file_location("brana_zavislosti", _MODUL)
    modul = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(modul)
    return modul


def _dist(koren: Path, jmeno: str, verze: str, adresar: str | None = None) -> None:
    """Falešný nainstalovaný balík: `<jmeno>-<verze>.dist-info/METADATA`."""
    d = koren / (adresar or f"{jmeno}-{verze}.dist-info")
    d.mkdir(parents=True, exist_ok=True)
    (d / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {jmeno}\nVersion: {verze}\n", encoding="utf-8")


def _nesplnene(tmp_path: Path, text: str, balicky: dict[str, str]) -> list[str]:
    env = tmp_path / "env"
    env.mkdir(exist_ok=True)
    for jmeno, verze in balicky.items():
        _dist(env, jmeno, verze)
    return _bz().nesplnene(text.splitlines(), cesty=[str(env)])


# ─── jádro: chybějící balík ───────────────────────────────────────────────

def test_pyrage_chybi_vrati_ho_2026_10_24(tmp_path):
    assert _nesplnene(tmp_path, "fastapi==0.116.2\npyrage==1.4.0\n",
                      {"fastapi": "0.116.2"}) == ["pyrage==1.4.0"]


def test_vse_splnene_prazdne_2026_10_24(tmp_path):
    assert _nesplnene(tmp_path, "fastapi==0.116.2\npyrage==1.4.0\n",
                      {"fastapi": "0.116.2", "pyrage": "1.4.0"}) == []


def test_jina_verze_pri_rovnosti_je_nesplnena_2026_10_24(tmp_path):
    assert _nesplnene(tmp_path, "pyrage==1.4.0", {"pyrage": "1.3.0"}) == ["pyrage==1.4.0"]


# ─── operátory ────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("pozadavek", "nainstalovano", "splneno"),
    [
        ("cryptography>=48.0.1", "48.0.1", True),
        ("cryptography>=48.0.1", "49.0.0", True),
        ("cryptography>=48.0.1", "48.0.0", False),
        ("cryptography>=48.0.1", "48.0.1rc1", False),   # pre-release je PŘED vydáním
        ("scipy<=1.11.0", "1.11.0", True),
        ("scipy<=1.11.0", "1.11.1", False),
        ("scipy>1.11", "1.11.0", False),               # 1.11 == 1.11.0
        ("scipy>1.11", "1.11.1", True),
        ("scipy<2", "1.99", True),
        ("scipy<2", "2.0", False),
        ("x!=1.2.3", "1.2.3", False),
        ("x!=1.2.3", "1.2.4", True),
        ("x~=1.4.2", "1.4.9", True),                   # >=1.4.2, ==1.4.*
        ("x~=1.4.2", "1.5.0", False),
        ("x~=1.4.2", "1.4.1", False),
        ("x~=1.4", "1.9", True),                       # >=1.4, ==1.*
        ("x~=1.4", "2.0", False),
        ("x==1.4.*", "1.4.7", True),
        ("x==1.4.*", "1.5.0", False),
        ("x>=1.0,<2.0", "1.5", True),                  # víc specifikátorů
        ("x>=1.0,<2.0", "2.0", False),
        ("email-validator==2.1.0.post1", "2.1.0.post1", True),
        ("email-validator==2.1.0.post1", "2.1.0", False),
        ("x>=2.1.0", "2.1.0.post1", True),             # post je ZA vydáním
        ("x==1.0", "1.0.0", True),                     # nuly na konci
        ("x==1.0", "1.0+local.7", True),               # lokální část se ignoruje
        ("x>=1.0", "1.0.dev3", False),                 # dev je PŘED vydáním
    ],
)
def test_operatory_2026_10_24(tmp_path, pozadavek, nainstalovano, splneno):
    jmeno = re.match(r"[A-Za-z0-9._-]+", pozadavek).group(0)
    vysledek = _nesplnene(tmp_path, pozadavek, {jmeno: nainstalovano})
    assert (vysledek == []) is splneno, (pozadavek, nainstalovano, vysledek)


def test_bez_verze_staci_ze_balik_je_2026_10_24(tmp_path):
    assert _nesplnene(tmp_path, "tzdata\nchybi\n", {"tzdata": "2024.1"}) == ["chybi"]


# ─── tvar řádků ───────────────────────────────────────────────────────────

def test_extras_se_porovnavaji_podle_zakladniho_balicku_2026_10_24(tmp_path):
    text = "uvicorn[standard]==0.27.1\npython-jose[cryptography]==3.4.0\n"
    assert _nesplnene(tmp_path, text, {"uvicorn": "0.27.1"}) == ["python-jose[cryptography]==3.4.0"]


def test_komentare_a_prazdne_radky_2026_10_24(tmp_path):
    text = (
        "# hlavicka\n\n   \n"
        "pyrage==1.4.0                      # sifrovani balicku F9\n"
        "fastapi==0.116.2  # web\n"
    )
    assert _nesplnene(tmp_path, text, {"fastapi": "0.116.2"}) == ["pyrage==1.4.0"]


@pytest.mark.parametrize(
    ("pozadavek", "dist_jmeno"),
    [
        ("pyrage==1.4.0", "PyRage"),
        ("PyRage==1.4.0", "pyrage"),
        ("python_multipart==0.0.32", "python-multipart"),
        ("python-multipart==0.0.32", "python_multipart"),
        ("zope.interface==6.0", "zope-interface"),
    ],
)
def test_normalizace_jmen_2026_10_24(tmp_path, pozadavek, dist_jmeno):
    verze = pozadavek.split("==")[1]
    assert _nesplnene(tmp_path, pozadavek, {dist_jmeno: verze}) == []


def test_volby_radku_ignoruje_s_varovanim_2026_10_24(tmp_path, capsys):
    text = "-r requirements-serving.txt\n--index-url https://x\n-e .\npyrage==1.4.0\n"
    assert _nesplnene(tmp_path, text, {}) == ["pyrage==1.4.0"]
    err = capsys.readouterr().err
    assert "-r requirements-serving.txt" in err and "--index-url" in err


def test_prvni_nalez_na_ceste_vyhrava_2026_10_24(tmp_path):
    """Dočasná složka brány je v PYTHONPATH PŘED site-packages ⇒ její verze platí."""
    prvni, druha = tmp_path / "zav", tmp_path / "site"
    _dist(prvni, "pyrage", "1.4.0")
    _dist(druha, "pyrage", "1.0.0")
    bz = _bz()
    assert bz.nesplnene(["pyrage==1.4.0"], cesty=[str(prvni), str(druha)]) == []
    assert bz.nesplnene(["pyrage==1.4.0"], cesty=[str(druha), str(prvni)]) == ["pyrage==1.4.0"]


def test_nerozpoznana_verze_je_nesplnena_2026_10_24(tmp_path, capsys):
    """Chybějící ≠ 0: co nejde porovnat, ⛔ nebereme jako splněné."""
    assert _nesplnene(tmp_path, "x>=1.0", {"x": "nejaka-blbost"}) == ["x>=1.0"]
    assert "x" in capsys.readouterr().err


def test_marker_se_preda_pipu_beze_zmeny_2026_10_24(tmp_path):
    assert _nesplnene(tmp_path, 'x==1.0 ; python_version >= "3.8"  # k', {}) == [
        'x==1.0 ; python_version >= "3.8"']


def test_skutecny_requirements_se_da_cely_rozparsovat_2026_10_24(capsys):
    """Každý řádek backend/requirements.txt helper pochopí (žádné varování)."""
    bz = _bz()
    radky = (_KOREN / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    vysledek = bz.nesplnene(radky, cesty=[])   # prázdné prostředí ⇒ chybí všechno
    assert "pyrage==1.4.0" in vysledek
    assert len(vysledek) >= 26
    assert capsys.readouterr().err == ""


# ─── CLI ──────────────────────────────────────────────────────────────────

def test_cli_vypise_nesplnene_a_vidi_pythonpath_2026_10_24(tmp_path):
    """Přesně mechanismus brány: složka na PYTHONPATH se počítá jako nainstalovaná."""
    req = tmp_path / "requirements.txt"
    req.write_text("# k\ngb-falesny-balik==1.0\ngb-neexistujici-balik==1.0  # x\n",
                   encoding="utf-8")
    env_dir = tmp_path / "env"
    _dist(env_dir, "gb_falesny_balik", "1.0")
    env = dict(os.environ, PYTHONPATH=str(env_dir))
    p = subprocess.run([sys.executable, str(_MODUL), str(req)],
                       capture_output=True, text=True, timeout=60, env=env)
    assert p.returncode == 0, p.stderr
    assert p.stdout.splitlines() == ["gb-neexistujici-balik==1.0"]


def test_cli_chybejici_soubor_je_chyba_2026_10_24(tmp_path):
    p = subprocess.run([sys.executable, "-I", str(_MODUL), str(tmp_path / "neni.txt")],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 2


def test_modul_nesaha_na_sit_ani_na_cizi_knihovny_2026_10_24():
    kod = _MODUL.read_text(encoding="utf-8")
    importy = set(re.findall(r"^\s*(?:import|from)\s+([a-zA-Z_][\w.]*)", kod, re.M))
    povolene = {"__future__", "importlib", "importlib.metadata", "re", "sys", "os",
                "typing", "dataclasses", "pathlib"}
    assert importy <= povolene, f"⛔ nepovolené importy: {importy - povolene}"


# ─── krok v bráně (_brana-spolecne.sh) ────────────────────────────────────

def _bez_komentaru(kod: str) -> str:
    return "\n".join(r for r in kod.splitlines() if not r.lstrip().startswith("#"))


def _funkce_sh(kod: str, jmeno: str) -> str:
    """Tělo funkce BEZ řádků komentářů (komentář „⛔ --break-system-packages" ≠ kód)."""
    m = re.search(rf"^{re.escape(jmeno)}\(\) \{{.*?^\}}", kod, re.M | re.S)
    assert m, f"⛔ funkce {jmeno} v _brana-spolecne.sh chybí"
    return _bez_komentaru(m.group(0))


def test_brana_ma_krok_doinstalace_do_docasne_slozky_2026_10_24():
    kod = _SPOLECNE.read_text(encoding="utf-8")
    f = _funkce_sh(kod, "brana_doinstaluj_bezove_zavislosti")
    assert "brana_zavislosti.py" in f and "requirements.txt" in f
    assert "--target" in f and "--no-deps" in f and "--no-cache-dir" in f
    assert ".brana-zavislosti" in f
    assert "--break-system-packages" not in f, "⛔ běhové balíky do systému"
    # pozitivní detekce: druhé volání helperu a tvrdý STOP
    assert f.count("brana_zavislosti.py") >= 2
    assert "exit 2" in f
    assert "Brana docasne doinstalovala" in f


def test_brana_env_ma_docasnou_slozku_za_kopii_backendu_2026_10_24():
    kod = _SPOLECNE.read_text(encoding="utf-8")
    f = _funkce_sh(kod, "brana_env")
    assert "PYTHONPATH=$SRCB:$SRC/.brana-zavislosti" in f


@pytest.mark.parametrize("skript", [_FULL, _K2], ids=lambda p: p.name)
def test_obe_brany_krok_volaji_po_kopii_a_pred_testy_2026_10_24(skript: Path):
    kod = _bez_komentaru(skript.read_text(encoding="utf-8"))
    assert "brana_doinstaluj_bezove_zavislosti" in kod
    assert (kod.index("brana_zkopiruj_repo\n") < kod.index("brana_doinstaluj_bezove_zavislosti")
            < kod.index("python -m pytest"))


@pytest.mark.parametrize(("skript", "kroku"), [(_FULL, 8), (_K2, 7)], ids=["full", "k2"])
def test_pocet_kroku_sedi_2026_10_24(skript: Path, kroku: int):
    assert f"_BRANA_KROKU={kroku}\n" in skript.read_text(encoding="utf-8")


def _bash() -> str | None:
    # ⚠️ Na Windows ⛔ C:\Windows\System32\bash.exe (WSL) — nezná cesty C:\…
    kandidati = [r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")]
    for k in kandidati:
        if k and Path(k).exists():
            return k
    return None


@pytest.mark.skipif(_bash() is None, reason="❔ bash na stroji není")
def test_brana_spolecne_ma_platnou_syntaxi_2026_10_24():
    p = subprocess.run([_bash(), "-n", str(_SPOLECNE)], capture_output=True, text=True,
                       timeout=60)
    assert p.returncode == 0, p.stderr
