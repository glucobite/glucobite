"""B-7 (BACKLOG KONTROLA-VLNA, 3. 11. 2026): kontrakt darovani zmenil ``meta.conversion_factor``
``const`` 18.0182 -> 18.0 (``10c4a4e3``, 27. 10.) BEZ nove ``FORMAT_VERSION`` (zustala 1.1.0 z 25. 10.).

Zmena povinne hodnoty v kontraktu = nova minor verze formatu, aby slo balicky 1.1.0 (18.0182) a 1.2.0 (18.0)
rozlisit. ⛔ Zadny skutecny balicek 1.1.0 nikdy neodesel (``DONATION_ENABLED=false``, prazdni prijemci).
Dnes spadne (1.1.0) -> po zvyseni na 1.2.0 projde. Major zustava 1 (importer ``vyzkum`` prijme 1.x).
"""
from __future__ import annotations

import json
from pathlib import Path

from services.donation import FORMAT_VERSION
from services.glucose_stats import MGDL_PER_MMOL

KONTRAKTY = Path(__file__).resolve().parents[1] / "contracts" / "donation" / "v1"


def test_format_verze_zvysena_po_zmene_konstanty_2026_11_03():
    major, minor, _patch = (int(x) for x in FORMAT_VERSION.split("."))
    assert major == 1
    assert minor >= 2, "conversion_factor 18.0 (27. 10.) potrebuje FORMAT_VERSION >= 1.2.0"


def test_kontrakt_meta_konstanta_rovna_backendu_2026_11_03():
    meta = json.loads((KONTRAKTY / "meta.schema.json").read_text(encoding="utf-8"))
    assert meta["properties"]["conversion_factor"]["const"] == MGDL_PER_MMOL == 18.0
