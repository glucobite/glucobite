"""B2 + B2.1 (medicínský audit 2026-10) — stropy dávky: tvrdých 30 U +
upozornění nad 40 % TDD; strop aktivního inzulinu (G2) s vysvětlením a
tlačítkem „Ukázat spočtenou dávku".

ROZHODNUTÍ MAJITELE
-------------------
* K13 (kolo 7): „Limit 30 U pro jakoukoli dávku — doporučila lékařka."
* O1 (kolo 8): „Nech 30 U a udělejme dvojí kontrolu: cokoliv nad 0,4 TDD →
  bude tam upozornění."
* O7 (kolo 9): G2 zůstává strop; appka ho vysvětlí a číslo bez stropu ukáže
  jen po vědomém klepnutí.
* NOC-OTAZKY A1 (1. 10. 2026): G2 zasahuje JEN při aktivním inzulinu > 0.
  B5: upozornění = `dose_limited.severity == "warning"` + text i ve
  `warnings`. B6: „Denní dávku zatím neznám — kontrola 40 % neběží" ve
  `warnings`. B7: druhá dávka v B2 jen konstanta 30 U. B9: „odkryl strop"
  se zapíše jen při prvním klepnutí.

Modelové situace z runbooku (modelově: TDD ≈ 40 U ⇒ 40 % = 16 U).

DNES SPADNE → PO OPRAVĚ PROJDE (na kódu před B2):
  * test_18u_bez_aktivniho_inzulinu_zustane_18u_s_upozornenim_2026_10_02
    (dnes G2 stáhne na 16 U i při IOB 0),
  * test_35u_srazi_na_30u_i_pri_tdd_100_2026_10_02 (dnes 20 U),
  * test_35u_pri_tdd_40_strop_30u_a_upozorneni_2026_10_02 (dnes 16 U),
  * test_upozorneni_40_procent_hranice_ostra_2026_10_02 (záznam neexistuje),
  * test_odkryti_stropu_endpoint_a_sloupec_existuji_2026_10_02,
  * test_migrace_0096_navazuje_na_0095_a_je_aditivni_2026_10_02,
  * test_bez_tdd_25u_zustane_25u_a_rekne_proc_2026_10_02 (dnes 20 U, bez věty),
  * test_jidlo_bez_historie_400g_je_30u_s_upozornenim_2026_10_02 (dnes 16 U),
  * test_g2_jen_pri_aktivnim_inzulinu_2026_10_02 (dnes G2 i při IOB 0),
  * test_g2_box_bez_cisla_bez_stropu_2026_10_02 (dnes „Bez stropu by vyšlo 12 U"),
  * test_g2_na_strope_text_zacina_nulou_2026_10_02,
  * test_dose_limited_g2_bez_cisla_z_2026_10_02 (dnes „z 12.0 U na 10.0 U"),
  * test_upozorneni_40_procent_payload_2026_10_02,
  * test_druha_davka_strop_30u_2026_10_02 (dnes 10,5 U a 17 U skryté),
  * test_odkryti_stropu_zapise_jen_prvni_klepnuti_2026_10_02 (funkce není),
  * test_texty_b2_cs_en_2026_10_02 (klíče nejsou).
Kontroly (projdou i dnes): pizza první dávka 12 U beze změny, G_abs text
s číslem „z X U" dál hned (jen G2 se schovává).

    cd backend && python -m pytest tests/test_strop_davky_30u_2026_10_02.py -q
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from utils.i18n import translator

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    bez_vypocteneho_isf,  # noqa: F401 — autouse, vypočtený ISF mimo FakeDb
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _proto,
    _server_iob,
    _tdd_doses,
)

_TR = translator("cs")


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy nepotřebují reálnou DB (jako golden sada)."""
    yield


def _midi_db(historie_u: float, *, tdd_den: float | None):
    """FakeDb pro MIDI větev bez sacharidů (pořadí dotazů jako golden E).

    ``tdd_den`` = průměrná denní dávka (14 dní po jedné dávce); None = žádná
    data ⇒ TDD neznámý."""
    return FakeDb([
        FakeResult(scalar=0),                                  # mixed insulin
        FakeResult(scalars_all=[_proto(historie_u)] * 5),      # historie
        FakeResult(fetchone=_profile_row()),                   # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                                  # matched IOB probe
        FakeResult(scalars_all=(
            _tdd_doses(tdd_den, 14) if tdd_den else [])),     # TDD
        FakeResult(scalar=0),                                  # G10
        FakeResult(scalars_all=[]),                            # historie protokolů
    ])


async def _navrh(db, *, iob: float = 0.0, cgm: float = 6.0, carbs=None):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=cgm, current_iob=iob,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=carbs,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


@pytest.fixture
def bez_pizzy(monkeypatch):
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)


# ═════════════════════════════════════════════════════════════════════════════
# B2 — modelové situace z runbooku (TDD 40 ⇒ 40 % = 16 U)
# ═════════════════════════════════════════════════════════════════════════════

async def test_18u_bez_aktivniho_inzulinu_zustane_18u_s_upozornenim_2026_10_02(
        monkeypatch, bez_pizzy):
    """Velké jídlo, výpočet 18 U, žádný aktivní inzulin.
    Dnes: 16 U + varování o stropu (G2 i při IOB 0). Po B2: 18 U + upozornění."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _midi_db(18.0, tdd_den=40.0)
    r = await _navrh(db)
    assert r["suggested_dose"] == 18.0
    dl = r["dose_limited"]
    assert dl["warned"] is True
    assert dl["limited"] is False and dl["changed"] is False
    assert dl["severity"] == "warning"
    assert [e["guardrail"] for e in dl["events"]] == ["G_tdd40_warning"]
    assert dl["events"][0] == {
        "guardrail": "G_tdd40_warning", "kind": "warning",
        "from_u": 18.0, "to_u": 18.0, "limit_u": 16.0,
    }
    ocekavany = _TR("bolus.tdd40_warning", dose=18.0, limit=16.0)
    assert dl["message"] == ocekavany
    assert "18,0 U" in ocekavany and "16,0 U" in ocekavany
    assert "Appka dávku nesnížila" in ocekavany
    # Text i do `warnings` (starší APK) — první, nic potichu.
    assert r["warnings"][0] == ocekavany
    assert "G_tdd40_warning" in r["breakdown"]["guardrails_applied"]
    assert "G2_kombiob_limit" not in r["breakdown"]["guardrails_applied"]
    assert r["iob_strop"] is None
    assert db.added[0].suggested_dose == 18.0
    assert "G_tdd40_warning" in db.added[0].guardrails_triggered
    assert db.remaining == 0


async def test_pizza_prvni_davka_12u_beze_zmeny_2026_10_02(monkeypatch, bez_pizzy):
    """Kontrola: pizza 12 U (pod 40 % TDD) ⇒ 12 U, žádné upozornění, žádný box."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _midi_db(12.0, tdd_den=40.0)
    r = await _navrh(db)
    assert r["suggested_dose"] == 12.0
    assert r["dose_limited"]["severity"] == "none"
    assert r["dose_limited"]["warned"] is False
    assert r["dose_limited"]["events"] == []
    assert "G_tdd40_warning" not in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.tdd40_unknown") not in r["warnings"]
    assert db.remaining == 0


async def test_35u_srazi_na_30u_i_pri_tdd_100_2026_10_02(monkeypatch, bez_pizzy):
    """Výpočet 35 U ⇒ 30 U (`G_abs_cap`), i při TDD 100 (40 % = 40 U).
    Dnes: 20 U. Tvrdý strop dál hned ukazuje „sraženo z 35 na 30" (chyba porce
    má být vidět — jen G2 se schovává)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _midi_db(35.0, tdd_den=100.0)
    r = await _navrh(db)
    assert r["suggested_dose"] == 30.0
    dl = r["dose_limited"]
    assert dl["limited"] is True and dl["severity"] == "critical"
    assert [e["guardrail"] for e in dl["events"]] == ["G_abs_cap"]
    assert dl["warned"] is False                     # 30 < 40 (40 % TDD 100)
    assert "35,0 U" in dl["message"] and "30,0 U" in dl["message"]
    assert "G_abs_cap" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_35u_pri_tdd_40_strop_30u_a_upozorneni_2026_10_02(
        monkeypatch, bez_pizzy):
    """35 U při TDD 40 ⇒ strop 30 U (box „sraženo") + upozornění 40 % (30 > 16)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _midi_db(35.0, tdd_den=40.0)
    r = await _navrh(db)
    assert r["suggested_dose"] == 30.0
    dl = r["dose_limited"]
    assert dl["severity"] == "critical"              # strop má přednost
    assert dl["limited"] is True and dl["warned"] is True
    assert _TR("bolus.tdd40_warning", dose=30.0, limit=16.0) in dl["message"]
    assert db.remaining == 0


async def test_bez_tdd_25u_zustane_25u_a_rekne_proc_2026_10_02(
        monkeypatch, bez_pizzy):
    """Nový uživatel bez TDD, výpočet 25 U ⇒ 25 U + „Denní dávku zatím neznám
    — kontrola 40 % neběží." Dnes: 20 U, bez věty."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _midi_db(25.0, tdd_den=None)
    r = await _navrh(db)
    assert r["suggested_dose"] == 25.0
    assert r["dose_limited"]["severity"] == "none"
    assert _TR("bolus.tdd40_unknown") in r["warnings"]
    assert _TR("bolus.tdd40_unknown") == (
        "Denní dávku zatím neznám — kontrola 40 % neběží.")
    assert r["warnings"].count(_TR("bolus.tdd40_unknown")) == 1
    assert db.remaining == 0


async def test_jidlo_bez_historie_400g_je_30u_s_upozornenim_2026_10_02(
        monkeypatch, bez_pizzy):
    """Jídlo bez historie, omylem 400 g sacharidů (ICR 10 ⇒ 40 U).
    Dnes: 16 U (G2 při IOB 0 / min(20, 16)). Po B2: 30 U + výrazný box
    (strop) + upozornění 40 % — hlavní riziko změny, proto kontrola porce."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # žádná historie
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=_tdd_doses(40.0, 14)),  # TDD 40
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolů
        FakeResult(scalar=10.0),                       # ICR ručně
    ])
    r = await _navrh(db, carbs=400.0)
    assert r["primary_source"] == "icr"
    assert r["suggested_dose"] == 30.0
    dl = r["dose_limited"]
    # 40 U → G1 (2× ICR dávka = 80, nezasáhne) → G_abs 30 U
    assert [e["guardrail"] for e in dl["events"]] == ["G_abs_cap", "G_tdd40_warning"]
    assert dl["severity"] == "critical" and dl["warned"] is True
    assert "porci" in dl["message"]
    assert db.remaining == 0


# ═════════════════════════════════════════════════════════════════════════════
# A1 — G2 jen při aktivním inzulinu > 0
# ═════════════════════════════════════════════════════════════════════════════

def test_g2_jen_pri_aktivnim_inzulinu_2026_10_02():
    """IOB 0 ⇒ G2 nezasahuje (18 U zůstane); IOB 0,1 ⇒ zasáhne (16 − 0,1)."""
    g, limits = [], []
    out = bcs._apply_shared_guardrails(
        18.0, relative_cap=None, cap_label="t", current_cgm=6.0,
        current_iob=0.0, tdd=40.0, guardrails=g, warnings=[], limits=limits)
    assert out == 18.0
    assert "G2_kombiob_limit" not in g
    assert [e["guardrail"] for e in limits] == ["G_tdd40_warning"]

    g2, limits2 = [], []
    out2 = bcs._apply_shared_guardrails(
        18.0, relative_cap=None, cap_label="t", current_cgm=6.0,
        current_iob=0.1, tdd=40.0, guardrails=g2, warnings=[], limits=limits2)
    assert out2 == 15.9
    assert "G2_kombiob_limit" in g2
    # Po G2 je dávka pod 40 % ⇒ žádné upozornění navíc.
    assert [e["guardrail"] for e in limits2] == ["G2_kombiob_limit"]


def test_upozorneni_40_procent_hranice_ostra_2026_10_02():
    """Přesně 40 % (16,0 U při TDD 40) ⇒ bez upozornění; 16,1 U ⇒ upozornění."""
    for davka, ceka in ((16.0, []), (16.1, ["G_tdd40_warning"])):
        limits = []
        bcs._apply_shared_guardrails(
            davka, relative_cap=None, cap_label="t", current_cgm=6.0,
            current_iob=0.0, tdd=40.0, guardrails=[], warnings=[],
            limits=limits)
        assert [e["guardrail"] for e in limits] == ceka, davka


def test_upozorneni_40_procent_payload_2026_10_02():
    """`_build_dose_limited`: jen upozornění ⇒ warned, severity warning,
    limited/adjusted/changed False, dávka beze změny; s G4 ⇒ obě hlášky."""
    limits = [{"guardrail": "G_tdd40_warning", "kind": "warning",
               "from_u": 18.0, "to_u": 18.0, "limit_u": 16.0}]
    payload, msg = bcs._build_dose_limited(
        limits, original=18.0, final=18.0, locale="cs")
    assert payload["warned"] is True and payload["severity"] == "warning"
    assert payload["limited"] is False and payload["adjusted"] is False
    assert payload["changed"] is False
    assert msg == _TR("bolus.tdd40_warning", dose=18.0, limit=16.0)

    # G4 (×0,8) a pořád nad 40 % ⇒ upozornění má přednost před „notice".
    limits2 = [
        {"guardrail": "G4_low_glucose_warning", "kind": "adjustment",
         "from_u": 25.0, "to_u": 20.0},
        {"guardrail": "G_tdd40_warning", "kind": "warning",
         "from_u": 20.0, "to_u": 20.0, "limit_u": 16.0},
    ]
    payload2, msg2 = bcs._build_dose_limited(
        limits2, original=25.0, final=20.0, locale="cs")
    assert payload2["severity"] == "warning"
    assert payload2["adjusted"] is True and payload2["warned"] is True
    assert "20,0 U je víc než 40 %" in msg2 and "25,0 U → 20,0 U" in msg2


# ═════════════════════════════════════════════════════════════════════════════
# B2.1 — G2 vysvětlit, číslo bez stropu až po klepnutí
# ═════════════════════════════════════════════════════════════════════════════

async def test_g2_box_bez_cisla_bez_stropu_2026_10_02(monkeypatch, bez_pizzy):
    """Model: TDD 40, aktivní inzulin 6 U, výpočet 12 U ⇒ 10 U.
    Box „Strop aktivního inzulinu: 10 U …" bez čísla 12 U; 12 U je jen
    v `davka_bez_stropu` a v `text_odkryti` (tlačítko)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(6.0))
    db = _midi_db(18.0, tdd_den=40.0)
    r = await _navrh(db, iob=6.0)
    assert r["suggested_dose"] == 10.0
    s = r["iob_strop"]
    assert s["davka_bez_stropu"] == 12.0 and s["davka_se_stropem"] == 10.0
    assert s["strop_u"] == 16.0 and s["na_strope"] is False
    assert s["text"] == _TR("bolus.iob_strop_varovani", cap=10.0, iob=6.0, strop=16.0)
    assert s["text"].startswith("🛑 Strop aktivního inzulinu: 10,0 U.")
    assert "6,0 U" in s["text"] and "(16,0 U)" in s["text"]
    assert "12,0" not in s["text"]
    assert s["text_odkryti"] == _TR("bolus.iob_strop_odkryti", bez=12.0, cap=10.0)
    assert "Bez stropu appka spočítala 12,0 U" in s["text_odkryti"]
    assert "zůstává 10,0 U" in s["text_odkryti"]
    # Číslo bez stropu není v ŽÁDNÉM výchozím textu (box ani `warnings`).
    for w in r["warnings"]:
        assert "12,0" not in w, w
    assert r["warnings"][0] == s["text"]
    # Payload dál nese původní číslo (mobil ho potřebuje pro tlačítko).
    assert r["dose_limited"]["original_dose"] == 12.0
    assert r["dose_limited"]["warned"] is False
    assert db.remaining == 0


def test_g2_na_strope_text_zacina_nulou_2026_10_02():
    """IOB 17 > 16 ⇒ 0 U na stropu; box začíná „🛑 0 U — aktivní inzulin je
    na stropu." a číslo bez stropu v něm není."""
    limits = []
    out = bcs._apply_shared_guardrails(
        3.0, relative_cap=None, cap_label="t", current_cgm=6.0,
        current_iob=17.0, tdd=40.0, guardrails=[], warnings=[], limits=limits)
    davka, s = bcs._uplatni_strop_iob(
        limits, out, current_iob=17.0, tdd=40.0, tr=_TR)
    assert davka == 0.0 and s["na_strope"] is True
    assert s["text"].startswith("🛑 0 U — aktivní inzulin je na stropu.")
    assert "3,0" not in s["text"]
    assert "Bez stropu appka spočítala 3,0 U" in s["text_odkryti"]
    assert s["davka_bez_stropu"] == 3.0


def test_dose_limited_g2_bez_cisla_z_2026_10_02():
    """`bolus.dose_limited.iob_strop` ⇒ „⚠️ Dávku omezil strop aktivního
    inzulinu (40 % denní dávky) na 10.0 U." (dřív „z 12.0 U na 10.0 U")."""
    limits = []
    out = bcs._apply_shared_guardrails(
        12.0, relative_cap=None, cap_label="t", current_cgm=6.0,
        current_iob=6.0, tdd=40.0, guardrails=[], warnings=[], limits=limits)
    assert out == 10.0
    payload, msg = bcs._build_dose_limited(
        limits, original=12.0, final=out, locale="cs")
    assert msg == ("⚠️ Dávku omezil strop aktivního inzulinu (40 % denní "
                   "dávky) na 10,0 U.")
    assert payload["original_dose"] == 12.0          # pole zůstává
    assert payload["severity"] == "critical"         # box dál výrazný
    # Drobná hláška G2 taky bez „z 12.0".
    w = []
    bcs._apply_shared_guardrails(
        12.0, relative_cap=None, cap_label="t", current_cgm=6.0,
        current_iob=6.0, tdd=40.0, guardrails=[], warnings=w, locale="cs")
    # 🟡 U6-6 (13. 10. 2026): diakritika — dřív „IOB + davka by prekrocily".
    assert w[0].startswith("IOB + dávka by překročily 16,0 U")
    assert "12,0" not in w[0]


# ═════════════════════════════════════════════════════════════════════════════
# B2 bod 5 — druhá (pizza) dávka: strop 30 U (upozornění 40 % až B8.4)
# ═════════════════════════════════════════════════════════════════════════════

def _druha(davky, multiplier=1.0):
    return mps._normalize_second_dose(
        second_doses=davky, second_dose_portions=[300.0] * len(davky),
        catalog_portion_value=300.0, portion_multiplier=multiplier,
    )


def test_druha_davka_strop_30u_2026_10_02():
    assert mps.SECOND_DOSE_ABSOLUTE_MAX_U == 30.0
    # 10,5 U ⇒ ukázat (dřív skryto nad 10 U)
    r = _druha([10.5])
    assert r["avg_second_dose"] == 10.5
    assert r["second_dose_basis"] == "scaled_to_portion"
    # 17 U ⇒ ukázat (upozornění 40 % TDD až v B8.4)
    assert _druha([17.0])["avg_second_dose"] == 17.0
    # 31 U ⇒ skryto
    r31 = _druha([31.0])
    assert r31["avg_second_dose"] is None
    assert r31["second_dose_basis"] == "hidden_above_absolute_max"


# ═════════════════════════════════════════════════════════════════════════════
# B2.1 bod 5 — záznam „odkryl strop" jen při prvním klepnutí
# ═════════════════════════════════════════════════════════════════════════════

async def test_odkryti_stropu_zapise_jen_prvni_klepnuti_2026_10_02():
    navrh = SimpleNamespace(id=5, user_id=1, strop_odkryt_at=None)
    prvni = datetime(2026, 10, 2, 8, 0, tzinfo=timezone.utc)
    db = FakeDb([FakeResult(scalar=navrh)])
    r = await bcs.zaznamenat_odkryti_stropu(db, 1, 5, now=prvni)
    assert r["status"] == "ok" and r["first"] is True
    assert navrh.strop_odkryt_at == prvni
    assert db.committed

    # Druhé klepnutí (i za hodinu) nic nepřepíše.
    db2 = FakeDb([FakeResult(scalar=navrh)])
    r2 = await bcs.zaznamenat_odkryti_stropu(
        db2, 1, 5, now=datetime(2026, 10, 2, 9, 0, tzinfo=timezone.utc))
    assert r2["first"] is False
    assert navrh.strop_odkryt_at == prvni
    assert db2.committed is False

    # Cizí / neexistující návrh ⇒ not_found.
    db3 = FakeDb([FakeResult(scalar=None)])
    assert (await bcs.zaznamenat_odkryti_stropu(db3, 2, 5))["status"] == "not_found"


def test_odkryti_stropu_endpoint_a_sloupec_existuji_2026_10_02():
    from models.bolus_suggestion import BolusSuggestion
    from routers import bolus_calculator as router_mod
    assert "strop_odkryt_at" in BolusSuggestion.__table__.columns
    assert BolusSuggestion.__table__.columns["strop_odkryt_at"].nullable is True
    cesty = {getattr(r, "path", "") for r in router_mod.router.routes}
    assert any(c.endswith("/strop-odkryt") for c in cesty)


def test_migrace_0096_navazuje_na_0095_a_je_aditivni_2026_10_02():
    import importlib.util
    from pathlib import Path
    p = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0096_strop_odkryt.py")
    spec = importlib.util.spec_from_file_location("m0096", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0096", "0095")
    zdroj = p.read_text(encoding="utf-8")
    assert "nullable=True" in zdroj
    assert "server_default" not in zdroj


# ═════════════════════════════════════════════════════════════════════════════
# Texty cs + en (B36)
# ═════════════════════════════════════════════════════════════════════════════

def test_texty_b2_cs_en_2026_10_02():
    en = translator("en")
    for klic, kw in (
        ("bolus.tdd40_warning", {"dose": 18.0, "limit": 16.0}),
        ("bolus.tdd40_unknown", {}),
        ("bolus.iob_strop_varovani", {"cap": 10.0, "iob": 6.0, "strop": 16.0}),
        ("bolus.iob_strop_varovani_nula", {"cap": 0.0, "iob": 17.0, "strop": 16.0}),
        ("bolus.iob_strop_odkryti", {"bez": 12.0, "cap": 10.0}),
        ("bolus.dose_limited.iob_strop", {"final": 10.0}),
        ("bolus.limit.G_tdd40_warning", {}),
    ):
        assert _TR(klic, **kw)
        assert en(klic, **kw)
    assert "Strop aktivního inzulinu: 10,0 U" in _TR(
        "bolus.iob_strop_varovani", cap=10.0, iob=6.0, strop=16.0)
    assert "dávkou na dávku" in _TR(
        "bolus.iob_strop_varovani", cap=10.0, iob=6.0, strop=16.0)
