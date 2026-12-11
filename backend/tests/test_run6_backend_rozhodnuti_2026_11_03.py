"""RUN6 — backendová rozhodnutí majitele 3. 11. 2026.

🗣️ Majitel 3. 11. 2026 v chatu: *„1 -> jednoznacne A“*, *„2 -> A“* (+ R-2 a/b/c,
K-F9D-1, čtečka Modelu B). Každý test „dnes spadne → po opravě projde“.

  1. K-Z133-1 — průměrný TDD jen z 14 UZAVŘENÝCH místních dnů (⭐ schválená
     změna VSTUPU dávky; dny bez dávek dál mimo jmenovatel).
  2. K-U3-2 — `cgm_before` protokolu jídla ⛔ ze smazaného ručního měření.
  3. R-2 a — spánek / Oura / kroky v reportu jen za uzavřené dny.
  4. R-2 b — box „Poslední jídlo do vašeho cíle: 0 z N dní“ šedě (ne zeleně).
  5. R-2 c — kvalita dat v reportu: jídla do včerejška; ⛔ mobil beze změny.
  6. K-F9D-1 — Dexcom Share: nejvýš 2 pokusy navíc na jednu meškající hodnotu.
  7. Model B čtečka — prázdný `insulin_subtype` = nevíme ⇒ mimo IOB (spočítáno).

Bez DB:  python -m pytest tests/test_run6_backend_rozhodnuti_2026_11_03.py -q -m "not db"
"""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

import services.bolus_calculator_service as bcs
from tests.test_bolus_golden import FakeDb, FakeResult
from utils.insulin_types import uzavrene_dny

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PRAHA = ZoneInfo("Europe/Prague")
UTC = timezone.utc


class _ZmrazenyCas(datetime):
    okamzik: datetime = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)

    @classmethod
    def now(cls, tz=None):  # noqa: D102
        return cls.okamzik.astimezone(tz) if tz else cls.okamzik.replace(tzinfo=None)


@pytest.fixture
def zmrazit(monkeypatch):
    def _nastav(okamzik: datetime):
        _ZmrazenyCas.okamzik = okamzik
        monkeypatch.setattr(bcs, "datetime", _ZmrazenyCas)
    return _nastav


# ═════════════════════════════════════════════════════════════════════════════
# 1. K-Z133-1 — TDD z 14 celých uzavřených dnů
# ═════════════════════════════════════════════════════════════════════════════

def _davky_40_u_denne(do: datetime, dni_zpet: int = 20):
    """40 U / den = 4 × 10 U v 01:00, 07:00, 13:00, 19:00 PRAŽSKÉHO času,
    jen dávky ≤ `do` (rozjetý dnešek má tedy méně než 40 U)."""
    dnes = do.astimezone(PRAHA).date()
    out = []
    for i in range(dni_zpet, -1, -1):
        den = dnes - timedelta(days=i)
        for h in (1, 7, 13, 19):
            ts = datetime(den.year, den.month, den.day, h, 0, tzinfo=PRAHA)
            if ts <= do:
                out.append(SimpleNamespace(insulin_type="rapid", amount=10.0,
                                           timestamp=ts))
    return out


#: Okamžiky přes celý den + oba přechody času 2026 (29. 3. letní, 25. 10. zimní)
#: — okno 14 dnů přes přechod i den hned po něm.
_OKAMZIKY_TDD = [
    datetime(2026, 11, 3, 0, 30, tzinfo=PRAHA),
    datetime(2026, 11, 3, 6, 30, tzinfo=PRAHA),
    datetime(2026, 11, 3, 12, 30, tzinfo=PRAHA),
    datetime(2026, 11, 3, 18, 30, tzinfo=PRAHA),
    datetime(2026, 11, 3, 23, 30, tzinfo=PRAHA),
    datetime(2026, 3, 30, 10, 0, tzinfo=PRAHA),    # den po začátku letního času
    datetime(2026, 4, 5, 13, 30, tzinfo=PRAHA),    # 23h den uvnitř okna
    datetime(2026, 10, 26, 0, 30, tzinfo=PRAHA),   # den po konci letního času
    datetime(2026, 11, 1, 20, 0, tzinfo=PRAHA),    # 25h den uvnitř okna
]


@pytest.mark.parametrize("okamzik", _OKAMZIKY_TDD, ids=lambda o: o.isoformat())
async def test_tdd_cele_dny_2026_11_03(zmrazit, okamzik):
    """Konstantních 40 U/den ⇒ VŽDY 40,0 ze 14 dnů, v kteroukoli hodinu
    i přes přechod času. Dnes spadne: okno „teď − 14 × 24 h“ bralo rozjetý
    dnešek (+ zbytek dne před 14 dny) ⇒ např. ve 12:30 průměr 37,3 z 15 dnů."""
    zmrazit(okamzik.astimezone(UTC))
    db = FakeDb([FakeResult(scalars_all=_davky_40_u_denne(okamzik))])
    assert await bcs._get_tdd_stats(db, 1) == (40.0, 14)
    assert db.remaining == 0 and db.consumed == 1  # ⛔ žádný dotaz navíc


async def test_tdd_cele_dny_dny_bez_davek_mimo_jmenovatel_2026_11_03(zmrazit):
    """Sémantika chybějících dnů BEZE ZMĚNY: 3 uzavřené dny po 40 U + 11 dnů
    bez dávek ⇒ 40,0 ze 3 dnů (⛔ 40 × 3 / 14). Dnešní dávka se nepočítá."""
    ted = datetime(2026, 11, 3, 15, 0, tzinfo=PRAHA)
    zmrazit(ted.astimezone(UTC))
    davky = [d for d in _davky_40_u_denne(ted, dni_zpet=3)]
    db = FakeDb([FakeResult(scalars_all=davky)])
    assert await bcs._get_tdd_stats(db, 1) == (40.0, 3)


def test_uzavrene_dny_hranice_2026_11_03():
    from datetime import date

    dnes = date(2026, 11, 3)
    mapa = {dnes - timedelta(days=k): float(k) for k in range(0, 17)}
    vysledek = uzavrene_dny(mapa, dnes=dnes, pocet_dnu=14)
    assert sorted(vysledek) == [dnes - timedelta(days=k) for k in range(14, 0, -1)]
    assert dnes not in vysledek and dnes - timedelta(days=15) not in vysledek


@pytest.mark.db
async def test_tdd_cele_dny_skutecna_db_2026_11_03(db, test_user, zmrazit):
    """Táž věc přes skutečný SQL dotaz (okno dotazu + pásmo pacienta)."""
    from models.insulin_dose import InsulinDose
    from models.user_profile import UserProfile

    ted = datetime(2026, 11, 3, 12, 30, tzinfo=PRAHA)
    zmrazit(ted.astimezone(UTC))
    db.add(UserProfile(user_id=test_user.id, timezone="Europe/Prague"))
    for d in _davky_40_u_denne(ted):
        db.add(InsulinDose(
            user_id=test_user.id, amount=d.amount, insulin_type="rapid",
            insulin_name="NovoRapid", timestamp=d.timestamp.astimezone(UTC),
            source="manual", idempotency_key=str(uuid.uuid4())))
    await db.flush()
    assert await bcs._get_tdd_stats(db, test_user.id) == (40.0, 14)


# ═════════════════════════════════════════════════════════════════════════════
# 2. K-U3-2 — smazané ruční měření ⛔ „glykémie před jídlem“
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.db
async def test_cgm_before_ignoruje_smazane_rucni_mereni_2026_11_03(db, test_user, test_meal):
    """Dnes spadne: smazané ruční 4,0 přesně v čase jídla vyhrálo nad
    skutečným bodem 8,0 o 5 min později."""
    import services.meal_protocol_service as mps
    from models.glucose_reading import GlucoseReading
    from models.meal_event import MealEvent
    from models.meal_protocol import MealProtocol

    t = (datetime.now(UTC) - timedelta(days=1)).replace(hour=11, minute=0,
                                                        second=0, microsecond=0)
    db.add(GlucoseReading(user_id=test_user.id, value=4.0, timestamp=t,
                          source="manual", is_calibration=False, is_deleted=True,
                          idempotency_key=str(uuid.uuid4())))
    db.add(GlucoseReading(user_id=test_user.id, value=8.0,
                          timestamp=t + timedelta(minutes=5), source="dexcom",
                          is_calibration=False, is_deleted=False,
                          idempotency_key=str(uuid.uuid4())))
    me = MealEvent(user_id=test_user.id, meal_id=test_meal.id,
                   meal_name_snapshot=test_meal.name,
                   idempotency_key=str(uuid.uuid4()), timestamp=t,
                   portion_value=1.0, portion_unit="porce", source="mobile")
    db.add(me)
    await db.flush()
    await mps.build_protocol(db, test_user.id, me.id)
    p = (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me.id)
        .execution_options(populate_existing=True))).scalars().first()
    assert p is not None
    assert p.cgm_before == 8.0


def test_cgm_before_dotaz_ma_filtr_is_deleted_2026_11_03():
    zdroj = (BACKEND_ROOT / "services" / "meal_protocol_service.py").read_text(
        encoding="utf-8")
    blok = zdroj.split("# CGM before meal (±7.5 min)", 1)[1].split("cgm_before = cgm_r.scalar()", 1)[0]
    assert "GlucoseReading.is_deleted.is_(False)" in blok


# ═════════════════════════════════════════════════════════════════════════════
# 3. R-2 a — spánek / Oura / kroky jen za uzavřené dny
# ═════════════════════════════════════════════════════════════════════════════

async def test_kroky_x_glykemie_horni_mez_vcera_2026_11_03(monkeypatch):
    """Dnes spadne: resolver kroků dostal horní mez DNEŠEK."""
    import routers.export_report as er

    zachyceno = {}

    class _Stop(Exception):
        pass

    async def _resolve(db, user_id, metric, od, do, user_prefs=None):
        zachyceno["od"], zachyceno["do"] = od, do
        raise _Stop

    monkeypatch.setattr(er._wear_prio, "resolve_daily", _resolve)
    with pytest.raises(_Stop):
        await er.calculate_activity_cgm(1, None, datetime.now(UTC) - timedelta(days=14))
    dnes = er.to_local(datetime.now(UTC)).date()
    assert zachyceno["do"] == dnes - timedelta(days=1)


def test_spanek_a_oura_volani_s_uzavrenymi_dny_2026_11_03():
    """Kostra: volání spánkových analýz a Oura bloku nesou horní mez včera."""
    zdroj = (BACKEND_ROOT / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert "calc_sleep_cgm_corr(current_user.id, db, period_from, _r2a_vcera" in zdroj
    assert "calc_sleep_phases(current_user.id, db, period_from, _r2a_vcera" in zdroj
    assert "_oura_to_date = _today_local.date() - timedelta(days=1)" in zdroj
    assert "_oura_to_date = _today_local.date()\n" not in zdroj


@pytest.mark.db
async def test_report_n_analyz_spanku_a_kroku_jen_uzavrene_dny_2026_11_03(db, test_user):
    """Celá cesta reportu (data AŽ DO TEĎ, i dnešek): n korelací spánek /
    kroky × glykémie, „Složení spánku (N nocí)“ ⛔ víc než 14. Dnes spadne
    („15 nocí s daty“ vedle hlavičky „Dnes není zahrnuto“)."""
    import re

    from tests.test_r1_sanity_renderu_2026_10_06 import (
        _DNI,
        _N_ANALYZY_R19,
        _fold,
        _render_db,
        _txt,
    )

    html = await _render_db(db, test_user.id, "cs")
    t = _fold(_txt(html))
    nalezy = _N_ANALYZY_R19.findall(t)
    assert nalezy, "n analýz spánku / kroků nenalezena"
    cisla = [int(n) for f in nalezy for n in re.findall(r"\d+", f)[-1:]]
    assert max(cisla) <= _DNI, (cisla, nalezy)


# ═════════════════════════════════════════════════════════════════════════════
# 4. R-2 b — „0 z N dní“ neutrálně šedě
# ═════════════════════════════════════════════════════════════════════════════

def test_posledni_jidlo_do_cile_nula_sede_2026_11_03():
    from tests.test_r1_7_rady_drobnosti_2026_10_06 import _ew, _render

    h = _render(_ew(21.0))   # vždy po cíli ⇒ 0 z 6
    veta = "Poslední jídlo do vašeho nastaveného cíle 19:00: <b>0</b> z 6 dní."
    i = h.index(veta)
    div = h[h.rindex("<div", 0, i):i]
    assert "#E8F5E9" not in div and "#2E7D32" not in div  # ⛔ zelená
    assert "background:#f5f5f5;border-left:4px solid #9E9E9E" in div


def test_posledni_jidlo_do_cile_vic_nez_nula_zelene_2026_11_03():
    from tests.test_r1_7_rady_drobnosti_2026_10_06 import _ew, _render

    h = _render(_ew(18.0))
    veta = "&#10003; Poslední jídlo do vašeho nastaveného cíle 19:00: <b>6</b> z 6 dní."
    i = h.index(veta)
    div = h[h.rindex("<div", 0, i):i]
    assert "background:#E8F5E9;border-left:4px solid #2E7D32" in div


# ═════════════════════════════════════════════════════════════════════════════
# 5. R-2 c — kvalita dat v reportu do včerejška, mobil beze změny
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.db
async def test_kvalita_jidel_report_uzavrene_dny_mobil_beze_zmeny_2026_11_03(db, test_user):
    """1 jídlo v uzavřených dnech + 5 dnešních, období 14 dní (práh 4,2).
    Mobil (`warnings`, `completeness_pct`, `has_meal_data`) BEZE ZMĚNY
    = s dneškem (6 jídel ⇒ bez varování). Report (`report_*`) jen do
    včerejška (1 jídlo ⇒ varování „málo jídel“, nižší kompletnost).
    Dnes spadne: pole `report_*` neexistují a report četl `warnings`."""
    from models.meal_event import MealEvent
    from routers.export_report import build_report_data
    from tests.test_report_builder_parity_l05 import (
        _prague_midnight_utc,
        _seed_rich_dataset,
    )
    from utils.i18n import translator

    await _seed_rich_dataset(db, test_user.id)   # 1 jídlo předevčírem
    dnes0 = _prague_midnight_utc(0)
    for i in range(5):
        db.add(MealEvent(user_id=test_user.id, timestamp=dnes0 + timedelta(seconds=i + 1),
                         meal_name_snapshot="Dnesni", portion_value=1.0,
                         portion_unit="porce", idempotency_key=str(uuid.uuid4()),
                         source="test"))
    await db.flush()
    data = await build_report_data(test_user, 14, db)
    q = data.quality
    malo = translator("cs")("report.quality.few_meals", count=1, days=14)
    malo6 = translator("cs")("report.quality.few_meals", count=6, days=14)
    # 📱 mobil: s dneškem (jako dřív)
    assert q.has_meal_data is True
    assert malo not in q.warnings and malo6 not in q.warnings
    # 🩺 report: do včerejška
    assert q.report_meal_count_closed == 1
    assert malo in q.report_warnings
    assert q.report_completeness_pct < q.completeness_pct
    # ostatní varování v témže pořadí
    assert [w for w in q.report_warnings if w != malo] == q.warnings


def test_report_html_cte_report_pole_kvality_2026_11_03():
    zdroj = (BACKEND_ROOT / "routers" / "report_html.py").read_text(encoding="utf-8")
    assert "data.quality.report_warnings" in zdroj
    assert "data.quality.report_completeness_pct" in zdroj


# ═════════════════════════════════════════════════════════════════════════════
# 6. K-F9D-1 — Dexcom Share: ≤ 2 pokusy navíc na meškající hodnotu
# ═════════════════════════════════════════════════════════════════════════════

def _simuluj_dexcom(zpozdeni_s: int):
    """Poslední hodnota v T0; další se objeví v Dexcom Share v
    T0 + 300 + zpozdeni_s. Smyčka spí podle `next_sleep_seconds` se stavem."""
    import tasks.dexcom_sync as ds

    t0 = datetime(2026, 11, 3, 10, 0, tzinfo=UTC)
    prichod = t0 + timedelta(seconds=ds.CHECK_INTERVAL_SEC + zpozdeni_s)
    stav: dict = {}
    ted = t0 + timedelta(seconds=ds.CHECK_INTERVAL_SEC + ds.ALIGN_UPLOAD_LAG_SEC)  # zarovnaný tik
    spanky = []
    while ted < prichod:
        s = ds.next_sleep_seconds([(7, t0)], ted, stav)
        spanky.append(s)
        ted += timedelta(seconds=s)
    return spanky, ted, prichod, ds


def test_dexcom_meska_10_min_nejvys_2_navic_2026_11_03():
    """Dnes spadne: hodnota mešká 10 min ⇒ dřív pokus každou minutu až do
    15 min stáří (9 pokusů navíc). Teď nejvýš 2, pak běžných 5 min."""
    spanky, ted, prichod, ds = _simuluj_dexcom(600)
    navic = [s for s in spanky if s == ds.ALIGN_RETRY_SEC]
    assert len(navic) <= ds.ALIGN_MAX_EXTRA_POLLS == 2
    assert spanky[:2] == [ds.ALIGN_RETRY_SEC, ds.ALIGN_RETRY_SEC]
    assert all(s == ds.CHECK_INTERVAL_SEC for s in spanky[2:])
    # ⛔ opožděná hodnota se nezahodí: přijde nejpozději dalším běžným tikem
    assert ted - prichod <= timedelta(seconds=ds.CHECK_INTERVAL_SEC)


def test_dexcom_kratke_zpozdeni_porad_chyceno_minutovym_pokusem_2026_11_03():
    """Hodnota pozdě o 110 s ⇒ chycena 2. pokusem navíc (jako dřív)."""
    spanky, ted, prichod, ds = _simuluj_dexcom(110)
    assert spanky == [ds.ALIGN_RETRY_SEC, ds.ALIGN_RETRY_SEC]
    assert ted - prichod <= timedelta(seconds=ds.ALIGN_RETRY_SEC)


def test_dexcom_nova_hodnota_nuluje_pocitadlo_2026_11_03():
    import tasks.dexcom_sync as ds

    t0 = datetime(2026, 11, 3, 10, 0, tzinfo=UTC)
    stav: dict = {}
    pozde = t0 + timedelta(seconds=400)
    for _ in range(2):
        assert ds.next_sleep_seconds([(7, t0)], pozde, stav) == ds.ALIGN_RETRY_SEC
    assert ds.next_sleep_seconds([(7, t0)], pozde, stav) == ds.CHECK_INTERVAL_SEC
    # přišla nová hodnota ⇒ starý klíč pryč, nová hodnota má zase 2 pokusy
    t1 = t0 + timedelta(seconds=420)
    pozde1 = t1 + timedelta(seconds=400)
    assert ds.next_sleep_seconds([(7, t1)], pozde1, stav) == ds.ALIGN_RETRY_SEC
    assert (7, t0) not in stav


def test_dexcom_pocitadlo_per_uzivatel_2026_11_03():
    """Jiný uživatel se stejně starou hodnotou má vlastní 2 pokusy."""
    import tasks.dexcom_sync as ds

    t0 = datetime(2026, 11, 3, 10, 0, tzinfo=UTC)
    stav: dict = {}
    pozde = t0 + timedelta(seconds=400)
    for _ in range(2):
        ds.next_sleep_seconds([(1, t0)], pozde, stav)
    assert ds.next_sleep_seconds([(1, t0), (2, t0)], pozde, stav) == ds.ALIGN_RETRY_SEC
    assert stav[(2, t0)] == 1 and stav[(1, t0)] == 2


# ═════════════════════════════════════════════════════════════════════════════
# 7. Model B čtečka — prázdný subtyp = nevíme ⇒ mimo IOB
# ═════════════════════════════════════════════════════════════════════════════

def _export_model_b(tmp_path, subtyp_d3: str):
    (tmp_path / "model_b_meta.csv").write_text(
        "export_schema_version,timezone\nmodel-b-m0-export-v2,Europe/Prague\n",
        encoding="utf-8")
    (tmp_path / "model_b_meal_events.csv").write_text(
        "meal_event_id,timestamp,created_at,updated_at,deleted_at,estimated_carbs,"
        "meal_id,portion_value,portion_unit,catalog_carbs_grams,"
        "catalog_default_portion_value,catalog_default_portion_unit,"
        "catalog_created_at,catalog_updated_at\n"
        "m1,2026-01-01 12:00:00+00,2026-01-01 11:55:00+00,2026-01-01 12:01:00+00,,,"
        "food1,1,porce,30,1,porce,2025-12-01 00:00:00+00,2025-12-01 00:00:00+00\n",
        encoding="utf-8")
    (tmp_path / "model_b_insulin_doses.csv").write_text(
        "dose_id,amount,timestamp,created_at,source,insulin_type,"
        "insulin_subtype,meal_event_id,is_prime,is_deleted\n"
        "d1,4,2026-01-01 12:00:00+00,2026-01-01 12:01:00+00,novopen6,rapid,fiasp,m1,f,f\n"
        "d2,2,2026-01-01 15:00:00+00,2026-01-01 15:01:00+00,novopen6,rapid,fiasp,,f,f\n"
        f"d3,1,2026-01-01 16:00:00+00,2026-01-01 16:01:00+00,novopen6,rapid,{subtyp_d3},,f,f\n",
        encoding="utf-8")
    (tmp_path / "model_b_meal_responses.csv").write_text(
        "meal_event_id,baseline_cgm,auc_value,peak_value,peak_time_min,"
        "cgm_coverage_pct,is_clean,bolus_timing_min,calculated_at\n", encoding="utf-8")
    (tmp_path / "m0_glucose_readings.csv").write_text(
        "reading_id,value,timestamp,source,sensor_token,is_calibration,is_deleted,created_at\n"
        "g1,6,2026-01-01 12:00:00+00,dexcom,s1,f,f,2026-01-01 12:00:00+00\n",
        encoding="utf-8")
    offline = tmp_path / "meal_catalog_carbs_estimate.csv"
    offline.write_text("meal_id,name,carbs_grams_estimate,confidence,note\n", encoding="utf-8")
    from services.model_b_personal_data import load_personal_model_b_export

    return load_personal_model_b_export(tmp_path, offline_carbs_path=offline)


def test_model_b_prazdny_subtyp_mimo_iob_a_spocitano_2026_11_03(tmp_path):
    """Dnes spadne: d3 bez subtypu šla do IOB jako „novorapid“ (vymyšlená
    křivka). Teď: mimo IOB, počet + ID v inventáři (DK11)."""
    ds = _export_model_b(tmp_path, "")
    v_iob = [e.event_id for e in ds.subject.insulin]
    assert v_iob == ["d1", "d2"]
    assert all(e.insulin_subtype != "novorapid" for e in ds.subject.insulin)
    assert ds.inventory["iob_excluded_unknown_subtype_dose_count"] == 1
    assert ds.inventory["iob_excluded_unknown_subtype_dose_ids"] == ["d3"]
    assert ds.inventory["iob_reconstruction_dose_count"] == 2
    assert ds.subject.metadata["iob_excluded_unknown_subtype_dose_count"] == 1
    # dávka sama zůstává v počtu záznamů / platných rychlých dávek
    assert ds.inventory["valid_rapid_dose_count"] == 3
    # akce jídla (d1, subtyp známý) beze změny
    assert [a.action_id for a in ds.actions] == ["d1"]


def test_model_b_znamy_subtyp_beze_zmeny_2026_11_03(tmp_path):
    ds = _export_model_b(tmp_path, "fiasp")
    assert [e.event_id for e in ds.subject.insulin] == ["d1", "d2", "d3"]
    assert ds.inventory["iob_excluded_unknown_subtype_dose_count"] == 0


def test_model_b_ctecka_neni_v_zive_kalkulacce_2026_11_03():
    """⛔ Živá kalkulačka / IOB čtečku Modelu B nevolají (jen výzkumné
    skripty a konstanta verze v manifestu exportu)."""
    import re

    vadne = []
    for p in list((BACKEND_ROOT / "services").glob("*.py")) + list(
            (BACKEND_ROOT / "routers").glob("*.py")) + list(
            (BACKEND_ROOT / "tasks").glob("*.py")):
        if p.name == "model_b_personal_data.py":
            continue
        txt = p.read_text(encoding="utf-8")
        for m in re.finditer(r"^\s*(?:from|import)\s+services\.model_b_personal_data\b.*$",
                             txt, re.M):
            vadne.append((p.name, m.group(0).strip()))
    assert vadne == [("research_export_manifest.py",
                      "from services.model_b_personal_data import PERSONAL_EXPORT_SCHEMA_VERSION")], vadne
