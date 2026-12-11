"""⭐ „LŽE ZELENĚ" — dohled musí říct pravdu i tehdy, když nemá co ukázat.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
1.–4. 9. 2026 byl backend **tři dny slepý** (Oura nestahovala) a dohled celou
dobu svítil zeleně. ⛔ Našel to člověk, ⛔ ne dohled. Rozbor
(`docs/AUDIT-DOHLED-2026-09-04-*.md`) našel čtyři samostatné cesty, kterými to
mohlo vyjít ven, a ⛔ ani jedna nefungovala:

  1. **„📡 Čerstvost ingestů" vypisovala `None`.** Suppression je PER ZDROJ,
     ale šablona ji čekala na OBÁLCE ⇒ spadla do „ok" větve a poskládala
     řetězec z chybějících klíčů („připojeno None · čerstvých  %").
     ⛔ Karta neřekla „nemůžu to ukázat", řekla nesmysl.
  2. **„⏰ Plánované úlohy ✅ ok" znamená „smyčka nevyhodila výjimku".**
     Oura vrací poruchu návratovou hodnotou, ne výjimkou ⇒ zelená z principu.
     Nápověda přitom slibovala „když ok, tečou data".
  3. **Sonda `/system → data.ingest` měla pravdu — a nikdo ji neviděl.**
     Nevykreslovala se nikde a hlídač ji nečetl; jen bez vysvětlení barvila
     hlavičku `/system` na ⏳.
  4. **Poplach `ingest_pipeline` střílel jen na `unknown`** z k-anonymizované
     karty ⇒ při méně než pěti účtech ⛔ nikdy.

🪤 A proč to testy nechytily: `conftest.py` modeloval kontrakt, který backend
neposílá (`sources: None` místo pěti suppressed řádků, `ingest: []` místo pěti
zdrojů). ⭐ Zelený test nad vymyšleným tvarem dat je horší než žádný.

    cd admin-dashboard && python3 -m pytest tests/test_dohled_nelze_lhat_zelene_2026_09_07.py -q
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.alerting import ALERTS, HAAlertWatcher, evaluate_sources
from app.api_client import BackendCredentials
from app.policy import (
    INGEST_EXPECTED_WITHIN_SECONDS,
    INGEST_FLOW_ALERT_STATES,
    WARNING_STATES,
)

from tests.conftest import envelope, suppressed_k_responses


# ═══════════════════════════════════════════════════════════════════════════
# 1) 🔴 „Čerstvost ingestů" už nevypisuje None
# ═══════════════════════════════════════════════════════════════════════════

def _suppressed_source(key, kind="daily"):
    """Přesně to, co posílá `get_ingest_health` pod prahem k≥5."""
    return {
        "source_key": key, "kind": kind, "state": "suppressed",
        "reason": "cohort_below_k", "k_threshold": 5, "connected_users": None,
    }


def _ok_source(key, kind="realtime"):
    return {
        "source_key": key, "kind": kind, "state": "ok",
        "connected_users": 8, "fresh_users": 7, "fresh_pct": 87.5,
        "median_staleness_seconds": 300, "p90_staleness_seconds": 900,
        "pipeline_state": "ok", "fresh_threshold_seconds": 1800,
    }


def test_suppressed_ingest_rika_proc_a_nevypisuje_none(admin_client, fake_api):
    """⛔ Suppressed karta ⛔ nesmí vypsat „None", „—" ani nulu za měření.

    ⚠️ 2026-09-18 SE ZMĚNIL JEN ZPŮSOB, JAK SE DO TOHO STAVU DOSTANEME, ⛔ ne
    co test hlídá. Do 18. 9. byla suppressed kohorta VÝCHOZÍ (a tedy i provozní)
    stav; po sundání prahu (`AGGREGATE_K_SUPPRESSION`) ho posílá už jen starší
    backend nebo backend s vrácenou suppression. ⛔ Fail-closed vykreslení je
    ale pořád živý kód a kód bez testu je kód, o kterém nevíme, jestli funguje
    ⇒ ⭐ test zůstává, jen si ten tvar dosadí VÝSLOVNĚ.
    """
    fake_api.responses.update(suppressed_k_responses())
    response = admin_client.get("/system")
    assert response.status_code == 200
    assert "připojeno None" not in response.text
    assert "medián None" not in response.text
    assert "cohort_below_k" in response.text
    # ⭐ Poctivá věta, ⛔ ne vágní „chráníme soukromí": musí být vidět, KOLIK
    # lidí chybí — a ⭐ nově taky to, že tenhle stav už ⛔ není provozní záměr.
    assert "Neukazujeme to — připojených účtů je míň než 5" in response.text
    assert "AGGREGATE_K_SUPPRESSION" in response.text


def test_prah_sundan_karta_ukazuje_cisla_a_nevypisuje_none(admin_client):
    """⭐⭐ 2026-09-18 — DRUHÁ POLOVINA TÉHOŽ PRAVIDLA.

    Test výš hlídá, že se karta pod suppression nerozsype. ⭐ Tenhle hlídá, že
    se nerozsype ani BEZ NÍ — a že se konečně ukáže to, kvůli čemu se práh
    sundával: že data ze zdrojů opravdu tečou.

    🔴 A hlavně: při JEDNOM připojeném účtu ⛔ nesmí popisek tvrdit „agregát
    napříč uživateli" — je to hodnota jednoho člověka a dohled o tom ⛔ nesmí
    lhát.
    """
    response = admin_client.get("/system")
    assert response.status_code == 200
    assert "připojeno None" not in response.text
    assert "medián None" not in response.text
    # Dexcom teče, jeden připojený účet ⇒ poctivá formulace.
    assert "připojen 1 účet" in response.text
    assert "je JEDEN, takže „agregát“ je ve skutečnosti hodnota jednoho člověka" in response.text
    # ⚪ Zdroj, který nikdo nemá, ⛔ není porucha ani „nevíme".
    assert "nikdo ho nemá připojený" in response.text
    assert "sonda tohohle zdroje selhala" not in response.text


def test_smiseny_stav_ukaze_cisla_i_poctivou_zavoru(admin_client, fake_api):
    """Část zdrojů nad prahem, část pod ním — ⛔ nejtěžší případ.

    Do 2026-09-07 by tenhle stav vykreslil u suppressed zdroje `None`,
    protože obálka byla `ok` a šablona per-zdrojovou závoru neuměla.
    """
    fake_api.responses["/system/ingest-health"] = {
        **fake_api.responses["/system/ingest-health"],
        "state": "ok",
        "data": {
            "k_threshold": 5,
            "sources": [_ok_source("dexcom"), _suppressed_source("oura")],
        },
    }
    response = admin_client.get("/system")
    assert response.status_code == 200
    # zdroj nad prahem: čísla jako dřív (⛔ regrese formátu se nesmí stát)
    assert "připojeno 8 · čerstvých 87.5 % · medián 300 s" in response.text
    # zdroj pod prahem: ⭐ poctivá věta, ⛔ ne None
    assert "neukazujeme — připojených účtů je míň než 5" in response.text
    assert "připojeno None" not in response.text


def test_selhana_sonda_zdroje_rika_nevime_ne_none(admin_client, fake_api):
    """`state: unknown` (dotaz na zdroj spadl) ⛔ není nula ani OK."""
    fake_api.responses["/system/ingest-health"] = {
        **fake_api.responses["/system/ingest-health"],
        "state": "ok",
        "data": {"k_threshold": 5, "sources": [
            {"source_key": "libre", "kind": "realtime", "state": "unknown",
             "connected_users": None, "pipeline_state": "unknown"},
        ]},
    }
    response = admin_client.get("/system")
    assert "sonda tohohle zdroje selhala — nevíme" in response.text
    assert "připojeno None" not in response.text


# ═══════════════════════════════════════════════════════════════════════════
# 2) 🔴 „Plánované úlohy" už neslibují, že tečou data
# ═══════════════════════════════════════════════════════════════════════════

def test_napoveda_planovanych_uloh_nelze_o_toku_dat(admin_client, fake_api):
    """⛔ Původní věta „Když stojí, přestanou téct data. Ideál: ok." se čte
    obráceně („když ok, data tečou") — a to prokazatelně není pravda.

    Kontrolují se OBĚ obrazovky: karta je na Systému i na Přehledu a do
    2026-09-07 na obou slibovala totéž.
    """
    fake_api.responses["/overview"] = {
        **fake_api.responses["/overview"],
        "data": {"system": {"schedulers": "ok"},
                 "privacy": {"clinical_cards": None}},
    }
    for path in ("/system", "/"):
        text = admin_client.get(path).text
        assert "⏰ Plánované úlohy" in text, path
        assert "Když stojí, přestanou téct data." not in text, path
        assert "NEŘÍKÁ, ŽE TEČOU DATA" in text, path


# ═══════════════════════════════════════════════════════════════════════════
# 3) 🔴 Skrytá sonda `data.ingest` se konečně vykresluje
# ═══════════════════════════════════════════════════════════════════════════

def test_sonda_toku_zdroju_je_videt_i_s_duvodem(admin_client):
    """⭐ Tohle je ta odpověď na „proč je odznak nahoře ⏳ nad čtyřmi ok"."""
    response = admin_client.get("/system")
    assert "🚰 Tok dat ze zdrojů" in response.text
    assert "system.ingest[oura]" in response.text
    # Oura ve fixture mlčí tři dny → 72 h
    assert "naposledy před 72.0 h" in response.text
    # Dexcom teče → minuty, ne hodiny
    assert "naposledy před 5 min" in response.text


def test_nepouzivany_zdroj_nebarvi_platformu(admin_client):
    """⛔ Zdroj, který sem nikdy nic nedodal, ⛔ NESMÍ dostat status-badge.

    `dashboard.js` počítá stav platformy z každého `status-badge` a
    `not_instrumented` je ve `WARNING_STATES` ⇒ nepoužívaný druhý CGM by
    stránku barvil žlutě NAPOŘÁD. Přesně ta past, kvůli které je „Přehled"
    trvale žlutý od tří roadmapových karet.
    """
    assert "not_instrumented" in WARNING_STATES  # pojistka proti bezzubému testu
    text = admin_client.get("/system").text
    assert "tenhle zdroj sem nikdy nic nedodal" in text

    # Řádek toho zdroje (od jeho kódu po konec panelu) ⛔ nesmí nést odznak.
    chunk = text[text.index("system.ingest[health_connect]"):]
    for boundary in ('<div class="metric-row', "</section>"):
        cut = chunk.find(boundary)
        if cut != -1:
            chunk = chunk[:cut]
    assert "status-badge" not in chunk, chunk


def test_sonda_bez_dat_je_nevime_ne_prazdno(admin_client, fake_api):
    """Starší backend pole `ingest` neposílá ⇒ ⛔ prázdná plocha by se četla
    jako „nic se neděje". Musí tam být ❔."""
    fake_api.responses["/system"] = {
        **fake_api.responses["/system"], "data": {"ingest": []},
    }
    text = admin_client.get("/system").text
    assert "Sonda toku zdrojů nic neposlala" in text


# ═══════════════════════════════════════════════════════════════════════════
# 4) 🔴 Poplach `ingest_pipeline` — reaguje na `stale`, ⛔ nezahlcuje
# ═══════════════════════════════════════════════════════════════════════════

def _flow(key, state, age_seconds):
    return {"key": key, "kind": "daily", "state": state,
            "age_seconds": age_seconds, "freshness": state,
            "last_ingest_at": "2026-09-01T05:00:00Z"}


def _sources(flow, *, kanon_state="suppressed"):
    """Zdroje pro hlídač. `kanon_state` = co říká k-anonymizovaná karta."""
    kanon = (
        [_suppressed_source(item["key"]) for item in flow]
        if kanon_state == "suppressed"
        else [{"source_key": item["key"], "pipeline_state": kanon_state}
              for item in flow]
    )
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
        now=lambda: datetime(2026, 9, 4, 8, 0, tzinfo=timezone.utc),
    )


def test_kanon_karta_alarmuje_i_na_stale():
    """Při k≥5 hlásí karta `pipeline_state: stale` = neteče NIKOMU.
    ⛔ Do 2026-09-07 se alarmovalo jen na `unknown`."""
    result = evaluate_sources({
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "ingest": envelope(data={"sources": [{"pipeline_state": "stale"}]}),
    })
    assert result["ingest_pipeline"] is True
    assert "stale" in INGEST_FLOW_ALERT_STATES


def test_pod_prahem_k_vyhlasi_poplach_platformni_sonda():
    """⭐ JÁDRO CELÉHO BALÍKU: dvě osoby, karta celá `suppressed`, Oura tři
    dny mlčí. Do 2026-09-07 ⛔ nemohl vzniknout žádný poplach."""
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("oura", "stale", 3 * 86_400),
                  _flow("dexcom", "ok", 300)]),
        observed,
    )
    assert observed["ingest_pipeline"] is True


def test_zdroj_ktery_se_uz_nepouziva_nezvoni():
    """⚠️ ZAHLCENÍ: majitel je od 7/2026 na Dexcomu, takže Libre je měsíce
    zastaralé. Bez tohohle filtru by poplach zvonil nepřetržitě — a s ním by
    se přestal číst i ten o Ouře."""
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("libre", "stale", INGEST_EXPECTED_WITHIN_SECONDS + 86_400)]),
        observed,
    )
    assert observed["ingest_pipeline"] is False


def test_stárnouci_data_jeste_nezvoni():
    """`degraded` (aging) = ranní pohled, ⛔ ne buzení."""
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("oura", "degraded", 40 * 3600)]), observed)
    assert observed["ingest_pipeline"] is False


def test_zdroj_ktery_nikdy_nic_nedodal_nezvoni():
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("health_connect", "not_instrumented", None)]), observed)
    assert observed["ingest_pipeline"] is False


def test_zapadka_nedovoli_falesne_zotaveni():
    """⛔ Kdyby „očekáváme data" viselo jen na okně 30 dní, trvalá porucha by
    po 30 dnech z hlídání vypadla — a stavový stroj by poslal zprávu
    o ZOTAVENÍ. Poplach, který lže o vyléčení, je horší než žádný."""
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(_sources([_flow("oura", "ok", 3600)]), observed)
    assert observed["ingest_pipeline"] is False

    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("oura", "stale", INGEST_EXPECTED_WITHIN_SECONDS + 86_400)]),
        observed,
    )
    assert observed["ingest_pipeline"] is True


def test_sonda_nikdy_nerusi_poplach_z_kanon_karty():
    """⛔ `_apply_ingest_flow` smí poplach jen PŘIDAT, nikdy ho neodvolat."""
    watcher = _watcher([])
    observed = {"ingest_pipeline": True}
    watcher._apply_ingest_flow(_sources([_flow("oura", "ok", 3600)]), observed)
    assert observed["ingest_pipeline"] is True


def test_zprava_rekne_KTERY_zdroj_neteče():
    """⭐ „Oura" místo obecného „nepřitékají data" = rozdíl mezi zprávou,
    podle které se dá jednat, a zprávou, kterou musíš teprve vyšetřit."""
    watcher = _watcher([])
    observed = {}
    watcher._apply_ingest_flow(
        _sources([_flow("oura", "stale", 3 * 86_400)]), observed)
    payload = watcher._payload(
        "ingest_pipeline", "critical", datetime(2026, 9, 4, tzinfo=timezone.utc))
    assert "Oura" in payload["message"]
    assert payload["component"] == "ingest_pipeline"
    assert payload["url"].endswith("/system")


def test_zotaveni_pouziva_pravdivy_text():
    """⛔ Bez explicitního `recovery` by textové náhrady v `_payload` na nový
    text nesedly a zpráva o zotavení by dorazila se slovy „NEPŘITÉKAJÍ DATA"."""
    definition = ALERTS["ingest_pipeline"]
    assert definition.recovery == "GlucoBite dohled: data ze zdrojů zase přitékají"
    watcher = _watcher([])
    payload = watcher._payload(
        "ingest_pipeline", "recovery", datetime(2026, 9, 4, tzinfo=timezone.utc))
    assert payload["message"] == definition.recovery


def test_cely_cyklus_posle_jednu_zpravu_o_neprivadenych_datech():
    """Konec-konců: celý `run_cycle` nad reálným tvarem odpovědí."""
    sent: list[dict] = []
    flow = [_flow("oura", "stale", 3 * 86_400), _flow("dexcom", "ok", 300)]
    payloads = _sources(flow)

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
                # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach o souhlasech
                # se ⛔ nevyhlásí a pořadí fronty tím ⛔ nijak nehne.
                "/accounts-consents": {"state": "ok", "data": {}},
            }[endpoint]

        def get_patient_ops(self, token):
            return payloads["patients"]

    watcher = _watcher(sent)
    watcher._client = _Client()
    asyncio.run(watcher.run_cycle())

    ingest = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(ingest) == 1, sent
    assert "Oura" in ingest[0]["message"]
    assert ingest[0]["severity"] == "critical"


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
