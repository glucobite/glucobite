"""F9: ⭐ ALLOWLIST kategorií darování (spec §5.3) — ne blocklist.

Čtení (``cteni.py``) vybírá z DB **jen** sloupce vyjmenované tady ⇒ volný text
(poznámky, názvy jídel), sériová čísla, ``device_id``, ``raw_json`` … se do
paměti exportéru vůbec nenačtou.

⭐ ``ROZHODNUTO``: každá tabulka z ``OWNED_TABLES`` je buď v kategorii, nebo
v ``NIKDY_NEEXPORTOVAT`` s důvodem — nová tabulka bez rozhodnutí shodí
``tests/test_f9_allowlist_uplnost_2026_10_23.py``.

Výchozí stav (majitel 23. 10., Q1): jádro (CGM, dávky, sacharidy, záchrana,
parametry, senzory) ZAPNUTO v rámci souhlasu; ostatní VYPNUTO (⛔ předzaškrtnuté
volitelné souhlasy). Riziko: low 🟢 / medium 🟡 / high 🔴.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kategorie:
    key: str
    vychozi: bool
    riziko: str  # low | medium | high
    vystup: str  # soubor v balíčku
    #: tabulka → povolené sloupce (⭐ jen tyto se čtou)
    sloupce: dict[str, tuple[str, ...]] = field(default_factory=dict)
    popis: str = ""


KATEGORIE: dict[str, Kategorie] = {k.key: k for k in (
    Kategorie("glucose", True, "medium", "entries.json", {
        "glucose_readings": ("id", "value", "timestamp", "source", "quality_flag",
                             "is_calibration", "is_deleted", "change_txid", "change_seq"),
    }, "CGM glykémie (mmol/L)"),
    Kategorie("insulin", True, "low", "treatments.json", {
        "insulin_doses": ("id", "amount", "insulin_type", "insulin_subtype", "source",
                          "timestamp", "meal_event_id", "bolus_suggestion_id", "pizza_label",
                          "is_prime", "is_deleted", "created_at", "updated_at",
                          "change_txid", "change_seq"),
    }, "dávky inzulinu"),
    Kategorie("carbs", True, "medium", "treatments.json", {
        # ⭐ Majitel 23. 10. 2026 (varianta C): názvy jídel jdou VŽDY (jádro);
        # ⛔ dál ne poznámky (`note`), fotky ani vlastní názvy kategorií.
        "meal_events": ("id", "timestamp", "nutrition_carbs_g", "nutrition_source",
                        "estimated_carbs", "category_snapshot", "meal_name_snapshot",
                        "source", "deleted_at", "change_txid", "change_seq"),
    }, "sacharidy a názvy jídel (bez poznámek a fotek)"),
    Kategorie("macros", False, "low", "treatments.json", {
        "meal_events": ("nutrition_fat_g", "nutrition_protein_g", "nutrition_fiber_g",
                        "nutrition_kcal"),
    }, "tuky, bílkoviny, vláknina, kcal"),
    Kategorie("rescue", True, "low", "treatments.json", {
        "rescue_events": ("id", "timestamp", "carbs_grams", "carbs_source", "carb_type",
                          "unit_type", "amount", "is_deleted", "change_txid", "change_seq"),
    }, "záchranné sacharidy při hypo"),
    Kategorie("profile", True, "low", "profile.json", {
        "user_profile_history": ("user_id", "entity", "field", "new_value", "change_kind",
                                 "changed_at", "valid_from", "known_valid_since", "reason"),
        "user_profiles": ("icr", "isf_manual", "target_low", "target_high",
                          "target_postmeal", "post_meal_threshold", "carbs_max_g",
                          "eating_window_start", "eating_window_end", "timezone"),
        "user_iob_settings": ("insulin_subtype", "dia_min", "peak_min", "source",
                              "created_at", "revoked_at"),
    }, "nastavení (ICR, ruční ISF, cíle, DIA/peak) v čase"),
    Kategorie("sensors", True, "low", "treatments.json", {
        "sensor_sessions": ("id", "started_at", "ended_at", "sensor_type",
                            "expected_duration_days", "is_deleted", "updated_at"),
    }, "výměny senzoru (bez sériových čísel)"),
    Kategorie("bolus_suggestions", False, "low", "treatments.json", {
        "bolus_suggestions": ("id", "created_at", "suggested_dose", "actual_dose",
                              "observed_dose", "override_amount", "correction_dose",
                              "iob_adjustment", "trend_adjustment", "current_cgm",
                              "current_iob", "current_trend", "isf_used", "target_used",
                              "confidence", "guardrails_triggered", "druh",
                              "delayed_absorption"),
    }, "návrhy dávky a co jste s nimi udělali"),
    Kategorie("iob", False, "low", "devicestatus.json", {
        "iob_timeline": ("id", "timestamp", "iob_value", "calculation_basis"),
    }, "uložený aktivní inzulin"),
    Kategorie("alerts", False, "low", "gb_alerts.json", {
        "notification_log": ("id", "type", "fired_at", "cgm_value", "threshold", "outcome"),
        "missed_bolus_events": ("id", "meal_event_id", "timestamp", "cgm_rise_mmol",
                                "severity", "confirmed"),
    }, "upozornění (jen typ a výsledek, bez textů)"),
    Kategorie("garmin", False, "high", "garmin.json", {
        "garmin_daily_data": ("id", "date", "steps", "step_goal", "body_battery_high",
                              "body_battery_low", "avg_stress", "max_stress",
                              "sleep_duration_seconds", "sleep_score", "deep_sleep_seconds",
                              "light_sleep_seconds", "rem_sleep_seconds",
                              "resting_heart_rate", "avg_spo2", "min_spo2",
                              "spo2_measurements", "calories", "avg_respiration_rate",
                              "min_respiration_rate", "floors_climbed", "active_minutes",
                              "distance_meters", "updated_at"),
        "garmin_activities": ("id", "started_at", "ended_at", "duration_s", "sport",
                              "sub_sport", "distance_m", "updated_at"),
    }, "Garmin: denní souhrny a aktivity (bez ID zařízení)"),
    Kategorie("oura", False, "high", "oura.json", {
        "oura_daily_sleep": ("id", "date", "score", "score_legacy_readiness",
                             "total_sleep_seconds", "deep_sleep_seconds",
                             "rem_sleep_seconds", "light_sleep_seconds", "awake_seconds",
                             "bedtime_start", "bedtime_end", "average_heart_rate",
                             "lowest_heart_rate", "average_hrv", "temperature_deviation",
                             "temperature_trend_deviation", "spo2_average", "created_at"),
        "oura_daily_readiness": ("id", "date", "score", "temperature_deviation",
                                 "temperature_trend_deviation", "activity_balance",
                                 "body_temperature", "hrv_balance", "previous_day_activity",
                                 "previous_night", "recovery_index", "resting_heart_rate",
                                 "sleep_balance", "created_at"),
        "oura_heartrate": ("id", "timestamp", "bpm"),
    }, "Oura: spánek, readiness, tep (bez oura_id a surových dat)"),
    Kategorie("health_connect", False, "high", "health_connect.json", {
        "health_connect_daily": ("id", "date", "steps", "sleep_duration_seconds",
                                 "sleep_deep_seconds", "sleep_rem_seconds",
                                 "sleep_light_seconds", "resting_heart_rate",
                                 "avg_heart_rate", "avg_spo2", "calories", "updated_at"),
        "health_connect_hr_readings": ("id", "timestamp", "heart_rate"),
    }, "Health Connect: denní souhrny a tep (bez názvů aplikací)"),
    # ⭐ F9-M (25. 10. 2026): tělo — výška po 5 cm (do subject.json), váha na
    # celé kg a HbA1c v čase (posunuté datum). ⛔ ``note``, ⛔ přesná výška/váha.
    Kategorie("body", False, "medium", "body.json", {
        "weight_readings": ("id", "measured_at", "value", "is_deleted", "updated_at"),
        "hba1c_readings": ("id", "measured_at", "value", "is_deleted", "updated_at"),
        "user_profiles": ("height_cm",),
    }, "tělo: výška (po 5 cm), váha (celé kg), HbA1c v čase"),
    # ⭐ F9-M: cyklus — ⚖️ VLASTNÍ výslovný souhlas ``data_donation_cycle``
    # (bez něj se do balíčku ⛔ nedostane ani při zapnuté kategorii).
    # Menstruační data backend nesbírá ⇒ zatím jen ``pregnancy_status``.
    Kategorie("cycle", False, "high", "subject.json", {
        "user_profiles": ("pregnancy_status",),
    }, "cyklus a těhotenství (zvláštní souhlas; menstruace zatím nesbírána)"),
)}

#: ⭐ F9-M: co čte ``subject.json`` (jádro, kategorie ``profile``) — ⛔ datum
#: narození / diagnózy se nečte do balíčku (pásma se zmrazí v ``donation_identity``).
SUBJEKT_SLOUPCE: dict[str, tuple[str, ...]] = {
    "user_profiles": ("sex",),
    "insulin_doses": ("insulin_type", "insulin_subtype"),
    "sensor_sessions": ("sensor_type",),
    "glucose_readings": ("source",),
}

#: ⭐ JÁDRO = POVINNÉ (majitel 23. 10. 2026 „ano zamknout") — v rámci souhlasu
#: vždy zapnuté, ⛔ nejde vypnout (PUT /donation/settings ⇒ 422).
JADRO: tuple[str, ...] = ("glucose", "insulin", "carbs", "rescue", "profile", "sensors")
assert set(JADRO) == {k for k, v in KATEGORIE.items() if v.vychozi}

#: ⭐ Názvy jídel jsou v balíčku (varianta C) ⇒ ``manifest/meta.gb_meal_names``.
NAZVY_JIDEL_OBSAZENY = True

#: ⛔ Tabulky, které se do darování NIKDY nedostanou — ⭐ každá s důvodem.
NIKDY_NEEXPORTOVAT: dict[str, str] = {
    "meal_aliases": "volný text (aliasy názvů jídel)",
    "meals": "katalog jídel; název jídla jde přes meal_events.meal_name_snapshot (varianta C)",
    "meal_categories": "vlastní názvy kategorií = volný text (jídla nesou jen výchozí kód kategorie)",
    "meal_responses": "odvozený výpočet odezvy na jídlo; v1 ne",
    "meal_protocols": "odvozená historie protokolů (mohou nést názvy); v1 ne",
    "isf_korekce": "odvozený výpočet ISF (dávkou se nesmí nic přepočítávat); v1 ne",
    "isf_estimates": "odvozený odhad ISF; v1 ne (export nastavení jde přes profile)",
    "iob_nabeh_odhady": "nanečisto odhad náběhu; v1 ne",
    "user_rescue_items": "katalog s vlastními názvy = volný text",
    "blood_pressure_readings": "kategorie body ❔ (Q2: v1 ne)",
    "medical_documents": "lékařské dokumenty (soubory, jména)",
    "lab_results": "laboratorní výsledky ❔ (v1 ne)",
    "insulin_pen_subtypes": "konfigurace pera (sériová čísla)",
    "user_pen_configs": "konfigurace pera (sériová čísla)",
    "user_app_settings": "UX nastavení appky (volné JSON); v1 ne",
    "user_data_sources": "volba zdrojů; ⛔ zdravotní data",
    "supply_operation_receipts": "zásoby; ⛔ zdravotní data",
    "user_supplies": "zásoby; ⛔ zdravotní data",
    "app_event_log": "chování appky (může nést volný text)",
    "app_error_log": "diagnostika (vlastní souhlas analytics_diagnostics)",
    "model_a_shadow_predictions": "výstupy modelu, ne data dárce",
    "report_snapshots": "odvozené reporty",
    "report_tokens": "tokeny (bearer PHI)",
    "user_consents": "souhlasy (do balíčku jde jen consent_receipt)",
    "dexcom_connections": "přihlašovací údaje",
    "garmin_connections": "přihlašovací údaje",
    "libre_connections": "přihlašovací údaje",
    "garmin_realtime_readings": "syrové vzorky (objem) ❔ v1 ne — denní souhrny stačí",
    "garmin_ciq_samples": "syrové vzorky widgetu s device_id ❔ v1 ne",
    "garmin_ciq_agg_state": "technický stav agregace",
    "device_monitor_heartbeats": "provozní tep (device_id); jen app_version do meta.json",
    "oura_tokens": "tokeny",
    "refresh_tokens": "tokeny",
    "password_reset_tokens": "tokeny",
    "device_tokens": "tokeny",
    "garmin_pair_codes": "tajemství",
    "oauth_states": "tajemství",
    "audit_logs": "auditní stopa (IP, user-agent)",
    "donation_identity": "tajné HMAC klíč a posun (do balíčku jen donor_id)",
    "donation_settings": "nastavení darování (do balíčku jen seznam kategorií)",
    "donation_packages": "log balíčků na serveru dárce",
    "donation_server": "náhodné household_id serveru (do balíčku jen při share_household)",
    # ⭐ R2-5 (29. 10. 2026): mimo OWNED_TABLES (bez user_id), ale ať je
    # rozhodnutí výslovné, kdyby se do registru jednou dostala.
    "household_invites": "pozvánky domácnosti (otisk kódu, poznámka správce = volný text)",
}


def _tabulky_v_kategoriich() -> dict[str, str]:
    out: dict[str, str] = {}
    for k in KATEGORIE.values():
        for t in k.sloupce:
            out.setdefault(t, k.key)
    return out


#: tabulka → klíč kategorie | ``"nikdy"``.
ROZHODNUTO: dict[str, str] = {
    **{t: "nikdy" for t in NIKDY_NEEXPORTOVAT},
    **_tabulky_v_kategoriich(),
}


def vychozi_kategorie() -> dict[str, bool]:
    return {k: v.vychozi for k, v in KATEGORIE.items()}


class JadroNelzeVypnout(ValueError):
    """Pokus vypnout povinnou (jádrovou) kategorii."""


def normalizuj_kategorie(vstup: dict | None, *, prisne: bool = True) -> dict[str, bool]:
    """Doplní chybějící klíče výchozím stavem. Neznámý klíč ⇒ ``ValueError``;
    vypnuté jádro ⇒ ``JadroNelzeVypnout`` (``prisne=False`` jádro jen vynutí)."""
    out = vychozi_kategorie()
    for k, v in (vstup or {}).items():
        if k not in KATEGORIE:
            raise ValueError(f"neznámá kategorie: {k}")
        if k in JADRO and not v:
            if prisne:
                raise JadroNelzeVypnout(f"povinná kategorie nejde vypnout: {k}")
            continue
        out[k] = bool(v)
    return out


#: Výchozí kategorie jídel (``services/user_bootstrap_service``) → kód.
#: ⛔ Vlastní názvy jsou volný text ⇒ ``other``.
_KATEGORIE_JIDEL = {
    "snidane": "breakfast",
    "obed": "lunch",
    "vecere": "dinner",
    "svacina": "snack",
    "napoj": "drink",
    "rychle cu": "quick_carbs",
}


def kod_kategorie_jidla(nazev) -> str:
    if not isinstance(nazev, str):
        return "other"
    bez = unicodedata.normalize("NFKD", nazev.strip().lower())
    bez = "".join(c for c in bez if not unicodedata.combining(c))
    return _KATEGORIE_JIDEL.get(" ".join(bez.split()), "other")
