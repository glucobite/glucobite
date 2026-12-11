"""
⭐ Jedna konstanta převodu mg/dL ↔ mmol/L v celém backendu (27. 10. 2026).

🗣️ Majitel: *„ok sjednot to na jednu konstantu"* + volba **18,0**
(jako appka Dexcom, AndroidAPS a Nightscout). Dřív: Libre a statistiky
18.0182, Dexcom přes knihovnu pydexcom 0.0555 (≈ ÷ 18,018, zaokrouhleno na
desetinu), Garmin 18.0. Okrajový případ, kvůli kterému to vadilo:
72 mg/dL ze senzoru = 4,000 (÷ 18) vs 3,996 (÷ 18,0182) ⇒ alarm „pod 4,0"
pípl, ačkoli displej ukázal 4,0.

dnes spadne (Libre 72 mg/dL → 3,996; Dexcom → 4,0 z knihovny, 100 mg/dL
→ 5,6 místo 5,56) → po opravě projde.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from services import glucose_stats as gs


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul DB nepotřebuje."""
    yield


def test_jedina_konstanta_je_18_2026_10_27():
    assert gs.MGDL_PER_MMOL == 18.0
    assert gs.mgdl_to_mmol(72) == pytest.approx(4.0, abs=1e-12)


def test_vsechny_moduly_pouzivaji_tutez_konstantu_2026_10_27():
    import routers.garmin_ciq as garmin
    import services.donation.nightscout as ns
    import services.libre_link_up_poller as llu

    assert llu.MGDL_PER_MMOL is gs.MGDL_PER_MMOL
    assert garmin._MGDL_PER_MMOL is gs.MGDL_PER_MMOL
    assert ns.MMOL_NA_MGDL is gs.MGDL_PER_MMOL


def test_libre_72_mgdl_je_presne_4_0_i_v_jednotce_mmol_2026_10_27():
    from services.libre_link_up_poller import _parse_glucose_value

    # Uživatel v mg/dL.
    mmol, mgdl = _parse_glucose_value({"GlucoseUnits": 1, "ValueInMgPerDl": 72})
    assert mmol == pytest.approx(4.0, abs=1e-12)
    # Uživatel v mmol/L, Abbott poslal i mg/dL ⇒ počítáme naším faktorem.
    mmol, mgdl = _parse_glucose_value(
        {"GlucoseUnits": 0, "Value": 3.996, "ValueInMgPerDl": 72}
    )
    assert mmol == pytest.approx(4.0, abs=1e-12)
    # Bez mg/dL zůstává mmol od Abbottu (nic se nevymýšlí).
    mmol, mgdl = _parse_glucose_value({"GlucoseUnits": 0, "Value": 5.3})
    assert mmol == pytest.approx(5.3, abs=1e-12)


class _CteniDexcom:
    def __init__(self, mgdl: int, mmol_z_knihovny: float):
        self.datetime = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.value = mgdl
        self.mmol_l = mmol_z_knihovny
        self.trend_direction = "Flat"


def test_dexcom_pocita_z_mgdl_nasim_faktorem_2026_10_27():
    from services.dexcom_share_service import DexcomShareService

    # pydexcom: round(mg/dL × 0.0555, 1) ⇒ 100 → 5.6, 72 → 4.0
    items, _ = DexcomShareService._readings_to_items(
        [_CteniDexcom(100, 5.6), _CteniDexcom(72, 4.0)]
    )
    # Bez zaokrouhlení — stejně jako mobil (parita telefon × server).
    assert [i.value for i in items] == [100 / 18.0, 4.0]
    assert round(items[0].value, 2) == 5.56


def test_zadne_vlastni_osmnactky_v_kodu_2026_10_27():
    """⛔ Nikde v provozním kódu backendu jiný faktor než import z glucose_stats."""
    koren = Path(__file__).resolve().parent.parent
    vzor = re.compile(r"18\.0182|18\.018\b|18\.0156|0\.0555")
    nalezy = []
    for slozka in ("services", "routers", "tasks", "utils", "schemas"):
        for p in (koren / slozka).rglob("*.py"):
            for n, radek in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                kod = radek.split("#", 1)[0]
                if vzor.search(kod):
                    nalezy.append(f"{p.relative_to(koren)}:{n}")
    assert nalezy == []
