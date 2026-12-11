"""👁️ PER-PACIENTSKÉ „OČEKÁVANÉ ZDROJE" — které zdroje se u TOHOHLE člověka MAJÍ hlásit.

═══════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL EXISTUJE (2026-09-23, backlog 🟡 Dohled)
═══════════════════════════════════════════════════════════════════════════
Stránka `/patients` uměla říct, jestli tečou CGM data a jestli se hlásí
telefon. ⛔ Neuměla říct, které zdroje se u konkrétního pacienta **mají**
hlásit — a jestli se hlásí. Platformní sonda „🚰 Tok dat ze zdrojů" je
maximum přes všechny účty: stačí jeden živý účet a Oura svítí zeleně, i když
u druhého pacienta prsten mlčí týden.

⭐ TŘI STAVY (⛔ nikdy nevydávat neznalost za zelenou):
  ✅ ``ok``            — zdroj se čeká a data jsou v prahu,
  🔴 ``stale``         — zdroj se čeká a data JSOU, ale za prahem (víme o problému),
  🔴 ``no_data``       — zdroj se čeká (token / spárování / záměr) a ⛔ nikdy
                         nic nedorazilo,
  ❔ ``unknown``       — NEVÍME, jestli se zdroj čeká (žádná pozitivní
                         detekce a žádná data — Health Connect), nebo sonda
                         selhala,
  ⚪ ``not_expected``  — pacient zdroj nemá / řekl ``dont_use``·``pause`` /
                         data starší než okno očekávání ⇒ ⭐ mlčet.
                         ⭐ T1-28 (2026-09-29): i CGM, které nic neví, když
                         pacient prokazatelně používá TO DRUHÉ CGM (Libre
                         u Dexcom pacienta a naopak; ``detection="other_cgm"``,
                         viz ``apply_other_cgm``).

⭐ KOTVA = DATUM DAT, ⛔ NE ``created_at``. „Kdy to přišlo" ≠ „z kdy to je":
po zpětném doplnění starého spánku by ``created_at`` tvrdil „čerstvé". Kotvy:
  * Oura      → ``wearable_source_registry._anchor_oura`` (tep / ``bedtime_end``;
                fallback ``created_at`` se PŘIZNÁ jako ``anchor="inserted"``),
  * Garmin    → ``garmin_metric_freshness`` — stav podle prahu KAŽDÉ metriky
                (nejhorší známá; ⛔ kroky neschovají mrtvý tep), kotva = metrika,
                která o stavu rozhoduje (GAP02, V4-H 2026-09-26),
  * Dexcom / Libre → ``max(glucose_readings.timestamp)`` daného zdroje,
  * Health Connect → NOVĚJŠÍ z ``max(health_connect_hr_readings.timestamp)``
                a konce dne ``max(health_connect_daily.date)`` (``anchor="date"``,
                nejvýš ``now``; GAP01, V4-H 2026-09-26).

⚖️ SOUHLAS: bez uděleného ``third_party_integrations`` (účel, který kryje
Garmin / Oura / Dexcom / Libre / Health Connect) se ⛔ NEPOSÍLÁ NIC — ani
kotvy, ani stavy. Blok jen řekne ``consent="missing"``. ❔ ``unknown`` = souhlas
se nepodařilo zjistit ⇒ taky nic (fail-closed).

⛔ HRANICE: ⛔ nevstupuje do ``state`` ani ``reasons`` pacienta (🩺 jediná
výjimka od B7, 30. 9. 2026: ``health_connect_expected_from_sources`` říká
``patient_ops_service.evaluate_patient``, jestli je chybějící oprávnění
k Health Connectu nález — sám blok se nemění), ⛔ nesahá na
``record_outcome`` / ``task_registry`` ani na alarmovou cestu. Je to
INVENTÁŘ, ⛔ ne provoz. Ven jdou jen časy, celé sekundy, stavy a klíče —
⛔ ani jedna zdravotní hodnota, ⛔ žádný float (síto dohledu je odmítne).
"""
from __future__ import annotations

from contextlib import nullcontext
from datetime import date as _date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select

CONSENT_PURPOSE = "third_party_integrations"

# ⭐ SYAI-1 (27. 10. 2026, runbook vlny §3.4): + ``syai`` (Syai Tag přes telefon),
# na KONCI ⇒ pořadí dosavadních řádků na `/patients` beze změny.
SOURCE_KEYS: tuple[str, ...] = ("oura", "garmin", "dexcom", "libre", "health_connect", "syai")

STATE_OK = "ok"
STATE_STALE = "stale"
STATE_NO_DATA = "no_data"
STATE_UNKNOWN = "unknown"
STATE_NOT_EXPECTED = "not_expected"

#: (aging, stale) v sekundách — shodné s platformní sondou (`admin_dashboard_service`).
THRESH_CGM = (15 * 60, 30 * 60)
THRESH_GARMIN = (90 * 60, 180 * 60)
THRESH_DAILY = (36 * 3600, 72 * 3600)
STALE_AFTER = {
    "oura": THRESH_DAILY[1],
    "garmin": THRESH_GARMIN[1],
    "dexcom": THRESH_CGM[1],
    "libre": THRESH_CGM[1],
    "syai": THRESH_CGM[1],
    "health_connect": THRESH_DAILY[1],
}

#: Bez pozitivní detekce rozhodují data — ale jen NEDÁVNÁ. Libre, které
#: majitel od 7/2026 nepoužívá, ⛔ nesmí být 🔴 napořád (táž úvaha jako
#: `policy.INGEST_EXPECTED_WITHIN_DAYS` v dohledu).
EXPECTED_WITHIN = timedelta(days=30)

_CGM_DEXCOM_SOURCES = ("dexcom_share", "dexcom_g7")
_CGM_LIBRE_SOURCES = ("libre_api", "libre2", "libre3", "libre_ble")
# ⭐ SYAI-1: Syai zapisuje jen telefon (``source='syai_app'``) — serverové
# připojení (tabulka) ⛔ neexistuje, „čeká se" pozná jen tep telefonu nebo data.
_CGM_SYAI_SOURCES = ("syai_app",)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    dt = _as_utc(dt)
    return None if dt is None else dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# ═══════════════════════════════════════════════════════════════════════════
# ČISTÁ FUNKCE — rozhodnutí o stavu jednoho zdroje
# ═══════════════════════════════════════════════════════════════════════════

def data_within_expected_window(last_data_at: Optional[datetime], now: datetime) -> bool:
    """Jsou poslední data zdroje „nedávná" (≤ ``EXPECTED_WITHIN`` = 30 dní)?

    ⭐ JEDINÁ definice „nedávných dat" — používá ji ``classify_source`` (zdroj
    bez pozitivní detekce: data starší ⇒ ⚪ nečeká se) i
    ``health_connect_expected`` (dohled: má chybějící oprávnění k Health
    Connectu zežloutnout?). Žádná data ⇒ ``False``.
    """
    last = _as_utc(last_data_at)
    moment = _as_utc(now)
    if last is None or moment is None:
        return False
    age = max(0, int((moment - last).total_seconds()))
    return age <= int(EXPECTED_WITHIN.total_seconds())


def health_connect_expected(
    *,
    intent_override: Optional[bool],
    last_data_at: Optional[datetime],
    now: datetime,
) -> bool:
    """🩺 Očekává se u pacienta Health Connect? (B7, 30. 9. 2026, schváleno majitelem)

    Health Connect je ⛔ **volitelný** (jako Oura a Garmin). Chybějící
    oprávnění je nález jen tehdy, když ho člověk **používá**:

    * záměr uživatele (``user_data_sources``) — ``use`` ⇒ ``True``,
      ``dont_use`` / ``pause`` ⇒ ``False`` (⭐ záměr přebíjí data — stejné
      pořadí jako ``_probe_source``: ``intent_override`` vyhrává), jinak
    * data z Health Connectu za posledních 30 dní (kotva ``_hc_anchor``) ⇒
      ``True`` (= oprávnění bylo a nejspíš se odebralo).

    ⚠️ Fakt z tepu (``hc_permissions_granted``) sem ZÁMĚRNĚ ⛔ nevstupuje —
    právě ten se tu vyhodnocuje (v inventáři ``sources`` z něj ``False``
    dělá ⚪; tady by to byl kruh: „nemá oprávnění ⇒ nečeká se ⇒ nehlásit").
    """
    if intent_override is not None:
        return bool(intent_override)
    return data_within_expected_window(last_data_at, now)


def health_connect_expected_from_sources(block: Optional[dict], *, now: datetime) -> Optional[bool]:
    """Totéž rozhodnutí z hotového bloku ``sources`` pacienta — ⛔ BEZ DOTAZU do DB.

    Blok už nese všechno potřebné (``detection == "intent"`` + ``expected``
    = záměr; ``last_data_at`` = kotva ``_hc_anchor``). Dohled tak nepřidá
    ani jeden dotaz na pacienta (⛔ N+1).

    ``None`` = nevíme (bez souhlasu ``third_party_integrations`` blok nic
    nenese, sonda selhala, řádek chybí) ⇒ volající ⛔ nesmí hlásit nález.
    """
    if not isinstance(block, dict):
        return None
    items = block.get("items")
    if not isinstance(items, list):
        return None
    item = next((i for i in items if isinstance(i, dict) and i.get("key") == "health_connect"), None)
    if item is None or item.get("detection") == "probe_failed":
        return None
    intent = item.get("expected") if item.get("detection") == "intent" else None
    last: Optional[datetime] = None
    raw = item.get("last_data_at")
    if isinstance(raw, str) and raw:
        try:
            last = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return health_connect_expected(intent_override=intent, last_data_at=last, now=now)


def classify_source(
    *,
    key: str,
    now: datetime,
    expected: Optional[bool],
    last_data_at: Optional[datetime],
    anchor: Optional[str],
    detection: str,
    stale_metrics: tuple[str, ...] = (),
    note: Optional[str] = None,
) -> dict:
    """Stav jednoho zdroje u jednoho pacienta. Čistá funkce, žádná DB.

    ``expected``: True = čeká se (token / spárování / záměr ``use`` / telefon
    hlásí zdroj) · False = nečeká se (odpojeno / ``dont_use`` / ``pause``) ·
    None = ⛔ neumíme poznat ⇒ rozhodnou NEDÁVNÁ data (``EXPECTED_WITHIN``).
    """
    now = _as_utc(now)
    last = _as_utc(last_data_at)
    age = None if last is None else max(0, int((now - last).total_seconds()))

    if expected is False:
        state = STATE_NOT_EXPECTED
    elif expected is None:
        if last is None:
            # ⛔ Ani detekce, ani data: netvrdíme „nemá" ani „má" — NEVÍME.
            state = STATE_UNKNOWN
        elif not data_within_expected_window(last, now):
            # B7 (30. 9. 2026): táž hranice jako `health_connect_expected` —
            # ⭐ jedna funkce, ⛔ ne dvě definice „nedávných dat".
            state = STATE_NOT_EXPECTED
            detection = "data_old"
        else:
            detection = "data"
            state = STATE_STALE if age > STALE_AFTER[key] else STATE_OK
    else:  # expected is True
        if last is None:
            state = STATE_NO_DATA
        else:
            state = STATE_STALE if age > STALE_AFTER[key] else STATE_OK

    return {
        "key": key,
        "expected": expected,
        "state": state,
        "last_data_at": _iso(last),
        "age_seconds": age,
        "anchor": anchor if last is not None else None,
        "detection": detection,
        "stale_metrics": list(stale_metrics),
        "stale_after_seconds": STALE_AFTER[key],
        "note": note,
    }


#: T1-28 (2026-09-29): CGM klíče a lidské jméno pro poznámku.
#: ⭐ SYAI-1 (27. 10. 2026): dřív DVOJICE natvrdo (``dexcom ↔ libre``) ⇒ se
#: třetím CGM zobecněno na „KTERÉKOLI JINÉ CGM z množiny". Pořadí = pořadí
#: v poznámce (deterministické).
_CGM_KEYS: tuple[str, ...] = ("dexcom", "libre", "syai")
_CGM_NAMES = {"dexcom": "Dexcom", "libre": "Libre", "syai": "Syai"}


def _cgm_in_use(item: Optional[dict]) -> bool:
    """Je tohle CGM u pacienta „jeho" CGM? Pozitivní fakt, ⛔ ne dohad.

    * ``expected is True`` — serverové spojení / hlášení telefonu / záměr
      ``use`` (a to i když data zrovna nechodí: porucha je 🔴 na JEHO řádku),
    * nebo ``detection == "data"`` — bez detekce, ale s daty z posledních
      30 dní (telefonní Dexcom G7 bez hlášení telefonu).
    ⛔ Selhaná sonda, ``unknown``, ``not_expected`` (``dont_use`` / data
    starší 30 dní) ⇒ nic nevysvětluje.
    """
    if not item:
        return False
    if item.get("state") in (STATE_UNKNOWN, STATE_NOT_EXPECTED):
        return False
    return item.get("expected") is True or item.get("detection") == "data"


def apply_other_cgm(items: list[dict]) -> list[dict]:
    """T1-28: chybějící Libre u pacienta s Dexcomem (a naopak) ⛔ není ❔.

    ⭐ SYAI-1 (27. 10. 2026): platí pro KTERÉKOLI CGM z ``_CGM_KEYS`` — řádek
    CGM, o kterém nic nevíme, je ⚪ ``not_expected``, když se u pacienta
    používá aspoň JEDNO JINÉ CGM (pacient se Syai ⇒ Dexcom i Libre ⚪, a
    naopak). Používá-li jich víc, poznámka je vyjmenuje všechny.

    🗣️ Tester (Dexcom Share) měl na `/patients` řádek Libre ❔ „nevíme" —
    bez spojení, bez hlášení telefonu a bez dat. Jenže VÍME: jeho CGM je
    Dexcom a druhé CGM se u něj nečeká. ⇒ ⚪ ``not_expected`` s poznámkou
    „CGM = Dexcom".

    Mění se ⛔ JEN řádek, který nic neví (``state == unknown`` a
    ``detection == "none"`` = žádná detekce a žádná data). ⛔ Nepřebíjí
    selhanou sondu (``probe_failed``), záměr uživatele (``intent``), spojení
    ani data. Čistá funkce, žádná DB; ⛔ nesahá na alarmovou cestu
    (tohle je inventář na `/patients`, ⛔ ne provoz).
    """
    by_key = {i.get("key"): i for i in items}
    out: list[dict] = []
    for item in items:
        key = item.get("key")
        in_use = (
            [k for k in _CGM_KEYS if k != key and _cgm_in_use(by_key.get(k))]
            if key in _CGM_KEYS else []
        )
        if (
            in_use
            and item.get("state") == STATE_UNKNOWN
            and item.get("detection") == "none"
        ):
            names = " + ".join(_CGM_NAMES[k] for k in in_use)
            item = {
                **item,
                "expected": False,
                "state": STATE_NOT_EXPECTED,
                "detection": "other_cgm",
                "note": f"CGM = {names} ({_CGM_NAMES[key]} se nečeká)",
            }
        out.append(item)
    return out


def block_without_consent(consent: str) -> dict:
    """Blok pro pacienta, u kterého se data ⛔ NESMÍ (nebo nedají) ukázat."""
    return {"consent": consent, "items": None, "not_expected": []}


# ═══════════════════════════════════════════════════════════════════════════
# DB VRSTVA
# ═══════════════════════════════════════════════════════════════════════════

def _nested(db):
    """SAVEPOINT kolem sondy (chyba SQL v Postgresu zneplatní celou transakci)."""
    return db.begin_nested() if hasattr(db, "begin_nested") else nullcontext()


async def _consent_state(db, user_id: int) -> str:
    """``granted`` / ``missing`` / ``unknown`` pro účel ``third_party_integrations``."""
    try:
        from services.consent_service import ConsentService
        async with _nested(db):
            ok = await ConsentService(db).has_consent(user_id, CONSENT_PURPOSE)
        return "granted" if ok else "missing"
    except Exception:  # noqa: BLE001 — fail-closed: nevíme ⇒ nic neukážeme
        return "unknown"


async def _cgm_last(db, user_id: int, sources) -> Optional[datetime]:
    from models.glucose_reading import GlucoseReading
    return _as_utc((await db.execute(
        select(func.max(GlucoseReading.timestamp)).where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.source.in_(sources),
        )
    )).scalar())


async def _cgm_connection_active(db, model, user_id: int) -> bool:
    n = (await db.execute(
        select(func.count(model.id)).where(model.user_id == user_id, model.is_active.is_(True))
    )).scalar() or 0
    return n > 0


async def _hc_anchor(
    db, user_id: int, *, now: Optional[datetime] = None,
) -> tuple[Optional[datetime], Optional[str]]:
    """Kotva Health Connectu = NOVĚJŠÍ z tepu a denních dat.

    GAP01 (V4-H 2026-09-26): dřív existence JAKÉHOKOLI tepu úplně vypnula
    čtení denních řádků ⇒ když tep přestal chodit, ale spánek/kroky dál
    dorážely, dohled ukázal „NECHODÍ". Denní datum = konec toho dne (UTC,
    beze změny), nejvýš ``now`` (⛔ budoucí kotva by schovala výpadek).
    """
    from models.health_connect_daily import HealthConnectDaily, hc_den_ma_hodnotu
    from models.health_connect_hr_reading import HealthConnectHRReading

    moment = _as_utc(now) or datetime.now(timezone.utc)
    hr = _as_utc((await db.execute(
        select(func.max(HealthConnectHRReading.timestamp))
        .where(HealthConnectHRReading.user_id == user_id)
    )).scalar())
    day = (await db.execute(
        select(func.max(HealthConnectDaily.date)).where(
            HealthConnectDaily.user_id == user_id,
            hc_den_ma_hodnotu(),  # N19: samé `null` ⛔ nejsou „poslední data"
        )
    )).scalar()
    if isinstance(day, datetime):
        day = day.date()
    daily: Optional[datetime] = None
    if isinstance(day, _date):
        # Denní řádek = celý ten den; kotva je konec dne (⛔ ne `created_at`).
        end = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1)
        daily = min(end, moment)
    if daily is not None and (hr is None or daily > hr):
        return daily, "date"
    if hr is not None:
        return hr, "data"
    return None, None


def _cgm_expected_from_heartbeat(cgm_source: Optional[str], prefixes: tuple[str, ...]) -> Optional[bool]:
    """Telefon v tepu hlásí ``cgm_source`` (id posledního zdroje, např.
    ``dexcom_g7``). Když patří k tomuhle CGM ⇒ čeká se. Jinak ⛔ netvrdíme nic."""
    if not isinstance(cgm_source, str) or not cgm_source:
        return None
    return True if cgm_source in prefixes else None


async def collect_for_user(
    db,
    user_id: int,
    *,
    now: datetime,
    heartbeat: Optional[dict] = None,
) -> dict:
    """Blok ``sources`` jednoho pacienta. ⚖️ Nejdřív souhlas, pak teprve data.

    Každá sonda zvlášť ve vlastním SAVEPOINTu; selhaná sonda = ❔ ``unknown``
    pro TEN zdroj, ⛔ ne pro celý blok.
    """
    consent = await _consent_state(db, user_id)
    if consent != "granted":
        return block_without_consent(consent)

    from services import wearable_source_registry as _wsr

    intents = await _wsr.user_source_intents(db, user_id)
    hb = heartbeat or {}

    def _intent_override(key: str) -> Optional[bool]:
        intent = intents.get(key)
        if intent is None:
            return None  # nevyjádřil se ⇒ rozhoduje fakt (token) / data
        return _wsr.watch_from_intent(intent)

    items: list[dict] = []
    for key in SOURCE_KEYS:
        try:
            async with _nested(db):
                item = await _probe_source(db, key, user_id, now, hb, _intent_override(key), _wsr)
        except Exception:  # noqa: BLE001
            item = classify_source(key=key, now=now, expected=None, last_data_at=None,
                                   anchor=None, detection="probe_failed")
            item["state"] = STATE_UNKNOWN
        items.append(item)

    # T1-28 (2026-09-29): Libre u Dexcom pacienta (a naopak) ⛔ není ❔.
    items = apply_other_cgm(items)

    return {
        "consent": consent,
        "items": items,
        "not_expected": [i["key"] for i in items if i["state"] == STATE_NOT_EXPECTED],
    }


async def _probe_source(db, key, user_id, now, hb, intent_override, _wsr) -> dict:
    stale_metrics: tuple[str, ...] = ()
    note = None
    metric_state: Optional[str] = None

    if key in ("oura", "garmin"):
        spec = _wsr.spec_for(key)
        connected = await spec.detect_connected(db, user_id)
        detection = "token" if key == "oura" else "device_token"
        if key == "oura":
            last, anchor = await spec.freshness.anchor(db, user_id)
        else:
            from services import garmin_metric_freshness as _gmf
            by_metric = await _gmf.last_by_metric(db, user_ids=[user_id], now=now)
            rows = _gmf.metric_rows(by_metric, now)
            # GAP02 (V4-H 2026-09-26): stav podle PRAHU KAŽDÉ METRIKY
            # (`garmin_metric_freshness.row_state` = nejhorší ze známých),
            # ⛔ ne jednotný 180min práh na nejstarší metriku — SpO₂ má denní
            # kadenci (72 h) a noční měření by jinak zčervenalo zdravé hodinky.
            # ⭐ Ochrana „kroky ⛔ neschovají mrtvý tep" zůstává: row_state bere
            # NEJHORŠÍ metriku a kotva ukazuje právě tu.
            last = _garmin_anchor(rows)
            metric_state = _gmf.row_state(rows)[0]
            anchor = "data" if last is not None else None
            stale_metrics = _gmf.stale_metric_keys(rows)
        expected = connected
    elif key in ("dexcom", "libre", "syai"):
        if key == "dexcom":
            from models.dexcom_connection import DexcomConnection as _Conn
            sources = _CGM_DEXCOM_SOURCES
        elif key == "libre":
            from models.libre_connection import LibreConnection as _Conn
            sources = _CGM_LIBRE_SOURCES
        else:
            # ⭐ SYAI-1: serverové připojení Syai ⛔ neexistuje (zapisuje jen
            # telefon) ⇒ ⛔ dotaz do tabulky, rozhodne tep telefonu / data.
            _Conn = None
            sources = _CGM_SYAI_SOURCES
        server_side = (
            await _cgm_connection_active(db, _Conn, user_id) if _Conn is not None else False
        )
        phone_side = _cgm_expected_from_heartbeat(hb.get("cgm_source"), sources)
        if server_side:
            expected, detection = True, "connection"
        elif phone_side:
            expected, detection = True, "heartbeat"
        else:
            # ⛔ Bez serverového připojení i bez hlášení telefonu NEVÍME
            # (telefonní Dexcom G7 / Libre BLE žádný serverový fakt nemají)
            # ⇒ rozhodnou nedávná data.
            expected, detection = None, "none"
        last = await _cgm_last(db, user_id, sources)
        anchor = "data" if last is not None else None
    else:  # health_connect
        granted = hb.get("hc_permissions_granted")
        if granted is True:
            expected, detection = True, "heartbeat"
        elif granted is False:
            expected, detection = False, "heartbeat"
        else:
            expected, detection = None, "none"
        # Strop kotvy = skutečné „teď" (výchozí v `_hc_anchor`); signatura
        # `(db, user_id)` zůstává, na ni se váže existující test sondy.
        last, anchor = await _hc_anchor(db, user_id)
        note = "data z Health Connectu chodí jen při otevření appky / ručním potažení"

    if intent_override is not None:
        # ⭐ Záměr uživatele (`user_data_sources`) přebíjí fakt: „mám hodinky,
        # ale jsou v servisu" = ⚪ nečeká se; `use` bez tokenu = čeká se.
        expected, detection = intent_override, "intent"

    item = classify_source(
        key=key, now=now, expected=expected, last_data_at=last, anchor=anchor,
        detection=detection, stale_metrics=stale_metrics, note=note,
    )
    if key == "garmin" and metric_state is not None and item["state"] in (STATE_OK, STATE_STALE):
        # GAP02: ok / stale rozhodují per-metrické prahy (viz výš).
        item["state"] = STATE_STALE if metric_state == _GMF_STATE_STALE else STATE_OK
    return item


#: Hodnota `garmin_metric_freshness.STATE_STALE` (⛔ import nahoře by táhl DB
#: vrstvu do čisté části modulu; hodnota je stabilní řetězec).
_GMF_STATE_STALE = "stale"


def _garmin_anchor(rows: list[dict]) -> Optional[datetime]:
    """GAP02: kotva Garminu = metrika, která ROZHODUJE o stavu.

    * Je-li některá metrika za svým prahem (``stale``/``degraded``) ⇒ NEJSTARŠÍ
      z metrik v tom nejhorším stavu (mrtvý tep 3 dny ⇒ „3 dny", ⛔ ne kroky
      před minutou).
    * Jinak (vše v prahu) ⇒ NEJNOVĚJŠÍ známá metrika („kdy naposledy cokoli
      přiteklo") — noční SpO₂ tak neukáže „12 h" u zdravých hodinek.
    """
    severity = {"ok": 0, "degraded": 2, "stale": 3}
    known = [r for r in rows if r.get("last_ingest_at") and r.get("state") in severity]
    if not known:
        return None
    worst = max(severity[r["state"]] for r in known)

    def _ts(r):
        return _as_utc(datetime.fromisoformat(r["last_ingest_at"]))

    if worst == 0:
        return max(_ts(r) for r in known)
    return min(_ts(r) for r in known if severity[r["state"]] == worst)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
