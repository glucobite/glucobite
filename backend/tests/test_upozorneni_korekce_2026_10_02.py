"""⭐ B9 (medicínský audit 2026-10): upozornění při korekci — N1, N2, N3.

Dnes (před B9) spadne: modul ``services.upozorneni_korekce`` neexistuje a
``/suggest`` pole ``upozorneni_korekce`` nevrací. Po implementaci projde.

Pravidlo 0.8: podmínky se ověřují proti SPOLEČNÉMU fixture
``tests/fixtures/upozorneni_korekce_2026_10_02.json`` — tentýž soubor čte
Dart test ``mobile/test/core/utils/upozorneni_korekce_2026_10_02_test.dart``.

🔒 Dávka se nemění: golden testy (``test_bolus_golden.py``) běží beze změny
čísel; upozornění se počítá až po návrhu z jeho hotových hodnot.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from services import upozorneni_korekce as uk

FIXTURE = Path(__file__).parent / "fixtures" / "upozorneni_korekce_2026_10_02.json"


def _dt(s):
    return None if s is None else datetime.fromisoformat(s.replace("Z", "+00:00"))


def _nacti():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _pripady():
    data = _nacti()
    return [(data["now"], p) for p in data["pripady"]]


@pytest.mark.parametrize(
    "now,pripad", _pripady(), ids=[p["nazev"] for _, p in _pripady()])
def test_podminky_podle_spolecneho_fixture_2026_10_02(now, pripad):
    vysledek = uk.upozorneni_korekce(
        cgm=pripad["cgm"],
        korekcni_cil=pripad["korekcni_cil"],
        rychlost=pripad["rychlost"],
        posledni_jidlo=_dt(pripad["posledni_jidlo"]),
        iob=pripad["iob"],
        now=_dt(now),
    )
    ocekavano = []
    for o in pripad["ocekavano"]:
        o = dict(o)
        if "jidlo_v" in o:
            o["jidlo_v"] = _dt(o["jidlo_v"])
        ocekavano.append(o)
    assert vysledek == ocekavano


def test_fixture_pokryva_vsechny_pripady_z_runbooku_2026_10_02():
    nazvy = " | ".join(p["nazev"] for p in _nacti()["pripady"])
    for nutne in ("pred 20 min", "pred 1 h", "3 h 10 min", "-0,04", "-0,02",
                  "pod korekcnim cilem", "N1 + N2", "0,4 U", "0,6 U"):
        assert nutne in nazvy, nutne


def test_texty_cesky_s_casem_v_zone_pacienta_2026_10_02():
    now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
    seznam = uk.upozorneni_korekce(
        cgm=10.4, korekcni_cil=5.8, rychlost=-0.06,
        posledni_jidlo=now - timedelta(minutes=105), iob=2.34, now=now)
    s = uk.s_texty(seznam, locale="cs", tz=ZoneInfo("Europe/Prague"))
    assert [x["kod"] for x in s] == ["N2", "N1", "N3"]
    # 🟡 U6-6 (13. 10. 2026): texty vykají (dřív „počkej / zvaž / ti působí").
    assert s[0]["text"] == (
        "📉 Glykémie klesá. S korekcí počkejte, až se pokles zastaví.")
    # 10:15 UTC = 12:15 v Praze (letní čas)
    assert s[1]["text"] == (
        "🍽️ Inzulin k jídlu ještě působí (jídlo v 12:15). Korekce teď "
        "častěji končí hypem — zvažte, jestli počkat.")
    assert s[1]["jidlo_v"] == "2026-10-02T10:15:00+00:00"
    assert s[2]["text"] == (
        "💉 Ještě vám působí 2.3 U inzulinu. Korekce se k němu přičte — "
        "započítejte ho.")
    assert s[2]["iob_u"] == 2.3


def test_texty_anglicky_2026_10_02():
    now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
    seznam = uk.upozorneni_korekce(
        cgm=9.0, korekcni_cil=5.8, rychlost=-0.05,
        posledni_jidlo=now - timedelta(hours=1), iob=0.6, now=now)
    s = uk.s_texty(seznam, locale="en", tz=ZoneInfo("Europe/Prague"))
    assert s[0]["text"].startswith("📉 Glucose is falling.")
    assert "meal at 13:00" in s[1]["text"]
    assert "0.6 U of insulin" in s[2]["text"]


def test_zaokrouhleni_iob_pul_nahoru_2026_10_02():
    assert uk.zaokrouhli_iob(0.25) == 0.3   # Python round(0.25, 1) == 0.2
    assert uk.zaokrouhli_iob(1.25) == 1.3
    assert uk.zaokrouhli_iob(2.34) == 2.3
    assert uk.zaokrouhli_iob(0.5) == 0.5


def test_nan_a_nekonecno_nic_neukazi_2026_10_02():
    now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
    nan = float("nan")
    assert uk.upozorneni_korekce(
        cgm=nan, korekcni_cil=5.8, rychlost=-0.1, posledni_jidlo=None,
        iob=2.0, now=now) == []
    assert uk.upozorneni_korekce(
        cgm=9.0, korekcni_cil=5.8, rychlost=nan, posledni_jidlo=None,
        iob=nan, now=now) == []


# ── /suggest: pole v odpovědi (bez DB — falešná session) ──────────────────

class _Vysledek:
    def __init__(self, hodnota):
        self._h = hodnota

    def scalar_one_or_none(self):
        return self._h


class _FakeDb:
    """Vrací čas posledního jídla; pamatuje si SQL (kvůli vyloučení)."""

    def __init__(self, jidlo):
        self.jidlo = jidlo
        self.dotazy = []

    async def execute(self, q):
        c = q.compile()
        self.dotazy.append((str(c), dict(c.params)))
        return _Vysledek(self.jidlo)


def _navrh(**breakdown):
    return {"suggested_dose": 3.0, "breakdown": breakdown}


def test_pole_pro_navrh_cte_cil_a_iob_z_hotoveho_navrhu_2026_10_02():
    now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
    db = _FakeDb(now - timedelta(hours=1))
    navrh = _navrh(target_cgm=5.8, iob_total=1.04, correction=2.0)
    puvodni = json.dumps(navrh, sort_keys=True)
    out = asyncio.run(uk.upozorneni_pro_navrh(
        db, user_id=7, navrh=navrh, cgm=9.0, rychlost=-0.05, now=now,
        locale="cs", timezone_name="Europe/Prague",
        vyloucit_klic="abc-uuid"))
    assert [x["kod"] for x in out] == ["N2", "N1", "N3"]
    assert out[2]["iob_u"] == 1.0
    # 🔒 návrh (dávka, rozpad) se ani o setinu nezměnil
    assert json.dumps(navrh, sort_keys=True) == puvodni
    # B13: právě počítané jídlo vyloučené podle idempotency_key, nesmazané
    sql, params = db.dotazy[0]
    assert "idempotency_key !=" in sql
    assert "abc-uuid" in params.values()
    assert "deleted_at IS NULL" in sql


def test_pole_pro_navrh_bez_korekcniho_cile_je_prazdne_2026_10_02():
    now = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
    db = _FakeDb(now - timedelta(hours=1))
    out = asyncio.run(uk.upozorneni_pro_navrh(
        db, user_id=7, navrh={"breakdown": {"guardrails_applied": ["G3"]}},
        cgm=9.0, rychlost=-0.05, now=now, locale="cs",
        timezone_name=None))
    assert out == []
    assert db.dotazy == []


def test_suggest_request_prijme_local_uuid_jidla_2026_10_02():
    from routers.bolus_calculator import SuggestRequest

    r = SuggestRequest(meal_id=1, current_cgm=8.0,
                       meal_event_local_uuid="0f8c2c1e-uuid")
    assert r.meal_event_local_uuid == "0f8c2c1e-uuid"
    assert SuggestRequest(meal_id=1, current_cgm=8.0).meal_event_local_uuid is None


def test_router_pridava_pole_az_po_navrhu_2026_10_02():
    """Router volá upozornění AŽ po `suggest_dose` a chybu spolkne."""
    import inspect

    from routers import bolus_calculator as r

    src = inspect.getsource(r.suggest)
    i_navrh = src.index("bolus_calculator_service.suggest_dose(")
    i_upoz = src.index("upozorneni_korekce.upozorneni_pro_navrh(")
    assert i_navrh < i_upoz
    assert 'result["upozorneni_korekce"] = []' in src
