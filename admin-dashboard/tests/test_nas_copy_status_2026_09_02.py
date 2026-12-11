# VEREJNA NAHRADA (GENERALKA-1, 19. 11. 2026) - v exportu misto soukromeho originalu.
# Vypusteny jen kontroly provozniho admin-dashboard/deploy/redeploy.sh nebo soukromych docs
# (ve verejnem repu nejsou). Puvod: tools/export/nahrady-core.toml.
"""⭐ Kopie záloh na NAS: karta na `/system` + poplach do Home Assistantu.

PROČ TENHLE TEST EXISTUJE
-------------------------
`scripts/backup-to-nas.sh` (cron 4:20) píše `data/nas_copy_status.json` až po
prokázaném úspěchu — a ⛔ **do 2. 9. 2026 ho nikdo nečetl**. „Kopie na NAS
přestala chodit" tedy byla porucha bez pozorovatele.

⚠️ A při té příležitosti se ukázalo, že poplach na HLAVNÍ zálohu byl mrtvý
taky: `evaluate_sources` ho hledá v `overview.data.system.backup`, jenže
backend to pole do projekce pro dohled vůbec neposílá (existuje jen na
`/api/health/ops`, kam dohled nechodí). Testy z 26. 8. to nechytily, protože
si ten tvar odpovědi **vyrobily samy** — nikdy neověřily, že ho backend
opravdu posílá.

⇒ Oboje se teď čte **přímo ze souboru** (read-only bind-mount), ⛔ bez
rebuildu backendu.

CO SE TU HLÍDÁ
--------------
1. ⭐ **TŘI STAVY, ⛔ ne dva** — a hlavně to, že „nevíme" nevypadá ani jako
   ✅, ani jako ⛔.
2. Práh 52 h: přežije JEDNO vynechání, druhé ohlásí.
3. ⛔ Poplach o záloze se zařadí **za** poplach o pacientovi.
4. Karta netvrdí víc, než ví (⛔ neslibuje obnovitelnost).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from app.alerting import ALERTS, HAAlertWatcher
from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    STATE_UNKNOWN,
    read_status,
    snapshot,
)
from app.config import DashboardSettings
from app.main import create_app
from app.policy import (
    BACKUP_STALE_AFTER_HOURS,
    CLEANUP_STALE_AFTER_HOURS,
    NAS_COPY_STALE_AFTER_HOURS,
    SERVER_BACKUP_STALE_AFTER_HOURS,
)

from tests.conftest import FakeApiClient
from tests.test_alerting import WatchClient, envelope


NOW = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)

#: ⭐ DOSLOVNÝ obsah, který 2. 9. 2026 ležel na serveru. ⛔ Ne vymyšlený tvar —
#: přesně tahle domněnka („backend to určitě posílá") stála poplach na hlavní
#: zálohu jeho funkčnost.
REALNY_STATUS = {
    "finished_at": "2026-09-02T10:53:12Z",
    "mount": "/mnt/nas/zaloha",
    "fstype": "nfs",
    "dest": "/mnt/nas/zaloha/glucobite",
    "source_age_hours": 7,
    "db_bytes": 10345859,
    "uploads_bytes": 667229,
    "model_registry_bytes": 930390,
    "copied": 0,
    "skipped": 3,
}


def _write(path: Path, payload: object) -> Path:
    path.write_text(
        payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8"
    )
    return path


def _nas(tmp_path: Path, payload: object, *, now: datetime = NOW) -> dict:
    return read_status(
        _write(tmp_path / "nas_copy_status.json", payload),
        stale_after_hours=NAS_COPY_STALE_AFTER_HOURS,
        now=now,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1 · TŘI STAVY
# ═══════════════════════════════════════════════════════════════════════════


def test_realny_status_ze_serveru_je_ok(tmp_path):
    stav = _nas(tmp_path, REALNY_STATUS)
    assert stav["state"] == STATE_OK
    assert stav["reason"] == "fresh"
    assert stav["age_hours"] == pytest.approx(1.11, abs=0.02)
    assert stav["dest"] == "/mnt/nas/zaloha/glucobite"
    assert stav["fstype"] == "nfs"
    assert stav["source_age_hours"] == 7


def test_zkopirovano_nula_NENI_chyba(tmp_path):
    """⭐ Kopie je idempotentní: co už na NASu celé je, se znovu nepřenáší.

    Hlídá se STAV („je to tam a je to čerstvé?"), ⛔ ne akce („kopírovalo se
    dneska?"). Reálný status ze serveru má `copied: 0, skipped: 3`.
    """
    stav = _nas(tmp_path, {**REALNY_STATUS, "copied": 0, "skipped": 3})
    assert stav["state"] == STATE_OK
    assert (stav["copied"], stav["skipped"]) == (0, 3)


def test_prazdna_model_registry_je_legitimni(tmp_path):
    """Bez běžícího Model A shadow ta záloha vůbec nevzniká (backup.sh:87)."""
    stav = _nas(tmp_path, {**REALNY_STATUS, "model_registry_bytes": 0})
    assert stav["state"] == STATE_OK


def test_stary_status_je_PROBLEM_ne_neznamo(tmp_path):
    stav = _nas(
        tmp_path,
        {**REALNY_STATUS, "finished_at": "2026-08-30T10:53:12Z"},  # ~73 h
    )
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "stale"
    # ⭐ Poslední úspěch musí zůstat vidět — je to nejdůležitější údaj při
    # rozhodování, jak moc to hoří.
    assert stav["finished_at"] == "2026-08-30T10:53:12Z"
    assert stav["db_bytes"] == 10345859


def test_prazdna_kopie_je_taky_problem(tmp_path):
    """Nulová záloha je HORŠÍ než žádná — vypadá jako splněná povinnost."""
    stav = _nas(tmp_path, {**REALNY_STATUS, "db_bytes": 0})
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "empty_artifact"


def test_chybejici_soubor_je_NEVIME_a_rekne_kde_hledal(tmp_path):
    """⭐ TA PAST: `alert-deadman-ping-url` byl na hostu, ale nemountoval se —
    a vypadalo to úplně stejně jako „nenastaveno". Proto se u ❔ vrací i cesta,
    na které to dohled hledal UVNITŘ kontejneru."""
    chybi = tmp_path / "neexistuje.json"
    stav = read_status(chybi, stale_after_hours=NAS_COPY_STALE_AFTER_HOURS, now=NOW)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "not_mounted"
    assert stav["path"] == str(chybi)
    assert stav["age_hours"] is None
    assert "nedoletěl mountem" in stav["reason_label"]


def test_neprecitelny_soubor_je_NEVIME(tmp_path):
    """Adresář místo souboru = OSError. ⛔ Nesmí to shodit ani lhát."""
    adresar = tmp_path / "jako_soubor"
    adresar.mkdir()
    stav = read_status(adresar, stale_after_hours=NAS_COPY_STALE_AFTER_HOURS, now=NOW)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] in {"unreadable", "unparseable"}


@pytest.mark.parametrize(
    "obsah",
    ["", "{tohle není json", "[]", json.dumps({"db_bytes": 1}),
     json.dumps({"finished_at": "včera"})],
)
def test_nesmyslny_obsah_je_NEVIME_ne_porucha(tmp_path, obsah):
    stav = _nas(tmp_path, obsah)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "unparseable"


def test_razitko_z_budoucnosti_je_NEVIME(tmp_path):
    """Rozjeté hodiny / špatné pásmo ⛔ nesmí vyrobit věčné „čerstvé"."""
    stav = _nas(tmp_path, {**REALNY_STATUS, "finished_at": "2026-09-05T00:00:00Z"})
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "clock_skew"


def test_tri_stavy_maji_tri_ruzne_odznaky():
    """⛔ Kdyby se `error` a `unknown` mapovaly na týž odznak, byla by to zase
    jen dvojice „OK / něco je jinak" — a přesně to se tu neopakuje."""
    assert len({STATE_OK, STATE_ERROR, STATE_UNKNOWN}) == 3
    macros = (
        Path(__file__).parents[1] / "app" / "templates" / "macros.html"
    ).read_text(encoding="utf-8")
    assert "'error': ('⛔'" in macros
    assert "'unknown': ('❔'" in macros


# ═══════════════════════════════════════════════════════════════════════════
# 2 · PRÁH — jedno vynechání ano, dvě ne
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "stari_h, ocekavany_stav",
    [
        (1, STATE_OK),      # normální stav hodinu po běhu
        (25, STATE_OK),     # den bez běhu ještě není nic
        (47, STATE_OK),     # ⭐ JEDNO vynechání se toleruje
        (51, STATE_OK),     # těsně pod prahem
        (53, STATE_ERROR),  # ⛔ druhý den bez kopie = poplach
        (72, STATE_ERROR),  # tři dny ticha = dávno poplach
    ],
)
def test_prah_52h_prezije_jedno_vynechani_ne_dve(tmp_path, stari_h, ocekavany_stav):
    finished = (NOW - timedelta(hours=stari_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stav = _nas(tmp_path, {**REALNY_STATUS, "finished_at": finished})
    assert stav["state"] == ocekavany_stav


def test_hlavni_zaloha_ma_prisnejsi_prah_nez_kopie():
    """⭐ Asymetrie je ZÁMĚR: hlavní záloha je jediná kopie dat (⛔ netoleruje
    vynechání), kopie na NAS je druhá kopie (jedno vynechání pořád znamená dvě
    existující kopie). ⛔ Nesrovnávat „pro konzistenci"."""
    assert BACKUP_STALE_AFTER_HOURS == 36.0
    assert NAS_COPY_STALE_AFTER_HOURS == 52.0
    assert BACKUP_STALE_AFTER_HOURS < NAS_COPY_STALE_AFTER_HOURS
    # Cyklus je 24 h → práh musí přežít jeden zmeškaný běh (48 h) a mít rezervu,
    # ale ⛔ nesmí mlčet tři dny.
    assert 48 < NAS_COPY_STALE_AFTER_HOURS < 72


# ═══════════════════════════════════════════════════════════════════════════
# 3 · POPLACH DO HOME ASSISTANTU
# ═══════════════════════════════════════════════════════════════════════════


def _watcher(sender, backup_reader, *, client=None):
    return HAAlertWatcher(
        client=client or WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=sender,
        backup_reader=backup_reader,
    )


def _reader(nas_state="ok", backup_state="ok"):
    sablona = {
        "ok": {"state": STATE_OK, "reason": "fresh"},
        "error": {"state": STATE_ERROR, "reason": "stale"},
        "unknown": {"state": STATE_UNKNOWN, "reason": "not_mounted"},
    }
    return lambda: {
        "backup": dict(sablona[backup_state]),
        "backup_nas": dict(sablona[nas_state]),
    }


def test_stara_kopie_posle_poplach_a_zotaveni_rekne_ze_zase_bezi():
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    stav = {"nas": "error"}
    watcher = _watcher(sender, lambda: _reader(nas_state=stav["nas"])())
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())  # trvalý problém → ⛔ žádná druhá zpráva
    assert [p["component"] for p in sent] == ["backup_nas"]
    assert sent[0]["severity"] == "critical"
    # ⚠️ 2026-09-10: text přepsán. Dohled ⛔ NEVÍ, že kopie neproběhla — ví jen,
    # že nemá čerstvý důkaz. 📌 `tests/test_nas_poplach_rika_pravdu_2026_09_10.py`.
    assert "NEVÍME, jestli kopie záloh na NAS proběhla" in sent[0]["message"]
    assert "NEPROBĚHLA" not in sent[0]["message"]
    assert sent[0]["url"] == "https://192.0.2.10:9443/system"

    stav["nas"] = "ok"
    asyncio.run(watcher.run_cycle())
    assert sent[1]["severity"] == "recovery"
    # ⛔ Zotavení NESMÍ znovu říct „NEPROBĚHLA" — bez explicitního `recovery`
    # by se text skládal náhradami z `message`, na které tahle věta nesedí.
    assert "NEPROBĚHLA" not in sent[1]["message"]
    assert "zase probíhá" in sent[1]["message"]


def test_cerstva_kopie_mlci():
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    asyncio.run(_watcher(sender, _reader()).run_cycle())
    assert sent == []


def test_NEVIME_nebudi_ale_ani_netvrdi_ze_je_ok():
    """⛔ Budit kvůli „nevím" by naučilo majitele poplachy ignorovat. Vidět to
    ale musí být — a to řeší karta na `/system`, ne webhook."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = _watcher(sender, _reader(nas_state="unknown", backup_state="unknown"))
    asyncio.run(watcher.run_cycle())
    assert sent == []
    assert "backup_nas" not in watcher._critical
    assert "backup" not in watcher._critical


def test_rozbita_ctecka_nezabije_cyklus_ani_poplach_o_pacientovi():
    """⛔ Výjimka při čtení souboru nesmí umlčet poplachy o pacientech."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    def vybuchni():
        raise OSError("mount je pryč")

    client = WatchClient()
    client.patients = envelope(data={
        "contract": "patient-ops-v1",
        "patients": [{"label": "P-aa11bb", "state": "critical",
                      "reasons": ["cgm_gap_night_now"]}],
        "worst_state": "critical", "counts": {"critical": 1},
    })
    asyncio.run(_watcher(sender, vybuchni, client=client).run_cycle())
    assert [p["component"] for p in sent] == ["patient:P-aa11bb"]


def test_poplach_o_zaloze_jde_AZ_ZA_poplachem_o_pacientovi():
    """⛔ ŽELEZNÉ POŘADÍ: mrtvý CGM alarm je vždycky přednější než
    nezkopírovaná záloha. Každý webhook má timeout až 4 s na kanál, takže
    „kdo je ve frontě první" ⛔ není kosmetika."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload["component"])

    client = WatchClient(scheduler="failed")
    client.patients = envelope(data={
        "contract": "patient-ops-v1",
        "patients": [{"label": "P-aa11bb", "state": "critical",
                      "reasons": ["cgm_gap_night_now"]}],
        "worst_state": "critical", "counts": {"critical": 1},
    })
    asyncio.run(_watcher(sender, _reader(nas_state="error"), client=client).run_cycle())
    assert "patient:P-aa11bb" in sent and "backup_nas" in sent
    assert sent.index("patient:P-aa11bb") < sent.index("backup_nas")


def test_soubor_ozivil_mrtvy_poplach_na_hlavni_zalohu():
    """⛔ NÁLEZ 2026-09-02: `ALERTS["backup"]` se v provozu nikdy nespustil,
    protože backend pole `backup` do projekce pro dohled neposílá. Čtení
    souboru je záchranná síť."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    asyncio.run(_watcher(sender, _reader(backup_state="error")).run_cycle())
    assert [p["component"] for p in sent] == ["backup"]
    # ⚠️ 2026-09-10: text už ⛔ neříká „NEPROBĚHLA" (potvrzenku píše `backup.sh`
    # fail-open, takže o tom dohled ⛔ nic neví) — ⭐ ale poplach jde ven pořád
    # a pořád je `critical`. ⭐ To je celá pointa: ⛔ nezmlkl, ⭐ jen nelže.
    assert sent[0]["severity"] == "critical"
    assert "NEVÍME, jestli denní ZÁLOHA proběhla" in sent[0]["message"]
    assert "NEPROBĚHLA" not in sent[0]["message"]


def test_backend_ma_prednost_pred_souborem_a_neposle_se_to_dvakrat():
    """Kdyby backend `backup` někdy začal posílat, ⛔ nesmí vzniknout dva
    poplachy na tutéž věc — soubor je jen záložní cesta."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    class SBackupem(WatchClient):
        def get(self, endpoint, token, *, window=None):
            odpoved = super().get(endpoint, token, window=window)
            if endpoint == "/overview":
                odpoved["data"]["system"]["backup"] = {"ok": True, "status": "ok"}
            return odpoved

    watcher = _watcher(sender, _reader(backup_state="error"), client=SBackupem())
    asyncio.run(watcher.run_cycle())
    # Backend říká „v pořádku" → jeho slovo platí, ze souboru se nic nepřidá.
    assert [p["component"] for p in sent] == []
    assert watcher._critical["backup"] is False


def test_o_zalohach_se_dozvime_i_kdyz_backend_neodpovida():
    """⭐ Stav záloh se čte ZE SOUBORU, ⛔ ne z backendu — takže „nemáme zálohu"
    se dozvíme obzvlášť tehdy, když je backend na kolenou.

    ⛔ A zároveň se z toho cyklu ⛔ nesmí poslat falešné zotavení o
    komponentách, o kterých jsme tentokrát nezjistili nic.
    """
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    class MrtvyBackend(WatchClient):
        def login(self, username, password):
            raise OSError("backend neodpovídá")

    watcher = _watcher(sender, _reader(nas_state="error"), client=MrtvyBackend())
    watcher._critical["scheduler"] = True  # z dřívějška known-bad
    asyncio.run(watcher.run_cycle())
    assert [p["component"] for p in sent] == ["backup_nas"]
    # ⛔ Žádné „scheduler zase běží" — o schedulerech jsme se nic nedozvěděli.
    assert watcher._critical["scheduler"] is True


def test_pri_nedostupnem_backendu_se_NEpinguje_deadman():
    """⛔ Pojistka mrtvého muže smí pípnout jen po PROKÁZANÉM přečtení backendu.
    Přidání záloh do toho cyklu na tom ⛔ nesmí nic změnit."""
    pings = []

    async def sender(_url, _payload):
        pass

    async def pinger(url):
        pings.append(url)

    class MrtvyBackend(WatchClient):
        def login(self, username, password):
            raise OSError("backend neodpovídá")

    watcher = HAAlertWatcher(
        client=MrtvyBackend(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        sender=sender,
        pinger=pinger,
        deadman_ping_url="https://hc-ping.com/uuid",
        backup_reader=_reader(),
    )
    asyncio.run(watcher.run_cycle())
    assert pings == []


def test_texty_poplachu_rozlisuji_zalohu_od_kopie():
    """Ve čtyři ráno se to ⛔ nesmí plést: „ZÁLOHA" = ten den nejsou data
    nikde; „KOPIE NA NAS" = zůstala jen jedna kopie."""
    kopie, zaloha = ALERTS["backup_nas"], ALERTS["backup"]
    # ⚠️ 2026-09-10: „NEPROBĚHLA" je pryč u OBOU — dohled ani u jedné neví,
    # jestli běh proběhl (oba skripty píšou potvrzenku fail-open). ⭐ Rozlišení
    # „záloha" × „kopie" ale ⛔ zmizet nesmí: ve čtyři ráno je to ten rozdíl
    # mezi „ten den nejsou data nikde" a „zůstala jen jedna kopie".
    assert "kopie záloh na NAS" in kopie.message
    assert "NEPROBĚHLA" not in kopie.message
    assert "denní ZÁLOHA" in zaloha.message
    assert "NEPROBĚHLA" not in zaloha.message
    assert kopie.message != zaloha.message
    assert "{hours}" in kopie.reminder
    assert kopie.path == "/system"
    # ⭐ Explicitní zotavení u OBOU (jinak by recovery zpráva zněla „NEPROBĚHLA").
    for definice in (kopie, zaloha):
        assert definice.recovery and "NEPROBĚHLA" not in definice.recovery


# ═══════════════════════════════════════════════════════════════════════════
# 4 · KARTA NA `/system`
# ═══════════════════════════════════════════════════════════════════════════


def _stranka(tmp_path: Path, *, nas: object | None, hlavni: object | None) -> str:
    cesty = {}
    for jmeno, obsah in (("nas_copy_status.json", nas), ("backup_status.json", hlavni)):
        cesta = tmp_path / jmeno
        if obsah is not None:
            _write(cesta, obsah)
        cesty[jmeno] = str(cesta)
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        backup_status_path=cesty["backup_status.json"],
        nas_copy_status_path=cesty["nas_copy_status.json"],
        # 🔒 RUN9d: karta NAS jen v konfiguraci produkce majitele.
        nas_copy_card=True,
    )
    with TestClient(
        create_app(api_client=FakeApiClient(), settings=settings),
        base_url="https://testserver",
    ) as client:
        login_page = client.get("/login")
        csrf = re.search(r'name="login_csrf_token" value="([^"]+)"', login_page.text)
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
        page = client.get("/system")
    assert page.status_code == 200
    return page.text


def _cerstvy() -> dict:
    return {
        **REALNY_STATUS,
        "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def test_karta_ma_nazev_a_nesmi_slibovat_obnovitelnost(tmp_path):
    """⭐ Čerstvý status ⛔ NENÍ důkaz, že z té zálohy jde obnovit. Karta to
    musí říct sama — jinak si to člověk domyslí špatným směrem."""
    html = _stranka(tmp_path, nas=_cerstvy(), hlavni=_cerstvy())
    assert "💾 Kopie záloh na NAS" in html
    assert "Neznamená to, že z ní jde databázi obnovit" in html
    assert "30-SERVER-A-DOHLED.md" in html


def test_karta_cerstvy_stav(tmp_path):
    html = _stranka(tmp_path, nas=_cerstvy(), hlavni=_cerstvy())
    # ⚠️ 2026-09-03: strojový kód řádku se přejmenoval z
    # `nas_copy_status.finished_at` na `backup_nas.finished_at`. Důvod: karta
    # už neměří JEDEN mechanismus, ale „druhou kopii" bez ohledu na směr
    # (server tlačí / NAS si tahá) — kód pojmenovaný podle jednoho ze souborů
    # by po otočení směru ⛔ lhal. Pole specifická pro push (velikosti, cíl,
    # počty) si svoje `nas_copy_status.*` kódy nechávají.
    assert "backup_nas.finished_at" in html
    assert 'class="status-badge state-ok"' in html
    assert "kopie prokazatelně doběhla" in html
    # ⭐ Údaje z JSONu, ať je vidět CO se zkopírovalo, ne jen ŽE se zkopírovalo.
    assert "/mnt/nas/zaloha/glucobite" in html
    assert "přeskočeno 3" in html
    assert 'class="status-badge state-error"' not in html


def test_karta_stary_stav_je_NEVIME_a_ne_cervene(tmp_path):
    """⚠️⚠️ PŘEPSÁNO 2026-09-10 — původně se tenhle test jmenoval
    „…_je_cervene_a_ne_neznamo" a **zamykal chybu**: zestárlá potvrzenka
    ⛔ NENÍ důkaz, že kopie přestala chodit.

    🪤 10. 9. 2026 poslal dohled 2× „KOPIE ZÁLOH NA NAS NEPROBĚHLA" nad
    kopiemi, které proběhly každou noc — nešlo jen přepsat potvrzenku
    (skript je při jejím zápisu fail-open). ⇒ ⭐ Karta musí říct ❔, ⛔ ne ⛔,
    a musí poslat do logu, kde je pravda.
    """
    html = _stranka(
        tmp_path,
        nas={**REALNY_STATUS, "finished_at": "2026-01-01T00:00:00Z"},
        hlavni=_cerstvy(),
    )
    # ⚠️ Řezat se MUSÍ: na `/system` jsou karty tři a ostatní dvě mají v tomhle
    # testu chybějící status ⇒ ❔ a radu s mountem. Bez řezu by test tvrdil
    # něco jiného, než si myslí.
    karta = html.split('aria-label="Kopie záloh na NAS"')[1].split(
        'aria-label="Záloha celého serveru"'
    )[0]
    assert 'class="status-badge state-unknown"' in karta
    assert "NEMÁME ČERSTVÝ DŮKAZ" in karta
    # ⛔ Věta, kvůli které to celé vzniklo, se ⛔ nesmí objevit.
    assert "kopie přestala chodit" not in karta
    assert "NEPROBĚHLA" not in karta
    # ⭐ A hlavně: musí být vidět, KDE se pravda hledá.
    assert "/var/log/glucobite-nas-copy.log" in karta
    # ⛔ Rada „nedoletěl mountem" patří jen k CHYBĚJÍCÍ potvrzence — tahle se
    # přečetla, takže by poslala člověka hledat úplně jinam.
    assert "nedoletěl mountem" not in karta
    assert 'class="status-badge state-error"' not in karta


def test_karta_chybejici_soubor_je_NEVIME_a_poradi_s_mountem(tmp_path):
    """⭐ Tři stavy, ne dva: ❔ nesmí vypadat jako ✅ ani jako ⛔ — a musí
    poradit tu jedinou věc, která to řeší."""
    html = _stranka(tmp_path, nas=None, hlavni=None)
    assert 'class="status-badge state-unknown"' in html
    assert "status se k dohledu nedostal" in html
    assert "nedoletěl mountem" in html
    # ⭐ RUN10 / V-7: popisek obecně (⛔ autorův deploy/redeploy.sh);
    # vysvětlivky karty v šabloně jsou samostatná položka RUN10.
    assert "kterým dohled spouštíte" in html
    from app.backup_status import REASON_LABELS
    assert "redeploy.sh" not in REASON_LABELS["not_mounted"]
    assert 'class="status-badge state-error"' not in html
    # ⛔ A hlavně: nikde se to netváří jako v pořádku.
    assert "Status je čerstvý" not in html


def test_karta_ukazuje_i_hlavni_zalohu_at_jde_poznat_co_se_rozbilo(tmp_path):
    """Když zestárne obojí, rozbila se ZÁLOHA, ne kopírování — a naopak."""
    html = _stranka(
        tmp_path,
        nas={**REALNY_STATUS, "finished_at": "2026-01-01T00:00:00Z"},
        hlavni=_cerstvy(),
    )
    assert "backup_status.finished_at" in html
    assert "Hlavní záloha (zdroj té kopie)" in html


def test_karta_nese_jeden_odznak_na_blok(tmp_path):
    """⛔ `dashboard.js` počítá stav platformy z KAŽDÉHO `status-badge`.
    Šest odznaků na kartě = jedna porucha nahlášená šestkrát."""
    html = _stranka(tmp_path, nas=_cerstvy(), hlavni=_cerstvy())
    zaloha_blok = html.split("💾 Kopie záloh na NAS", 1)[1].split("</section>", 1)[0]
    assert zaloha_blok.count('class="status-badge') == 2


def test_stranka_prezije_i_uplne_rozbity_status(tmp_path):
    """⛔ Kosmetický údaj nesmí shodit celou obrazovku Systém."""
    html = _stranka(tmp_path, nas="{{{ rozbité", hlavni="")
    assert "💾 Kopie záloh na NAS" in html
    assert 'class="status-badge state-unknown"' in html


# ═══════════════════════════════════════════════════════════════════════════
# 5 · MOUNT — statická kontrola, ať se kód a deploy nerozejdou
# ═══════════════════════════════════════════════════════════════════════════


def test_snapshot_vraci_vsechny_komponenty(tmp_path):
    """⚠️ 2026-09-02 (odpoledne): přibyl TŘETÍ zdroj — záloha celého serveru.

    ⭐ `server_backup_path` je ZÁMĚRNĚ **povinný** parametr. Kdyby měl výchozí
    hodnotu, dal by se nový zdroj tiše vynechat — a přesně tak vypadá porucha,
    kterou tenhle modul existuje odhalovat. Tenhle test tu asymetrii drží.
    """
    vysledek = snapshot(
        backup_path=tmp_path / "chybi_a.json",
        nas_copy_path=tmp_path / "chybi_b.json",
        server_backup_path=tmp_path / "chybi_c.json",
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
        now=NOW,
    )
    # ⭐ 2026-09-17: PÁTÝ zdroj — úklid dat (`cleanup`).
    assert set(vysledek) == {
        "backup",
        "backup_nas",
        "server_backup",
        "cert",
        "cleanup",
    }
    assert vysledek["backup"]["stale_after_hours"] == BACKUP_STALE_AFTER_HOURS
    assert vysledek["backup_nas"]["stale_after_hours"] == NAS_COPY_STALE_AFTER_HOURS
    assert vysledek["server_backup"]["stale_after_hours"] == SERVER_BACKUP_STALE_AFTER_HOURS
    # ⚠️⚠️ ⛔ JINÝ ŘÁD NEŽ OSTATNÍ TŘI, a je to ZÁMĚR: úklid běží TÝDNĚ.
    # ⛔ Kdyby to někdo „pro pořádek" srovnal na 52 h, karta by svítila
    # oranžově šest dní v týdnu a naučila by majitele barvu přehlížet.
    assert vysledek["cleanup"]["stale_after_hours"] == CLEANUP_STALE_AFTER_HOURS
    assert vysledek["cleanup"]["stale_after_hours"] > 168.0


# ═══════════════════════════════════════════════════════════════════════════
# 6 · ⭐ ČÍM DRUHÁ KOPIE VZNIKÁ (`choose_nas_copy`)
#
# ⚠️ ⛔ TENHLE ODDÍL JE NÁHRADA ZA SMAZANÝ `test_nas_pull_status_2026_09_03.py`
# (4. 9. 2026, dohled 1.9.2). Ten soubor měl **496 řádků a 29 zelených testů**
# nad variantou „NAS si zálohy sám odveze přes SSH", která byla 3. 9. ZAMÍTNUTA
# a ⛔ nikdy neběžela. ⭐ Jeho JEDINÝ dodnes platný přínos byla pojistka
# „⛔ karta se ⛔ NESMÍ chovat jinak, než se chovala předtím" — a ta se sem
# přenesla, ⛔ aby se s mrtvým kódem nesmazalo i živé pokrytí.
# ═══════════════════════════════════════════════════════════════════════════


def test_znama_potvrzenka_rekne_ze_kopii_vyrobil_PUSH(tmp_path):
    """⭐ Řádek „Jak druhá kopie vzniká" je JEDINÉ místo, kde je na dohledu
    vidět, ČÍM ta kopie vzniká — bez něj by se z karty nedalo poznat, na který
    skript a cron se při poruše dívat."""
    stav = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=_write(tmp_path / "nas_copy_status.json", _cerstvy()),
        server_backup_path=tmp_path / "c.json",
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
    )["backup_nas"]
    assert stav["state"] == STATE_OK
    assert stav["mechanism"] == "push"
    assert stav["stale_after_hours"] == NAS_COPY_STALE_AFTER_HOURS
    # ⭐ Údaje z potvrzenky zůstávají čitelné (velikosti, cíl, počty).
    assert stav["db_bytes"] == REALNY_STATUS["db_bytes"]
    assert stav["dest"] == REALNY_STATUS["dest"]
    assert stav["push_state"] == STATE_OK


def test_stara_potvrzenka_je_NEVIME_ale_mechanismus_znama_dal(tmp_path):
    """⚠️⚠️ OTOČENO 2026-09-10. Původní znění („zestárlý status je PROKÁZANÁ
    porucha") ⛔ bylo chybné — skript je při zápisu potvrzenky fail-open, takže
    stará potvrzenka pokrývá i stav „kopíruje se dál a jen o tom nevíme".

    ⭐ Co ale platí dál: potvrzenka se PŘEČETLA, takže pořád víme, ČÍM ta
    poslední kopie vznikla — a `mechanism` ⛔ nesmí spadnout na `None`, jinak
    šablona schová celý blok s velikostmi, cílem a počty.
    """
    stav = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=_write(
            tmp_path / "nas_copy_status.json",
            {**REALNY_STATUS, "finished_at": "2026-01-01T00:00:00Z"},
        ),
        server_backup_path=tmp_path / "c.json",
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
    )["backup_nas"]
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "stale"
    assert stav["mechanism"] == "push"
    # ⭐ Poslední úspěch i jeho velikosti zůstávají čitelné — je to nejdůležitější
    # údaj při rozhodování, jak moc to hoří.
    assert stav["db_bytes"] == REALNY_STATUS["db_bytes"]


def test_bez_potvrzenky_je_mechanismus_NEZNAMY_a_rekne_KDE_hledal(tmp_path):
    """⛔ „Nevíme" ⛔ nesmí tvrdit „vzniká pushem" — o druhé kopii nevíme nic.

    ⚠️ A musí poradit, KTERÝ soubor chybí: přesně tuhle past už tu byl
    `alert-deadman-ping-url` (na hostu založený, nemountovaný, a v dohledu
    k nerozeznání od „nikdy nenastaveno").
    """
    stav = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=tmp_path / "nas_copy_status.json",
        server_backup_path=tmp_path / "c.json",
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
    )["backup_nas"]
    assert stav["state"] == STATE_UNKNOWN
    assert stav["mechanism"] is None
    assert stav["push_path"].endswith("nas_copy_status.json")


def test_karta_ukaze_smer_kdyz_ho_zna_a_pomlcku_kdyz_ne(tmp_path):
    """🪤 Šablona ⛔ NESMÍ spadnout, když `mechanism` chybí nebo je `None`.

    ⭐ Dohled je „fail-open směrem k provozu": radši ❔ „nevíme" než rozbitá
    stránka Systém.
    """
    # ⚠️ ⛔ DVA RŮZNÉ ADRESÁŘE: `_stranka` soubor jen ČTE, když ho nemá zapsat.
    # Ve sdíleném `tmp_path` by druhé volání našlo status z prvního a test by
    # tiše testoval něco jiného, než co si myslí.
    (tmp_path / "se").mkdir()
    (tmp_path / "bez").mkdir()
    zname = _stranka(tmp_path / "se", nas=_cerstvy(), hlavni=_cerstvy())
    assert "🔁 Jak druhá kopie vzniká" in zname
    assert "server tlačí na NAS" in zname

    nezname = _stranka(tmp_path / "bez", nas=None, hlavni=None)
    assert "🔁 Jak druhá kopie vzniká" in nezname
    # ⛔ Bez potvrzenky se směr NETVRDÍ — jen se ukáže, kde se soubor hledal.
    assert "server tlačí na NAS (nas_copy_status.json)" not in nezname
    assert "nas_copy_status.json" in nezname


def test_po_smazani_pullu_uz_kod_nikde_nezustal():
    """🪤 ⛔ MRTVÝ KÓD NAD STAVEM, KTERÝ NEMŮŽE NASTAT, ⛔ NENÍ NEŠKODNÝ.

    `nas_pull_status.json` ⛔ nikdy nevznikl (varianta „pull" byla 3. 9. 2026
    zamítnuta), takže ⛔ `redeploy.sh` nad ním při KAŽDÉM deployi tiskl
    „POZOR: ... neexistuje" a `/system` držela trvalé „❔". ⭐ Varování, které
    nemůže zhasnout, je **trénink ignorovat varování** — a příště zhasne
    i to opravdové. 📌 `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`.
    """
    koren = Path(__file__).parents[1]
    for soubor in (
        koren / "app" / "backup_status.py",
        koren / "app" / "config.py",
        koren / "app" / "policy.py",
        koren / "app" / "main.py",
        koren / "app" / "templates" / "system.html",
    ):
        text = soubor.read_text(encoding="utf-8")
        # ⭐ Zmínka v komentáři („tohle tu bylo a proč zmizelo") je ŽÁDOUCÍ.
        # ⛔ Co tu být nesmí, je ŽIVÁ cesta k souboru, který nikdy nevznikne.
        assert "/data/nas_pull_status.json" not in text, soubor.name
        assert "nas_pull_path" not in text, soubor.name


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
