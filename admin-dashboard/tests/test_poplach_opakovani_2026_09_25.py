"""V1-H2 (audit 2026-09-25) — poplach dohledu se ⛔ neztratí a deadman ⛔ nelže.

⭐ SECOPS04 — NEODESLANÝ POPLACH SE POČÍTAL JAKO ODESLANÝ
    Do dneška `run_cycle` zapsal nový stav (`_critical`) i čas odeslání
    (`_last_sent_at`) ⛔ PŘED pokusem o doručení a `_deliver` každou chybu
    spolkl. Když ve chvíli, kdy se pacientovi zastaví hlídání, zrovna nejde
    Home Assistant, další cyklus už viděl „stav se nezměnil" ⇒ ⛔ nic, první
    zpráva až připomínkou za 3 h — a u komponent `policy.bez_pripominky`
    (souhlasy, 📱 stará APK) ⛔ NIKDY.
    ⇒ Stav i čas se zapíšou ⭐ AŽ PO úspěšném doručení (aspoň jedním kanálem);
      jinak se vrátí předchozí stav a další cyklus (5 min) to zkusí znovu.

⭐ SECOPS18 — DEADMAN PING PŘI ZTRÁTĚ OPRÁVNĚNÍ
    Když hlídač přijde o práva (změněný servisní klíč, odebraný admin), vrací
    backend 401/403, `backend` ⛔ není „nedostupný" (to je správně — viz níž)
    ⇒ ping „vše v pořádku" dál odcházel, přestože dohled nevidí ⛔ nic.
    ⇒ Ping ⭐ jen po úspěšné autentizaci a s platnými daty (overview + patients).
    ⇒ Trvalá ztráta oprávnění (≥ 2 cykly po sobě) = komponenta `watcher_auth`.
    ⛔ 401/403 se ⛔ NEPOČÍTÁ jako „backend nedostupný" (proverka F: každá
       expirace access tokenu by jinak vyrobila falešný kritický poplach
       + zotavení). Jediný 401 cyklus (expirace tokenu) ⇒ ⛔ žádná zpráva.
"""
from __future__ import annotations

import pytest

import asyncio
from datetime import datetime, timedelta, timezone

from app.alerting import HAAlertWatcher
from app.api_client import ApiError, BackendCredentials
from app.policy import APK_OUTDATED_PREFIX, PATIENT_ALERT_PREFIX, bez_pripominky
from app.versions import APP_COMPATIBILITY, CURRENT_APP_VERSION, VERDICT_OLDER_OK
from tests.conftest import envelope, patient, patient_ops_data

HA = "https://ha.test/api/webhook/secret"
NTFY = "https://ntfy.test/glucobite-secret"
PING = "https://hc-ping.test/uuid"
# 🪤 26. 9. 2026 (bump 1.15.0, B1): literál "1.14.0" se při vydání 1.15.0
# rovnal `_STARSI_OMEZENA` (první ⚠️ řádek matice) ⇒ „stará" APK byla aktuální
# a poplach nepřišel. ⇒ nejnovější z CURRENT_APP_VERSION, ⛔ ne literál.
_LATEST = CURRENT_APP_VERSION
_STARSI_OMEZENA = "0.9.9"  # U12 / D2 A: syntetický `older_ok` (viz fixture níž)


# 🔴 U12 / D2 A (18. 10. 2026): od K-U11-1 jsou VŠECHNA vydaná APK pod 1.32.0
# „⛔ známá závada" ⇒ v matici už ⛔ není řádek `older_ok`, na kterém by se dalo
# ověřit chování „⚠️ starší s omezeními". Chování dohledu se tím nemění,
# jen chybí reálný příklad ⇒ test si přidá SYNTETICKÝ řádek (jen po dobu testu,
# `monkeypatch`, matice v app/ se nemění).
_SYNTETICKA_OMEZENA = "0.9.9"


@pytest.fixture(autouse=True)
def _synteticky_radek_older_ok(monkeypatch):
    monkeypatch.setitem(APP_COMPATIBILITY, _SYNTETICKA_OMEZENA, {
        "verdict": VERDICT_OLDER_OK,
        "prestava_fungovat": "syntetický řádek testu — chybí funkce X",
        "note": "⚠️ Syntetický řádek testu: funguje, jen chybí funkce X.",
    })


class _Clock:
    def __init__(self):
        self.value = datetime(2026, 9, 25, 1, 0, tzinfo=timezone.utc)  # 3:00 v noci

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def _system(latest=None):
    data = {
        "database": {"state": "ok"},
        "migrations": {"state": "ok"},
        "schedulers": {"state": "ok"},
    }
    if latest:
        data["backend"] = {"version": "1.28.0", "latest_app_version": latest}
    return envelope(data=data)


class _Client:
    """Dvojník backendu. `auth_fail` = každé čtení vrátí 401 (login projde)."""

    def __init__(self, patients=None, *, system=None):
        self.patients = patients if patients is not None else []
        self.system = system or _system()
        self.auth_fail = False
        self.login_error: str | None = None
        self.logins = 0

    def login(self, username, password):
        self.logins += 1
        if self.login_error:
            raise ApiError(self.login_error, 401)
        return BackendCredentials("jwt", "refresh")

    @staticmethod
    def _401():
        # Přesně to, co vrátí `DashboardApiClient.get` na HTTP 401.
        from app.api_client import DashboardApiClient

        return DashboardApiClient._unknown_envelope("unauthenticated")

    def get(self, endpoint, token, *, window=None):
        if self.auth_fail:
            return self._401()
        prazdno = envelope(data={})
        return {
            "/overview": envelope(data={"system": {"database": {"state": "ok"}}}),
            "/system": self.system,
            "/models": prazdno,
            "/system/ingest-health": prazdno,
            "/model-a/status": prazdno,
            "/model-a/shadow": prazdno,
            "/errors/top": prazdno,
            "/accounts-consents": prazdno,
        }[endpoint]

    def get_patient_ops(self, token):
        if self.auth_fail:
            return self._401()
        return envelope(data=patient_ops_data(patients=self.patients))


class _Sender:
    """Webhook, který umí na zadaný počet pokusů „umřít" (výpadek HA)."""

    def __init__(self, fail_first=0, *, fail_urls=None):
        self.fail_first = fail_first
        self.fail_urls = fail_urls  # None = selhává všechno; jinak jen tyhle URL
        self.attempts: list[tuple[str, dict]] = []
        self.delivered: list[tuple[str, dict]] = []

    async def __call__(self, url, payload):
        self.attempts.append((url, payload))
        if self.fail_first > 0 and (self.fail_urls is None or url in self.fail_urls):
            if self.fail_urls is None:
                self.fail_first -= 1
            raise OSError("synthetic HA outage")
        self.delivered.append((url, payload))


def _watcher(client, sender, clock, *, secondary=None, pings=None):
    async def pinger(url):
        pings.append(url)

    return HAAlertWatcher(
        client=client,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url=HA,
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=clock,
        secondary_webhook_url=secondary,
        deadman_ping_url=PING if pings is not None else None,
        pinger=pinger if pings is not None else None,
    )


def _komponenta(entries, component):
    return [p for _, p in entries if p["component"] == component]


def _pacient_mrtvy():
    return patient(label="P-000aaa", state="critical", reasons=["heartbeat_stale"])


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS04 — neodeslaný poplach se zkusí znovu v příštím cyklu
# ═══════════════════════════════════════════════════════════════════════════


def test_noc_ha_vypadne_prave_kdyz_pacientovi_zamrzne_hlidani_poplach_prijde_za_5_min():
    """🌙 Modelová noc: 3:00 telefon pacienta přestane hlásit (heartbeat_stale),
    Home Assistant zrovna restartuje ⇒ první POST selže. 3:05 HA běží.

    Dnes: 1 pokus, pak ⛔ ticho až do připomínky v 6:00.
    Po opravě: 3:05 přesně druhý pokus a ⭐ jedna doručená kritická zpráva."""
    clock = _Clock()
    sender = _Sender(fail_first=1)
    client = _Client([_pacient_mrtvy()])
    watcher = _watcher(client, sender, clock)
    comp = PATIENT_ALERT_PREFIX + "P-000aaa"

    asyncio.run(watcher.run_cycle())  # 3:00 — HA mrtvý
    assert len(_komponenta(sender.attempts, comp)) == 1
    assert _komponenta(sender.delivered, comp) == []

    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())  # 3:05 — HA zase běží
    pokusy = _komponenta(sender.attempts, comp)
    dorucene = _komponenta(sender.delivered, comp)
    assert len(pokusy) == 2, pokusy
    assert [p["severity"] for p in dorucene] == ["critical"], dorucene

    # A dál už klid — žádné zdvojení, další zpráva až připomínka po 3 h.
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert len(_komponenta(sender.attempts, comp)) == 2


def test_bez_pripominky_komponenta_se_po_vypadku_ha_neztrati_navzdy():
    """📱 Stará APK je v `policy.bez_pripominky` ⇒ připomínka ⛔ nikdy nepřijde.
    Dnes: jediný pokus selže ⇒ zpráva ⛔ NIKDY. Po opravě: druhý cyklus doručí."""
    comp = APK_OUTDATED_PREFIX + "P-cccc33"
    assert bez_pripominky(comp)
    clock = _Clock()
    sender = _Sender(fail_first=1)
    client = _Client(
        [patient(label="P-cccc33", app={
            "version": f"{_STARSI_OMEZENA}+3", "os": "android", "os_sdk": 36,
            "widget_version": None, "widget_version_at": None,
        })],
        system=_system(latest=_LATEST),
    )
    watcher = _watcher(client, sender, clock)

    asyncio.run(watcher.run_cycle())
    assert len(_komponenta(sender.attempts, comp)) == 1
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert len(_komponenta(sender.attempts, comp)) == 2
    assert [p["severity"] for p in _komponenta(sender.delivered, comp)] == ["critical"]

    # A pak už ⛔ dokola ne (bez připomínky platí dál).
    for _ in range(6):
        clock.advance(hours=4)
        asyncio.run(watcher.run_cycle())
    assert len(_komponenta(sender.attempts, comp)) == 2


def test_trvale_mrtvy_ha_zkousi_nejvys_jednou_za_cyklus_a_po_navratu_dorucí():
    clock = _Clock()
    sender = _Sender(fail_first=10_000)
    client = _Client([_pacient_mrtvy()])
    watcher = _watcher(client, sender, clock)
    comp = PATIENT_ALERT_PREFIX + "P-000aaa"

    for cyklus in range(1, 5):
        asyncio.run(watcher.run_cycle())
        assert len(_komponenta(sender.attempts, comp)) == cyklus  # ⭐ 1 pokus / cyklus
        clock.advance(minutes=5)
    assert _komponenta(sender.delivered, comp) == []

    sender.fail_first = 0  # HA zase žije
    asyncio.run(watcher.run_cycle())
    assert [p["severity"] for p in _komponenta(sender.delivered, comp)] == ["critical"]


def test_nedorucene_zotaveni_se_taky_zkusi_znovu():
    clock = _Clock()
    sender = _Sender()
    client = _Client([_pacient_mrtvy()])
    watcher = _watcher(client, sender, clock)
    comp = PATIENT_ALERT_PREFIX + "P-000aaa"
    asyncio.run(watcher.run_cycle())
    assert [p["severity"] for p in _komponenta(sender.delivered, comp)] == ["critical"]

    client.patients = [patient(label="P-000aaa", state="ok")]
    sender.fail_first = 1
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())  # zotavení se nedoručí
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())  # … a zkusí se znovu
    assert [p["severity"] for p in _komponenta(sender.delivered, comp)] == [
        "critical", "recovery",
    ]


def test_staci_jeden_kanal_druhy_uz_se_neopakuje():
    """HA mrtvý, ntfy doručí ⇒ poplach JE doručený ⇒ ⛔ žádné opakování."""
    clock = _Clock()
    sender = _Sender(fail_first=1, fail_urls={HA})
    client = _Client([_pacient_mrtvy()])
    watcher = _watcher(client, sender, clock, secondary=NTFY)
    comp = PATIENT_ALERT_PREFIX + "P-000aaa"
    asyncio.run(watcher.run_cycle())
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert [url for url, _ in _komponenta_s_url(sender.attempts, comp)] == [HA, NTFY]
    assert [url for url, _ in _komponenta_s_url(sender.delivered, comp)] == [NTFY]


def _komponenta_s_url(entries, component):
    return [(u, p) for u, p in entries if p["component"] == component]


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS18 — deadman jen po úspěšném přihlášení; trvalé 401 = watcher_auth
# ═══════════════════════════════════════════════════════════════════════════


def test_401_z_backendu_deadman_nepinguje_a_po_dvou_cyklech_prijde_watcher_auth():
    clock = _Clock()
    sender = _Sender()
    pings: list[str] = []
    client = _Client([patient(label="P-000aaa", state="ok")])
    client.auth_fail = True  # login OK, všechna čtení → 401
    watcher = _watcher(client, sender, clock, pings=pings)

    asyncio.run(watcher.run_cycle())
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())

    assert pings == [], "⛔ dohled nic nevidí, a přesto hlásí externí hlídce „živo“"
    assert [(p["component"], p["severity"]) for _, p in sender.delivered] == [
        ("watcher_auth", "critical"),
    ]
    # ⛔ 401 ⛔ není „backend nedostupný" (proverka F / SECOPS18).
    assert _komponenta(sender.delivered, "backend") == []

    # Oprávnění zpátky ⇒ zotavení + ping.
    client.auth_fail = False
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert [p["severity"] for p in _komponenta(sender.delivered, "watcher_auth")] == [
        "critical", "recovery",
    ]
    assert pings == [PING]


def test_jediny_401_cyklus_expirace_tokenu_nevyrobi_zadnou_zpravu():
    clock = _Clock()
    sender = _Sender()
    pings: list[str] = []
    client = _Client([patient(label="P-000aaa", state="ok")])
    watcher = _watcher(client, sender, clock, pings=pings)

    asyncio.run(watcher.run_cycle())        # OK
    client.auth_fail = True
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())        # token expiroval
    client.auth_fail = False
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())        # nový login, OK

    assert sender.delivered == [], sender.delivered
    assert pings == [PING, PING]  # ⛔ ne v cyklu s 401


def test_trvale_odmitnuty_login_je_taky_watcher_auth():
    clock = _Clock()
    sender = _Sender()
    pings: list[str] = []
    client = _Client()
    client.login_error = "unauthenticated"
    watcher = _watcher(client, sender, clock, pings=pings)
    asyncio.run(watcher.run_cycle())
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert pings == []
    assert [(p["component"], p["severity"]) for _, p in sender.delivered] == [
        ("watcher_auth", "critical"),
    ]
    assert "přihlásit" in sender.delivered[0][1]["message"]


def test_bez_platnych_dat_pacientu_se_nepinguje():
    """Ping = „vidím backend". Nečitelný per-pacientský řez ⇒ ⛔ nevidím pacienty."""
    clock = _Clock()
    pings: list[str] = []
    client = _Client()

    def rozbity_rez(token):
        from app.api_client import DashboardApiClient

        return DashboardApiClient._unknown_envelope("patient_ops_privacy_violation")

    client.get_patient_ops = rozbity_rez
    watcher = _watcher(client, _Sender(), clock, pings=pings)
    asyncio.run(watcher.run_cycle())
    assert pings == []
