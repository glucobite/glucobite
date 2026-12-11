"""⭐ RUN8 B8 a (5. 11. 2026): darování dat — výchozí interval a věková pásma podle KÓDU.

Majitel 5. 11. 2026: *„B8 a“* — sjednotit podle kódu: **interval 1 den**,
**věková pásma po 5 letech** (``<18``, ``18-24``, ``25-29`` … ``65-69``, ``70+``).

KONTROLA-F9-S §4: ORM (model, schémata, služba) má výchozí 1 den, ale databáze
``server_default="7"`` (migrace 0105). Řádky dnes zakládá vždy kód s 1 ⇒ nevadí,
ale řádek vložený mimo ORM (ruční SQL, budoucí migrace) by dostal 7. ⇒ migrace
**0109** mění JEN výchozí hodnotu sloupce (⛔ stávající řádky se nemění — volbu
dárce nikdo nepřepisuje). Věková pásma se NEMĚNÍ — test je jen přibíjí, ať se kód,
kontrakt (``subject.schema.json``) a dokumentace nerozejdou.

⛔ ``DONATION_ENABLED`` zůstává vypnuté (hlídá poslední test).
Dnes spadne (server_default 7, migrace 0109 není) → po opravě projde.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import text

_BACKEND = Path(__file__).resolve().parents[1]
_MIGRACE = _BACKEND / "migrations" / "versions" / "0109_darovani_vychozi_interval_1.py"


def test_b8_model_server_default_1_den_2026_11_05():
    from models.donation import DonationSettings

    sloupec = DonationSettings.__table__.c.interval_days
    assert str(sloupec.server_default.arg) == "1"  # dnes "7"
    assert sloupec.default.arg == 1


def test_b8_migrace_0109_meni_jen_vychozi_hodnotu_2026_11_05():
    assert _MIGRACE.exists(), "chybí migrace 0109"
    src = _MIGRACE.read_text(encoding="utf-8")
    assert 'revision = "0109"' in src
    assert 'server_default="1"' in src and 'server_default="7"' in src  # upgrade i downgrade
    kod = "\n".join(r for r in src.splitlines() if not r.lstrip().startswith("#"))
    kod = kod.split('"""', 2)[-1]  # bez docstringu
    # ⛔ stávající řádky (volba dárce) se nepřepisují
    assert "UPDATE" not in kod.upper()
    assert "op.execute" not in kod


@pytest.mark.asyncio
async def test_b8_radek_bez_intervalu_dostane_1_den_2026_11_05(db, test_user):
    """Řádek vložený mimo ORM (bez ``interval_days``) dostane 1 den, ne 7."""
    await db.execute(text("INSERT INTO donation_settings (user_id) VALUES (:u)"),
                     {"u": test_user.id})
    r = await db.execute(text("SELECT interval_days FROM donation_settings WHERE user_id = :u"),
                         {"u": test_user.id})
    assert r.scalar_one() == 1


@pytest.mark.parametrize("vek,pasmo", [
    (17, "<18"), (18, "18-24"), (24, "18-24"), (25, "25-29"), (29, "25-29"),
    (30, "30-34"), (64, "60-64"), (65, "65-69"), (69, "65-69"), (70, "70+"), (95, "70+"),
])
def test_b8_vekova_pasma_po_5_letech_podle_kodu_2026_11_05(vek, pasmo):
    from services.donation.subjekt import pasmo_veku

    k_datu = date(2026, 11, 5)
    narozeni = date(k_datu.year - vek, 1, 1)
    assert pasmo_veku(narozeni, k_datu) == (pasmo, None)


def test_b8_pasma_kod_kontrakt_shodne_2026_11_05():
    from services.donation.subjekt import PASMA_VEKU

    schema = json.loads((_BACKEND / "contracts" / "donation" / "v1" / "subject.schema.json")
                        .read_text(encoding="utf-8"))
    assert schema["properties"]["age_band_at_start"]["enum"] == list(PASMA_VEKU)
    # po 5 letech: 25-29 … 65-69 (první dospělé 18-24 = 7 let, rozhodnutí podle kódu)
    stredni = [p for p in PASMA_VEKU if p not in ("<18", "18-24", "70+")]
    for p in stredni:
        od, do = (int(x) for x in p.split("-"))
        assert do - od == 4 and od % 5 == 0, p


# G-2 (19. 11. 2026): test_b8_dokument_darovani_ukazuje_1_den_2026_11_05 -> test_b8_darovani_interval_pasma_soukrome_2026_11_19.py
# (čte soukromou specifikaci v docs/open-source-master-public-2026-10-16, veřejný export ho nenese).


def test_b8_darovani_dal_vypnute_2026_11_05():
    from config import Settings

    assert Settings.model_fields["donation_enabled"].default is False
