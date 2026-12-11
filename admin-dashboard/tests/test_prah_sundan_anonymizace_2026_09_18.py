"""⭐⭐ PRÁH k≥5 SUNDÁN, MÍSTO NĚJ ANONYMIZACE — co se tím v dohledu probudilo.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
🗣️ Majitel 18. 9. 2026 (`docs/BACKLOG.md`, sekce 🟡 Dohled):
*„tuhle ochranu bych sundal z celého dohledového centra a udělal to stejně
jako u stránky s pacienty… k čemu mi je, že mám chráněné soukromí, když apka,
kterou vědomě chci používat, nefunguje?"*

⭐ Práh se SUNDÁVÁ, ⛔ nesnižuje. Místo něj nastupuje anonymizace vzorem
`/patients`. Rozhodnutí samo je zamčené v `backend/tests/
test_prah_sundan_anonymizace_2026_09_18.py`; ⭐ TENHLE soubor hlídá **tři
věci, které se sundáním prahu staly SAMY** a musely se ošetřit:

  🔴 **a) PROBUZENÝ ALARM.** Poplach `ingest_pipeline` nad kartou
     `/system/ingest-health` byl umlčený tím, že karta chodila pod prahem celá
     `suppressed`. Sundáním ožil — ⛔ a bez brzd by zvonil na Libre, které
     majitel od 7/2026 nepoužívá. Řešení: ⛔ ne šesté pravidlo, ⭐ ale TÝŽ vzor
     jako `_apply_ingest_flow` (západka „očekávané zdroje").

  🔴 **b) POPISKY, KTERÉ ZAČALY LHÁT.** Dnes je majitel jediný uživatel ⇒
     „medián napříč uživateli" je jeho vlastní hodnota. Backend to posílá
     strojově (`anonymization.single_subject`) a obrazovka podle toho píše.

  🔴 **c) VÝCHOZÍ FIXTURE.** Kohorta pod prahem byla v `conftest.py` VÝCHOZÍ
     stav. Přesunula se do `suppressed_k_responses()` a výchozí je teď to, co
     backend opravdu posílá.

⭐ A navíc: **náhradní ochrana musí být vidět jako kód**, ⛔ ne jen jako slib —
fail-closed síto `api_client._assert_aggregate_anonymous` (vzor
`get_patient_ops`) + 🔴 hlasitý stav „přibyl druhý skutečný pacient".

    cd admin-dashboard && python3 -m pytest tests/test_prah_sundan_anonymizace_2026_09_18.py -q
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.alerting import HAAlertWatcher, evaluate_sources
from app.api_client import (
    ApiError,
    BackendCredentials,
    DashboardApiClient,
    _assert_aggregate_anonymous,
)

from tests.conftest import envelope, suppressed_k_responses


# ═══════════════════════════════════════════════════════════════════════════
# 🔴 a) PROBUZENÝ ALARM — a brzdy, které musely přijít s ním
# ═══════════════════════════════════════════════════════════════════════════

def _kanon(*rows):
    """Karta `/system/ingest-health` po sundání prahu (posílá skutečné stavy)."""
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "ingest": envelope(data={"sources": list(rows)}),
    }


def test_probuzena_vetev_bez_zapadky_by_zvonila_na_nepouzivany_zdroj():
    """⛔ DOKUMENTUJE RIZIKO, ⛔ ne požadované chování.

    ⭐ Bez `ingest_expected` (tak to volá obrazovka, která má ukazovat pravdu
    o všem) karta na mlčící Ouru poplach vyhlásí. ⛔ Právě proto jí hlídač
    západku předává — kdyby tenhle test začal vracet `False`, znamenalo by to,
    že se brzda někam zadrátovala natvrdo a obrazovka přestala mít pravdu.
    """
    result = evaluate_sources(_kanon(
        {"source_key": "dexcom", "pipeline_state": "ok"},
        {"source_key": "oura", "pipeline_state": "stale"},
    ))
    assert result["ingest_pipeline"] is True


def test_zapadka_umlci_zdroj_ze_ktereho_uz_davno_nic_netece():
    """⭐ BRZDA č. 2 + 3 (`policy`, blok „TOK DAT ZE ZDROJŮ") — TÝŽ VZOR.

    Oura je `stale`, ⛔ ale není mezi „očekávanými" (nic z ní v posledních
    30 dnech nepřiteklo) ⇒ ⛔ poplach ven nejde. Přesně takhle se od 7. 9.
    chová platformní sonda; ⭐ obě cesty teď sdílejí JEDNO pravidlo.
    """
    result = evaluate_sources(
        _kanon(
            {"source_key": "dexcom", "pipeline_state": "ok"},
            {"source_key": "oura", "pipeline_state": "stale"},
        ),
        ingest_expected=set(),
    )
    assert result["ingest_pipeline"] is False


def test_zapadka_neumlci_zdroj_ktery_ocekavame():
    """⭐ Brzda ⛔ NESMÍ umlčet skutečnou poruchu — jen tu nezajímavou."""
    result = evaluate_sources(
        _kanon(
            {"source_key": "dexcom", "pipeline_state": "ok"},
            {"source_key": "oura", "pipeline_state": "stale"},
        ),
        ingest_expected={"oura"},
    )
    assert result["ingest_pipeline"] is True


def test_cgm_skupina_prezije_i_se_zapadkou():
    """⭐⭐ BRZDA č. 5: mlčící Libre při tekoucím Dexcomu ⛔ nezvoní.

    ⛔ Ani když je Libre v západce (dřív z něj data tekla) — otázka není
    „teče Libre?", ale „vím, kolik mám cukru?".
    """
    result = evaluate_sources(
        _kanon(
            {"source_key": "dexcom", "pipeline_state": "ok"},
            {"source_key": "libre", "pipeline_state": "stale"},
        ),
        ingest_expected={"dexcom", "libre"},
    )
    assert result["ingest_pipeline"] is False


def test_slepota_zvoni_i_se_zapadkou():
    """🔴 Když mlčí OBA CGM zdroje, brzda ⛔ nesmí poplach spolknout."""
    result = evaluate_sources(
        _kanon(
            {"source_key": "dexcom", "pipeline_state": "stale"},
            {"source_key": "libre", "pipeline_state": "stale"},
        ),
        ingest_expected={"dexcom", "libre"},
    )
    assert result["ingest_pipeline"] is True


# ── End-to-end: hlídač tu západku OPRAVDU předává ───────────────────────────

def _client_for(payloads):
    class _Client:
        def login(self, username, password):
            return BackendCredentials("jwt", "refresh")

        def get(self, endpoint, token, *, window=None):
            return {
                "/overview": payloads["overview"],
                "/system": payloads["system"],
                "/models": payloads["models"],
                "/system/ingest-health": payloads["ingest"],
                "/model-a/status": payloads["model_a"],
                "/model-a/shadow": payloads["shadow"],
                "/errors/top": payloads["errors"],
                # ⚖️ 2026-09-22: hlídač čte i kohortní souhlasy. ⛔ Bez pole
                # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach
                # o souhlasech se ⛔ nevyhlásí a na ingest to ⛔ nemá vliv.
                "/accounts-consents": {"state": "ok", "data": {}},
            }[endpoint]

        def get_patient_ops(self, token):
            return payloads["patients"]

    return _Client()


def _payloads(flow, kanon):
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={"ingest": flow}),
        "models": envelope(),
        "ingest": envelope(data={"sources": kanon}),
        "model_a": envelope(data={}),
        "shadow": envelope(data={}),
        "errors": envelope(data={}),
        "patients": envelope(data={"contract": "patient-ops-v1", "patients": [],
                                   "worst_state": "ok", "counts": {}}),
    }


def _watcher(sent):
    async def sender(url, payload):
        sent.append(payload)

    return HAAlertWatcher(
        client=None,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: datetime(2026, 9, 18, 7, 35, tzinfo=timezone.utc),
    )


def test_hlidac_po_sundani_prahu_neposle_smrst_na_nepouzivanou_ouru():
    """🔴 CELÝ SMYSL BODU (a): ⛔ žádná smršť notifikací do telefonu majitele.

    Situace: karta `/system/ingest-health` už NENÍ `suppressed` (práh sundán)
    a hlásí Ouru jako `stale`. ⛔ Ale z Oury nic nepřiteklo dávno (sonda hlásí
    věk 60 dní > 30denní okno) ⇒ ⛔ nikdo ji nečeká ⇒ ⛔ ven nejde nic.

    ⛔ Bez předání západky do `evaluate_sources` by tenhle test spadl — a to
    je přesně ta smršť, které se mělo předejít.
    """
    flow = [
        {"key": "dexcom", "kind": "realtime", "state": "ok",
         "age_seconds": 120.0, "freshness": "fresh",
         "last_ingest_at": "2026-09-18T07:33:00Z"},
        {"key": "oura", "kind": "daily", "state": "stale",
         "age_seconds": 60 * 86_400.0, "freshness": "stale",
         "last_ingest_at": "2026-07-20T05:00:00Z"},
    ]
    kanon = [
        {"source_key": "dexcom", "state": "ok", "pipeline_state": "ok",
         "connected_users": 1, "fresh_users": 1},
        {"source_key": "oura", "state": "ok", "pipeline_state": "stale",
         "connected_users": 1, "fresh_users": 0},
    ]
    sent: list[dict] = []
    watcher = _watcher(sent)
    watcher._client = _client_for(_payloads(flow, kanon))
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []
    # ⛔ Pojistka proti bezzubému testu: cyklus opravdu proběhl a hodnotil.
    assert watcher._critical["ingest_pipeline"] is False


def test_hlidac_porad_zvoni_na_zdroj_ze_ktereho_data_tekla_a_prestala():
    """⭐ Druhá strana téže mince: brzda ⛔ nesmí umlčet SKUTEČNOU poruchu.

    Oura je v západce (věk 3 dny spadá do 30denního okna) ⇒ čekáme od ní data
    ⇒ 🔴 poplach jde ven — ⭐ přesně to, co 1.–4. 9. 2026 chybělo.
    """
    flow = [
        {"key": "dexcom", "kind": "realtime", "state": "ok",
         "age_seconds": 120.0, "freshness": "fresh",
         "last_ingest_at": "2026-09-18T07:33:00Z"},
        {"key": "oura", "kind": "daily", "state": "stale",
         "age_seconds": 3 * 86_400.0, "freshness": "stale",
         "last_ingest_at": "2026-09-15T05:00:00Z"},
    ]
    kanon = [
        {"source_key": "dexcom", "state": "ok", "pipeline_state": "ok",
         "connected_users": 1, "fresh_users": 1},
        {"source_key": "oura", "state": "ok", "pipeline_state": "stale",
         "connected_users": 1, "fresh_users": 0},
    ]
    sent: list[dict] = []
    watcher = _watcher(sent)
    watcher._client = _client_for(_payloads(flow, kanon))
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"]
    assert watcher._critical["ingest_pipeline"] is True


# ═══════════════════════════════════════════════════════════════════════════
# 🔴 b) POPISKY, KTERÉ ZAČALY LHÁT
# ═══════════════════════════════════════════════════════════════════════════

def test_pri_jednom_uzivateli_nesmi_obrazovka_tvrdit_median_napric_uzivateli(admin_client):
    """🔴 JÁDRO BODU (b).

    Výchozí fixture = jeden shadow uživatel (provozní stav). ⛔ Popisek
    „Medián uživatelských MAE" by tvrdil statistiku nad kohortou, která
    neexistuje. ⭐ Musí být vidět, že je to hodnota jednoho člověka.
    """
    text = admin_client.get("/").text
    assert "Chyba (jednoho člověka)" in text
    assert "⛔ není medián kohorty" in text or "není medián kohorty" in text
    assert "Medián uživatelských MAE" not in text
    assert "Jediný uživatel" in text


def test_pri_vice_uzivatelich_zustava_popisek_agregatni(admin_client, fake_api):
    """⭐ Když kohorta OPRAVDU existuje, popisek se vrací k „napříč uživateli".

    ⛔ Jinak by oprava bodu (b) zalhala opačným směrem.
    """
    data = dict(fake_api.responses["/model-a/shadow-aggregate"]["data"])
    data["active_shadow_users"] = 9
    data["anonymization"] = {
        "mode": "aggregate_no_identifiers_v1", "cohort_size": 9,
        "k_threshold": 5, "k_suppression": False,
        "below_k": False, "single_subject": False,
    }
    fake_api.responses["/model-a/shadow-aggregate"] = {
        **fake_api.responses["/model-a/shadow-aggregate"], "data": data,
    }
    text = admin_client.get("/").text
    assert "Medián uživatelských MAE" in text
    assert "Chyba (jednoho člověka)" not in text
    assert "Agregát napříč uživateli" in text


# ═══════════════════════════════════════════════════════════════════════════
# 🔴 PODMÍNKA: PŘIBYL DRUHÝ SKUTEČNÝ PACIENT (hlasitý stav, ⛔ ne komentář)
# ═══════════════════════════════════════════════════════════════════════════

def _with_review(fake_api, review, real_patients):
    data = fake_api.responses["/overview"]["data"]
    data["privacy"] = {
        **data["privacy"], "review": review, "real_patients": real_patients,
    }


def test_jeden_pacient_zadny_pruh(admin_client):
    """⭐ Dokud je majitel sám, ⛔ nic nekřičí — jinak by se to naučilo ignorovat."""
    text = admin_client.get("/").text
    assert "rozhodnutí o soukromí se musí zvážit ZNOVU" not in text
    assert "Nevíme, kolik je skutečných pacientů" not in text


def test_druhy_pacient_rozsviti_hlasity_pruh(admin_client, fake_api):
    """🔴 TOHLE JE TA POJISTKA. ⛔ Komentář v kódu by nikdo nepřečetl.

    Jakmile backend ohlásí `privacy.review == "required"`, musí se na první
    obrazovce objevit červený pruh — a musí říct, KAM se jde rozhodovat.

    ⚠️ T1-29 (2026-09-29): tohle je tvar STARŠÍHO backendu (bez potvrzení
    majitele). Nový backend u 2 pacientů `required` neposílá; pruh s
    potvrzením zamyká `test_t1d_soukromi_potvrzeno_2026_09_29.py`.
    """
    _with_review(fake_api, "required", 2)
    privacy = fake_api.responses["/overview"]["data"]["privacy"]
    for key in ("review_confirmed_for", "review_confirmed_on", "review_confirmed_ref"):
        privacy.pop(key, None)
    privacy["review_limit"] = 1
    text = admin_client.get("/").text
    assert "Přibyl druhý skutečný pacient" in text
    assert "privacy.review · required" in text
    assert "AGGREGATE_K_SUPPRESSION" in text
    assert 'role="alert"' in text


def test_neznamy_pocet_pacientu_je_sedy_ne_cerveny(admin_client, fake_api):
    """❔ ⛔ Ne poplach a ⛔ ne zelená — třetí stav, jako všude v tomhle projektu."""
    _with_review(fake_api, "unknown", None)
    text = admin_client.get("/").text
    assert "Nevíme, kolik je skutečných pacientů" in text
    assert "Přibyl druhý skutečný pacient" not in text


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ NÁHRADNÍ OCHRANA: FAIL-CLOSED SÍTO NA IDENTIFIKÁTORY (vzor `/patients`)
# ═══════════════════════════════════════════════════════════════════════════

def test_sito_propusti_poctivy_agregat():
    """⭐ Distribuce, počty a časy projdou — to je přesně to, co má dohled vidět."""
    _assert_aggregate_anonymous({
        "sources": [{"source_key": "dexcom", "connected_users": 1,
                     "median_staleness_seconds": 300.0}],
        "anonymization": {"cohort_size": 1, "single_subject": True},
    })


def test_sito_odmitne_klic_ktery_dela_drill_down_na_osobu():
    """⛔ `user_id` je drill-down, i když je hodnota „nevinné" číslo."""
    for payload in (
        {"rows": [{"user_id": 1, "mae": 0.9}]},
        {"accounts": {"email": None}},
        {"patients": [{"label": "P-3f9a7c"}]},
    ):
        try:
            _assert_aggregate_anonymous(payload)
        except ApiError as exc:
            assert exc.code == "aggregate_identifier_leak"
        else:  # pragma: no cover - test selhal
            raise AssertionError(f"⛔ síto propustilo identifikátor: {payload}")


def test_sito_chytne_i_prejmenovany_klic_podle_hodnoty():
    """⭐ Strukturní pravidlo: e-mail neprojde ⛔ ani pod nevinným názvem."""
    try:
        _assert_aggregate_anonymous({"kdo": "pacient-a@example.test"})
    except ApiError as exc:
        assert exc.code == "aggregate_identifier_leak"
    else:  # pragma: no cover - test selhal
        raise AssertionError("⛔ síto propustilo e-mail")


def test_agregat_s_identifikatorem_se_vubec_nevykresli():
    """⛔ Porušení ⇒ celý řez `unknown`. ⭐ Radši „nevím" než jméno na zdi.

    ⚠️ Tohle je ta polovina, kvůli které se dá práh vůbec sundat: souhrn se
    ukáže, ⛔ ale JEN dokud je prokazatelně anonymní.
    """
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    class _Transport:
        def request(self, method, url, *, headers, body, timeout):
            import json as _json
            from email.message import Message

            from app.api_client import TransportResponse

            payload = {
                "schema_version": "admin-dashboard-api-v1",
                "generated_at": now, "as_of": now, "state": "ok",
                "source_kind": "runtime", "freshness": "fresh",
                "data": {"accounts": {"total": 1},
                         "consents": [{"purpose": "essential", "user_id": 1}]},
            }
            return TransportResponse(200, Message(),
                                     _json.dumps(payload).encode("utf-8"))

    client = DashboardApiClient(
        base_url="https://backend.test", service_key="k",
        transport=_Transport(), timeout_seconds=1.0, stale_after_seconds=3600,
    )
    envelope_out = client.get("/accounts-consents", "jwt")
    assert envelope_out["state"] == "unknown"
    assert envelope_out["error_code"] == "aggregate_identifier_leak"
    assert envelope_out["data"] is None


def test_patients_rez_sitem_agregatu_neprochazi():
    """⛔ `/patients` má štítek `P-xxxxxx` ZÁMĚRNĚ — a ⛔ není agregát.

    ⭐ Kdyby se dostal do množiny agregátů, síto by ho zabilo a dohled by
    přišel o jedinou obrazovku, která odpovídá „funguje TOMUHLE člověku
    hypo alarm?". Proto je tenhle test tady.
    """
    from app.api_client import _AGGREGATE_ENDPOINTS

    assert "/patients/ops" not in _AGGREGATE_ENDPOINTS
    assert "/study/summary" not in _AGGREGATE_ENDPOINTS


# ═══════════════════════════════════════════════════════════════════════════
# 🔴 c) VÝCHOZÍ FIXTURE — suppressed varianta ⛔ nesmí zmizet
# ═══════════════════════════════════════════════════════════════════════════

def test_suppressed_varianta_je_porad_testovatelna():
    """⭐ Fail-closed vykreslení je živý kód (starší backend / návrat prahu).

    ⛔ Kód bez testu je kód, o kterém nevíme, jestli funguje — proto se
    suppressed tvar ⛔ nezahodil, jen přestal být VÝCHOZÍ.
    """
    responses = suppressed_k_responses()
    assert set(responses) == {
        "/accounts-consents", "/history/accounts",
        "/model-a/shadow-aggregate", "/system/ingest-health",
    }
    for endpoint, payload in responses.items():
        assert payload["state"] == "suppressed", endpoint
