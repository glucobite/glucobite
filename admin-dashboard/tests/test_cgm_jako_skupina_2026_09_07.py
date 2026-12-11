"""⭐⭐ CGM SE HLÍDÁ JAKO SKUPINA — „vím, kolik mám cukru?" (2026-09-07).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
7. 9. 2026 ráno poslal čerstvě nasazený poplach `ingest_flow` do Home
Assistanta::

    7:35   NEPŘITÉKAJÍ DATA — Libre, Health Connect
    10:36  data pořád nepřitékají (Libre, Health Connect, déle než 3 h)

a panel „🚰 Tok dat ze zdrojů" ukazoval ve stejnou chvíli **pravdu**::

    Dexcom          před 2 min      ✅
    Libre           před 255,0 h    ⏳     ← 10,6 dne
    Garmin          před 2 min      ✅
    Oura            před 33,1 h     ✅
    Health Connect  před 149,8 h    ⏳     ← 6,2 dne

⇒ ⭐ **Poplach nelhal.** ⛔ Ale byl k ničemu: majitel je od 7/2026 na Dexcomu
a Libre ⛔ nepoužívá ⇒ zvonilo by to **napořád**. ⚠️ 📌 A projekt má tvrdé
poučení (shadow párování 25. 8.): **poplach, který chodí pořád, se přestane
číst — a s ním i ten, na kterém záleží.**

⭐ Otázka není *„teče Libre?"*, ale ⭐⭐ *„VÍM, KOLIK MÁM CUKRU?"*. Proto dvě
úrovně, ⛔ ne jedna:

===================  ==========================================  =============
🔴 poplach ven       ⛔ ŽÁDNÝ CGM zdroj nemá čerstvá data         HA + deadman
⚠️ tichá poznámka    jeden ze dvou mlčí ⇒ ⛔ ztráta zálohy        ⛔ JEN panel
===================  ==========================================  =============

🩺 A Health Connect je **dočasně** z hlídání čerstvosti venku: jeho data dnes
odesílá jen ruční stažení jedné obrazovky prstem, takže zestárnou VŽDYCKY —
takový zdroj se na čerstvost hlídat ⛔ nedá. ⭐ Podmínka návratu je zapsaná
přímo v kódu (`policy.INGEST_FRESHNESS_EXEMPT`), ⛔ ne v hlavě.

    cd admin-dashboard && python3 -m pytest tests/test_cgm_jako_skupina_2026_09_07.py -q
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app.alerting import HAAlertWatcher, evaluate_sources
from app.api_client import BackendCredentials
from app.policy import (
    CGM_INGEST_SOURCES,
    INGEST_FRESHNESS_EXEMPT,
    classify_ingest,
    ingest_group_summary,
)

from tests.conftest import envelope


# ── Pomocníci ───────────────────────────────────────────────────────────────

def _flow(key, state, age_seconds, kind="realtime"):
    return {
        "key": key, "kind": kind, "state": state, "age_seconds": age_seconds,
        "freshness": state,
        "last_ingest_at": None if age_seconds is None else "2026-09-07T05:00:00Z",
    }


#: ⭐ PŘESNĚ TO, CO BYLO 7. 9. 2026 V 7:35 NA OBRAZOVCE. ⛔ Nevymýšlet si
#: hezčí čísla — celý smysl tohohle souboru je zamknout tuhle jednu situaci.
RANO_7_ZARI = [
    _flow("dexcom", "ok", 2 * 60),
    _flow("libre", "stale", 255.0 * 3600),
    _flow("garmin", "ok", 2 * 60),
    _flow("oura", "ok", 33.1 * 3600, kind="daily"),
    _flow("health_connect", "stale", 149.8 * 3600, kind="daily"),
]


def _sources(flow, *, kanon=None):
    """Odpovědi backendu pro hlídač. `kanon` = k-anonymizovaná karta."""
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={"ingest": flow}),
        "models": envelope(),
        "ingest": envelope(data={"sources": kanon if kanon is not None else [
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
        self.value = datetime(2026, 9, 7, 7, 35, tzinfo=timezone.utc)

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
# 1) ⭐⭐ APLNĚ KONKRÉTNĚ: RÁNO 7. 9. 2026 — ⛔ ŽÁDNÝ POPLACH VEN
# ═══════════════════════════════════════════════════════════════════════════

def test_dnesni_rano_neposle_ven_nic():
    """Dexcom 2 min ✅ + Libre 255 h ⏳ ⇒ ⛔ žádná zpráva o toku dat.

    ⭐ TOHLE je ta zpráva, která ráno neměla chodit. Pacient má glykémii
    z Dexcomu; Libre je záloha, o kterou přišel — a to se řeší ráno, ⛔ ne
    webhookem.
    """
    sent: list[dict] = []
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources(RANO_7_ZARI))
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []
    # ⛔ Pojistka proti bezzubému testu: cyklus opravdu proběhl a hodnotil.
    assert watcher._critical["ingest_pipeline"] is False


def test_ani_pripominka_po_hodinach_nedorazi():
    """⛔ Připomínka á 3 h je přesně to, co ráno v 10:36 dorazilo podruhé.

    Stavový stroj ji posílá jen u komponent, které jsou `critical` — takže
    když skupinové pravidlo funguje, ⛔ nemá se co vracet.
    """
    sent: list[dict] = []
    clock = _Clock()
    watcher = _watcher(sent, clock=clock)
    watcher._client = _client_for(_sources(RANO_7_ZARI))
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=3, minutes=1)
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []


def test_oba_cgm_mlci_je_poplach_a_zprava_to_rekne_narovinu():
    """⭐ PROTIPÓL: když mlčí OBA, ⛔ to už není ztráta zálohy, ale slepota."""
    sent: list[dict] = []
    flow = [
        _flow("dexcom", "stale", 4 * 3600),
        _flow("libre", "stale", 255.0 * 3600),
        _flow("garmin", "ok", 120),
    ]
    watcher = _watcher(sent)
    # Západka: oba CGM zdroje kdysi tekly (ve 30denním okně), takže se hlídají.
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())

    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1, sent
    assert zpravy[0]["severity"] == "critical"
    # ⭐ „NEPŘITÉKÁ GLYKÉMIE" ≠ „nepřitékají data": rozdíl mezi ranní opravou
    # a nočním zásahem musí být čitelný ze zprávy, ⛔ ne až z dohledu.
    assert "NEPŘITÉKÁ GLYKÉMIE" in zpravy[0]["message"]
    assert "Dexcom" in zpravy[0]["message"] and "Libre" in zpravy[0]["message"]


def test_pripominka_pri_slepote_uz_dorazi():
    """⛔ Opačná pojistka k testu výš: mlčení se ⛔ nesmí stát pravidlem."""
    sent: list[dict] = []
    clock = _Clock()
    flow = [_flow("dexcom", "stale", 4 * 3600), _flow("libre", "stale", 5 * 3600)]
    watcher = _watcher(sent, clock=clock)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=3, minutes=1)
    asyncio.run(watcher.run_cycle())

    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert [z["severity"] for z in zpravy] == ["critical", "reminder"]
    assert "glykémie pořád nepřitéká" in zpravy[1]["message"]


def test_zprava_nemicha_cgm_a_ostatni_do_jedne_zavorky():
    """⛔ „mlčí VŠECHNY CGM zdroje (Dexcom, Libre, Oura)" by tvrdilo, že Oura
    je CGM. ⚠️ Nepřesnost ve větě, kterou čteš ve tři ráno, je chyba."""
    sent: list[dict] = []
    flow = [
        _flow("dexcom", "stale", 4 * 3600),
        _flow("libre", "stale", 5 * 3600),
        _flow("oura", "stale", 80 * 3600, kind="daily"),
    ]
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())

    zprava = [p for p in sent if p["component"] == "ingest_pipeline"][0]["message"]
    assert "mlčí VŠECHNY CGM zdroje (Dexcom, Libre)" in zprava
    assert "mlčí i Oura" in zprava


def test_nectgm_zdroj_zustava_sam_za_sebe():
    """⛔ Skupina je JEN pro CGM. Oura mlčí ⇒ poplach, i když cukr teče.

    (Přesně ten výpadek 1.–4. 9., kvůli kterému celý `ingest_flow` vznikl.)
    """
    sent: list[dict] = []
    flow = [_flow("dexcom", "ok", 120), _flow("oura", "stale", 80 * 3600, kind="daily")]
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())

    zpravy = [p for p in sent if p["component"] == "ingest_pipeline"]
    assert len(zpravy) == 1, sent
    assert "Oura" in zpravy[0]["message"]
    # ⛔ A ⛔ NE textem o glykémii — ta teče.
    assert "NEPŘITÉKÁ GLYKÉMIE" not in zpravy[0]["message"]
    assert "garmin" not in CGM_INGEST_SOURCES and "oura" not in CGM_INGEST_SOURCES


# ═══════════════════════════════════════════════════════════════════════════
# 2) 🩺 HEALTH CONNECT — dočasně mimo hlídání, ⭐ s podmínkou návratu
# ═══════════════════════════════════════════════════════════════════════════

def test_health_connect_sam_o_sobe_nezvoni():
    """⛔ HC odesílá jen ruční stažení obrazovky ⇒ zestárne VŽDYCKY."""
    sent: list[dict] = []
    flow = [_flow("dexcom", "ok", 120), _flow("health_connect", "stale", 149.8 * 3600)]
    watcher = _watcher(sent)
    watcher._client = _client_for(_sources(flow))
    asyncio.run(watcher.run_cycle())

    assert [p for p in sent if p["component"] == "ingest_pipeline"] == []


def test_vyrazeni_ma_v_kodu_zapsanou_podminku_navratu():
    """⚠️ ⛔ „Dočasně" bez podmínky je navždy.

    ⭐ Proto u každého vyňatého zdroje MUSÍ být věta, podle které se pozná,
    že vyřazení skončilo. ⛔ Kdyby stačil holý seznam klíčů, zůstal by tam
    Health Connect i po opravě mobilu — a hlídání by se nikdy nevrátilo.
    """
    assert set(INGEST_FRESHNESS_EXEMPT) == {"health_connect"}
    for key, reason in INGEST_FRESHNESS_EXEMPT.items():
        assert "VRÁTIT" in reason, key
        # ⛔ Vágní jednořádkovka je horší než žádná — čtenář si domyslí.
        assert len(reason) > 120, key


def test_vraceni_hc_do_hlidani_je_smazani_jednoho_radku():
    """⭐ Až mobil začne HC číst při každém probuzení, stačí smazat klíč.

    Test to simuluje (dočasným vyprázdněním slovníku) a ověřuje, že se
    poplach ⭐ opravdu vrátí — ⛔ tedy že vyřazení nikde jinde „nezatuhlo".
    """
    original = dict(INGEST_FRESHNESS_EXEMPT)
    INGEST_FRESHNESS_EXEMPT.clear()
    try:
        verdict = classify_ingest([("dexcom", "ok"),
                                   ("health_connect", "stale")])
        assert verdict.alerting == ("health_connect",)
    finally:
        INGEST_FRESHNESS_EXEMPT.clear()
        INGEST_FRESHNESS_EXEMPT.update(original)

    # a zpátky ve výchozím stavu ⛔ nezvoní
    assert classify_ingest([("dexcom", "ok"),
                            ("health_connect", "stale")]).alerting == ()


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐ SAMOTNÉ PRAVIDLO (`policy.classify_ingest`)
# ═══════════════════════════════════════════════════════════════════════════

def test_jeden_ze_dvou_je_ztracena_zaloha_ne_poplach():
    verdict = classify_ingest([("dexcom", "ok"), ("libre", "stale")])
    assert verdict.alerting == ()
    assert verdict.cgm_backup_lost == ("libre",)
    assert verdict.cgm_flowing == ("dexcom",)
    assert verdict.glucose_flowing is True


def test_stárnouci_glykemie_porad_tece():
    """⚠️ `degraded` = data stárnou (15–30 min). ⭐ Pořád to TEČE."""
    verdict = classify_ingest([("dexcom", "degraded"), ("libre", "stale")])
    assert verdict.glucose_flowing is True
    assert verdict.alerting == ()


def test_nepouzivany_druhy_senzor_nedrzi_skupinu_v_porse():
    """⛔ Zdroj, který sem nikdy nic nedodal, ⛔ není výpadek."""
    verdict = classify_ingest([("dexcom", "ok"),
                               ("libre", "not_instrumented")])
    assert verdict.glucose_flowing is True
    assert verdict.alerting == () and verdict.cgm_backup_lost == ()


def test_zadny_cgm_zdroj_neni_nevime_ne_ne():
    """⛔ ŽÁDNÝ CGM řádek ⇒ o glykémii ⛔ NETVRDÍME NIC (`None`), ⛔ ne „ne"."""
    verdict = classify_ingest([("libre", "not_instrumented"),
                               ("dexcom", "not_instrumented")])
    assert verdict.glucose_flowing is None
    assert verdict.alerting == ()


def test_selhana_sonda_je_taky_slepota():
    """`unknown` (sonda spadla) ⛔ není „asi to teče"."""
    verdict = classify_ingest([("dexcom", "unknown"), ("libre", "stale")])
    assert verdict.glucose_flowing is False
    assert set(verdict.alerting) == {"dexcom", "libre"}


def test_zapadka_omezuje_ktere_zdroje_smi_zvonit():
    """`watched` = ⭐ „máme důvod čekat data" (`_ingest_expected`)."""
    rows = [("dexcom", "stale"), ("libre", "stale")]
    assert set(classify_ingest(rows, watched={"dexcom"}).alerting) == {"dexcom"}
    assert classify_ingest(rows, watched=set()).alerting == ()
    # ⭐ Skupinový verdikt se západkou ⛔ nemění: glykémie neteče tak jako tak.
    assert classify_ingest(rows, watched=set()).glucose_flowing is False


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⭐ K-ANONYMIZOVANÁ KARTA POUŽÍVÁ TOTÉŽ PRAVIDLO
# ═══════════════════════════════════════════════════════════════════════════

def test_kanon_karta_taky_hlida_cgm_jako_skupinu():
    """⭐ Karta `/system/ingest-health` používá TOTÉŽ skupinové pravidlo.

    ⚠️ 2026-09-18: do té doby byla tahle větev v provozu umlčená prahem k≥5
    („až kohorta povyroste, ožije"). ⭐ Ožila dřív a jinak — práh se SUNDAL
    (rozhodnutí majitele). ⛔ Test je tím jen důležitější: kdyby větev zůstala
    per-zdrojová, vrátila by se ranní chyba ze 7. 9. zadními vrátky.
    ⛔ Brzdu „očekávané zdroje" hlídá `tests/test_prah_sundan_anonymizace_2026_09_18.py`.
    """
    result = evaluate_sources({
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "ingest": envelope(data={"sources": [
            {"source_key": "dexcom", "pipeline_state": "ok"},
            {"source_key": "libre", "pipeline_state": "stale"},
        ]}),
    })
    assert result["ingest_pipeline"] is False


def test_kanon_karta_zvoni_kdyz_mlci_oba():
    result = evaluate_sources({
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "ingest": envelope(data={"sources": [
            {"source_key": "dexcom", "pipeline_state": "stale"},
            {"source_key": "libre", "pipeline_state": "stale"},
        ]}),
    })
    assert result["ingest_pipeline"] is True


def test_kanon_radek_bez_klice_se_chova_jako_driv():
    """⚠️ Karta u části řádků `source_key` neposílá. ⭐ Fail-safe směr:
    neznámý zdroj radši ohlásíme, než abychom ho tiše schovali do skupiny."""
    result = evaluate_sources({
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "ingest": envelope(data={"sources": [{"pipeline_state": "stale"}]}),
    })
    assert result["ingest_pipeline"] is True


# ═══════════════════════════════════════════════════════════════════════════
# 5) ⭐ NA OBRAZOVCE JE VIDĚT, ŽE LIBRE MLČÍ (⛔ i když se nezvoní)
# ═══════════════════════════════════════════════════════════════════════════

def test_souhrn_rekne_ze_glykemie_tece_a_zaloha_mlci():
    souhrn = ingest_group_summary(RANO_7_ZARI)
    assert "Glykémie teče" in souhrn["text"] and "Dexcom" in souhrn["text"]
    assert "ZÁLOHA MLČÍ" in souhrn["text"] and "Libre" in souhrn["text"]
    assert souhrn["glucose_flowing"] is True
    # 🩺 A rovnou i důvod, proč Health Connect nezvoní.
    assert [item["key"] for item in souhrn["exempt"]] == ["health_connect"]


def test_souhrn_pri_slepote_mluvi_narovinu():
    souhrn = ingest_group_summary([_flow("dexcom", "stale", 4 * 3600),
                                   _flow("libre", "stale", 255 * 3600)])
    assert "NEVÍME, KOLIK JE CUKRU" in souhrn["text"]
    assert souhrn["glucose_flowing"] is False


def test_souhrn_neni_urazlivy_kdyz_neni_z_ceho(admin_client):
    """⛔ Rozbitá/prázdná odpověď ⛔ NESMÍ shodit `/system`. Dohled je
    pozorovatel — ⛔ nesmí spadnout."""
    for vstup in (None, [], "nesmysl", [None, 42, {"key": None}]):
        souhrn = ingest_group_summary(vstup)
        assert souhrn["glucose_flowing"] is None
        assert souhrn["state"] is None
    assert admin_client.get("/system").status_code == 200


def test_panel_ukazuje_skupinovy_verdikt_i_mlcici_libre(admin_client, fake_api):
    """⭐ Celá obrazovka nad PŘESNĚ ranními daly ze 7. 9."""
    fake_api.responses["/system"] = {
        **fake_api.responses["/system"], "data": {"ingest": RANO_7_ZARI},
    }
    text = admin_client.get("/system").text

    assert "🩸 Glykémie (CGM jako skupina)" in text
    assert "ZÁLOHA MLČÍ" in text
    # ⛔ Řádek Libre zůstává vidět i s časem — ⭐ nic se neskrývá.
    assert "system.ingest[libre]" in text
    assert "naposledy před 255.0 h" in text
    # 🩺 Health Connect je vidět taky, ⭐ i s podmínkou návratu do hlídání.
    assert "system.ingest[health_connect]" in text
    assert "Dočasně bez hlídání čerstvosti" in text
    assert "VRÁTIT DO HLÍDÁNÍ" in text


def test_skupinovy_radek_nebarvi_platformu(admin_client, fake_api):
    """⛔ `dashboard.js` počítá stav platformy z odznaků `status-badge`.

    Řádky zdrojů svůj odznak už mají ⇒ kdyby ho měl i souhrn, byla by jedna
    porucha započítaná dvakrát — a ⚠️ „ztratili jsme zálohu" by barvilo
    platformu, přestože se kvůli tomu ⛔ schválně nebudí.
    """
    fake_api.responses["/system"] = {
        **fake_api.responses["/system"], "data": {"ingest": RANO_7_ZARI},
    }
    text = admin_client.get("/system").text

    chunk = text[text.index("ingest.cgm_group"):]
    cut = chunk.find('<div class="metric-row')
    if cut != -1:
        chunk = chunk[:cut]
    assert "status-badge" not in chunk, chunk


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
