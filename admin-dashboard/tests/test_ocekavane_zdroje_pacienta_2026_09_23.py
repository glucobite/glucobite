"""👁️ Per-pacientské „očekávané zdroje" na `/patients` — tři stavy + souhlas (2026-09-23).

PROČ TENHLE TEST EXISTUJE (backlog 🟡 Dohled)
--------------------------------------------
Stránka `/patients` neuměla říct, které zdroje se u konkrétního pacienta
MAJÍ hlásit. Platformní sonda je maximum přes účty: jeden živý účet a Oura
svítí zeleně, i když u druhého pacienta prsten mlčí týden.

Backend (`services/patient_sources_service`) posílá `p.sources`:
`{"consent": granted|missing|unknown, "items": [...]|null, "not_expected": [...]}`
a každý zdroj má stav ✅ `ok` / 🔴 `stale` / 🔴 `no_data` / ❔ `unknown` /
⚪ `not_expected` + kotvu na DATUM DAT (`anchor`: data / date / inserted).

CO SE TU ZAMYKÁ
---------------
1. `api_client.get_patient_ops` klíč `sources` PUSTÍ (fail-closed allow-list)
   a ⛔ pořád odmítne float i uvnitř `sources`;
2. každý stav a každá kotva backendu má popisek v `policy.py`;
3. obrazovka kreslí ✅ / 🔴 / ❔ a ⚪ „nečeká se" jen jako poznámku;
4. ⚖️ bez souhlasu se ⛔ nekreslí jediný zdroj a řekne se PROČ;
5. starší backend bez `sources` ⇒ ❔ „nevíme", ⛔ ne „v pořádku";
6. `inserted` (kotva = čas vložení) se PŘIZNÁ jako náhrada.
"""
from __future__ import annotations

from app.api_client import DashboardApiClient
from app.policy import (
    PATIENT_SOURCE_ANCHOR_LABELS,
    PATIENT_SOURCE_LABELS,
    PATIENT_SOURCE_STATE_LABELS,
)
from tests.conftest import envelope, patient, patient_ops_data
from tests.test_patients_ops_2026_08_31 import _StubClient, _ok_envelope


def _client_with(data):
    return _StubClient(_ok_envelope(data))


def _src(key, state, *, age=None, anchor="data", expected=True, stale_metrics=(), note=None,
         detection="token"):
    return {
        "key": key, "expected": expected, "state": state,
        "last_data_at": None if age is None else "2026-09-23T05:00:00Z",
        "age_seconds": age, "anchor": None if age is None else anchor,
        "detection": detection, "stale_metrics": list(stale_metrics),
        "stale_after_seconds": 259200, "note": note,
    }


def _sources(items, consent="granted"):
    return {
        "consent": consent,
        "items": items,
        "not_expected": [i["key"] for i in (items or []) if i["state"] == "not_expected"],
    }


PLNY = _sources([
    _src("oura", "stale", age=80 * 3600, anchor="inserted"),
    _src("garmin", "ok", age=300, detection="device_token", stale_metrics=("heart_rate",)),
    _src("dexcom", "ok", age=120, detection="connection"),
    _src("libre", "not_expected", age=40 * 86400, expected=None, detection="data_old"),
    _src("health_connect", "unknown", expected=None, detection="none",
         note="data z Health Connectu chodí jen při otevření appky / ručním potažení"),
])


# ── 1) síto api_client ─────────────────────────────────────────────────────

def test_api_client_pusti_sources_a_odmitne_float_uvnitr():
    ok = _client_with(patient_ops_data([patient(sources=PLNY)]))
    assert ok.get_patient_ops("token")["state"] == "ok"

    leak = _sources([_src("oura", "ok", age=5.4)])
    bad = _client_with(patient_ops_data([patient(sources=leak)]))
    assert bad.get_patient_ops("token")["state"] == "unknown"
    assert isinstance(DashboardApiClient, type)


# ── 2) popisky ─────────────────────────────────────────────────────────────

def test_kazdy_stav_backendu_ma_popisek():
    backend_states = {"ok", "stale", "no_data", "unknown", "not_expected"}
    assert backend_states <= set(PATIENT_SOURCE_STATE_LABELS)
    assert {"data", "date", "inserted"} <= set(PATIENT_SOURCE_ANCHOR_LABELS)
    assert {"oura", "garmin", "dexcom", "libre", "health_connect"} <= set(PATIENT_SOURCE_LABELS)
    # ⭐ Tři stavy mají tři různé ikony; ❔ nesmí splynout s ✅ ani 🔴.
    assert PATIENT_SOURCE_STATE_LABELS["ok"][0] == "✅"
    assert PATIENT_SOURCE_STATE_LABELS["stale"][0] == "🔴"
    assert PATIENT_SOURCE_STATE_LABELS["no_data"][0] == "🔴"
    assert PATIENT_SOURCE_STATE_LABELS["unknown"][0] == "❔"
    assert "nevíme" in PATIENT_SOURCE_STATE_LABELS["unknown"][1]


# ── 3) obrazovka ───────────────────────────────────────────────────────────

def _page(admin_client, fake_api, sources):
    fake_api.patient_ops = envelope(data=patient_ops_data([patient(sources=sources)]))
    return admin_client.get("/patients").text


def test_patients_kresli_tri_stavy(admin_client, fake_api):
    text = _page(admin_client, fake_api, PLNY)
    assert "Které zdroje se mají hlásit" in text
    assert "🔴 <strong>💍 Oura</strong> — NECHODÍ" in text
    assert "✅ <strong>⌚ Garmin</strong> — teče" in text
    assert "✅ <strong>🩸 Dexcom</strong> — teče" in text
    assert "❔ <strong>📱 Health Connect</strong> — nevíme" in text
    # ⏳ per-metrika Garminu z backendu
    assert "nechodí: heart_rate" in text
    # ⚪ Libre jen jako poznámka, ⛔ ne jako řádek se stavem
    assert "Nečeká se" in text and "🩸 Libre" in text
    assert "<strong>🩸 Libre</strong> —" not in text


def test_kotva_inserted_se_prizna_jako_nahrada(admin_client, fake_api):
    text = _page(admin_client, fake_api, PLNY)
    assert "čas vložení (náhrada" in text


def test_no_data_rika_pripojeno_nikdy_nedorazilo(admin_client, fake_api):
    text = _page(admin_client, fake_api, _sources([_src("oura", "no_data")]))
    assert "nikdy nedorazilo" in text


# ── 4) souhlas ─────────────────────────────────────────────────────────────

def test_bez_souhlasu_se_nekresli_zadny_zdroj(admin_client, fake_api):
    text = _page(admin_client, fake_api, _sources(None, consent="missing"))
    assert "Bez souhlasu" in text and "third_party_integrations" in text
    assert "sources[oura]" not in text and "sources[garmin]" not in text


def test_neznamy_souhlas_je_fail_closed(admin_client, fake_api):
    text = _page(admin_client, fake_api, _sources(None, consent="unknown"))
    assert "Souhlas se nepodařilo zjistit" in text
    assert "sources[" not in text


# ── 5) starší backend ──────────────────────────────────────────────────────

def test_starsi_backend_bez_sources_da_nevime(admin_client, fake_api):
    fake_api.patient_ops = envelope(data=patient_ops_data([patient()]))
    text = admin_client.get("/patients").text
    assert "blok očekávaných zdrojů neposlal" in text


def test_souhlas_ale_prazdne_items_je_nevime(admin_client, fake_api):
    text = _page(admin_client, fake_api, _sources([]))
    assert "sonda selhala" in text


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
