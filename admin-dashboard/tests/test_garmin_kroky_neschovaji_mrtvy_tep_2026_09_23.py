"""⌚ Kroky ⛔ nesmí schovat mrtvý tep — čerstvost Garminu PER METRIKA (2026-09-23).

PROČ TENHLE TEST EXISTUJE (backlog `GB-CIQ-FRESH`)
--------------------------------------------------
Backend měřil Garmin jako `MAX(garmin_realtime_readings.timestamp)`. Widget v2
razítkuje KROKY časem `now`, tep / stres / Body Battery časem měření (vždy
v minulosti) ⇒ nejnovější řádek byl VŽDYCKY z kroků ⇒ dokud chodily kroky,
řádek „🚰 Garmin" svítil ✅ — i s tepem mrtvým tři dny (27. 8. 2026, dohled
mlčel).

⭐⭐ *Zelená, která měří něco jiného, než co tvrdí, je horší než červená.*

Backend (`services/garmin_metric_freshness`) teď posílá v řádku `garmin`
aditivní `metrics[]` a stav řádku = nejhorší ze ZNÁMÝCH metrik. ❔
`unknown_metric` = nikdo zatím neposlal: ⛔ ne ✅, ⛔ ne 🔴 — a MUSÍ mít v
dohledu popisek, jinak dojde na obrazovku syrový.

CO SE TU ZAMYKÁ
---------------
1. `unknown_metric` má v `policy.py` popisek (⭐ *údaj, který nikdo neuvidí,
   je totéž jako údaj, který neexistuje*) a ten popisek říká „nevíme",
   ⛔ ne „v pořádku", ⛔ ne „porucha";
2. `garmin_metric_summary` rozřadí metriky (stale / unknown) a starší backend
   bez `metrics` dá `present=False` (⛔ o metrikách netvrdíme nic);
3. `/system` vypíše per metrika: který tep NECHODÍ a co nikdo neposlal;
4. poplach `ingest_pipeline` řekne, KTERÁ metrika Garminu nechodí — majitel
   nemá koukat na hodinky, které kroky posílají dál;
5. řádek Garminu ⏳ `stale` kvůli tepu ⇒ poplach JDE ven, i když kroky tečou
   (přesně regrese z 27. 8.).
"""
from __future__ import annotations

import asyncio

from app.policy import (
    GARMIN_METRIC_LABELS,
    GARMIN_METRIC_STATE_LABELS,
    GARMIN_METRIC_UNKNOWN,
    garmin_metric_summary,
)
from tests.conftest import envelope
from tests.test_cgm_jako_skupina_2026_09_07 import _client_for, _flow, _sources, _watcher


def _metric(key, state, age):
    return {"key": key, "kind": "daily" if key == "spo2" else "realtime",
            "age_seconds": age, "state": state,
            "freshness": {"ok": "fresh", "degraded": "aging", "stale": "stale"}.get(state, "unknown"),
            "last_ingest_at": None if age is None else "2026-09-23T05:00:00Z"}


#: ⭐ 27. 8. 2026: kroky před 2 min, tep 3 dny mrtvý, SpO₂ nikdo neposlal.
GARMIN_27_SRPNA = {
    **_flow("garmin", "stale", 120),
    "configured": True,
    "metrics": [
        _metric("heart_rate", "stale", 3 * 86400),
        _metric("stress", "stale", 3 * 86400),
        _metric("body_battery", "ok", 300),
        _metric("steps", "ok", 120),
        _metric("spo2", GARMIN_METRIC_UNKNOWN, None),
    ],
}


# ── 1) popisek pro nový stav ────────────────────────────────────────────────

def test_unknown_metric_ma_popisek_a_rika_nevime():
    icon, short, help_text = GARMIN_METRIC_STATE_LABELS[GARMIN_METRIC_UNKNOWN]
    assert icon == "❔"
    assert "nikdo" in short and "neposlal" in short
    assert "NEVÍME" in help_text or "nevíme" in help_text
    # ⛔ Neznalost ⛔ není zelená ani červená.
    assert "v pořádku" not in short and "porucha" not in short


def test_kazda_metrika_backendu_ma_cesky_nazev():
    """Seznam metrik je opsaný z `backend/services/garmin_metric_freshness.METRIC_KIND`
    (⛔ ne import — dohled je samostatný balík). Nová metrika bez popisku by
    se v poplachu vypsala jako syrový klíč."""
    backend_metrics = {
        "heart_rate", "stress", "body_battery", "steps", "calories", "distance",
        "floors", "active_minutes", "respiration", "resting_heart_rate", "spo2",
    }
    assert backend_metrics <= set(GARMIN_METRIC_LABELS)


# ── 2) rozřazení ────────────────────────────────────────────────────────────

def test_souhrn_rozradi_stale_a_unknown():
    s = garmin_metric_summary(GARMIN_27_SRPNA)
    assert s["present"] is True
    assert s["stale"] == ["heart_rate", "stress"]
    assert s["unknown"] == ["spo2"]
    assert s["stale_label"] == "tep, stres"
    assert s["unknown_label"] == "SpO₂"


def test_starsi_backend_bez_metrik_netvrdi_nic():
    s = garmin_metric_summary(_flow("garmin", "ok", 120))
    assert s["present"] is False
    assert s["stale"] == [] and s["unknown"] == [] and s["rows"] == []


def test_souhrn_prezije_nesmysl():
    for bad in (None, 3, "garmin", {"metrics": "x"}, {"metrics": [None, {"key": 1}]}):
        s = garmin_metric_summary(bad)
        assert s["stale"] == [] and s["unknown"] == []


# ── 3) obrazovka /system ───────────────────────────────────────────────────

def test_system_vypise_ktera_metrika_nechodi(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["ingest"] = [
        _flow("dexcom", "ok", 120), GARMIN_27_SRPNA,
    ]
    text = admin_client.get("/system").text
    assert "system.ingest[garmin].metrics" in text
    assert "NECHODÍ: tep, stres" in text
    assert "nikdo zatím neposlal: SpO₂" in text
    # ⭐ Řádek je ⏳ stale (odznak), i když „naposledy před 2 min".
    assert "naposledy před 2 min" in text


def test_system_bez_metrik_prizna_ze_kroky_umeji_schovat_tep(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["ingest"] = [_flow("garmin", "ok", 120)]
    text = admin_client.get("/system").text
    assert "neposlal čerstvost per metrika" in text
    assert "schovat mrtvý tep" in text


# ── 4 + 5) poplach ─────────────────────────────────────────────────────────

def test_poplach_jde_ven_a_rekne_kterou_metriku():
    """Kroky tečou, tep 3 dny mrtvý ⇒ řádek `stale` ⇒ poplach ven — a JMENUJE tep."""
    sent: list[dict] = []
    flow = [_flow("dexcom", "ok", 120), GARMIN_27_SRPNA]
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())

    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1, sent
    assert "Garmin" in zpravy[0]["message"]
    assert "nechodí tep, stres" in zpravy[0]["message"]
    # ⛔ Glykémie teče — ⛔ žádná věta o glykémii.
    assert "NEPŘITÉKÁ GLYKÉMIE" not in zpravy[0]["message"]


def test_unknown_metric_sama_poplach_nevyrobi():
    """❔ SpO₂ nikdo neposlal, všechno ostatní teče ⇒ řádek `ok` ⇒ ⛔ žádný poplach."""
    sent: list[dict] = []
    garmin = {**_flow("garmin", "ok", 120), "metrics": [
        _metric("heart_rate", "ok", 60), _metric("steps", "ok", 120),
        _metric("spo2", GARMIN_METRIC_UNKNOWN, None),
    ]}
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources([_flow("dexcom", "ok", 120), garmin]))
    asyncio.run(watcher.run_cycle())
    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []


def test_zprava_bez_metrik_zustava_jako_driv():
    """Starší backend: řádek `stale` bez `metrics` ⇒ poplach beze změny textu."""
    sent: list[dict] = []
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources([_flow("dexcom", "ok", 120), _flow("garmin", "stale", 4 * 3600)]))
    asyncio.run(watcher.run_cycle())
    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1
    assert "Garmin" in zpravy[0]["message"] and "nechodí" not in zpravy[0]["message"]


def test_envelope_helper_je_pouzity():
    assert envelope()["state"] == "ok"


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
