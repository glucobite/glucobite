"""V3-C (audit 2026-09-23, realizace 26. 9. 2026) — obrazovka Statistiky v appce.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
C15: `/statistics/cgm-stats` a `/statistics/daily-tir` (obrazovka „Statistiky"
v mobilu, `insulin_statistics_page.dart`) braly do TIR / GMI / CV / průměru:

  1. **smazané hodnoty** (`is_deleted = true`) — uživatel hodnotu smazal, a ona
     mu dál kazila TIR,
  2. **hodnoty z budoucnosti** (telefon / hodinky s rozhozenými hodinami),
  3. **zdroj `mock`** (report ho vylučuje, statistiky ne),
  4. **oba senzory naráz** — při souběhu Libre (~1 čtení/min) a Dexcomu
     (~1/5 min) se sečetly oba proudy ⇒ Libre vážil 5× víc a TIR nebyl ani
     jednoho senzoru.

Report pro lékařku i hodinky (`services/cgm_window_stats.py`) tohle všechno
dělají správně ⇒ nad stejnými daty vznikala DVĚ RŮZNÁ ČÍSLA.

⭐ Každý test označený ⭐ na kódu před opravou SPADL (viz záznam
`docs/audit-realizace-2026-09-25/vlny/zaznamy/V3-C.md`).

M31 (varianta B — mobil drží meze serveru): tady je jen KONTRAKT mezí, na
který se mobil (`StatisticsService.maxIobCgmHours` / `maxStressDays`) spoléhá.
Kdo meze na serveru změní, musí změnit i mobil — a tenhle test mu to řekne.

    bash scripts/dev-sandbox-postgres.sh tests/test_statistiky_filtry_2026_09_2x.py
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import insert

from models.glucose_reading import GlucoseReading

pytestmark = pytest.mark.db

_STATS = "/api/v1/statistics/cgm-stats"
_DAILY = "/api/v1/statistics/daily-tir"


def _radky(user_id, source, value, start, end, *, krok_min=5, klic="r",
           is_deleted=False):
    out, ts, i = [], start, 0
    while ts < end:
        out.append(dict(
            user_id=user_id, value=value, timestamp=ts, source=source,
            is_calibration=False, is_deleted=is_deleted,
            idempotency_key=f"{klic}-{source}-{i}",
        ))
        i += 1
        ts = start + timedelta(minutes=krok_min * i)
    return out


async def _vloz(db, radky):
    if radky:
        await db.execute(insert(GlucoseReading), radky)
    await db.flush()


def _okno_12h():
    now = datetime.now(timezone.utc)
    # Konec okna 1 min před „teď" — ať se poslední čtení nedostane za `now`
    # endpointu jen proto, že test běží rychle.
    konec = now - timedelta(minutes=1)
    return konec - timedelta(hours=12), konec


# ═══════════════════════════════════════════════════════════════════════════
# C15 — smazaná hodnota
# ═══════════════════════════════════════════════════════════════════════════

async def test_smazana_hodnota_nesnizuje_tir(client, auth_headers, test_user, db):
    """⭐ Modelová situace ze STAV (C15): „Smazaná hodnota 2,0 nesnižuje TIR".

    12 h Dexcomu 6,0 (144 čtení, 100 % v cíli) + 20 hodnot 2,0, které uživatel
    SMAZAL (chybný záznam). Před opravou: TBR1 ≈ 12 %, TIR ≈ 88 %.
    """
    start, konec = _okno_12h()
    await _vloz(db, _radky(test_user.id, "dexcom_share", 6.0, start, konec))
    await _vloz(db, _radky(test_user.id, "dexcom_share", 2.0,
                           start + timedelta(minutes=2),
                           start + timedelta(minutes=2 + 20 * 5),
                           klic="smaz", is_deleted=True))

    r = await client.get(f"{_STATS}?days=1", headers=auth_headers)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total_readings"] == 144, (
        f"smazané hodnoty se počítají do statistik ({d['total_readings']} čtení)")
    assert d["tbr1_percent"] == 0.0
    assert d["tir_percent"] == 100.0

    dt = await client.get(f"{_DAILY}?days=7", headers=auth_headers)
    assert dt.status_code == 200, dt.text
    assert sum(x["reading_count"] for x in dt.json()) == 144, (
        "denní TIR trend počítá smazané hodnoty")


# ═══════════════════════════════════════════════════════════════════════════
# C15 — bod z budoucnosti
# ═══════════════════════════════════════════════════════════════════════════

async def test_budouci_bod_se_nezapocte(client, auth_headers, test_user, db):
    """⭐ Hodnoty s časem ZA „teď" (rozhozené hodiny telefonu) se ještě
    „nestaly" ⇒ do statistik nepatří (stejně jako `cgm_window_stats`)."""
    start, konec = _okno_12h()
    await _vloz(db, _radky(test_user.id, "dexcom_share", 6.0, start, konec))
    now = datetime.now(timezone.utc)
    await _vloz(db, _radky(test_user.id, "dexcom_share", 2.5,
                           now + timedelta(hours=2), now + timedelta(hours=3),
                           klic="budouc"))

    d = (await client.get(f"{_STATS}?days=1", headers=auth_headers)).json()
    assert d["total_readings"] == 144, (
        f"budoucí hodnoty se počítají ({d['total_readings']} čtení)")
    assert d["tbr1_percent"] == 0.0

    dt = (await client.get(f"{_DAILY}?days=7", headers=auth_headers)).json()
    assert sum(x["reading_count"] for x in dt) == 144


async def test_mock_se_nezapocte(client, auth_headers, test_user, db):
    """⭐ `mock` není senzor — report i hodinky ho vylučují
    (`cgm_window_stats.NON_SENSOR_SOURCES`), statistiky v appce ne."""
    start, konec = _okno_12h()
    await _vloz(db, _radky(test_user.id, "dexcom_share", 6.0, start, konec))
    await _vloz(db, _radky(test_user.id, "mock", 20.0,
                           start + timedelta(minutes=1),
                           start + timedelta(minutes=1 + 10 * 5), klic="mock"))

    d = (await client.get(f"{_STATS}?days=1", headers=auth_headers)).json()
    assert d["total_readings"] == 144
    assert d["tar2_percent"] == 0.0


# ═══════════════════════════════════════════════════════════════════════════
# C15 — souběh dvou senzorů ⇒ JEDEN zdroj
# ═══════════════════════════════════════════════════════════════════════════

async def test_soubeh_libre_a_dexcom_jeden_zdroj(client, auth_headers, test_user, db):
    """⭐ Modelová situace ze STAV (C15): „souběh 1min + 5min zdroje → jeden
    zdroj". 12 h souběžně Dexcom 6,0 (5 min, 144 čtení) a Libre 12,0 (1 min,
    720 čtení). Před opravou: 864 čtení a TIR 16,7 % — číslo, které
    nenaměřil ani jeden senzor.

    ⚠️ KTERÝ senzor vyhraje, rozhoduje arbitráž reportu
    (`export_report._resolve_cgm_sources`) — test proto tvrdí jen invariant
    „čísla patří PRÁVĚ JEDNOMU senzoru", ne který to je.
    """
    start, konec = _okno_12h()
    await _vloz(db, _radky(test_user.id, "dexcom_share", 6.0, start, konec))
    await _vloz(db, _radky(test_user.id, "libre_api", 12.0, start, konec,
                           krok_min=1))

    d = (await client.get(f"{_STATS}?days=1", headers=auth_headers)).json()
    assert d["total_readings"] in (144, 720), (
        f"statistiky míchají dva senzory ({d['total_readings']} čtení)")
    assert d["tir_percent"] in (0.0, 100.0), (
        f"TIR {d['tir_percent']} % nenaměřil ani jeden senzor")

    dt = (await client.get(f"{_DAILY}?days=7", headers=auth_headers)).json()
    assert sum(x["reading_count"] for x in dt) == d["total_readings"], (
        "denní TIR trend a souhrnná karta nad ním vybraly jiný zdroj")


async def test_vymena_senzoru_bez_soubehu_nic_neztrati(client, auth_headers,
                                                     test_user, db):
    """Pojistka arbitráže (není ⭐ — dnes prochází): kdo v okně PŘEŠEL
    z Libre na Dexcom (bez souběhu), nesmí přijít o půlku dat. Arbitráž
    „jeden zdroj na celé okno" (jen `primary`) by jeden senzor zahodila;
    segmenty reportu (předání) ho nechají."""
    now = datetime.now(timezone.utc)
    stred = now - timedelta(hours=12)
    await _vloz(db, _radky(test_user.id, "libre_api", 5.0,
                           now - timedelta(hours=24), stred, krok_min=1))
    await _vloz(db, _radky(test_user.id, "dexcom_share", 8.0,
                           stred, now - timedelta(minutes=1)))

    d = (await client.get(f"{_STATS}?days=2", headers=auth_headers)).json()
    assert d["total_readings"] == 720 + 144, (
        f"výměna senzoru ztratila data ({d['total_readings']} čtení)")


async def test_stres_nepari_se_smazanou_ani_budouci_glykemii(client, auth_headers,
                                                           test_user, db):
    """⭐ Rozptylový graf „Stres × Glykémie": stres 80 v čase T a jediná
    glykémie u T je SMAZANÁ 2,0 ⇒ párování nesmí vzniknout. Totéž pro stres
    z budoucnosti. Před opravou: 1 bod (80 × 2,0)."""
    from models.garmin_realtime_reading import GarminRealtimeReading

    now = datetime.now(timezone.utc)
    t = now - timedelta(hours=2)
    budouci = now + timedelta(hours=2)
    db.add_all([
        GarminRealtimeReading(user_id=test_user.id, timestamp=t, stress=80),
        GarminRealtimeReading(user_id=test_user.id, timestamp=budouci, stress=90),
    ])
    await _vloz(db, [
        dict(user_id=test_user.id, value=2.0, timestamp=t, source="dexcom_share",
             is_calibration=False, is_deleted=True, idempotency_key="stres-smaz"),
        dict(user_id=test_user.id, value=2.2, timestamp=budouci,
             source="dexcom_share", is_calibration=False, is_deleted=False,
             idempotency_key="stres-budouc"),
    ])

    r = await client.get("/api/v1/statistics/stress-cgm?days=1", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == [], f"stres spárovaný se smazanou/budoucí glykémií: {r.json()}"


# ═══════════════════════════════════════════════════════════════════════════
# M31 — kontrakt mezí, na který se spoléhá mobil (varianta B)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("url,ok,prilis", [
    ("/api/v1/statistics/iob-cgm-overlay?hours=", 168, 169),
    ("/api/v1/statistics/stress-cgm?days=", 30, 31),
])
async def test_meze_ktere_drzi_mobil(client, auth_headers, url, ok, prilis):
    """Mobil (`StatisticsService.maxIobCgmHours = 168`,
    `maxStressDays = 30`) se ptá NEJVÝŠ na tyhle meze a v UI píše
    „posledních 7 / 30 dní". Změní-li se tady meze, musí se změnit i mobil
    (jinak buď 422 pod popiskem „měsíc", nebo zbytečně oříznutý graf)."""
    assert (await client.get(f"{url}{ok}", headers=auth_headers)).status_code == 200
    assert (await client.get(f"{url}{prilis}", headers=auth_headers)).status_code == 422

