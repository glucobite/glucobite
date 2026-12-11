"""⭐ R3-5 (3. 11. 2026, DK11): `runtime_state = misconfigured` (Model A shadow
zapnutý bez `MODEL_SHADOW_USER_ID`) ⇒ poplach `model_a_runtime`.

Dnes spadne (`misconfigured` není v CRITICAL_STATES ⇒ False) → po opravě projde.
"""
from app.alerting import evaluate_sources
from app.policy import CRITICAL_STATES, WARNING_STATES


def envelope(data=None, state="ok"):
    return {"state": state, "error_code": None, "data": data or {}}


def _zdroje(runtime_state):
    return {
        "overview": envelope(data={"system": {"database": {"state": "ok"}}}),
        "system": envelope(data={"migrations": {"state": "ok"}, "schedulers": {"state": "running"}}),
        "models": envelope(),
        "model_a": envelope(data={"runtime_state": runtime_state, "rollback_state": "clear"}),
    }


def test_r3_5_misconfigured_je_kriticky_2026_11_03():
    assert "misconfigured" in CRITICAL_STATES
    assert "misconfigured" not in WARNING_STATES


def test_r3_5_misconfigured_spusti_poplach_modelu_2026_11_03():
    assert evaluate_sources(_zdroje("misconfigured"))["model_a_runtime"] is True


def test_r3_5_dormant_a_active_bez_poplachu_2026_11_03():
    assert evaluate_sources(_zdroje("dormant"))["model_a_runtime"] is False
    assert evaluate_sources(_zdroje("active"))["model_a_runtime"] is False
