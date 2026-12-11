"""T1-D (tester 1, 29. 9. 2026) — dohled: Libre u Dexcom pacienta + potvrzení soukromí.

T1-28: u testera (Dexcom Share) svítil na `/patients` řádek Libre ❔ „nevíme".
Backend (`patient_sources_service.apply_other_cgm`) ho teď posílá jako
⚪ `not_expected` s `detection="other_cgm"` a poznámkou „CGM = Dexcom (Libre
se nečeká)". Obrazovka ho ⛔ nekreslí jako ❔ řádek a v poznámce „Nečeká se"
řekne PROČ.

T1-29 / O14 A: majitel 29. 9. 2026 potvrdil rozhodnutí o soukromí pro 2
skutečné pacienty. Backend u 2 pacientů posílá `review="not_required"`
+ `review_confirmed_*`; 🔴 pruh až u 3. pacienta. Potvrzení se ⛔ neschová:
tichý ✅ řádek s datem a odkazem.
"""
from __future__ import annotations

from app.policy import PATIENT_SOURCE_STATE_LABELS
from tests.conftest import envelope, patient, patient_ops_data
from tests.test_ocekavane_zdroje_pacienta_2026_09_23 import _sources, _src


# ── T1-28 ───────────────────────────────────────────────────────────────────

TESTER_DEXCOM = _sources([
    _src("oura", "not_expected", expected=False),
    _src("garmin", "ok", age=300, detection="device_token"),
    _src("dexcom", "ok", age=120, detection="connection"),
    _src("libre", "not_expected", expected=False, detection="other_cgm",
         note="CGM = Dexcom (Libre se nečeká)"),
    _src("health_connect", "not_expected", expected=False, detection="heartbeat"),
])


def _patients_page(admin_client, fake_api, sources):
    fake_api.patient_ops = envelope(data=patient_ops_data([patient(sources=sources)]))
    return admin_client.get("/patients").text


def test_libre_u_dexcom_pacienta_neni_nevime_a_rika_proc(admin_client, fake_api):
    text = _patients_page(admin_client, fake_api, TESTER_DEXCOM)
    assert "✅ <strong>🩸 Dexcom</strong> — teče" in text
    # ⛔ Libre ⛔ není ❔ řádek
    assert "<strong>🩸 Libre</strong> —" not in text
    # ⭐ ale nezmizel potichu: je v poznámce „Nečeká se" i s důvodem
    assert "Nečeká se" in text
    assert "CGM = Dexcom (Libre se nečeká)" in text


def test_popisek_neceka_se_zna_jine_cgm():
    assert "jiné CGM" in PATIENT_SOURCE_STATE_LABELS["not_expected"][2]


# ── T1-29 ───────────────────────────────────────────────────────────────────

def _overview(admin_client, fake_api, *, review, real_patients, confirmed=True):
    privacy = fake_api.responses["/overview"]["data"]["privacy"]
    privacy.update({"review": review, "real_patients": real_patients})
    if not confirmed:
        for key in ("review_confirmed_for", "review_confirmed_on", "review_confirmed_ref"):
            privacy.pop(key, None)
        privacy["review_limit"] = 1
    return admin_client.get("/").text


def test_dva_pacienti_s_potvrzenim_bez_cerveneho_pruhu_ale_s_potvrzenim(admin_client, fake_api):
    text = _overview(admin_client, fake_api, review="not_required", real_patients=2)
    assert "rozhodnutí o soukromí se musí zvážit ZNOVU" not in text
    assert 'role="alert" aria-label="Rozhodnutí o soukromí je nutné zvážit znovu"' not in text
    # ⭐ DK11: potvrzení ⛔ nezmizí potichu — datum + odkaz na zápis
    assert "Rozhodnutí o soukromí potvrzeno" in text
    assert "29. 9. 2026" in text
    assert "O14 A" in text
    assert "víc než 2" in text


def test_treti_pacient_rozsviti_pruh_a_rekne_co_bylo_potvrzeno(admin_client, fake_api):
    text = _overview(admin_client, fake_api, review="required", real_patients=3)
    assert "Přibyl další skutečný pacient nad potvrzené rozhodnutí" in text
    assert "privacy.review · required · real_patients 3" in text
    assert "29. 9. 2026" in text
    assert 'role="alert"' in text
    assert "Rozhodnutí o soukromí potvrzeno" not in text


def test_jeden_pacient_zadne_potvrzeni_neukazuje(admin_client, fake_api):
    """Majitel sám ⇒ ticho (potvrzení je o CIZÍCH pacientech)."""
    text = _overview(admin_client, fake_api, review="not_required", real_patients=1)
    assert "Rozhodnutí o soukromí potvrzeno" not in text
    assert "zvážit ZNOVU" not in text


def test_starsi_backend_bez_potvrzeni_puvodni_pruh(admin_client, fake_api):
    text = _overview(admin_client, fake_api, review="required", real_patients=2, confirmed=False)
    assert "Přibyl druhý skutečný pacient" in text
    assert "nad potvrzené rozhodnutí" not in text


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
