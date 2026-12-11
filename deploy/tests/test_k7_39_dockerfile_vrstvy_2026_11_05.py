"""K7-39 (RUN8, 5. 11. 2026): docker/Dockerfile - systemove balicky (apt-get) PRED kodem backendu.

Modelova situace (zkouska na Raspberry Pi 3 B+, 4. 11. 2026): ``apt-get install`` byl az po
``COPY backend/ .`` => kazda zmena jedineho .py zneplatnila vrstvu s balicky a Pi je znovu
stahovalo a instalovalo (~2 min navic pri kazde aktualizaci, na SD karte a Wi-Fi).

Po oprave je v produkcni fazi poradi: uzivatel -> apt-get -> knihovny z deps -> kod backendu.
Obsah obrazu se NEMENI (stejne balicky, stejny uzivatel, CMD, HEALTHCHECK, --workers 1) - hlida to
i porovnani hotovych obrazu ve Zkusebne (cisla v zaverecne zprave RUN8 A6).

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_DOCKERFILE = _REPO / "docker" / "Dockerfile"


def _produkce() -> list[str]:
    t = _DOCKERFILE.read_text(encoding="utf-8")
    blok = t.split("AS production", 1)[1]
    # pokracovani radku (\) spojit, komentare pryc
    blok = re.sub(r"\\\n", " ", blok)
    return [r.strip() for r in blok.splitlines() if r.strip() and not r.strip().startswith("#")]


def _index(radky: list[str], vzor: str) -> int:
    for i, r in enumerate(radky):
        if re.search(vzor, r):
            return i
    raise AssertionError(f"{vzor!r} v produkcni fazi Dockerfile chybi")


def test_apt_get_pred_kodem_backendu_2026_11_05():
    r = _produkce()
    apt = _index(r, r"^RUN apt-get update")
    assert apt < _index(r, r"^COPY backend/ \."), "zmena .py by znovu instalovala systemove balicky"
    assert apt < _index(r, r"^COPY --from=deps /usr/local/lib/python3\.12/site-packages")
    assert apt < _index(r, r"^COPY --from=deps /usr/local/bin")


def test_uzivatel_vznika_pred_apt_get_jako_drive_2026_11_05():
    """UID uzivatele glucobite se nesmi posunout (data na serveru mu patri)."""
    r = _produkce()
    assert _index(r, r"^RUN addgroup --system glucobite && adduser --system --group glucobite") < \
        _index(r, r"^RUN apt-get update")


def test_obsah_obrazu_beze_zmeny_2026_11_05():
    r = _produkce()
    apt = r[_index(r, r"^RUN apt-get update")]
    for balik in ("curl", "libgomp1", "libgobject-2.0-0", "libpango-1.0-0", "libpangocairo-1.0-0", "libcairo2",
                  "libgdk-pixbuf-xlib-2.0-0", "libffi-dev", "shared-mime-info"):
        assert re.search(rf"\s{re.escape(balik)}\s", apt + " "), balik
    assert "--no-install-recommends" in apt and "rm -rf /var/lib/apt/lists/*" in apt
    chown = _index(r, r"^RUN mkdir -p /app/data/uploads /app/logs && chown -R glucobite:glucobite /app")
    assert _index(r, r"^COPY backend/ \.") < chown < _index(r, r"^USER glucobite$")
    assert any(x.startswith("CMD [\"uvicorn\", \"main:app\"") and '"--workers", "1"' in x for x in r)
    assert any(x.startswith("HEALTHCHECK") and "/api/health/live" in x for x in r)
