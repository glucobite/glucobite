"""K7-38 (RUN8, 5. 11. 2026): stehovani musi najit secrety dohledu i tam, kam je ukazuje GB_DOHLED_SECRETS.

Modelova situace (zkouska na Raspberry Pi 3 B+, 4. 11. 2026): zabal.sh napsal "dohled: ne".
K7-20 (Den D) pridal dve vychozi mista (~/.config/glucobite-dashboard a deploy/dohled-secrets).
Vzor compose ale mountuje ``${GB_DOHLED_SECRETS:-./dohled-secrets}`` (README-dohled.md, tabulka
Nastaveni) - kdo si slozku presune jinam a nastavi GB_DOHLED_SECRETS v .env, tomu by zabal.sh
klic / webhook dohledu potichu nepribalil (DK11: chybejici != v poradku).

Po oprave je GB_DOHLED_SECRETS (z prostredi, jinak z .env, ktery cte compose) TRETI misto
a ma prednost - je to presne ta slozka, kterou compose do dohledu mountuje. Relativni cesta
se bere od slozky compose souboru (stejne jako Docker Compose).

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ST = Path(__file__).resolve().parents[1] / "stehovani"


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


def _blok() -> str:
    t = (ST / "spolecne.sh").read_text(encoding="utf-8")
    zac = t.index('GB_DASHBOARD_DIR_VYCHOZI_1=')
    kon = t.index("\nfi\n", t.index('if [ -z "${GB_DASHBOARD_DIR:-}" ]; then')) + len("\nfi\n")
    return t[zac:kon]


def _spust(tmp_path: Path, *, env_radek: str = "", prostredi: str | None = None, compose_env: str | None = None,
           slozky: tuple[str, ...] = ()) -> tuple[str, str, str]:
    home, root = tmp_path / "home", tmp_path / "repo"
    (home / ".config").mkdir(parents=True)
    (root / "deploy").mkdir(parents=True)
    for s in slozky:
        (tmp_path / s).mkdir(parents=True)
    (root / ".env").write_text(f"DB_PASSWORD=x\n{env_radek}\n", encoding="utf-8", newline="\n")
    (root / "deploy" / ".env").write_text("GB_DOHLED_SECRETS=./z-deploy-env\n", encoding="utf-8", newline="\n")
    env = {k: v for k, v in os.environ.items() if k not in ("GB_DASHBOARD_DIR", "GB_DOHLED_SECRETS")}
    if prostredi is not None:
        env["GB_DOHLED_SECRETS"] = prostredi
    ce = compose_env if compose_env is not None else f"{root.as_posix()}/.env"
    skript = (f'GB_ROOT="{root.as_posix()}"\nHOME="{home.as_posix()}"\n'
              f'GB_ENV_FILE="{root.as_posix()}/.env"\nGB_COMPOSE_FILE="{root.as_posix()}/deploy/docker-compose.yml"\n'
              f'GB_COMPOSE_ENV="{ce}"\n{_blok()}\n'
              'echo "$GB_DASHBOARD_DIR|$GB_DASHBOARD_DIR_ZADANA|${GB_DASHBOARD_DIR_POCET:-?}"\n')
    r = subprocess.run([_bash(), "-c", skript], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert not r.stderr.strip(), r.stderr
    vysl, zadana, pocet = r.stdout.strip().splitlines()[-1].split("|")
    assert zadana == "ne"
    return vysl, pocet, root.as_posix()


def test_relativni_cesta_z_env_od_slozky_compose_2026_11_05(tmp_path):
    vysl, pocet, root = _spust(tmp_path, env_radek="GB_DOHLED_SECRETS=./moje-secrety",
                               slozky=("repo/deploy/moje-secrety",))
    assert vysl == f"{root}/deploy/moje-secrety"
    assert pocet == "1"


def test_absolutni_cesta_v_uvozovkach_2026_11_05(tmp_path):
    cil = (tmp_path / "jinde" / "sec").as_posix()
    vysl, pocet, _ = _spust(tmp_path, env_radek=f'GB_DOHLED_SECRETS="{cil}"', slozky=("jinde/sec",))
    assert vysl == cil and pocet == "1"


def test_promenna_prostredi_ma_prednost_pred_env_2026_11_05(tmp_path):
    cil = (tmp_path / "z-prostredi").as_posix()
    vysl, _, _ = _spust(tmp_path, env_radek="GB_DOHLED_SECRETS=./moje-secrety", prostredi=cil,
                        slozky=("z-prostredi", "repo/deploy/moje-secrety"))
    assert vysl == cil


def test_treti_misto_ma_prednost_a_vic_mist_se_hlasi_2026_11_05(tmp_path):
    vysl, pocet, root = _spust(tmp_path, env_radek="GB_DOHLED_SECRETS=./moje-secrety",
                               slozky=("home/.config/glucobite-dashboard", "repo/deploy/moje-secrety"))
    assert vysl == f"{root}/deploy/moje-secrety"
    assert pocet == "2"  # zabal.sh => POZOR "na DVOU mistech"


def test_compose_bez_env_file_cte_env_vedle_compose_2026_11_05(tmp_path):
    vysl, _, root = _spust(tmp_path, compose_env="-", slozky=("repo/deploy/z-deploy-env",))
    assert vysl == f"{root}/deploy/z-deploy-env"


def test_stejna_slozka_jako_vychozi_se_nepocita_dvakrat_2026_11_05(tmp_path):
    vysl, pocet, root = _spust(tmp_path, env_radek="GB_DOHLED_SECRETS=./dohled-secrets",
                               slozky=("repo/deploy/dohled-secrets",))
    assert vysl == f"{root}/deploy/dohled-secrets" and pocet == "1"


def test_bez_gb_dohled_secrets_beze_zmeny_k7_20_2026_11_05(tmp_path):
    vysl, pocet, root = _spust(tmp_path, slozky=("repo/deploy/dohled-secrets",))
    assert vysl == f"{root}/deploy/dohled-secrets" and pocet == "1"
    vysl, pocet, _ = _spust(tmp_path / "b")
    assert vysl.endswith(".config/glucobite-dashboard") and pocet == "0"


def test_zabal_pouziva_pocet_a_zminuje_treti_misto_2026_11_05():
    t = (ST / "zabal.sh").read_text(encoding="utf-8")
    assert "GB_DASHBOARD_DIR_POCET" in t
    nenasel = t.split('varuj "secrety dohledu jsem nenasel', 1)[1].split("\n", 1)[0]
    assert "GB_DOHLED_SECRETS" in nenasel
