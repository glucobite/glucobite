"""Multi-user izolace + INJECTION útok (K0 kostra → K2 brána).

Dokazuje ÚTOKEM (ne čtením kódu), že uživatel B se nikdy nedostane k identitě/
datům uživatele A — ani přes vlastní scope, ani když podstrčí ``user_id``
uživatele A v query/body.

K0 = kostra na ``/auth/me`` (identita) jako vzor + injection. **K2 rozšíří** na
VŠECHNY user-data routery (glucose, insulin, meals, consents, profile, labs,
supplies, …) — každý: A vytvoří data → B je nevidí; B podstrčí user_id A → 404/svá.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import pytest_asyncio

from models.user import User
from utils.security import hash_password

_PW = "IzolaceTest123!"

# ⭐⛔ 404 VS 403 — ROZHODNUTÍ PRO CELOU BRÁNU (2026-09-02)
# --------------------------------------------------------
# Cizí ID v cestě (``/meal-events/{id}``, ``/labs/results/{id}``,
# ``/export/tokens/{id}/revoke``, …) vrací **404, ne 403**, a testy níž to
# takhle i vynucují.
#
# Důvod: ``403`` znamená „tohle existuje, ale tobě to nepatří" — je to
# orákulum na EXISTENCI cizích záznamů. Útočník, který ID projde od 1 nahoru,
# se z rozdílu 403/404 dozví, kolik má kdo dávek inzulínu, kolik lékařských
# dokumentů nahrál a kdy si založil účet. To je samo o sobě únik, i když se
# k obsahu nedostane. ``404`` obě situace („neexistuje" a „není tvoje")
# slévá do jedné odpovědi, takže se ptaním nedá zjistit nic.
#
# ⚠️ Výjimka je AUTORIZAČNÍ BRÁNA nad celou sekcí, kde se rolí nedá nic
# vyzradit o konkrétním záznamu: dohledové ``/api/internal/admin-dashboard``
# vrací 401 bez servisního klíče a 403 přihlášenému ne-adminovi. Tam 403
# neprozrazuje nic než „nejsi admin", což útočník ví i tak.
#
# ⛔ Pravidlo tedy zní: 404 pro cizí ZÁZNAM, 403 pro chybějící ROLI.


@pytest_asyncio.fixture
async def user_a(db) -> User:
    u = User(
        email="user_a@glucobite.local", username="iso_user_a",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def user_b(db) -> User:
    u = User(
        email="user_b@glucobite.local", username="iso_user_b",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, f"login {email} failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.asyncio
async def test_me_identity_isolation(client, user_a, user_b):
    """Každý uživatel vidí přes /auth/me SEBE, ne toho druhého."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.get("/api/v1/auth/me", headers=ha)
    rb = await client.get("/api/v1/auth/me", headers=hb)
    assert ra.status_code == 200 and rb.status_code == 200
    # Text-based (robustní na tvar UserRead): A vidí jen A, B jen B.
    assert user_a.email in ra.text and user_b.email not in ra.text
    assert user_b.email in rb.text and user_a.email not in rb.text


@pytest.mark.asyncio
async def test_me_injection_user_id_query_ignored(client, user_a, user_b):
    """B podstrčí ?user_id=A → MUSÍ dostat SEBE (B), NIKDY A (jádro K2 brány)."""
    hb = await _login(client, user_b.email)
    r = await client.get(f"/api/v1/auth/me?user_id={user_a.id}", headers=hb)
    assert r.status_code == 200
    assert user_b.email in r.text and user_a.email not in r.text


@pytest.mark.asyncio
async def test_me_injection_user_id_body_ignored(client, user_a, user_b):
    """B podstrčí user_id A v těle → identita se bere z JWT, ne z těla."""
    hb = await _login(client, user_b.email)
    # /auth/me je GET; httpx umožní poslat i tělo — server ho MUSÍ ignorovat.
    r = await client.request(
        "GET", "/api/v1/auth/me", headers=hb, json={"user_id": user_a.id},
    )
    assert r.status_code == 200
    assert user_b.email in r.text and user_a.email not in r.text


@pytest.mark.asyncio
async def test_unauthenticated_me_blocked(client):
    """Bez tokenu se k identitě nikdo nedostane (fail-closed)."""
    r = await client.get("/api/v1/auth/me")
    assert r.status_code in (401, 403)


# ── K2 REGISTR POKRYTÍ ───────────────────────────────────────────────────────
#
# ⭐⛔ POZITIVNÍ DETEKCE, NE RUČNÍ SEZNAM (2026-09-02, vlna 3)
# -----------------------------------------------------------
# Původní scaffold porovnával dva RUČNĚ psané seznamy (`_DATA_ROUTERS_TO_COVER`
# vs `_ROUTER_ISOLATION_TESTS`). To je tautologie: kdo přidá nový router, ten
# ho do seznamu nedopíše — a brána mlčky zůstane „zelená". Přesně proto se
# o bráně tvrdilo „26/26 zelená", zatímco reálně pokrývala 15 ze 45 routerů.
#
# Registr se proto porovnává s tím, co je NA DISKU (`backend/routers/*.py`).
# Nový soubor v `routers/` shodí `test_every_router_is_classified` do doby, než
# ho někdo zařadí do jedné ze tří kategorií — a musí u toho napsat důvod.
_ROUTERS_DIR = Path(__file__).resolve().parents[1] / "routers"


def _routers_on_disk() -> set:
    """Modul-jména všech routerů v repu (zdroj pravdy, ne ruční seznam)."""
    return {
        p.stem for p in _ROUTERS_DIR.glob("*.py")
        if not p.stem.startswith("_")
    }


# 1) POKRYTO — router → izolační test(y), které ho REÁLNĚ útočí.
_ROUTER_ISOLATION_TESTS = {
    "auth": [
        "test_me_identity_isolation",
        "test_me_injection_user_id_query_ignored",
        "test_me_injection_user_id_body_ignored",
        "test_unauthenticated_me_blocked",
        "test_device_token_is_refused_on_user_endpoints",
    ],
    "glucose": ["test_glucose_isolation"],
    "insulin": ["test_insulin_dose_isolation_and_idor"],
    "meals": ["test_meals_catalog_isolation_and_idor"],
    "meal_events": ["test_meal_events_isolation_and_idor"],
    "consents": ["test_consents_isolation"],
    "profile": ["test_profile_isolation"],
    "labs": ["test_labs_result_isolation_and_idor"],
    "supplies": ["test_supplies_isolation_and_idor"],
    "notifications": ["test_notifications_log_isolation"],
    "app_events": ["test_app_events_isolation"],
    "pens": ["test_pens_subtype_isolation_independent"],
    "dexcom": ["test_cgm_status_scoped_and_fail_closed", "test_dexcom_connection_leak"],
    "libre": ["test_cgm_status_scoped_and_fail_closed", "test_libre_connection_leak"],
    "garmin": ["test_garmin_isolation"],
    "oura": ["test_oura_isolation"],
    # ── vlna 3 (2026-09-02) ──────────────────────────────────────────────
    "garmin_ciq": [
        "test_garmin_ciq_current_is_scoped_to_the_paired_account",
        "test_garmin_ciq_batch_writes_under_token_owner_not_body_device_id",
        "test_device_token_is_refused_on_user_endpoints",
        "test_garmin_ciq_unpair_kills_only_its_own_token",
        "test_garmin_ciq_pair_poll_refuses_a_foreign_watch",
    ],
    "admin_dashboard": [
        "test_supervision_is_closed_to_a_regular_user",
        "test_patients_ops_leaks_no_health_data_to_a_regular_user",
    ],
    "statistics": ["test_statistics_isolation"],
    "export_report": [
        "test_report_exports_are_isolated",
        "test_report_token_revoke_idor",
    ],
    "data_subject": [
        "test_data_export_isolation_and_injection",
        "test_account_deactivate_hits_only_the_caller",
        "test_account_delete_cannot_be_aimed_at_another_user",
    ],
    "sync": ["test_sync_change_feed_v2_isolation", "test_sync_pull_v1_isolation"],
    # ── vlna 4 (2026-09-09, wearables „co používám") ─────────────────────
    # 🪤 Mapa MUSÍ ukazovat na funkci v TOMHLE modulu (hlídá to
    # `test_mapped_isolation_tests_really_exist`). Odkaz do jiného souboru
    # tady jednou byl a bránu ⛔ shodil — ⭐ a měl, protože „pokrytí" doložené
    # testem, který si tenhle modul neumí ověřit, není doložené pokrytí.
    "data_sources": ["test_data_sources_isolation"],
    "blood_pressure": ["test_simple_crud_routers_isolation_sweep"],
    "health_readings": ["test_simple_crud_routers_isolation_sweep"],
    "app_settings": ["test_simple_crud_routers_isolation_sweep"],
    "meal_categories": ["test_simple_crud_routers_isolation_sweep"],
    # ── F9 darování dat (23. 10. 2026) ───────────────────────────────────
    "donation": ["test_donation_isolace_dvou_uzivatelu_2026_10_23"],
    # ── ⭐ VV-R1 B pozvánky domácnosti (28. 10. 2026) ─────────────────────
    "household": ["test_household_pozvanky_jen_spravce_2026_10_28"],
}

# 2) BEZ UŽIVATELSKÝCH DAT — izolační test nedává smysl. Důvod je povinný.
_ROUTERS_NO_USER_DATA = {
    "foods": "globální veřejný katalog potravin (PublicFood nemá user_id), čtení bez auth záměrně",
    "version_info": "vrací jen konstanty z .env (force-update), žádný dotaz do DB",
    # ⭐ U14 / E6 (18. 10. 2026): kontakt pro Nastavení → Kontakt.
    "app_kontakt": "vrací jen SUPPORT_CONTACT_EMAIL z konfigurace serveru (pro všechny stejný), žádný dotaz do DB; auth jen get_current_user",
    # ⭐ 17. 11. 2026: zásady ochrany osobních údajů ze serveru (veřejné).
    "app_privacy": "vrací jen texty zásad ze souborů contracts/privacy + správce z konfigurace serveru (pro všechny stejné), žádný dotaz do DB, bez auth záměrně (čte se před přihlášením)",
    # ⭐ P3 RUN9b (10. 11. 2026): vyšla nová verze serveru (stav z paměti procesu).
    "server_update": "vrací jen stav kontroly veřejného seznamu vydání (pro všechny stejný, z paměti procesu), žádný dotaz do DB; auth jen get_current_user",
    "password_reset": "identita se odvozuje z hashe tokenu, ne z requestu; enumerace potlačená",
    "crash_report": "nic z DB nečte; identita volitelná (consent), payload se jen sanitizuje",
    "model_shadow": "interní, X-API-Key + natvrdo SHADOW_USER_ID — z requestu se identita vzít nedá",
    "report_html": "capability URL /report/{token}: token_hash + expirace + revokace, fail-closed 404",
    "monitor_heartbeat": "jen zápis heartbeatu pod current_user.id, nic nečte zpět",
}

# 3) ZATÍM NEPOKRYTO plným A/B útokem — kryje je jen fail-closed sweep
#    (`test_every_user_data_endpoint_is_fail_closed`). ⛔ RATCHET níž tenhle
#    seznam nesmí nechat narůst: nový router sem přidat NEJDE.
_ROUTERS_PENDING_FULL_ATTACK = {
    "alerts": "GET /alerts/proactive — scoped čtením kódu, plný A/B test chybí",
    "app_errors": "diagnostika chyb (opt-in); repo `summary(user_id=None)` je fail-open default",
    "bolus_calculator": "/meal-history/{meal_id} + /suggest — scoped čtením kódu",
    "export": "GET /export/meal-events za feature flagem enable_export",
    "health_connect": "/health-connect/daily/{date} — scoped čtením kódu",
    "iob": "/iob/timeline + /recalculate — scoped čtením kódu",
    "meal_events_since": "GET /meal-events/since — delta feed, scoped čtením kódu",
    "pen_configs": "/pens/configs/{pen_id} — scoped čtením kódu",
    "post_meal_alerts": "/post-meal-alerts/{meal_event_id}/seen — scoped čtením kódu",
    "rescue": "léčba hypo — /rescue/list, /rescue/items, /rescue/{id}",
    "sensor_sessions": "/sensors/sessions/{client_session_id}",
    "wearables": "GET /wearables/daily — agregace z Garmin/Oura",
}

#: Strop pro kategorii 3. ⛔ Nezvyšovat — jediný povolený směr je dolů.
_MAX_PENDING = 12


def test_every_router_is_classified():
    """⭐ Brána se hlídá sama: KAŽDÝ soubor v ``backend/routers/`` musí být
    zařazený — buď má izolační test, nebo je doložené, že žádná uživatelská
    data nemá, nebo je na jmenném seznamu nedodělků (který nesmí růst).

    ⛔ Nový router bez zařazení = ČERVENÁ brána. Tohle je ta „pozitivní
    detekce": neptáme se, jestli něco selhalo, ale jestli je všechno pokryté.
    """
    covered = set(_ROUTER_ISOLATION_TESTS)
    classified = covered | set(_ROUTERS_NO_USER_DATA) | set(_ROUTERS_PENDING_FULL_ATTACK)
    on_disk = _routers_on_disk()

    unclassified = sorted(on_disk - classified)
    assert not unclassified, (
        "NOVÝ ROUTER BEZ IZOLAČNÍHO TESTU: " + ", ".join(unclassified) + ". "
        "Doplň útočný test a zapiš ho do _ROUTER_ISOLATION_TESTS, nebo (jen "
        "když opravdu nemá uživatelská data) do _ROUTERS_NO_USER_DATA i s důvodem."
    )
    stale = sorted(classified - on_disk)
    assert not stale, f"registr mluví o routerech, které v repu nejsou: {stale}"

    overlap = sorted(covered & set(_ROUTERS_PENDING_FULL_ATTACK))
    assert not overlap, f"router je současně pokrytý i nedodělaný: {overlap}"

    assert len(_ROUTERS_PENDING_FULL_ATTACK) <= _MAX_PENDING, (
        "seznam nepokrytých routerů NARŮSTÁ — jediný povolený směr je dolů "
        f"({len(_ROUTERS_PENDING_FULL_ATTACK)} > {_MAX_PENDING})"
    )


def test_mapped_isolation_tests_really_exist():
    """Mapa v registru musí ukazovat na FUNKCE, které v tomhle modulu opravdu
    jsou. Bez toho by šlo pokrytí „doplnit" přepsáním slovníku."""
    mod = globals()
    missing = [
        f"{router} → {name}"
        for router, names in _ROUTER_ISOLATION_TESTS.items()
        for name in names
        if not callable(mod.get(name))
    ]
    assert not missing, "mapované izolační testy neexistují: " + "; ".join(missing)


def test_no_router_is_classified_twice():
    """Router smí být právě v jedné kategorii — jinak by se dal „pokrýt"
    zapsáním do dvou seznamů zároveň."""
    dupes = sorted(
        set(_ROUTERS_NO_USER_DATA) & (
            set(_ROUTER_ISOLATION_TESTS) | set(_ROUTERS_PENDING_FULL_ATTACK)
        )
    )
    assert not dupes, f"router zařazený dvakrát: {dupes}"


@pytest.fixture(autouse=True)
def _reset_rate_limit(monkeypatch):
    """Vyčisti in-process rate-limit bucket před každým testem (login limit 5/min/IP).

    ⚠️ Limiter se sám vypíná v ``ENVIRONMENT=test``, ale spoléhat se na to
    nesmíme: párovací tok v ``_pair_watch`` dělá 4 volání se čtyřmi různými
    kbelíky (a lookup+confirm sdílí per-uživatelský), takže kdo pustí pytest
    bez té proměnné, dostal by záhadné 429 místo izolačního nálezu.

    ⭐ 2026-09-03: totéž teď dělá ``tests/conftest.py::_rate_limit_isolated``
    pro CELOU sadu — přesně proto, že na tuhle past narazil i soubor
    ``test_sync_change_feed_v2_*``, který vlastní fixturu neměl (12× ERROR
    „Login failed: Too many requests"). Tenhle lokální pás zůstává jako
    kšandy; kdyby se ten globální někdy odstranil, izolační brána nesmí
    zezelenat ani zčervenat kvůli rate limitu.
    """
    from middleware import rate_limit
    monkeypatch.setattr(rate_limit, "_ENABLED", False)
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


@pytest.fixture(autouse=True)
def _reset_window_stats_cache():
    """⚠️ ``cgm_window_stats`` má 60s cache ŽIVOU PO CELÝ PROCES.

    Klíč obsahuje ``user_id``, takže cross-user únik přes ni nehrozí (a testy
    níž to i ověřují výsledkem). Zůstává ale riziko, že by test dostal
    odpověď spočítanou v testu předchozím — a izolační brána musí měřit
    dnešní stav, ne loňský snímek.
    """
    from services import cgm_window_stats
    cgm_window_stats.clear_cache()
    yield
    cgm_window_stats.clear_cache()


# ── K2.1: core data-routery — izolace + IDOR (útočné testy) ──────────────

@pytest.mark.asyncio
async def test_glucose_isolation(client, user_a, user_b):
    """A vloží CGM čtení → B ho NEVIDÍ ve svém listu."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    reading = {
        "value": 6.1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "manual",
        "idempotency_key": str(uuid.uuid4()),
    }
    ra = await client.post("/api/v1/glucose/readings/", headers=ha, json={"readings": [reading]})
    assert ra.status_code == 201, ra.text
    la = await client.get("/api/v1/glucose/readings/", headers=ha)
    assert la.status_code == 200 and len(la.json()["items"]) >= 1   # A vidí své
    lb = await client.get("/api/v1/glucose/readings/", headers=hb)
    assert lb.status_code == 200 and lb.json()["items"] == []        # B nevidí nic z A


@pytest.mark.asyncio
async def test_meal_events_isolation_and_idor(client, user_a, user_b):
    """A zaloguje jídlo → B ho nevidí v listu ANI přes GET /{id} (IDOR → 404)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    mev = {
        "meal_name_override": "TestJidlo",
        "timestamp": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        "portion_value": 1.0,
        "portion_unit": "porce",
    }
    ra = await client.post("/api/v1/meal-events/", headers=ha, json=mev)
    assert ra.status_code == 201, ra.text
    event_id = ra.json()["id"]
    lb = await client.get("/api/v1/meal-events/", headers=hb)
    assert lb.status_code == 200 and lb.json()["total"] == 0         # B nevidí v listu
    gb = await client.get(f"/api/v1/meal-events/{event_id}", headers=hb)
    assert gb.status_code == 404                                     # IDOR → 404
    ga = await client.get(f"/api/v1/meal-events/{event_id}", headers=ha)
    assert ga.status_code == 200                                     # A svůj vidí


@pytest.mark.asyncio
async def test_profile_isolation(client, user_a, user_b):
    """A vyplní profil (váha) → B tu hodnotu ve svém profilu NEVIDÍ."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    pa = await client.put("/api/v1/profile", headers=ha, json={"weight_kg": 88.0})
    assert pa.status_code == 200, pa.text
    ga = await client.get("/api/v1/profile", headers=ha)
    assert "88" in ga.text                                           # A má svou váhu
    gb = await client.get("/api/v1/profile", headers=hb)
    assert "88" not in gb.text                                       # B má vlastní (prázdný) profil


# ── K2.2: zbylé user-data routery — izolace + IDOR (útočné testy) ─────────

@pytest.mark.asyncio
async def test_insulin_dose_isolation_and_idor(client, user_a, user_b):
    """A zaloguje dávku → B ji nevidí v listu ANI ji nemůže editovat (PATCH → 404)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    dose = {
        "amount": 5.0,
        "insulin_type": "rapid",
        "insulin_name": "NovoRapid",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "manual",
        "idempotency_key": str(uuid.uuid4()),
    }
    ra = await client.post("/api/v1/insulin/doses/", headers=ha, json={"doses": [dose]})
    assert ra.status_code == 201 and ra.json()["accepted_count"] == 1, ra.text
    la = await client.get("/api/v1/insulin/doses/", headers=ha)
    assert la.status_code == 200 and len(la.json()["items"]) >= 1
    dose_id = la.json()["items"][0]["id"]
    lb = await client.get("/api/v1/insulin/doses/", headers=hb)
    assert lb.status_code == 200 and lb.json()["items"] == []            # B nevidí dávku A
    pb = await client.patch(f"/api/v1/insulin/doses/{dose_id}", headers=hb, json={"amount": 9.0})
    assert pb.status_code == 404                                          # IDOR edit → 404


@pytest.mark.asyncio
async def test_labs_result_isolation_and_idor(client, user_a, user_b):
    """A zadá lab hodnotu → B ji nevidí v listu ANI ji nemůže editovat (PATCH → 404)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    lab = {
        "test_code": "hba1c_ifcc",
        "value": 52.0,
        "unit": "mmol/mol",
        "taken_at": datetime.now(timezone.utc).isoformat(),
    }
    ra = await client.post("/api/v1/labs/results", headers=ha, json=lab)
    assert ra.status_code == 201, ra.text
    result_id = ra.json()["id"]
    lb = await client.get("/api/v1/labs/results", headers=hb)
    assert lb.status_code == 200 and lb.json() == []                     # B nevidí lab A
    pb = await client.patch(f"/api/v1/labs/results/{result_id}", headers=hb, json={"value": 99.0})
    assert pb.status_code == 404                                          # IDOR edit → 404


@pytest.mark.asyncio
async def test_supplies_isolation_and_idor(client, user_a, user_b):
    """A vytvoří zásobu → B ji nevidí v listu ANI ji nemůže odečíst (consume → 404)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.post("/api/v1/supplies", headers=ha, json={"kind": "sensor", "quantity": 3})
    assert ra.status_code == 201, ra.text
    supply_id = ra.json()["id"]
    lb = await client.get("/api/v1/supplies", headers=hb)
    assert lb.status_code == 200 and lb.json() == []                     # B nevidí zásobu A
    cb = await client.post(f"/api/v1/supplies/{supply_id}/consume", headers=hb)
    assert cb.status_code == 404                                          # IDOR mutace → 404


@pytest.mark.asyncio
async def test_notifications_log_isolation(client, user_a, user_b):
    """A zaloguje notifikaci → B ji nevidí ve svém logu."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.post(
        "/api/v1/notifications/log", headers=ha,
        json={"type": "hypo_alert", "cgm_value": 3.5},
    )
    assert ra.status_code == 201, ra.text
    lb = await client.get("/api/v1/notifications/log", headers=hb)
    assert lb.status_code == 200 and lb.json() == []                     # B nevidí notifikaci A


@pytest.mark.asyncio
async def test_pens_subtype_isolation_independent(client, user_a, user_b):
    """A namapuje pero → B ho nevidí; B může mít STEJNÝ název nezávisle (A se nepřepíše)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.put("/api/v1/pens/subtypes/PeroTest", headers=ha, json={"insulin_subtype": "novorapid"})
    assert ra.status_code == 200, ra.text
    lb = await client.get("/api/v1/pens/subtypes", headers=hb)
    assert lb.status_code == 200 and lb.json() == []                     # B nevidí mapování A
    # B si založí STEJNÝ název s jiným subtype → nesmí přepsat řádek A.
    rb = await client.put("/api/v1/pens/subtypes/PeroTest", headers=hb, json={"insulin_subtype": "fiasp"})
    assert rb.status_code == 200
    la = await client.get("/api/v1/pens/subtypes", headers=ha)
    assert la.status_code == 200
    a_map = {r["insulin_name"]: r["insulin_subtype"] for r in la.json()}
    assert a_map.get("PeroTest") == "novorapid"                          # A stále své (B nepřepsal)


@pytest.mark.asyncio
async def test_cgm_status_scoped_and_fail_closed(client, user_b):
    """CGM (Dexcom/Libre) status: bez tokenu 401 (fail-closed) + s tokenem vlastní stav.

    Pozn.: naplnit reálné *připojení* (creds) vyžaduje mock externího Share/LLU
    klienta — creds se ale NIKDY nevrací (status jen ``connected:bool``), takže
    únik dat je nízké riziko. Plné cross-user connection leak → follow-up.
    """
    hb = await _login(client, user_b.email)
    for path in ("/api/v1/dexcom/status", "/api/v1/libre/status"):
        anon = await client.get(path)
        assert anon.status_code in (401, 403), f"{path} musí být fail-closed"
        r = await client.get(path, headers=hb)
        assert r.status_code == 200 and r.json().get("connected") is False


# ── K2 dokončení: zbylé user-data routery + plný connection leak ─────────

@pytest.mark.asyncio
async def test_meals_catalog_isolation_and_idor(client, user_a, user_b):
    """A si založí jídlo v katalogu → B ho nevidí v listu ANI přes GET /{id} (IDOR → 404)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.post(
        "/api/v1/meals/", headers=ha, json={"name": "Rohlik", "key": "rohlik"},
    )
    assert ra.status_code == 201, ra.text
    meal_id = ra.json()["id"]
    lb = await client.get("/api/v1/meals/", headers=hb)
    assert lb.status_code == 200 and lb.json()["total"] == 0         # B nevidí jídlo A
    gb = await client.get(f"/api/v1/meals/{meal_id}", headers=hb)
    assert gb.status_code == 404                                     # IDOR → 404
    ga = await client.get(f"/api/v1/meals/{meal_id}", headers=ha)
    assert ga.status_code == 200                                     # A své vidí


@pytest.mark.asyncio
async def test_consents_isolation(client, user_a, user_b):
    """A udělí souhlas → B ho ve svých NEVIDÍ (default 'revoked'); injekce user_id A neovlivní A."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.post(
        "/api/v1/consents", headers=ha, json={"purpose": "model_training"},
    )
    assert ra.status_code in (200, 201), ra.text
    ga = await client.get("/api/v1/consents", headers=ha)
    a_map = {c["purpose"]: c["status"] for c in ga.json()["consents"]}
    assert a_map.get("model_training") == "granted"                  # A svůj grant vidí
    gb = await client.get("/api/v1/consents", headers=hb)
    b_map = {c["purpose"]: c["status"] for c in gb.json()["consents"]}
    assert b_map.get("model_training") == "revoked"                  # B grant A NEVIDÍ
    # Injection: B podstrčí user_id A v těle → NESMÍ ovlivnit A (scoping z tokenu).
    await client.post(
        "/api/v1/consents", headers=hb,
        json={"purpose": "care_analytics", "user_id": user_a.id},
    )
    ga2 = await client.get("/api/v1/consents", headers=ha)
    a_map2 = {c["purpose"]: c["status"] for c in ga2.json()["consents"]}
    assert a_map2.get("care_analytics") == "revoked"                 # A netknut injekcí B


@pytest.mark.asyncio
async def test_app_events_isolation(client, user_a, user_b):
    """A zaloguje app-event → B ho NEVIDÍ ve svém logu (token-scoping, ne z requestu)."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ev = {
        "event_type": "screen_view",
        "event_ts": datetime.now(timezone.utc).isoformat(),
        "idempotency_key": f"evt-{uuid.uuid4()}",
    }
    ra = await client.post("/api/v1/app-events", headers=ha, json={"events": [ev]})
    assert ra.status_code == 201 and ra.json()["accepted_count"] == 1, ra.text
    lb = await client.get("/api/v1/app-events", headers=hb)
    assert lb.status_code == 200 and lb.json()["items"] == []        # B nevidí event A
    la = await client.get("/api/v1/app-events", headers=ha)
    assert la.status_code == 200 and len(la.json()["items"]) >= 1    # A svůj vidí


@pytest.mark.asyncio
async def test_garmin_isolation(client, db, user_a, user_b):
    """A má připojený Garmin (řádek vložen přímo do DB) → B ve svém /status vidí
    connected:false + data 404. Přímý insert = čistší než mock externího klienta."""
    from models.garmin_connection import GarminConnection
    db.add(GarminConnection(
        user_id=user_a.id, garmin_email="a@ex.com", garmin_token_json="dummy",
    ))
    await db.flush()
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    anon = await client.get("/api/v1/garmin/status")
    assert anon.status_code in (401, 403)                            # fail-closed
    ra = await client.get("/api/v1/garmin/status", headers=ha)
    assert ra.status_code == 200 and ra.json().get("connected") is True    # A připojen
    rb = await client.get("/api/v1/garmin/status", headers=hb)
    assert rb.status_code == 200 and rb.json().get("connected") is False   # B nevidí připojení A
    dd = await client.get("/api/v1/garmin/daily-data", headers=hb)
    assert dd.status_code == 404                                     # B žádná data z A


@pytest.mark.asyncio
async def test_oura_isolation(client, db, user_a, user_b):
    """A má Oura token (vložen přímo do DB) → B ve svém /status vidí connected:false."""
    from models.oura_token import OuraToken
    db.add(OuraToken(
        user_id=user_a.id, access_token="x", refresh_token="y",
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    ))
    await db.flush()
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    anon = await client.get("/api/v1/oura/status")
    assert anon.status_code in (401, 403)                            # fail-closed
    ra = await client.get("/api/v1/oura/status", headers=ha)
    assert ra.status_code == 200 and ra.json().get("connected") is True    # A připojen
    rb = await client.get("/api/v1/oura/status", headers=hb)
    assert rb.status_code == 200 and rb.json().get("connected") is False   # B nevidí token A


@pytest.mark.asyncio
async def test_data_sources_isolation(client, db, user_a, user_b):
    """A si nastaví „Garmin nepoužívám" → B to ⛔ nevidí a ⛔ nepřepíše.

    ⭐ Proč to tu je (2026-09-09, vlna wearables): `user_data_sources` drží
    VOLBU uživatele, ⛔ ne měření. Únik by nebyl zdravotní data, ⚠️ ale byl by
    to únik chování („tenhle člověk má hodinky") a hlavně by šlo cizímu účtu
    **vypnout hlídání** jeho zdrojů — tedy umlčet jeho upozornění.

    🪤 Test se ⛔ nespokojí s tělem odpovědi. `PUT` je UPSERT na
    `(user_id, source_key)`, takže chyba v scope by se projevila až v DB —
    ⭐ proto se na konci čtou skutečné řádky a kontroluje se jejich `user_id`.
    """
    # ⚠️ Lokální import `select` je konvence tohohle modulu (jinde v souboru
    # taky) — modul si na úrovni souboru SQLAlchemy netahá.
    from sqlalchemy import select as _select

    from models.user_data_source import UserDataSource

    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)

    anon = await client.get("/api/v1/data-sources")
    assert anon.status_code in (401, 403)                             # fail-closed

    # A si vypne Garmin.
    pa = await client.put("/api/v1/data-sources", headers=ha,
                          json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert pa.status_code == 200
    ga = {s["key"]: s["intent"] for s in pa.json()["sources"]}
    assert ga["garmin"] == "dont_use"                                 # A si to nastavil

    # B vidí SVŮJ stav — ⛔ nedotčený. `is None` schválně: „nevyjádřil se"
    # ⛔ NENÍ totéž co „řekl používám".
    rb = await client.get("/api/v1/data-sources", headers=hb)
    assert rb.status_code == 200
    gb = {s["key"]: s["intent"] for s in rb.json()["sources"]}
    assert gb["garmin"] is None                                       # B nevidí volbu A

    # B zapíše svoji volbu — ⛔ nesmí přepsat řádek A.
    pb = await client.put("/api/v1/data-sources", headers=hb,
                          json={"sources": [{"key": "garmin", "intent": "use"}]})
    assert pb.status_code == 200

    ra2 = await client.get("/api/v1/data-sources", headers=ha)
    ga2 = {s["key"]: s["intent"] for s in ra2.json()["sources"]}
    assert ga2["garmin"] == "dont_use"                                # A pořád vypnuto

    # ⭐ A teď totéž na skutečných řádcích, ⛔ ne jen na odpovědi.
    rows = (await db.execute(
        _select(UserDataSource).where(UserDataSource.source_key == "garmin")
    )).scalars().all()
    by_user = {r.user_id: r.intent for r in rows}
    assert by_user.get(user_a.id) == "dont_use"
    assert by_user.get(user_b.id) == "use"
    assert len(rows) == 2                                             # ⛔ žádný cizí řádek


@pytest.mark.asyncio
async def test_dexcom_connection_leak(client, db, user_a, user_b):
    """A má Dexcom připojení (řádek vložen přímo) → B ve svém /status vidí connected:false.
    Rozšiřuje status test na PLNÝ connection leak (follow-up z původního komentáře)."""
    from models.dexcom_connection import DexcomConnection
    db.add(DexcomConnection(user_id=user_a.id, enc_username="x", enc_password="y"))
    await db.flush()
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.get("/api/v1/dexcom/status", headers=ha)
    assert ra.status_code == 200 and ra.json().get("connected") is True    # A připojen
    rb = await client.get("/api/v1/dexcom/status", headers=hb)
    assert rb.status_code == 200 and rb.json().get("connected") is False   # B nevidí připojení A


@pytest.mark.asyncio
async def test_libre_connection_leak(client, db, user_a, user_b):
    """A má Libre připojení (řádek vložen přímo; POZOR sloupec enc_email) → B /status
    connected:false. Plný connection leak (follow-up z původního komentáře)."""
    from models.libre_connection import LibreConnection
    db.add(LibreConnection(user_id=user_a.id, enc_email="x", enc_password="y"))
    await db.flush()
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ra = await client.get("/api/v1/libre/status", headers=ha)
    assert ra.status_code == 200 and ra.json().get("connected") is True    # A připojen
    rb = await client.get("/api/v1/libre/status", headers=hb)
    assert rb.status_code == 200 and rb.json().get("connected") is False   # B nevidí připojení A


# ═════════════════════════════════════════════════════════════════════════════
#  K2 VLNA 3 (2026-09-02) — cesty, které brána do teď NEHLÍDALA
#
#  Kontext: appku dostal první externí tester, takže v DB jsou od téhle chvíle
#  data DVOU lidí. Do vlny 3 brána pokrývala 15 ze 45 routerů a NEŠAHALA na
#  čtyři nejnetypičtější cesty k datům:
#    1. Garmin CIQ — autentizace DEVICE tokenem, ne uživatelským,
#    2. dohled /patients — servisní identita vidí VŠECHNY pacienty záměrně,
#    3. report / statistiky / CSV — agregace nad ``user_id``,
#    4. data_subject — export a smazání účtu (nejhorší možný únik).
#  Change-feed v2 měl testy, ale MIMO bránu; tady se přitahuje pod ni.
# ═════════════════════════════════════════════════════════════════════════════

_SVC_KEY = "test-k2-dashboard-service-key-9f2a"


@pytest_asyncio.fixture
async def user_admin(db) -> User:
    """Admin (dohled). Jen kvůli tomu, aby šlo ověřit, že 401/403 u běžného
    uživatele NENÍ tím, že by dohled nefungoval vůbec."""
    u = User(
        email="admin_iso@glucobite.local", username="iso_admin",
        hashed_password=hash_password(_PW), is_active=True, is_admin=True,
    )
    db.add(u)
    await db.flush()
    return u


async def _cgm_row(db, user_id: int, *, value: float, minutes_ago: int = 3):
    """Vloží ČERSTVÉ SENZOROVÉ čtení přímo do DB.

    ⚠️ ZÁMĚRNĚ ne přes API a ZÁMĚRNĚ ne ``source="manual"``:
    ``list_recent_for_arbitration`` (ta samá cesta, kterou jede dashboard
    i hodinky) ruční zadání a kalibrace vyhazuje, takže manuální hodnota by
    se do ``/garmin-ciq/current`` nikdy nedostala a test by „prošel" i při
    úplně rozbité izolaci.
    """
    from models.glucose_reading import GlucoseReading
    row = GlucoseReading(
        user_id=user_id,
        value=value,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
        source="dexcom_g7",
        is_calibration=False,
        is_deleted=False,
        idempotency_key=str(uuid.uuid4()),
    )
    db.add(row)
    await db.flush()
    return row


async def _pair_watch(client, headers: dict, device_id: str, model: str = "venusq2") -> dict:
    """Celé OTOČENÉ párování přes HTTP → hlavička s DEVICE tokenem.

    Průběh je schválně ten skutečný (hodinky zobrazí kód → appka ho opíše →
    uživatel potvrdí → hodinky si vyzvednou token), ne zkratka přes
    ``create_access_token``. Podvržený token by testoval jen podpis; tohle
    testuje CELOU cestu, po které se device token opravdu rodí.
    """
    init = await client.post(
        "/api/v1/garmin-ciq/pair-init",
        json={"device_id": device_id, "device_model": model},
    )
    assert init.status_code == 200, init.text
    code = init.json()["code"]
    look = await client.post(
        "/api/v1/garmin-ciq/pair-lookup", headers=headers, json={"code": code},
    )
    assert look.status_code == 200, look.text
    conf = await client.post(
        "/api/v1/garmin-ciq/pair-confirm", headers=headers,
        json={"code": code, "pairing_id": look.json()["pairing_id"]},
    )
    assert conf.status_code == 200, conf.text
    poll = await client.post(
        "/api/v1/garmin-ciq/pair-poll",
        json={"device_id": device_id, "code": code},
    )
    assert poll.status_code == 200, poll.text
    token = poll.json()["device_token"]
    return {"Authorization": f"Bearer {token}"}


# ── 1. GARMIN CIQ — autentizace DEVICE tokenem ───────────────────────────────

@pytest.mark.asyncio
async def test_garmin_ciq_current_is_scoped_to_the_paired_account(
    client, db, user_a, user_b
):
    """⭐ MŮŽOU HODINKY UŽIVATELE B UKÁZAT GLYKÉMII UŽIVATELE A?

    Nejnetypičtější cesta k datům v celé aplikaci: ``/garmin-ciq/current``
    neběží na uživatelském JWT, ale na 365denním DEVICE tokenu. Kdyby si
    identitu bral odjinud než z tokenu, měl by cizí člověk na zápěstí cizí
    glykémii — a ještě by podle ní jednal.
    """
    await _cgm_row(db, user_a.id, value=7.7)          # ⚠️ jen A má CGM data
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    dev_a = await _pair_watch(client, ha, "ciq-aaaa1111")
    dev_b = await _pair_watch(client, hb, "ciq-bbbb2222")

    ra = await client.get("/api/v1/garmin-ciq/current", headers=dev_a)
    assert ra.status_code == 200, ra.text
    assert ra.json()["glucose"] == pytest.approx(7.7, abs=0.05)   # A vidí svou

    rb = await client.get("/api/v1/garmin-ciq/current", headers=dev_b)
    # ⛔ 204 = „není co ukázat" (hodinky nakreslí pomlčku). Cokoli jiného než
    # 204 je nález: B žádná CGM data nemá, takže číslo může být jen cizí.
    assert rb.status_code == 204, rb.text
    assert "7.7" not in rb.text

    # Bez tokenu se k displeji nedostane nikdo (fail-closed).
    anon = await client.get("/api/v1/garmin-ciq/current")
    assert anon.status_code in (401, 403)


@pytest.mark.asyncio
async def test_garmin_ciq_batch_writes_under_token_owner_not_body_device_id(
    client, db, user_a, user_b
):
    """⭐ Hodinky B pošlou dávku a v TĚLE podstrčí ``device_id`` hodinek A.

    ``/batch`` bere ``user_id`` z tokenu a ``device_id`` z jeho claimů
    (``_resolve_device_id``) — tělo se má ignorovat. Kdyby se věřilo tělu,
    dala by se cizímu člověku zapsat data do jeho řady (a rozhodit mu kurzor,
    takže by přišel o vlastní).
    """
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    # ⭐ `_dev_a` se dál ⛔ NEPOUŽÍVÁ — voláme to kvůli VEDLEJŠÍMU ÚČINKU:
    # hodinky `ciq-aaaa1111` musí být opravdu spárované s účtem A, jinak by
    # test níž neprokázal nic (⛔ zápis by selhal na „neznámé zařízení",
    # ⛔ ne na izolaci účtů — a vypadalo by to stejně zeleně).
    # Podtržítko říká ruffu i člověku, že je to ZÁMĚR, ⛔ ne zapomenutá proměnná.
    _dev_a = await _pair_watch(client, ha, "ciq-aaaa1111")
    dev_b = await _pair_watch(client, hb, "ciq-bbbb2222")

    ts = int((datetime.now(timezone.utc) - timedelta(minutes=2)).timestamp())
    r = await client.post(
        "/api/v1/garmin-ciq/batch", headers=dev_b,
        json={"device_id": "ciq-aaaa1111", "metrics": {"heart_rate": [[ts, 77]]}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["accepted"] == 1

    # B svůj tep vidí…
    lb = await client.get("/api/v1/garmin-ciq/latest", headers=hb)
    assert lb.status_code == 200 and lb.json().get("heart_rate") == 77
    # …a A nemá NIC, i když se dávka tvářila jako z jeho hodinek.
    la = await client.get("/api/v1/garmin-ciq/latest", headers=ha)
    assert la.status_code == 404, la.text

    # Kontrola i na úrovni tabulky — ať se nespoléhá jen na tvar odpovědi.
    from sqlalchemy import select as _select
    from models.garmin_ciq_sample import GarminCiqSample
    owners = (await db.execute(
        _select(GarminCiqSample.user_id).where(GarminCiqSample.metric == "heart_rate")
    )).scalars().all()
    assert set(owners) == {user_b.id}, f"vzorek spadl pod cizí účet: {owners}"

    # Nepřihlášené hodinky nezapíšou nic.
    anon = await client.post(
        "/api/v1/garmin-ciq/batch", json={"metrics": {"heart_rate": [[ts, 60]]}},
    )
    assert anon.status_code in (401, 403)


@pytest.mark.asyncio
async def test_device_token_is_refused_on_user_endpoints(client, db, user_a):
    """⛔ Device token (platnost 365 dní, leží v hodinkách) NESMÍ fungovat jako
    plnohodnotné přihlášení.

    Kdyby fungoval, znamenala by ztráta hodinek roční přístup ke všem datům —
    včetně exportu. Scope-check je v ``AuthService.get_current_user_from_token``
    (claim ``device_type`` + ``allow_device_token``); tenhle test ho ověřuje
    zvenčí, na skutečných cestách.
    """
    await _cgm_row(db, user_a.id, value=6.4)
    ha = await _login(client, user_a.email)
    dev_a = await _pair_watch(client, ha, "ciq-aaaa1111")

    for path in (
        "/api/v1/auth/me",
        "/api/v1/glucose/readings/",
        "/api/v1/garmin-ciq/latest",
        "/api/v1/garmin-ciq/history",
        "/api/v1/export/csv/cgm",
        "/api/v1/data/export?format=json",
        "/api/v1/statistics/cgm-stats",
        "/api/v1/sync/pull/v2",
    ):
        r = await client.get(path, headers=dev_a)
        assert r.status_code == 401, f"{path} pustil DEVICE token dovnitř ({r.status_code})"
        assert "6.4" not in r.text


@pytest.mark.asyncio
async def test_garmin_ciq_unpair_kills_only_its_own_token(client, user_a, user_b):
    """Hodinky umí odvolat SVŮJ token. ⛔ Nesmí tím shodit cizí zařízení —
    ``jti`` se bere z ověřeného tokenu, ne z těla."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    dev_a = await _pair_watch(client, ha, "ciq-aaaa1111")
    dev_b = await _pair_watch(client, hb, "ciq-bbbb2222")

    out = await client.post("/api/v1/garmin-ciq/unpair", headers=dev_a)
    assert out.status_code == 200 and out.json()["revoked"] is True

    # A: token je mrtvý (opakované volání = 401, pro hodinky totéž co úspěch).
    again = await client.post("/api/v1/garmin-ciq/unpair", headers=dev_a)
    assert again.status_code == 401
    # B: cizí odpárování jeho hodinek nezabilo.
    ts = int(datetime.now(timezone.utc).timestamp())
    still = await client.post(
        "/api/v1/garmin-ciq/batch", headers=dev_b,
        json={"metrics": {"heart_rate": [[ts, 70]]}},
    )
    assert still.status_code == 200, still.text


@pytest.mark.asyncio
async def test_garmin_ciq_pair_poll_refuses_a_foreign_watch(client, user_a):
    """⭐ Kód potvrdil uživatel A pro SVÉ hodinky — jiné zařízení si na něj
    token vyzvednout nesmí (jinak by stačilo odkoukat 8 znaků z displeje)."""
    ha = await _login(client, user_a.email)
    init = await client.post(
        "/api/v1/garmin-ciq/pair-init",
        json={"device_id": "ciq-aaaa1111", "device_model": "venusq2"},
    )
    assert init.status_code == 200, init.text
    code = init.json()["code"]
    look = await client.post(
        "/api/v1/garmin-ciq/pair-lookup", headers=ha, json={"code": code})
    assert look.status_code == 200, look.text
    # ⛔ Z lookupu nesmí ven ID instalace cizích hodinek.
    assert "ciq-aaaa1111" not in look.text
    conf = await client.post(
        "/api/v1/garmin-ciq/pair-confirm", headers=ha,
        json={"code": code, "pairing_id": look.json()["pairing_id"]},
    )
    assert conf.status_code == 200, conf.text

    thief = await client.post(
        "/api/v1/garmin-ciq/pair-poll",
        json={"device_id": "ciq-zzzz9999", "code": code},
    )
    assert thief.status_code == 400, thief.text          # ⛔ ne 202, ne token
    assert "device_token" not in thief.text

    # Legitimní hodinky si token pořád vyzvednou (kód se cizím pokusem nespálil).
    ok = await client.post(
        "/api/v1/garmin-ciq/pair-poll",
        json={"device_id": "ciq-aaaa1111", "code": code},
    )
    assert ok.status_code == 200 and "device_token" in ok.json()


# ── 2. DOHLED /patients — servisní identita vidí všechny záměrně ─────────────

#: Dohledové cesty, které z principu vidí VŠECHNY pacienty. Jediné, co mezi
#: nimi a daty testera stojí, je ``require_service_and_admin``.
_SUPERVISION_PATHS = (
    "/api/internal/admin-dashboard/v1/overview",
    "/api/internal/admin-dashboard/v1/system",
    "/api/internal/admin-dashboard/v1/system/ingest-health",
    "/api/internal/admin-dashboard/v1/accounts-consents",
    "/api/internal/admin-dashboard/v1/study/summary",
    "/api/internal/admin-dashboard/v1/patients/ops",
    "/api/internal/admin-dashboard/v1/errors/top",
    "/api/internal/admin-dashboard/v1/model-a/status",
    "/api/internal/admin-dashboard/v1/history/accounts",
    # U7-7 (15. 10. 2026): stránka dohledu „Potraviny: co lidé nenajdou".
    "/api/internal/admin-dashboard/v1/foods/not-found",
)


@pytest.mark.asyncio
async def test_supervision_is_closed_to_a_regular_user(
    client, db, user_a, user_admin, monkeypatch
):
    """⭐ Běžný uživatel se do dohledu nedostane — ani bez klíče, ani s ním.

    ⚠️ Tady je 403 SPRÁVNĚ (na rozdíl od cizího záznamu, kde patří 404):
    „nejsi admin" neprozrazuje nic o žádném konkrétním pacientovi. Viz
    rozhodnutí 404 vs 403 v hlavičce souboru.
    """
    from config import settings
    monkeypatch.setattr(settings, "admin_dashboard_service_key", _SVC_KEY)
    ha = await _login(client, user_a.email)
    hadm = await _login(client, user_admin.email)
    svc = {"X-Dashboard-Service-Key": _SVC_KEY}

    for path in _SUPERVISION_PATHS:
        anon = await client.get(path)
        assert anon.status_code == 401, f"{path} bez ničeho → {anon.status_code}"
        no_key = await client.get(path, headers=ha)
        assert no_key.status_code == 401, f"{path} běžný uživatel bez klíče → {no_key.status_code}"
        stolen_key = await client.get(path, headers={**ha, **svc})
        assert stolen_key.status_code == 403, (
            f"{path} pustil dovnitř NE-ADMINA s klíčem ({stolen_key.status_code})"
        )
        # ⭐ POZITIVNÍ DETEKCE: 401/403 výše nesmí být tím, že je celý dohled
        # rozbitý. Admin se servisním klíčem projít autorizací MUSÍ.
        # (Že endpoint vrací správná ČÍSLA, hlídá test_patient_ops_*.)
        allowed = await client.get(path, headers={**hadm, **svc})
        assert allowed.status_code not in (401, 403), (
            f"{path} odmítl i ADMINA se servisním klíčem — brána netestuje nic"
        )


@pytest.mark.asyncio
async def test_patients_ops_leaks_no_health_data_to_a_regular_user(
    client, db, user_a, user_b, monkeypatch
):
    """⛔ Odmítnutí dohledu nesmí s sebou vynést ani drobek: žádnou glykémii,
    žádný e-mail, žádné user id."""
    from config import settings
    monkeypatch.setattr(settings, "admin_dashboard_service_key", _SVC_KEY)
    await _cgm_row(db, user_a.id, value=3.3)     # hypo — to nejcitlivější
    hb = await _login(client, user_b.email)

    for headers in (hb, {**hb, "X-Dashboard-Service-Key": _SVC_KEY}):
        r = await client.get(
            "/api/internal/admin-dashboard/v1/patients/ops", headers=headers)
        assert r.status_code in (401, 403), r.status_code
        body = r.text
        assert user_a.email not in body and user_b.email not in body
        assert "3.3" not in body


# ── 3. REPORT A STATISTIKY — agregace nad user_id ────────────────────────────

@pytest.mark.asyncio
async def test_statistics_isolation(client, db, user_a, user_b):
    """A má CGM řadu → statistiky uživatele B jsou PRÁZDNÉ, ne A-čkovy.

    ⛔ Tady by se únik nepoznal na první pohled: nevrací se cizí řádky, ale
    cizí PRŮMĚR a cizí TIR. Číslo bez jmenovky vypadá jako vlastní.
    """
    for i in range(6):
        await _cgm_row(db, user_a.id, value=7.7, minutes_ago=5 * i + 2)
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)

    sa = await client.get("/api/v1/statistics/cgm-stats?days=7", headers=ha)
    assert sa.status_code == 200, sa.text
    assert sa.json()["total_readings"] >= 6              # A svá data má

    sb = await client.get("/api/v1/statistics/cgm-stats?days=7", headers=hb)
    assert sb.status_code == 200, sb.text
    assert sb.json()["total_readings"] == 0              # ⛔ B nesmí zdědit nic
    assert sb.json()["avg_glucose"] == 0

    tb = await client.get("/api/v1/statistics/daily-tir?days=7", headers=hb)
    assert tb.status_code == 200 and tb.json() == []

    qb = await client.get("/api/v1/statistics/data-quality", headers=hb)
    assert qb.status_code == 200 and "7.7" not in qb.text


@pytest.mark.asyncio
async def test_report_exports_are_isolated(client, db, user_a, user_b):
    """⭐ MŮŽE SI B STÁHNOUT REPORT UŽIVATELE A? Report i CSV se staví pro
    ``user_id`` — testujeme to na těch levných cestách (CSV, AGP), protože
    útočná plocha je stejná a plná stavba HTML je jinak testovaná."""
    await _cgm_row(db, user_a.id, value=7.7)
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)

    # Dávka inzulínu A přes API (ať je i v CSV inzulínu co hledat).
    dose = {
        "amount": 4.5, "insulin_type": "rapid", "insulin_name": "NovoRapid",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "manual", "idempotency_key": str(uuid.uuid4()),
    }
    da = await client.post("/api/v1/insulin/doses/", headers=ha, json={"doses": [dose]})
    assert da.status_code == 201, da.text

    ca = await client.get("/api/v1/export/csv/cgm?days=7", headers=ha)
    assert ca.status_code == 200 and "7.7" in ca.text          # A své vidí
    cb = await client.get("/api/v1/export/csv/cgm?days=7", headers=hb)
    assert cb.status_code == 200 and "7.7" not in cb.text      # ⛔ B nic z A
    ib = await client.get("/api/v1/export/csv/insulin?days=7", headers=hb)
    assert ib.status_code == 200 and "NovoRapid" not in ib.text

    gb = await client.get("/api/v1/export/agp-data?days=7", headers=hb)
    assert gb.status_code == 200 and gb.json() == []

    # Injekce user_id do query u agregačního endpointu se musí ignorovat.
    inj = await client.get(
        f"/api/v1/export/csv/cgm?days=7&user_id={user_a.id}", headers=hb)
    assert inj.status_code == 200 and "7.7" not in inj.text


@pytest.mark.asyncio
async def test_report_token_revoke_idor(client, db, user_a, user_b):
    """⛔ Report token je BEARER PHI — kdo ho má, vidí zdravotní dokument bez
    přihlášení. B nesmí sáhnout na token A: ani ho zneplatnit (DoS na cizí
    odkaz pro doktorku), ani se z odpovědi dozvědět, že takové id existuje.
    """
    from sqlalchemy import select as _select
    from models.report_token import ReportToken

    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    gen = await client.post("/api/v1/export/generate?days=7", headers=ha)
    assert gen.status_code == 200, gen.text

    row = (await db.execute(
        _select(ReportToken).where(ReportToken.user_id == user_a.id)
    )).scalars().first()
    assert row is not None, "token se nezaložil — test by netestoval nic"

    bad = await client.post(
        f"/api/v1/export/tokens/{row.id}/revoke", headers=hb)
    # ⛔ 404, ne 403: 403 by potvrdilo, že token s tímhle id existuje.
    assert bad.status_code == 404, bad.text
    await db.refresh(row)
    assert row.revoked_at is None, "B zneplatnil cizí report token"

    # Vlastník ho zneplatnit umí (jinak by 404 výš neznamenalo nic).
    good = await client.post(
        f"/api/v1/export/tokens/{row.id}/revoke", headers=ha)
    assert good.status_code == 200, good.text


# ── 4. DATA_SUBJECT — export a výmaz (nejhorší možný únik) ───────────────────

@pytest.mark.asyncio
async def test_data_export_isolation_and_injection(client, db, user_a, user_b):
    """⛔⛔ GDPR export je JEDEN soubor se VŠÍM, co o člověku víme. Cizí export
    je ta nejhorší jednotlivá věc, která se může stát."""
    await _cgm_row(db, user_a.id, value=7.7)
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)

    ra = await client.get("/api/v1/data/export?format=json", headers=ha)
    assert ra.status_code == 200, ra.text
    assert user_a.email in ra.text                       # A svůj export dostane

    # B podstrčí user_id A v query I v těle. Identita se bere z JWT.
    rb = await client.request(
        "GET", f"/api/v1/data/export?format=json&user_id={user_a.id}",
        headers=hb, json={"user_id": user_a.id},
    )
    assert rb.status_code == 200, rb.text
    doc = json.loads(rb.text)
    assert doc["manifest"]["user_id"] == user_b.id       # ⛔ export patří B
    assert doc["account"]["email"] == user_b.email
    assert user_a.email not in rb.text                   # ⛔ ani stopa po A
    assert not doc["tables"].get("glucose_readings")     # ⛔ ani jedno čtení A


@pytest.mark.asyncio
async def test_account_deactivate_hits_only_the_caller(client, user_a, user_b):
    """B pošle ``user_id`` uživatele A a nechá deaktivovat účet. ⛔ Musí si
    vypnout SEBE — deaktivace cizího účtu je tichý DoS na cizí alarmy."""
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    r = await client.post(
        "/api/v1/account/deactivate", headers=hb, json={"user_id": user_a.id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["user_id"] == user_b.id

    # A se pořád přihlásí (jeho účet nikdo nevypnul)…
    ok = await client.post(
        "/api/v1/auth/login", json={"email": user_a.email, "password": _PW})
    assert ok.status_code == 200, ok.text
    # …a starý token A pořád platí.
    me = await client.get("/api/v1/auth/me", headers=ha)
    assert me.status_code == 200 and user_a.email in me.text
    # B se naopak nepřihlásí (deaktivace opravdu proběhla, na SPRÁVNÉM účtu).
    gone = await client.post(
        "/api/v1/auth/login", json={"email": user_b.email, "password": _PW})
    assert gone.status_code in (401, 403), gone.text


@pytest.mark.asyncio
async def test_account_delete_cannot_be_aimed_at_another_user(
    client, db, user_a, user_b
):
    """⛔⛔ NEVRATNÉ smazání účtu. Testuje se BEZ dokonání (heslo schválně
    špatné + chybějící potvrzení), protože obojí musí skončit odmítnutím —
    a hlavně proto, že po smazání by už nebylo co kontrolovat.

    Ověřujeme dvě věci: cizí ``user_id`` v těle se ignoruje a step-up
    (heslo) se opravdu vynucuje.
    """
    from sqlalchemy import select as _select

    hb = await _login(client, user_b.email)

    wrong_pw = await client.request(
        "DELETE", "/api/v1/account", headers=hb,
        json={"confirm": True, "password": "TohleNeniHeslo1!", "user_id": user_a.id},
    )
    assert wrong_pw.status_code == 401, wrong_pw.text

    no_confirm = await client.request(
        "DELETE", "/api/v1/account", headers=hb,
        json={"confirm": False, "password": _PW, "user_id": user_a.id},
    )
    assert no_confirm.status_code == 400, no_confirm.text

    # ⛔ Oba účty pořád existují — ani jeden pokus nesmazal nic.
    alive = (await db.execute(
        _select(User.id).where(User.id.in_([user_a.id, user_b.id]))
    )).scalars().all()
    assert set(alive) == {user_a.id, user_b.id}, f"účet zmizel: {alive}"


# ── 5. CHANGE-FEED v2 — přitažen POD bránu ───────────────────────────────────

@pytest.mark.asyncio
async def test_sync_change_feed_v2_isolation(client, db, user_a, user_b):
    """⭐ Feed „nový telefon = stejná data" je nejobjemnější čtecí cesta v celé
    appce. Kurzor je neprůhledný řetězec od klienta — testujeme i to, že
    PODSTRČENÝ kurzor uživatele A nevytáhne data A."""
    await _cgm_row(db, user_a.id, value=7.7)
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    ev = {
        "meal_name_override": "TajneJidlo",
        "timestamp": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        "portion_value": 1.0, "portion_unit": "porce",
    }
    assert (await client.post(
        "/api/v1/meal-events/", headers=ha, json=ev)).status_code == 201

    streams = "blood_pressure,hba1c_readings,weight_readings,rescue_events"
    fa = await client.get(f"/api/v1/sync/pull/v2?streams={streams}", headers=ha)
    assert fa.status_code == 200, fa.text
    assert len(fa.json()["glucose_readings"]) >= 1        # A své dostane
    cursor_a = fa.json()["next_cursor"]

    fb = await client.get(f"/api/v1/sync/pull/v2?streams={streams}", headers=hb)
    assert fb.status_code == 200, fb.text
    body_b = fb.json()
    for stream in ("meal_events", "glucose_readings", "insulin_doses",
                   "blood_pressure", "hba1c_readings", "weight_readings",
                   "rescue_events"):
        assert body_b[stream] == [], f"{stream}: B dostal cizí řádky"
    assert "TajneJidlo" not in fb.text

    # ⛔ Kurzor A v ruce B nesmí otevřít nic (user_id jde z tokenu, ne z kurzoru).
    stolen = await client.get(
        f"/api/v1/sync/pull/v2?cursor={cursor_a}&streams={streams}", headers=hb)
    assert stolen.status_code == 200, stolen.text
    assert "TajneJidlo" not in stolen.text
    assert stolen.json()["glucose_readings"] == []


@pytest.mark.asyncio
async def test_sync_pull_v1_isolation(client, db, user_a, user_b):
    """Starý agregační pull (``/sync/pull/``) jede dál v terénu — ``since``
    daleko v minulosti nesmí B vytáhnout historii A.

    ⚠️ PAST (2026-09-03): ``since`` se MUSÍ předat přes ``params=``, ne slepit
    do f-stringu. ISO čas s UTC zónou končí na ``+00:00`` a ``+`` se v query
    stringu dekóduje jako MEZERA → server dostal ``…897546 00:00``, neuměl to
    naparsovat a vrátil 422. Vypadalo to jako závada endpointu; byla to chyba
    testu. (Mobil je v pořádku — Dio posílá ``queryParameters`` a ``+``
    zakóduje jako ``%2B``; ověřeno v ``sync_service.dart``, nikde se URL
    neskládá ručně.)
    """
    await _cgm_row(db, user_a.id, value=7.7)
    hb = await _login(client, user_b.email)
    since = (datetime.now(timezone.utc) - timedelta(days=3650)).isoformat()
    r = await client.get(
        "/api/v1/sync/pull/", params={"since": since}, headers=hb)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["glucose_readings"] == []
    assert body["meal_events"] == []
    assert body["insulin_doses"] == []


# ── 6. Sweep přes jednoduché CRUD routery ────────────────────────────────────

@pytest.mark.asyncio
async def test_simple_crud_routers_isolation_sweep(client, user_a, user_b):
    """Čtyři routery jedním útokem: A si všude něco založí, B nikde nic nevidí.

    Jsou to nudné CRUDy, ale ⛔ tlak (blood-pressure), HbA1c a váha jsou
    zdravotní data jako každá jiná a ``app-settings`` nese PRAHY ALARMŮ —
    cizí zápis do nich by byl bezpečnostní, ne kosmetický problém.
    """
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)
    now = datetime.now(timezone.utc).isoformat()

    bp = await client.post("/api/v1/blood-pressure/", headers=ha, json={
        "timestamp": now, "systolic": 128, "diastolic": 79,
        "idempotency_key": str(uuid.uuid4()),
    })
    assert bp.status_code in (200, 201), bp.text
    # ⚠️ HbA1c je tu v PROCENTECH (DCCT), ne v mmol/mol (IFCC). Mobil i DB
    # constraint `ck_hba1c_value_range` počítají s 3–20 %; původní `51.0` byla
    # hodnota v IFCC → porušila constraint a endpoint spadl na 500. Test
    # posílal špatnou jednotku; že z toho byla 500 místo 422, byla NAVÍC
    # závada backendu (opraveno, viz routers/health_readings.py).
    h1 = await client.post("/api/v1/hba1c/", headers=ha, json={
        "measured_at": now, "value": 5.1, "idempotency_key": str(uuid.uuid4()),
    })
    assert h1.status_code in (200, 201), h1.text
    wt = await client.post("/api/v1/weight/", headers=ha, json={
        "measured_at": now, "value": 88.0, "idempotency_key": str(uuid.uuid4()),
    })
    assert wt.status_code in (200, 201), wt.text
    st = await client.put("/api/v1/app-settings", headers=ha, json={
        "settings": {"hypo_threshold_mmol": 3.9, "secret_marker": "PATRI_UZIVATELI_A"},
    })
    assert st.status_code == 200, st.text
    cat = await client.post("/api/v1/meal-categories/", headers=ha, json={
        "name": "TajnaKategorieA", "sort_order": 1,
    })
    assert cat.status_code == 201, cat.text
    cat_id = cat.json()["id"]

    # ── B nevidí nic z toho ──────────────────────────────────────────────
    assert (await client.get("/api/v1/blood-pressure/", headers=hb)).json() == []
    assert (await client.get("/api/v1/hba1c/", headers=hb)).json() == []
    assert (await client.get("/api/v1/weight/", headers=hb)).json() == []
    sb = await client.get("/api/v1/app-settings", headers=hb)
    assert "PATRI_UZIVATELI_A" not in sb.text
    cb = await client.get("/api/v1/meal-categories/", headers=hb)
    assert cb.status_code == 200 and "TajnaKategorieA" not in cb.text
    # IDOR na cizí kategorii → 404 (ne 403, viz rozhodnutí v hlavičce souboru).
    idor = await client.put(
        f"/api/v1/meal-categories/{cat_id}", headers=hb, json={"name": "Prepsano"})
    assert idor.status_code == 404, idor.text
    # A ji má pořád svou a nepřejmenovanou.
    ca = await client.get("/api/v1/meal-categories/", headers=ha)
    assert "TajnaKategorieA" in ca.text and "Prepsano" not in ca.text


# ── 7. Fail-closed sweep přes VŠECHNY user-data cesty ────────────────────────

#: Čtecí cesty napříč aplikací — včetně těch, které zatím nemají plný A/B test
#: (``_ROUTERS_PENDING_FULL_ATTACK``). Bez tokenu nesmí žádná vrátit data.
_READ_PATHS_REQUIRING_AUTH = (
    "/api/v1/auth/me",
    "/api/v1/glucose/readings/",
    "/api/v1/insulin/doses/",
    "/api/v1/meal-events/",
    "/api/v1/meal-events/since",
    "/api/v1/meals/",
    "/api/v1/meal-categories/",
    "/api/v1/profile",
    "/api/v1/labs/results",
    "/api/v1/supplies",
    "/api/v1/notifications/log",
    "/api/v1/app-events",
    "/api/v1/app-settings",
    "/api/v1/app-errors/summary",
    "/api/v1/alerts/proactive",
    "/api/v1/iob/timeline",
    "/api/v1/rescue/list",
    "/api/v1/rescue/items",
    "/api/v1/sensors/sessions",
    "/api/v1/pens/subtypes",
    "/api/v1/pens/configs",
    "/api/v1/post-meal-alerts/pending",
    "/api/v1/wearables/daily",
    "/api/v1/health-connect/daily",
    "/api/v1/blood-pressure/",
    "/api/v1/hba1c/",
    "/api/v1/weight/",
    "/api/v1/consents",
    "/api/v1/statistics/cgm-stats",
    "/api/v1/statistics/hypo-risk",
    "/api/v1/export/csv/cgm",
    "/api/v1/export/csv/insulin",
    "/api/v1/export/agp-data",
    "/api/v1/export/report-data",
    "/api/v1/data/export?format=json",
    "/api/v1/sync/pull/",
    "/api/v1/sync/pull/v2",
    "/api/v1/garmin/status",
    "/api/v1/garmin/daily-data",
    "/api/v1/garmin-ciq/latest",
    "/api/v1/garmin-ciq/history",
    "/api/v1/garmin-ciq/current",
    "/api/v1/oura/status",
    "/api/v1/dexcom/status",
    "/api/v1/libre/status",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _READ_PATHS_REQUIRING_AUTH)
async def test_every_user_data_endpoint_is_fail_closed(client, db, user_a, path):
    """⭐ POZITIVNÍ DETEKCE, PLOŠNĚ: cesta k uživatelským datům musí bez tokenu
    skončit na 401/403 — nikdy 200, nikdy 500.

    ⚠️ Nenahrazuje A/B izolační test (nepokrytý router se pozná v registru
    výš), ale drží nejlevnější a nejčastější třídu úniku: endpoint přidaný
    bez ``Depends(get_current_user)``. Data uživatele A v DB jsou schválně —
    ať je co uniknout.
    """
    await _cgm_row(db, user_a.id, value=7.7)
    r = await client.get(path)
    assert r.status_code in (401, 403), f"{path} → {r.status_code}: {r.text[:200]}"
    assert "7.7" not in r.text


# ═══════════════════════════════════════════════════════════════════════════
# F9 darování dat (23. 10. 2026)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.db
@pytest.mark.asyncio
async def test_donation_isolace_dvou_uzivatelu_2026_10_23(client, db):
    """⭐ Izolace (vzor ``test_multiuser_isolation``): B nevidí, nestáhne ani
    nesmaže balíček A; stav A se B neukáže. Zapsáno v ``_ROUTER_ISOLATION_TESTS["donation"]``
    (přesunuto z ``test_f9_api_darovani_2026_10_23.py``, koordinátor 23. 10. 2026)."""
    import uuid as _uuid

    from models.donation import DonationIdentity, DonationPackage
    from models.user import User
    from services.donation.identita import nove_tajemstvi, zasifruj
    from utils.security import hash_password

    pw = "TestPassword123!"
    ua = User(email="don_a@glucobite.local", username="don_a",
              hashed_password=hash_password(pw), is_active=True)
    ub = User(email="don_b@glucobite.local", username="don_b",
              hashed_password=hash_password(pw), is_active=True)
    db.add_all([ua, ub])
    await db.flush()
    ident = DonationIdentity(user_id=ua.id, donor_id=_uuid.uuid4(),
                             secret_enc=zasifruj(nove_tajemstvi()),
                             revocation_code_hash="sha256:" + "0" * 64)
    db.add(ident)
    await db.flush()
    p = DonationPackage(user_id=ua.id, identity_id=ident.id, donation_id=_uuid.uuid4(),
                        kind="data", status="ready", file_name="x.gbdonation")
    db.add(p)
    await db.commit()

    async def _h(email):
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    hb = await _h(ub.email)
    assert (await client.get("/api/v1/donation/packages", headers=hb)).json() == []
    for metoda, cesta in (("get", f"/api/v1/donation/packages/{p.id}/download"),
                          ("get", f"/api/v1/donation/packages/{p.id}/preview"),
                          ("delete", f"/api/v1/donation/packages/{p.id}")):
        assert (await getattr(client, metoda)(cesta, headers=hb)).status_code == 404, cesta
    stav_b = (await client.get("/api/v1/donation/status", headers=hb)).json()
    assert stav_b["identity"]["exists"] is False and stav_b["last_package"] is None
    await db.refresh(p)
    assert p.status == "ready"  # ⛔ B nic nesmazal


@pytest.mark.asyncio
async def test_household_pozvanky_jen_spravce_2026_10_28(client, db, user_a, user_admin):
    """⭐ VV-R1 B: běžný uživatel (člen domácnosti) ⛔ nevytvoří, nevidí ani
    nezruší pozvánku; správce ano. Dnes spadne (router neexistuje)."""
    ha = await _login(client, user_a.email)
    hadm = await _login(client, user_admin.email)
    assert (await client.post("/api/v1/household/invites", json={}, headers=ha)).status_code == 403
    assert (await client.get("/api/v1/household/invites", headers=ha)).status_code == 403
    r = await client.post("/api/v1/household/invites", json={"note": "test"}, headers=hadm)
    assert r.status_code == 201, r.text
    inv_id = r.json()["id"]
    assert (await client.delete(f"/api/v1/household/invites/{inv_id}", headers=ha)).status_code == 403
    seznam = (await client.get("/api/v1/household/invites", headers=hadm)).json()
    assert [i["status"] for i in seznam if i["id"] == inv_id] == ["active"]
    assert all("code" not in i for i in seznam)  # ⛔ kód jen jednou
