"""K7-37 (RUN8, 5. 11. 2026): deploy/README.md krok 10 - zaloha slozky data/ PRES KONTEJNER.

Modelova situace (zkouska na Raspberry Pi 3 B+, 4. 11. 2026): README krok 10 rikal jen
"databaze + slozka data/". Clovek zabalil data/ z hostitele (``tar -czf ... data``) =>
``tar: Permission denied`` - soubory patri uzivateli kontejneru (krok 5: chown glucobite).
Zaloha by byla neuplna (dokumenty, fotky) a clovek by o tom nevedel.

Po oprave README krok 10 dava hotovy prikaz, ktery bali /app/data UVNITR kontejneru backendu
(``exec -T`` - bez terminalu, jinak by se binarni vystup poskodil), kontrolu zalohy a varovani,
proc ne tar z hostitele.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

_DEPLOY = Path(__file__).resolve().parents[1]


def _krok_10() -> str:
    t = (_DEPLOY / "README.md").read_text(encoding="utf-8")
    return t.split("10. 💾", 1)[1].split("\n---", 1)[0]


def test_krok_10_bali_data_pres_kontejner_2026_11_05():
    k = _krok_10()
    prikazy = re.findall(r"```bash\n(.*?)\n\s*```", k, flags=re.S)
    zaloha = [p for p in prikazy if "tar" in p and "/app/data" in p and ">" in p]
    assert zaloha, k
    p = zaloha[0]
    assert "docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite tar" in p
    assert "-C /app/data ." in p


def test_krok_10_kontrola_zalohy_dat_2026_11_05():
    prikazy = re.findall(r"```bash\n(.*?)\n\s*```", _krok_10(), flags=re.S)
    assert any(p.strip().startswith("tar -tzf zaloha-glucobite-data.tar.gz") and "wc -l" in p for p in prikazy)


def test_krok_10_vysvetli_proc_ne_tar_z_hostitele_2026_11_05():
    k = _krok_10()
    assert "Permission denied" in k
    # zadny prikaz nebali data/ primo z hostitele
    for p in re.findall(r"```bash\n(.*?)\n\s*```", k, flags=re.S):
        assert not re.search(r"^\s*(sudo\s+)?tar\s+-c\S*\s+.*\bdata/?(\s|$)", p, flags=re.M), p
