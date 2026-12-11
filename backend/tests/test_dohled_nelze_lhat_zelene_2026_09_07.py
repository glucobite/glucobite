"""⭐ Backend nesmí dohledu podsouvat zelenou, kterou nenaměřil (2026-09-07).

PROČ EXISTUJE
-------------
1.–4. 9. 2026 byl backend **tři dny slepý** (Oura nestahovala) a dohled celou
dobu svítil zeleně; ⛔ našel to člověk. Rozbor
(`docs/AUDIT-DOHLED-2026-09-04-KONCEPT.md`) ukázal tři samostatné díry na
straně backendu:

  1. **`get_ingest_health` vracelo obálku `state=ok` i tehdy, když byl KAŽDÝ
     zdroj `suppressed`.** Dohled proto spadl do „ok" větve a vykreslil
     „připojeno None · čerstvých  % · medián None s". ⛔ Karta neřekla
     „nemůžu to ukázat", řekla nesmysl.
  2. **`wearables_sync` neměl žádnou pozitivní detekci toku dat.** Smyčka
     hlásila `record_success` pokaždé, když nevyhodila výjimku — a Oura vrací
     poruchu NÁVRATOVOU HODNOTOU. Navíc `sync_oura_data` umí vrátit
     `status="completed"` a přitom NULA zapsaných řádků (Oura odpoví 200
     s prázdným `data`), takže ani „status == ok" by tenhle výpadek nechytil.
  3. **Chyba Oury nedotekla do „Chyby appky".** Loguje se WARNING s klíčem
     `errors=` (MNOŽNÉ číslo), který v `_WARNING_ERROR_MARKERS` chyběl.

⛔ Nic z toho nesahá na výpočet dávky, IOB, prahy ani na alarmovou logiku —
je to čistě o tom, že se netvrdí nic, co se neměřilo.

    cd backend && python -m pytest tests/test_dohled_nelze_lhat_zelene_2026_09_07.py -q
"""
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

# ── env PŘED importem app modulů (stejný trik jako tests/conftest.py) ────────
# ⭐ `setdefault`: pod ostrým conftestem už je nastaveno a tenhle blok nic
# nedělá; při `--noconftest` (Python 3.10 v sandboxu) umožní modul vůbec
# naimportovat.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402

from services import admin_dashboard_service as ads  # noqa: E402
from tasks import wearables_sync as ws  # noqa: E402
from utils import logging_telemetry as tel  # noqa: E402


# ═══════════════════════════════════════════════════════════════════════════
# 1) Obálka `/system/ingest-health` musí přiznat, že nic neukazuje
# ═══════════════════════════════════════════════════════════════════════════

class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeDb:
    """Minimální náhrada `AsyncSession` — vrací předpřipravené výsledky.

    ⛔ Žádná databáze: test hlídá TVAR ODPOVĚDI (kontrakt vůči dohledu),
    ⛔ ne SQL. Právě rozejití kontraktu byla ta chyba.
    """

    def __init__(self, active_user_ids, rows_per_source, *, owners=None):
        # ⭐ 2026-09-09 (Vlna 1 dohled): hned po aktivních účtech se ptá
        # `wearable_source_registry.platform_connected_users` — JEDEN dotaz
        # per zdroj s pozitivní detekcí (pořadí registru: oura, garmin; HC
        # se neptá, detekci nemá). `owners` = {"oura": [uid…], "garmin": […]};
        # výchozí prázdno = nikdo nic nemá (⇒ u wearables jmenovatel 0).
        owners = owners or {}
        self._queue = [_Result(active_user_ids)] + [
            _Result([(uid,) for uid in owners.get(key, [])])
            for key in ("oura", "garmin")
        ] + [
            _Result(rows) for rows in rows_per_source
        ]

    async def execute(self, *_args, **_kwargs):
        return self._queue.pop(0)

    def begin_nested(self):
        @asynccontextmanager
        async def _cm():
            yield

        return _cm()


def _rows(count, *, age_seconds=300):
    last = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    return [(index + 1, last) for index in range(count)]


@pytest.mark.asyncio
async def test_obalka_je_suppressed_kdyz_jsou_pod_prahem_vsechny_zdroje(monkeypatch):
    """⭐ JÁDRO NÁLEZU: všech pět zdrojů `suppressed` ⇒ obálka ⛔ NESMÍ říct `ok`.

    Do 2026-09-07 se tady vracelo `state=ok` a šablona z toho udělala
    „připojeno None".

    ⚠️ 2026-09-18 SE ZMĚNILO JEN TO, ODKUD SE DO TOHO STAVU DOSTANEME:
    práh k≥5 je sundaný (rozhodnutí majitele — `AGGREGATE_K_SUPPRESSION`),
    takže dva účty už suppression nevyvolají. ⛔ Fail-closed větev je ale
    pořád živý kód (starší backend / návrat prahu) a kód bez testu je kód,
    o kterém nevíme, jestli funguje ⇒ ⭐ test zůstává, jen si suppression
    zapne VÝSLOVNĚ. ⛔ Co hlídá, se ⛔ nemění ani o písmeno.
    """
    monkeypatch.setattr(ads, "AGGREGATE_K_SUPPRESSION", True)
    # ⭐ 27. 10. 2026 (SYAI-1): karta má 6. řádek `syai` (na konci registru)
    # ⇒ fronta odpovědí o jednu delší. Co test hlídá, beze změny.
    db = _FakeDb([1, 2], [_rows(2)] * 6)
    envelope = await ads.get_ingest_health(db)

    assert envelope["state"] == ads.STATE_SUPPRESSED
    assert envelope["data"]["reason"] == "cohort_below_k"
    sources = envelope["data"]["sources"]
    assert len(sources) == 6  # 27. 10. 2026: + `syai`
    assert all(item["state"] == ads.STATE_SUPPRESSED for item in sources)
    # ⛔ Pod prahem se nevrací ANI JEDNO číslo — k-anonymita se nemění.
    assert all(item["connected_users"] is None for item in sources)
    assert all("fresh_pct" not in item for item in sources)


@pytest.mark.asyncio
async def test_obalka_zustava_ok_kdyz_je_aspon_jeden_zdroj_nad_prahem(monkeypatch):
    """Smíšený stav: Dexcom má 6 účtů, zbytek 2. ⛔ Obálku nesmí zavřít celou
    — jinak by se skryl i zdroj, který se ukázat SMÍ.

    ⚠️ 2026-09-18: suppression se zapíná výslovně (práh sundán) — ⛔ guard
    beze změny."""
    monkeypatch.setattr(ads, "AGGREGATE_K_SUPPRESSION", True)
    db = _FakeDb(list(range(1, 7)), [_rows(6)] + [_rows(2)] * 4)
    envelope = await ads.get_ingest_health(db)

    assert envelope["state"] == ads.STATE_OK
    assert "reason" not in envelope["data"]
    sources = {item["source_key"]: item for item in envelope["data"]["sources"]}
    assert sources["dexcom"]["state"] == ads.STATE_OK
    assert sources["dexcom"]["connected_users"] == 6
    assert sources["oura"]["state"] == ads.STATE_SUPPRESSED


@pytest.mark.asyncio
async def test_bez_aktivnich_uctu_se_nevraci_falesna_nula():
    """Nula aktivních účtů ⇒ ⛔ ŽÁDNÁ ČÍSLA. ⭐ To je to, co test hlídá.

    ⚠️ 2026-09-18 SE ZMĚNIL STAV, ⛔ ne guard — a ⭐ k lepšímu:
      * dřív: „pod prahem" ⇒ `suppressed` ⇒ karta říkala „chráníme soukromí",
        i když ve skutečnosti ⛔ nebylo KOHO chránit (nula účtů!). ⇒ ⛔ To bylo
        ve skutečnosti taky zamlčení poruchy za soukromí.
      * teď: jmenovatele neumíme určit (registr nic neřekl a data nepřišla)
        ⇒ ❔ `unknown` na každém řádku ⇒ ❔ na obálce.
    ⛔ Nula se ⛔ nevydává za měření ani v jednom případě.
    """
    db = _FakeDb([], [])
    envelope = await ads.get_ingest_health(db)
    for item in envelope["data"]["sources"]:
        # ⛔ ŽÁDNÝ řádek ⛔ nesmí tvrdit, že je změřeně v pořádku.
        assert item["state"] != ads.STATE_OK, item["source_key"]
        if item["state"] == ads.STATE_UNKNOWN:
            # ⛔ Bez registru se „nula řádků" ⛔ nedá odlišit od „nikdo ho nemá"
            # ⇒ ❔, ⛔ ne nula.
            assert item["connected_users"] is None
        else:
            # ⚪ Registr odpověděl a je prázdný ⇒ VÍME, že ho nikdo nemá.
            assert item["state"] == ads.STATE_NOT_CONFIGURED
            assert item["connected_users"] == 0
        # ⛔ Ani v jednom případě se nedopočítávají procenta ani medián.
        assert "fresh_pct" not in item
        assert "median_staleness_seconds" not in item


# ═══════════════════════════════════════════════════════════════════════════
# 2) `wearables_sync`: „tik doběhl" ⛔ ≠ „data přitekla"
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture(autouse=True)
def _clean_watchdog_state():
    ws._last_oura_rows.clear()
    ws._last_oura_stale_log.clear()
    yield
    ws._last_oura_rows.clear()
    ws._last_oura_stale_log.clear()


class _Log:
    def __init__(self):
        self.errors = []

    def error(self, event, **kwargs):
        self.errors.append((event, kwargs))


@pytest.fixture
def log(monkeypatch):
    fake = _Log()
    monkeypatch.setattr(ws.logger, "error", fake.error)
    return fake


_T0 = datetime(2026, 9, 1, 6, 0, tzinfo=timezone.utc)


def _tick(res, at):
    ws._check_oura_ingest_health(1, res, at)


def test_completed_s_nulou_radku_je_pro_watchdog_ticho(log):
    """⛔⛔ PŘESNĚ TENHLE PŘÍPAD PROŠEL 1.–4. 9. 2026: Oura odpověděla 200
    s prázdným `data`, takže `status="completed"` a přitom nula řádků.
    Watchdog anchorovaný na status by mlčel; anchorovaný na řádky křičí."""
    prazdny = {"status": "completed", "sleep": 0, "readiness": 0,
               "heartrate": 0, "spo2": 0}
    _tick(prazdny, _T0)                      # první tik = začátek měření
    _tick(prazdny, _T0 + timedelta(hours=24))
    assert log.errors == []                  # ⛔ jeden den ticha ještě nebudí

    _tick(prazdny, _T0 + timedelta(hours=49))
    assert len(log.errors) == 1
    event, kwargs = log.errors[0]
    assert event == "wearables.oura.ingest_stale"
    assert kwargs["user_id"] == 1
    assert kwargs["stale_sec"] >= 48 * 3600
    assert kwargs["last_status"] == "completed"


def test_zapsane_radky_hodiny_resetuji(log):
    prazdny = {"status": "completed", "sleep": 0, "readiness": 0,
               "heartrate": 0, "spo2": 0}
    _tick(prazdny, _T0)
    _tick({"status": "completed", "sleep": 7, "readiness": 7,
           "heartrate": 200, "spo2": 7}, _T0 + timedelta(hours=40))
    _tick(prazdny, _T0 + timedelta(hours=60))
    assert log.errors == []  # od posledního zápisu uběhlo jen 20 h


def test_kdo_ouru_nema_nebudi_nikdy(log):
    """⛔ „not_connected" NENÍ porucha — jinak by watchdog vyl všem a naučili
    bychom se ho ignorovat (tatáž úvaha jako `sensor_present` u Libre)."""
    nemam = {"status": "error", "reason": "not_connected"}
    for hours in (0, 24, 48, 72, 96):
        _tick(nemam, _T0 + timedelta(hours=hours))
    assert log.errors == []


def test_vyjimka_se_pocita_jako_neteklo(log):
    """Výjimka je pro tok dat totéž co „nic nepřiteklo" — ⛔ nesmí watchdog
    uspat tím, že se kontrola přeskočí."""
    _tick({"status": "exception", "reason": "TimeoutError"}, _T0)
    _tick({"status": "exception", "reason": "TimeoutError"},
          _T0 + timedelta(hours=49))
    assert len(log.errors) == 1
    assert log.errors[0][1]["last_status"] == "exception"


def test_throttle_nedela_radek_pri_kazdem_tiku(log):
    """Smyčka běží à 6 h; ⛔ trvalý výpadek nesmí vyrobit řádek pokaždé."""
    prazdny = {"status": "completed", "sleep": 0}
    _tick(prazdny, _T0)
    for hours in (49, 55, 59):           # křik + dva tiky uvnitř 12h brzdy
        _tick(prazdny, _T0 + timedelta(hours=hours))
    assert len(log.errors) == 1
    _tick(prazdny, _T0 + timedelta(hours=62))   # 13 h po prvním křiku
    assert len(log.errors) == 2


def test_prvni_tik_po_restartu_nevystreli(log):
    """Registry i tenhle watchdog jsou in-memory; po deployi ⛔ nesmí
    poplach padnout hned."""
    _tick({"status": "completed", "sleep": 0}, _T0)
    assert log.errors == []
    assert 1 in ws._last_oura_rows


def test_cooldown_se_nepocita_ani_tak_ani_tak(log):
    """`skipped` = `sync_oura_data` vědomě nic nedělal (1h cooldown).
    ⛔ Není to úspěch, ⛔ ani mlčení — reference se nemění."""
    _tick({"status": "completed", "sleep": 3}, _T0)
    before = ws._last_oura_rows[1]
    _tick({"status": "skipped", "reason": "cooldown (1h)"},
          _T0 + timedelta(hours=6))
    assert ws._last_oura_rows[1] == before
    assert log.errors == []


def test_pocitani_radku_ignoruje_nesmyslne_hodnoty():
    assert ws._oura_rows_written({"sleep": 3, "readiness": 2}) == 5
    assert ws._oura_rows_written({"status": "completed"}) == 0
    assert ws._oura_rows_written({"sleep": True}) == 0     # bool není počet
    assert ws._oura_rows_written({"sleep": None}) == 0
    assert ws._oura_rows_written({"sleep": "7"}) == 0


# ═══════════════════════════════════════════════════════════════════════════
# 3) Telemetrie: WARNING s `errors=` musí dotéct do „Chyby appky"
# ═══════════════════════════════════════════════════════════════════════════

def test_marker_errors_je_v_seznamu():
    assert "errors" in tel._WARNING_ERROR_MARKERS
    assert "error" in tel._WARNING_ERROR_MARKERS  # ⛔ původní se neztratil


def _captured(monkeypatch, level, event_dict):
    seen = []
    monkeypatch.setattr(tel, "_capture_event_dict",
                        lambda lvl, mod, ed: seen.append((lvl, ed)))
    monkeypatch.setattr(tel, "_enabled", lambda: True)
    monkeypatch.setattr(tel, "_capture_warnings", lambda: True)
    tel.telemetry_processor(None, level, dict(event_dict))
    return seen


def test_selhani_oury_ze_scheduleru_doteče_do_errors(monkeypatch):
    """Tvar 1:1 podle `tasks/wearables_sync.py` — ⛔ ne vymyšlený."""
    seen = _captured(monkeypatch, "warning", {
        "event": "wearables.oura.done", "logger": "tasks.wearables_sync",
        "user_id": 1, "status": "partial", "reason": None,
        "errors": {"sleep": "http_403"},
    })
    assert len(seen) == 1


def test_partial_sync_oury_doteče_do_errors(monkeypatch):
    """Tvar 1:1 podle `services/oura_sync_service.py:oura.sync_partial`."""
    seen = _captured(monkeypatch, "warning", {
        "event": "oura.sync_partial", "logger": "services.oura_sync_service",
        "user_id": 1, "days": 7, "errors": {"heartrate": "http_429"},
        "sleep": 7, "readiness": 7, "heartrate": 0, "spo2": 7,
    })
    assert len(seen) == 1


def test_bezne_provozni_varovani_se_dal_nesbira(monkeypatch):
    """⚠️ ZAHLCENÍ: marker se rozšířil o JEDEN klíč, ⛔ ne o „sbírej vše"."""
    seen = _captured(monkeypatch, "warning", {
        "event": "libre_sync.skip_locked", "logger": "tasks.libre_sync",
        "user_id": 1, "status": "skipped",
    })
    assert seen == []


def test_odhlaseni_z_telemetrie_dal_funguje(monkeypatch):
    """`telemetry=False` musí přebít i nový marker."""
    seen = _captured(monkeypatch, "warning", {
        "event": "libre.fetch_failed", "logger": "services.libre_link_up_poller",
        "errors": {"x": "timeout"}, "telemetry": False,
    })
    assert seen == []
