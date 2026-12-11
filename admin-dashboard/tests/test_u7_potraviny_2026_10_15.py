"""⭐ U7-7 (15. 10. 2026) — dohled: stránka „Potraviny: co lidé nenajdou".

BACKLOG „🧾 Zbytky B8" bod 2. Dvě tabulky top 20 (EAN s odkazem na Open Food
Facts, textové dotazy): počet, „OFF neodpověděl" šedě, první / poslední den;
odkaz v navigaci. ⛔ Bez poplachů. Prázdná data ⇒ „zatím nic"; chyba
backendu ⇒ „nenačetlo se" (⛔ ne prázdná tabulka — DK11).

Proti kódu PŘED U7-7 (15. 10. 2026, `git archive HEAD admin-dashboard`):
padá 7 z 7 (stránka /foods neexistuje ⇒ 404, `get_foods_not_found` chybí,
odkaz v navigaci chybí). Po opravě 7 / 7.
"""
from __future__ import annotations

from email.message import Message
import json

from app.api_client import DashboardApiClient, TransportResponse
from conftest import envelope

EAN_A = "8594001234561"


def _data(sken=None, hledani=None):
    return {
        "od": "2026-10-01",
        "celkem": {"sken": 12, "hledani": 5},
        "nenalezeno_unikatnich": {"sken": 1, "hledani": 1},
        "nenalezeno_vyskytu": {"sken": 3, "hledani": 2},
        "sken": sken if sken is not None else [
            {"ean": EAN_A, "pocet": 3, "off_neodpovedel": 1, "pocet_off_odpovedel": 2,
             "prvni": "2026-10-02", "posledni": "2026-10-14"},
        ],
        "hledani": hledani if hledani is not None else [
            {"dotaz": "knedlík houskový", "pocet": 2, "off_neodpovedel": 0,
             "pocet_off_odpovedel": 2, "prvni": "2026-10-03", "posledni": "2026-10-12"},
        ],
        "strop_polozek": 2000,
        "poznamka": "Jen agregát.",
    }


def test_stranka_ukaze_obe_tabulky_s_odkazem_na_off_2026_10_15(admin_client, fake_api):
    fake_api.responses["/foods/not-found"] = envelope(data=_data())
    r = admin_client.get("/foods")
    assert r.status_code == 200, r.text
    t = r.text
    assert "Potraviny: co lidé nenajdou" in t
    assert 'id="foods-sken"' in t and 'id="foods-hledani"' in t
    assert f'href="https://world.openfoodfacts.org/product/{EAN_A}"' in t
    assert "knedlík houskový" in t
    assert '<th scope="col" class="muted">OFF neodpověděl</th>' in t
    assert "2026-10-02" in t and "2026-10-14" in t
    assert ("/foods/not-found", 20) in fake_api.get_calls


def test_prazdna_data_rikaji_zatim_nic_2026_10_15(admin_client):
    r = admin_client.get("/foods")
    assert r.status_code == 200
    assert r.text.count("<h3>Zatím nic</h3>") == 2
    assert 'id="foods-sken"' not in r.text


def test_chyba_backendu_rika_nenacetlo_se_ne_prazdno_2026_10_15(admin_client, fake_api):
    fake_api.responses["/foods/not-found"] = DashboardApiClient._unknown_envelope("source_unavailable")
    r = admin_client.get("/foods")
    assert r.status_code == 200
    assert "Přehled se nenačetl" in r.text
    assert "Zatím nic" not in r.text and 'id="foods-sken"' not in r.text


def test_odkaz_v_navigaci_a_audit_sekce_2026_10_15(admin_client, fake_api):
    r = admin_client.get("/system")
    assert 'href="/foods"' in r.text and ">Potraviny</a>" in r.text
    admin_client.get("/foods")
    assert {"action": "admin_dashboard.view", "section": "foods"} in [
        {k: p[k] for k in ("action", "section")} for p in fake_api.audit_payloads
    ]
    from app.api_client import ALLOWED_AUDIT_SECTIONS
    assert "foods" in ALLOWED_AUDIT_SECTIONS


# ── síto klienta (skutečný DashboardApiClient nad falešným transportem) ──

class _Transport:
    def __init__(self, telo):
        self.telo = telo
        self.urls = []

    def request(self, method, url, *, headers, body, timeout):
        self.urls.append(url)
        return TransportResponse(200, Message(), json.dumps(self.telo).encode())


def _klient(telo):
    t = _Transport(telo)
    return DashboardApiClient(base_url="https://backend.test", service_key="svc", transport=t), t


def test_klient_vola_spravnou_cestu_a_pusti_platny_tvar_2026_10_15():
    k, t = _klient(envelope(data=_data()))
    out = k.get_foods_not_found("tok")
    assert out["state"] == "ok" and out["data"]["sken"][0]["ean"] == EAN_A
    assert t.urls == ["https://backend.test/api/internal/admin-dashboard/v1/foods/not-found?top=20"]


def test_klient_fail_closed_na_cizi_tvar_a_email_2026_10_15():
    spatne = [
        _data(hledani=[{"dotaz": "jan@example.com", "pocet": 1, "off_neodpovedel": 0,
                        "prvni": "2026-10-01", "posledni": "2026-10-01"}]),
        _data(sken=[{"ean": EAN_A, "pocet": 1, "off_neodpovedel": 0, "user_id": 7,
                     "prvni": "2026-10-01", "posledni": "2026-10-01"}]),
        _data(sken=[{"ean": "abc", "pocet": 1, "off_neodpovedel": 0,
                     "prvni": "2026-10-01", "posledni": "2026-10-01"}]),
        _data(sken=[{"ean": EAN_A, "pocet": 1.5, "off_neodpovedel": 0,
                     "prvni": "2026-10-01", "posledni": "2026-10-01"}]),
        {**_data(), "kdo": "x"},
    ]
    for data in spatne:
        k, _ = _klient(envelope(data=data))
        out = k.get_foods_not_found("tok")
        assert out["state"] == "unknown" and out["data"] is None, data


def test_klient_neposle_nesmyslny_top_2026_10_15():
    k, t = _klient(envelope(data=_data()))
    assert k.get_foods_not_found("tok", top=0)["state"] == "unknown"
    assert k.get_foods_not_found("tok", top=500)["state"] == "unknown"
    assert t.urls == []
