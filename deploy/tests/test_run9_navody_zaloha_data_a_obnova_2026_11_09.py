"""RUN9-ZALOHA-DATA + RUN9-OBNOVA (9. 11. 2026): verejne navody - automaticka zaloha i slozky data/
a BFU scenar "server umrel, mam jen zalohu".

Modelova situace: navod pro mini PC (cron) a Synology NAS (Planovac uloh) zalohoval kazdou noc jen
databazi. Po odchodu disku clovek obnovi databazi, ale fotky jidel a dokumenty (slozka data/) jsou
pryc - a o tom, ze se nezalohovaly, nevedel. Navod na obnovu po havarii neexistoval vubec.

Po oprave: vsechny tri navody (mini PC, NAS, Raspberry Pi s flashkou) volaji stejny skript
deploy/stehovani/zaloha.sh (databaze + data/, obojí zkontrolovane), novy navod
docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md vede obnovu skriptem obnov_ze_zalohy.sh (vc. epochy
transakci) a deploy/README.md na nej (a na dalsi navody) odkazuje.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

KOREN = Path(__file__).resolve().parents[2]
SH = KOREN / "docs" / "self-host"


def _t(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _bloky(text: str) -> list[str]:
    return re.findall(r"```(?:bash|text)\n(.*?)\n\s*```", text, flags=re.S)


def test_minipc_cron_zalohuje_i_data_2026_11_09():
    t = _t(SH / "NAVOD-MINIPC-UBUNTU.md")
    cron = [b for b in _bloky(t) if re.match(r"^\s*\d+ \d+ \* \* \* ", b)]
    assert cron, "v navodu chybi radek pro cron"
    assert all("deploy/stehovani/zaloha.sh" in b for b in cron), cron
    assert not any("pg_dump" in b for b in cron), "cron zalohuje jen databazi"


def test_nas_planovac_zalohuje_i_data_2026_11_09():
    t = _t(SH / "NAVOD-SYNOLOGY-NAS.md")
    b = t.split("**B) Záloha", 1)[1].split("## 1️⃣2️⃣", 1)[0]
    ulohy = [x for x in _bloky(b) if x.startswith("cd /volume1/docker/glucobite")]
    assert ulohy and "bash deploy/stehovani/zaloha.sh" in ulohy[0], ulohy
    assert "PATH=/usr/local/bin:$PATH" in ulohy[0]
    assert "glucobite-data-" in b


def test_pi_flashka_pouziva_stejny_skript_2026_11_09():
    t = _t(SH / "NAVOD-ZALOHA-USB-A-SD.md")
    skript = [b for b in _bloky(t) if b.startswith("#!/bin/bash") and "zaloha-usb.sh" in b]
    assert skript, "chybi skript zaloha-usb.sh"
    assert "deploy/stehovani/zaloha.sh" in skript[0] and "--pripojeno /mnt/zaloha-usb" in skript[0]
    assert "NAVOD-OBNOVA-PO-HAVARII.md" in t


def test_navod_obnovy_existuje_a_vede_skriptem_2026_11_09():
    t = _t(SH / "NAVOD-OBNOVA-PO-HAVARII.md")
    prikazy = _bloky(t)
    assert any(p.startswith("bash deploy/stehovani/obnov_ze_zalohy.sh ") for p in prikazy)
    assert any("gpg -d" in p and "umask 077" in p for p in prikazy), ".env ze zalohy klicu s pravy 600"
    assert "glucobite.py install" in t and "Nespouštěj" in t  # varovani: install = nove klice
    assert "epocha" in t.lower() and "pg_resetwal" in t
    # rucni postup: epocha PRED startem backendu
    i_reset = t.index("--entrypoint pg_resetwal glucobite_db -e N")
    i_up = t.index("$C up -d\n", i_reset)
    assert i_reset < i_up
    assert "over.sh --bez-manifestu" in t


def test_navod_obnovy_verejna_pravidla_textu_2026_11_09():
    t = _t(SH / "NAVOD-OBNOVA-PO-HAVARII.md")
    nizko = t.lower()
    assert "aplikace ve vývoji" in nizko and "na vlastní odpovědnost" in nizko
    assert "zdravotnick" not in nizko and "nebezpečí" not in nizko and "certifik" not in nizko.replace("certifikát", "")
    assert set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t)) <= {"lukas@glucobite.app"}
    for radek in t.splitlines():
        if "restore.sh" in radek:
            assert "⛔" in radek, f"restore.sh jen jako zakaz: {radek}"


def test_deploy_readme_odkazuje_na_navody_2026_11_09():
    t = _t(KOREN / "deploy" / "README.md")
    for jmeno in ("NAVOD-OBNOVA-PO-HAVARII.md", "NAVOD-ZAPOMENUTE-HESLO.md", "NAVOD-EMAIL-SMTP.md",
                  "NAVOD-DOHLED-PRUVODCE.md", "NAVOD-RESENI-POTIZI.md", "NAVOD-STEHOVANI-SERVERU.md"):
        assert f"../docs/self-host/{jmeno}" in t, jmeno
    krok10 = t.split("10. 💾", 1)[1].split("\n## ", 1)[0]
    assert "bash deploy/stehovani/zaloha.sh" in krok10
    assert "obnov_ze_zalohy.sh" in krok10 and "epocha" in krok10
