"""⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6; NOC-OTAZKY B29 + B30) —
doba náběhu inzulinu z vlastních dat každého uživatele, NANEČISTO.

Testy BEZ databáze (``--noconftest``). Hlavní pojistky:
* modelová data se známým náběhem ⇒ fit ho najde (a interval ho pokryje);
* málo dat ⇒ „nevím" (DK11), nikdy 0 ani návrh;
* čisté korekce PŘESNĚ podle dotazu 2b;
* jeden senzor na korekci (náhrada B24.0), zvlášť pro každý inzulin;
* „co by se navrhlo" v mezích oref0, krok ≤ 10 min, jen když je odhad jistě
  jinde — ⛔ NIC SE NEAPLIKUJE: výpočet nemění ``user_iob_settings`` ani IOB.
"""
from __future__ import annotations

import ast
import asyncio
import copy
import importlib
import importlib.util
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import iob_nabeh as nab
from services import iob_parametry as ip
from services.iob_service import (
    INSULIN_SUBTYPE_PARAMS,
    _iob_fraction_biexp,
    calculate_iob_at_time,
)

BACKEND = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)


# ── modelová data ──────────────────────────────────────────────────────────────

def _korekce_modelova(i: int, *, den: int, peak: int, dia: int = 300, v_dni: int = 0,
                      amount: float = 2.0, isf: float = 1.5, sum_: float = 0.0,
                      rng: random.Random | None = None, senzor: str = "libre_linkup",
                      subtyp: str = "novorapid"):
    """Jedna čistá korekce: dávka + CGM po 5 min od −15 do +165 min,
    glykémie klesá přesně podle modelu oref0 se ``peak`` (+ šum)."""
    ts = T0 + timedelta(days=den, hours=v_dni * 6)  # ≥ 6 h od sebe (2b: 4 h před)
    start = 11.0
    body = []
    for m in range(-15, 170, 5):
        g = start if m <= 0 else start - amount * isf * (1 - _iob_fraction_biexp(m, dia, peak))
        if rng is not None and sum_:
            g += rng.gauss(0, sum_)
        body.append(nab.BodCgm(ts=ts + timedelta(minutes=m), value=g, senzor=senzor))
    d = nab.Davka(id=1000 + i, ts=ts, amount=amount, subtyp=subtyp)
    return d, body


def _sada(n: int, dni: int, *, peak: int, dia: int = 300, sum_: float = 0.0,
          seed: int = 7, subtyp: str = "novorapid"):
    rng = random.Random(seed)
    davky, body = [], []
    for i in range(n):
        d, b = _korekce_modelova(i, den=i % dni, v_dni=i // dni, peak=peak, dia=dia,
                                 sum_=sum_, rng=rng, subtyp=subtyp)
        davky.append(d)
        body.extend(b)
    kor, _ = nab.ciste_korekce(davky, [], [], body)
    return kor


# ═════════════════════════════════════════════════════════════════════════════
# Fit
# ═════════════════════════════════════════════════════════════════════════════

def test_nabeh_modelova_data_fit_najde_znamy_nabeh_2026_10_02():
    """Data se známým náběhem 45 min (DIA 300) ⇒ fit 45, interval ho pokryje.
    Dnes počítá 75 min ⇒ odhad je jistě jinde ⇒ návrh o 10 min rychleji
    (jen ULOŽIT / UKÁZAT)."""
    kor = _sada(20, 20, peak=45, sum_=0.05)
    o = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75,
                         zdroj_nastaveni="migrace", iteraci=300)
    assert o.nabeh_fit_min == 45
    assert o.interval_od_min <= 45 <= o.interval_do_min
    assert o.stav == nab.STAV_NAVRH
    assert o.navrh_min == 65  # krok max 10 min od 75
    assert o.duvod == "rychlejsi_nabeh"
    assert o.n_korekci == 20 and o.n_dni == 20


@pytest.mark.parametrize("peak", [40, 60, 90])
def test_nabeh_fit_bez_sumu_presne_2026_10_02(peak):
    kor = _sada(16, 16, peak=peak, dia=360)
    podily = nab.podily_maxima(nab.mediany(kor))
    assert nab.fit_peak(podily, 360)[0] == peak


def test_nabeh_data_majitele_z_dotazu_2b_2026_10_02():
    """Medián % maxima z dotazu 2b u majitele (9 / 44 / 73 / 82 / 100) ⇒ fit
    50 min (DIA 300) — rychleji než dnešních 75 min (runbook čekal ~40)."""
    podily = {30: 0.09, 60: 0.44, 90: 0.73, 120: 0.82, 150: 1.0}
    assert nab.fit_peak(podily, 300)[0] == 50


def test_nabeh_model_je_stejna_funkce_jako_iob_2026_10_02():
    """Model fitu = 1 − IOB z ``iob_service`` (žádná druhá kopie vzorce)."""
    for t in nab.CASY_FITU:
        ocek = (1 - _iob_fraction_biexp(t, 300, 75)) / (1 - _iob_fraction_biexp(150, 300, 75))
        assert nab.model_podil(t, 300, 75) == ocek
    assert nab.model_podil(150, 300, 75) == pytest.approx(1.0)


def test_nabeh_mrizka_5_min_a_a5_2026_10_02():
    m = nab.mrizka_peaku(240)
    assert m[0] == 25 and m[-1] == 115 and all(b - a == 5 for a, b in zip(m, m[1:]))
    assert nab.mrizka_peaku(360)[-1] == 150


# ═════════════════════════════════════════════════════════════════════════════
# Málo dat ⇒ „nevím" (DK11)
# ═════════════════════════════════════════════════════════════════════════════

def test_nabeh_malo_dat_nevim_ne_nula_2026_10_02():
    kor = _sada(10, 10, peak=45)
    o = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75, iteraci=50)
    assert o.stav == nab.STAV_MALO_DAT and o.duvod == "malo_korekci"
    assert o.nabeh_fit_min is None and o.navrh_min is None
    assert o.interval_od_min is None and o.interval_do_min is None
    assert o.n_korekci == 10  # počet se ukáže (kolik chybí)


def test_nabeh_malo_ruznych_dni_2026_10_02():
    kor = _sada(20, 5, peak=45)
    o = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75, iteraci=50)
    assert o.stav == nab.STAV_MALO_DAT and o.duvod == "malo_dni"
    assert o.navrh_min is None


def test_nabeh_bez_korekci_nevim_2026_10_02():
    o = nab.odhad_nabehu([], subtyp="fiasp", dia=240, peak_dnes=55, iteraci=10)
    assert o.stav == nab.STAV_MALO_DAT and o.n_korekci == 0
    assert all(v["median_pokles_na_u"] is None for v in o.krivka.values())


def test_nabeh_bez_poklesu_nevim_2026_10_02():
    """Glykémie po korekci neklesla (medián ve 150 min ≤ 0) ⇒ „nevím"."""
    kor = _sada(20, 20, peak=45)
    plocha = [nab.Korekce(**{**k.__dict__, "poklesy": {t: 0.0 for t in nab.CASY_FITU}})
              for k in kor]
    o = nab.odhad_nabehu(plocha, subtyp="novorapid", dia=300, peak_dnes=75, iteraci=20)
    assert o.stav == nab.STAV_NEVIM and o.duvod == "bez_poklesu"
    assert o.nabeh_fit_min is None and o.navrh_min is None


# ═════════════════════════════════════════════════════════════════════════════
# Bootstrap
# ═════════════════════════════════════════════════════════════════════════════

def test_nabeh_bootstrap_interval_deterministicky_a_sirsi_se_sumem_2026_10_02():
    cisty = _sada(20, 20, peak=60, sum_=0.02)
    zasumeny = _sada(20, 20, peak=60, sum_=0.6, seed=11)
    a = nab.bootstrap_po_dnech(cisty, 300, iteraci=200, seed=5)
    b = nab.bootstrap_po_dnech(cisty, 300, iteraci=200, seed=5)
    assert a == b  # stejný seed ⇒ stejný interval
    od_c, do_c, plat_c = a
    od_z, do_z, _ = nab.bootstrap_po_dnech(zasumeny, 300, iteraci=200, seed=5)
    assert plat_c == 200
    assert od_c <= 60 <= do_c
    assert (do_z - od_z) > (do_c - od_c)


def test_nabeh_bootstrap_losuje_cele_dny_2026_10_02():
    """Korekce jednoho dne jdou do vzorku vždy spolu (bootstrap po dnech)."""
    kor = _sada(20, 10, peak=60)
    po_dnech = {}
    for k in kor:
        po_dnech.setdefault(k.den, 0)
        po_dnech[k.den] += 1
    assert set(po_dnech.values()) == {2}
    od, do, plat = nab.bootstrap_po_dnech(kor, 300, iteraci=100)
    assert plat == 100 and od == do == 60  # bez šumu ⇒ interval je bod


def test_nabeh_interval_pokryva_dnesni_beze_zmeny_2026_10_02():
    kor = _sada(20, 20, peak=75, sum_=0.05)
    o = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75, iteraci=200)
    assert o.stav == nab.STAV_BEZE_ZMENY and o.duvod == "interval_pokryva_dnesni"
    assert o.navrh_min is None


# ═════════════════════════════════════════════════════════════════════════════
# Návrh (jen „co by se navrhlo") — meze oref0, krok 10 min, ruční nastavení
# ═════════════════════════════════════════════════════════════════════════════

def test_nabeh_navrh_v_mezich_oref0_a_krok_max_10_min_2026_10_02():
    # Fiasp: fit 25 (pod mezí 35) ⇒ cíl 35; dnes 40 ⇒ návrh 35 (krok 5).
    assert nab.navrh_podle_runbooku("fiasp", 360, 40, 25, (25, 30))[:2] == (35, nab.STAV_NAVRH)
    # NovoRapid: fit 30 (mez 50) ⇒ cíl 50; dnes 75 ⇒ krok jen 10 ⇒ 65.
    assert nab.navrh_podle_runbooku("novorapid", 300, 75, 30, (25, 35))[0] == 65
    # pomalejší náběh: fit 140 ⇒ mez 120; dnes 75 ⇒ 85.
    n, s, d = nab.navrh_podle_runbooku("novorapid", 360, 75, 140, (130, 150))
    assert (n, s, d) == (85, nab.STAV_NAVRH, "pomalejsi_nabeh")
    # A5: DIA 240 ⇒ vrchol nejvýš 115.
    assert nab.navrh_podle_runbooku("novorapid", 240, 110, 150, (140, 150))[0] == 115
    # Dnes už na mezi a fit ještě níž ⇒ beze změny („mez oref0").
    assert nab.navrh_podle_runbooku("fiasp", 360, 35, 25, (25, 30))[1:] == (
        nab.STAV_BEZE_ZMENY, "mez_oref0")


def test_nabeh_rucni_nastaveni_jen_ukaze_2026_10_02():
    """Kdo si hodnoty nastavil sám, tomu se nic nepřepíše — odhad se jen
    označí (fáze 2 ukáže 🔬 návrh bez nabídky)."""
    kor = _sada(20, 20, peak=45, sum_=0.05)
    o = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75,
                         zdroj_nastaveni="uzivatel", iteraci=100)
    assert o.detail["rucni_nastaveni"] is True
    # 🟡 R6 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # `migrace` = dnešní hodnoty uživatele z doby před B7 ⇒ ruční (dřív False).
    o2 = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75,
                          zdroj_nastaveni="migrace", iteraci=100)
    assert o2.detail["rucni_nastaveni"] is True
    o3 = nab.odhad_nabehu(kor, subtyp="novorapid", dia=300, peak_dnes=75,
                          zdroj_nastaveni="vychozi_v1", iteraci=100)
    assert o3.detail["rucni_nastaveni"] is False


# ═════════════════════════════════════════════════════════════════════════════
# Čisté korekce = dotaz 2b
# ═════════════════════════════════════════════════════════════════════════════

def _cgm_rovne(ts, hodnota=10.0, od=-30, do=200, senzor="libre_linkup"):
    return [nab.BodCgm(ts=ts + timedelta(minutes=m), value=hodnota, senzor=senzor)
            for m in range(od, do, 5)]


def test_ciste_korekce_podle_dotazu_2b_2026_10_02():
    ts = T0
    D = nab.Davka
    davky = [
        D(1, ts, 2.0, "novorapid"),                                   # OK
        D(2, ts + timedelta(days=1), 2.0, "novorapid", meal_event_id=5),  # k jídlu ⇒ ne
        D(3, ts + timedelta(days=2), 0.4, "novorapid"),               # < 0,5 U
        D(4, ts + timedelta(days=3), 20.5, "novorapid"),              # > 20 U
        D(5, ts + timedelta(days=4), 2.0, "novorapid"),               # jídlo 3 h před
        D(6, ts + timedelta(days=5), 2.0, "novorapid"),               # dávka 4 h před
        D(7, ts + timedelta(days=5) - timedelta(hours=4), 1.0, "novorapid", meal_event_id=9),
        D(8, ts + timedelta(days=6), 2.0, "novorapid"),               # záchrana před
        D(9, ts + timedelta(days=7), 2.0, "novorapid"),               # start 6,9
        D(10, ts + timedelta(days=8), 2.0, "novorapid"),              # dávka 4 h 5 min před ⇒ OK
        D(11, ts + timedelta(days=8) - timedelta(hours=4, minutes=5), 0.4, "novorapid"),
        D(12, ts + timedelta(days=9), 2.0, "novorapid"),              # jídlo v 70. min ⇒ orez
    ]
    jidla = [ts + timedelta(days=4, hours=-2, minutes=-59),
             ts + timedelta(days=9, minutes=70)]
    zachrany = [ts + timedelta(days=6, minutes=-30)]
    body = []
    for d in davky:
        body += _cgm_rovne(d.ts, 6.9 if d.id == 9 else 10.0)
    kor, pocty = nab.ciste_korekce(davky, jidla, zachrany, body)
    ids = sorted(k.davka_id for k in kor)
    assert ids == [1, 10, 12]
    assert pocty["jidlo_3h_pred"] == 1
    assert pocty["zachrana_3h_pred"] == 1
    assert pocty["start_pod_limitem"] == 1
    assert pocty["jina_davka_4h_pred"] >= 1
    orez = next(k for k in kor if k.davka_id == 12)
    assert orez.cisty_min == 70
    assert orez.poklesy[30] == 0.0 and orez.poklesy[60] == 0.0
    assert orez.poklesy[90] is None and orez.poklesy[150] is None  # nevím, ne 0


def test_bez_cgm_pred_korekce_vypadne_2026_10_02():
    d = nab.Davka(1, T0, 2.0, "novorapid")
    kor, pocty = nab.ciste_korekce([d], [], [], _cgm_rovne(T0, od=5))
    assert kor == [] and pocty["bez_cgm_pred"] == 1


def test_chybi_cgm_v_case_je_none_ne_nula_2026_10_02():
    d = nab.Davka(1, T0, 2.0, "novorapid")
    body = [b for b in _cgm_rovne(T0) if not (75 <= (b.ts - T0).total_seconds() / 60 <= 105)]
    kor, _ = nab.ciste_korekce([d], [], [], body)
    assert kor[0].poklesy[90] is None and kor[0].poklesy[60] == 0.0


def test_nabeh_jeden_senzor_nemicha_body_2026_10_02():
    """Prioritní senzor vyhrává; body druhého se do korekce nepřimíchají.
    Bez priority vyhraje senzor s víc body."""
    d = nab.Davka(1, T0, 2.0, "novorapid")
    dexcom = _cgm_rovne(T0, 10.0, senzor="dexcom_share")[::3]     # řídký
    libre = [nab.BodCgm(ts=b.ts, value=b.value - 1.0, senzor="libre_linkup")
             for b in _cgm_rovne(T0, 10.0)]
    kor, _ = nab.ciste_korekce([d], [], [], dexcom + libre, prioritni="dexcom_share")
    assert kor[0].senzor == "dexcom_share" and kor[0].start == 10.0
    kor2, _ = nab.ciste_korekce([d], [], [], dexcom + libre, prioritni=None)
    assert kor2[0].senzor == "libre_linkup" and kor2[0].start == 9.0
    # prioritní bez startu ⇒ druhý senzor
    kor3, _ = nab.ciste_korekce([d], [], [], [b for b in dexcom if b.ts > T0] + libre,
                                prioritni="dexcom_share")
    assert kor3[0].senzor == "libre_linkup"


def test_nabeh_zvlast_pro_kazdy_inzulin_2026_10_02():
    kor = _sada(16, 16, peak=45, subtyp="fiasp") + [
        nab.Korekce(**{**k.__dict__, "davka_id": k.davka_id + 500})
        for k in _sada(16, 16, peak=90, dia=360, subtyp="novorapid")
    ]
    skup = nab.podle_subtypu(kor)
    assert set(skup) == {"fiasp", "novorapid"}
    f = nab.odhad_nabehu(skup["fiasp"], subtyp="fiasp", dia=300, peak_dnes=55, iteraci=50)
    r = nab.odhad_nabehu(skup["novorapid"], subtyp="novorapid", dia=360, peak_dnes=75,
                         iteraci=50)
    assert f.nabeh_fit_min == 45 and r.nabeh_fit_min == 90


def test_rychly_inzulin_podle_2b_2026_10_02():
    assert nab.je_rychla_2b("rapid") and nab.je_rychla_2b("Lyumjev")
    assert not nab.je_rychla_2b("long") and not nab.je_rychla_2b(None)


# ═════════════════════════════════════════════════════════════════════════════
# 🔒 Nic se nemění: nastavení B7, IOB, výpočet dávky
# ═════════════════════════════════════════════════════════════════════════════

def _nacti_skript():
    return importlib.import_module("scripts.prepocet_nabehu_inzulinu")


class _FakeSession:
    def __init__(self):
        self.pridano = []
        self.flush_volani = 0

    def add(self, x):
        self.pridano.append(x)

    async def flush(self):
        self.flush_volani += 1

    async def execute(self, *a, **k):  # pragma: no cover — nesmí se volat
        raise AssertionError("skript s nacti_data nesmí sahat do DB")


def _data_uzivatele(skript, kor_sada):
    davky, body = [], []
    rng = random.Random(3)
    for i in range(18):
        d, b = _korekce_modelova(i, den=i, peak=45, sum_=0.05, rng=rng)
        davky.append(d)
        body.extend(b)

    async def nacti_cgm(a, b):
        return [x for x in body if a <= x.ts <= b]

    nast = {s: (p["dia"], p["peak"], "migrace") for s, p in ip.PARAMETRY_PRED_B7.items()}
    return skript.DataUzivatele(davky=davky, jidla=[], zachrany=[], prioritni=None,
                                nastaveni=nast, nacti_cgm=nacti_cgm)


def test_vypocet_nabehu_nemeni_nastaveni_ani_iob_2026_10_02():
    """🔒 Přepočet náběhu (i s ``--apply``) přidá JEN řádky
    ``iob_nabeh_odhady``; parametry IOB (B7), tabulky a IOB jsou beze změny;
    nanečisto nepřidá nic."""
    from models.iob_parametry import IobNabehOdhad

    skript = _nacti_skript()
    pred_params = copy.deepcopy(INSULIN_SUBTYPE_PARAMS)
    pred_sablona = copy.deepcopy(ip.SABLONA_V1)
    davky_iob = [SimpleNamespace(amount=3.0, timestamp=T0, insulin_type="rapid",
                                 insulin_name="NovoRapid", insulin_subtype="novorapid")]
    iob_pred = calculate_iob_at_time(davky_iob, T0 + timedelta(minutes=90))
    par = ip.parametry_pred_b7()
    iob_pred_b7 = calculate_iob_at_time(davky_iob, T0 + timedelta(minutes=90), iob_params=par)

    ted = T0 + timedelta(days=30)

    async def nacti(session, uid, od, do):
        return _data_uzivatele(skript, None)

    for apply in (False, True):
        s = _FakeSession()
        souhrn = asyncio.run(skript.prepocet(
            s, apply=apply, user_ids=[1], dni=60, ted=ted, nacti_data=nacti,
            vypis=lambda _x: None, iteraci=50))
        odhady = souhrn["uzivatele"][1]["odhady"]
        assert odhady and odhady[0]["nabeh_fit_min"] == 45
        if apply:
            assert s.pridano and all(isinstance(x, IobNabehOdhad) for x in s.pridano)
            assert s.pridano[0].dia_min == 300 and s.pridano[0].peak_aktualni_min == 75
        else:
            assert s.pridano == [] and s.flush_volani == 0

    assert INSULIN_SUBTYPE_PARAMS == pred_params
    assert ip.SABLONA_V1 == pred_sablona
    assert calculate_iob_at_time(davky_iob, T0 + timedelta(minutes=90)) == iob_pred
    assert calculate_iob_at_time(davky_iob, T0 + timedelta(minutes=90),
                                 iob_params=par) == iob_pred_b7


def test_kod_nabehu_nezapisuje_nastaveni_ani_nesaha_na_vypocet_2026_10_02():
    """Statická pojistka: modul ani skript nevolají zápis nastavení B7, nesahají
    na ``user_iob_settings`` / ``iob_timeline`` a nikdo z výpočtu dávky ani IOB
    modul náběhu neimportuje (nanečisto)."""
    zakazane = ("uloz_nastaveni", "UserIobSetting(", "zkopiruj_sablonu",
                "IOBTimeline", "recalculate_iob", "run_iob_recalc", ".delete(")
    for soubor in ("services/iob_nabeh.py", "scripts/prepocet_nabehu_inzulinu.py"):
        text = (BACKEND / soubor).read_text(encoding="utf-8")
        for z in zakazane:
            assert z not in text, f"{soubor}: {z}"
    for soubor in ("services/bolus_calculator_service.py", "services/iob_service.py",
                   "services/iob_parametry.py"):
        strom = ast.parse((BACKEND / soubor).read_text(encoding="utf-8"))
        for uzel in ast.walk(strom):
            if isinstance(uzel, (ast.Import, ast.ImportFrom)):
                jmena = [a.name for a in uzel.names] + [getattr(uzel, "module", "") or ""]
                assert not any("iob_nabeh" in j for j in jmena), soubor


def test_skript_vychozi_je_nanecisto_a_registruje_vse_2026_10_02():
    text = (BACKEND / "scripts" / "prepocet_nabehu_inzulinu.py").read_text(encoding="utf-8")
    assert "pkgutil.iter_modules(_models_pkg.__path__)" in text
    skript = _nacti_skript()
    assert skript.main(["--apply", "--dry-run"]) == 2


def test_migrace_0102_aditivni_2026_10_02():
    cesta = BACKEND / "migrations" / "versions" / "0102_iob_nabeh_odhady.py"
    spec = importlib.util.spec_from_file_location("m0102", cesta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0102", "0101")
    strom = ast.parse(cesta.read_text(encoding="utf-8"))
    upgrade = next(u for u in strom.body if isinstance(u, ast.FunctionDef) and u.name == "upgrade")
    volani = {n.func.attr for n in ast.walk(upgrade)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "create_table" in volani
    assert not volani & {"drop_table", "drop_column", "alter_column", "execute"}


def test_model_a_registr_vlastnenych_tabulek_2026_10_02():
    import models
    from models.iob_parametry import IobNabehOdhad
    from services.data_subject_service import OWNED_TABLES

    assert models.IobNabehOdhad is IobNabehOdhad
    assert IobNabehOdhad.__tablename__ == "iob_nabeh_odhady"
    assert any(t.key == "iob_nabeh_odhady" for t in OWNED_TABLES)
    sloupce = {c.name for c in IobNabehOdhad.__table__.columns}
    # všechny výsledky nullable (DK11: chybějící = NULL, ne 0)
    for s in ("nabeh_fit_min", "interval_od_min", "interval_do_min", "navrh_min"):
        assert s in sloupce and IobNabehOdhad.__table__.c[s].nullable


def test_popis_radku_pro_mobil_nevim_je_none_2026_10_02():
    o = nab.odhad_nabehu(_sada(5, 5, peak=45), subtyp="fiasp", dia=240, peak_dnes=55,
                         zdroj_nastaveni="migrace", iteraci=10)
    r = SimpleNamespace(**{k: v for k, v in o.to_dict().items()
                           if k not in ("krivka",)},
                        created_at=datetime(2026, 10, 2, tzinfo=timezone.utc))
    p = nab.popis_radku(r)
    assert p["stav"] == "malo_dat"
    assert p["nabeh_fit_min"] is None and p["navrh_min"] is None
    assert p["min_korekci"] == 15 and p["min_dni"] == 10
    assert p["spocitano"].startswith("2026-10-02")
    # 🟡 R6 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # zdroj `migrace` je nově ruční nastavení (dřív False).
    assert p["rucni_nastaveni"] is True
