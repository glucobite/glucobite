"""P9 (RUN9, 9. 11. 2026): stránka Modely na serveru bez modelu musí říct lidsky, co se děje.

Modelová situace: člověk si GlucoBite nainstaluje doma podle veřejného návodu. Model předpovědi
není v gitu ani v obrazu (patří do `data/model-registry`, ven nejde) a `MODEL_SHADOW_USER_ID`
je prázdné ⇒ backend v `/model-a/status` pošle `reason: shadow_user_not_configured` a stav
`dormant`. Dohled dnes ukáže jen technické `dormant` / kód — správce (BFU) neví, jestli je to
porucha. ⇒ Lidská věta: „Model předpovědi není součástí instalace; GlucoBite počítá podle
pevných pravidel.“

dnes spadne → po opravě projde.
"""
from __future__ import annotations

VETA = "Model předpovědi není součástí instalace; GlucoBite počítá podle pevných pravidel."


def _bez_modelu(fake_api, *, enabled=False, runtime_state="dormant"):
    fake_api.responses["/model-a/status"] = {
        **fake_api.responses["/model-a/status"],
        "data": {
            "enabled": enabled,
            "runtime_state": runtime_state,
            "rollback_state": "clear",
            "serving_approved": False,
            "model_id": None,
            "last_success_at": None,
            "reason": "shadow_user_not_configured",
        },
    }


def test_server_bez_modelu_ukaze_lidskou_vetu_2026_11_09(admin_client, fake_api):
    _bez_modelu(fake_api)
    response = admin_client.get("/models")
    assert response.status_code == 200
    assert VETA in response.text


VETA_MISCONFIGURED = "Model je zapnutý, ale chybí MODEL_SHADOW_USER_ID"


def test_zapnuty_bez_uctu_neuklidnuje_a_stav_zustava_2026_11_10(admin_client, fake_api):
    """R9-1 (KONTROLA-RUN9, 10. 11. 2026): `misconfigured` (zapnuto, ale není pro koho) je kritický
    stav s poplachem (R3-5) ⇒ věta „Není to porucha“ se NESMÍ ukázat; místo ní věta, že je zapnuto,
    ale chybí `MODEL_SHADOW_USER_ID` a nic neběží. Poplachový signál beze změny."""
    _bez_modelu(fake_api, enabled=True, runtime_state="misconfigured")
    text = admin_client.get("/models").text
    assert "Není to porucha" not in text
    assert VETA not in text
    assert VETA_MISCONFIGURED in text
    assert 'data-alert-state="misconfigured"' in text


def test_dormant_vetu_neni_to_porucha_ukaze_2026_11_10(admin_client, fake_api):
    _bez_modelu(fake_api)
    text = admin_client.get("/models").text
    assert "Není to porucha" in text
    assert VETA_MISCONFIGURED not in text


def test_bezici_model_vetu_neukaze_2026_11_09(admin_client):
    """Výchozí fixture = model běží (`active`, žádný `reason`) ⇒ věta se nesmí objevit."""
    assert VETA not in admin_client.get("/models").text
