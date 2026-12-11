"""⌚ Co server z hodinek ODMÍTL, musí být na `/system` vidět (2026-09-24).

PROČ TENHLE TEST EXISTUJE (backlog `GB-CIQ-REJECTED`)
------------------------------------------------------
`POST /garmin-ciq/batch` neznámou metriku (a vadné vzorky) TIŠE zahodí.
Rozpad `rejected` šel jen zpátky do hodinek (ignorují ho) a do logu jako
součet ⇒ hodinky mohly posílat něco, co server odmítá, a ⛔ nikdo by se to
nedozvěděl. Backend teď posílá v řádku `garmin` aditivní `rejected`
(počítadlo v paměti procesu od startu backendu).

⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*
⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*

CO SE TU ZAMYKÁ
---------------
1. ⭐ Tři stavy mají v `policy.py` popisek (⛔ žádný syrový kód na obrazovce):
   ✅ nic se neodmítá / 🔴 odmítá (a CO) / ❔ nevíme — a ❔ ⛔ neříká „v pořádku";
2. každý důvod zahození z `routers/garmin_ciq.py` má český popisek;
3. `garmin_reject_summary`: starší backend bez pole ⇒ `present=False` + ❔;
   `null` (počítadlo selhalo) ⇒ totéž; nesmysl ⇒ nespadne;
4. `/system` vypíše KOLIK a ČEHO — včetně JMEN neznámých metrik;
5. `/system` u ❔ řekne „nevíme", ⛔ ne zeleně;
6. ⛔ ŽÁDNÝ POPLACH: 🔴 `rejecting` v řádku Garminu, který jinak teče,
   ⛔ nepošle hlídač nic (alarmová cesta netknutá) a odstavec ⛔ není
   `status-badge` (dashboard.js z něj ⛔ nepočítá stav platformy).
"""
from __future__ import annotations

import asyncio

from app.policy import (
    GARMIN_REJECT_REASON_LABELS,
    GARMIN_REJECT_STATE_LABELS,
    GARMIN_REJECT_UNKNOWN,
    garmin_reject_summary,
)
from tests.test_cgm_jako_skupina_2026_09_07 import _client_for, _flow, _sources, _watcher
from tests.test_garmin_kroky_neschovaji_mrtvy_tep_2026_09_23 import _metric


def _garmin(rejected, state="ok"):
    return {
        **_flow("garmin", state, 120),
        "configured": True,
        "metrics": [_metric("heart_rate", "ok", 60), _metric("steps", "ok", 120)],
        "rejected": rejected,
    }


ODMITA = {
    "state": "rejecting", "since": "2026-09-24T06:00:00+00:00", "batches": 41,
    "last_batch_at": "2026-09-24T07:59:00+00:00", "total": 83,
    "by_reason": {"out_of_range": 1, "unknown_metric": 82},
    "unknown_metrics": {"hrv": 80, "vo2max": 2},
    "last_rejected_at": "2026-09-24T07:59:00+00:00",
}
NIC = {
    "state": "ok", "since": "2026-09-24T06:00:00+00:00", "batches": 41,
    "last_batch_at": "2026-09-24T07:59:00+00:00", "total": 0,
    "by_reason": {}, "unknown_metrics": {}, "last_rejected_at": None,
}
NEVIME = {
    "state": "unknown", "since": "2026-09-24T07:58:00+00:00", "batches": 0,
    "last_batch_at": None, "total": 0, "by_reason": {}, "unknown_metrics": {},
    "last_rejected_at": None,
}


# ── 1) popisky ──────────────────────────────────────────────────────────────

def test_tri_stavy_maji_popisek_a_nevime_neni_ok():
    assert set(GARMIN_REJECT_STATE_LABELS) == {"ok", "rejecting", GARMIN_REJECT_UNKNOWN}
    icon, short, help_text = GARMIN_REJECT_STATE_LABELS[GARMIN_REJECT_UNKNOWN]
    assert icon == "❔" and "nevíme" in short
    assert "v pořádku" not in short
    assert "nevíme" in help_text.lower()
    assert GARMIN_REJECT_STATE_LABELS["ok"][0] == "✅"
    assert GARMIN_REJECT_STATE_LABELS["rejecting"][0] == "🔴"
    # ⛔ Informace, ne tlak.
    assert "nepípá" in GARMIN_REJECT_STATE_LABELS["rejecting"][2]


def test_kazdy_duvod_zahozeni_ma_cesky_popisek():
    """Seznam opsaný z `_reject("…")` v `backend/routers/garmin_ciq.py`
    (⛔ ne import — dohled je samostatný balík)."""
    backend_reasons = {
        "unknown_metric", "malformed", "stale_sample", "future_sample",
        "out_of_range", "activity_malformed", "activity_stale", "activity_future",
        "activity_bad_duration", "activity_distance_dropped",
        "activity_dup_in_batch", "activity_write_failed",
    }
    assert backend_reasons <= set(GARMIN_REJECT_REASON_LABELS)
    for key, label in GARMIN_REJECT_REASON_LABELS.items():
        assert label and label != key


# ── 2) souhrn ───────────────────────────────────────────────────────────────

def test_souhrn_rika_kolik_a_ceho():
    s = garmin_reject_summary(_garmin(ODMITA))
    assert s["present"] is True and s["state"] == "rejecting"
    assert s["total"] == 83 and s["batches"] == 41
    assert [(r["label"], r["count"]) for r in s["reasons"]] == [
        ("hodnota mimo rozsah", 1), ("neznámá metrika", 82),
    ]
    assert s["unknown_label"] == "hrv (80×), vo2max (2×)"


def test_starsi_backend_bez_pole_je_nevime():
    row = _garmin(None)
    del row["rejected"]
    s = garmin_reject_summary(row)
    assert s["present"] is False and s["state"] == GARMIN_REJECT_UNKNOWN
    assert s["icon"] == "❔"


def test_null_kdyz_pocitadlo_selhalo_je_nevime():
    s = garmin_reject_summary(_garmin(None))
    assert s["present"] is False and s["state"] == GARMIN_REJECT_UNKNOWN


def test_souhrn_prezije_nesmysl():
    for bad in (None, 3, {"rejected": "x"}, {"rejected": {"state": 7, "by_reason": [1],
                                                          "unknown_metrics": {"a": "b", 3: 1},
                                                          "total": True}}):
        s = garmin_reject_summary(bad)
        assert s["state"] == GARMIN_REJECT_UNKNOWN
        assert s["reasons"] == [] and s["unknown_metrics"] == []
        assert s["total"] == 0


# ── 3) obrazovka /system ───────────────────────────────────────────────────

def test_system_vypise_co_server_odmita(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["ingest"] = [
        _flow("dexcom", "ok", 120), _garmin(ODMITA),
    ]
    text = admin_client.get("/system").text
    assert "system.ingest[garmin].rejected" in text
    assert "server odmítá" in text
    assert "zahozeno <strong>83</strong>" in text
    assert "neznámá metrika 82×" in text
    assert "metriky, které server nezná: hrv (80×), vo2max (2×)" in text


def test_system_rekne_nic_se_neodmita(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["ingest"] = [_garmin(NIC)]
    text = admin_client.get("/system").text
    assert "✅ <strong>nic se neodmítá</strong>" in text
    assert "server odmítá" not in text


def test_system_u_nevime_neni_zelena(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["ingest"] = [_garmin(NEVIME)]
    text = admin_client.get("/system").text
    assert "❔ <strong>nevíme</strong>" in text
    assert "0 dávek" in text
    assert "nic se neodmítá" not in text


def test_system_starsi_backend_netvrdi_nic(admin_client, fake_api):
    row = _garmin(None)
    del row["rejected"]
    fake_api.responses["/system"]["data"]["ingest"] = [row]
    text = admin_client.get("/system").text
    assert "system.ingest[garmin].rejected" in text
    assert "netvrdíme nic" in text


def test_system_odstavec_neni_status_badge(admin_client, fake_api):
    """`dashboard.js` počítá stav platformy z `.status-badge` — odmítání
    ⛔ nesmí platformu barvit (je to informace, ne poplach)."""
    fake_api.responses["/system"]["data"]["ingest"] = [_garmin(ODMITA)]
    text = admin_client.get("/system").text
    zacatek = text.index('data-code="system.ingest[garmin].rejected"')
    tag = text[text.rfind("<p", 0, zacatek):zacatek]
    assert "status-badge" not in tag
    assert "data-alert-state" not in tag


# ── 4) ⛔ žádný poplach ────────────────────────────────────────────────────

def test_odmitani_neposle_zadny_poplach():
    """Garmin teče (✅), jen server zahazuje neznámou metriku ⇒ hlídač mlčí.
    Alarmová cesta je netknutá — poplach by tu byl tlak, ne informace."""
    sent: list = []
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources([_flow("dexcom", "ok", 120),
                                            _garmin(ODMITA)]))
    asyncio.run(watcher.run_cycle())
    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []
    # ⛔ Pojistka proti bezzubému testu: cyklus opravdu proběhl a hodnotil.
    assert watcher._critical["ingest_pipeline"] is False
