"""V3-OPRAVY (26. 9. 2026) — O93 → B: noční vzorec „večerní bolus → noční hypo".

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
`GET /statistics/night-hypo-pattern` (M249) čte na POZADÍ mobil
(`background_cgm_service.dart`, jen 18–22 h, 1× za večer) a při
`should_alert` (≥ 2 noci za 14 dní) pošle upozornění id 22 „⚠️ Riziko noční
hypo". Do 26. 9. 2026 vzorec počítal i glykémie, které uživatel SMAZAL
(chybná 3,2 po nasazení senzoru), a body s časem „z budoucnosti"
(rozhozené hodiny telefonu).

🗣️ Majitel 26. 9. 2026: „zbytek dle doporuceni" ⇒ O93 → B (vyřadit smazané
a budoucí hodnoty). ⛔ DK5 — alarm se nesmí ztišit: ubírají se JEN hodnoty,
které uživatel sám smazal, a hodnoty, které se ještě „nestaly".
⭐ Proto je tu i pojistka: SKUTEČNÁ (nesmazaná) 3,2 vzorec dál vytvoří.

Simulace nocí (místní čas Europe/Prague — fallback `resolve_user_timezone`):
večerní bolus 4 U ve 20:30, v noci ve 22:45 glykémie 3,2 (≤ 3 h po bolusu).

    bash scripts/dev-sandbox-postgres.sh tests/test_night_hypo_pattern_smazane_2026_09_26.py
"""
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import routers.statistics as statistics_router
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose

pytestmark = pytest.mark.db

_URL = "/api/v1/statistics/night-hypo-pattern"
_TZ = ZoneInfo("Europe/Prague")


def _den(offset: int) -> datetime:
    """Místní půlnoc dne `dnes - offset` (Praha)."""
    dnes = datetime.now(_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return dnes - timedelta(days=offset)


async def _vecer_s_hypem(db, uid, offset: int, *, hypo_smazane=False,
                         hypo_hodnota=3.2) -> None:
    """Večer dne `offset`: bolus 20:30, v noci 22:45 glykémie `hypo_hodnota`
    (Dexcom), kolem ní normální 6,5 (22:30, 23:00)."""
    den = _den(offset)
    db.add(InsulinDose(
        user_id=uid, amount=4.0, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=(den + timedelta(hours=20, minutes=30)).astimezone(timezone.utc),
        source="novopen6", idempotency_key=str(uuid.uuid4()), is_prime=False,
    ))
    for h, m, v, smaz in ((22, 30, 6.5, False),
                          (22, 45, hypo_hodnota, hypo_smazane),
                          (23, 0, 6.5, False)):
        db.add(GlucoseReading(
            user_id=uid, value=v, source="dexcom_share",
            timestamp=(den + timedelta(hours=h, minutes=m)).astimezone(timezone.utc),
            is_calibration=False, is_deleted=smaz,
            idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


async def test_smazana_chybna_3_2_vzorec_nevytvori(client, auth_headers, test_user, db):
    """⭐ Modelová situace O93: dvě noci. Jedna skutečné hypo 3,2, ve druhé
    senzor po nasazení ukázal chybně 3,2 a uživatel ji ráno SMAZAL.
    ⇒ jen 1 noc ⇒ upozornění NEPŘIJDE (před opravou: 2 noci ⇒ upozornění)."""
    await _vecer_s_hypem(db, test_user.id, 2)                      # skutečné
    await _vecer_s_hypem(db, test_user.id, 4, hypo_smazane=True)   # smazané
    r = await client.get(_URL, headers=auth_headers)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["pattern_count"] == 1, (
        f"smazaná 3,2 se počítá do nočního vzorce (pattern_count={d['pattern_count']})")
    assert d["should_alert"] is False


async def test_skutecne_hypo_vzorec_vytvori(client, auth_headers, test_user, db):
    """⭐ DK5 pojistka: dvě noci se SKUTEČNOU (nesmazanou) 3,2 ⇒ vzorec
    vznikne a upozornění přijde. Oprava nesmí ztišit skutečné hypo."""
    await _vecer_s_hypem(db, test_user.id, 2)
    await _vecer_s_hypem(db, test_user.id, 4)
    d = (await client.get(_URL, headers=auth_headers)).json()
    assert d["pattern_count"] == 2
    assert d["should_alert"] is True


async def test_smazana_normalni_hodnota_hypo_nezakryje(client, auth_headers, test_user, db):
    """DK5 pojistka: smazaná NORMÁLNÍ hodnota vedle skutečné 3,2 na nic
    nemá vliv — skutečné hypo ve dvou nocích ⇒ upozornění."""
    await _vecer_s_hypem(db, test_user.id, 2)
    await _vecer_s_hypem(db, test_user.id, 3)
    den = _den(3)
    db.add(GlucoseReading(
        user_id=test_user.id, value=8.0, source="dexcom_share",
        timestamp=(den + timedelta(hours=22, minutes=45, seconds=30)).astimezone(timezone.utc),
        is_calibration=False, is_deleted=True, idempotency_key=str(uuid.uuid4()),
    ))
    await db.flush()
    d = (await client.get(_URL, headers=auth_headers)).json()
    assert d["pattern_count"] == 2
    assert d["should_alert"] is True


async def test_budouci_3_2_se_nezapocte(client, auth_headers, test_user, db, monkeypatch):
    """⭐ Bod „z budoucnosti": endpoint vidí „teď" = dnes 00:20 (Praha).
    Včera bolus 21:50, dnešní 00:40 (170 min po bolusu) (o 20 min V BUDOUCNU — rozhozené hodiny
    telefonu) 3,2. Spolu se skutečnou nocí předevčírem by to byly 2 noci.
    ⇒ budoucí bod se nepočítá ⇒ 1 noc, bez upozornění."""
    ted = _den(0) + timedelta(minutes=20)

    class _Zmrazeny(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: D401
            return ted.astimezone(tz) if tz else ted.replace(tzinfo=None)

    monkeypatch.setattr(statistics_router, "datetime", _Zmrazeny)

    # Předevčírem skutečný vzorec (vzhledem k zmrazenému „teď" je to offset 2).
    await _vecer_s_hypem(db, test_user.id, 2)
    vcera = _den(1)
    db.add(InsulinDose(
        user_id=test_user.id, amount=4.0, insulin_type="rapid",
        insulin_name="NovoRapid",
        timestamp=(vcera + timedelta(hours=21, minutes=50)).astimezone(timezone.utc),
        source="novopen6", idempotency_key=str(uuid.uuid4()), is_prime=False,
    ))
    db.add(GlucoseReading(
        user_id=test_user.id, value=3.2, source="dexcom_share",
        timestamp=(ted + timedelta(minutes=20)).astimezone(timezone.utc),
        is_calibration=False, is_deleted=False, idempotency_key=str(uuid.uuid4()),
    ))
    await db.flush()

    d = (await client.get(_URL, headers=auth_headers)).json()
    assert d["pattern_count"] == 1, (
        f"bod z budoucnosti se počítá do nočního vzorce (pattern_count={d['pattern_count']})")
    assert d["should_alert"] is False
