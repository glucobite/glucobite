"""F9: pseudonymní model → Nightscout-kompatibilní JSON (spec §5.4). ČISTÁ funkce.

⭐ Rozšíření vždy s prefixem ``gb_``. Chybějící ⇒ pole VYNECHAT + ``gb_missing``
(⛔ nikdy 0). Exportuje se ULOŽENÁ hodnota (⛔ přepočet, ⛔ jiné zaokrouhlení).
Jediný odvozený údaj: ``sgv`` v mg/dL (konvence NS) — přesná hodnota je ``gb_mmol``.
"""
from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any, Optional

from services.donation.model import (
    D_AKTIVITA,
    D_GLUKOZA,
    D_HBA1C,
    D_INZULIN,
    D_IOB,
    D_JIDLO,
    D_NAVRH,
    D_SENZOR_START,
    D_SENZOR_STOP,
    D_TEP_HC,
    D_TEP_OURA,
    D_UPOZORNENI,
    D_VAHA,
    D_ZACHRANA,
    D_ZMESKANY_BOLUS,
)
from services.donation.pseudonym import PseudoModel, PUdalost

# ⭐ Jedna konstanta převodu (majitel 27. 10. 2026, 18,0) — zdroj pravdy glucose_stats.
from services.glucose_stats import MGDL_PER_MMOL as MMOL_NA_MGDL  # noqa: E402
APP = "glucobite"

#: Kategorie → soubor (soubor vznikne, když je zapnutá aspoň jedna kategorie).
SOUBORY_KATEGORII: dict[str, tuple[str, ...]] = {
    "entries.json": ("glucose",),
    "treatments.json": ("insulin", "carbs", "macros", "rescue", "sensors", "bolus_suggestions"),
    "profile.json": ("profile",),
    "devicestatus.json": ("iob",),
    "gb_alerts.json": ("alerts",),
    "garmin.json": ("garmin",),
    "oura.json": ("oura",),
    "health_connect.json": ("health_connect",),
    # ⭐ F9-M: subject.json je jádro (s profilem); body.json volitelné.
    "subject.json": ("profile",),
    "body.json": ("body",),
}

_ENTRY = {"manual", "nfc_pen", "accepted_suggestion"}
_SLUG = re.compile(r"[^a-z0-9_]+")


def _cislo(v: Any) -> Any:
    """Decimal → float (bezeztrátově pro uložené hodnoty). ⛔ Zaokrouhlení."""
    if isinstance(v, Decimal):
        return float(v)
    return v


def _trida(zdroj: Any) -> str:
    if not isinstance(zdroj, str) or not zdroj.strip():
        return APP
    slug = _SLUG.sub("_", zdroj.strip().lower()).strip("_")[:32]
    return f"{APP}:{slug}" if slug else APP


def _zaklad(u: PUdalost, *, pole_casu: str = "dateString") -> dict:
    return {
        "identifier": u.uid,
        "date": u.cas.ms,
        pole_casu: u.cas.iso,
        "utcOffset": u.cas.offset,
        "app": APP,
    }


def _missing(doc: dict, chybi: dict) -> dict:
    if chybi:
        doc["gb_missing"] = dict(sorted(chybi.items()))
    return doc


def _nastav(doc: dict, chybi: dict, klic: str, hodnota: Any, duvod: str) -> None:
    """Hodnota ⇒ pole; ``None`` ⇒ ⛔ vynechat + důvod (DK11)."""
    hodnota = _cislo(hodnota)
    if hodnota is None:
        chybi.setdefault(klic, duvod)
    else:
        doc[klic] = hodnota


def _entry(u: PUdalost) -> dict:
    d = _zaklad(u)
    d["type"] = "sgv"
    d["device"] = _trida(u.hodnoty.get("source"))
    chybi = dict(u.chybi)
    mmol = _cislo(u.hodnoty.get("value"))
    d["gb_mmol"] = mmol
    d["sgv"] = int(math.floor(mmol * MMOL_NA_MGDL + 0.5))
    d["gb_quality_flag"] = u.hodnoty.get("quality_flag")
    chybi.setdefault("direction", "neukladano")
    return _missing(d, chybi)


def _insulin(u: PUdalost) -> dict:
    d = _zaklad(u, pole_casu="created_at")
    h = u.hodnoty
    chybi = dict(u.chybi)
    typ = h.get("insulin_type")
    if typ == "long":
        d["eventType"] = "Long-acting Insulin"
    elif h.get("linked_meal_uid"):
        d["eventType"] = "Meal Bolus"
    else:
        d["eventType"] = "Correction Bolus"
    d["device"] = _trida(h.get("source"))
    d["gb_kind"] = "insulin"
    _nastav(d, chybi, "insulin", h.get("amount"), "davka_neuvedena")
    if typ is not None:
        d["gb_insulin_class"] = str(typ)[:50]
    d["gb_subtype"] = h.get("insulin_subtype")
    zdroj = h.get("source")
    d["gb_entry"] = zdroj if zdroj in _ENTRY else "other"
    for k in ("linked_meal_uid", "linked_suggestion_uid"):
        if h.get(k):
            d[f"gb_{k}"] = h[k]
    d["gb_pizza_label"] = h.get("pizza_label")
    if h.get("edited") is not None:
        d["gb_edited"] = bool(h["edited"])
    return _missing(d, chybi)


def _jidlo(u: PUdalost, kategorie: dict) -> dict:
    d = _zaklad(u, pole_casu="created_at")
    h = u.hodnoty
    chybi = dict(u.chybi)
    d["eventType"] = "Carb Correction"
    d["device"] = _trida(h.get("source"))
    d["gb_kind"] = "meal"
    if kategorie.get("carbs"):
        _nastav(d, chybi, "carbs", h.get("nutrition_carbs_g"), "sacharidy_neuvedeny")
        d["gb_carbs_source"] = h.get("nutrition_source")
        if h.get("estimated_carbs") is not None:
            d["gb_estimated_carbs"] = _cislo(h["estimated_carbs"])
        d["gb_category"] = h.get("category_code", "other")
        # ⭐ Varianta C (majitel 23. 10. 2026): název jídla jde vždy (⛔ poznámky ne).
        if h.get("food_name"):
            d["gb_food_name"] = str(h["food_name"])[:255]
        elif "food_name" in h:
            chybi.setdefault("gb_food_name", "nazev_neuveden")
    if kategorie.get("macros"):
        _nastav(d, chybi, "fat", h.get("nutrition_fat_g"), "neuvedeno")
        _nastav(d, chybi, "protein", h.get("nutrition_protein_g"), "neuvedeno")
        _nastav(d, chybi, "gb_fiber", h.get("nutrition_fiber_g"), "neuvedeno")
        _nastav(d, chybi, "gb_kcal", h.get("nutrition_kcal"), "neuvedeno")
    return _missing(d, chybi)


def _zachrana(u: PUdalost) -> dict:
    d = _zaklad(u, pole_casu="created_at")
    h = u.hodnoty
    chybi = dict(u.chybi)
    d["eventType"] = "Carb Correction"
    d["device"] = APP
    d["gb_kind"] = "rescue"
    _nastav(d, chybi, "carbs", h.get("carbs_grams"), "gramy_neuvedeny")
    d["gb_carb_type"] = h.get("carb_type")
    d["gb_carbs_source"] = h.get("carbs_source")
    d["gb_unit_type"] = h.get("unit_type")
    d["gb_amount"] = _cislo(h.get("amount"))
    return _missing(d, chybi)


def _senzor(u: PUdalost) -> dict:
    d = _zaklad(u, pole_casu="created_at")
    d["eventType"] = "Sensor Start" if u.druh == D_SENZOR_START else "Sensor Stop"
    d["device"] = APP
    d["gb_kind"] = "sensor"
    d["gb_sensor_type"] = u.hodnoty.get("sensor_type")
    d["gb_expected_duration_days"] = u.hodnoty.get("expected_duration_days")
    return _missing(d, dict(u.chybi))


BOLUSCALC = ("suggested_dose", "actual_dose", "observed_dose", "override_amount",
             "correction_dose", "iob_adjustment", "trend_adjustment", "current_cgm",
             "current_iob", "current_trend", "isf_used", "target_used", "confidence",
             "guardrails_triggered", "druh", "delayed_absorption")


def vysledek_navrhu(h: dict) -> str:
    """Jen z uložených polí. ❔ Nejasné = ``unknown`` (⛔ ``declined`` se nehádá)."""
    navrh, skutecne, prepis = h.get("suggested_dose"), h.get("actual_dose"), h.get("override_amount")
    if prepis is not None:
        return "changed"
    if navrh is None or skutecne is None:
        return "unknown"
    return "accepted" if abs(float(skutecne) - float(navrh)) < 0.05 else "changed"


def _navrh(u: PUdalost) -> dict:
    d = _zaklad(u, pole_casu="created_at")
    h = u.hodnoty
    chybi = dict(u.chybi)
    d["eventType"] = "Bolus Wizard"
    d["device"] = APP
    d["gb_kind"] = "suggestion"
    bc = {k: _cislo(h.get(k)) for k in BOLUSCALC}
    bc["units"] = "mmol"
    d["boluscalc"] = bc
    d["gb_outcome"] = vysledek_navrhu(h)
    d["gb_calc_version"] = None
    chybi.setdefault("calc_version", "neukladano")
    return _missing(d, chybi)


def _iob(u: PUdalost) -> dict:
    chybi = dict(u.chybi)
    d = {
        "identifier": u.uid, "device": "glucobite-server", "created_at": u.cas.iso,
        "date": u.cas.ms, "utcOffset": u.cas.offset, "app": APP,
        "iob": {"timestamp": u.cas.iso},
        "gb_basis": u.hodnoty.get("calculation_basis"),
    }
    v = _cislo(u.hodnoty.get("iob_value"))
    if v is None:
        chybi.setdefault("iob", "neulozeno")
    else:
        d["iob"]["iob"] = v
    return _missing(d, chybi)


def _upozorneni(u: PUdalost) -> dict:
    h = u.hodnoty
    d = {"identifier": u.uid, "date": u.cas.ms, "dateString": u.cas.iso,
         "utcOffset": u.cas.offset}
    if u.druh == D_UPOZORNENI:
        d.update(type=str(h.get("type") or "unknown")[:40], outcome=h.get("outcome"),
                 gb_source="notification_log", gb_cgm_value=_cislo(h.get("cgm_value")),
                 gb_threshold=_cislo(h.get("threshold")))
    else:
        d.update(type="missed_bolus", outcome=None, gb_source="missed_bolus_events",
                 gb_severity=h.get("severity"), gb_cgm_rise_mmol=_cislo(h.get("cgm_rise_mmol")),
                 gb_confirmed=h.get("confirmed"))
        if h.get("linked_meal_uid"):
            d["gb_linked_meal_uid"] = h["linked_meal_uid"]
    return _missing(d, dict(u.chybi))


def _denni_dok(p) -> dict:
    d = {"identifier": p.uid, "date": p.den}
    d.update({k: _cislo(v) for k, v in p.hodnoty.items()})
    d.update(p.casy)
    return d


def _profil_dok(p) -> dict:
    h = p.hodnoty
    chybi = dict(p.chybi)

    def slot(v):
        return [{"time": "00:00", "timeAsSeconds": 0, "value": _cislo(v)}] if v is not None else []

    if h.get("icr") is None:
        chybi.setdefault("carbratio", "icr_neni_nastaveno")
    if h.get("isf_manual") is None:
        chybi.setdefault("sens", "isf_neni_rucne_nastaveno")
    for k in ("target_low", "target_high"):
        if h.get(k) is None:
            chybi.setdefault(k, "neuvedeno")
    chybi.setdefault("basal", "pero_bez_bazalni_rychlosti")
    chybi.setdefault("timezone", "vynechano_pseudonymizace")
    rapid = [s for s in p.iob_settings if s.get("subtype") not in (None, "long")]
    dia = None
    if rapid:
        dia_vals = {s["dia_min"] for s in rapid if s.get("dia_min") is not None}
        if len(dia_vals) == 1:
            dia = round(next(iter(dia_vals)) / 60.0, 4)
    if dia is None:
        chybi.setdefault("dia", "viz_gb_iob_settings" if rapid else "neuvedeno")
    d = {
        "identifier": p.uid,
        "defaultProfile": "gb",
        "startDate": p.start.iso if p.start else None,
        "mills": p.start.ms if p.start else None,
        "units": "mmol",
        "app": APP,
        "store": {"gb": {
            "dia": dia,
            "carbratio": slot(h.get("icr")),
            "sens": slot(h.get("isf_manual")),
            "target_low": slot(h.get("target_low")),
            "target_high": slot(h.get("target_high")),
            "basal": [],
            "timezone": None,
            "units": "mmol",
        }},
        "gb_correction_target": _cislo(h.get("target_postmeal")),
        "gb_post_meal_threshold": _cislo(h.get("post_meal_threshold")),
        "gb_carbs_max_g": _cislo(h.get("carbs_max_g")),
        "gb_eating_window_start": _cislo(h.get("eating_window_start")),
        "gb_eating_window_end": _cislo(h.get("eating_window_end")),
        "gb_iob_settings": p.iob_settings,
        "gb_valid_from_unknown_reason": p.reason if p.start is None else None,
        "gb_known_valid_since": p.known_valid_since,
    }
    if p.start:
        d["utcOffset"] = p.start.offset
    if h.get("target_postmeal") is None:
        chybi.setdefault("gb_correction_target", "stred_ciloveho_rozmezi")
    return _missing(d, chybi)


def soubory_kategorii(kategorie: dict[str, bool]) -> list[str]:
    return [s for s, kk in SOUBORY_KATEGORII.items() if any(kategorie.get(k) for k in kk)]


def na_nightscout(pm: PseudoModel) -> dict[str, Any]:
    """→ ``{název_souboru: JSON objekt}`` jen pro zapnuté kategorie + ``deleted.json``."""
    kat = pm.kategorie
    out: dict[str, Any] = {}
    zap = set(soubory_kategorii(kat))
    if "entries.json" in zap:
        out["entries.json"] = [_entry(u) for u in pm.udalosti if u.druh == D_GLUKOZA]
    if "treatments.json" in zap:
        tr = []
        for u in pm.udalosti:
            if u.druh == D_INZULIN and kat.get("insulin"):
                tr.append(_insulin(u))
            elif u.druh == D_JIDLO and (kat.get("carbs") or kat.get("macros")):
                tr.append(_jidlo(u, kat))
            elif u.druh == D_ZACHRANA and kat.get("rescue"):
                tr.append(_zachrana(u))
            elif u.druh in (D_SENZOR_START, D_SENZOR_STOP) and kat.get("sensors"):
                tr.append(_senzor(u))
            elif u.druh == D_NAVRH and kat.get("bolus_suggestions"):
                tr.append(_navrh(u))
        out["treatments.json"] = tr
    if "profile.json" in zap:
        out["profile.json"] = [_profil_dok(p) for p in pm.profily]
    if "devicestatus.json" in zap:
        out["devicestatus.json"] = [_iob(u) for u in pm.udalosti if u.druh == D_IOB]
    if "gb_alerts.json" in zap:
        out["gb_alerts.json"] = [_upozorneni(u) for u in pm.udalosti
                                 if u.druh in (D_UPOZORNENI, D_ZMESKANY_BOLUS)]
    if "garmin.json" in zap:
        out["garmin.json"] = {
            "daily": [_denni_dok(p) for p in pm.denni if p.zdroj == "garmin"],
            "activities": [
                {"identifier": u.uid, "date": u.cas.ms, "dateString": u.cas.iso,
                 "utcOffset": u.cas.offset, "end_date": u.konec_ms,
                 **{k: _cislo(u.hodnoty.get(k)) for k in
                    ("duration_s", "sport", "sub_sport", "distance_m")}}
                for u in pm.udalosti if u.druh == D_AKTIVITA],
        }
    if "oura.json" in zap:
        denni = []
        for p in pm.denni:
            if p.zdroj in ("oura_sleep", "oura_readiness"):
                dok = _denni_dok(p)
                dok["gb_kind"] = "sleep" if p.zdroj == "oura_sleep" else "readiness"
                denni.append(dok)
        out["oura.json"] = {
            "daily": denni,
            "heartrate": [{"identifier": u.uid, "date": u.cas.ms, "utcOffset": u.cas.offset,
                           "bpm": u.hodnoty.get("bpm")}
                          for u in pm.udalosti if u.druh == D_TEP_OURA],
        }
    if "health_connect.json" in zap:
        out["health_connect.json"] = {
            "daily": [_denni_dok(p) for p in pm.denni if p.zdroj == "health_connect"],
            "heartrate": [{"identifier": u.uid, "date": u.cas.ms, "utcOffset": u.cas.offset,
                           "bpm": u.hodnoty.get("heart_rate")}
                          for u in pm.udalosti if u.druh == D_TEP_HC],
        }
    if "subject.json" in zap and pm.subjekt is not None:
        out["subject.json"] = pm.subjekt
    if "body.json" in zap:
        out["body.json"] = {
            "weight": [{"identifier": u.uid, "date": u.cas.ms, "dateString": u.cas.iso,
                        "utcOffset": u.cas.offset, "kg": u.hodnoty.get("kg")}
                       for u in pm.udalosti if u.druh == D_VAHA],
            "hba1c": [{"identifier": u.uid, "date": u.cas.ms, "dateString": u.cas.iso,
                       "utcOffset": u.cas.offset, "percent": _cislo(u.hodnoty.get("percent"))}
                      for u in pm.udalosti if u.druh == D_HBA1C],
        }
    out["deleted.json"] = [{"identifier": n.uid, "gb_table": n.tabulka, "deleted_date": n.ms}
                           for n in pm.nahrobky]
    return out


def pocet_zaznamu(obj: Any) -> Optional[int]:
    if isinstance(obj, list):
        return len(obj)
    if isinstance(obj, dict) and all(isinstance(v, list) for v in obj.values()):
        return sum(len(v) for v in obj.values())
    return None
