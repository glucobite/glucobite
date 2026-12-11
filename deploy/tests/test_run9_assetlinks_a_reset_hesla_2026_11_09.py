"""RUN9 (9. 11. 2026) - deploy/glucobite.py: assetlinks.json z otisku APK + obal reset-heslo.

1) RUN9-APP-ID (varianta D): vlastni sestaveni APK ma ID ``app.glucobite.k`` + prvnich 12 hex
   znaku SHA-256 otisku podpisoveho certifikatu (mala pismena). assetlinks.json je jedine misto
   serveru zavisle na ID - Android podle nej overi odkaz https://<server>/reset-password a otevre
   ho v aplikaci. Kdyby ID v souboru nesedelo s ID aplikace, odkaz obnovy hesla by se otevrel
   v prohlizeci (tam nejde nic udelat). ``install --otisk-apk`` a ``assetlinks <otisk>`` ho
   sestavi samy; otisk se prijme s dvojteckami i bez; prazdny otisk => preskoceno s vysvetlenim.
2) P1: server bez e-mailu - ``reset-heslo <email>`` je jen obal nad backendem
   (``docker compose ... exec -T glucobite python scripts/reset_heslo.py``); vystup jde rovnou
   do terminalu (nic se nezachytava), spatny vstup => STOP bez spusteni.

dnes spadne (prikazy neexistuji) -> po oprave projde. Jen standardni knihovna + pytest.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent
# Stejny testovaci otisk jako mobil (run9_id_aplikace_o_aplikaci_2026_11_09_test.dart).
_OTISK_HEX = "0123456789abcdef" * 4
_OTISK_DVOJ = ":".join(_OTISK_HEX.upper()[i:i + 2] for i in range(0, 64, 2))
_ID = "app.glucobite.k0123456789ab"


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_run9", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    return tmp_path


def _al(koren: Path) -> dict:
    return json.loads((koren / "deploy" / "nginx" / "public" / "assetlinks.json").read_text(encoding="utf-8"))[0]


# ------------------------------------------------------------------ assetlinks --

@pytest.mark.parametrize("vstup", [
    _OTISK_DVOJ, _OTISK_DVOJ.lower(), _OTISK_HEX, _OTISK_HEX.upper(),
    "SHA256: " + _OTISK_DVOJ, "  " + _OTISK_HEX + "\n",
])
def test_otisk_v_obou_tvarech_2026_11_09(vstup):
    cli = _cli()
    assert cli.normalizuj_otisk(vstup) == _OTISK_DVOJ
    assert cli.id_aplikace_z_otisku(vstup) == _ID


@pytest.mark.parametrize("spatny", ["", "AB:CD", _OTISK_HEX[:-1], _OTISK_HEX + "00", "zz" * 32])
def test_neplatny_otisk_odmitne_2026_11_09(spatny):
    with pytest.raises(ValueError):
        _cli().normalizuj_otisk(spatny)


def test_id_z_otisku_skutecneho_certifikatu_2026_11_09():
    """Definice = SHA-256 DER certifikatu (jako keytool / gradle), prvnich 12 hex malymi."""
    der = b"vymysleny-certifikat-zkusebna-run9"
    otisk = hashlib.sha256(der).hexdigest()
    assert _cli().id_aplikace_z_otisku(otisk.upper()) == "app.glucobite.k" + otisk[:12]


def test_assetlinks_prikaz_sestavi_soubor_2026_11_09(koren, capsys):
    cli = _cli()
    assert cli.main(["--koren", str(koren), "assetlinks", _OTISK_HEX]) == 0
    a = _al(koren)
    assert a["relation"] == ["delegate_permission/common.handle_all_urls"]
    assert a["target"]["namespace"] == "android_app"
    assert a["target"]["package_name"] == _ID
    assert a["target"]["sha256_cert_fingerprints"] == [_OTISK_DVOJ]
    assert _ID in capsys.readouterr().out
    # znovu stejne => OK; jiny otisk bez --prepsat => STOP a soubor beze zmeny
    assert cli.main(["--koren", str(koren), "assetlinks", _OTISK_DVOJ]) == 0
    jiny = "ab" * 32
    assert cli.main(["--koren", str(koren), "assetlinks", jiny]) == 2
    assert _al(koren)["target"]["package_name"] == _ID
    assert cli.main(["--koren", str(koren), "assetlinks", jiny, "--prepsat"]) == 0
    assert _al(koren)["target"]["package_name"] == "app.glucobite.kabababababab"


def test_assetlinks_prazdny_otisk_preskoci_s_vysvetlenim_2026_11_09(koren, capsys):
    cli = _cli()
    assert cli.main(["--koren", str(koren), "assetlinks"]) == 0
    out = capsys.readouterr().out
    assert "PRESKOCENO" in out and "prohlizec" in out and "assetlinks <otisk>" in out
    assert not (koren / "deploy" / "nginx" / "public" / "assetlinks.json").exists()


def test_assetlinks_prepise_zastupny_vzor_bez_prepsat_2026_11_09(koren):
    cil = koren / "deploy" / "nginx" / "public" / "assetlinks.json"
    cil.parent.mkdir(parents=True)
    shutil.copy(_DEPLOY / "assetlinks.json.template", cil)  # kopie vzoru s CHANGE_ME (README krok 4)
    assert _cli().main(["--koren", str(koren), "assetlinks", _OTISK_HEX]) == 0
    assert _al(koren)["target"]["package_name"] == _ID


def test_assetlinks_vyslovne_id_2026_11_09(koren):
    cli = _cli()
    assert cli.main(["--koren", str(koren), "assetlinks", _OTISK_HEX, "--id-aplikace", "org.priklad.moje"]) == 0
    assert _al(koren)["target"]["package_name"] == "org.priklad.moje"
    assert cli.main(["--koren", str(koren), "assetlinks", _OTISK_HEX, "--id-aplikace", "spatne id",
                     "--prepsat"]) == 2


def test_install_s_otiskem_i_bez_2026_11_09(koren, capsys, tmp_path):
    cli = _cli()
    assert cli.main(["--koren", str(koren), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org", "--otisk-apk", _OTISK_DVOJ]) == 0
    assert _al(koren)["target"]["package_name"] == _ID
    assert "ID aplikace " + _ID in capsys.readouterr().out
    # bez otisku: .env vznikne, assetlinks se jen vysvetli
    k2 = tmp_path / "k2"
    k2.mkdir()
    shutil.copy(_REPO / ".env.example", k2 / ".env.example")
    assert cli.main(["--koren", str(k2), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org"]) == 0
    assert (k2 / ".env").is_file()
    assert "PRESKOCENO: assetlinks.json" in capsys.readouterr().out
    assert not (k2 / "deploy" / "nginx" / "public" / "assetlinks.json").exists()


def test_doctor_pozna_nesouhlas_id_a_otisku_2026_11_09(koren, capsys):
    cli = _cli()
    assert cli.main(["--koren", str(koren), "assetlinks", _OTISK_HEX]) == 0
    capsys.readouterr()
    z = cli.Zprava()
    cil = koren / "deploy" / "nginx" / "public" / "assetlinks.json"
    cli._assetlinks_shoda(z, cil)
    assert z.chyby == 0 and "assetlinks.json je platny" in capsys.readouterr().out
    data = json.loads(cil.read_text(encoding="utf-8"))
    data[0]["target"]["package_name"] = "app.glucobite.kffffffffffff"
    cil.write_text(json.dumps(data), encoding="utf-8")
    z = cli.Zprava()
    cli._assetlinks_shoda(z, cil)
    assert z.chyby == 1 and "nesedi s otiskem" in capsys.readouterr().out


def test_nginx_vzor_assetlinks_serviruje_ze_slozky_compose_2026_11_09():
    nginx = (_DEPLOY / "nginx.example.conf").read_text(encoding="utf-8")
    assert re.search(r"location = /\.well-known/assetlinks\.json \{[^}]*alias /etc/nginx/public/assetlinks\.json;"
                     r"[^}]*default_type application/json;", nginx)
    compose = (_DEPLOY / "docker-compose.example.yml").read_text(encoding="utf-8")
    assert "./nginx/public:/etc/nginx/public:ro" in compose
    # tvoje kopie do gitu nejde
    assert "nginx/public/assetlinks.json" in (_DEPLOY / ".gitignore").read_text(encoding="utf-8")


def test_stejna_definice_jako_mobil_2026_11_09():
    """Kdyz je v repu i mobil, predpona a delka otisku se musi shodovat (jinak by se ID rozesla)."""
    gradle = _REPO / "mobile" / "android" / "gradle" / "gb-application-id.gradle"
    if not gradle.is_file():
        pytest.skip("mobil v tomto vyrezu repa neni")
    t = gradle.read_text(encoding="utf-8")
    cli = _cli()
    assert f'def gbIdPredpona = "{cli.ID_PREDPONA}"' in t
    assert f"def gbIdDelkaOtisku = {cli.ID_HEX}" in t


# ------------------------------------------------------------------ reset-heslo --

def test_reset_heslo_je_jen_obal_backendu_2026_11_09(koren, monkeypatch):
    cli = _cli()
    (koren / ".env").write_text("VYMYSLENE=1\n", encoding="utf-8")
    (koren / "deploy").mkdir()
    (koren / "deploy" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    volani = []

    class _R:
        returncode = 0

    def _run(argv, **kw):
        volani.append((argv, kw))
        return _R()

    monkeypatch.setattr(cli.shutil, "which", lambda _n: "/usr/bin/docker")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    assert cli.main(["--koren", str(koren), "reset-heslo", "uzivatel@example.org", "--platnost-minut", "15"]) == 0
    argv, kw = volani[0]
    assert argv[:7] == ["docker", "compose", "-f", "deploy/docker-compose.yml", "--env-file", ".env", "exec"]
    assert argv[7:] == ["-T", "glucobite", "python", "scripts/reset_heslo.py", "uzivatel@example.org",
                        "--platnost-minut", "15"]
    assert kw.get("cwd") == str(koren)
    # vystup (s jednorazovym kodem) jde rovnou do terminalu - nic se nezachytava
    assert "capture_output" not in kw and "stdout" not in kw
    assert (_REPO / "backend" / "scripts" / "reset_heslo.py").is_file() or not (_REPO / "backend").is_dir()


@pytest.mark.parametrize("argv", [
    ["reset-heslo", "neni-email"],
    ["reset-heslo", "u@example.org", "--platnost-minut", "500"],
    ["reset-heslo", "u@example.org", "--platnost-minut", "1"],
])
def test_reset_heslo_spatny_vstup_nic_nespusti_2026_11_09(koren, monkeypatch, capsys, argv):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), *argv]) == 2
    assert "STOP:" in capsys.readouterr().out


def test_reset_heslo_bez_instalace_stop_2026_11_09(koren, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "reset-heslo", "u@example.org"]) == 2
    assert "chybi .env" in capsys.readouterr().out


def test_glucobite_py_ciste_ascii_2026_11_09():
    (_DEPLOY / "glucobite.py").read_bytes().decode("ascii")


def test_navod_zapomenute_heslo_verejny_text_2026_11_09():
    navod = _REPO / "docs" / "self-host" / "NAVOD-ZAPOMENUTE-HESLO.md"
    if not navod.is_file():
        pytest.skip("navody v tomto vyrezu repa nejsou")
    t = navod.read_text(encoding="utf-8")
    for kus in ("python3 deploy/glucobite.py reset-heslo uzivatel@example.org", "--platnost-minut",
                "python3 deploy/glucobite.py assetlinks", "aplikace ve vývoji", "na vlastní odpovědnost",
                "lukas@glucobite.app"):
        assert kus in t, kus
    nizko = t.lower()
    for zakaz in ("zdravot" + "nick", "nebez" + "pe", "certifik" + "ace", "/home/", "c:" + chr(92) + "users"):
        assert zakaz not in nizko, zakaz
    assert set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t)) <= {"lukas@glucobite.app", "uzivatel@example.org"}


def test_r3_reset_heslo_vychozi_platnost_60_minut_2026_11_10(koren, monkeypatch):
    """R3 (majitel 10. 11. 2026 doslova "R3 - platnost 60 minut"): bez --platnost-minut se preda 60."""
    cli = _cli()
    (koren / ".env").write_text("VYMYSLENE=1\n", encoding="utf-8")
    (koren / "deploy").mkdir(exist_ok=True)
    (koren / "deploy" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    volani = []

    class _R:
        returncode = 0

    monkeypatch.setattr(cli.shutil, "which", lambda _n: "/usr/bin/docker")
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: volani.append(argv) or _R())
    assert cli.main(["--koren", str(koren), "reset-heslo", "uzivatel@example.org"]) == 0
    assert volani[0][-2:] == ["--platnost-minut", "60"]


def test_r3_navod_zapomenute_heslo_rika_60_minut_2026_11_10():
    navod = _REPO / "docs" / "self-host" / "NAVOD-ZAPOMENUTE-HESLO.md"
    if not navod.is_file():
        pytest.skip("navody v tomto vyrezu repa nejsou")
    t = navod.read_text(encoding="utf-8")
    assert "**60 minut**" in t and "výchozí 60" in t
    assert "30 minut" not in t and "výchozí 30" not in t
