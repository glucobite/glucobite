"""📣 P3 RUN9b (10. 11. 2026) — dohled ukáže „vyšla verze X" (stránka Systém).

🗣️ Majitel 10. 11. 2026: *„pokud to bude nakukovat na github to mi dava smysl
… to chceme"* a *„tohle by chtelo kldine v dohledu ale i jako nejaky prouzek
v apce"*.

Backend posílá ``data.backend.update_check`` (``services/update_check_service.py``).
Hlídá se:
  * nová verze ⇒ věta „vyšla verze X" + odkaz na poznámky k vydání;
  * „nelze ověřit" / vypnuto / starší backend ⇒ lidská věta, ⛔ poplach
    (``status-badge`` se kvůli tomu nepřidá — stav platformy se nebarví);
  * odkaz jen ten, který poslal backend (ten ho ověřil na ``https://github.com/``).
"""
from tests.conftest import envelope


def _system(fake_api, update_check):
    backend = {"version": "1.55.0"}
    if update_check is not ...:
        backend["update_check"] = update_check
    fake_api.responses["/system"] = envelope(data={"ingest": [], "backend": backend})


def _uc(**kw):
    base = {"enabled": True, "status": "ok", "latest_release": "v1.56.0",
            "release_url": "https://github.com/glucobite/glucobite/releases/tag/v1.56.0",
            "newer_available": True, "checked_at": 1}
    base.update(kw)
    return base


def test_vysla_nova_verze(fake_api, admin_client):
    _system(fake_api, _uc())
    page = admin_client.get("/system")
    assert page.status_code == 200
    assert 'data-testid="update-check"' in page.text
    assert "vyšla verze" in page.text and "v1.56.0" in page.text
    assert 'href="https://github.com/glucobite/glucobite/releases/tag/v1.56.0"' in page.text


def test_aktualni(fake_api, admin_client):
    _system(fake_api, _uc(newer_available=False, latest_release="v1.55.0"))
    page = admin_client.get("/system")
    assert "běží nejnovější vydání" in page.text
    assert "vyšla verze" not in page.text


def test_nelze_overit_neni_porucha(fake_api, admin_client):
    bez = admin_client.get("/system").text
    _system(fake_api, _uc(status="unavailable", latest_release=None,
                          release_url=None, newer_available=None))
    page = admin_client.get("/system").text
    assert "nelze ověřit" in page and "není porucha" in page
    # ⛔ nebarví stav platformy: žádný nový status-badge proti stránce bez údaje
    assert page.count("status-badge") <= bez.count("status-badge")


def test_vypnuto_a_starsi_backend(fake_api, admin_client):
    _system(fake_api, {"enabled": False, "status": "disabled", "latest_release": None,
                       "release_url": None, "newer_available": None, "checked_at": None})
    assert "kontrola je vypnutá" in admin_client.get("/system").text
    _system(fake_api, ...)
    assert "server tuhle kontrolu neumí" in admin_client.get("/system").text
