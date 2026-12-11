"""⭐ B7 (medicínský audit 2026-10, K6 + K14 kolo 8) — parametry aktivního
inzulinu nastavitelné pro každého uživatele, konzervativní výchozí hodnoty.

Testy BEZ databáze (běží i lokálně s ``--noconftest``). DB testy (migrace,
registrace, endpointy nad skutečnou PostgreSQL) jsou v
``test_iob_parametry_db_2026_10_02.py``.

🔒 Hlavní pojistka: u uživatele s dnešními hodnotami (migrace 0101) je IOB
**bit po bitu** stejný jako před B7. Golden čísla runbooku (B7.3) platí pro
NOVÉ uživatele (šablona v1 = Loop). Shoda server × mobil přes společný fixture
``tests/fixtures/iob_parametry_shoda_2026_10_02.json`` (pravidlo 0.8).
"""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.bolus_calculator_service as bcs
from services import iob_parametry as ip
from services.iob_service import (
    INSULIN_SUBTYPE_PARAMS,
    _iob_fraction_biexp,
    calculate_iob_at_time,
    insulin_acted_in_window,
    max_dia,
)

NOW = datetime(2026, 10, 2, 12, 0, tzinfo=timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "iob_parametry_shoda_2026_10_02.json"


def _d(amount, minut_pred, subtype=None, name="Pero", typ="rapid", *, now=NOW):
    return SimpleNamespace(
        amount=amount, timestamp=now - timedelta(minutes=minut_pred),
        insulin_type=typ, insulin_name=name, insulin_subtype=subtype,
        is_prime=False, meal_event_id=None,
    )


def _migrovany(platne_od=NOW - timedelta(days=1)):
    """Uživatel po migraci 0101: 6 řádků se zdrojem ``migrace``."""
    return ip.EfektivniIobParametry([
        ip.Radek(id=i + 1, insulin_subtype=s, dia_min=p["dia"], peak_min=p["peak"],
                 zdroj="migrace", platne_od=platne_od, odvolano=None,
                 poznamka=ip.MIGRACE_POZNAMKA)
        for i, (s, p) in enumerate(ip.PARAMETRY_PRED_B7.items())
    ], verze="6-6-0")


_SADA_DAVEK = [
    _d(8.0, 30, "novorapid"), _d(2.0, 95, "fiasp"), _d(4.0, 210, "humalog"),
    _d(1.5, 40, "apidra"), _d(3.0, 170, "lyumjev"), _d(2.5, 120, "other"),
    _d(1.0, 15, None, "Fiasp pero"), _d(2.0, 250, None, "Neznámé"),
    _d(10.0, 60, None, "Tresiba", "long"), _d(1.0, 0, "novorapid"),
]


# ═════════════════════════════════════════════════════════════════════════════
# 🔒 Stávající uživatelé (migrace) — bit po bitu beze změny
# ═════════════════════════════════════════════════════════════════════════════

def test_migrovany_uzivatel_iob_bit_po_bitu_stejny_jako_pred_b7_2026_10_02():
    """Dnes spadne (B7 neexistuje) → po B7 projde: s parametry z migrace dává
    `calculate_iob_at_time` PŘESNĚ totéž číslo jako volání bez parametrů
    (= výpočet před B7) — v každém čase po 5 min přes 8 h."""
    par = _migrovany()
    for k in range(0, 8 * 12 + 1):
        t = NOW - timedelta(hours=2) + timedelta(minutes=5 * k)
        pred = calculate_iob_at_time(_SADA_DAVEK, t)
        po = calculate_iob_at_time(_SADA_DAVEK, t, iob_params=par)
        po_tab = calculate_iob_at_time(_SADA_DAVEK, t, iob_params=ip.PARAMETRY_PRED_B7)
        assert pred == po == po_tab, t  # tuple (iob, active) — rovnost, ne approx


def test_migrovany_uzivatel_zapusobeny_inzulin_isf_beze_zmeny_2026_10_02():
    """Jmenovatel ISF (`insulin_acted_in_window`) u migrovaného uživatele beze změny."""
    par = _migrovany()
    for start_h in (1, 2, 3, 4):
        start = NOW - timedelta(hours=start_h)
        konec = start + timedelta(hours=3)
        assert (insulin_acted_in_window(_SADA_DAVEK, start, konec)
                == insulin_acted_in_window(_SADA_DAVEK, start, konec, iob_params=par))


def test_migrovany_uzivatel_okno_davek_300_min_jako_dnes_2026_10_02():
    assert max_dia() == 300
    assert max_dia(_migrovany()) == 300
    assert max_dia(ip.PARAMETRY_PRED_B7) == 300


def test_tabulka_pred_b7_je_dnesni_a_migrace_ji_opisuje_2026_10_02():
    """Migrace 0101 opisuje dnešní hodnoty a šablonu v1 — musí sedět se službou."""
    assert ip.PARAMETRY_PRED_B7 == INSULIN_SUBTYPE_PARAMS
    assert ip.PARAMETRY_PRED_B7 is not INSULIN_SUBTYPE_PARAMS  # kopie
    cesta = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
             / "0101_iob_parametry.py")
    spec = importlib.util.spec_from_file_location("m0101", cesta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0101", "0100")
    assert {k: {"dia": d, "peak": p} for k, (d, p) in m.DNESNI.items()} == ip.PARAMETRY_PRED_B7
    assert {k: {"dia": d, "peak": p} for k, (d, p) in m.SABLONA_V1.items()} == ip.SABLONA_V1
    assert m.MIGRACE_POZNAMKA == ip.MIGRACE_POZNAMKA
    assert m.SABLONA_V1_ZDROJ == ip.SABLONA_V1_ZDROJ


# ═════════════════════════════════════════════════════════════════════════════
# Noví uživatelé — šablona v1 (Loop) — golden runbooku B7.3 / B7.7
# ═════════════════════════════════════════════════════════════════════════════

def test_novy_uzivatel_golden_runbooku_v1_2026_10_02():
    v1 = ip.EfektivniIobParametry((), nahradni=ip.SABLONA_V1, bez_nastaveni=True)
    fiasp, _ = calculate_iob_at_time([_d(4.0, 120, "fiasp")], NOW, iob_params=v1)
    fiasp_dnes, _ = calculate_iob_at_time([_d(4.0, 120, "fiasp")], NOW)
    assert fiasp == pytest.approx(1.26, abs=0.05)
    assert fiasp_dnes == pytest.approx(0.96, abs=0.05)
    nr, _ = calculate_iob_at_time([_d(12.0, 180, "novorapid")], NOW, iob_params=v1)
    assert nr == pytest.approx(2.50, abs=0.05)
    f12, _ = calculate_iob_at_time([_d(12.0, 180, "fiasp")], NOW, iob_params=v1)
    assert f12 == pytest.approx(1.38, abs=0.05)
    assert max_dia(v1) == 360


def test_kolik_zbyva_v1_tabulka_runbooku_2026_10_02():
    """B7.3 „Kolik aktivního inzulinu zbývá": Fiasp v1 31/11/3 %, Humalog 45/21/7 %."""
    for subtyp, ocek in (("fiasp", (31, 11, 3)), ("humalog", (45, 21, 7)),
                         ("novorapid", (45, 21, 7))):
        p = ip.SABLONA_V1[subtyp]
        got = tuple(round(100 * _iob_fraction_biexp(h * 60, p["dia"], p["peak"]))
                    for h in (2, 3, 4))
        assert got == ocek, subtyp


# ═════════════════════════════════════════════════════════════════════════════
# Shoda server × mobil — společný JSON fixture (pravidlo 0.8)
# ═════════════════════════════════════════════════════════════════════════════

def test_shoda_server_mobil_fixture_iob_2026_10_02():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["predvolby"]["migrace"] == ip.PARAMETRY_PRED_B7
    assert data["predvolby"]["loop"] == ip.SABLONA_V1
    assert data["predvolby"]["aaps"] == ip.PREDVOLBA_AAPS
    assert len(data["pripady"]) >= 8
    for pr in data["pripady"]:
        tab = pr["parametry"] or data["predvolby"][pr["predvolba"]]
        davky = [_d(d["amount"], d["minut_pred"], d["insulin_subtype"],
                    d["insulin_name"], d["insulin_type"]) for d in pr["davky"]]
        iob, _ = calculate_iob_at_time(davky, NOW, iob_params=tab)
        assert iob == pytest.approx(pr["ocekavane_iob"], abs=1e-9), pr["nazev"]


def test_shoda_server_mobil_fixture_validace_2026_10_02():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert len(data["validace"]) >= 10
    for v in data["validace"]:
        ch, va = ip.validuj(v["insulin_subtype"], v["dia_min"], v["peak_min"])
        assert (ch, va) == (v["chyby"], v["varovani"]), v


# ═════════════════════════════════════════════════════════════════════════════
# Validace mezí (B7.4 + A5)
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("subtyp,dia,peak,chyby,varovani", [
    ("fiasp", 200, 55, ["dia_mimo_meze", "dia_krok"], []),
    ("other", 600, 75, ["dia_mimo_meze"], []),
    ("fiasp", 360, 30, ["peak_mimo_meze"], []),
    ("fiasp", 240, 55, [], ["dia_pod_5h"]),
    ("novorapid", 240, 120, ["peak_nad_polovinou_dia"], []),   # A5: dělení nulou
    ("other", 240, 115, [], ["dia_pod_5h"]),                   # 115 = 240/2 − 5 ⇒ OK
    ("lyumjev", 300, 45, [], []),
    ("novorapid", 360, 75, [], []),
    ("xyz", 360, 75, ["neznamy_subtyp"], []),
])
def test_validace_mezi_2026_10_02(subtyp, dia, peak, chyby, varovani):
    assert ip.validuj(subtyp, dia, peak) == (chyby, varovani)


def test_vsechny_predvolby_i_migrace_projdou_validaci_2026_10_02():
    """Migrované hodnoty (240–300) i obě předvolby musí jít uložit (jinak by
    uživatel nemohl potvrdit, co už má)."""
    for tab in (ip.PARAMETRY_PRED_B7, ip.SABLONA_V1, ip.PREDVOLBA_AAPS):
        for s, p in tab.items():
            assert ip.validuj(s, p["dia"], p["peak"])[0] == [], (s, p)


def test_ceske_hlasky_validace_2026_10_02():
    assert "240–540 min" in ip.text_kodu("dia_mimo_meze", "fiasp", 200, 55, "cs")
    assert "Fiasp" in ip.text_kodu("dia_mimo_meze", "fiasp", 200, 55, "cs")
    assert "35–100 min" in ip.text_kodu("peak_mimo_meze", "fiasp", 360, 30, "cs")
    assert "Kratší než 5 h" in ip.text_kodu("dia_pod_5h", "fiasp", 240, 55, "cs")
    assert "nejvýš 115 min" in ip.text_kodu("peak_nad_polovinou_dia", "other", 240, 120, "cs")
    assert "Shorter than 5 h" in ip.text_kodu("dia_pod_5h", "fiasp", 240, 55, "en")


# ═════════════════════════════════════════════════════════════════════════════
# A6 — parametry podle času (historie), A7 — bez řádku ⇒ v1
# ═════════════════════════════════════════════════════════════════════════════

def _s_historii():
    t0 = NOW - timedelta(days=30)
    t1 = NOW - timedelta(hours=1)
    radky = [
        ip.Radek(id=1, insulin_subtype="fiasp", dia_min=240, peak_min=55,
                 zdroj="migrace", platne_od=t0, odvolano=t1),
        ip.Radek(id=7, insulin_subtype="fiasp", dia_min=360, peak_min=55,
                 zdroj="uzivatel", platne_od=t1, odvolano=None),
    ] + [
        ip.Radek(id=2 + i, insulin_subtype=s, dia_min=p["dia"], peak_min=p["peak"],
                 zdroj="migrace", platne_od=t0, odvolano=None)
        for i, (s, p) in enumerate(ip.PARAMETRY_PRED_B7.items()) if s != "fiasp"
    ]
    return ip.EfektivniIobParametry(radky, verze="7-7-1"), t0, t1


def test_a6_parametry_podle_casu_2026_10_02():
    par, t0, t1 = _s_historii()
    assert par.k_casu(t1 - timedelta(seconds=1))["fiasp"] == {"dia": 240, "peak": 55}
    assert par.k_casu(t1)["fiasp"] == {"dia": 360, "peak": 55}
    # nejstarší řádek platí i zpětně (stará historie = dnešní hodnoty)
    assert par.k_casu(t0 - timedelta(days=200))["fiasp"] == {"dia": 240, "peak": 55}
    assert par.aktualni()["fiasp"] == {"dia": 360, "peak": 55}
    assert par.aktualni()["novorapid"] == {"dia": 300, "peak": 75}
    assert par.max_dia() == 360
    # naivní čas = UTC (žádný TypeError)
    assert par.k_casu(t1.replace(tzinfo=None))["fiasp"] == {"dia": 360, "peak": 55}


def test_zmena_nastaveni_neprepise_starsi_casovou_osu_2026_10_02():
    """B7.4 + A6: body časové osy PŘED změnou vyjdou stejně jako dřív (i při
    plném přepočtu), po změně s novými hodnotami."""
    par, _t0, t1 = _s_historii()
    davky = [_d(4.0, 150, "fiasp"), _d(2.0, 100, "fiasp")]
    for k in range(0, 12):
        t = t1 - timedelta(minutes=5 * (k + 1))
        assert (calculate_iob_at_time(davky, t, iob_params=par)
                == calculate_iob_at_time(davky, t))
    po, _ = calculate_iob_at_time(davky, t1 + timedelta(minutes=5), iob_params=par)
    pred_b7, _ = calculate_iob_at_time(davky, t1 + timedelta(minutes=5))
    assert po > pred_b7  # delší DIA ⇒ víc aktivního inzulinu


def test_nova_verze_sablony_nezmeni_existujici_uzivatele_2026_10_02():
    """B7.6: náhradní (šablona) se použije jen pro chybějící subtyp/uživatele."""
    sablona_v2 = {s: {"dia": 420, "peak": 75} for s in ip.SUBTYPY}
    par = ip.EfektivniIobParametry(_migrovany()._radky["fiasp"] + [
        r for s in ip.SUBTYPY if s != "fiasp" for r in _migrovany()._radky[s]
    ], nahradni=sablona_v2)
    assert par.aktualni() == ip.PARAMETRY_PRED_B7


def test_odvolany_radek_bez_nahrady_bere_sablonu_2026_10_02():
    r = ip.Radek(id=1, insulin_subtype="fiasp", dia_min=240, peak_min=55,
                 zdroj="migrace", platne_od=NOW - timedelta(days=2),
                 odvolano=NOW - timedelta(days=1))
    par = ip.EfektivniIobParametry([r])
    assert par.aktualni()["fiasp"] == ip.SABLONA_V1["fiasp"]
    assert par.k_casu(NOW - timedelta(days=1, hours=1))["fiasp"] == {"dia": 240, "peak": 55}


class _Res:
    def __init__(self, *, scalar=None, scalars_all=()):
        self._scalar = scalar
        self._all = list(scalars_all)

    def scalar(self):
        return self._scalar

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._all))

    def __iter__(self):
        return iter(())


class _Db:
    def __init__(self, results):
        self._r = list(results)
        self.added = []
        self.rolled_back = False

    async def execute(self, *a, **k):
        assert self._r, "víc dotazů, než test připravil"
        return self._r.pop(0)

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def rollback(self):
        self.rolled_back = True

    @property
    def remaining(self):
        return len(self._r)


async def test_a7_uzivatel_bez_radku_dostane_v1_a_varovani_2026_10_02(monkeypatch):
    zapsano = []
    monkeypatch.setattr(ip.logger, "warning", lambda ev, **kw: zapsano.append((ev, kw)))
    db = _Db([_Res(scalars_all=[]), _Res(scalar=None)])  # žádné řádky, prázdná šablona
    par = await ip.efektivni_iob_parametry(db, 42)
    assert db.remaining == 0
    assert par.bez_nastaveni is True
    assert par.aktualni() == ip.SABLONA_V1
    assert zapsano and zapsano[0][0] == "iob.parametry.bez_nastaveni"
    assert zapsano[0][1]["user_id"] == 42


async def test_migrovany_uzivatel_z_db_jeden_dotaz_2026_10_02():
    orm = [SimpleNamespace(id=i + 1, insulin_subtype=s, dia_min=p["dia"], peak_min=p["peak"],
                           source="migrace", created_at=NOW - timedelta(days=1),
                           revoked_at=None, note=ip.MIGRACE_POZNAMKA)
           for i, (s, p) in enumerate(ip.PARAMETRY_PRED_B7.items())]
    db = _Db([_Res(scalars_all=orm)])
    par = await ip.efektivni_iob_parametry(db, 1)
    assert db.remaining == 0  # šablona se nečte, když nic nechybí
    assert par.bez_nastaveni is False
    assert par.aktualni() == ip.PARAMETRY_PRED_B7
    popis = ip.popis_nastaveni(par)
    assert {p["predvolba"] for p in popis["polozky"]} == {"prevzato"}
    assert popis["parametry"]["fiasp"] == {"dia_min": 240, "peak_min": 55}
    assert popis["max_dia_min"] == 300
    assert popis["predvolby"]["loop"]["fiasp"] == {"dia_min": 360, "peak_min": 55}


# ═════════════════════════════════════════════════════════════════════════════
# Kalkulačka: serverový IOB bere parametry uživatele (router → dekorátor)
# ═════════════════════════════════════════════════════════════════════════════

class _PenRes(_Res):
    pass


async def test_server_iob_s_parametry_uzivatele_2026_10_02():
    now = datetime.now(timezone.utc)
    davka = _d(4.0, 120, "fiasp", now=now)

    async def _iob(par):
        token = bcs._IOB_PARAMETRY.set(par)
        try:
            return await bcs._compute_server_iob(
                _Db([_Res(scalars_all=[davka]), _PenRes()]), 1)
        finally:
            bcs._IOB_PARAMETRY.reset(token)

    bez = await _iob(None)
    migrace = await _iob(_migrovany(now - timedelta(days=1)))
    v1 = await _iob(ip.EfektivniIobParametry((), nahradni=ip.SABLONA_V1, bez_nastaveni=True))
    assert bez == migrace == pytest.approx(0.96, abs=0.02)
    assert v1 == pytest.approx(1.26, abs=0.02)


async def test_dekorator_nastavi_a_vrati_parametry_2026_10_02():
    videno = []

    @bcs._s_iob_parametry
    async def _f(x):
        videno.append(bcs._IOB_PARAMETRY.get())
        return x * 2

    par = _migrovany()
    assert await _f(2, iob_parametry=par) == 4
    assert await _f(3) == 6
    assert videno == [par, None]
    assert bcs._IOB_PARAMETRY.get() is None


def test_router_primym_volanim_bez_parametru_2026_10_02():
    """Přímé volání endpointu (testy) ⇒ značka Depends ⇒ None (před B7);
    skutečný request ⇒ EfektivniIobParametry projdou."""
    from fastapi import Depends

    from routers import bolus_calculator as rb

    assert rb._jen_parametry(Depends(rb._iob_parametry_uzivatele)) is None
    par = _migrovany()
    assert rb._jen_parametry(par) is par
    for fn in (rb.suggest, rb.korekce, rb.confirm):
        import inspect
        assert "iob_parametry" in inspect.signature(fn).parameters, fn.__name__


# ═════════════════════════════════════════════════════════════════════════════
# PUT /iob/nastaveni — validace 422 (česky), 240 min uloží s varováním
# ═════════════════════════════════════════════════════════════════════════════

async def test_put_mimo_meze_422_cesky_nic_neulozi_2026_10_02():
    from fastapi import BackgroundTasks, HTTPException

    from routers import iob as r

    db = _Db([])

    async def _profil(*a, **k):  # jediný dotaz: profil (locale)
        return SimpleNamespace(scalar_one_or_none=lambda: None)
    db.execute = _profil
    body = r.IobNastaveniRequest(polozky=[
        r.IobNastaveniPolozka(insulin_subtype="fiasp", dia_min=200, peak_min=55),
        r.IobNastaveniPolozka(insulin_subtype="other", dia_min=600, peak_min=75),
        r.IobNastaveniPolozka(insulin_subtype="fiasp", dia_min=360, peak_min=30),
    ])
    with pytest.raises(HTTPException) as exc:
        await r.put_iob_nastaveni(
            body=body, request=SimpleNamespace(headers={}),
            background_tasks=BackgroundTasks(),
            current_user=SimpleNamespace(id=5), db=db)
    assert exc.value.status_code == 422
    det = exc.value.detail
    assert det["kod"] == "iob_parametry_neplatne"
    kody = [c["kod"] for c in det["chyby"]]
    assert kody == ["dia_mimo_meze", "dia_krok", "dia_mimo_meze", "peak_mimo_meze"]
    assert "doba působení" in det["zprava"]
    assert db.added == [] and db.rolled_back


async def test_ulozeni_240_min_s_varovanim_a_audit_logem_2026_10_02():
    from models.audit_log import AuditLog
    from models.iob_parametry import UserIobSetting

    stary = SimpleNamespace(id=3, insulin_subtype="fiasp", dia_min=360, peak_min=55,
                            source="vychozi_v1", created_at=NOW - timedelta(days=3),
                            revoked_at=None)
    db = _Db([_Res(scalars_all=[stary])])
    varovani, zmeny = await ip.uloz_nastaveni(
        db, 9, [("fiasp", 240, 55)], predvolba="vlastni", zmenil_user_id=9, ted=NOW)
    assert [v[0] for v in varovani] == ["dia_pod_5h"]
    assert stary.revoked_at == NOW
    nove = [o for o in db.added if isinstance(o, UserIobSetting)]
    assert len(nove) == 1 and (nove[0].dia_min, nove[0].peak_min) == (240, 55)
    assert nove[0].source == "uzivatel" and nove[0].created_at == NOW
    audit = [o for o in db.added if isinstance(o, AuditLog)]
    assert len(audit) == 1 and audit[0].action == "iob.nastaveni.zmena"
    assert audit[0].old_value["zmeny"][0]["dia_min"] == 360
    assert audit[0].new_value["zmeny"][0]["dia_min"] == 240
    assert zmeny[0]["z"]["dia_min"] == 360


async def test_ulozeni_beze_zmeny_nic_nezapise_2026_10_02():
    stary = SimpleNamespace(id=3, insulin_subtype="fiasp", dia_min=360, peak_min=55,
                            source="vychozi_v1", created_at=NOW - timedelta(days=3),
                            revoked_at=None)
    db = _Db([_Res(scalars_all=[stary])])
    _v, zmeny = await ip.uloz_nastaveni(
        db, 9, [("fiasp", 360, 55)], predvolba="loop", zmenil_user_id=9, ted=NOW)
    assert zmeny == [] and db.added == [] and stary.revoked_at is None


async def test_vratit_vychozi_bere_sablonu_2026_10_02():
    from models.iob_parametry import UserIobSetting

    db = _Db([_Res(scalar=None), _Res(scalars_all=[])])  # šablona prázdná ⇒ v1
    _v, zmeny = await ip.uloz_nastaveni(
        db, 9, [("novorapid", None, None)], predvolba="vychozi", zmenil_user_id=9, ted=NOW)
    nove = [o for o in db.added if isinstance(o, UserIobSetting)]
    assert (nove[0].dia_min, nove[0].peak_min, nove[0].source) == (360, 75, "vychozi_v1")


# ═════════════════════════════════════════════════════════════════════════════
# Okna a report
# ═════════════════════════════════════════════════════════════════════════════

def test_okno_prestavby_jidel_podle_max_dia_uzivatele_2026_10_02():
    from services.meal_protocol_rebuild import okno_iob_davky

    assert okno_iob_davky() == timedelta(minutes=300)
    assert okno_iob_davky(300) == timedelta(minutes=300)
    assert okno_iob_davky(360) == timedelta(minutes=360)
    assert okno_iob_davky(540) == timedelta(minutes=540)


def test_radek_reportu_pro_lekare_2026_10_02():
    v1 = ip.EfektivniIobParametry((), nahradni=ip.SABLONA_V1, bez_nastaveni=True)
    assert ip.radek_reportu(v1, "fiasp") == "Aktivní inzulin: Fiasp 6 h / vrchol 55 min (výchozí)"
    mig = _migrovany()
    assert ip.radek_reportu(mig, "humalog") == (
        "Aktivní inzulin: Humalog 4,5 h / vrchol 65 min (převzato z dřívější verze)")
    par, _t0, t1 = _s_historii()
    assert ip.radek_reportu(par, "fiasp") == (
        f"Aktivní inzulin: Fiasp 6 h / vrchol 55 min (nastaveno uživatelem "
        f"{t1.day}. {t1.month}. {t1.year})")


def test_report_html_bere_parametry_uzivatele_2026_10_02():
    """Zdroj reportu už nemá natvrdo jen dnešní tabulku a umí řádek B7.4."""
    import inspect

    from routers import report_html

    src = inspect.getsource(report_html)
    assert 'iob_params_by_subtype' in src
    assert 'iob_aktivni_inzulin' in src
