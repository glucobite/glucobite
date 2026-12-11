"""⚖️🔴 SBĚR BEZ DOLOŽENÉHO SOUHLASU — poplach a dlaždice (22. 9. 2026).

PROČ TENHLE TEST EXISTUJE
-------------------------
Úlohy v ``backend/tasks/`` se od 15. 9. na souhlas **ptají**, ⛔ ale záměrně
se ⛔ **nezastavují** (fail-open — u člověka jen s Dexcomem by zastavení
znamenalo noc bez našich doplňkových alarmů). ⭐ Jediná stopa po tom stavu byl
``consent.task_missing_consent`` v logu serveru — a ten řetězec měl v celém
``admin-dashboard/`` ⛔ **nula výskytů**.
⭐⭐ *Potvrzenka bez čtenáře není potvrzenka.*

CO SE TU ZAMYKÁ (a proč zrovna tohle)
-------------------------------------
1. ⭐ Poplach vznikne ⛔ **jen z čísla, které se opravdu spočítalo**.
2. ❔ ``None`` (⛔ včetně „neodpověděla databáze") ⛔ **nevyhlásí poplach**
   — ⛔ ani ho **nezruší** (⇒ ⛔ žádná falešná zpráva o zotavení).
3. ⭐⭐ Poplach ⛔ **NEPŘIPOMÍNÁ**: *připomínka je tlak, oznámení o stavu je
   informace.* ⛔ Tenhle stav napraví ⛔ **někdo jiný** (uživatel obnovením
   souhlasu), ⇒ opakovat ho majiteli à 3 h je jen výcvik poplachy ignorovat.
4. ⛔ Zpráva ⛔ **netvrdí, že se něco vyplo** — sběr běží dál a to je ZÁMĚR.
5. ⛔ Poplach o souhlasech ⛔ **nesmí předběhnout pacienta** ve frontě.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.alerting import ALERTS, HAAlertWatcher, evaluate_sources
from app.api_client import BackendCredentials
from app.policy import (
    BEZ_PRIPOMINKY,
    CONSENT_COLLECTION_COMPONENT,
    PATIENT_ALERT_PREFIX,
)


# ── Pomocníci ───────────────────────────────────────────────────────────────

def envelope(data=None, state="ok", **extra):
    return {"state": state, "data": data, **extra}


def _prehled(pocet, *, odvolano=0, chybi=0, nevime=0):
    """Tvar, který posílá ``backend/services/reconsent_potreba.prehled_pro_dohled``."""
    return {
        "sbira_bez_souhlasu": pocet,
        "odvolano": odvolano,
        "chybi": chybi,
        "nevime": nevime,
    }


def _sources(ucty, *, patients=None):
    """Zdroje jednoho cyklu. ``ucty`` = obálka pro `/accounts-consents`."""
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "models": envelope(data={}),
        "ingest": envelope(data={}),
        "model_a": envelope(data={}),
        "shadow": envelope(data={}),
        "errors": envelope(data={}),
        "patients": envelope(data={
            "contract": "patient-ops-v1",
            "patients": patients or [],
            "worst_state": "ok",
            "counts": {},
        }),
        "accounts": ucty,
    }


class _Clock:
    def __init__(self):
        self.value = datetime(2026, 9, 22, 7, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


class _Client:
    """Dvojník backendu. ⭐ ``ucty`` se dá přepsat mezi cykly."""

    def __init__(self, ucty, patients=None):
        self.ucty = ucty
        self.patients = patients or []

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        zdroje = _sources(self.ucty, patients=self.patients)
        return {
            "/overview": zdroje["overview"],
            "/system": zdroje["system"],
            "/models": zdroje["models"],
            "/system/ingest-health": zdroje["ingest"],
            "/model-a/status": zdroje["model_a"],
            "/model-a/shadow": zdroje["shadow"],
            "/errors/top": zdroje["errors"],
            "/accounts-consents": self.ucty,
        }[endpoint]

    def get_patient_ops(self, token):
        return _sources(self.ucty, patients=self.patients)["patients"]


def _watcher(client, sent, *, clock=None):
    async def sender(url, payload):
        sent.append(payload)

    return HAAlertWatcher(
        client=client,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=clock or _Clock(),
    )


def _o_souhlasech(sent):
    return [p for p in sent if p["component"] == CONSENT_COLLECTION_COMPONENT]


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⭐ POPLACH VZNIKNE — a řekne, o co jde
# ═══════════════════════════════════════════════════════════════════════════

def test_kladny_pocet_posle_poplach_s_cislem_i_rozpadem():
    """⭐ Jádro věci: 2 účty sbírají bez souhlasu ⇒ jde ven zpráva s počtem."""
    sent: list[dict] = []
    client = _Client(envelope(data={
        "sber_bez_souhlasu": _prehled(2, odvolano=1, chybi=1),
    }))
    asyncio.run(_watcher(client, sent).run_cycle())

    zpravy = _o_souhlasech(sent)
    assert len(zpravy) == 1, sent
    assert zpravy[0]["severity"] == "critical"
    text = zpravy[0]["message"]
    assert "2" in text
    # ⭐ Rozpad podle důvodu: „odvolal" a „chybí záznam" vedou k JINÝM krokům.
    assert "odvolan" in text.lower()
    assert "chyb" in text.lower()
    # ⭐ Proklik míří tam, kde je dlaždice.
    assert zpravy[0]["url"].endswith("/accounts-consents")


def test_zprava_NETVRDI_ze_se_neco_vyplo():
    """⛔⛔ MUTAČNÍ DŮKAZ: zpráva ⛔ nesmí znít jako výpadek sběru.

    🪤 Kdyby zněla, hnal by se majitel opravovat sběr, ⭐ který funguje — a
    ⛔ minul by to jediné, co se opravit má: **požádat o obnovení souhlasu**.
    ⚠️ Táž past jako u zálohy serveru 10. 9., kde zpráva o ÚNIKU dorazila
    jako zpráva o vynechaném cronu.
    """
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(1, chybi=1)}))
    asyncio.run(_watcher(client, sent).run_cycle())

    text = _o_souhlasech(sent)[0]["message"].lower()
    for zakazane in ("zastaven", "vypnut", "přestal", "nesbír", "neteče"):
        assert zakazane not in text, f"⛔ zpráva tvrdí výpadek: {text}"
    # ⭐ A naopak MUSÍ říct, že sběr pokračuje — jinak to nikdo nepozná.
    assert "běží dál" in text


@pytest.mark.parametrize("pocet,ocekavano", [
    (1, "1 účet SBÍRÁ"),
    (2, "2 účty SBÍRAJÍ"),
    (4, "4 účty SBÍRAJÍ"),
    (5, "5 účtů SBÍRÁ"),
    (11, "11 účtů SBÍRÁ"),
])
def test_pocet_uctu_se_sklonuje_cesky(pocet, ocekavano):
    """⚠️ ⛔ Není to kosmetika: zastavit se ve tři ráno nad gramatikou
    místo nad obsahem je vteřina, kterou poplach nemá nazbyt."""
    from app.alerting import pocet_uctu_cesky
    assert pocet_uctu_cesky(pocet) == ocekavano


def test_zprava_pouziva_spravny_tvar(monkeypatch):
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(1, chybi=1)}))
    asyncio.run(_watcher(client, sent).run_cycle())
    assert "1 účet SBÍRÁ" in _o_souhlasech(sent)[0]["message"]


def test_staticky_text_rika_totez_co_dynamicky():
    """⛔ Fallback (bez rozpadu) ⛔ nesmí říkat něco jiného než plná zpráva."""
    definice = ALERTS[CONSENT_COLLECTION_COMPONENT]
    for text in (definice.message, definice.reminder, definice.recovery or ""):
        assert "vypnut" not in text.lower()
        assert "zastaven" not in text.lower()
    assert definice.path == "/accounts-consents"


# ═══════════════════════════════════════════════════════════════════════════
# 2) ⭐ NULA = ZOTAVENÍ (a smí se tvrdit, protože se spočítalo)
# ═══════════════════════════════════════════════════════════════════════════

def test_nula_po_poplachu_posle_zotaveni():
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(2, odvolano=2)}))
    watcher = _watcher(client, sent)
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(0)})
    asyncio.run(watcher.run_cycle())

    zpravy = _o_souhlasech(sent)
    assert [z["severity"] for z in zpravy] == ["critical", "recovery"]
    assert "doložený" in zpravy[1]["message"]


def test_nula_od_zacatku_neposle_nic():
    """⛔ Zdravý stav ⛔ nesmí nic posílat (jinak by se poplach přestal číst)."""
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(0)}))
    asyncio.run(_watcher(client, sent).run_cycle())
    assert _o_souhlasech(sent) == []


# ═══════════════════════════════════════════════════════════════════════════
# 3) ❔ „NEVÍME" — ⛔ ani poplach, ⛔ ani zotavení
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("ucty", [
    # ❔ Spočítat se to nepodařilo (typicky: neodpověděla databáze).
    envelope(data={"sber_bez_souhlasu": _prehled(None)}),
    # ❔ Starší backend to pole vůbec neposílá.
    envelope(data={}),
    # ❔ Nečitelná odpověď.
    envelope(data=None, state="unknown"),
    envelope(data={"sber_bez_souhlasu": _prehled(0)}, state="stale"),
    # 🔒 Návrat prahu k≥5 — backend počty lidí neposílá.
    envelope(data={"suppressed": True}, state="suppressed"),
    envelope(data={}, error_code="source_unavailable"),
    # 🪤 `bool` je podtyp `int` ⇒ ⛔ nesmí se z něj stát „1 účet".
    envelope(data={"sber_bez_souhlasu": _prehled(True)}),
    # ⛔ Nesmyslný tvar.
    envelope(data={"sber_bez_souhlasu": "hodně"}),
])
def test_nevime_nevyhlasi_poplach(ucty):
    sent: list[dict] = []
    asyncio.run(_watcher(_Client(ucty), sent).run_cycle())
    assert _o_souhlasech(sent) == [], ucty


def test_nevime_po_poplachu_NEPOSLE_FALESNE_ZOTAVENI():
    """⛔⛔ MUTAČNÍ DŮKAZ — a je to ten nejdůležitější test v souboru.

    🪤 Kdyby se ❔ ``None`` zplošťovalo na ⛔ ``False`` (nebo na nulu), dostal
    by majitel při **výpadku databáze** zprávu *„souhlas je zase doložený
    u všech účtů"* — ⭐ tedy zprávu o vyléčení stavu, o kterém dohled
    v tu chvíli ⛔ **neví vůbec nic**.
    ⭐⭐ *Poplach, který lže o vyléčení, je horší než žádný.*
    """
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(3, chybi=3)}))
    clock = _Clock()
    watcher = _watcher(client, sent, clock=clock)
    asyncio.run(watcher.run_cycle())
    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical"]

    # ❔ Databáze přestala odpovídat ⇒ ⛔ NIC dalšího.
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(None)})
    clock.advance(hours=9)
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())

    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical"]


def test_po_nevime_se_skutecne_zotaveni_porad_ohlasi():
    """⛔ PROTIPÓL: ❔ ⛔ nesmí poplach umrtvit natrvalo."""
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(1, chybi=1)}))
    watcher = _watcher(client, sent)
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(None)})
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(0)})
    asyncio.run(watcher.run_cycle())

    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical", "recovery"]


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⭐⭐ STAV, ⛔ NE PŘIPOMÍNKA
# ═══════════════════════════════════════════════════════════════════════════

def test_poplach_o_souhlasech_NEPRIPOMINA():
    """⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*

    ⛔ Tenhle stav napraví ⛔ **někdo jiný** — uživatel, až si otevře appku
    a souhlas obnoví. ⇒ Opakovat ho majiteli à 3 h by znamenalo měsíce
    hlášek, se kterými ⛔ nemůže hnout, a ⭐ naučilo by ho odklikávat
    poplachy bez čtení. ⚠️ Stav ⛔ nemizí: je trvale na `/accounts-consents`.
    """
    sent: list[dict] = []
    client = _Client(envelope(data={"sber_bez_souhlasu": _prehled(2, odvolano=2)}))
    clock = _Clock()
    watcher = _watcher(client, sent, clock=clock)
    asyncio.run(watcher.run_cycle())
    for _ in range(4):
        clock.advance(hours=4)  # ⭐ daleko za `reminder_hours=3`
        asyncio.run(watcher.run_cycle())

    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical"]


def test_zaloha_pripominat_NEPRESTALA():
    """⛔⛔ MUTAČNÍ PROTIPÓL: ⛔ `BEZ_PRIPOMINKY` ⛔ nesmí umlčet ostatní.

    🪤 Kdyby se podmínka v `run_cycle` napsala obráceně (nebo kdyby do
    `BEZ_PRIPOMINKY` spadlo něco navíc), zmizely by i připomínky o zálohách —
    ⭐ a ty jsou tam od 26. 8. právě proto, že 22 dní nikdo nic nepoznal.
    """
    sent: list[dict] = []
    client = _Client(envelope(data={}))
    clock = _Clock()
    watcher = _watcher(client, sent, clock=clock)

    def reader():
        return {"backup": {"state": "error", "reason": "stale", "age_hours": 40}}

    watcher._backup_reader = reader
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=4)
    asyncio.run(watcher.run_cycle())

    zalohy = [p["severity"] for p in sent if p["component"] == "backup"]
    assert zalohy == ["critical", "reminder"], sent


def test_v_bez_pripominky_je_jen_souhlas():
    """⛔ Seznam ⛔ nesmí nenápadně narůst — každý přírůstek je vědomé rozhodnutí."""
    assert BEZ_PRIPOMINKY == frozenset({CONSENT_COLLECTION_COMPONENT})


# ═══════════════════════════════════════════════════════════════════════════
# 5) ⛔ POŘADÍ FRONTY — souhlas ⛔ nesmí předběhnout pacienta
# ═══════════════════════════════════════════════════════════════════════════

def test_pacient_jde_pred_poplachem_o_souhlasech():
    """⚖️ Chybějící doklad o souhlasu ⛔ není mlčící noční alarm.

    ⚠️ Každý webhook má timeout 4 s na kanál a kanály jsou dva — poplach
    o souhlasech před pacientem by zprávu „tomuhle člověku nefungují alarmy"
    odsunul o sekundy.
    """
    sent: list[dict] = []
    client = _Client(
        envelope(data={"sber_bez_souhlasu": _prehled(2, odvolano=2)}),
        patients=[{
            "label": "P-000aaa",
            "state": "critical",
            "reasons": ["heartbeat_stale"],
        }],
    )
    asyncio.run(_watcher(client, sent).run_cycle())

    poradi = [p["component"] for p in sent]
    assert poradi[0] == PATIENT_ALERT_PREFIX + "P-000aaa"
    assert poradi.index(CONSENT_COLLECTION_COMPONENT) > 0


def test_evaluate_sources_o_souhlasech_nerozhoduje():
    """⛔ Klíč se vkládá ⛔ až v `_apply_consent_collection` — ⭐ proto je
    v ``observed`` **za** infra komponentami, ⛔ ne mezi nimi."""
    observed = evaluate_sources(_sources(
        envelope(data={"sber_bez_souhlasu": _prehled(5, odvolano=5)})
    ))
    assert CONSENT_COLLECTION_COMPONENT not in observed


# ═══════════════════════════════════════════════════════════════════════════
# 6) ⛔ ŽÁDNÝ IDENTIFIKÁTOR VEN
# ═══════════════════════════════════════════════════════════════════════════

def test_zprava_neobsahuje_identifikator_osoby():
    """⛔ Do notifikace jdou ⛔ jen POČTY — ⛔ nikdy „kdo"."""
    sent: list[dict] = []
    client = _Client(envelope(data={
        "sber_bez_souhlasu": _prehled(2, odvolano=1, chybi=1),
    }))
    asyncio.run(_watcher(client, sent).run_cycle())

    text = _o_souhlasech(sent)[0]["message"]
    assert "@" not in text
    assert "P-" not in text
    assert "user_id" not in text


# ═══════════════════════════════════════════════════════════════════════════
# 7) 🖥️ DLAŽDICE NA `/accounts-consents` — ⭐ stav, který ⛔ nezmizí
# ═══════════════════════════════════════════════════════════════════════════
#
# ⭐⭐ Tahle část je **protiváha** k tomu, že poplach ⛔ NEPŘIPOMÍNÁ: zpráva
# přijde jednou, ⇒ ⭐ stav musí být **trvale vidět** tady. ⛔ Bez dlaždice by
# „jen jednou" znamenalo „a pak na to zapomeň".

NADPIS_POPLACH = "Sbíráme data bez dokladu o souhlasu"
NADPIS_OK = "Každý sběr má doložený souhlas"
NADPIS_NEVIME = "Nevíme, jestli sbíráme se souhlasem"


def _karta(**extra):
    """Karta ``/accounts-consents`` v podobě, jakou posílá dnešní backend."""
    from tests.conftest import envelope as _env

    data = {
        "accounts": {"total": 2, "active": 2, "inactive": 0, "admin": 1},
        "consents": [
            {"purpose": "third_party_integrations",
             "granted": 1, "revoked": 1, "unknown": 0},
        ],
        "consent_enforcement": "disabled",
        "anonymization": {"single_subject": False, "cohort_size": 2},
    }
    data.update(extra)
    return _env(data=data)


def test_dlazdice_ukaze_poplach_i_rozpad(admin_client, fake_api):
    fake_api.responses["/accounts-consents"] = _karta(
        sber_bez_souhlasu=_prehled(2, odvolano=1, chybi=1, nevime=0)
    )
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_POPLACH in text
    assert "sber_bez_souhlasu.odvolano" in text
    assert "sber_bez_souhlasu.chybi" in text
    assert NADPIS_OK not in text, (
        "🔴 Obrazovka ukazuje zelenou hlášku a zároveň sběr bez souhlasu. "
        "⛔ Dvě protichůdná tvrzení na jedné stránce."
    )


def test_dlazdice_zezelena_az_z_doloZene_nuly(admin_client, fake_api):
    fake_api.responses["/accounts-consents"] = _karta(
        sber_bez_souhlasu=_prehled(0)
    )
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_OK in text
    assert NADPIS_POPLACH not in text
    assert NADPIS_NEVIME not in text


@pytest.mark.parametrize("prehled", [None, _prehled(None)])
def test_dlazdice_pri_NEVIME_NEZEZELENA(admin_client, fake_api, prehled):
    """⛔⛔ MUTAČNÍ DŮKAZ: ❔ ⛔ nesmí vypadat jako ✅.

    🪤 Přesně tady se dělá chyba „chybějící pole = všechno v pořádku" —
    ⭐ táž, kterou 18. 9. dostal panel se zněním souhlasů.
    """
    extra = {} if prehled is None else {"sber_bez_souhlasu": prehled}
    fake_api.responses["/accounts-consents"] = _karta(**extra)
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_NEVIME in text
    assert NADPIS_OK not in text
    assert NADPIS_POPLACH not in text


def test_dlazdice_nezamenuje_dve_ruzne_veci(admin_client, fake_api):
    """⛔ „Nemá souhlas vůbec" ⛔ není „má ho na starším znění".

    ⭐ Obě čísla musejí být na stránce **vedle sebe a odlišená** — jinak by
    se při čtení slila a majitel by řešil špatnou věc.
    """
    fake_api.responses["/accounts-consents"] = _karta(
        sber_bez_souhlasu=_prehled(1, chybi=1),
        reconsent={"lhuta_dnu": None, "zastavuje_po_lhute": False,
                   "ceka": 3, "po_lhute": None, "nejdele_ceka_dnu": 12},
    )
    text = admin_client.get("/accounts-consents").text
    assert "sber_bez_souhlasu.sbira_bez_souhlasu" in text
    assert "reconsent.ceka" in text
    assert NADPIS_POPLACH in text


def test_nevime_ma_vlastni_radek_a_neni_pricteny_k_poplachu(admin_client, fake_api):
    """⭐⭐ *„Nezeptali jsme se" ⛔ není „porušili jsme souhlas".*"""
    fake_api.responses["/accounts-consents"] = _karta(
        sber_bez_souhlasu=_prehled(0, nevime=4)
    )
    text = admin_client.get("/accounts-consents").text
    assert "sber_bez_souhlasu.nevime" in text
    # ⭐ Nula v poplachovém čísle zůstává nulou — ❔ se k ní ⛔ NEPŘIČÍTÁ.
    assert NADPIS_POPLACH not in text
    # ⚖️ V5-D (UX06, audit 2026-09-23, 26. 9. 2026): tady do té doby stálo
    # `assert NADPIS_OK in text` — test tím ZAKOTVIL chybu: zelené „Každý sběr
    # má doložený souhlas" nad 4 účty, o kterých nevíme nic. ❔ ⛔ není ✅.
    assert NADPIS_OK not in text
    assert "Ověření souhlasů není úplné" in text
