"""F9: DB → ``ExportniModel`` — ⭐ jen SELECT povolených sloupců (allowlist).

* Tabulky se sekvenčním kurzorem (``glucose_readings``, ``insulin_doses``,
  ``meal_events``, ``rescue_events``) ⇒ ``(change_txid, change_seq)`` za
  kurzorem, s vodoznakem z ``repositories/change_feed_keyset`` (zachytí i
  pozdě dorazivší / upravené řádky a soft-delete ⇒ náhrobky).
* Ostatní ⇒ časové okno s PŘEKRYVEM 7 dní (dedup řeší importér přes ``event_uid``).
* Dávky po 5 000 řádcích; strop řádků na tabulku a balíček (``limit_radku``) —
  při překročení velikosti se strop PŮLÍ (``sluzba``) a zbytek jde dalším tikem.
* Filtry jako ``services/deid_dataset``: ⛔ ``source='mock'``, kalibrace,
  ``is_prime``; soft-delete ⇒ náhrobek (⛔ data).

⛔ Nic se nepřepočítává (IOB, ISF, sacharidy). Chybí ⇒ ``None`` + důvod (DK11).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from repositories.change_feed_keyset import (
    _keyset_after,
    _watermark_gate,
    read_change_watermark,
)
from services.donation import model as M
from services.donation.kategorie import KATEGORIE, kod_kategorie_jidla

DAVKA = 5000
LIMIT_RADKU = 120_000
PREKRYV = timedelta(days=7)
MAX_OBDOBI = timedelta(days=365)


def _modely() -> dict[str, Any]:
    from models.bolus_suggestion import BolusSuggestion
    from models.garmin_activity import GarminActivity
    from models.garmin_daily_data import GarminDailyData
    from models.glucose_reading import GlucoseReading
    from models.health_connect_daily import HealthConnectDaily
    from models.health_connect_hr_reading import HealthConnectHRReading
    from models.insulin_dose import InsulinDose
    from models.iob_timeline import IOBTimeline
    from models.meal_event import MealEvent
    from models.missed_bolus_event import MissedBolusEvent
    from models.notification_log import NotificationLog
    from models.oura_daily_readiness import OuraDailyReadiness
    from models.oura_daily_sleep import OuraDailySleep
    from models.oura_heartrate import OuraHeartrate
    from models.rescue_event import RescueEvent
    from models.sensor_session import SensorSession
    from models.health_readings import Hba1cReading, WeightReading

    return {
        "weight_readings": WeightReading, "hba1c_readings": Hba1cReading,
        "glucose_readings": GlucoseReading, "insulin_doses": InsulinDose,
        "meal_events": MealEvent, "rescue_events": RescueEvent,
        "sensor_sessions": SensorSession, "bolus_suggestions": BolusSuggestion,
        "iob_timeline": IOBTimeline, "notification_log": NotificationLog,
        "missed_bolus_events": MissedBolusEvent, "garmin_daily_data": GarminDailyData,
        "garmin_activities": GarminActivity, "oura_daily_sleep": OuraDailySleep,
        "oura_daily_readiness": OuraDailyReadiness, "oura_heartrate": OuraHeartrate,
        "health_connect_daily": HealthConnectDaily,
        "health_connect_hr_readings": HealthConnectHRReading,
    }


#: Sekvenční tabulky: tabulka → kategorie, které ji potřebují.
SEKVENCNI: dict[str, tuple[str, ...]] = {
    "glucose_readings": ("glucose",),
    "insulin_doses": ("insulin",),
    "meal_events": ("carbs", "macros"),
    "rescue_events": ("rescue",),
}

#: Okénkové tabulky: tabulka → (kategorie, sloupec okna).
OKENKOVE: dict[str, tuple[str, str]] = {
    "sensor_sessions": ("sensors", "updated_at"),
    "bolus_suggestions": ("bolus_suggestions", "created_at"),
    "iob_timeline": ("iob", "timestamp"),
    "notification_log": ("alerts", "fired_at"),
    "missed_bolus_events": ("alerts", "timestamp"),
    "garmin_daily_data": ("garmin", "updated_at"),
    "garmin_activities": ("garmin", "updated_at"),
    "oura_daily_sleep": ("oura", "created_at"),
    "oura_daily_readiness": ("oura", "created_at"),
    "oura_heartrate": ("oura", "timestamp"),
    "health_connect_daily": ("health_connect", "updated_at"),
    "health_connect_hr_readings": ("health_connect", "timestamp"),
    "weight_readings": ("body", "updated_at"),
    "hba1c_readings": ("body", "updated_at"),
}


def povolene_sloupce(tabulka: str, kategorie: dict[str, bool]) -> list[str]:
    """Sjednocení sloupců ZAPNUTÝCH kategorií, které tabulku čtou (allowlist)."""
    out: list[str] = []
    for k in KATEGORIE.values():
        if not kategorie.get(k.key):
            continue
        for s in k.sloupce.get(tabulka, ()):
            if s not in out:
                out.append(s)
    # Technické sloupce pro kurzor / filtry (nejsou výstupem).
    if tabulka == "meal_events" and out:
        for s in ("id", "timestamp", "deleted_at", "source", "change_txid", "change_seq"):
            if s not in out:
                out.append(s)
    return out


def _dt(v) -> Optional[datetime]:
    if v is None:
        return None
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _drop(model: M.ExportniModel, duvod: str) -> None:
    model.dropped[duvod] = model.dropped.get(duvod, 0) + 1


# ───────────────────────────────────────── převod řádků na události ──

def radek_sekvencni(tabulka: str, r: dict, model: M.ExportniModel) -> None:
    """Jeden řádek sekvenční tabulky → událost / náhrobek / zahozeno (s důvodem)."""
    smazano = bool(r.get("is_deleted")) or r.get("deleted_at") is not None
    if smazano:
        model.nahrobky.append(M.Nahrobek(tabulka, r["id"], _dt(r.get("deleted_at"))))
        return
    if r.get("source") == "mock":
        _drop(model, "mock")
        return
    t = _dt(r.get("timestamp"))
    if t is None:
        _drop(model, "bez_casu")
        return
    if tabulka == "glucose_readings":
        if r.get("is_calibration"):
            _drop(model, "kalibrace")
            return
        if r.get("value") is None:
            _drop(model, "cgm_bez_hodnoty")
            return
        model.udalosti.append(M.Udalost(M.D_GLUKOZA, tabulka, r["id"], t, {
            "value": r["value"], "quality_flag": r.get("quality_flag"),
            "source": r.get("source")}))
    elif tabulka == "insulin_doses":
        if r.get("is_prime"):
            _drop(model, "prime_pera")
            return
        vytvoreno, upraveno = _dt(r.get("created_at")), _dt(r.get("updated_at"))
        model.udalosti.append(M.Udalost(M.D_INZULIN, tabulka, r["id"], t, {
            "amount": r.get("amount"), "insulin_type": r.get("insulin_type"),
            "insulin_subtype": r.get("insulin_subtype"), "source": r.get("source"),
            "meal_event_id": r.get("meal_event_id"),
            "bolus_suggestion_id": r.get("bolus_suggestion_id"),
            "pizza_label": r.get("pizza_label"),
            "edited": (upraveno > vytvoreno) if (vytvoreno and upraveno) else None}))
    elif tabulka == "meal_events":
        h = {k: r.get(k) for k in ("nutrition_carbs_g", "nutrition_source", "estimated_carbs",
                                   "nutrition_fat_g", "nutrition_protein_g",
                                   "nutrition_fiber_g", "nutrition_kcal", "source")}
        if "category_snapshot" in r:
            h["category_code"] = kod_kategorie_jidla(r.get("category_snapshot"))
        if "meal_name_snapshot" in r:
            h["food_name"] = r.get("meal_name_snapshot")
        model.udalosti.append(M.Udalost(M.D_JIDLO, tabulka, r["id"], t, h))
    elif tabulka == "rescue_events":
        model.udalosti.append(M.Udalost(M.D_ZACHRANA, tabulka, r["id"], t, {
            k: r.get(k) for k in ("carbs_grams", "carbs_source", "carb_type",
                                  "unit_type", "amount")}))


def _jen_povolene(tabulka: str, r: dict) -> dict:
    """⭐ Druhá pojistka allowlistu: i kdyby řádek nesl víc sloupců, dál jdou jen povolené."""
    povolene = {s for k in KATEGORIE.values() for s in k.sloupce.get(tabulka, ())}
    return {k: v for k, v in r.items() if k in povolene}


def radek_okenkovy(tabulka: str, r: dict, model: M.ExportniModel) -> None:
    r = _jen_povolene(tabulka, r)
    if tabulka == "sensor_sessions":
        if r.get("is_deleted"):
            model.nahrobky.append(M.Nahrobek(tabulka, r["id"], _dt(r.get("updated_at"))))
            return
        h = {"sensor_type": r.get("sensor_type"),
             "expected_duration_days": r.get("expected_duration_days")}
        if r.get("started_at"):
            model.udalosti.append(M.Udalost(M.D_SENZOR_START, tabulka, f"{r['id']}:start",
                                            _dt(r["started_at"]), dict(h)))
        if r.get("ended_at"):
            model.udalosti.append(M.Udalost(M.D_SENZOR_STOP, tabulka, f"{r['id']}:stop",
                                            _dt(r["ended_at"]), dict(h)))
    elif tabulka == "bolus_suggestions":
        t = _dt(r.get("created_at"))
        if t is None:
            return _drop(model, "bez_casu")
        model.udalosti.append(M.Udalost(M.D_NAVRH, tabulka, r["id"], t,
                                        {k: v for k, v in r.items() if k not in ("id", "created_at")}))
    elif tabulka == "iob_timeline":
        model.udalosti.append(M.Udalost(M.D_IOB, tabulka, r["id"], _dt(r["timestamp"]), {
            "iob_value": r.get("iob_value"), "calculation_basis": r.get("calculation_basis")}))
    elif tabulka == "notification_log":
        model.udalosti.append(M.Udalost(M.D_UPOZORNENI, tabulka, r["id"], _dt(r["fired_at"]), {
            k: r.get(k) for k in ("type", "cgm_value", "threshold", "outcome")}))
    elif tabulka == "missed_bolus_events":
        model.udalosti.append(M.Udalost(M.D_ZMESKANY_BOLUS, tabulka, r["id"], _dt(r["timestamp"]), {
            k: r.get(k) for k in ("meal_event_id", "cgm_rise_mmol", "severity", "confirmed")}))
    elif tabulka == "garmin_activities":
        model.udalosti.append(M.Udalost(
            M.D_AKTIVITA, tabulka, r["id"], _dt(r["started_at"]),
            {k: r.get(k) for k in ("duration_s", "sport", "sub_sport", "distance_m")},
            t_konec_utc=_dt(r.get("ended_at"))))
    elif tabulka == "oura_heartrate":
        model.udalosti.append(M.Udalost(M.D_TEP_OURA, tabulka, r["id"], _dt(r["timestamp"]),
                                        {"bpm": r.get("bpm")}))
    elif tabulka in ("weight_readings", "hba1c_readings"):
        # ⭐ F9-M: váha na CELÉ kg (past M5), HbA1c tak, jak je uložené (%).
        if r.get("is_deleted"):
            model.nahrobky.append(M.Nahrobek(tabulka, r["id"], _dt(r.get("measured_at"))))
            return
        t = _dt(r.get("measured_at"))
        if t is None or r.get("value") is None:
            return _drop(model, "bez_casu" if t is None else "bez_hodnoty")
        if tabulka == "weight_readings":
            model.udalosti.append(M.Udalost(M.D_VAHA, tabulka, r["id"], t,
                                            {"kg": int(round(float(r["value"])))}))
        else:
            model.udalosti.append(M.Udalost(M.D_HBA1C, tabulka, r["id"], t,
                                            {"percent": r["value"]}))
    elif tabulka == "health_connect_hr_readings":
        model.udalosti.append(M.Udalost(M.D_TEP_HC, tabulka, r["id"], _dt(r["timestamp"]),
                                        {"heart_rate": r.get("heart_rate")}))
    elif tabulka in ("garmin_daily_data", "oura_daily_sleep", "oura_daily_readiness",
                     "health_connect_daily"):
        zdroj = {"garmin_daily_data": "garmin", "oura_daily_sleep": "oura_sleep",
                 "oura_daily_readiness": "oura_readiness",
                 "health_connect_daily": "health_connect"}[tabulka]
        vynech = {"id", "date", "updated_at", "created_at", "bedtime_start", "bedtime_end"}
        casy = {}
        if tabulka == "oura_daily_sleep":
            casy = {"bedtime_start": _dt(r.get("bedtime_start")),
                    "bedtime_end": _dt(r.get("bedtime_end"))}
        model.denni.append(M.DenniZaznam(zdroj, tabulka, r["id"], r["date"],
                                         {k: v for k, v in r.items() if k not in vynech}, casy))


# ───────────────────────────────────────────────────────── čtení z DB ──

async def _sekvencni(db, tabulka, user_id, sloupce, kurzor, model, watermark, limit,
                     jen_od: Optional[datetime] = None) -> dict:
    cls = _modely()[tabulka]
    k = kurzor.get(tabulka) or {}
    txid, seq = k.get("txid"), int(k.get("seq") or 0)
    nacteno = 0
    while nacteno < limit:
        q = select(*[getattr(cls, s) for s in sloupce]).where(cls.user_id == user_id)
        if jen_od is not None:  # náhled: jen ukázka z posledních hodin
            q = q.where(cls.timestamp >= jen_od)
        ks = _keyset_after(cls, txid, seq)
        if ks is not None:
            q = q.where(ks)
        gate = _watermark_gate(cls, watermark)
        if gate is not None:
            q = q.where(gate)
        q = q.order_by(cls.change_txid.asc(), cls.change_seq.asc()).limit(min(DAVKA, limit - nacteno))
        rows = [dict(r._mapping) for r in (await db.execute(q)).all()]
        if not rows:
            break
        for r in rows:
            radek_sekvencni(tabulka, r, model)
        txid, seq = rows[-1]["change_txid"], rows[-1]["change_seq"]
        nacteno += len(rows)
        if len(rows) < DAVKA:
            break
    return {"txid": txid, "seq": seq}


async def _okenkovy(db, tabulka, user_id, sloupce, kurzor, model, ted, limit) -> dict:
    cls = _modely()[tabulka]
    _kat, okno = OKENKOVE[tabulka]
    col = getattr(cls, okno)
    k = kurzor.get(tabulka) or {}
    od = _dt(k.get("do"))
    if od is None:
        nejstarsi = (await db.execute(
            select(func.min(col)).where(cls.user_id == user_id))).scalar()
        if nejstarsi is None:
            return {"do": None}
        od = _dt(nejstarsi)
    else:
        od = od - PREKRYV
    do = min(ted, od + MAX_OBDOBI)
    vyber = list(dict.fromkeys([*sloupce, "id", okno]))
    nacteno, posledni = 0, None
    posledni_id = 0
    while nacteno < limit:
        q = (select(*[getattr(cls, s) for s in vyber])
             .where(cls.user_id == user_id, col >= od, col < do))
        if posledni is not None:
            q = q.where((col > posledni) | ((col == posledni) & (cls.id > posledni_id)))
        q = q.order_by(col.asc(), cls.id.asc()).limit(min(DAVKA, limit - nacteno))
        rows = [dict(r._mapping) for r in (await db.execute(q)).all()]
        if not rows:
            break
        for r in rows:
            radek_okenkovy(tabulka, r, model)
        posledni, posledni_id = rows[-1][okno], rows[-1]["id"]
        nacteno += len(rows)
        if len(rows) < DAVKA:
            posledni = None
            break
    hranice = do if posledni is None else _dt(posledni)
    return {"do": hranice.isoformat() if hranice else None}


async def _profil(db, user_id, model) -> None:
    from models.iob_parametry import UserIobSetting
    from models.user_profile import UserProfile
    from services.profile_history import parametry_v_case

    intervaly = await parametry_v_case(db, user_id)
    iob = [dict(r._mapping) for r in (await db.execute(
        select(UserIobSetting.insulin_subtype, UserIobSetting.dia_min, UserIobSetting.peak_min,
               UserIobSetting.source, UserIobSetting.created_at, UserIobSetting.revoked_at)
        .where(UserIobSetting.user_id == user_id)
        .order_by(UserIobSetting.created_at.asc(), UserIobSetting.id.asc()))).all()]
    if not intervaly:
        prof = (await db.execute(select(*[getattr(UserProfile, s) for s in
                                          KATEGORIE["profile"].sloupce["user_profiles"]])
                                 .where(UserProfile.user_id == user_id))).first()
        if prof is None:
            model.meta_chybi["profile"] = "profil_nevyplnen"
            return
        model.meta_chybi["profile_history"] = "historie_nezaznamenana"
        from services.profile_history import IntervalParametru

        intervaly = [IntervalParametru(start=None, hodnoty=dict(prof._mapping),
                                       reason="historie_nezaznamenana")]
    model.profily = intervaly_profilu(intervaly, iob)


def _iob_v_case(iob: list[dict], t: Optional[datetime]) -> list[dict]:
    aktivni: dict[str, dict] = {}
    for r in iob:
        vytv, odv = _dt(r.get("created_at")), _dt(r.get("revoked_at"))
        # t=None (nevíme od kdy) ⇒ nejstarší známé nastavení (řádky 'migrace' platí zpětně, A6).
        if t is None:
            if r["insulin_subtype"] not in aktivni:
                aktivni[r["insulin_subtype"]] = r
            continue
        if vytv is not None and vytv <= t and (odv is None or odv > t):
            aktivni[r["insulin_subtype"]] = r
    return [{"subtype": r["insulin_subtype"], "dia_min": r["dia_min"],
             "peak_min": r["peak_min"], "source": r.get("source")}
            for _k, r in sorted(aktivni.items())]


def intervaly_profilu(intervaly: list, iob: list[dict]) -> list[M.IntervalProfilu]:
    """Body změny = starty intervalů profilu ∪ změny DIA/peak. ⛔ Nic se nepočítá."""
    body: list[tuple[Optional[datetime], Any]] = []
    for i in intervaly:
        body.append((i.start, i))
    for r in iob:
        for t in (_dt(r.get("created_at")), _dt(r.get("revoked_at"))):
            if t is not None and r.get("source") != "migrace":
                body.append((t, None))
    body.sort(key=lambda x: (x[0] is not None, x[0] or datetime.min.replace(tzinfo=timezone.utc)))
    out: list[M.IntervalProfilu] = []
    aktualni = None
    videno: set = set()
    for t, interval in body:
        if interval is not None:
            aktualni = interval
        if aktualni is None:
            continue
        klic = t.isoformat() if t else "pred_zaznamem"
        if klic in videno:
            out[-1].hodnoty = {k: v for k, v in aktualni.hodnoty.items()
                               if k not in ("timezone", "data_source_preferences")}
            continue
        videno.add(klic)
        chybi = {p: "nezname_v_tomto_intervalu" for p in getattr(aktualni, "nezname", ())
                 if p not in ("timezone", "data_source_preferences")}
        out.append(M.IntervalProfilu(
            klic=klic, start_utc=t,
            hodnoty={k: v for k, v in aktualni.hodnoty.items()
                     if k not in ("timezone", "data_source_preferences")},
            iob_settings=_iob_v_case(iob, t),
            known_valid_since=aktualni.known_valid_since if t is None else None,
            reason=aktualni.reason if t is None else None,
            chybi=chybi,
        ))
    return out


async def _zony(db, user_id, model) -> None:
    from models.user_profile import UserProfile
    from models.user_profile_history import ENTITY_PROFILE, UserProfileHistory

    rows = (await db.execute(
        select(UserProfileHistory.new_value, UserProfileHistory.change_kind,
               UserProfileHistory.changed_at)
        .where(UserProfileHistory.user_id == user_id,
               UserProfileHistory.entity == ENTITY_PROFILE,
               UserProfileHistory.field == "timezone")
        .order_by(UserProfileHistory.changed_at.asc(), UserProfileHistory.id.asc()))).all()
    zony: list = []
    for new_value, kind, changed_at in rows:
        if not zony:
            # První známá hodnota platí i zpětně (DK11: meta.tz_history_known_since).
            zony.append((None, new_value))
            model.tz_history_known_since = _dt(changed_at)
        else:
            zony.append((_dt(changed_at), new_value))
    if not zony:
        tz = (await db.execute(select(UserProfile.timezone)
                               .where(UserProfile.user_id == user_id))).scalar()
        zony = [(None, tz)]
        model.meta_chybi["tz_history"] = "historie_zony_nezaznamenana"
    model.zony = zony


async def _meta(db, user_id, model) -> None:
    from models.consent_version import ConsentVersion
    from models.device_monitor_heartbeat import DeviceMonitorHeartbeat
    from models.user_consent import UserConsent

    model.mobile_version = (await db.execute(
        select(DeviceMonitorHeartbeat.app_version)
        .where(DeviceMonitorHeartbeat.user_id == user_id)
        .order_by(DeviceMonitorHeartbeat.received_at.desc()).limit(1))).scalar()
    uc = (await db.execute(select(UserConsent.consent_version, UserConsent.locale)
                           .where(UserConsent.user_id == user_id,
                                  UserConsent.purpose == "data_donation"))).first()
    if uc is not None:
        model.consent_version = uc[0]
        model.consent_text_sha256 = (await db.execute(
            select(ConsentVersion.text_hash).where(
                ConsentVersion.purpose == "data_donation",
                ConsentVersion.version == uc[0],
                ConsentVersion.locale == (uc[1] or "cs")).limit(1))).scalar()


async def _subjekt(db, user_id, model, pasma: Optional[dict], cyklus_bez_souhlasu: bool) -> None:
    """⭐ F9-M: ``subject.json`` — jen sloupce z ``SUBJEKT_SLOUPCE`` + body/cycle."""
    from models.glucose_reading import GlucoseReading
    from models.insulin_dose import InsulinDose
    from models.sensor_session import SensorSession
    from models.user_profile import UserProfile
    from services.donation.subjekt import pasma_z_db, postav_subjekt

    if pasma is None:
        pasma = await pasma_z_db(db, user_id)
    prof = (await db.execute(select(UserProfile.sex, UserProfile.height_cm,
                                    UserProfile.pregnancy_status)
                             .where(UserProfile.user_id == user_id))).first()
    ins = (await db.execute(select(InsulinDose.insulin_type, InsulinDose.insulin_subtype)
                            .where(InsulinDose.user_id == user_id,
                                   InsulinDose.is_deleted.is_(False),
                                   InsulinDose.is_prime.is_(False)).distinct())).all()
    senzory = (await db.execute(select(SensorSession.sensor_type).where(
        SensorSession.user_id == user_id, SensorSession.sensor_type.is_not(None)).distinct())
               ).scalars().all()
    zdroje = (await db.execute(select(GlucoseReading.source).where(
        GlucoseReading.user_id == user_id, GlucoseReading.source.is_not(None),
        GlucoseReading.source != "mock").distinct())).scalars().all()
    kat = dict(model.kategorie)
    model.subjekt = postav_subjekt(
        pasma=pasma, sex=prof[0] if prof else None,
        insulins=sorted(({"type": t, "subtype": st} for t, st in ins if t or st),
                        key=lambda x: (str(x["type"]), str(x["subtype"]))),
        sensor_types=sorted({str(x) for x in senzory}),
        cgm_sources=sorted({str(x) for x in zdroje}),
        kategorie=kat, height_cm=prof[1] if prof else None,
        pregnancy_status=prof[2] if prof else None, profil_existuje=prof is not None,
        cyklus_bez_souhlasu=cyklus_bez_souhlasu)


async def nacti_model(db: AsyncSession, user_id: int, kategorie: dict[str, bool],
                      kurzor: dict, *, ted: Optional[datetime] = None,
                      limit_radku: int = LIMIT_RADKU,
                      jen_od: Optional[datetime] = None,
                      pasma: Optional[dict] = None,
                      cyklus_bez_souhlasu: bool = False) -> tuple[M.ExportniModel, dict]:
    """→ (model, nový kurzor). ⛔ Kurzor se uloží až po úspěšném zápisu balíčku."""
    ted = ted or datetime.now(timezone.utc)
    model = M.ExportniModel(kategorie=dict(kategorie))
    novy = dict(kurzor or {})
    watermark = await read_change_watermark(db)
    for tabulka, kk in SEKVENCNI.items():
        if not any(kategorie.get(k) for k in kk):
            continue
        sl = povolene_sloupce(tabulka, kategorie)
        novy[tabulka] = await _sekvencni(db, tabulka, user_id, sl, kurzor or {}, model,
                                         watermark, limit_radku, jen_od)
    for tabulka, (kat, _okno) in OKENKOVE.items():
        if not kategorie.get(kat):
            continue
        sl = povolene_sloupce(tabulka, kategorie)
        novy[tabulka] = await _okenkovy(db, tabulka, user_id, sl, kurzor or {}, model,
                                        ted, limit_radku)
    if kategorie.get("profile"):
        await _profil(db, user_id, model)
        await _subjekt(db, user_id, model, pasma, cyklus_bez_souhlasu)
    await _zony(db, user_id, model)
    await _meta(db, user_id, model)
    casy = [u.t_utc for u in model.udalosti]
    model.period_from_utc = min(casy) if casy else None
    model.period_to_utc = max(casy) if casy else None
    return model, novy
