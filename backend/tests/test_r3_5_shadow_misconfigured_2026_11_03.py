"""⭐ R3-5 (3. 11. 2026, DK11): Model A shadow ZAPNUTÝ bez
``MODEL_SHADOW_USER_ID`` ⇒ nic neběží, ale backend hlásil ``dormant`` (= „spí,
v pořádku") a tik jen ``info`` ⇒ dohled ⛔ nedal poplach.

Dnes spadne (``runtime_state == "dormant"``, log ``info``) → po opravě projde
(``misconfigured`` + ``reason`` + WARNING). Vypnutý shadow zůstává ``dormant``.
"""
import asyncio

from structlog.testing import capture_logs

from config import settings


async def test_r3_5_zapnuty_bez_uctu_je_misconfigured_2026_11_03(db, monkeypatch):
    from services.admin_dashboard_service import get_model_a_status

    monkeypatch.setattr(settings, "model_shadow_enabled", True)
    monkeypatch.setattr(settings, "model_shadow_user_id", None)
    env = await get_model_a_status(db)
    assert env["data"]["runtime_state"] == "misconfigured"
    assert env["data"]["reason"] == "shadow_user_not_configured"


async def test_r3_5_vypnuty_zustava_dormant_2026_11_03(db, monkeypatch):
    from services.admin_dashboard_service import get_model_a_status

    monkeypatch.setattr(settings, "model_shadow_enabled", False)
    monkeypatch.setattr(settings, "model_shadow_user_id", None)
    env = await get_model_a_status(db)
    assert env["data"]["runtime_state"] == "dormant"


def test_r3_5_tik_bez_uctu_hlasi_warning_2026_11_03(monkeypatch):
    from tasks import model_shadow_sync as t

    monkeypatch.setattr(settings, "model_shadow_enabled", True)
    monkeypatch.setattr(settings, "model_shadow_user_id", None)
    monkeypatch.setattr(t, "_hlaseno_bez_uctu", False)
    with capture_logs() as logy:
        assert asyncio.run(t._run_once()) == 0
    skip = [z for z in logy if z["event"] == "model_shadow.skipped"]
    assert len(skip) == 1 and skip[0]["log_level"] == "warning"
