"""📦 B7 (30. 9. 2026) — „Nejnovější vydané APK — nedorazilo nic ❔ nevíme".

🗣️ NÁLEZ PO NASAZENÍ B6: dohled ``/patients`` u OBOU pacientů ukazoval
*„📦 Nejnovější vydané APK — nedorazilo nic ❔ nevíme"*, přestože backend
1.34.0 posílá ``data.backend.latest_app_version`` v ``/system`` (a stránka
``/system`` verzi backendu ze stejné obálky ukazovala správně).

PŘÍČINA
-------
``versions.latest_app_version_from_system`` zahodila číslo, kdykoli měla
obálka ``/system`` ``state`` ``stale`` nebo ``unknown``. ⛔ Jenže ``state``
obálky ``/system`` je **nejhorší stav platformy** (``get_system`` do něj
počítá i tok dat ze zdrojů — stačí Oura za prahem). ⇒ V provozu je obálka
``stale`` běžně (konftest to má taky — hraje ho podle produkce) a číslo,
které je konstantou nasazeného backendu, se nikdy nedostalo k šabloně.
Postiženy byly OBĚ cesty: řádek na ``/patients`` i poplach „starší APK".

    cd admin-dashboard && python -m pytest tests/test_b7_nejnovejsi_apk_2026_09_30.py -q
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone

import pytest

from app.alerting import HAAlertWatcher
from app.api_client import BackendCredentials
from app.policy import APK_OUTDATED_PREFIX
from app.versions import (
    APP_COMPATIBILITY,
    CURRENT_APP_VERSION,
    VERDICT_KNOWN_ISSUE,
    VERDICT_OLDER_OK,
    latest_app_version_from_system,
)
from tests.conftest import envelope, patient, patient_ops_data

_LATEST = CURRENT_APP_VERSION
# U12 / D2 A (18. 10. 2026): všechna starší APK jsou od K-U11-1 „známá závada"
# ⇒ stačí jakákoli starší verze, která potřebuje novou (older_ok i known_issue).
_STARSI_OMEZENA = next(
    v for v, e in APP_COMPATIBILITY.items()
    if e["verdict"] in (VERDICT_OLDER_OK, VERDICT_KNOWN_ISSUE)
)


def _backend_blok(latest=_LATEST):
    return {"version": "1.34.1", "latest_app_version": latest, "app_update_url_set": False}


@pytest.mark.parametrize("state", ["ok", "degraded", "stale", "unknown"])
def test_stav_platformy_neschova_nejnovejsi_apk(state):
    """🔴 Na kódu před B7 padá pro ``stale`` a ``unknown``."""
    obalka = envelope(state=state, freshness="stale" if state == "stale" else "fresh",
                      data={"backend": _backend_blok()})
    assert latest_app_version_from_system(obalka) == _LATEST


def test_obalka_ktera_nedorazila_je_porad_nevime():
    """❔ zůstává ❔: výpadek / odmítnutí (``error_code``) ⇒ ``None``."""
    selhala = {**envelope(state="unknown", data=None), "data": None, "error_code": "timeout"}
    assert latest_app_version_from_system(selhala) is None
    # i kdyby v rozbité obálce nějaká data byla, `error_code` rozhoduje
    divna = {**envelope(state="unknown", data={"backend": _backend_blok()}), "error_code": "http_5xx"}
    assert latest_app_version_from_system(divna) is None
    assert latest_app_version_from_system(
        envelope(state="stale", data={"backend": {"version": "1.34.1"}})) is None
    assert latest_app_version_from_system(
        envelope(state="stale", data={"backend": _backend_blok(latest="  ")})) is None


def test_stranka_patients_ukaze_cislo_i_kdyz_je_platforma_stale(admin_client, fake_api):
    """⭐ Přesně provozní případ: `/system` je ``stale`` (Oura za prahem),
    backend `latest_app_version` posílá ⇒ řádek „📦 Nejnovější vydané APK"
    nese číslo a pacient s aktuální APK je ✅, ⛔ ne ❔."""
    system = copy.deepcopy(fake_api.responses["/system"])
    assert system["state"] == "stale", "fixtura má hrát provoz (Oura za prahem)"
    system["data"]["backend"] = _backend_blok()
    fake_api.responses["/system"] = system
    fake_api.patient_ops = envelope(data=patient_ops_data(patients=[
        patient(label="P-aaaa11", app={"version": f"{_LATEST}+29", "os": "android", "os_sdk": 36,
                                       "widget_version": None, "widget_version_at": None}),
    ]))
    page = admin_client.get("/patients")
    assert page.status_code == 200
    radek = page.text.split("Nejnovější vydané APK", 1)[1].split("</p>", 1)[0]
    assert "nedorazilo nic" not in radek, radek
    assert _LATEST in radek
    assert "✅ má aktuální" in radek and "❔ nevíme" not in radek


class _Client:
    def __init__(self, *, system, patients):
        self.system = system
        self.patients = patients

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        prazdno = envelope(data={})
        return {"/overview": envelope(data={"system": {}}), "/system": self.system}.get(endpoint, prazdno)

    def get_patient_ops(self, token):
        return envelope(data=patient_ops_data(patients=self.patients))


def test_poplach_stara_apk_chodi_i_kdyz_je_platforma_stale():
    """🔴 Na kódu před B7 poplach „pošli mu APK" nikdy nepřišel, dokud byl
    kterýkoli zdroj dat za prahem (obálka ``stale``)."""
    sent: list[dict] = []

    async def sender(url, payload):
        sent.append(payload)

    client = _Client(
        system=envelope(state="stale", freshness="stale", data={"backend": _backend_blok()}),
        patients=[patient(label="P-cccc33", app={
            "version": f"{_STARSI_OMEZENA}+3", "os": "android", "os_sdk": 36,
            "widget_version": None, "widget_version_at": None})],
    )
    watcher = HAAlertWatcher(
        client=client, admin_username="admin@test", admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443", interval_seconds=1,
        reminder_hours=3, sender=sender,
        now=lambda: datetime(2026, 9, 30, 7, 0, tzinfo=timezone.utc),
    )
    asyncio.run(watcher.run_cycle())
    apk = [p for p in sent if p["component"].startswith(APK_OUTDATED_PREFIX)]
    assert [p["component"] for p in apk] == [APK_OUTDATED_PREFIX + "P-cccc33"], sent


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
