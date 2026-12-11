"""⭐ B7 (medicínský audit 2026-10) — DB testy parametrů aktivního inzulinu.

⚠️ Potřebují skutečnou PostgreSQL test DB (conftest ``db``, ``client``) ⇒
lokálně v nočním běhu NEJDOU; pustí je server při nasazení (G5). Čisté testy
jsou v ``test_iob_parametry_2026_10_02.py``.

``test_user`` z conftestu má (od B7) řádky ``migrace`` = jako každý stávající
uživatel po migraci 0101.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.insulin_dose import InsulinDose
from models.iob_parametry import UserIobSetting
from models.iob_timeline import IOBTimeline
from services import iob_parametry as ip
from services.iob_service import calculate_iob_at_time, recalculate_iob_timeline

pytestmark = pytest.mark.db


async def _davka(db, uid, kdy, jednotek=4.0, subtyp="fiasp"):
    d = InsulinDose(
        user_id=uid, amount=jednotek, insulin_type="rapid", insulin_name="Fiasp",
        insulin_subtype=subtyp, timestamp=kdy, source="novopen6",
        idempotency_key=str(uuid.uuid4()),
    )
    db.add(d)
    await db.flush()
    return d


async def test_migrovany_test_user_ma_dnesni_hodnoty_2026_10_02(db, test_user):
    par = await ip.efektivni_iob_parametry(db, test_user.id)
    assert par.bez_nastaveni is False
    assert par.aktualni() == ip.PARAMETRY_PRED_B7
    assert par.max_dia() == 300


async def test_registrace_zkopiruje_sablonu_v1_2026_10_02(db, monkeypatch):
    from config import settings as cfg
    from models.user import User
    from services.auth_service import AuthService

    monkeypatch.setattr(cfg, "enable_registration", True, raising=False)
    email = f"b7-{uuid.uuid4().hex[:6]}@glucobite.local"
    req = type("Req", (), {"email": email, "password": "TesterHeslo123!",
                           "timezone": "Europe/Prague", "locale": "cs"})()
    await AuthService(db).register(req)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one()
    radky = (await db.execute(
        select(UserIobSetting).where(UserIobSetting.user_id == user.id)
    )).scalars().all()
    assert {r.insulin_subtype for r in radky} == set(ip.SUBTYPY)
    assert {r.source for r in radky} == {"vychozi_v1"}
    par = await ip.efektivni_iob_parametry(db, user.id)
    assert par.aktualni() == ip.SABLONA_V1


async def test_get_nastaveni_bez_prihlaseni_401_2026_10_02(client):
    r = await client.get("/api/v1/iob/nastaveni")
    assert r.status_code == 401


async def test_get_a_put_nastaveni_2026_10_02(client, auth_headers):
    r = await client.get("/api/v1/iob/nastaveni", headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["parametry"]["fiasp"] == {"dia_min": 240, "peak_min": 55}
    assert {p["predvolba"] for p in body["polozky"]} == {"prevzato"}

    spatne = await client.put("/api/v1/iob/nastaveni", headers=auth_headers, json={
        "polozky": [{"insulin_subtype": "fiasp", "dia_min": 200, "peak_min": 55}],
    })
    assert spatne.status_code == 422
    # 🪤 OPR-1b (2. 10. 2026, brána G5): globální handler (`main.py`
    # `http_exception_handler`) balí slovníkový `detail` do klíče `error` —
    # tak to dostává i appka (`IobNastaveniApiClient.odmitnutiZOdpovedi`).
    assert spatne.json()["error"]["chyby"][0]["kod"] == "dia_mimo_meze"

    ok = await client.put("/api/v1/iob/nastaveni", headers=auth_headers, json={
        "polozky": [{"insulin_subtype": "fiasp", "dia_min": 360, "peak_min": 55}],
        "predvolba": "vlastni",
    })
    assert ok.status_code == 200, ok.text
    assert ok.json()["parametry"]["fiasp"] == {"dia_min": 360, "peak_min": 55}
    assert ok.json()["parametry"]["novorapid"] == {"dia_min": 300, "peak_min": 75}
    assert ok.json()["verze"] != body["verze"]
    hist = [h for h in ok.json()["historie"] if h["insulin_subtype"] == "fiasp"]
    assert len(hist) == 2 and hist[1]["odvolano"] is not None

    s_varovanim = await client.put("/api/v1/iob/nastaveni", headers=auth_headers, json={
        "polozky": [{"insulin_subtype": "fiasp", "dia_min": 240, "peak_min": 55}],
    })
    assert s_varovanim.status_code == 200
    assert [v["kod"] for v in s_varovanim.json()["varovani"]] == ["dia_pod_5h"]


async def test_zmena_nezmeni_starsi_iob_timeline_2026_10_02(db, test_user):
    """B7.4 + A6: přepočet časové osy po změně nastavení nepřepíše body před
    změnou (plný přepočet ani kotva 72 h nesmí minulost počítat novými hodnotami)."""
    uid = test_user.id
    ted = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    t_davky = ted - timedelta(hours=3)
    # 🪤 OPR-1b (2. 10. 2026, brána G5): fixture `test_user` zapíše řádky
    # „migrace" s `created_at = teď`, ale změna níž je o 30 min DŘÍV ⇒ nový
    # řádek by byl „nejstarší" a pravidlo A6 „nejstarší řádek platí i zpětně"
    # by jím přepočítalo minulost. Na produkci to nastat nemůže (migrace 0101
    # proběhne vždy PŘED jakoukoli změnou uživatele) ⇒ test to napodobí:
    # řádky migrace posunout o den zpět. ⛔ Kód se neměnil.
    for r in (await db.execute(
            select(UserIobSetting).where(UserIobSetting.user_id == uid))).scalars().all():
        r.created_at = ted - timedelta(days=1)
    await db.flush()
    davka = await _davka(db, uid, t_davky)
    od = t_davky - timedelta(minutes=5)
    await recalculate_iob_timeline(db, uid, from_time=od, to_time=ted)
    pred = {r.timestamp: r.iob_value for r in (await db.execute(
        select(IOBTimeline).where(IOBTimeline.user_id == uid))).scalars().all()}
    # dnešní model u migrovaného uživatele
    t_kontrola = t_davky + timedelta(minutes=120)
    t_kontrola = min(pred, key=lambda t: abs((t - t_kontrola).total_seconds()))
    assert pred[t_kontrola] == calculate_iob_at_time([davka], t_kontrola)[0]

    zmena = ted - timedelta(minutes=30)
    await ip.uloz_nastaveni(db, uid, [("fiasp", 360, 55)], predvolba="vlastni",
                            zmenil_user_id=uid, ted=zmena)
    await db.flush()
    await recalculate_iob_timeline(db, uid, from_time=od, to_time=ted)
    po = {r.timestamp: r.iob_value for r in (await db.execute(
        select(IOBTimeline).where(IOBTimeline.user_id == uid))).scalars().all()}
    for t, hodnota in pred.items():
        if t < zmena:
            assert po[t] == hodnota, t
    pozdejsi = [t for t in po if t >= zmena and po[t] > 0]
    assert pozdejsi and all(po[t] > pred.get(t, 0) for t in pozdejsi)
