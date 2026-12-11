"""RUN9-OBNOVA + RUN9-ZALOHA-DATA (9. 11. 2026): obnova na NOVY server a denni zaloha data/.

Modelova situace 1 (epocha transakci): server umrel, clovek obnovi databazi ze zalohy
(pg_restore) do NOVEHO PostgreSQL. Obnovene radky si nesou cisla transakci stareho serveru
(napr. 30 000), novy server je teprve na ~1 000. Synchronizace s telefony radi podle techto
cisel => telefon po obnove NEVIDI nic noveho (novy zapis ma cislo 1 001 < kurzor 30 000)
a nove nainstalovany telefon nevidi obnovenou historii (radky jsou "v budoucnosti").
Zmereno ve Zkusebne 9. 11. 2026 (izolovane servery, vymyslena data): bez posunu epochy
novy telefon 0 z 288 glykemii a stary telefon novy zapis nevidi; s posunem 288 / 288 a vidi.
Puvodne posun nedelal ani rozbal.sh (stehovani) - stejna chyba.

Modelova situace 2 (zaloha data/): navody mini PC a NAS zalohovaly automaticky jen databazi
=> po havarii chybi fotky jidel a dokumenty. Novy deploy/stehovani/zaloha.sh zalohuje obe
veci a kazdou zkontroluje (pg_restore -l, tar -tzf); vadna zaloha nikdy nezustane jako "OK".

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1]
ST = DEPLOY / "stehovani"


def _bash() -> str:
    g = shutil.which("git")
    if g:
        for k in (Path(g).parents[1] / "bin" / "bash.exe", Path(g).parents[1] / "usr" / "bin" / "bash.exe"):
            if k.is_file():
                return str(k)
    b = shutil.which("bash")
    if b and "system32" not in b.lower():
        return b
    pytest.fail("bash na stroji neni - test se nesmi tise preskocit")


def _p(cesta: Path) -> str:
    return str(cesta).replace("\\", "/")


# ------------------------------------------------------------------ epocha: logika
_FALESNE = r'''
. "$ST/spolecne.sh"
set +e
db_sql() { local s; s="$(cat)"; case "$s" in *gexec*) echo "$FAKE_MAX" ;; *pg_current_xact_id*) cat "$STAV" ;; esac; }
db_sh() { return 0; }
cekej_db() { return 0; }
dc() {
    local a="$*" n
    echo "dc $a" >> "$DCLOG"
    case "$a" in *pg_resetwal*)
        n="${a##*-e }"; n="${n%% *}"
        [ "${NEMEN:-ne}" = ano ] || echo $(( (n << 32) + 800 )) > "$STAV" ;;
    esac
    return 0
}
( posun_epochu_transakci )
echo "RC=$?"
'''


def _epocha(tmp_path: Path, max_txid: int, ted: int, nemen: bool = False):
    stav = tmp_path / "stav"
    stav.write_text(str(ted), encoding="utf-8")
    dclog = tmp_path / "dc.log"
    dclog.write_text("", encoding="utf-8")
    env = dict(os.environ, ST=_p(ST), STAV=_p(stav), DCLOG=_p(dclog), FAKE_MAX=str(max_txid),
               NEMEN="ano" if nemen else "ne", GB_COMPOSE_FILE=_p(tmp_path / "compose.yml"),
               GB_ENV_FILE=_p(tmp_path / ".env"), HOME=_p(tmp_path))
    r = subprocess.run([_bash(), "-c", _FALESNE], capture_output=True, text=True, env=env, timeout=60)
    rc = int(re.search(r"RC=(\d+)", r.stdout).group(1))
    return rc, r.stdout + r.stderr, dclog.read_text(encoding="utf-8")


def test_epocha_neni_potreba_kdyz_novy_citac_je_vys_2026_11_09(tmp_path):
    rc, out, dc = _epocha(tmp_path, max_txid=700, ted=5000)
    assert rc == 0, out
    assert "pg_resetwal" not in dc
    assert "neni potreba" in out


def test_epocha_se_posune_nad_obnovena_data_2026_11_09(tmp_path):
    rc, out, dc = _epocha(tmp_path, max_txid=30000, ted=900)
    assert rc == 0, out
    assert re.search(r"pg_resetwal glucobite_db -e 1 /var/lib/postgresql/data", dc), dc
    # backend i databaze se pred pg_resetwal zastavi, databaze se pak zase pusti
    radky = dc.splitlines()
    i_reset = next(i for i, r in enumerate(radky) if "pg_resetwal" in r)
    assert any("stop glucobite_db" in r for r in radky[:i_reset])
    assert any("up -d --no-deps glucobite_db" in r for r in radky[i_reset:])


def test_epocha_uz_jednou_posunuta_jde_o_jednu_vys_2026_11_09(tmp_path):
    rc, out, dc = _epocha(tmp_path, max_txid=(1 << 32) + 12345, ted=800)
    assert rc == 0, out
    assert " -e 2 " in dc


def test_epocha_kdyz_posun_nezabere_skonci_chybou_2026_11_09(tmp_path):
    rc, out, dc = _epocha(tmp_path, max_txid=30000, ted=900, nemen=True)
    assert rc != 0
    assert "STOP" in out


def test_pg_resetwal_jen_s_prepinacem_e_2026_11_09():
    for f in DEPLOY.rglob("*.sh"):
        for radek in f.read_text(encoding="utf-8").splitlines():
            if "pg_resetwal" in radek and not radek.lstrip().startswith("#"):
                prep = re.findall(r"\s(-[A-Za-z]|--[a-z-]+)\b", radek.split("pg_resetwal", 1)[1])
                assert set(prep) <= {"-e"}, f"{f.name}: {radek.strip()}"


def _poradi(skript: Path, *kotvy: str) -> None:
    """Kotvy musi byt v kodu (ne v komentari) presne v tomto poradi."""
    kod = "\n".join(r for r in skript.read_text(encoding="utf-8").splitlines() if not r.lstrip().startswith("#"))
    pos = 0
    for k in kotvy:
        i = kod.find(k, pos)
        assert i >= 0, f"{skript.name}: '{k}' chybi nebo neni po predchozim kroku"
        pos = i + len(k)


def test_rozbal_posouva_epochu_po_obnove_a_pred_startem_2026_11_09():
    _poradi(ST / "rozbal.sh", "obnova /app/data selhala", "\nposun_epochu_transakci",
            '--entrypoint alembic "$GB_SVC_BACKEND" upgrade head', "\ndc up -d >/dev/null")


def test_obnova_ze_zalohy_posouva_epochu_po_obnove_a_pred_startem_2026_11_09():
    s = ST / "obnov_ze_zalohy.sh"
    _poradi(s, "pg_restore -U", "obnova /app/data selhala", "\nposun_epochu_transakci",
            '--entrypoint alembic "$GB_SVC_BACKEND" upgrade head', "\ndc up -d >/dev/null")
    t = s.read_text(encoding="utf-8")
    # neprazdna DB bez --prepsat-db => odmitnuti s kodem 10 (nic se nezmeni)
    assert re.search(r"NENI prazdna.*--prepsat-db\.\" 10$", t, re.M)
    # oba tvary archivu data/ (README: obsah "./", starsi zaloha na flashku: slozka "data/")
    assert "-C /app data" in t and "-C /app/data" in t
    # sifrovaci klice se nevyrabeji - jen se kontroluje, ze v .env JSOU
    assert "glucobite.py install" not in t.split("# ====", 2)[-1]
    assert "over.sh" in t and "--bez-manifestu" in t


def test_over_umi_bez_manifestu_2026_11_09():
    t = (ST / "over.sh").read_text(encoding="utf-8")
    assert "--bez-manifestu) BEZ_MANIFESTU=ano" in t
    assert "K3 preskoceno" in t


# ------------------------------------------------------------------ zaloha.sh (falesny docker)
_FALESNY_DOCKER = r'''#!/usr/bin/env bash
# falesny docker pro test zaloha.sh: rozlisuje podle prikazu uvnitr
a="$*"
case "$a" in
  *"pg_dump"*) [ "${FAKE_DUMP_CHYBA:-ne}" = ano ] && exit 1; cat "$FAKE_DUMP" ;;
  *"pg_restore -l"*) h="$(head -c 5)"; [ "$h" = PGDMP ] || exit 1; printf ';\n; Archive\n1; 0 0 TABLE public users glucobite\n2; 0 0 TABLE DATA public users glucobite\n' ;;
  *"tar -czf - -C /app/data ."*) cat "$FAKE_DATA" ;;
  *) exit 0 ;;
esac
'''


def _tgz(soubory: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        d = tarfile.TarInfo("./"); d.type = tarfile.DIRTYPE; t.addfile(d)
        for jmeno, obsah in soubory.items():
            i = tarfile.TarInfo(jmeno); i.size = len(obsah); t.addfile(i, io.BytesIO(obsah))
    return b.getvalue()


def _zaloha(tmp_path: Path, *, data: bytes, dump: bytes = b"PGDMP-vymysleny-dump", extra=(), env_navic=None):
    bin_ = tmp_path / "bin"; bin_.mkdir(exist_ok=True)
    (bin_ / "docker").write_text(_FALESNY_DOCKER, encoding="utf-8", newline="\n")
    (bin_ / "docker").chmod(0o755)
    (tmp_path / "dump.bin").write_bytes(dump)
    (tmp_path / "data.tgz").write_bytes(data)
    koren = tmp_path / "server"; (koren / "deploy").mkdir(parents=True, exist_ok=True)
    (koren / "deploy" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (koren / ".env").write_text("DB_PASSWORD=vymyslene\n", encoding="utf-8")
    cil = tmp_path / "zalohy"
    env = dict(os.environ, GB_ROOT=_p(koren), FAKE_DUMP=_p(tmp_path / "dump.bin"), FAKE_DATA=_p(tmp_path / "data.tgz"),
               HOME=_p(tmp_path))
    env["PATH"] = _p(bin_) + os.pathsep + env["PATH"]
    env.update(env_navic or {})
    prikaz = f'export PATH="{_p(bin_)}:$PATH"; bash "{_p(ST / "zaloha.sh")}" --cil "{_p(cil)}" ' + " ".join(extra)
    r = subprocess.run([_bash(), "-c", prikaz], capture_output=True, text=True, env=env, timeout=120)
    return r.returncode, r.stdout + r.stderr, cil


def test_zaloha_obsahuje_databazi_i_data_a_kontroluje_je_2026_11_09(tmp_path):
    rc, out, cil = _zaloha(tmp_path, data=_tgz({"./uploads/7/12.webp": b"vymyslena fotka", "./erasure_ledger.jsonl": b"{}\n"}))
    assert rc == 0, out
    soubory = sorted(p.name for p in cil.iterdir())
    assert len(soubory) == 2 and soubory[0].endswith(".dump") and soubory[1].endswith(".tar.gz"), soubory
    assert soubory[0].startswith("glucobite-2") and soubory[1].startswith("glucobite-data-")
    assert re.search(r"OK: glucobite-\S+\.dump \(2 polozek\), glucobite-data-\S+\.tar\.gz \(2 polozek\)", out), out
    with tarfile.open(cil / soubory[1]) as t:
        assert "./uploads/7/12.webp" in t.getnames()


def test_zaloha_prazdna_data_neni_ok_a_nic_nenecha_2026_11_09(tmp_path):
    rc, out, cil = _zaloha(tmp_path, data=_tgz({}))
    assert rc == 1, out
    assert "STOP" in out and "data/" in out
    assert not list(cil.glob("glucobite-data-*")) and not list(cil.glob("*.tmp"))


def test_zaloha_poskozeny_archiv_dat_neni_ok_2026_11_09(tmp_path):
    rc, out, cil = _zaloha(tmp_path, data=_tgz({"./a.bin": b"x" * 5000})[:60])
    assert rc == 1, out
    assert not list(cil.glob("glucobite-data-*")) and not list(cil.glob("*.tmp"))


def test_zaloha_necitelny_dump_neni_ok_2026_11_09(tmp_path):
    rc, out, cil = _zaloha(tmp_path, data=_tgz({"./a": b"1"}), dump=b"neni to dump")
    assert rc == 1, out
    assert "databaze" in out
    assert not list(cil.glob("*.dump")) and not list(cil.glob("*.tmp"))


def test_zaloha_na_nepripojeny_disk_nic_nezapise_2026_11_09(tmp_path):
    rc, out, cil = _zaloha(tmp_path, data=_tgz({"./a": b"1"}), extra=(f'--pripojeno "{_p(tmp_path / "flashka")}"',))
    assert rc == 1, out
    assert "neni pripojeny" in out
    assert not cil.exists() or not list(cil.iterdir())


def test_zaloha_nebali_env_2026_11_09():
    t = (ST / "zaloha.sh").read_text(encoding="utf-8")
    kod = "\n".join(r for r in t.splitlines() if not r.lstrip().startswith("#"))
    assert ".env" not in kod.replace("$GB_ENV_FILE", "")
    assert "dc exec -T \"$GB_SVC_BACKEND\" tar -czf - -C /app/data ." in kod


def test_vr4_zaloha_pri_chybe_smaze_jen_vlastni_tmp_2026_11_10(tmp_path):
    """VR-4 (auditor KONTROLA-RUN9): na sdilene slozce NAS nesmi chyba zalohy smazat cizi .tmp."""
    cil = tmp_path / "zalohy"; cil.mkdir()
    (cil / "cizi-program.tmp").write_bytes(b"cizi rozpracovany soubor")
    (cil / "glucobite-stara.tmp").write_bytes(b"neni nase dnesni")
    rc, out, cil = _zaloha(tmp_path, data=_tgz({"./a.bin": b"x" * 5000})[:60])
    assert rc == 1, out
    assert (cil / "cizi-program.tmp").read_bytes() == b"cizi rozpracovany soubor"
    assert (cil / "glucobite-stara.tmp").is_file()
    assert not list(cil.glob("glucobite-2*.tmp")) and not list(cil.glob("glucobite-data-*.tmp"))


def test_vr4_zaloha_nemaze_hvezdickou_2026_11_10():
    t = (ST / "zaloha.sh").read_text(encoding="utf-8")
    kod = "\n".join(r for r in t.splitlines() if not r.lstrip().startswith("#"))
    assert '"$CIL"/*.tmp' not in kod and "*.tmp" not in kod
