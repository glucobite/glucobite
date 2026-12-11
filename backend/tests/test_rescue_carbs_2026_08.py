"""Léčba hypoglykémie v GRAMECH (migrace 0071) — doména, report, dataset, sync.

Co tyhle testy hlídají (a proč zrovna tohle):

1. **Historie se nepřepisuje.** Staré ``kostky``/``lzicky`` musí jít pořád
   uložit i po změně domény, ``unit_type``/``amount`` zůstávají, jak byly, a
   gramáž k nim vznikne jako **odhad** — ne jako měřená hodnota. Tohle je
   nejdůležitější test v souboru: kdyby se historie tvářila jako měřená, lékař
   i model by dostali čísla s předstíranou přesností.
2. **Gramáž se nikdy nedomýšlí.** Když ji neumíme odvodit, zůstane prázdná.
3. **Nová katalogová položka projde end-to-end** do reportu i do
   de-identifikovaného datasetu.
4. **Konverzní faktor je na JEDNOM místě.** Migrace, doména i fallback reportu
   musí mít stejné číslo — jinak by dva stejné záznamy dostaly jinou gramáž.
5. **``rescue_events`` dojely do sekvenčního kurzoru** (0070 je vynechala).

Bez PostgreSQL:
    python -m pytest tests/test_rescue_carbs_2026_08.py -q --noconftest
"""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from models.change_seq import CHANGE_SEQ_TABLES, change_seq_index_name
from models.rescue_event import RescueEvent
from models.rescue_item import UserRescueItem
from routers.export_report import (
    RESCUE_GRAMS_PER_UNIT,
    _build_rescue_section,
    _compute_rescue_efficacy,
)
from routers.rescue import _clean_unit_type, _resolve_carbs
from services.deid_dataset import _rescue_rows
from services.rescue_carbs import (
    CARB_TYPE_GLUCOSE,
    CARB_TYPE_MIXED,
    CARB_TYPE_SUCROSE,
    CARBS_SOURCE_CATALOG,
    CARBS_SOURCE_DECLARED,
    CARBS_SOURCE_ESTIMATED,
    DEFAULT_RESCUE_ITEMS,
    LEGACY_GRAMS_PER_UNIT,
    is_estimate,
    legacy_carb_type,
    legacy_grams,
    normalize_carb_type,
)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _run(coro):
    return asyncio.run(coro)


BASE = datetime(2026, 8, 5, 0, 0, tzinfo=timezone.utc)  # 02:00 Praha (CEST)


def _t(minutes):
    return BASE + timedelta(minutes=minutes)


def _cgm(minutes, value):
    return SimpleNamespace(timestamp=_t(minutes), value=value)


def _item(**kw):
    """Katalogová položka (jen atributy, které doména čte)."""
    base = dict(
        item_key="sugar_cube",
        unit_label="kostka",
        grams_per_unit=5.0,
        carb_type=CARB_TYPE_SUCROSE,
        grams_verified=False,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _ev(minutes, *, amount=None, unit_type=None, carbs_grams=None,
        carbs_source=None, carb_type=None, note=None):
    """Řádek rescue_events tak, jak ho vidí report."""
    return SimpleNamespace(
        timestamp=_t(minutes), amount=amount, unit_type=unit_type,
        carbs_grams=carbs_grams, carbs_source=carbs_source,
        carb_type=carb_type, note=note,
    )


class ScalarsResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def fetchall(self):
        return list(self._items)


class FakeDb:
    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost výsledku"
        self.calls += 1
        return ScalarsResult(self._results.pop(0))


# ═════════════════════════════════════════════════════════════════════════════
# 1) Doména — konverze, typy, „nedomýšlet"
# ═════════════════════════════════════════════════════════════════════════════

def test_konverzni_faktor_je_na_jednom_miste():
    """Migrace, doména i fallback reportu MUSÍ mít stejné číslo.

    Kdyby se rozešly, dva záznamy se stejným obsahem by v reportu měly jinou
    gramáž podle toho, jestli je dopočetla migrace, nebo report za běhu.
    """
    assert LEGACY_GRAMS_PER_UNIT["kostky"] == RESCUE_GRAMS_PER_UNIT
    assert LEGACY_GRAMS_PER_UNIT["lzicky"] == RESCUE_GRAMS_PER_UNIT
    # A totéž číslo musí být natvrdo i v migraci 0071 (ta záměrně neimportuje
    # moduly aplikace — proto ho tady kontrolujeme čtením souboru).
    import pathlib
    src = (pathlib.Path(__file__).resolve().parent.parent
           / "migrations" / "versions" / "0071_rescue_carbs_grams.py").read_text(
        encoding="utf-8")
    assert f"LEGACY_GRAMS_PER_UNIT = {RESCUE_GRAMS_PER_UNIT}" in src


@pytest.mark.parametrize("unit,amount,expected", [
    ("kostky", 2.0, 10.0),
    ("lzicky", 1.5, 7.5),
    ("kostky", 0.5, 2.5),
])
def test_legacy_grams_dopocet(unit, amount, expected):
    assert legacy_grams(unit, amount) == expected


@pytest.mark.parametrize("unit,amount", [
    (None, 2.0),        # bez jednotky
    ("kostky", None),   # bez množství
    ("tableta", 2.0),   # jednotka, kterou legacy tabulka nezná
])
def test_legacy_grams_nedomysli(unit, amount):
    """Prázdno je lepší než vymyšlené číslo — na tomhle stojí léčba hypo."""
    assert legacy_grams(unit, amount) is None


def test_legacy_carb_type_nepredstira_glukozu():
    """Lžičky = med/džem = SMĚS. Tvářit se, že je to glukóza, by lhalo o
    rychlosti nástupu (glukóza se vstřebává přímo, sacharózu tělo štěpí)."""
    assert legacy_carb_type("kostky") == CARB_TYPE_SUCROSE
    assert legacy_carb_type("lzicky") == CARB_TYPE_MIXED
    assert legacy_carb_type("tableta") is None


def test_is_estimate_neznamy_puvod_je_odhad():
    assert is_estimate(CARBS_SOURCE_DECLARED) is False
    assert is_estimate(CARBS_SOURCE_CATALOG) is True
    assert is_estimate(CARBS_SOURCE_ESTIMATED) is True
    # None = neznámý původ. NESMÍ se tvářit jako ověřená hodnota.
    assert is_estimate(None) is True


def test_normalize_carb_type_je_fail_open():
    """Neznámý typ → 'other', NIKDY výjimka. Novější APK nesmí přijít o záznam
    léčby hypoglykémie kvůli hodnotě, kterou server ještě nezná."""
    assert normalize_carb_type("GLUCOSE") == CARB_TYPE_GLUCOSE
    assert normalize_carb_type("neco_noveho") == "other"
    assert normalize_carb_type("  ") is None
    assert normalize_carb_type(None) is None


def test_predvyplnene_navrhy_jsou_bud_dolozene_nebo_povinny_vstup():
    """Na gramážích stojí léčba hypoglykémie → nesmí být vymyšlené.

    Pravidlo: buď má návrh gramáž odvozenou z faktoru doloženého v repu
    (ADA 15-15), nebo ji NEMÁ vůbec a uživatel ji musí doplnit. Nic mezi tím.
    A ŽÁDNÝ návrh nesmí být označený jako ověřený — ověřit ho může jen uživatel
    podle obalu.
    """
    keys = [d["key"] for d in DEFAULT_RESCUE_ITEMS]
    assert len(keys) == len(set(keys)), "duplicitní klíč návrhu"
    for d in DEFAULT_RESCUE_ITEMS:
        assert d["grams_verified"] is False, f"{d['key']} se tváří jako ověřený"
        assert d["carb_type"] in {"glucose", "sucrose", "mixed", "other"}
        assert d["note"], f"{d['key']} nemá uživateli co říct o gramáži"
        if d["grams_per_unit"] is not None:
            assert d["grams_per_unit"] == RESCUE_GRAMS_PER_UNIT, (
                f"{d['key']} má gramáž, která není odvozená z doloženého faktoru"
            )
    # Glukózové položky (nejrychlejší nástup) gramáž vyplněnou NEMAJÍ —
    # u žádné z nich neumím hmotnost doložit.
    for d in DEFAULT_RESCUE_ITEMS:
        if d["carb_type"] == CARB_TYPE_GLUCOSE:
            assert d["grams_per_unit"] is None


# ═════════════════════════════════════════════════════════════════════════════
# 2) Router — pořadí důvěry při dopočtu gramů
# ═════════════════════════════════════════════════════════════════════════════

def test_stara_pseudojednotka_se_ulozi_a_dostane_ODHAD():
    """ZPĚTNÁ KOMPATIBILITA: staré APK pošle jen kostky+množství.

    Musí projít, `unit_type` se nesmí změnit, a gramáž MUSÍ být označená jako
    odhad — ne jako měřená hodnota.
    """
    grams, source, ctype, unit = _resolve_carbs(
        item=None, amount=2.0, unit_type="kostky",
        explicit_grams=None, explicit_carb_type=None,
    )
    assert grams == 10.0
    assert source == CARBS_SOURCE_ESTIMATED
    assert is_estimate(source) is True
    assert ctype == CARB_TYPE_SUCROSE
    assert unit == "kostky"  # popisek se NEPŘEPISUJE


def test_katalogova_polozka_neoverena_gramaz_je_odhad():
    grams, source, ctype, unit = _resolve_carbs(
        item=_item(grams_per_unit=4.0, grams_verified=False),
        amount=3.0, unit_type=None,
        explicit_grams=None, explicit_carb_type=None,
    )
    assert grams == 12.0
    assert source == CARBS_SOURCE_CATALOG
    assert is_estimate(source) is True   # návrh, který nikdo neověřil
    assert ctype == CARB_TYPE_SUCROSE
    assert unit == "kostka"              # popisek ze snapshotu položky


def test_katalogova_polozka_overena_gramaz_je_declared():
    grams, source, _, _ = _resolve_carbs(
        item=_item(item_key="glucose_tablet", unit_label="tableta",
                   grams_per_unit=3.0, grams_verified=True,
                   carb_type=CARB_TYPE_GLUCOSE),
        amount=4.0, unit_type=None,
        explicit_grams=None, explicit_carb_type=None,
    )
    assert grams == 12.0
    assert source == CARBS_SOURCE_DECLARED
    assert is_estimate(source) is False


def test_gramy_primo_od_uzivatele_prebijou_i_katalog():
    """Uživatel, který napíše gramy, ví, kolik snědl — má přednost."""
    grams, source, _, _ = _resolve_carbs(
        item=_item(grams_per_unit=5.0, grams_verified=False),
        amount=2.0, unit_type=None,
        explicit_grams=17.0, explicit_carb_type="glucose",
    )
    assert grams == 17.0            # ne 2 × 5 = 10
    assert source == CARBS_SOURCE_DECLARED


def test_polozka_bez_gramaze_nedomysli_gramy():
    """Návrh typu „glukózové tablety" gramáž nemá → záznam ji taky nemá.
    Dosadit nulu nebo odhad by bylo horší než přiznat, že ji neznáme."""
    grams, source, ctype, unit = _resolve_carbs(
        item=_item(item_key="glucose_tablet", unit_label="tableta",
                   grams_per_unit=None, carb_type=CARB_TYPE_GLUCOSE),
        amount=3.0, unit_type=None,
        explicit_grams=None, explicit_carb_type=None,
    )
    assert grams is None
    assert source is None
    assert ctype == CARB_TYPE_GLUCOSE   # typ cukru známe i tak
    assert unit == "tableta"


def test_zaznam_jen_tak_projde_bez_ceho_koli():
    """Člověk v hypoglykémii musí umět zaznamenat i „něco jsem si vzal"."""
    grams, source, ctype, unit = _resolve_carbs(
        item=None, amount=None, unit_type=None,
        explicit_grams=None, explicit_carb_type=None,
    )
    assert (grams, source, ctype, unit) == (None, None, None, None)


def test_popisek_jednotky_se_sanitizuje_a_orizne():
    """`unit_type` byl dřív whitelist {kostky, lzicky}, teď je volný text
    z uživatelského katalogu → jde do HTML reportu, musí se čistit."""
    assert _clean_unit_type("<b>kostka</b>") == "kostka"
    assert _clean_unit_type("x" * 50) == "x" * 20     # String(20)
    assert _clean_unit_type("   ") is None
    assert _clean_unit_type(None) is None


# ═════════════════════════════════════════════════════════════════════════════
# 3) Report — gramy, typ cukru, „kolik z toho je odhad"
# ═════════════════════════════════════════════════════════════════════════════

def test_report_historie_dostane_gramy_oznacene_jako_odhad():
    """Řádek bez `carbs_grams` (nedosynchronizovaná historie) → fallback
    dopočet + `grams_is_estimate=True`."""
    rows = [_ev(60, amount=2.0, unit_type="kostky")]
    out = _run(_build_rescue_section(FakeDb([rows, []]), 1, _t(0), _t(1440), []))
    ev = out["events"][0]
    assert ev["grams_est"] == 10.0
    assert ev["grams_is_estimate"] is True
    assert out["n_estimated"] == 1
    assert out["all_estimated"] is True


def test_report_nova_polozka_end_to_end():
    """Nová katalogová položka s ověřenou gramáží projde do reportu jako
    NEodhad, i s typem cukru."""
    rows = [
        _ev(60, amount=4.0, unit_type="tableta", carbs_grams=12.0,
            carbs_source=CARBS_SOURCE_DECLARED, carb_type=CARB_TYPE_GLUCOSE),
        _ev(300, amount=2.0, unit_type="kostky", carbs_grams=10.0,
            carbs_source=CARBS_SOURCE_ESTIMATED, carb_type=CARB_TYPE_SUCROSE),
    ]
    out = _run(_build_rescue_section(FakeDb([rows, []]), 1, _t(0), _t(1440), []))

    assert out["count"] == 2
    assert out["n_with_grams"] == 2
    assert out["total_g_est"] == 22.0          # 12 + 10, ne 6 kusů × 5
    assert out["avg_g_est"] == 11.0
    assert out["n_estimated"] == 1             # jen ta kostka
    assert out["all_estimated"] is False
    assert out["carb_type_counts"] == {"glucose": 1, "sucrose": 1}

    a, b = out["events"]
    assert (a["grams_est"], a["grams_is_estimate"]) == (12.0, False)
    assert a["carb_type_label"] == "glukóza"
    assert a["carbs_source"] == CARBS_SOURCE_DECLARED
    assert (b["grams_est"], b["grams_is_estimate"]) == (10.0, True)
    assert b["carb_type_label"] == "sacharóza"


def test_report_gramy_prebijou_pocet_kusu():
    """1 bonbon = 1 g a 1 kostka = 5 g. Kdyby report pořád počítal kusy,
    vyšlo by 10 g místo 6 g — a to je klinicky jiná informace."""
    rows = [
        _ev(60, amount=1.0, unit_type="bonbon", carbs_grams=1.0,
            carbs_source=CARBS_SOURCE_DECLARED, carb_type=CARB_TYPE_GLUCOSE),
        _ev(120, amount=1.0, unit_type="kostky", carbs_grams=5.0,
            carbs_source=CARBS_SOURCE_ESTIMATED, carb_type=CARB_TYPE_SUCROSE),
    ]
    out = _run(_build_rescue_section(FakeDb([rows, []]), 1, _t(0), _t(1440), []))
    assert out["total_units"] == 2.0     # 2 kusy…
    assert out["total_g_est"] == 6.0     # …ale 6 g


def test_report_udalost_bez_gramaze_nekazi_soucet():
    rows = [
        _ev(60, amount=None, unit_type=None),   # „něco jsem si vzal"
        _ev(120, amount=2.0, unit_type="kostky", carbs_grams=10.0,
            carbs_source=CARBS_SOURCE_ESTIMATED),
    ]
    out = _run(_build_rescue_section(FakeDb([rows, []]), 1, _t(0), _t(1440), []))
    assert out["count"] == 2
    assert out["n_with_grams"] == 1
    assert out["total_g_est"] == 10.0
    assert out["avg_g_est"] == 10.0      # dělí se počtem událostí S GRAMÁŽÍ
    assert out["events"][0]["grams_est"] is None


def test_report_rebound_a_cgm_pred_zustavaji_beze_zmeny():
    """Regresní pojistka: gramová změna se nesmí dotknout klinických výpočtů
    kolem rescue (rebound, CGM před podáním, rozložení dne)."""
    rows = [_ev(60, amount=2.0, unit_type="kostky", carbs_grams=10.0)]
    cgm = [_cgm(55, 3.4), _cgm(90, 12.0)]
    out = _run(_build_rescue_section(FakeDb([rows, []]), 1, _t(0), _t(1440), cgm))
    ev = out["events"][0]
    assert ev["cgm_before"] == 3.4
    assert ev["rebound"] is True
    assert out["rebound_rate_pct"] == 100.0
    assert out["time_of_day"] == {"noc": 1, "rano": 0, "odpoledne": 0, "vecer": 0}


# ═════════════════════════════════════════════════════════════════════════════
# 4) Report — scatter efektivity se nesmí míchat
# ═════════════════════════════════════════════════════════════════════════════

def _hypo(delta, recovery, amount, unit, grams=None, ctype=None):
    return {
        "has_rescue": True,
        "rescue_delta_min": delta,
        "recovery_time_min": recovery,
        # 🟡 D1-1 (3. 10. 2026; změna existujícího testu): scatter R05 čte jen
        # `zotaveni_min` (B20.6) — fixture nese tutéž dobu i pod novým klíčem;
        # aserce o ose v gramech beze změny.
        "zotaveni_min": recovery,
        "rescue_amount_raw": amount,
        "rescue_unit_type": unit,
        "rescue_grams": grams,
        "rescue_carb_type": ctype,
        "nadir": 3.1,
    }


def test_efficacy_osa_v_gramech_kdyz_je_zna_kazdy_bod():
    out = _compute_rescue_efficacy([
        _hypo(5, 35, 1.0, "bonbon", grams=1.0, ctype="glucose"),
        _hypo(5, 25, 3.0, "kostky", grams=15.0, ctype="sucrose"),
        _hypo(5, 30, 2.0, "kostky", grams=10.0, ctype="sucrose"),
    ])
    assert out["x_unit"] == "g"
    assert [p["x"] for p in out["scatter"]] == [1.0, 15.0, 10.0]
    assert out["x_max"] == 15.0
    # Kbelíky v gramech kolem ADA 15-15, ne v kusech.
    assert set(out["bucket_avgs"]) <= {"<5 g", "5-10 g", "10-20 g", ">20 g"}


def test_efficacy_zustane_v_kusech_kdyz_gramaz_chybi_aspon_jednomu():
    """Míchat gramy a kusy na jedné ose nelze — regrese by nic neznamenala."""
    out = _compute_rescue_efficacy([
        _hypo(5, 35, 1.0, "kostky", grams=5.0),
        _hypo(5, 25, 3.0, "kostky", grams=15.0),
        _hypo(5, 30, 2.0, "kostky", grams=None),
    ])
    assert out["x_unit"] == "j"
    assert [p["x"] for p in out["scatter"]] == [1.0, 3.0, 2.0]


# ═════════════════════════════════════════════════════════════════════════════
# 5) De-identifikovaný dataset pro model
# ═════════════════════════════════════════════════════════════════════════════

class TupleResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class TupleDb:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, *args, **kwargs):
        return TupleResult(self._rows)


def test_deid_rescue_nese_gramy_typ_i_puvod_a_zadny_volny_text():
    """Model potřebuje vědět, čím a jak rychle hypo skončilo — a ZÁROVEŇ jak
    moc gramáži věřit. `note` se neposílá: je to volný text = riziko přímého
    identifikátoru."""
    rows = [
        (_t(60), 12.0, CARBS_SOURCE_DECLARED, CARB_TYPE_GLUCOSE, 4.0),
        (_t(300), 10.0, CARBS_SOURCE_ESTIMATED, CARB_TYPE_SUCROSE, 2.0),
        (_t(600), None, None, None, None),
    ]
    out = _run(_rescue_rows(TupleDb(rows), 1))

    assert len(out) == 3
    assert out[0] == {
        "t": _t(60).isoformat(), "g": 12.0, "src": CARBS_SOURCE_DECLARED,
        "ctype": CARB_TYPE_GLUCOSE, "count": 4.0,
    }
    assert out[1]["src"] == CARBS_SOURCE_ESTIMATED   # historie = odhad
    assert out[2]["g"] is None                       # nedomýšlí se
    for row in out:
        assert set(row) == {"t", "g", "src", "ctype", "count"}
        assert "note" not in row
        assert "unit_type" not in row


# ═════════════════════════════════════════════════════════════════════════════
# 6) Dojezd sekvenčního kurzoru (0070 rescue_events vynechala)
# ═════════════════════════════════════════════════════════════════════════════

def test_rescue_events_jedou_na_sekvencnim_kurzoru():
    assert "rescue_events" in CHANGE_SEQ_TABLES
    cols = RescueEvent.__table__.columns
    assert "change_txid" in cols and "change_seq" in cols
    # Index musí mít PŘESNĚ tvar keyset dotazu ve feedu, jinak by paginace
    # historie léčby hypo sedla na seq scan.
    idx = {i.name: [c.name for c in i.columns]
           for i in RescueEvent.__table__.indexes}
    assert idx[change_seq_index_name("rescue_events")] == [
        "user_id", "change_txid", "change_seq"]
    # Časový index ZŮSTÁVÁ: server pořád čte staré (v1) kurzory a přepočítává
    # je dotazem přes (updated_at, id).
    assert idx["ix_rescue_events_user_updated"] == ["user_id", "updated_at", "id"]


def test_rescue_feed_repo_jede_sekvencne():
    from repositories.sync_change_repo import (
        RescueEventChangeRepository,
        _ChangeSeqRepository,
    )
    assert issubclass(RescueEventChangeRepository, _ChangeSeqRepository)


def test_rescue_event_nese_gramovou_domenu():
    cols = RescueEvent.__table__.columns
    for name in ("carbs_grams", "carbs_source", "carb_type", "rescue_item_key"):
        assert name in cols, f"chybí sloupec {name}"
        assert cols[name].nullable, (
            f"{name} musí být nullable — gramáž se nikdy nedomýšlí"
        )
    # Legacy sloupce ZŮSTÁVAJÍ (historie se nepřepisuje).
    assert "unit_type" in cols and "amount" in cols


def test_katalog_polozka_smi_byt_bez_gramaze():
    """`grams_per_unit` NULL = povinný vstup uživatele, ne chyba schématu."""
    cols = UserRescueItem.__table__.columns
    assert cols["grams_per_unit"].nullable is True
    assert cols["carb_type"].nullable is False
    assert cols["item_key"].nullable is False


def test_sync_schema_nese_gramy():
    """Bez tohohle by gramy nedojely na druhé zařízení a nový telefon by
    viděl jen pseudojednotky."""
    from schemas.sync import SyncRescueEventChange
    fields = SyncRescueEventChange.model_fields
    for name in ("carbs_grams", "carbs_source", "carb_type", "rescue_item_key"):
        assert name in fields
        # Aditivní a nepovinné → starší APK se sync nerozbije.
        assert not fields[name].is_required()
