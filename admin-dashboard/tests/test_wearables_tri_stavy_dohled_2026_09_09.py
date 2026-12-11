"""⚪ WEARABLES V DOHLEDU: „nikdo to nemá" ⛔ ≠ „je to rozbité" (2026-09-09).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Rozbor ``docs/ROZBOR-WEARABLES-TRI-STAVY-2026-09-09.md`` (kap. 3, D-01 … D-12):
dohled znal u zdroje jen ``ok / degraded / stale / unknown / not_instrumented``
a všechny se odvozovaly z **věku dat**. Jenže odpojení Oury ani odpárování
Garminu data nemaže ⇒ zdroj, který dnes NIKDO nemá, byl ⏳ *stale* NAVŽDY,
barvil hlavičku Systém žlutě a hlídač na něj chtěl zvonit.

⭐ Backend 1.11.x+ posílá u wearables čtvrtý stav ``not_configured`` (z tokenů,
``wearable_source_registry``). Tenhle soubor zamyká, jak se k němu dohled chová:

  * ⛔ nikdy poplach (není v ``INGEST_FLOW_ALERT_STATES``),
  * ⛔ nikdy odznak (⇒ ``dashboard.js`` ho nevidí ⇒ nebarví platformu),
  * ⭐ řádek na `/system` ZŮSTÁVÁ (šedě, „nikdo ho nepoužívá") — tabulka je
    registr a zmizelý řádek by se nedal odlišit od rozbité sondy,
  * ⚪ na kartě pacienta bez hodinek řádek „⌚ Garmin widget" ⛔ NENÍ vůbec
    (inventář jednoho člověka, ⛔ ne registr),
  * ⭐ západka „očekávané zdroje" hlídače se z ⚪ nesytí a ⚪ z ní vypadne.

⛔ Dohled je pozorovatel: nic z toho nic nevynucuje ani neblokuje.

    cd admin-dashboard && python3 -m pytest tests/test_wearables_tri_stavy_dohled_2026_09_09.py -q
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app.alerting import HAAlertWatcher
from app.api_client import BackendCredentials
from app.policy import (
    CRITICAL_STATES,
    INGEST_FLOW_ALERT_STATES,
    INGEST_NOT_CONFIGURED,
    WARNING_STATES,
    classify_ingest,
    ingest_group_summary,
)

from tests.conftest import envelope, patient, patient_ops_data


# ── Pomocníci ───────────────────────────────────────────────────────────────

def _flow(key, state, age_seconds, kind="realtime", configured=None):
    return {
        "key": key, "kind": kind, "state": state, "age_seconds": age_seconds,
        "freshness": state,
        "last_ingest_at": None if age_seconds is None else "2026-09-09T05:00:00Z",
        "configured": configured,
    }


#: ⭐ Odpojený prsten: data 40 dní stará, token žádný ⇒ backend říká ⚪.
ODPOJENA_OURA = _flow("oura", "not_configured", 40 * 86_400, kind="daily", configured=False)


def _sources(flow):
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={"ingest": flow}),
        "models": envelope(),
        "ingest": envelope(data={"sources": [
            {"source_key": item["key"], "state": "suppressed",
             "reason": "cohort_below_k", "k_threshold": 5,
             "connected_users": None}
            for item in flow
        ]}),
        "model_a": envelope(data={}),
        "shadow": envelope(data={}),
        "errors": envelope(data={}),
        "patients": envelope(data={"contract": "patient-ops-v1", "patients": [],
                                   "worst_state": "ok", "counts": {}}),
    }


class _Clock:
    def __init__(self):
        self.value = datetime(2026, 9, 9, 7, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def _watcher(sent, *, clock=None):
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
        now=clock or _Clock(),
    )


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
                # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach o souhlasech
                # se ⛔ nevyhlásí a pořadí fronty tím ⛔ nijak nehne.
                "/accounts-consents": {"state": "ok", "data": {}},
            }[endpoint]

        def get_patient_ops(self, token):
            return payloads["patients"]

    return _Client()


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⭐ POLICY: čtvrtý stav nikdy nekřičí
# ═══════════════════════════════════════════════════════════════════════════

def test_not_configured_neni_v_zadne_mnozine_ktera_barvi_nebo_zvoni():
    """⛔ Podmínka z rozboru: `WARNING_STATES` nesmí nový stav obsahovat, jinak
    zůstane žlutá platforma. A poplach na něj ⛔ nikdy."""
    assert INGEST_NOT_CONFIGURED == "not_configured"
    assert INGEST_NOT_CONFIGURED not in WARNING_STATES
    assert INGEST_NOT_CONFIGURED not in CRITICAL_STATES
    assert INGEST_NOT_CONFIGURED not in INGEST_FLOW_ALERT_STATES


def test_classify_ingest_odpojenou_ouru_nealarmuje_a_umi_ji_pojmenovat():
    verdict = classify_ingest([("dexcom", "ok"), ("oura", "not_configured")])
    assert verdict.alerting == ()
    assert verdict.not_configured == ("oura",)
    # ⛔ A ⛔ ani jako „vyňatý" — to je jiná kategorie (HC s podmínkou návratu).
    assert verdict.exempt_silent == ()


def test_classify_ingest_nesmi_schovat_skutecnou_poruchu_vedle_bileho():
    """⛔ PROTIPÓL: Garmin stale (někdo ho má, neteče) vedle ⚪ Oury ⇒ zvoní."""
    verdict = classify_ingest([("dexcom", "ok"), ("oura", "not_configured"),
                               ("garmin", "stale")])
    assert verdict.alerting == ("garmin",)
    assert verdict.not_configured == ("oura",)


def test_cgm_not_configured_by_se_choval_jako_not_instrumented():
    """Backend CGM ⚪ dnes neposílá; kdyby začal, ⛔ nesmí to být „glykémie neteče"."""
    verdict = classify_ingest([("dexcom", "ok"), ("libre", "not_configured")])
    assert verdict.glucose_flowing is True
    assert verdict.alerting == () and verdict.cgm_backup_lost == ()


def test_souhrn_obrazovky_nese_seznam_bilych_zdroju():
    souhrn = ingest_group_summary([_flow("dexcom", "ok", 120), ODPOJENA_OURA])
    assert souhrn["not_configured"] == ["oura"]
    assert souhrn["not_configured_label"] == "Oura"
    # ⛔ Souhrn dál nemá odznak (jedna porucha se nesmí počítat dvakrát).
    assert souhrn["state"] is None


# ═══════════════════════════════════════════════════════════════════════════
# 2) ⭐ HLÍDAČ: ⚪ nezvoní, nesytí západku a umí z ní vypadnout
# ═══════════════════════════════════════════════════════════════════════════

def test_odpojena_oura_neposle_ven_nic_ani_po_hodinach():
    """⭐ Dřív: věk 40 dní > 30 ⇒ mimo západku (klid náhodou). Ale věk 5 dní
    by ji do západky dostal a `stale` by zvonilo. Teď rozhoduje STAV."""
    sent: list[dict] = []
    clock = _Clock()
    flow = [_flow("dexcom", "ok", 120),
            _flow("oura", "not_configured", 5 * 86_400, kind="daily", configured=False)]
    watcher = _watcher(sent, clock=clock)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=3, minutes=1)
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []
    # ⭐ Západka „očekávané zdroje" ⚪ nezná — i když věk dat je v okně 30 dní.
    assert "oura" not in watcher._ingest_expected
    assert "dexcom" in watcher._ingest_expected
    # ⛔ Pojistka proti bezzubému testu: cyklus opravdu hodnotil.
    assert watcher._critical["ingest_pipeline"] is False


def test_odpojeni_za_behu_poplachu_ukonci_poplach_poctivou_vetou():
    """Oura mlčí ⇒ poplach. Uživatel ji ODPOJÍ ⇒ backend řekne ⚪.
    Stavový stroj pošle „zotavení" — ⛔ ale text „data zase přitékají" by lhal.
    ⭐ Věta musí říct, že se přestalo čekat, ⛔ ne že přiteklo."""
    sent: list[dict] = []
    clock = _Clock()
    watcher = _watcher(sent, clock=clock)

    # 1. cyklus: Oura připojená a 80 h stará ⇒ poplach ven.
    watcher._client = _client_for(_sources([
        _flow("dexcom", "ok", 120),
        _flow("oura", "stale", 80 * 3600, kind="daily", configured=True),
    ]))
    asyncio.run(watcher.run_cycle())
    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1 and zpravy[0]["severity"] == "critical"
    assert "oura" in watcher._ingest_expected

    # 2. cyklus: odpojená ⇒ ⚪ (data pořád stará, jen bez tokenu).
    clock.advance(minutes=5)
    watcher._client = _client_for(_sources([
        _flow("dexcom", "ok", 120),
        _flow("oura", "not_configured", 80 * 3600, kind="daily", configured=False),
    ]))
    asyncio.run(watcher.run_cycle())
    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert [z["severity"] for z in zpravy] == ["critical", "recovery"]
    assert "nikdo nepoužívá" in zpravy[1]["message"]
    assert "Oura" in zpravy[1]["message"]
    assert "zase přitékají" not in zpravy[1]["message"]
    # ⭐ A ze západky vypadla — kdyby zůstala, po opětovném připojení by se
    # čekalo na základě zastaralé paměti, ⛔ ne dat.
    assert "oura" not in watcher._ingest_expected

    # 3. cyklus: nic dalšího (⛔ žádná připomínka o zdroji, který nikdo nemá).
    clock.advance(hours=3, minutes=1)
    asyncio.run(watcher.run_cycle())
    assert len([p for p in sent if p["component"] == "ingest_pipeline"]) == 2


def test_skutecne_zotaveni_ma_dal_puvodni_vetu():
    """⛔ Poctivá věta je JEN pro odpojení. Když data opravdu přitečou, zůstává
    statické „zase přitékají" — oprava nesmí vzít pravdivé zotavení."""
    sent: list[dict] = []
    clock = _Clock()
    watcher = _watcher(sent, clock=clock)
    watcher._client = _client_for(_sources([
        _flow("dexcom", "ok", 120),
        _flow("oura", "stale", 80 * 3600, kind="daily", configured=True),
    ]))
    asyncio.run(watcher.run_cycle())
    clock.advance(minutes=5)
    watcher._client = _client_for(_sources([
        _flow("dexcom", "ok", 120),
        _flow("oura", "ok", 600, kind="daily", configured=True),
    ]))
    asyncio.run(watcher.run_cycle())
    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert [z["severity"] for z in zpravy] == ["critical", "recovery"]
    assert "zase přitékají" in zpravy[1]["message"]


def test_starsi_backend_bez_pole_configured_se_chova_jako_driv():
    """Zpětná kompatibilita: bez `configured` a bez stavu ⚪ zvoní stale Oura
    přesně tak jako 1.–4. 9. (výpadek, kvůli kterému `ingest_flow` vznikl)."""
    sent: list[dict] = []
    watcher = _watcher(sent)
    flow = [_flow("dexcom", "ok", 120), _flow("oura", "stale", 80 * 3600, kind="daily")]
    for item in flow:
        item.pop("configured")
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())
    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1 and "Oura" in zpravy[0]["message"]


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐ OBRAZOVKA `/system`: šedý řádek bez odznaku, ⛔ ne ⏳ a ⛔ ne ❔
# ═══════════════════════════════════════════════════════════════════════════

def _radek(html: str, code: str) -> str:
    """Výřez JEDNOHO `metric-row` podle jeho `metric-code` (od `<div
    class="metric-row` po konec nápovědy). ⚠️ Stránka má i jiné řádky se
    stavem `not_configured` (sekundární kanál hlídače) a dlouhé nápovědy —
    tvrzení se proto ověřují na řádku, ⛔ ne na celé stránce."""
    i = html.index(code)
    start = html.rfind('<div class="metric-row', 0, i)
    end = html.find("</details>", i)
    assert start != -1 and end != -1, code
    return html[start:end]


def test_system_kresli_bily_radek_bez_odznaku(admin_client, fake_api):
    fake_api.responses["/system"] = envelope(data={"ingest": [
        _flow("dexcom", "ok", 300.0), ODPOJENA_OURA,
        _flow("garmin", "ok", 120.0, configured=True),
    ]})
    html = admin_client.get("/system").text
    oura = _radek(html, "system.ingest[oura]")

    # ⭐ Řádek ZŮSTÁVÁ a říká proč mlčí (i s věkem dat jako kontextem).
    assert "nikdo ho nepoužívá" in oura
    assert "před 40 dny" in oura
    # ⛔ Žádný odznak, který by `dashboard.js` započítal do stavu platformy.
    assert "status-badge" not in oura
    assert 'class="metric-row state-' not in oura
    # ⛔ A ⛔ nesmí to být ⏳ zastaralé ani ❔ nevíme — to je celý smysl.
    assert "Zastaralé" not in oura and "❔" not in oura
    # ⭐ Sousední zdravý řádek má odznak dál (oprava nesmí umlčet zbytek).
    assert "status-badge state-ok" in _radek(html, "system.ingest[garmin]")


def test_system_nekdo_ma_ale_nikdy_nic_nedorazilo_je_videt(admin_client, fake_api):
    """⚠️ Opačná díra: Garmin má aktivní token, ale platformně nikdy nic.
    Vidět ANO (věta), odznak NE (o poruše rozhoduje per-uživatelský watchdog)."""
    fake_api.responses["/system"] = envelope(data={"ingest": [
        _flow("dexcom", "ok", 300.0),
        _flow("garmin", "not_instrumented", None, configured=True),
    ]})
    garmin = _radek(admin_client.get("/system").text, "system.ingest[garmin]")
    assert "přitom ho někdo má připojený" in garmin
    assert "status-badge" not in garmin


def test_system_bez_pole_configured_kresli_jako_driv(admin_client, fake_api):
    """Starší backend: `not_instrumented` bez `configured` = původní věta."""
    # default conftest: Health Connect `not_instrumented` bez `configured`
    hc = _radek(admin_client.get("/system").text, "system.ingest[health_connect]")
    assert "tenhle zdroj sem nikdy nic nedodal" in hc
    assert "nikdo ho nepoužívá" not in hc.split("<details")[0]
    assert "status-badge" not in hc


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⚪ KARTA PACIENTA: bez hodinek ⛔ žádný řádek widgetu (D-12)
# ═══════════════════════════════════════════════════════════════════════════

def _s_hodinkami(has_garmin):
    row = patient(label="P-aa11bb")
    row["app"] = {**row["app"], "has_garmin": has_garmin}
    return row


def test_pacient_bez_hodinek_nema_radek_widgetu(admin_client, fake_api):
    fake_api.patient_ops = envelope(data=patient_ops_data([_s_hodinkami(False)]))
    html = admin_client.get("/patients").text
    assert "app.widget_version" not in html
    assert "Garmin widget" not in html
    # ⛔ A ⛔ nesmí kvůli tomu zmizet zbytek inventáře.
    assert "app.version" in html
    assert "hodinky se neozvaly" not in html.lower()


def test_pacient_s_hodinkami_ma_radek_jako_driv(admin_client, fake_api):
    fake_api.patient_ops = envelope(data=patient_ops_data([_s_hodinkami(True)]))
    html = admin_client.get("/patients").text
    assert "app.widget_version" in html


def test_nevime_znamena_radek_s_otaznikem_ne_skryti(admin_client, fake_api):
    """⭐ `None` (starší backend / selhaný dotaz) ⛔ není „nemá hodinky" —
    o tom, o kom nic nevíme, se dál kreslí ❔. Totéž bez klíče vůbec."""
    fake_api.patient_ops = envelope(data=patient_ops_data([_s_hodinkami(None)]))
    assert "app.widget_version" in admin_client.get("/patients").text
    fake_api.patient_ops = envelope(data=patient_ops_data([patient()]))
    assert "app.widget_version" in admin_client.get("/patients").text


def test_has_garmin_projde_sitem_soukromi(admin_client, fake_api):
    """`has_garmin` je bool ⇒ fail-closed síto (žádný float, jen známé klíče
    první úrovně) ho pustí. Kdyby ne, celá stránka by spadla do „nevíme"."""
    fake_api.patient_ops = envelope(data=patient_ops_data([_s_hodinkami(False)]))
    html = admin_client.get("/patients").text
    assert "P-aa11bb" in html
    assert "patient_ops_contract_mismatch" not in html
