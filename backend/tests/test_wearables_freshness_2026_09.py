"""Čerstvost wearable dat + „nevíme" místo falešných tvrzení (2026-09-04).

PROČ EXISTUJE
-------------
Tři pojistky tvrdily uživateli věci, které NEMĚŘILY:

  1. `/statistics/source-freshness` počítal stáří Oura dat z
     `max(oura_daily_sleep.created_at)` = „kdy jsme řádek VLOŽILI", ne kdy data
     vznikla. S prahem 36 h stačilo dospat si o půl dne a vyjelo „Oura: data
     zastaralá — otevři appku Oura", i když všechno fungovalo.
  2. Mrtvý Oura token (refresh token je u Oury JEDNORÁZOVÝ → jeden nezapsaný
     refresh = konec) se nikde neprojevil: `/oura/status` dál hlásil
     `connected: true` a pojistka radila „otevři appku Oura", což nepomůže.
  3. `needs_attention` u Health Connectu se počítalo z pokrytí tabulky
     `health_connect_daily`, do které se ale zapisuje JEN při ručním potažení
     obrazovky v mobilu ⇒ notifikace „📡 Health Connect: data chybí" měřila,
     jak často uživatel tahá obrazovku. Majitel měl přitom v HC povoleno všech
     sedm řádků — hláška byla prokazatelně falešná.

A dvě informativní cesty braly „poslední dostupný den" jako dnešek bez limitu
stáří (sick-day banner, recovery banner) ⇒ týden stará data se tvářila jako
dnešní.

⛔ Nic z toho nevstupuje do výpočtu dávky, IOB ani do glykemických alarmů —
tahle sada hlídá jen to, že se netvrdí nic, co neměříme (pravidlo tří stavů:
✅ víme · ⛔ víme, že je problém · ❔ nevíme → mlčíme).

    cd backend && python -m pytest tests/test_wearables_freshness_2026_09.py -q
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from models.health_connect_daily import HealthConnectDaily
from models.oura_daily_sleep import OuraDailySleep
from models.oura_heartrate import OuraHeartrate
from models.oura_token import OuraToken
from services import oura_auth_service, proactive_alerts_service as pas
from services.sick_day_service import check_sick_day_indicators
from utils.time_utils import today_prague

FRESHNESS_URL = "/api/v1/statistics/source-freshness"


def _now():
    return datetime.now(timezone.utc)


async def _sleep_row(db, user_id, *, day, bedtime_end=None, created_at=None,
                     hrv=None, rhr=None, temp=None, score=80):
    row = OuraDailySleep(
        user_id=user_id, date=day, score=score,
        bedtime_end=bedtime_end, average_hrv=hrv,
        average_heart_rate=rhr, temperature_deviation=temp,
    )
    if created_at is not None:
        row.created_at = created_at
    db.add(row)
    await db.flush()
    return row


async def _hr_row(db, user_id, ts, bpm=60):
    db.add(OuraHeartrate(user_id=user_id, timestamp=ts, bpm=bpm))
    await db.flush()


async def _token(db, user_id, expires_at, scopes="extapi:daily extapi:heartrate"):
    tok = OuraToken(
        user_id=user_id,
        access_token="ENCRYPTED-ACCESS-DO-NOT-LEAK",
        refresh_token="ENCRYPTED-REFRESH-DO-NOT-LEAK",
        expires_at=expires_at, scopes=scopes,
    )
    db.add(tok)
    await db.flush()
    return tok


async def _oura(client, headers):
    resp = await client.get(FRESHNESS_URL, headers=headers)
    assert resp.status_code == 200, resp.text
    src = {s["key"]: s for s in resp.json()["sources"]}
    assert "oura" in src
    return src


# ⭐ 2026-09-09 (rozbor tří stavů, B-03): řádek `oura` se vrací JEN uživateli,
# který Ouru MÁ (řádek v `oura_tokens`). Testy níž proto zakládají platný
# token tam, kde dřív stačila data v tabulce — data v DB po odpojení
# zůstávají a už NEROZHODUJÍ. ⚠️ Tahle sada vyžaduje Postgres a 9. 9. 2026
# v sandboxu NEBĚŽELA (viz changelog) — úprava je „na papíře".
async def _valid_token(db, user_id):
    return await _token(db, user_id, expires_at=_now() + timedelta(days=20))


# ── A · kotva: data, ne „kdy jsme vložili" ───────────────────────────────

@pytest.mark.asyncio
async def test_anchor_is_real_data_not_created_at(client, db, test_user, auth_headers):
    """Řádek spánku vložený před 40 h, ale data (HR) 2 h stará → NENÍ stale.
    Pod starou kotvou (`created_at`, práh 36 h) by to byl falešný poplach."""
    now = _now()
    await _valid_token(db, test_user.id)
    await _sleep_row(db, test_user.id, day=today_prague() - timedelta(days=1),
                     bedtime_end=now - timedelta(hours=30),
                     created_at=now - timedelta(hours=40))
    await _hr_row(db, test_user.id, now - timedelta(hours=2))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["ever"] is True
    assert oura["stale"] is False
    assert oura["anchor"] == "data"
    assert oura["action_hint"] is None
    assert 100 < oura["age_minutes"] < 140  # ~2 h, ne 40 h


@pytest.mark.asyncio
async def test_anchor_falls_back_to_bedtime_end_without_heartrate(
        client, db, test_user, auth_headers):
    """Účet bez scope `heartrate` (prázdná HR tabulka) → kotva = konec spánku."""
    now = _now()
    await _valid_token(db, test_user.id)
    await _sleep_row(db, test_user.id, day=today_prague(),
                     bedtime_end=now - timedelta(hours=5),
                     created_at=now - timedelta(hours=45))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["anchor"] == "data"
    assert oura["stale"] is False
    assert 280 < oura["age_minutes"] < 320  # ~5 h


@pytest.mark.asyncio
async def test_anchor_falls_back_to_created_at_for_legacy_rows(
        client, db, test_user, auth_headers):
    """Staré řádky bez `bedtime_end` a bez HR → fallback na `created_at`.
    ⛔ Nesmí spadnout ani tiše prohlásit „žádná data" (to by pojistku umlčelo)."""
    now = _now()
    await _valid_token(db, test_user.id)
    await _sleep_row(db, test_user.id, day=today_prague(),
                     bedtime_end=None, created_at=now - timedelta(hours=10))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["ever"] is True
    assert oura["anchor"] == "inserted"
    assert oura["stale"] is False


@pytest.mark.asyncio
async def test_never_connected_source_is_not_in_response(client, db, test_user, auth_headers):
    """⭐ 2026-09-09: nikdy nepřipojená Oura (žádný token) = ⚪ NEMÁ → řádek
    v odpovědi VŮBEC NENÍ (dřív `ever=False` řádek, který mobil filtroval sám).
    Ani Garmin bez spárování."""
    resp = await client.get(FRESHNESS_URL, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["sources"] == []


@pytest.mark.asyncio
async def test_disconnected_source_with_old_data_is_not_in_response(
        client, db, test_user, auth_headers):
    """🔴 Jádro B-03: data v DB před 3 dny, ale token pryč (uživatel odpojil)
    → dřív `stale=True, ever=True` ⇒ „⚠️ Oura: data nepřicházejí" à 6 h
    navždy. Teď řádek není → mobil mlčí bez APK."""
    await _hr_row(db, test_user.id, _now() - timedelta(hours=72))
    resp = await client.get(FRESHNESS_URL, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert "oura" not in {s["key"] for s in resp.json()["sources"]}


@pytest.mark.asyncio
async def test_connected_without_any_data_is_never_arrived_not_stale(
        client, db, test_user, auth_headers):
    """Token je, data nikdy → řádek JE (`configured`), `ever=False`,
    `state=never_arrived`, ⛔ `stale=False` (mobil nehlásí výpadek)."""
    await _valid_token(db, test_user.id)
    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["configured"] is True
    assert oura["ever"] is False
    assert oura["stale"] is False
    assert oura["state"] == "never_arrived"
    assert oura["last_ts"] is None
    assert oura["anchor"] is None
    assert oura["action_hint"] is None


# ── B · práh 48 h ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_40h_old_data_is_not_stale(client, db, test_user, auth_headers):
    """40 h = pod prahem 48 h (starý práh 36 h by tady falešně alarmoval)."""
    await _valid_token(db, test_user.id)
    await _hr_row(db, test_user.id, _now() - timedelta(hours=40))
    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["stale"] is False
    assert oura["state"] == "ok"
    assert oura["expected_interval_min"] == 1440


@pytest.mark.asyncio
async def test_50h_old_data_is_stale_with_open_app_hint(
        client, db, test_user, auth_headers):
    """50 h bez dat = skutečný výpadek. Token platný → nevíme proč →
    zůstává původní (nejpravděpodobnější) rada „otevři appku Oura"."""
    await _valid_token(db, test_user.id)
    await _hr_row(db, test_user.id, _now() - timedelta(hours=50))
    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["stale"] is True
    assert oura["state"] == "stale"
    assert oura["action_hint"] == "open_oura_app"


# ── C · mrtvý token = JISTÝ stav „připoj znovu" ──────────────────────────

@pytest.mark.asyncio
async def test_dead_token_switches_hint_to_reconnect(
        client, db, test_user, auth_headers):
    now = _now()
    await _hr_row(db, test_user.id, now - timedelta(hours=50))
    await _token(db, test_user.id, expires_at=now - timedelta(days=2))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["stale"] is True
    assert oura["action_hint"] == "reconnect_oura"


@pytest.mark.asyncio
async def test_recently_expired_token_keeps_open_app_hint(
        client, db, test_user, auth_headers):
    """Prošlé o 1 h ≠ mrtvé — refresh se ještě nemusel stihnout (poller 6 h).
    ⛔ Dokud si nejsme jistí, netvrdíme „připoj znovu"."""
    now = _now()
    await _hr_row(db, test_user.id, now - timedelta(hours=50))
    await _token(db, test_user.id, expires_at=now - timedelta(hours=1))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["action_hint"] == "open_oura_app"


@pytest.mark.asyncio
async def test_dead_token_alone_does_not_fake_an_outage(
        client, db, test_user, auth_headers):
    """Token prošlý, ale data tekou (HR před hodinou) → ⛔ žádná notifikace.
    (Server mohl být pár hodin dole; poplach patří až k chybějícím datům.)"""
    now = _now()
    await _hr_row(db, test_user.id, now - timedelta(hours=1))
    await _token(db, test_user.id, expires_at=now - timedelta(days=2))

    oura = (await _oura(client, auth_headers))["oura"]
    assert oura["stale"] is False
    assert oura["action_hint"] is None


def test_needs_reconnect_rule_is_conservative():
    now = datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc)

    class _T:
        def __init__(self, exp):
            self.expires_at = exp

    assert oura_auth_service.needs_reconnect(None, now) is False
    assert oura_auth_service.needs_reconnect(_T(None), now) is False
    assert oura_auth_service.needs_reconnect(
        _T(now + timedelta(days=30)), now) is False
    assert oura_auth_service.needs_reconnect(
        _T(now - timedelta(hours=5)), now) is False       # uvnitř rezervy
    assert oura_auth_service.needs_reconnect(
        _T(now - timedelta(hours=7)), now) is True
    # naivní datetime nesmí shodit porovnání (bere se jako UTC)
    assert oura_auth_service.needs_reconnect(
        _T(datetime(2026, 9, 1, 12, 0)), now) is True


# ── D · /oura/status: jistý stav + ⛔ žádný únik tokenu ───────────────────

@pytest.mark.asyncio
async def test_status_reports_needs_reconnect_without_leaking_token(
        client, db, test_user, auth_headers):
    await _token(db, test_user.id, expires_at=_now() - timedelta(days=2))

    resp = await client.get("/api/v1/oura/status", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["connected"] is True
    assert body["needs_reconnect"] is True
    assert body["connection_state"] == "needs_reconnect"
    # ⛔ token ani jeho část se nesmí objevit nikde v odpovědi
    raw = resp.text
    assert "ENCRYPTED-ACCESS-DO-NOT-LEAK" not in raw
    assert "ENCRYPTED-REFRESH-DO-NOT-LEAK" not in raw
    assert "access_token" not in body and "refresh_token" not in body


@pytest.mark.asyncio
async def test_status_valid_token_is_ok(client, db, test_user, auth_headers):
    await _token(db, test_user.id, expires_at=_now() + timedelta(days=20))
    body = (await client.get("/api/v1/oura/status", headers=auth_headers)).json()
    assert body["needs_reconnect"] is False
    assert body["connection_state"] == "ok"


# ── E · Health Connect: ⛔ netvrdíme nic ─────────────────────────────────

@pytest.mark.asyncio
async def test_health_connect_never_needs_attention(db, test_user):
    """HC má obří mezeru (poslední řádek před 30 dny) → ⛔ žádná výzva k akci:
    pokrytí HC měří ruční potažení obrazovky, ne stav Health Connectu.
    Oura ve stejné situaci výzvu dostat MUSÍ (kontrola, že pravidlo žije).
    ⭐ 2026-09-09: Oura potřebuje token (bez něj řádek vůbec není)."""
    today = today_prague()
    db.add(HealthConnectDaily(user_id=test_user.id,
                              date=today - timedelta(days=30), steps=1234))
    await _valid_token(db, test_user.id)
    await _sleep_row(db, test_user.id, day=today - timedelta(days=30))
    await db.flush()

    cov = {c["source"]: c for c in
           await pas.compute_wearables_coverage(db, test_user.id)}

    assert cov["health_connect"]["ever"] is True          # data v tabulce jsou
    assert cov["health_connect"]["gap_days"] == 30        # mezera se přizná
    assert cov["health_connect"]["needs_attention"] is False   # ⛔ ale mlčíme
    assert cov["oura"]["needs_attention"] is True         # kontrola pravidla
    assert cov["oura"]["state"] == "gap"
    assert "garmin" not in cov                            # ⚪ nespárováno → řádek není
    assert "health_connect" in pas.COVERAGE_NO_ATTENTION_SOURCES


@pytest.mark.asyncio
async def test_disconnected_oura_with_old_data_gets_no_coverage_row(db, test_user):
    """🔴 Jádro B-01: data v DB, token pryč → dřív `needs_attention=True`
    navždy („📡 Oura: data chybí" každý den). Teď řádek není."""
    await _sleep_row(db, test_user.id, day=today_prague() - timedelta(days=30))
    await db.flush()
    cov = {c["source"]: c for c in
           await pas.compute_wearables_coverage(db, test_user.id)}
    assert "oura" not in cov


# ── F · stará data se netváří jako dnešek ────────────────────────────────

def test_split_current_baseline_drops_stale_current():
    today = date(2026, 9, 4)
    fresh = [(today - timedelta(days=i), 40.0 + i) for i in range(5, 0, -1)]
    fresh.append((today, 20.0))
    cur, mean, _std, _n = pas._split_current_baseline(fresh, today=today)
    assert cur == 20.0 and mean is not None

    stale = [(today - timedelta(days=i), 40.0 + i) for i in range(9, 4, -1)]
    cur2, mean2, _s2, _n2 = pas._split_current_baseline(stale, today=today)
    assert cur2 is None          # ❔ nevíme, jak je na tom dnešek
    assert mean2 is not None     # baseline zůstává použitelná

    # bez `today` = staré chování (kompatibilita volajících mimo tenhle modul)
    assert pas._split_current_baseline(stale)[0] is not None


@pytest.mark.asyncio
async def test_recovery_status_unavailable_on_stale_data(db, test_user):
    """Týden stará HRV/readiness → available=False (banner se neukáže),
    ale `as_of` řekne, z jakého dne data jsou."""
    today = today_prague()
    for i in range(9, 4, -1):
        await _sleep_row(db, test_user.id, day=today - timedelta(days=i),
                         bedtime_end=None, hrv=40.0 + i, rhr=55, score=80)
    await db.flush()

    rec = await pas.compute_recovery_status(db, test_user.id)
    assert rec["available"] is False
    assert rec["status"] == "normal"
    assert rec["stale"] is True
    assert rec["as_of"] == (today - timedelta(days=5)).isoformat()


@pytest.mark.asyncio
async def test_sick_day_ignores_stale_nights(db, test_user):
    """Stejná (silně abnormální) data 5 dní stará → žádný banner;
    tatáž data s dnešní poslední nocí → detekce + `data_age_days`.
    ⚠️ 5 dní je pořád UVNITŘ 8denního okna služby — kdyby gate chyběla,
    detekce by proběhla a banner by tvrdil „nemoc" ze starých dat."""
    today = today_prague()

    def _rows(offset):
        # 3 klidné noci + 1 s velkou teplotní odchylkou = „nemoc"
        return [
            (today - timedelta(days=offset + 3), 45.0, 55, 0.0),
            (today - timedelta(days=offset + 2), 44.0, 55, 0.0),
            (today - timedelta(days=offset + 1), 46.0, 55, 0.1),
            (today - timedelta(days=offset), 30.0, 62, 0.9),
        ]

    for day, hrv, rhr, temp in _rows(5):
        await _sleep_row(db, test_user.id, day=day, hrv=hrv, rhr=rhr, temp=temp)
    await db.flush()
    assert await check_sick_day_indicators(db, test_user.id) is None

    await db.execute(
        delete(OuraDailySleep).where(OuraDailySleep.user_id == test_user.id))
    await db.flush()

    for day, hrv, rhr, temp in _rows(0):
        await _sleep_row(db, test_user.id, day=day, hrv=hrv, rhr=rhr, temp=temp)
    await db.flush()
    res = await check_sick_day_indicators(db, test_user.id)
    assert res is not None and res["detected"] is True
    assert res["data_age_days"] == 0
    assert res["date"] == today.isoformat()
