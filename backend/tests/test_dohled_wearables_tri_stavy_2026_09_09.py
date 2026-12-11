"""⭐ Dohled a wearables: ⚪ „nikdo to nemá" ⛔ ≠ ⏳ „je to rozbité" (2026-09-09).

PROČ EXISTUJE
-------------
Rozbor ``docs/ROZBOR-WEARABLES-TRI-STAVY-2026-09-09.md`` (D-01 … D-12): platformní
sonda ``/system → data.ingest`` znala jen ``max(timestamp)`` přes celou tabulku.
Zdroj, který dnes NIKDO nemá, ale z něhož kdysi něco přiteklo (test, bývalý
účet, odpojený prsten — odpojení data nemaže), byl ⏳ ``stale`` NAVŽDY a barvil
celou stránku Systém žlutě. A k-anonymní karta ``/system/ingest-health`` měla
jmenovatel Z DAT, takže porucha delší než lookback sama zmizela.

⭐ Nový vstup: „má zdroj aspoň jeden aktivní účet?" z JEDINÉHO registru
``services/wearable_source_registry.py`` (Oura = token, Garmin = aktivní
device token, Health Connect = ⛔ nevíme).

⛔ Nic z toho nesahá na CGM, IOB, bolus ani alarmy glykémie — je to čistě o tom,
CO SE O ZDROJI ŘÍKÁ v dohledu.

    cd backend && python -m pytest tests/test_dohled_wearables_tri_stavy_2026_09_09.py -q
"""
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402

from services import admin_dashboard_service as ads  # noqa: E402
from services import patient_ops_service as pos  # noqa: E402
from services import wearable_source_registry as wsr  # noqa: E402


# ═══════════════════════════════════════════════════════════════════════════
#  Falešná DB — fronta odpovědí v pořadí dotazů (kontrakt, ⛔ ne SQL)
# ═══════════════════════════════════════════════════════════════════════════

class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows if rows is not None else []
        self._scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _QueueDb:
    def __init__(self, results):
        self._queue = list(results)
        self.calls = 0

    async def execute(self, *_args, **_kwargs):
        self.calls += 1
        if not self._queue:
            raise RuntimeError("fronta odpovědí prázdná — test se ptá víckrát, než čekal")
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item  # simulace spadlého dotazu
        return item

    def begin_nested(self):
        @asynccontextmanager
        async def _cm():
            yield

        return _cm()


class _BoomDb(_QueueDb):
    """Každý dotaz spadne — pro fail-safe větve."""

    async def execute(self, *_args, **_kwargs):
        raise RuntimeError("db down")


def _ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


@pytest.fixture(autouse=True)
def _garmin_per_metrika_bere_jeden_dotaz(monkeypatch):
    """⌚ 2026-09-23 (`GB-CIQ-FRESH`): sonda Garminu už ⛔ nedělá jeden
    `max(timestamp)`, ale čte čerstvost PER METRIKA (`garmin_metric_freshness`,
    tokeny + vzorky + legacy sloupce = řada dotazů). Fronta odpovědí v tomhle
    souboru stojí na „jeden dotaz per zdroj", takže se tu per-metrika sonda
    nahradí za JEDEN dotaz z fronty a jeho výsledek se podá jako tep. Co
    tenhle soubor hlídá (⚪ / ⏳ / fail-safe registru), tím zůstává beze změny;
    per-metrika logiku hlídá `test_garmin_cerstvost_per_metriku_2026_09_23`.
    """
    from services import garmin_metric_freshness as gmf

    async def _jeden_dotaz(db, *, user_ids=None, now=None):
        last = (await db.execute(None)).scalar()
        return {m: (last if m == "heart_rate" else None) for m in gmf.METRIC_KIND}

    monkeypatch.setattr(gmf, "last_by_metric", _jeden_dotaz)


# ═══════════════════════════════════════════════════════════════════════════
# 1) Čistá pravidla: nový stav a jeho místo v žebříčku
# ═══════════════════════════════════════════════════════════════════════════

def test_nikdo_nema_je_not_configured_bez_ohledu_na_stari_dat():
    """⭐ JÁDRO D-01: `configured=False` přebije věk. Odpojený prsten nechal
    v DB 40 dní stará data — dřív ⏳ stale navždy, teď ⚪."""
    fresh, state = ads._freshness_from_age(40 * 86_400, 36 * 3600, 72 * 3600, configured=False)
    assert state == ads.STATE_NOT_CONFIGURED == "not_configured"
    assert fresh == ads.FRESH_UNKNOWN
    # ⛔ I čerstvá data bez vlastníka jsou ⚪ — někdo je poslal a odpojil se.
    assert ads._freshness_from_age(60, 36 * 3600, 72 * 3600, configured=False)[1] == "not_configured"


def test_ma_nebo_nevime_rozhoduje_vek_jako_driv():
    """⛔ `True` / `None` (CGM, Health Connect) = staré chování beze změny."""
    for configured in (True, None):
        assert ads._freshness_from_age(60, 900, 1800, configured)[1] == "ok"
        assert ads._freshness_from_age(1000, 900, 1800, configured)[1] == "degraded"
        assert ads._freshness_from_age(5000, 900, 1800, configured)[1] == "stale"
        assert ads._freshness_from_age(None, 900, 1800, configured)[1] == "not_instrumented"
    # Výchozí volání (bez argumentu) = kompatibilní se vším, co už existuje.
    assert ads._freshness_from_age(None, 900, 1800)[1] == "not_instrumented"


def test_not_configured_nikdy_nezhorsi_celkovy_stav():
    """⭐ D-03: volba uživatelů ⛔ nesmí zbarvit „Technický stav systému"."""
    assert ads._worst_state(["ok", "not_configured"]) == "ok"
    assert ads._worst_state(["not_configured"]) == "ok"
    # ⛔ A opačně: skutečná porucha se přes ⚪ neschová.
    assert ads._worst_state(["not_configured", "stale"]) == "stale"
    # 🪤 Kdyby stav v tabulce chyběl, bral by se jako 4 (= unknown).
    assert ads._SEVERITY[ads.STATE_NOT_CONFIGURED] == 0


# ═══════════════════════════════════════════════════════════════════════════
# 2) Registr: kdo zdroj MÁ, platformně jedním dotazem
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_platformni_vlastnictvi_oura_garmin_hc():
    db = _QueueDb([
        _Result(rows=[(1,), (3,)]),   # oura_tokens
        _Result(rows=[(2,)]),         # device_tokens garmin_ciq aktivní
    ])
    owners = await wsr.platform_connected_users(db, [1, 2, 3])
    assert owners["oura"] == {1, 3}
    assert owners["garmin"] == {2}
    # ⛔ Health Connect nemá pozitivní detekci ⇒ „nevíme", ⛔ ne prázdná množina.
    assert owners["health_connect"] is None
    # ⭐ Jeden dotaz na zdroj s detekcí, ⛔ ne N per uživatel.
    assert db.calls == 2


@pytest.mark.asyncio
async def test_platformni_vlastnictvi_je_fail_safe():
    """Spadlá DB ⇒ `None` (nevíme) pro všechno, ⛔ žádná výjimka ven."""
    owners = await wsr.platform_connected_users(_BoomDb([]), [1, 2])
    assert set(owners) == set(wsr.source_keys())
    assert all(v is None for v in owners.values())


@pytest.mark.asyncio
async def test_spadly_dotaz_jednoho_zdroje_neshodi_ostatni_a_vrati_savepoint():
    """🪤 Postgres: chyba SQL zruší celou transakci. Dohled proto dává SAVEPOINT
    per zdroj (`isolate`). Výjimka musí z `async with` VYLÉTNOUT (savepoint se
    vrátí) a chytit se až v registru — Oura `None`, Garmin dál spočítaný."""
    events: list[str] = []

    @asynccontextmanager
    async def _isolate():
        events.append("enter")
        try:
            yield
            events.append("exit_ok")
        except Exception:
            events.append("exit_rollback")
            raise

    db = _QueueDb([RuntimeError("oura_tokens: relation does not exist"),
                   _Result(rows=[(7,)])])
    owners = await wsr.platform_connected_users(db, [7, 8], isolate=_isolate)
    assert owners["oura"] is None
    assert owners["garmin"] == {7}
    # ⭐ Dva zdroje s dotazem + HC (bez dotazu, ale izolovaný taky) = 3 vstupy;
    # první skončil rollbackem, další dva čistě.
    assert events == ["enter", "exit_rollback", "enter", "exit_ok", "enter", "exit_ok"]


@pytest.mark.asyncio
async def test_bez_uzivatelu_nerika_nikdo_nema():
    """⛔ Nula účtů ⇒ u zdrojů s rychlou detekcí prázdná množina (nikdo), u
    zdrojů bez ní `None` — ⛔ ne falešná jistota z nuly vzorků."""
    owners = await wsr.platform_connected_users(_QueueDb([]), [])
    assert owners["oura"] == set() and owners["garmin"] == set()
    assert owners["health_connect"] is None


def test_kazdy_zdroj_s_detekci_ma_i_rychlou_platformni_variantu():
    """⭐ Pravidlo rozšiřitelnosti: kdo umí říct „uživatel to má", umí to říct
    i pro celou platformu jedním dotazem. HC (detekce None) je výjimka."""
    for spec in wsr.all_sources():
        if spec.key == "health_connect":
            assert spec.connected_users is None
        else:
            assert spec.connected_users is not None, spec.key


# ═══════════════════════════════════════════════════════════════════════════
# 3) Platformní sonda `/system → data.ingest` (D-02)
# ═══════════════════════════════════════════════════════════════════════════

def _flow_db(*, oura_owner_ids, garmin_owner_ids, last_by_key):
    """Fronta: aktivní účty → registr (oura, garmin) → max() per zdroj v
    pořadí registru sondy: dexcom, libre, garmin, oura, health_connect."""
    return _QueueDb([
        _Result(rows=[1, 2, 3]),
        _Result(rows=[(u,) for u in oura_owner_ids]),
        _Result(rows=[(u,) for u in garmin_owner_ids]),
    ] + [
        _Result(scalar=last_by_key.get(key))
        for key in ("dexcom", "libre", "garmin", "oura", "health_connect")
    ])


@pytest.mark.asyncio
async def test_odpojena_oura_je_v_sonde_bila_ne_zlutá():
    """⭐ D-02: Oura se starými daty a bez jediného tokenu = ⚪ not_configured.
    Garmin s tokenem a čerstvými daty = ✅. CGM `configured` nezná."""
    db = _flow_db(
        oura_owner_ids=[], garmin_owner_ids=[2],
        last_by_key={"dexcom": _ago(minutes=3), "garmin": _ago(minutes=2),
                     "oura": _ago(days=40)},
    )
    rows = {r["key"]: r for r in await ads._ingest_freshness(db)}

    assert rows["oura"]["state"] == "not_configured"
    assert rows["oura"]["configured"] is False
    # ⭐ Kontext zůstává (obrazovka smí říct „naposledy před 40 dny"), ⛔ ale
    # stav není stale.
    assert rows["oura"]["age_seconds"] is not None and rows["oura"]["last_ingest_at"]

    assert rows["garmin"]["state"] == "ok" and rows["garmin"]["configured"] is True
    assert rows["dexcom"]["state"] == "ok" and rows["dexcom"]["configured"] is None
    assert rows["libre"]["state"] == "not_instrumented"
    # ⛔ HC bez detekce → rozhodují data → nikdy nic = not_instrumented, configured None.
    assert rows["health_connect"]["state"] == "not_instrumented"
    assert rows["health_connect"]["configured"] is None


@pytest.mark.asyncio
async def test_ma_a_netece_zustava_stale():
    """⛔ PROTIPÓL: Garmin má aktivní token a data 5 h stará ⇒ ⏳ stale.
    ⚪ nesmí schovat skutečnou poruchu."""
    db = _flow_db(
        oura_owner_ids=[1], garmin_owner_ids=[1],
        last_by_key={"garmin": _ago(hours=5), "oura": _ago(hours=10)},
    )
    rows = {r["key"]: r for r in await ads._ingest_freshness(db)}
    assert rows["garmin"]["state"] == "stale" and rows["garmin"]["configured"] is True
    assert rows["oura"]["state"] == "ok" and rows["oura"]["configured"] is True


@pytest.mark.asyncio
async def test_selhany_registr_neshodi_sondu_a_chova_se_jako_driv(monkeypatch):
    """FAIL-SAFE: registr spadne ⇒ `configured=None` všude ⇒ staré chování."""
    async def _boom(db, ids):
        raise RuntimeError("registr down")

    monkeypatch.setattr(wsr, "platform_connected_users", _boom)
    db = _QueueDb([_Result(rows=[1])] + [
        _Result(scalar=last) for last in (None, None, _ago(days=9), None, None)
    ])
    rows = {r["key"]: r for r in await ads._ingest_freshness(db)}
    assert rows["garmin"]["state"] == "stale"
    assert all(r["configured"] is None for r in rows.values())


@pytest.mark.asyncio
async def test_obalka_system_ignoruje_not_configured(monkeypatch):
    """⭐ D-03 na skutečné obálce `/system`: jeden ⚪ zdroj ⇒ obálka `ok`.
    ⛔ A `not_configured` se do obálky NIKDY nedostane — dohled má fail-closed
    allowlist stavů obálky a tenhle stav v ní nezná (ani nemusí)."""
    async def _db_state(db):
        return "ok", 1

    async def _mig_state(db):
        return "ok", {"current": "0080", "head": "0080", "match": True}

    async def _storage():
        return "ok", {}

    def _row(key, state):
        return {"key": key, "kind": "daily", "age_seconds": None, "state": state,
                "freshness": "unknown", "last_ingest_at": None, "configured": None}

    async def _ingest_all_white(db):
        return [_row("dexcom", "ok"), _row("oura", "not_configured"),
                _row("garmin", "not_configured")]

    async def _ingest_with_stale(db):
        return [_row("dexcom", "ok"), _row("oura", "not_configured"),
                _row("garmin", "stale")]

    monkeypatch.setattr(ads, "_database_state", _db_state)
    monkeypatch.setattr(ads, "_migrations_state", _mig_state)
    monkeypatch.setattr(ads, "_storage_state", _storage)
    monkeypatch.setattr(ads, "_scheduler_summary", lambda snap: ("ok", {}, []))

    monkeypatch.setattr(ads, "_ingest_freshness", _ingest_all_white)
    assert (await ads.get_system(None))["state"] == "ok"

    # ⛔ Kontrola, že test umí spadnout: skutečná porucha obálku zhorší.
    monkeypatch.setattr(ads, "_ingest_freshness", _ingest_with_stale)
    assert (await ads.get_system(None))["state"] == "stale"


# ═══════════════════════════════════════════════════════════════════════════
# 4) K-anonymní karta `/system/ingest-health` (D-04)
# ═══════════════════════════════════════════════════════════════════════════

def _health_db(active_ids, *, oura_owner_ids, garmin_owner_ids, rows_per_source):
    return _QueueDb([
        _Result(rows=list(active_ids)),
        _Result(rows=[(u,) for u in oura_owner_ids]),
        _Result(rows=[(u,) for u in garmin_owner_ids]),
    ] + [_Result(rows=rows) for rows in rows_per_source])


def _sent(count, *, age_seconds=300):
    last = _ago(seconds=age_seconds)
    return [(index + 1, last) for index in range(count)]


@pytest.mark.asyncio
async def test_porucha_delsi_nez_lookback_uz_sama_nezmizi():
    """⭐ JÁDRO D-04: 6 účtů MÁ Ouru, v okně neposlal NIKDO.
    Dřív: connected = 0 (z dat) ⇒ suppressed ⇒ porucha neviditelná.
    Teď: connected = 6 (z tokenů), fresh = 0 ⇒ `stale`."""
    six = list(range(1, 7))
    db = _health_db(six, oura_owner_ids=six, garmin_owner_ids=[],
                    rows_per_source=[[], [], [], [], []])
    envelope = await ads.get_ingest_health(db)
    oura = {s["source_key"]: s for s in envelope["data"]["sources"]}["oura"]
    assert oura["state"] == ads.STATE_OK  # obálka řádku = sonda proběhla
    assert oura["connected_users"] == 6
    assert oura["fresh_users"] == 0
    assert oura["pipeline_state"] == "stale"


@pytest.mark.asyncio
async def test_data_bez_vlastnika_se_do_cerstvosti_nepocitaji():
    """Odpojení data nemaže (rozbor V2): 6 účtů poslalo Oura data, ale token
    má jen 5 ⇒ jmenovatel 5 a čitatel jen z těch pěti (⛔ ne 6/5 = 120 %)."""
    db = _health_db(list(range(1, 7)), oura_owner_ids=[1, 2, 3, 4, 5], garmin_owner_ids=[],
                    rows_per_source=[[], [], [], _sent(6), []])
    envelope = await ads.get_ingest_health(db)
    oura = {s["source_key"]: s for s in envelope["data"]["sources"]}["oura"]
    assert oura["connected_users"] == 5
    assert oura["fresh_users"] == 5
    assert oura["fresh_pct"] == 100.0


@pytest.mark.asyncio
async def test_nikdo_nema_rekne_kanon_karta_sama(monkeypatch):
    """⚪ „NIKDO NEMÁ OURU" — ⛔ ne porucha, ⛔ ne nula, ⛔ ne ❔.

    ⚠️ 2026-09-18 SE TENHLE ZÁMĚR OBRÁTIL, a je to část rozhodnutí majitele:
      * dřív: pod k≥5 se to ⛔ nevrátilo vůbec (`suppressed`) a ⚪ „nikdo
        nepoužívá" říkala jen platformní sonda `/system → ingest`;
      * teď: práh je sundaný ⇒ karta to musí říct SAMA. ⛔ A ⛔ nesmí z toho
        udělat ❔ `unknown` — trvalé ❔ nad něčím, co je v pořádku, je trénink
        ignorovat ❔ (nález D-03). ⇒ ⚪ `not_configured`, severita 0,
        ⛔ nebarví platformu.
    ⚠️ Registr MUSÍ odpovědět: `not_configured` znamená „VÍME, že ho nikdo
    nemá". Když registr mlčí, je to ❔ (druhý test níž).
    """
    db = _health_db(list(range(1, 7)), oura_owner_ids=[], garmin_owner_ids=[],
                    rows_per_source=[[], [], [], _sent(6), []])
    envelope = await ads.get_ingest_health(db)
    oura = {s["source_key"]: s for s in envelope["data"]["sources"]}["oura"]
    assert oura["state"] == ads.STATE_NOT_CONFIGURED
    assert oura["connected_users"] == 0
    assert oura["pipeline_state"] == ads.STATE_NOT_CONFIGURED
    # ⛔ Žádná dopočítaná procenta ani medián — není z čeho.
    assert "fresh_pct" not in oura


@pytest.mark.asyncio
async def test_nikdo_nema_se_s_vracenym_prahem_zase_schova(monkeypatch):
    """⛔ Cesta ZPĚT musí být úplná: se zapnutou suppression se řádek zase skryje.

    ⭐ Kdyby se `AGGREGATE_K_SUPPRESSION` vrátilo na `True` jen napůl, byl by
    výsledek horší než obě varianty — část dohledu schovává, část ne.
    """
    monkeypatch.setattr(ads, "AGGREGATE_K_SUPPRESSION", True)
    db = _health_db(list(range(1, 7)), oura_owner_ids=[], garmin_owner_ids=[],
                    rows_per_source=[[], [], [], _sent(6), []])
    envelope = await ads.get_ingest_health(db)
    oura = {s["source_key"]: s for s in envelope["data"]["sources"]}["oura"]
    assert oura["state"] == ads.STATE_SUPPRESSED
    assert oura["connected_users"] is None


@pytest.mark.asyncio
async def test_cgm_a_hc_maji_jmenovatel_z_dat_jako_driv():
    """⛔ CGM ani Health Connect registr vlastnictví nemají ⇒ beze změny."""
    six = list(range(1, 7))
    db = _health_db(six, oura_owner_ids=[], garmin_owner_ids=[],
                    rows_per_source=[_sent(6), [], [], [], _sent(6)])
    envelope = await ads.get_ingest_health(db)
    sources = {s["source_key"]: s for s in envelope["data"]["sources"]}
    assert sources["dexcom"]["connected_users"] == 6
    assert sources["health_connect"]["connected_users"] == 6


# ═══════════════════════════════════════════════════════════════════════════
# 5) Karta pacienta: `has_garmin` (D-12)
# ═══════════════════════════════════════════════════════════════════════════

def _hb():
    return {"received_at": datetime.now(timezone.utc), "monitoring_enabled": True,
            "perm_notifications": True, "alarm_low_enabled": True}


def test_has_garmin_je_v_app_bloku_a_neni_provozni_stav():
    now = datetime.now(timezone.utc)
    bez = pos.evaluate_patient(now=now, label="P-abc123", cgm_last_at=now,
                               night_timestamps=[], heartbeat=_hb(), has_garmin=False)
    s_hodinkami = pos.evaluate_patient(now=now, label="P-abc123", cgm_last_at=now,
                                       night_timestamps=[], heartbeat=_hb(), has_garmin=True)
    nevime = pos.evaluate_patient(now=now, label="P-abc123", cgm_last_at=now,
                                  night_timestamps=[], heartbeat=_hb())
    assert bez["app"]["has_garmin"] is False
    assert s_hodinkami["app"]["has_garmin"] is True
    assert nevime["app"]["has_garmin"] is None
    # ⛔ Inventář, ne provoz: stav ani důvody se nemění.
    assert bez["state"] == s_hodinkami["state"] == nevime["state"]
    assert bez["reasons"] == s_hodinkami["reasons"]
    # ⛔ Žádný float (síto dohledu `_assert_no_floats`).
    assert not isinstance(bez["app"]["has_garmin"], float)


def test_has_garmin_je_i_ve_vetvi_nikdy_nezacal():
    """⭐ `app` musí mít v OBOU větvích stejné klíče (Jinja `Undefined` past)."""
    now = datetime.now(timezone.utc)
    row = pos.evaluate_patient(now=now, label="P-abc123", cgm_last_at=None,
                               night_timestamps=[], heartbeat=None, has_garmin=False)
    assert row["state"] == "not_started"
    assert row["app"]["has_garmin"] is False
    full = pos.evaluate_patient(now=now, label="P-abc123", cgm_last_at=now,
                                night_timestamps=[], heartbeat=_hb())
    assert set(row["app"]) == set(full["app"])
