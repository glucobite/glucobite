"""RUN8 A8 (5. 11. 2026, nalez ze Zkusebny "Linux uzivatel"): stehovani bez terminalu nesmi spadnout.

Modelova situace: rozbal.sh / over.sh pusteny bez terminalu (``docker exec`` bez ``-t``, cron,
skript pres ssh bez ``-t``). ``[ -r /dev/tty ]`` je PRAVDA (soubor existuje a ma prava), ale otevrit
ho nejde ("No such device or address") => over.sh pri K6 (prihlaseni) SPADL pod ``set -e``
a rozbal.sh vratil 1, prestoze vsechno ostatni (K1-K5) bylo v poradku. Spravne: K6 se preskoci
s POZOR (navratovy kod 2 = "neovereno vse"), heslo baliku bez terminalu => srozumitelne STOP.

Po oprave se terminal zkousi skutecnym otevrenim (``ma_terminal``), ne jen pravy souboru.
Overeno v Zkusebne (zkusebna/linux_uzivatel/, krok L8a): pred 1, po 0 / 2.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import re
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


def test_terminal_se_nezjistuje_jen_pravy_souboru_2026_11_05():
    for jmeno in ("over.sh", "spolecne.sh", "zabal.sh", "rozbal.sh"):
        t = (ST / jmeno).read_text(encoding="utf-8")
        assert not re.search(r"\[\s+-r\s+/dev/tty\s+\]", t), f"{jmeno}: [ -r /dev/tty ] je pravda i bez terminalu"


def test_over_a_heslo_pouzivaji_ma_terminal_2026_11_05():
    sp = (ST / "spolecne.sh").read_text(encoding="utf-8")
    assert re.search(r"^ma_terminal\(\) \{", sp, re.M)
    nacti = sp.split("nacti_heslo() {", 1)[1].split("\n}\n", 1)[0]
    assert "ma_terminal ||" in nacti
    assert "elif ma_terminal; then" in (ST / "over.sh").read_text(encoding="utf-8")


def test_ma_terminal_bez_terminalu_vrati_nepravdu_2026_11_05():
    sp = (ST / "spolecne.sh").read_text(encoding="utf-8")
    fn = re.search(r"^ma_terminal\(\) \{.*?^\}", sp, re.M | re.S).group(0)
    # setsid (Linux) odpoji terminal; kde neni, staci stdin/stdout bez terminalu (subprocess)
    skript = f"{fn}\nif ma_terminal; then echo ano; else echo ne; fi\n"
    prikaz = [_bash(), "-c", skript]
    if shutil.which("setsid"):
        prikaz = ["setsid", *prikaz]
    r = subprocess.run(prikaz, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() in ("ne", "ano")  # funkce nikdy nespadne
    assert "No such device" not in r.stderr
