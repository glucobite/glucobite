"""📱 „NĚKDO z pacientů má starší APK a potřebuje novou" — dohled + HA (24. 9. 2026).

🗣️ Majitel 24. 9. 2026: *„tady by se mi líbilo spíš HA upozornění, že NĚKDO
z pacientů používá starší APK než je nové — i s informací, zda je APK
kompletně kompatibilní, nebo to chce poslat novou verzi danému uživateli,
protože distribuce je teď jedině takhle."*

CO SE HLÍDÁ
  A. `versions.app_update_verdict` — všechny ČTYŘI stavy:
       ✅ má aktuální · ⚠️ starší, ale stačí · 🔴 starší, potřebuje novou · ❔ nevíme
     a ⛔ ❔ NIKDY není zelené (ani CSS, ani ikona, ani `needs_update`).
  B. Stránka `/patients` ukazuje sloupec „Nová APK?" a bere nejnovější verzi
     z backendu (`/system` → `data.backend.latest_app_version`), ⛔ ne z konstanty.
  C. Poplach do HA chodí ⛔ JEN u 🔴 — ⚠️ je jen údaj na obrazovce.
  D. ⛔ Neposílá se dokola: jednou, pak ⛔ žádná připomínka, zotavení až když
     heartbeat přinese verzi, která stačí.
  E. ❔ (backend neposlal „nejnovější", pacient neposlal verzi) ⇒ ⛔ ani poplach,
     ⛔ ani falešné zotavení.
  F. Ve zprávě je pseudonym a co s tím — ⛔ nikdy e-mail.

    cd admin-dashboard && python -m pytest tests/test_stara_apk_poplach_2026_09_24.py -q
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.alerting import HAAlertWatcher
from app.api_client import BackendCredentials
from app.policy import APK_OUTDATED_PREFIX, BEZ_PRIPOMINKY, bez_pripominky
from app.versions import (
    APP_COMPATIBILITY,
    CURRENT_APP_VERSION,
    VERDICT_CURRENT,
    VERDICT_NEEDS_UPDATE,
    VERDICT_OK,
    VERDICT_OLDER_FINE,
    VERDICT_OLDER_OK,
    VERDICT_UNKNOWN,
    app_update_verdict,
    latest_app_version_from_system,
)
from tests.conftest import envelope, patient, patient_ops_data

# ⭐ Verze se berou Z MATICE, ⛔ ne z literálů — aby test nezestárl s dalším
# vydáním. Potřebujeme jednu, která je „v pořádku", a jednu, která „funguje
# s omezeními".
# 🪤 26. 9. 2026 (bump 1.15.0, B1): tady stál literál "1.14.0" — při vydání
# 1.15.0 se `_STARSI_OK` (první ✅ řádek ≠ _LATEST) stal NOVĚJŠÍ verzí a testy
# „starší" padaly. ⇒ nejnovější se bere z CURRENT_APP_VERSION (jako
# `test_known_current_apk_is_ok`), ⛔ ne z literálu.
_LATEST = CURRENT_APP_VERSION
# 🧹 U14 (18. 10. 2026): poslední reálné starší ✅ řádky (1.12.0 … 1.9.0) jsou
# kvůli K-U11-1 ⛔ známá závada a 1.32.0 je ⚠️ starší ⇒ starší ✅ v matici už
# ⛔ není. Chování „starší, ale plně kompatibilní" se dál testuje na
# SYNTETICKÉM řádku `0.9.8` (jen po dobu testu, `monkeypatch`, viz fixture).
_STARSI_OK = "0.9.8"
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
    monkeypatch.setitem(APP_COMPATIBILITY, _STARSI_OK, {
        "verdict": VERDICT_OK,
        "prestava_fungovat": "nic",
        "note": "✅ Syntetický řádek testu (U14): starší, ale plně kompatibilní.",
    })


# ═══════════════════════════════════════════════════════════════════════════
# A) ČTYŘI STAVY — a ❔ nikdy zelené
# ═══════════════════════════════════════════════════════════════════════════


def test_ma_aktualni_je_zelene():
    v = app_update_verdict(f"{_LATEST}+22", _LATEST)
    assert v["verdict"] == VERDICT_CURRENT
    assert v["icon"] == "✅" and v["needs_update"] is False


def test_novejsi_nez_server_je_taky_aktualni():
    """Mezi nasazením backendu a postavením APK může mít tester víc než server hlásí."""
    v = app_update_verdict("1.99.0+1", _LATEST)
    assert v["verdict"] == VERDICT_CURRENT and v["needs_update"] is False


def test_starsi_ale_kompatibilni_je_varovani_bez_poplachu():
    v = app_update_verdict(f"{_STARSI_OK}+9", _LATEST)
    assert v["verdict"] == VERDICT_OLDER_FINE
    assert v["icon"] == "⚠️" and v["needs_update"] is False
    assert _STARSI_OK in v["note"] and _LATEST in v["note"]
    assert "nespěchá" in v["note"]


def test_starsi_s_omezenimi_potrebuje_novou():
    v = app_update_verdict(f"{_STARSI_OMEZENA}+3", _LATEST)
    assert v["verdict"] == VERDICT_NEEDS_UPDATE
    assert v["icon"] == "🔴" and v["needs_update"] is True
    # ⭐ Zpráva musí říct, CO S TÍM.
    assert "pošlete mu nové APK" in v["note"]


@pytest.mark.parametrize(
    "reported, latest",
    [
        (None, _LATEST),  # telefon verzi neposlal
        ("", _LATEST),
        ("nightly", _LATEST),  # nečitelné
        ("0.0.1+1", _LATEST),  # matice tuhle verzi nezná
        (f"{_STARSI_OMEZENA}+3", None),  # backend neřekl, co je nejnovější
        (f"{_STARSI_OMEZENA}+3", ""),
        (f"{_LATEST}+22", None),  # ⛔ ani „má aktuální" bez čísla ze serveru
        (f"{_LATEST}+22", "garbage"),
    ],
)
def test_nevime_neni_nikdy_zelene(reported, latest):
    v = app_update_verdict(reported, latest)
    assert v["verdict"] == VERDICT_UNKNOWN
    assert v["icon"] == "❔"
    assert v["css"] == "flag-unknown" and "ok" not in v["css"]
    assert v["needs_update"] is False


def test_nevime_rika_proc():
    assert "Backend neposlal" in app_update_verdict("1.0.0", None)["note"]
    assert "neposlal" in app_update_verdict(None, _LATEST)["note"]
    assert "APP_COMPATIBILITY" in app_update_verdict("0.0.1", _LATEST)["note"]


@pytest.mark.parametrize("raw", [None, 42, 3.14, [], {}, object(), "x" * 10_000])
def test_nikdy_nevyhazuje(raw):
    """Visí na tom render `/patients` i cyklus hlídače."""
    for latest in (raw, _LATEST, None):
        assert app_update_verdict(raw, latest)["verdict"] in {
            VERDICT_CURRENT, VERDICT_OLDER_FINE, VERDICT_NEEDS_UPDATE, VERDICT_UNKNOWN
        }


def test_verdikt_neni_status_badge():
    """⛔ Číslo verze nesmí barvit stav platformy (viz docstring versions.py)."""
    for v in (
        app_update_verdict(f"{_LATEST}", _LATEST),
        app_update_verdict(_STARSI_OMEZENA, _LATEST),
        app_update_verdict(None, _LATEST),
    ):
        assert v["css"].startswith("flag-") and not v["css"].startswith("state-")


def test_nejnovejsi_se_cte_z_obalky_system():
    assert latest_app_version_from_system(
        envelope(data={"backend": {"version": "1.28.0", "latest_app_version": _LATEST}})
    ) == _LATEST
    # ❔ chybí / nečitelné / obálka nedorazila
    assert latest_app_version_from_system(envelope(data={"backend": {"version": "1.28.0"}})) is None
    assert latest_app_version_from_system(envelope(data={})) is None
    # 🪤 B7 (30. 9. 2026): tady stálo `state="stale"` ⇒ `None`. ⛔ Omyl —
    # `state` obálky `/system` je nejhorší stav PLATFORMY (stačí jeden zdroj
    # dat za prahem), ⛔ ne čerstvost konstanty `LATEST_APP_VERSION`. Přesně
    # tohle v provozu schovalo číslo na `/patients` (❔ nevíme) i poplach.
    # Viz `test_b7_nejnovejsi_apk_2026_09_30.py`.
    assert latest_app_version_from_system(
        envelope(state="stale", data={"backend": {"latest_app_version": _LATEST}})
    ) == _LATEST
    assert latest_app_version_from_system({"error_code": "timeout"}) is None
    assert latest_app_version_from_system(None) is None


# ═══════════════════════════════════════════════════════════════════════════
# B) STRÁNKA /patients
# ═══════════════════════════════════════════════════════════════════════════


def _system_s_apk(latest=_LATEST, url_set=False):
    return envelope(data={
        "api": {"state": "ok"},
        "backend": {"version": "1.28.0", "latest_app_version": latest, "app_update_url_set": url_set},
        "database": {"state": "ok", "response_time_ms": 1},
        "migrations": {"state": "ok", "current": ["0088"], "head": ["0088"], "match": True},
        "schedulers": {"state": "ok", "counts": {}, "items": []},
        "storage": {"state": "ok"},
        "ingest": [],
    })


def test_stranka_ukaze_ctyri_stavy(admin_client, fake_api):
    fake_api.responses["/system"] = _system_s_apk()
    fake_api.patient_ops = envelope(data=patient_ops_data(patients=[
        patient(label="P-aaaa11", app={"version": f"{_LATEST}+22", "os": "android", "os_sdk": 36,
                                       "widget_version": None, "widget_version_at": None}),
        patient(label="P-bbbb22", app={"version": f"{_STARSI_OK}+9", "os": "android", "os_sdk": 36,
                                       "widget_version": None, "widget_version_at": None}),
        patient(label="P-cccc33", app={"version": f"{_STARSI_OMEZENA}+3", "os": "android", "os_sdk": 36,
                                       "widget_version": None, "widget_version_at": None}),
        patient(label="P-dddd44", app={"version": None, "os": None, "os_sdk": None,
                                       "widget_version": None, "widget_version_at": None}),
    ]))
    page = admin_client.get("/patients")
    assert page.status_code == 200
    assert "Nová APK?" in page.text
    assert "✅ má aktuální" in page.text
    assert "⚠️ starší, ale stačí" in page.text
    assert "🔴 starší, potřebuje novou" in page.text
    assert "flag-outdated" in page.text
    assert "Nejnovější vydané APK" in page.text
    assert "pošlete mu nové APK" in page.text


def test_stranka_bez_udaje_ze_serveru_je_nevime_ne_zelena(admin_client, fake_api):
    """Fixtura `/system` je stale a bez `latest_app_version` — jako starší backend."""
    fake_api.patient_ops = envelope(data=patient_ops_data(patients=[
        patient(label="P-aaaa11", app={"version": f"{_LATEST}+22", "os": "android", "os_sdk": 36,
                                       "widget_version": None, "widget_version_at": None}),
    ]))
    page = admin_client.get("/patients")
    assert page.status_code == 200
    assert "✅ má aktuální" not in page.text
    radek = page.text.split("Nejnovější vydané APK", 1)[1].split("</p>", 1)[0]
    assert "❔ nevíme" in radek and "flag-ok" not in radek
    assert "Backend neposlal, jaké APK je nejnovější" in page.text


# ═══════════════════════════════════════════════════════════════════════════
# C–F) HLÍDAČ → HOME ASSISTANT
# ═══════════════════════════════════════════════════════════════════════════


class _Clock:
    def __init__(self):
        self.value = datetime(2026, 9, 24, 7, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


class _Client:
    """Dvojník backendu; `system` i `patients` se dají přepsat mezi cykly."""

    def __init__(self, *, system, patients):
        self.system = system
        self.patients = patients

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        prazdno = envelope(data={})
        return {
            "/overview": envelope(data={"system": {}}),
            "/system": self.system,
            "/models": prazdno,
            "/system/ingest-health": prazdno,
            "/model-a/status": prazdno,
            "/model-a/shadow": prazdno,
            "/errors/top": prazdno,
            "/accounts-consents": prazdno,
        }[endpoint]

    def get_patient_ops(self, token):
        return envelope(data=patient_ops_data(patients=self.patients))


def _pacient(label, version):
    return patient(label=label, app={
        "version": version, "os": "android", "os_sdk": 36,
        "widget_version": None, "widget_version_at": None,
    })


def _watcher(client, sent, clock):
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
        now=clock,
    )


def _o_apk(sent):
    return [p for p in sent if p["component"].startswith(APK_OUTDATED_PREFIX)]


def test_poplach_jen_u_cervene():
    """⚠️ starší-ale-stačí a ✅ ⛔ nezvoní; 🔴 ano — a řekne co s tím."""
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-aaaa11", f"{_LATEST}+22"),
        _pacient("P-bbbb22", f"{_STARSI_OK}+9"),
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    watcher = _watcher(client, sent, _Clock())
    asyncio.run(watcher.run_cycle())

    apk = _o_apk(sent)
    assert [p["component"] for p in apk] == [APK_OUTDATED_PREFIX + "P-cccc33"], sent
    zprava = apk[0]["message"]
    assert apk[0]["severity"] == "critical"
    assert "P-cccc33" in zprava
    assert _STARSI_OMEZENA in zprava and _LATEST in zprava
    assert "pošlete mu APK" in zprava
    assert "distribuce je ruční" in zprava
    assert apk[0]["url"].endswith("/patients")


def test_zprava_rekne_ze_appka_nabidne_odkaz_kdyz_je_nastaveny():
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(url_set=True), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    asyncio.run(_watcher(client, sent, _Clock()).run_cycle())
    zprava = _o_apk(sent)[0]["message"]
    assert "appka mu ho nabídne sama" in zprava
    # ⚖️ Samotný odkaz se ⛔ neposílá — jen fakt, že existuje.
    assert "http" not in zprava


def test_neposila_se_dokola():
    """⭐ *Připomínka je tlak. Oznámení o stavu je informace.* Jednou a dost."""
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    clock = _Clock()
    watcher = _watcher(client, sent, clock)
    for _ in range(12):  # 12 × 4 h = dva dny
        asyncio.run(watcher.run_cycle())
        clock.advance(hours=4)
    assert [p["severity"] for p in _o_apk(sent)] == ["critical"], sent


def test_zotaveni_az_kdyz_heartbeat_prinese_novou():
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    clock = _Clock()
    watcher = _watcher(client, sent, clock)
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=30)
    client.patients = [_pacient("P-cccc33", f"{_LATEST}+22")]
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=30)
    asyncio.run(watcher.run_cycle())

    apk = _o_apk(sent)
    assert [p["severity"] for p in apk] == ["critical", "recovery"], sent
    assert "P-cccc33" in apk[1]["message"] and _LATEST in apk[1]["message"]
    # ⚠️ Zotavení mluví o APK, ⛔ ne o zdraví pacienta.
    assert "zdrav" not in apk[1]["message"]


def test_starsi_ale_staci_je_taky_zotaveni():
    """Přechod 🔴 → ⚠️ (přeskočil na verzi, která stačí, ale není nejnovější)."""
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    watcher = _watcher(client, sent, _Clock())
    asyncio.run(watcher.run_cycle())
    client.patients = [_pacient("P-cccc33", f"{_STARSI_OK}+9")]
    asyncio.run(watcher.run_cycle())
    assert [p["severity"] for p in _o_apk(sent)] == ["critical", "recovery"], sent


def test_bez_udaje_ze_serveru_ani_poplach_ani_zotaveni():
    """❔ (backend `latest_app_version` neposlal / `/system` vypadl) ⇒ ⛔ NIC.

    🪤 Kdyby se ❔ počítalo jako „v pořádku", každý výpadek `/system` by
    poslal ZOTAVENÍ nad pacientem, který pořád má starou APK.
    """
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    watcher = _watcher(client, sent, _Clock())
    asyncio.run(watcher.run_cycle())
    assert len(_o_apk(sent)) == 1

    # backend přestal posílat „nejnovější" (starší build / výpadek)
    client.system = envelope(data={"backend": {"version": "1.27.0"}})
    asyncio.run(watcher.run_cycle())
    client.system = {**envelope(state="unknown", data=None), "error_code": "timeout"}
    asyncio.run(watcher.run_cycle())
    # telefon přestal posílat verzi
    client.system = _system_s_apk()
    client.patients = [_pacient("P-cccc33", None)]
    asyncio.run(watcher.run_cycle())

    assert [p["severity"] for p in _o_apk(sent)] == ["critical"], sent


def test_bez_udaje_ze_serveru_se_nikdy_nezacne():
    sent: list[dict] = []
    client = _Client(system=envelope(data={"backend": {"version": "1.27.0"}}), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    asyncio.run(_watcher(client, sent, _Clock()).run_cycle())
    assert _o_apk(sent) == []


def test_kazdy_pacient_ma_vlastni_zpravu():
    """Druhý pacient se starou APK ⛔ nesmí zmizet v „už zvoní"."""
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    watcher = _watcher(client, sent, _Clock())
    asyncio.run(watcher.run_cycle())
    client.patients.append(_pacient("P-eeee55", f"{_STARSI_OMEZENA}+3"))
    asyncio.run(watcher.run_cycle())
    assert sorted(p["component"] for p in _o_apk(sent)) == [
        APK_OUTDATED_PREFIX + "P-cccc33", APK_OUTDATED_PREFIX + "P-eeee55",
    ]


def test_ve_zprave_je_pseudonym_ne_email():
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
    ])
    asyncio.run(_watcher(client, sent, _Clock()).run_cycle())
    for p in _o_apk(sent):
        assert "@" not in p["message"] and "@" not in p["component"]


def test_apk_je_bez_pripominky_ale_staticky_seznam_se_nezmenil():
    """⭐ Vědomé rozhodnutí: `apk_outdated:*` nepřipomíná (prefix), ⛔ ale
    `BEZ_PRIPOMINKY` (statický seznam, hlídaný jiným testem) zůstal beze změny."""
    assert bez_pripominky(APK_OUTDATED_PREFIX + "P-cccc33") is True
    assert bez_pripominky("backup") is False
    assert bez_pripominky("patient:P-cccc33") is False
    assert not any(c.startswith(APK_OUTDATED_PREFIX) for c in BEZ_PRIPOMINKY)


def test_stara_apk_nepredbehne_pacienta_ve_fronte():
    """⛔ „pošli mu APK" je to nejméně naléhavé — jde ve frontě až za `patient:`."""
    sent: list[dict] = []
    client = _Client(system=_system_s_apk(), patients=[
        _pacient("P-cccc33", f"{_STARSI_OMEZENA}+3"),
        patient(label="P-ffff66", state="critical", reasons=["cgm_stale"],
                app={"version": f"{_STARSI_OMEZENA}+3", "os": "android", "os_sdk": 36,
                     "widget_version": None, "widget_version_at": None}),
    ])
    asyncio.run(_watcher(client, sent, _Clock()).run_cycle())
    poradi = [p["component"] for p in sent]
    assert poradi.index("patient:P-ffff66") < min(
        i for i, c in enumerate(poradi) if c.startswith(APK_OUTDATED_PREFIX)
    ), poradi


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
