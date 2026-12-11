"""V5-D — Dohled: zálohy „selhalo" hned, testovací brána, stavy, certifikát.

Realizace auditu 2026-09-23, vlna V5, balík V5-D (26. 9. 2026).

⭐⭐ ZÁSADY, KTERÉ TENHLE SOUBOR HLÍDÁ
  * Poplach se neztratí.
  * „Poslední pokus selhal" ⇒ HNED vidět v dohledu — ⛔ ne zeleně, ⛔ ne ❔ „nevíme".
  * Do telefonu až po **2 selháních za sebou nebo po 52 h** (Q24 A+B 🔁,
    🗣️ majitel: *„kombinace A + B"*).
  * *Zelený test, který neumí spadnout, netvrdí nic.* ⇒ každý ⭐ test tu
    na kódu z 26. 9. 2026 (před V5-D) SPADL — viz záznam `vlny/zaznamy/V5-D.md`.

Oddíly:
  1. SECOPS17 — zálohy: selhání NOVĚJŠÍ než poslední potvrzenka (Q24 A+B)
  2. UX04     — noční testovací brána: totéž pro `test_gate_failures.json`
  3. SECOPS16 — dashboard.js: chybějící hodnota ⛔ není nula (Node)
  4. UX05     — neaktivní plánované karty ⛔ nebarví platformu (Jinja + Node)
  5. UX06     — souhlasy: ❔ „nevíme" ⛔ nesmí poslat zotavení ani zelenou
  6. OPS02    — certifikát: ověření řetězce + hostname, prázdný vydavatel ≠ ✅
  7. V3-18    — matice verzí: widget 1.18.0 a APK 1.4.0–1.6.1 = známá závada
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from app.alerting import (
    HAAlertWatcher,
    nas_copy_definition,
    server_backup_definition,
)
from app.api_client import BackendCredentials
from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    STATE_UNKNOWN,
    read_cert_status,
    read_status,
    snapshot,
)
from app.policy import CONSENT_COLLECTION_COMPONENT, WARNING_STATES
from app.test_gate_status import read_test_gate_status

_KOREN = Path(__file__).resolve().parents[1]  # admin-dashboard/
_REPO = _KOREN.parent


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ═══════════════════════════════════════════════════════════════════════════
# 1 · SECOPS17 — ZÁLOHY: „POSLEDNÍ POKUS SELHAL" HNED, DO TELEFONU PODLE Q24
# ═══════════════════════════════════════════════════════════════════════════
#
# 🧪 MODELOVÁ SITUACE (týden 21.–25. 9. 2026, kopie na NAS, cron 4:20):
#   pondělí 4:20  kopie ✅ (potvrzenka `finished_at` = po 4:20)
#   úterý   4:20  kopie ⛔ (NAS je plný) → deník `consecutive: 1`
#   úterý   8:00  majitel otevře dohled:
#                 DNES  … ✅ „potvrzenka je čerstvá" (je stará jen 27 h, práh 52 h)
#                 PO V5-D … 🔴 „poslední pokus SELHAL, poslední dobrá kopie je 27 h stará"
#                 do telefonu ⛔ nic (1. selhání — Q24)
#   středa  4:21  kopie ⛔ podruhé → `consecutive: 2`
#   středa  5:00  DNES  … pořád ✅ zelená (48 h < 52 h) a ⛔ nic do telefonu
#                 PO V5-D … 🔴 na obrazovce + ⭐ poplach do telefonu „SELHALA 2×"

PONDELI_OK = datetime(2026, 9, 21, 2, 25, tzinfo=timezone.utc)  # 4:25 Praha
UTERY_FAIL = datetime(2026, 9, 22, 2, 21, tzinfo=timezone.utc)
UTERY_RANO = datetime(2026, 9, 22, 6, 0, tzinfo=timezone.utc)
STREDA_FAIL = datetime(2026, 9, 23, 2, 21, tzinfo=timezone.utc)
STREDA_RANO = datetime(2026, 9, 23, 3, 0, tzinfo=timezone.utc)

_LOG = "/var/log/glucobite-nas-copy.log"


def _nas_potvrzenka(tmp_path: Path, kdy: datetime = PONDELI_OK) -> Path:
    """Tvar 1:1 podle `scripts/backup-to-nas.sh` (printf potvrzenky, ~ř. 579)."""
    p = tmp_path / "nas_copy_status.json"
    p.write_text(
        json.dumps(
            {
                "finished_at": _iso(kdy),
                "mount": "/mnt/nas-backup",
                "fstype": "nfs4",
                "dest": "/mnt/nas-backup/glucobite",
                "source_age_hours": 0,
                "db_bytes": 12_583_314,
                "uploads_bytes": 4_479_407,
                "model_registry_bytes": 0,
                "copied": 3,
                "skipped": 0,
            }
        ),
        encoding="utf-8",
    )
    return p


def _denik(tmp_path: Path, *, pocet: int, kdy: datetime | None, chyba: str = "NAS je plný") -> Path:
    """Tvar 1:1 podle `scripts/backup-to-nas.sh::_denik_zapis`."""
    p = tmp_path / "nas_copy_failures.json"
    data: dict[str, object] = {"consecutive": pocet, "last_error": chyba, "script": "backup-to-nas.sh"}
    if kdy is not None:
        data["failed_at"] = _iso(kdy)
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def _nas(tmp_path: Path, denik: Path | None, now: datetime) -> dict:
    return read_status(
        _nas_potvrzenka(tmp_path),
        stale_after_hours=52,
        now=now,
        log_path=_LOG,
        failures_path=denik,
    )


def test_secops17_selhani_novejsi_nez_cerstva_potvrzenka_je_HNED_selhalo(tmp_path):
    """⭐ dnes spadne: čerstvá potvrzenka (27 h) přebila novější selhání ⇒ ✅."""
    stav = _nas(tmp_path, _denik(tmp_path, pocet=1, kdy=UTERY_FAIL), UTERY_RANO)
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "failing"
    assert stav["failures_count"] == 1
    popisek = str(stav["reason_label"])
    assert "SELHAL" in popisek
    # ⭐ Obě fakta: poslední pokus selhal + jak stará je poslední DOBRÁ kopie.
    assert "je 28 h stará" in popisek, popisek  # 27,6 h ⇒ zaokrouhleno jako v poplachu
    assert "NAS je plný" in popisek
    assert "{" not in popisek and "}" not in popisek


def test_secops17_selhani_starsi_nez_potvrzenka_zustava_fresh(tmp_path):
    """Selhání PŘED posledním úspěchem už je vyřešené ⇒ ✅ (jinak by karta
    po opravě svítila červeně navždy)."""
    stav = _nas(
        tmp_path,
        _denik(tmp_path, pocet=3, kdy=PONDELI_OK - timedelta(hours=2)),
        UTERY_RANO,
    )
    assert stav["state"] == STATE_OK
    assert stav["reason"] == "fresh"


def test_secops17_selhani_bez_razitka_nad_cerstvou_potvrzenkou_se_netvrdi(tmp_path):
    """❔ Bez `failed_at` nejde poznat, CO bylo dřív ⇒ ⛔ netvrdíme selhání
    (stejná úvaha jako `test_cerstva_potvrzenka_PREBIJI_denik`)."""
    stav = _nas(tmp_path, _denik(tmp_path, pocet=2, kdy=None), UTERY_RANO)
    assert stav["state"] == STATE_OK


def test_secops17_snapshot_kopie_na_NAS_neprebarvi_selhani_na_nevime(tmp_path):
    """⭐ dnes spadne: celý řetěz až ke kartě `/system` (snapshot → choose_nas_copy)."""
    vysledek = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=_nas_potvrzenka(tmp_path),
        server_backup_path=tmp_path / "c.json",
        cert_path=tmp_path / "d.json",
        cleanup_path=tmp_path / "e.json",
        now=UTERY_RANO,
        nas_copy_failures_path=_denik(tmp_path, pocet=1, kdy=UTERY_FAIL),
    )
    nas = vysledek["backup_nas"]
    assert nas["state"] == STATE_ERROR, "⛔ ne ✅ a ⛔ ne ❔ — skript VÍ, že selhal"
    assert nas["reason"] == "failing"
    assert nas["mechanism"] == "push"


def test_secops17_text_do_telefonu_u_failing_rika_SELHALA_ne_NEVIME():
    """⭐ dnes spadne: `nas_copy_definition(reason=failing)` psal „NEVÍME"."""
    status = {
        "reason": "failing",
        "failures_count": 2,
        "last_error": "NAS je plný",
        "age_hours": 48.6,
    }
    zprava = nas_copy_definition(status).message
    assert "SELHALA" in zprava
    assert "NEVÍME" not in zprava
    assert "2×" in zprava
    assert "NAS je plný" in zprava
    server = server_backup_definition(status).message
    assert "SELHALA" in server
    assert "NEVÍME" not in server


def test_secops17_pripominka_failing_se_da_zformatovat():
    """🪤 `reminder` jde přes `.format(hours=…)` — chyba ze skriptu s `{}` v textu
    ⛔ nesmí shodit připomínku (proto do ní důvod nepatří)."""
    status = {"reason": "failing", "failures_count": 2, "last_error": "rsync {x}"}
    for definice in (nas_copy_definition(status), server_backup_definition(status)):
        definice.reminder.format(hours="3")


class _BackendKlid:
    """Backend odpovídá, nic se neděje ⇒ ve frontě zbydou jen zálohy."""

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        return {"state": "ok", "data": {}}

    def get_patient_ops(self, token):
        return {
            "state": "ok",
            "data": {"contract": "patient-ops-v1", "patients": [], "worst_state": "ok", "counts": {}},
        }


def _hlidac(reader, sent, cas):
    async def sender(url, payload):
        sent.append(payload)

    return HAAlertWatcher(
        client=_BackendKlid(),
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: cas["ted"],
        backup_reader=reader,
    )


def _snap(tmp_path: Path, denik: Path | None, now: datetime, potvrzenka_kdy: datetime = PONDELI_OK):
    return snapshot(
        backup_path=tmp_path / "chybi_a.json",
        nas_copy_path=_nas_potvrzenka(tmp_path, potvrzenka_kdy),
        server_backup_path=tmp_path / "chybi_c.json",
        cert_path=tmp_path / "chybi_d.json",
        cleanup_path=tmp_path / "chybi_e.json",
        now=now,
        nas_copy_failures_path=denik,
    )


def _o_nas(sent):
    return [z for z in sent if z["component"] == "backup_nas"]


def test_secops17_Q24_prvni_selhani_do_telefonu_NEJDE(tmp_path):
    """⚖️ Q24 B: jedno selhání = obrazovka ano, telefon ⛔ ne (ranní výpadek
    NASu se do druhé noci sám spraví). ⛔ A ⛔ žádné falešné „zotavení"."""
    sent: list[dict] = []
    cas = {"ted": UTERY_RANO}
    denik = _denik(tmp_path, pocet=1, kdy=UTERY_FAIL)
    hlidac = _hlidac(lambda: _snap(tmp_path, denik, cas["ted"]), sent, cas)
    asyncio.run(hlidac.run_cycle())
    cas["ted"] += timedelta(hours=4)
    asyncio.run(hlidac.run_cycle())
    assert _o_nas(sent) == []


def test_secops17_Q24_druhe_selhani_za_sebou_jde_do_telefonu(tmp_path):
    """⭐ dnes spadne: středa 5:00, 2. selhání po sobě, potvrzenka 48 h
    (pod prahem 52 h) ⇒ dnes ✅ a ticho; po V5-D poplach „SELHALA 2×"."""
    sent: list[dict] = []
    cas = {"ted": UTERY_RANO}
    denik = _denik(tmp_path, pocet=1, kdy=UTERY_FAIL)
    hlidac = _hlidac(lambda: _snap(tmp_path, denik, cas["ted"]), sent, cas)
    asyncio.run(hlidac.run_cycle())  # úterý: 1. selhání ⇒ ⛔ telefon
    _denik(tmp_path, pocet=2, kdy=STREDA_FAIL)
    cas["ted"] = STREDA_RANO
    asyncio.run(hlidac.run_cycle())  # středa: 2. selhání ⇒ ⭐ telefon

    zpravy = _o_nas(sent)
    assert [z["severity"] for z in zpravy] == ["critical"], zpravy
    assert "SELHALA" in zpravy[0]["message"]
    assert "2×" in zpravy[0]["message"]


def test_secops17_Q24_po_52_h_jde_do_telefonu_i_po_jednom_selhani(tmp_path):
    """⭐ dnes spadne: potvrzenka 60 h + 1 selhání ⇒ poplach jde (jako dřív),
    ⛔ ale už ne s textem „NEVÍME", když skript sám ví, že selhal (Q24 A)."""
    sent: list[dict] = []
    ted = PONDELI_OK + timedelta(hours=60)
    cas = {"ted": ted}
    denik = _denik(tmp_path, pocet=1, kdy=ted - timedelta(hours=2))
    hlidac = _hlidac(lambda: _snap(tmp_path, denik, cas["ted"]), sent, cas)
    asyncio.run(hlidac.run_cycle())
    zpravy = _o_nas(sent)
    assert [z["severity"] for z in zpravy] == ["critical"]
    assert "SELHALA" in zpravy[0]["message"]
    assert "NEVÍME" not in zpravy[0]["message"]


def test_secops17_Q24_zestarla_potvrzenka_bez_deniku_BUDI_dal(tmp_path):
    """⛔ Pojistka proti umlčení: 52 h bez důkazu a bez deníku ⇒ poplach jde
    dál (❔ „NEVÍME"), přesně jako před V5-D."""
    sent: list[dict] = []
    ted = PONDELI_OK + timedelta(hours=60)
    cas = {"ted": ted}
    hlidac = _hlidac(lambda: _snap(tmp_path, None, cas["ted"]), sent, cas)
    asyncio.run(hlidac.run_cycle())
    zpravy = _o_nas(sent)
    assert [z["severity"] for z in zpravy] == ["critical"]
    assert "NEVÍME" in zpravy[0]["message"]


def test_secops17_po_uspechu_prijde_zotaveni(tmp_path):
    """Poplach ze 2. selhání ⇒ další noc kopie projde ⇒ zotavení (nic nevisí)."""
    sent: list[dict] = []
    cas = {"ted": STREDA_RANO}
    stav = {"potvrzenka": PONDELI_OK}
    denik = _denik(tmp_path, pocet=2, kdy=STREDA_FAIL)
    hlidac = _hlidac(
        lambda: _snap(tmp_path, denik, cas["ted"], stav["potvrzenka"]), sent, cas
    )
    asyncio.run(hlidac.run_cycle())
    # čtvrtek 4:25: kopie projde, skript zapíše potvrzenku a deník vynuluje
    stav["potvrzenka"] = STREDA_FAIL + timedelta(days=1, minutes=4)
    denik.write_text(
        json.dumps({"ok_at": _iso(stav["potvrzenka"]), "consecutive": 0, "last_error": ""}),
        encoding="utf-8",
    )
    cas["ted"] = stav["potvrzenka"] + timedelta(hours=1)
    asyncio.run(hlidac.run_cycle())
    assert [z["severity"] for z in _o_nas(sent)] == ["critical", "recovery"]


def test_secops17_karta_na_system_ukaze_selhani_hned(tmp_path):
    """⭐ dnes spadne: `/system` se skutečnou potvrzenkou (1 h) a novějším
    selháním (před 10 min) ukazoval ✅ „Potvrzenka je čerstvá"."""
    from fastapi.testclient import TestClient

    from app.config import DashboardSettings
    from app.main import create_app
    from tests.test_server_backup_status_2026_09_02 import FakeApiClient

    ted = datetime.now(timezone.utc)
    potvrzenka = _nas_potvrzenka(tmp_path, ted - timedelta(hours=1))
    denik = _denik(tmp_path, pocet=1, kdy=ted - timedelta(minutes=10), chyba="mount /mnt/nas chybí")
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        backup_status_path=str(tmp_path / "backup_status.json"),
        nas_copy_status_path=str(potvrzenka),
        nas_copy_failures_path=str(denik),
        nas_copy_card=True,  # 🔒 RUN9d: karta NAS jen v konfiguraci majitele
        server_backup_status_path=str(tmp_path / "server_backup_status.json"),
        cert_status_path=str(tmp_path / "chybi.json"),
    )
    with TestClient(
        create_app(api_client=FakeApiClient(), settings=settings),
        base_url="https://testserver",
    ) as client:
        login = client.get("/login")
        csrf = re.search(r'name="login_csrf_token" value="([^"]+)"', login.text)
        assert csrf is not None
        assert client.post(
            "/login",
            data={
                "email": "admin@example.test",
                "password": "fixture-only",
                "login_csrf_token": csrf.group(1),
            },
            headers={"Origin": "https://testserver"},
            follow_redirects=False,
        ).status_code == 303
        html = client.get("/system").text
    assert "mount /mnt/nas chybí" in html
    assert "POSLEDNÍ POKUS SELHAL" in html


# ── PREDAT P13 (V1-H2/1, O25): připomínka a souhrn chyb se ⛔ neztratí ──────


def _hlidac_s_vypadkem(reader, sent, cas, ha):
    async def sender(url, payload):
        if not ha["bezi"]:
            raise OSError("Home Assistant neodpovídá")
        sent.append(payload)

    return HAAlertWatcher(
        client=_BackendKlid(),
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: cas["ted"],
        backup_reader=reader,
    )


def test_p13_pripominka_pri_vypadku_HA_se_zkusi_znovu(tmp_path):
    """⭐ dnes spadne: čas připomínky se zapsal PŘED pokusem ⇒ výpadek HA
    v tu chvíli = další připomínka až za 3 h."""
    sent: list[dict] = []
    ted = PONDELI_OK + timedelta(hours=60)
    cas = {"ted": ted}
    ha = {"bezi": True}
    hlidac = _hlidac_s_vypadkem(lambda: _snap(tmp_path, None, cas["ted"]), sent, cas, ha)
    asyncio.run(hlidac.run_cycle())  # poplach doručen
    cas["ted"] = ted + timedelta(hours=3, minutes=1)
    ha["bezi"] = False
    asyncio.run(hlidac.run_cycle())  # připomínka ⛔ nedoručena
    cas["ted"] += timedelta(minutes=5)
    ha["bezi"] = True
    asyncio.run(hlidac.run_cycle())  # ⭐ zkusí se znovu hned
    assert [z["severity"] for z in _o_nas(sent)] == ["critical", "reminder"]


def test_p13_souhrn_chyb_pri_vypadku_HA_zustane_ve_fronte(tmp_path):
    """⭐ dnes spadne: fronta `_error_pending` se vyprázdnila PŘED pokusem ⇒
    při výpadku HA zpráva o nových chybách zmizela navždy."""
    sent: list[dict] = []
    cas = {"ted": UTERY_RANO}
    ha = {"bezi": False}
    hlidac = _hlidac_s_vypadkem(None, sent, cas, ha)
    hlidac._error_pending["server:ValueError"] = ("nový", UTERY_RANO)
    asyncio.run(hlidac._flush_error_notice(cas["ted"]))
    assert "server:ValueError" in hlidac._error_pending
    ha["bezi"] = True
    cas["ted"] += timedelta(minutes=5)
    asyncio.run(hlidac._flush_error_notice(cas["ted"]))
    assert len(sent) == 1
    assert "server:ValueError" in sent[0]["message"]
    assert hlidac._error_pending == {}


# ═══════════════════════════════════════════════════════════════════════════
# 2 · UX04 — NOČNÍ TESTOVACÍ BRÁNA: NOVĚJŠÍ SELHÁNÍ NEŽ POTVRZENKA ⇒ 🔴
# ═══════════════════════════════════════════════════════════════════════════

TED_BRANA = datetime(2026, 9, 24, 6, 0, tzinfo=timezone.utc)


def _brana_potvrzenka(tmp_path: Path, *, pred_hodinami: float, **prepis) -> Path:
    """Tvar 1:1 podle `docker/run-full-gate.sh`."""
    kdy = (TED_BRANA - timedelta(hours=pred_hodinami)).astimezone(timezone(timedelta(hours=2)))
    data = {
        "kdo": "docker/run-full-gate.sh",
        "kdy": kdy.isoformat(timespec="seconds"),
        "commit": "958c0eaf0123456789abcdef0123456789abcdef",
        "rezim": "plna",
        "zelena": True,
        "navratovy_kod": 0,
        "proslo": 2987,
        "padlo": 0,
        "chyb": 0,
        "preskoceno": 43,
        "sesbirano": 3030,
        "trvalo_s": 731,
        "cervene": [],
    }
    data.update(prepis)
    p = tmp_path / "test_gate_status.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _brana_denik(tmp_path: Path, *, kdy: datetime, pocet: int = 1, chyba: str) -> Path:
    """Tvar 1:1 podle `scripts/nightly-full-gate.sh::_denik_zapis`."""
    p = tmp_path / "test_gate_failures.json"
    p.write_text(
        json.dumps(
            {"failed_at": _iso(kdy), "consecutive": pocet, "last_error": chyba,
             "script": "nightly-full-gate.sh"}
        ),
        encoding="utf-8",
    )
    return p


def test_ux04_uspech_pred_24_5_h_a_timeout_dnes_je_SELHALO(tmp_path):
    """⭐ dnes spadne: úspěch před 24,5 h + timeout dnes v 5:00 ⇒ dnes ✅ „fresh"."""
    r = read_test_gate_status(
        _brana_potvrzenka(tmp_path, pred_hodinami=24.5),
        failures_path=_brana_denik(
            tmp_path,
            kdy=TED_BRANA - timedelta(hours=1),
            chyba="brána nedoběhla do 5400 s a byla ukončena (timeout)",
        ),
        now=TED_BRANA,
    )
    assert r["state"] == "error"
    assert r["reason"] == "failing"
    popisek = r["reason_label"]
    # ⭐ Karta ukáže OBĚ fakta: poslední pokus selhal + poslední dokončený běh.
    assert "timeout" in popisek
    assert "24.5 h" in popisek, popisek
    assert "2987" in popisek, "co víme o posledním dokončeném běhu, se nezahazuje"


def test_ux04_selhani_starsi_nez_potvrzenka_nechava_zelenou(tmp_path):
    r = read_test_gate_status(
        _brana_potvrzenka(tmp_path, pred_hodinami=2),
        failures_path=_brana_denik(tmp_path, kdy=TED_BRANA - timedelta(hours=30), chyba="staré"),
        now=TED_BRANA,
    )
    assert r["state"] == "ok"
    assert r["reason"] == "fresh"


def test_ux04_novejsi_selhani_prebije_i_cervenou(tmp_path):
    """Včerejší červená + dnešní pád brány ⇒ poslední fakt je „nedoběhla"."""
    r = read_test_gate_status(
        _brana_potvrzenka(tmp_path, pred_hodinami=20, zelena=False, padlo=2),
        failures_path=_brana_denik(tmp_path, kdy=TED_BRANA - timedelta(hours=1), chyba="docker neběží"),
        now=TED_BRANA,
    )
    assert r["state"] == "error"
    assert r["reason"] == "failing"
    assert "červen" in r["reason_label"].lower()


# ═══════════════════════════════════════════════════════════════════════════
# 3 · SECOPS16 — dashboard.js: ⛔ `Number(null) = 0` (Node, skutečný soubor)
# ═══════════════════════════════════════════════════════════════════════════

_NODE = shutil.which("node") or shutil.which("nodejs")

_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const mk = (text) => ({ textContent: text });
const results = {};
const platform = {
  className: "", children: [],
  replaceChildren(...c) { this.children = c.map((x) => x.textContent); }
};
const deltaItems = (input.deltaItems || []).map((d) => {
  const target = { textContent: "nedostatek předchozího okna", classes: [],
                   classList: { add(c) { target.classes.push(c); } } };
  results[d.key] = target;
  return {
    dataset: { trendSource: d.source, trendKey: d.key, trendBetter: d.better },
    closest: () => ({ dataset: { deltaDays: String(input.deltaDays || 7) } }),
    querySelector: () => target
  };
});
const badges = (input.badges || []).map((state) => ({
  classList: ["status-badge", "state-" + state],
  getAttribute: () => "Stav: " + state
}));
const byId = {
  "dashboard-policy": mk(JSON.stringify(input.policy)),
  "shadow-comparison-data": input.shadow ? mk(JSON.stringify(input.shadow)) : null,
  "platform-status": platform
};
const document = {
  getElementById: (id) => byId[id] || null,
  querySelectorAll: (sel) => sel === ".delta-item" ? deltaItems
    : sel === ".status-badge" ? badges : [],
  createElement: () => ({ textContent: "" })
};
const window = { setInterval() {}, setTimeout() {}, clearInterval() {},
                 localStorage: { getItem() { return null; }, setItem() {} },
                 location: { reload() {} } };
vm.runInNewContext(fs.readFileSync(input.script, "utf8"),
  { document, window, navigator: {}, Intl, Date, JSON, Number, Math, console });
const out = { platform: platform.className, platformText: platform.children, delta: {} };
for (const [k, t] of Object.entries(results)) out.delta[k] = { text: t.textContent, classes: t.classes };
process.stdout.write(JSON.stringify(out));
"""

_POLICY_JS = {
    "criticalStates": ["error", "critical", "failed"],
    "warningStates": sorted(WARNING_STATES),
    "pairedWindowCriticalMax": 0,
    "shadowStallCycles": 3,
    "autoRefreshMs": 60000,
}


def _spust_dashboard_js(tmp_path: Path, **vstup) -> dict:
    if _NODE is None:  # pragma: no cover - v sandboxu i na Windows node je
        pytest.fail("node není k dispozici — ⛔ test se nesmí tiše přeskočit")
    harness = tmp_path / "harness.js"
    harness.write_text(_HARNESS, encoding="utf-8")
    data = {"script": str(_KOREN / "app" / "static" / "dashboard.js"), "policy": _POLICY_JS, **vstup}
    vstup_json = tmp_path / "vstup.json"
    vstup_json.write_text(json.dumps(data), encoding="utf-8")
    hotovo = subprocess.run(
        [_NODE, str(harness), str(vstup_json)], capture_output=True, text=True, timeout=30
    )
    assert hotovo.returncode == 0, hotovo.stderr
    return json.loads(hotovo.stdout)


def _dny(start: datetime, pocet: int, **hodnoty) -> list[dict]:
    return [
        {"as_of": (start + timedelta(days=i)).strftime("%Y-%m-%d"), **hodnoty}
        for i in range(pocet)
    ]


def test_secops16_chybejici_MAE_neni_minus_100_procent(tmp_path):
    """⭐ dnes spadne: 7 dní MAE 1,8 + 7 dní `null` ⇒ „▼ −1.80 · −100 %" a zelená šipka."""
    body = _dny(datetime(2026, 9, 1), 7, mae_mmol=1.8, paired_count=40) + _dny(
        datetime(2026, 9, 8), 7, mae_mmol=None, paired_count=None
    )
    out = _spust_dashboard_js(
        tmp_path,
        shadow=body,
        deltaItems=[{"source": "shadow", "key": "mae_mmol", "better": "lower"}],
    )
    mae = out["delta"]["mae_mmol"]
    assert "100" not in mae["text"], mae
    assert "trend-good" not in mae["classes"], mae
    assert mae["text"] == "nedostatek předchozího okna"


def test_secops16_chybejici_paired_count_neni_prestal_parovat(tmp_path):
    """⭐ dnes spadne: `paired_count: null` = nula ⇒ „Model A přestal párovat"
    (❔ neznalost vydávaná za 🔴 poruchu)."""
    body = _dny(datetime(2026, 9, 1), 7, paired_count=40) + _dny(
        datetime(2026, 9, 8), 7, paired_count=None
    )
    out = _spust_dashboard_js(tmp_path, shadow=body)
    assert "state-error" not in out["platform"], out


def test_secops16_skutecna_nula_se_porad_pocita(tmp_path):
    """⛔ Protipól: naměřená 0 párování JE výsledek ⇒ 🔴 zůstává."""
    body = _dny(datetime(2026, 9, 1), 7, paired_count=40) + _dny(
        datetime(2026, 9, 8), 7, paired_count=0
    )
    out = _spust_dashboard_js(tmp_path, shadow=body)
    assert "state-error" in out["platform"], out


def test_secops16_ciselna_zmena_se_porad_ukaze(tmp_path):
    body = _dny(datetime(2026, 9, 1), 7, mae_mmol=2.0) + _dny(datetime(2026, 9, 8), 7, mae_mmol=1.5)
    out = _spust_dashboard_js(
        tmp_path,
        shadow=body,
        deltaItems=[{"source": "shadow", "key": "mae_mmol", "better": "lower"}],
    )
    assert "-25.0 %" in out["delta"]["mae_mmol"]["text"]
    assert "trend-good" in out["delta"]["mae_mmol"]["classes"]


# ═══════════════════════════════════════════════════════════════════════════
# 4 · UX05 — tři neaktivní plánované karty ⛔ nebarví platformu
# ═══════════════════════════════════════════════════════════════════════════


def _roadmapa(html: str) -> str:
    start = html.index("🧠 Personalizační platforma")
    return html[start:html.index("</section>", start)]


def test_ux05_neaktivni_planovane_karty_nemaji_varovny_stav(admin_client):
    """⭐ dnes spadne: karty nesou `state-not_instrumented` (je ve WARNING_STATES)."""
    html = admin_client.get("/").text
    karty = _roadmapa(html)
    stavy = re.findall(r'class="status-badge state-([a-z_]+)"', karty)
    assert len(stavy) == 3, stavy
    assert not set(stavy) & set(WARNING_STATES), stavy


def test_ux05_platforma_jen_s_neaktivnimi_kartami_je_v_poradku(admin_client, tmp_path):
    """⭐ dnes spadne (Node): jen tři neaktivní karty ⇒ „⚠️ Platforma vyžaduje pozornost"."""
    html = admin_client.get("/").text
    stavy = re.findall(r'class="status-badge state-([a-z_]+)"', _roadmapa(html))
    out = _spust_dashboard_js(tmp_path, badges=stavy)
    assert out["platform"] == "platform-status state-ok", out


def test_ux05_aktivni_karta_je_porad_ok(admin_client, fake_api):
    fake_api.responses["/overview"]["data"]["instrumentation"] = {
        "readiness": True, "per_user_models": 2, "training_queue": False,
    }
    stavy = re.findall(
        r'class="status-badge state-([a-z_]+)"', _roadmapa(admin_client.get("/").text)
    )
    assert stavy.count("ok") == 2
    assert len(stavy) == 3


# ═══════════════════════════════════════════════════════════════════════════
# 5 · UX06 — souhlasy: ❔ „nevíme" ⛔ není zotavení ani zelená
# ═══════════════════════════════════════════════════════════════════════════

from tests.test_sber_bez_souhlasu_2026_09_22 import (  # noqa: E402
    NADPIS_OK,
    NADPIS_POPLACH,
    _Client as _SouhlasClient,
    _karta,
    _o_souhlasech,
    _prehled,
    _watcher as _souhlas_watcher,
    envelope,
)


def test_ux06_nula_prokazanych_a_4_nevime_NEPOSLE_zotaveni():
    """⭐ dnes spadne: běží poplach (3 účty), pak {0, nevime: 4} ⇒ dnes přijde
    „souhlas je zase doložený u všech účtů" — o 4 účtech ale nevíme nic."""
    sent: list[dict] = []
    client = _SouhlasClient(envelope(data={"sber_bez_souhlasu": _prehled(3, chybi=3)}))
    watcher = _souhlas_watcher(client, sent)
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(0, nevime=4)})
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical"]
    assert watcher._critical.get(CONSENT_COLLECTION_COMPONENT) is True


def test_ux06_skutecna_nula_i_bez_nevime_zotaveni_posle():
    sent: list[dict] = []
    client = _SouhlasClient(envelope(data={"sber_bez_souhlasu": _prehled(3, chybi=3)}))
    watcher = _souhlas_watcher(client, sent)
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(0, nevime=4)})
    asyncio.run(watcher.run_cycle())
    client.ucty = envelope(data={"sber_bez_souhlasu": _prehled(0, nevime=0)})
    asyncio.run(watcher.run_cycle())
    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical", "recovery"]


def test_ux06_prokazany_sber_bez_souhlasu_budi_i_s_nevime():
    """⛔ Pojistka: ❔ u jiných účtů ⛔ neumlčí doložený problém."""
    sent: list[dict] = []
    client = _SouhlasClient(envelope(data={"sber_bez_souhlasu": _prehled(1, chybi=1, nevime=4)}))
    asyncio.run(_souhlas_watcher(client, sent).run_cycle())
    assert [z["severity"] for z in _o_souhlasech(sent)] == ["critical"]


def test_ux06_dlazdice_s_nevime_neukaze_zelenou(admin_client, fake_api):
    """⭐ dnes spadne: nula + 4 ❔ ⇒ zelené „Každý sběr má doložený souhlas"."""
    fake_api.responses["/accounts-consents"] = _karta(sber_bez_souhlasu=_prehled(0, nevime=4))
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_OK not in text
    assert NADPIS_POPLACH not in text
    assert "Ověření souhlasů není úplné" in text


def test_ux06_dlazdice_s_nulou_a_bez_nevime_je_zelena(admin_client, fake_api):
    fake_api.responses["/accounts-consents"] = _karta(sber_bez_souhlasu=_prehled(0, nevime=0))
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_OK in text
    assert "Ověření souhlasů není úplné" not in text


# ═══════════════════════════════════════════════════════════════════════════
# 6 · OPS02 — certifikát: jedno spojení, ověřený řetěz i hostname
# ═══════════════════════════════════════════════════════════════════════════

TED_CERT = datetime(2026, 9, 8, 12, 0, tzinfo=timezone.utc)


def _cert(tmp_path: Path, **pole) -> Path:
    data = {
        "finished_at": _iso(TED_CERT - timedelta(hours=1)),
        "host": "glucobite.example",
        "not_after": "Oct 21 03:54:39 2026 GMT",
        "days_left": 42,
        "issuer": "C = US, O = Let's Encrypt, CN = R11",
        "verify_ok": True,
    }
    data.update(pole)
    for klic, hodnota in list(data.items()):
        if hodnota is ...:
            del data[klic]
    p = tmp_path / "cert_status.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


@pytest.mark.parametrize("vydavatel", ["", None, ...])
def test_ops02_prazdny_vydavatel_neni_OK(tmp_path, vydavatel):
    """⭐ dnes spadne: `issuer: ""` (s_client selhal na druhém spojení) ⇒ ✅."""
    stav = read_cert_status(_cert(tmp_path, issuer=vydavatel), now=TED_CERT)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "no_issuer"
    assert "{" not in stav["reason_label"]


def test_ops02_neovereny_retez_nebo_hostname_je_PROBLEM(tmp_path):
    """⭐ dnes spadne: `verify_ok: false` (cizí doména / nedůvěryhodný řetěz) ⇒ ✅."""
    stav = read_cert_status(_cert(tmp_path, verify_ok=False, verify_code="62"), now=TED_CERT)
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "verify_failed"


def test_ops02_potvrzenka_bez_vysledku_overeni_je_NEVIME(tmp_path):
    """⭐ dnes spadne: potvrzenka bez `verify_ok` (starý skript) ⇒ ✅."""
    stav = read_cert_status(_cert(tmp_path, verify_ok=...), now=TED_CERT)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "no_verify"


def test_ops02_dochazejici_certifikat_prebije_nevime(tmp_path):
    """⛔ Poplach se neztratí: 10 dní do konce + neznámé ověření ⇒ 🔴, ⛔ ne ❔."""
    stav = read_cert_status(_cert(tmp_path, verify_ok=..., days_left=10), now=TED_CERT)
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "expiring_soon"


def test_ops02_overeny_certifikat_je_OK(tmp_path):
    stav = read_cert_status(_cert(tmp_path), now=TED_CERT)
    assert stav["state"] == STATE_OK
    assert stav["verify_ok"] is True


def test_ops02_neovereny_cert_ma_text_do_telefonu():
    from app.alerting import cert_definition

    zprava = cert_definition({"reason": "verify_failed"}).message
    assert "ověř" in zprava.lower()


# G-2 (19. 11. 2026): test_ops02_skript_* (4, spouští scripts/check-cert-expiry.sh) -> test_dohled_v5_soukrome_2026_11_19.py
# (soukromý skript, veřejný export ho nenese).


# ═══════════════════════════════════════════════════════════════════════════
# 7 · V3-18 — matice verzí (O97, O98 → „zbytek dle doporučení", 26. 9.)
# ═══════════════════════════════════════════════════════════════════════════

from app.versions import (  # noqa: E402
    APP_COMPATIBILITY,
    VERDICT_KNOWN_ISSUE,
    VERDICT_OLDER_OK,
    WIDGET_COMPATIBILITY,
    app_update_verdict,
    app_version_verdict,
    widget_version_verdict,
)


def test_v3_18_widget_1_18_0_je_znama_zavada():
    """⭐ dnes spadne (O97): tichá ztráta vzorků po velkém bloku aktivit ⇒ ⛔ ne „jen starší"."""
    r = widget_version_verdict("1.18.0", None)
    assert r["verdict"] == VERDICT_KNOWN_ISSUE
    assert "ztrác" in r["note"]


@pytest.mark.parametrize("verze", ["1.4.0", "1.5.0", "1.6.0", "1.6.1"])
def test_v3_18_apk_1_4_0_az_1_6_1_je_znama_zavada(verze):
    """⭐ dnes spadne (O98): vynucené odhlášení je tiché ⇒ alarmy stojí až 45 min
    bez udání důvodu (AUD-03 zbytek, opraveno 1.7.0)."""
    r = app_version_verdict(f"{verze}+1")
    assert r["verdict"] == VERDICT_KNOWN_ISSUE
    note = r["note"]
    assert "AUD-03" in note
    assert "alarm" in note.lower()
    assert "1.7.0" in note
    # ⭐ Poplach „potřebuje novou" dál chodí (jen se mění štítek).
    assert app_update_verdict(verze, "1.15.0")["needs_update"] is True


@pytest.mark.parametrize(
    ("tabulka", "verze"),
    [("app", "1.7.0"), ("app", "1.12.1"), ("app", "1.14.0"),
     ("widget", "1.22.0"), ("widget", "1.23.0"), ("widget", "1.24.0"), ("widget", "1.17.0")],
)
def test_v3_18_ostatni_verze_se_NEMENI(tabulka, verze):
    """O99 → A: widget 1.22–1.24 a APK 1.12.1 / 1.14.0 zůstávají (brána G4c:
    1.14.0 = `older_ok`)."""
    radek = (APP_COMPATIBILITY if tabulka == "app" else WIDGET_COMPATIBILITY)[verze]
    if tabulka == "app":
        # 🔴 U12 / D2 A (majitel 18. 10. 2026): všechna APK pod 1.32.0 jsou
        # od K-U11-1 ⛔ známá závada (služba na pozadí neběží) — O99 tím
        # přebito rozhodnutím majitele; widget beze změny.
        assert radek["verdict"] == VERDICT_KNOWN_ISSUE
        assert "K-U11-1" in radek["note"]
    else:
        assert radek["verdict"] == VERDICT_OLDER_OK


# G-2 (19. 11. 2026): test_v3_18_brana_g4c_zustava_zelena -> test_dohled_v5_soukrome_2026_11_19.py
# (spouští soukromý scripts/check-kompatibilita-apk.py, veřejný export ho nenese).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
