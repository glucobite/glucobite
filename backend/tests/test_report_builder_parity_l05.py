"""L-05 (AUDIT-CODEX-3 2026-07) — parity testy report builderu (DB, marker `db`).

Overuji, ze po sjednoceni obou builderu do jednoho jadra (build_report_data)
davaji API endpoint /export/report-data a get_report_data_internal (verejny
HTML report) STEJNA cisla nad stejnym fixture datasetem:

- test_l05_api_json_equals_internal_model: end-to-end golden parity — JSON
  z realneho API endpointu == model_dump interniho builderu (po odecteni
  DOKUMENTOVANYCH rozdilu: generated_at casove razitko + advanced["trend"]/
  ["prev_period_diff"], ktere z principu pocita jen HTML cesta). Navic
  overuje snapshot side-effect: API cestou se snapshot NEuklada, interni ano.
- test_l05_sensor_active_fallback_*: puvodni HLAVNI divergence L-05 —
  fallback vetev sensor_active_percent (zadny kompletni den dat). API umelo
  z intervalu vzorkovani zvolit 1440 bodu/den (1min CGM), interni builder mel
  natvrdo 288 → jina cisla. Nyni obe cesty pouzivaji interval-aware vypocet.

⚠️  VYZADUJE realnou PostgreSQL test DB (stejny setup jako ostatni DB testy):

    docker compose -f docker/docker-compose.yml up -d db
    TEST_DATABASE_URL=postgresql+asyncpg://glucobite:PASSWORD@localhost:5432/glucobite_test \
        pytest tests/test_report_builder_parity_l05.py -v

    Preskoceni: pytest -m "not db"

Pozn.: datasety maji vzdy >10 cteni. ⚠️ Puvodne to bylo proto, ze jadro melo
pro n<=10 znamou latentni chybu na `hypo_ev` (gbite_wellness) a L-05 ji
zamerne NEMENILA — jen ji tady obchazela. Chyba (UnboundLocalError, shodila
CELY report) byla OPRAVENA 2026-08-28 a ma vlastni pokryti v
`tests/test_report_crash_guards_2026_08.py`.
⛔ Poucení, ktere stalo pul roku: „znama latentni chyba" zapsana JEN
v docstringu testu, ktery ji zamerne obchazi, se neopravi nikdy. Kdyz je
znama, patri k ni PADAJICI TEST.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.report_snapshot import ReportSnapshot
from routers.export_report import (
    REPORT_TZ,
    build_report_data,
    get_report_data_internal,
)

pytestmark = pytest.mark.db

_REPORT_URL = "/api/v1/export/report-data"


def _prague_midnight_utc(days_back: int = 0) -> datetime:
    """UTC instant prazske pulnoci pred `days_back` dny (wall-clock krok,
    stejne jako jadro reportu: period_to = _prague_midnight_utc(0))."""
    _today_local = datetime.now(REPORT_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return (_today_local - timedelta(days=days_back)).astimezone(timezone.utc)


def _add_cgm(db, user_id: int, ts: datetime, value: float, key: str) -> None:
    db.add(GlucoseReading(
        user_id=user_id, value=value, timestamp=ts,
        source="libre_api", is_calibration=False, is_deleted=False,
        idempotency_key=key))


async def _snapshot_count(db, user_id: int) -> int:
    return (await db.execute(
        select(func.count()).select_from(ReportSnapshot)
        .where(ReportSnapshot.user_id == user_id))).scalar() or 0


async def _seed_rich_dataset(db, user_id: int) -> None:
    """2 kompletni prazske dny 5min CGM (TIR + TAR usek + hypo dip) + inzulin
    (bolus s vazbou na jidlo, korekce, bazal) + 1 jidlo. Deterministicke
    (zadny RNG, zadna zavislost na case behem dne) → oba buildery musi dat
    IDENTICKA cisla."""
    for day_back in (2, 3):
        day_start = _prague_midnight_utc(day_back)
        for i in range(288):  # 5min sit → kompletni den (complete-days vetev)
            if 150 <= i < 165:                      # ~12:30–13:45 hyper (>10)
                val = 12.4
            elif 60 <= i < 66 and day_back == 2:    # ~05:00–05:30 hypo dip
                val = 3.4
            else:
                val = 6.5 + (0.8 if i % 7 == 0 else 0.0) - (0.6 if i % 11 == 0 else 0.0)
            _add_cgm(db, user_id, day_start + timedelta(minutes=5 * i), val,
                     f"l05-cgm-{day_back}-{i}")

    d2 = _prague_midnight_utc(2)
    meal_ts = d2 + timedelta(hours=12)
    meal = MealEvent(
        user_id=user_id, timestamp=meal_ts,
        meal_name_snapshot="Testovaci obed", portion_value=2.0,
        portion_unit="porce", idempotency_key="l05-meal-1", source="test")
    db.add(meal)
    await db.flush()  # potrebujeme meal.id pro vazbu davky
    db.add(InsulinDose(
        user_id=user_id, amount=6.0, insulin_type="rapid", insulin_name="Fiasp",
        timestamp=meal_ts - timedelta(minutes=10), source="novopen6",
        idempotency_key="l05-ins-meal", is_deleted=False, is_prime=False,
        meal_event_id=meal.id))
    db.add(InsulinDose(
        user_id=user_id, amount=2.0, insulin_type="rapid", insulin_name="Fiasp",
        timestamp=d2 + timedelta(hours=16), source="novopen6",
        idempotency_key="l05-ins-corr", is_deleted=False, is_prime=False))
    db.add(InsulinDose(
        user_id=user_id, amount=18.0, insulin_type="long", insulin_name="Tresiba",
        timestamp=d2 + timedelta(hours=7), source="manual",
        idempotency_key="l05-ins-basal", is_deleted=False, is_prime=False))
    await db.flush()


# ═════════════════════════════════════════════════════════════════════════════
# 1) Golden parity: API JSON == internal model (nad stejnym datasetem)
# ═════════════════════════════════════════════════════════════════════════════

async def test_l05_api_json_equals_internal_model(client, auth_headers, test_user, db):
    """Realny endpoint (thin wrapper → jadro) a get_report_data_internal musi
    vratit IDENTICKA data. Jedine povolene rozdily jsou explicitne dokumentovane
    v build_report_data: generated_at (jiny okamzik volani) a advanced["trend"]
    + advanced["prev_period_diff"] (include_trend=True jen pro HTML cestu).
    Snapshot (M320) se uklada JEN interni cestou."""
    await _seed_rich_dataset(db, test_user.id)

    resp = await client.get(f"{_REPORT_URL}?days=14", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    api_json = resp.json()

    # API cesta NESMI ulozit snapshot (save_snapshot=False)
    assert await _snapshot_count(db, test_user.id) == 0

    internal = await get_report_data_internal(test_user.id, 14, db)
    internal_json = json.loads(internal.model_dump_json())

    # interni cesta snapshot ulozi (save_snapshot=True, M320 UPSERT)
    assert await _snapshot_count(db, test_user.id) == 1

    # ── normalizace DOKUMENTOVANYCH rozdilu ──────────────────────────────
    for j in (api_json, internal_json):
        j.pop("generated_at", None)
        j["quality"].pop("generated_at", None)
    assert "trend" in internal_json["advanced"], "HTML cesta ma mit trend blok"
    assert "prev_period_diff" in internal_json["advanced"]
    assert "trend" not in api_json["advanced"], "API nikdy trend nevracelo"
    assert "prev_period_diff" not in api_json["advanced"]
    internal_json["advanced"].pop("trend")
    internal_json["advanced"].pop("prev_period_diff")

    # ── drive divergentni sekce ted existuji v OBOU vystupech ───────────
    for key in ("hypo_nadir", "meal_dose_by_category"):
        assert key in api_json["advanced"]
        assert key in internal_json["advanced"]
    assert api_json["advanced"]["heatmap_data"]["window_days"] == 14
    assert internal_json["advanced"]["heatmap_data"]["window_days"] == 14
    assert internal_json["advanced"]["user_profile"].keys() \
        == api_json["advanced"]["user_profile"].keys()  # vc. tdd_per_kg

    # ── golden parity: kompletni deep-equality ───────────────────────────
    assert api_json == internal_json


# ═════════════════════════════════════════════════════════════════════════════
# 2+3) sensor_active_percent — kadence Z DAT (1min vs 5min zdroj)
#      (puvodni divergence L-05: API 288/1440 dle intervalu, interni natvrdo 288)
#
# ⚠️ PREPSANO 2026-08-28. Oba testy ceduly `51.7` a `91.7` a pul roku byly
# CERVENE (vychazelo 0.2 / 0.3). Nebyla to regrese — byla to ODSTRANENA LEZ.
#
# Puvodni vzorec mel fallback: kdyz v obdobi neni ani jeden KOMPLETNI den dat,
# zmensil jmenovatel na ROZSAH REALNYCH DAT (`actual_hours`) misto na delku
# reportoveho obdobi. 11 cteni za 50 minut ve 14DENNIM okne tak vyslo jako
# „senzor aktivni 91,7 %" — a s tim proslo i branou kvality reportu
# (`sensor_active_percent >= 70` → completeness_pct, „dost dat"). Lekarka by
# cetla zelene cislo nad obdobim, kde data prakticky nejsou. Presne trida
# nalezu „zelena nad nulou dat".
#
# GB-CGM-COVERAGE (2026-08) fallback zrusil: jmenovatel je VZDY delka obdobi
# krat kadence odvozena z dat. Testy proto nove overuji, ze:
#   (a) kadence se PORAD bere z dat (1min zdroj != 5min zdroj — puvodni ucel
#       techto testu, tedy L-05 parita obou builderu), a
#   (b) par cteni v prazdnem obdobi da ZLOMEK procenta, ⛔ ne 51,7 / 91,7.
# ⛔ Kdyz to nekdo bude „opravovat" zpet na vyssi cislo, vraci tim lez.
# ═════════════════════════════════════════════════════════════════════════════

async def test_l05_sensor_active_1min_source_uses_1440_denominator(db, test_user):
    """31 cteni po 60 s tesne pred period_to (zadny KOMPLETNI den dat).

    Kadence z dat = 60 s → 1440/den. Jmenovatel = 14 dni × 1440 = 20 160 →
    31 / 20 160 = 0,154 % → 0,2. Klicove je, ze obe cesty (API jadro i interni
    HTML builder) daji TOTEZ; stary interni builder mel natvrdo 288.
    """
    period_to = _prague_midnight_utc(0)
    start = period_to - timedelta(minutes=35)
    for i in range(31):  # n > 10 → plny advanced blok (viz docstring modulu)
        _add_cgm(db, test_user.id, start + timedelta(seconds=60 * i), 6.0,
                 f"l05-1min-{i}")
    await db.flush()

    internal = await get_report_data_internal(test_user.id, 14, db)
    api_like = await build_report_data(
        test_user, 14, db, request=None, save_snapshot=False, include_trend=False)

    # (a) kadence se odvodila z dat — 1min zdroj
    assert internal.cgm.expected_readings_per_day == 1440
    assert api_like.cgm.expected_readings_per_day == 1440
    # (b) ⛔ zadna zelena nad prazdnym obdobim
    assert internal.cgm.sensor_active_percent == pytest.approx(0.2)
    assert api_like.cgm.sensor_active_percent == pytest.approx(0.2)
    # cela CGM sekce obou cest je identicka (vlastni ucel L-05)
    assert internal.cgm.model_dump() == api_like.cgm.model_dump()


async def test_l05_sensor_active_5min_source_uses_288_denominator(db, test_user):
    """11 cteni po 300 s (5min CGM) tesne pred period_to.

    Kadence z dat = 300 s → 288/den, tzn. jmenovatel je 5x MENSI nez u 1min
    zdroje: 14 × 288 = 4032 → 11 / 4032 = 0,27 % → 0,3.
    ⭐ Rozdil proti predchozimu testu je presne to, co se tu hlida: kdyby se
    kadence sjednotila natvrdo na 1440, vyslo by 0,1 — 5minutovy senzor by mel
    strop 20 % (nalez GB-REP-SENSORPCT z aplikace).
    """
    period_to = _prague_midnight_utc(0)
    start = period_to - timedelta(minutes=55)
    for i in range(11):  # n > 10 → plny advanced blok
        _add_cgm(db, test_user.id, start + timedelta(seconds=300 * i), 6.0,
                 f"l05-5min-{i}")
    await db.flush()

    internal = await get_report_data_internal(test_user.id, 14, db)
    api_like = await build_report_data(
        test_user, 14, db, request=None, save_snapshot=False, include_trend=False)

    assert internal.cgm.expected_readings_per_day == 288
    assert api_like.cgm.expected_readings_per_day == 288
    assert internal.cgm.sensor_active_percent == pytest.approx(0.3)
    assert api_like.cgm.sensor_active_percent == pytest.approx(0.3)
    assert internal.cgm.model_dump() == api_like.cgm.model_dump()
