"""⭐ Záloha CELÉHO SERVERU: karta na `/system` + poplach do Home Assistantu.

⛔⛔ PROČ TENHLE TEST EXISTUJE
------------------------------
V rootově cronu běžel ``/opt/scripts/backup_all.sh`` — ⛔ **mimo git**, takže
o něm nikdo nevěděl a nikdo ho nerevidoval. A **padal každou noc**:

1. ``set -euo pipefail``
2. ``tar -czf … -C / opt/docker`` narazí na živě zapisovaný soubor
   (``jellyfin/config/data/data``) a vypíše „file changed as we read it"
3. ⭐ GNU tar to hlásí **návratovým kódem 1** — což je **VAROVÁNÍ**, ⛔ ne
   chyba (chyba je až 2). ``set -e`` to nerozlišil a skript **okamžitě umřel**.

⇒ ⛔ archiv ``/opt/docker``, ⛔ zálohy docker volumes, ⛔ retence i ⛔ řádek
``=== BACKUP OK ===`` **nikdy nevznikly** (ověřeno proti obsahu NASu:
``Docker/`` = 8 kB, ``volumes/`` prázdné).

⛔⛔ **A hlásič selhání byl rozbitý taky:** ``trap … ERR`` posílal mail, jenže
``mail`` na tom stroji nefunguje — a celé to bylo za ``|| true``. ⇒ **Selhání
hlásiče nic neohlásilo.** Běželo to takhle měsíce.

CO SE TU HLÍDÁ
--------------
1. ⭐ **TŘI STAVY, ⛔ ne dva** — a „nevíme" ⛔ nevypadá ani jako ✅, ani jako ⛔.
2. ⭐ **Tripwire proti tiché regresi:** ``encrypted: false`` je **červená**.
   Nešifrovaná záloha na NASu (777, bez autentizace), kde jsou šifrovací klíče
   z ``.env`` i zdravotní data cizí osoby, ⛔ NESMÍ projít jako „proběhlo".
3. ⭐ **Varování `tar` (exit 1) je VIDĚT**, ⛔ ne umlčené — přesně to je rozdíl
   mezi opravou a zametením pod koberec.
4. ⛔ Poplach o serveru jde **až za** poplachem o pacientovi i o datech.
5. ⛔ Karta netvrdí víc, než ví (⛔ neslibuje obnovitelnost stroje).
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
    NAS_COPY_STALE_AFTER_HOURS,
    SERVER_BACKUP_LOG_PATH,
    SERVER_BACKUP_STALE_AFTER_HOURS,
)

from tests.conftest import FakeApiClient
from tests.test_alerting import WatchClient, envelope


NOW = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)

#: Tvar, který zapisuje `scripts/server/backup-server.sh` (KROK 10).
#: ⛔ Ne vymyšlený — je opsaný z `printf` v tom skriptu. Přesně tahle domněnka
#: („backend to určitě posílá") stála poplach na hlavní zálohu jeho funkčnost.
STATUS = {
    "finished_at": "2026-09-02T10:53:12Z",
    "mount": "/mnt/nas/zaloha",
    "fstype": "nfs",
    "dest": "/mnt/nas/zaloha/2026-09-02",
    "encrypted": True,
    "cipher": "gpg-symmetric-aes256",
    "verified": "full",
    "docker_root_bytes": 1234567890,
    "volumes_count": 2,
    "volumes_bytes": 987654321,
    "total_bytes": 2222222211,
    "tar_warnings": 3,
    "ha_synced": True,
    "retention_deleted": 1,
    "excluded": "jellyfin/config/cache glucobite/backups",
}


def _write(path: Path, payload: object) -> Path:
    path.write_text(
        payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8"
    )
    return path


def _srv(tmp_path: Path, payload: object, *, now: datetime = NOW) -> dict:
    """Přečti status TOU SAMOU cestou, jakou ho čte produkce (`snapshot`).

    ⛔ ZÁMĚRNĚ ⛔ ne přes `read_status` s ručně opsanými parametry: kdyby se
    `snapshot` a test rozešly v tom, co je „prázdný artefakt" nebo co se musí
    rovnat `true`, test by hlídal něco jiného, než co běží.
    """
    cesta = _write(tmp_path / "server_backup_status.json", payload)
    return snapshot(
        backup_path=tmp_path / "chybi_a.json",
        nas_copy_path=tmp_path / "chybi_b.json",
        server_backup_path=cesta,
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
        now=now,
    )["server_backup"]


# ═══════════════════════════════════════════════════════════════════════════
# 1 · TŘI STAVY
# ═══════════════════════════════════════════════════════════════════════════


def test_cerstvy_status_je_ok_a_nese_vsechna_pole(tmp_path):
    stav = _srv(tmp_path, STATUS)
    assert stav["state"] == STATE_OK
    assert stav["reason"] == "fresh"
    assert stav["age_hours"] == pytest.approx(1.11, abs=0.02)
    assert stav["encrypted"] is True
    assert stav["cipher"] == "gpg-symmetric-aes256"
    assert stav["verified"] == "full"
    assert stav["docker_root_bytes"] == 1234567890
    assert stav["volumes_count"] == 2
    assert stav["tar_warnings"] == 3
    assert stav["ha_synced"] is True
    assert stav["retention_deleted"] == 1
    assert "jellyfin" in str(stav["excluded"])


def test_text_mluvi_o_zaloze_serveru_ne_o_kopii(tmp_path):
    """⛔ Karta zálohy serveru ⛔ NESMÍ mluvit o „kopii" — jsou to tři různé
    věci a ve čtyři ráno se to nesmí plést."""
    stav = _srv(tmp_path, {**STATUS, "finished_at": "2026-08-20T10:00:00Z"})
    # ⛔ Stav zůstává PORUCHA (červená karta, poplach) — ⭐ 10. 9. se měnil
    # jen TEXT, ⛔ ne závažnost. U zálohy serveru se navíc ⛔ NEpřeznačuje na ❔
    # (to dělá `choose_nas_copy` jen u druhé kopie).
    assert stav["state"] == STATE_ERROR
    # ⚠️ 2026-09-10: „záloha serveru přestala chodit" je pryč — `backup-server.sh`
    # zapisuje potvrzenku fail-open (`:913`), takže zestárlá potvrzenka
    # ⛔ NEDOKLÁDÁ, že zálohy přestaly běžet. ⭐ Karta říká, co ví, a posílá
    # do logu TOHO skriptu.
    assert "záloha serveru" in stav["reason_label"]
    assert "přestala chodit" not in stav["reason_label"]
    assert "NEMÁME ČERSTVÝ DŮKAZ" in stav["reason_label"]
    assert SERVER_BACKUP_LOG_PATH in stav["reason_label"]
    # ⛔ A pořád ⛔ nesmí mluvit o „kopii" — jsou to tři různé věci.
    assert "kopie přestala" not in stav["reason_label"]


def test_varovani_tar_exit_1_NENI_chyba(tmp_path):
    """⭐⭐ JÁDRO CELÉ OPRAVY. `tar` vrací 1, když se soubor během čtení změnil
    (živá SQLite Jellyfinu, běžící Postgres). Je to VAROVÁNÍ, ⛔ ne chyba —
    a `set -e` na tom v původním skriptu každou noc zabil celou zálohu.

    ⇒ Nenulové `tar_warnings` ⛔ NESMÍ dělat poruchu. Musí být jen VIDĚT.
    """
    for pocet in (0, 3, 250):
        stav = _srv(tmp_path, {**STATUS, "tar_warnings": pocet})
        assert stav["state"] == STATE_OK, f"tar_warnings={pocet} nesmí být porucha"
        assert stav["tar_warnings"] == pocet


def test_NEZASIFROVANA_zaloha_je_CERVENA(tmp_path):
    """⭐⭐ TRIPWIRE PROTI TICHÉ BEZPEČNOSTNÍ REGRESI.

    Skript bez hesla ZÁMĚRNĚ neběží a ⛔ NIKDY nedělá nešifrovaný fallback.
    Kdyby ale někdy někdo tu bránu obešel „ať aspoň něco je", ⛔ nesmí to
    projít jako ✅: v `/opt/docker` je `glucobite/.env` (DATA_ENCRYPTION_KEY,
    CREDENTIALS_ENCRYPTION_KEY, JWT_SECRET_KEY) i zdravotní data cizí osoby
    a NAS je `777` bez autentizace. To ⛔ není provozní drobnost, to je únik.
    """
    stav = _srv(tmp_path, {**STATUS, "encrypted": False})
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "not_encrypted"
    assert "NENÍ ZAŠIFROVANÁ" in stav["reason_label"]


def test_chybejici_pole_encrypted_je_taky_cervene(tmp_path):
    """⭐ Starší (nebo cizí) skript, který o šifrování neví, ⛔ nesmí dostat ✅.
    Pozitivní detekce: zašifrované je jen to, co se prokazatelně ohlásí jako
    zašifrované."""
    bez = {k: v for k, v in STATUS.items() if k != "encrypted"}
    stav = _srv(tmp_path, bez)
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "not_encrypted"


def test_prazdny_archiv_je_problem(tmp_path):
    """Nulová záloha je HORŠÍ než žádná — vypadá jako splněná povinnost."""
    stav = _srv(tmp_path, {**STATUS, "docker_root_bytes": 0})
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "empty_artifact"


def test_nula_volumes_NENI_chyba_ale_je_videt(tmp_path):
    """⭐ Stroj bez docker volumes je legitimní stav (a `volumes_count` u nás
    hlídá spíš POKLES, který je vidět číslem na kartě). ⛔ Poruchu z toho
    nedělat — jinak by čerstvá instalace svítila červeně od prvního dne."""
    stav = _srv(tmp_path, {**STATUS, "volumes_count": 0, "volumes_bytes": 0})
    assert stav["state"] == STATE_OK
    assert stav["volumes_count"] == 0


def test_chybejici_soubor_je_NEVIME_a_rekne_kde_hledal(tmp_path):
    chybi = tmp_path / "neexistuje.json"
    stav = snapshot(
        backup_path=tmp_path / "a.json",
        nas_copy_path=tmp_path / "b.json",
        server_backup_path=chybi,
        # 🔐 `cert_path` je POVINNÝ (2026-09-08) — viz docstring `snapshot`.
        cert_path=tmp_path / "chybi_cert.json",
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=tmp_path / "chybi_cleanup.json",
        now=NOW,
    )["server_backup"]
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "not_mounted"
    assert stav["path"] == str(chybi)
    assert "nedoletěl mountem" in stav["reason_label"]


@pytest.mark.parametrize("obsah", ["", "{rozbité", "[]", json.dumps({"encrypted": True})])
def test_nesmyslny_obsah_je_NEVIME_ne_porucha(tmp_path, obsah):
    stav = _srv(tmp_path, obsah)
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "unparseable"


def test_razitko_z_budoucnosti_je_NEVIME(tmp_path):
    stav = _srv(tmp_path, {**STATUS, "finished_at": "2026-09-05T00:00:00Z"})
    assert stav["state"] == STATE_UNKNOWN
    assert stav["reason"] == "clock_skew"


def test_stary_status_je_PROBLEM_a_posledni_uspech_zustane_videt(tmp_path):
    stav = _srv(tmp_path, {**STATUS, "finished_at": "2026-08-25T10:00:00Z"})
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "stale"
    assert stav["finished_at"] == "2026-08-25T10:00:00Z"
    assert stav["docker_root_bytes"] == 1234567890


# ═══════════════════════════════════════════════════════════════════════════
# 2 · PRÁH
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "stari_h, ocekavany_stav",
    [
        (1, STATE_OK),
        (25, STATE_OK),
        (47, STATE_OK),      # ⭐ JEDNO vynechání se toleruje
        (51, STATE_OK),
        (53, STATE_ERROR),   # ⛔ druhá noc bez zálohy = poplach
        (72, STATE_ERROR),
    ],
)
def test_prah_52h_prezije_jedno_vynechani_ne_dve(tmp_path, stari_h, ocekavany_stav):
    finished = (NOW - timedelta(hours=stari_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert _srv(tmp_path, {**STATUS, "finished_at": finished})["state"] == ocekavany_stav


def test_prah_je_odvozeny_z_cyklu_24h():
    """⭐ Cyklus 4:45 → 24 h; práh musí přežít jeden zmeškaný běh (48 h),
    mít rezervu na protažený běh (archiv se celý ověřuje rozšifrováním),
    ⛔ ale nemlčet tři dny."""
    assert SERVER_BACKUP_STALE_AFTER_HOURS == 52.0
    assert 48 < SERVER_BACKUP_STALE_AFTER_HOURS < 72
    # Stejná logika jako u kopie na NAS — ⭐ shoda je záměr, ⛔ ne náhoda.
    assert SERVER_BACKUP_STALE_AFTER_HOURS == NAS_COPY_STALE_AFTER_HOURS


# ═══════════════════════════════════════════════════════════════════════════
# 3 · POPLACH DO HOME ASSISTANTU (⛔ místo rozbitého mailu)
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


def _reader(server="ok", nas="ok", backup="ok"):
    sablona = {
        "ok": {"state": STATE_OK, "reason": "fresh"},
        "error": {"state": STATE_ERROR, "reason": "stale"},
        "unknown": {"state": STATE_UNKNOWN, "reason": "not_mounted"},
    }
    return lambda: {
        "backup": dict(sablona[backup]),
        "backup_nas": dict(sablona[nas]),
        "server_backup": dict(sablona[server]),
    }


def test_stara_zaloha_serveru_posle_poplach_a_pak_zotaveni():
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    stav = {"s": "error"}
    watcher = _watcher(sender, lambda: _reader(server=stav["s"])())
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())  # trvalý problém → ⛔ žádná druhá zpráva
    assert [p["component"] for p in sent] == ["server_backup"]
    # ⚠️ 2026-09-10: ⛔ ne „NEPROBĚHLA" (to dohled neví), ⭐ ale pořád `critical`
    # a pořád je z textu poznat, o kterou ze tří záloh jde.
    assert sent[0]["severity"] == "critical"
    assert "NEVÍME, jestli ZÁLOHA CELÉHO SERVERU proběhla" in sent[0]["message"]
    assert "NEPROBĚHLA" not in sent[0]["message"]
    assert sent[0]["url"] == "https://192.0.2.10:9443/system"

    stav["s"] = "ok"
    asyncio.run(watcher.run_cycle())
    assert sent[1]["severity"] == "recovery"
    assert "NEPROBĚHLA" not in sent[1]["message"]
    assert "zase probíhá" in sent[1]["message"]


def test_cerstva_zaloha_serveru_mlci():
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    asyncio.run(_watcher(sender, _reader()).run_cycle())
    assert sent == []


def test_NEVIME_o_zaloze_serveru_nebudi():
    """⛔ Budit kvůli „nevím" by naučilo majitele poplachy ignorovat. Vidět to
    musí být na kartě, ⛔ ne webhookem."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = _watcher(sender, _reader(server="unknown"))
    asyncio.run(watcher.run_cycle())
    assert sent == []
    assert "server_backup" not in watcher._critical


def test_zaloha_serveru_jde_UPLNE_POSLEDNI():
    """⛔ ŽELEZNÉ POŘADÍ. Každý webhook má timeout až 4 s na kanál, takže
    „kdo je ve frontě první" ⛔ není kosmetika:

        1. pacient    — nefunkční noční hypo alarm
        2. backup     — ten den nejsou data pacienta nikde
        3. backup_nas — data jsou, ale v jediné kopii
        4. server     — data jsou v pořádku; chybí jen to, z čeho by se stroj
                        znovu postavil
    """
    sent = []

    async def sender(_url, payload):
        sent.append(payload["component"])

    client = WatchClient()
    client.patients = envelope(data={
        "contract": "patient-ops-v1",
        "patients": [{"label": "P-aa11bb", "state": "critical",
                      "reasons": ["cgm_gap_night_now"]}],
        "worst_state": "critical", "counts": {"critical": 1},
    })
    asyncio.run(
        _watcher(sender, _reader(server="error", nas="error", backup="error"),
                 client=client).run_cycle()
    )
    assert sent.index("patient:P-aa11bb") < sent.index("backup")
    assert sent.index("backup") < sent.index("backup_nas")
    assert sent.index("backup_nas") < sent.index("server_backup")


def test_o_zaloze_serveru_se_dozvime_i_kdyz_backend_neodpovida():
    """⭐ Čte se ZE SOUBORU, ⛔ ne z backendu — a „nemám z čeho postavit stroj"
    chceš vědět obzvlášť tehdy, když je backend na kolenou."""
    sent = []

    async def sender(_url, payload):
        sent.append(payload["component"])

    class MrtvyBackend(WatchClient):
        def login(self, username, password):
            raise OSError("backend neodpovídá")

    asyncio.run(_watcher(sender, _reader(server="error"), client=MrtvyBackend()).run_cycle())
    assert sent == ["server_backup"]


def test_texty_rozlisuji_vsechny_tri_zalohy():
    """⛔ Ve čtyři ráno se to nesmí plést. Tři zprávy = tři různé věci."""
    zaloha, kopie, server = ALERTS["backup"], ALERTS["backup_nas"], ALERTS["server_backup"]
    # ⚠️ 2026-09-10: „NEPROBĚHLA" zmizelo ze VŠECH TŘÍ — dohled to u žádné
    # z nich neví (všechny tři skripty píšou potvrzenku fail-open).
    # ⭐ Rozlišitelnost tří zpráv tím ⛔ netrpí, a přesně to hlídá tenhle test:
    # každá pojmenuje SVOU věc. 📌 Proč: `test_sourozenci_potvrzenek_2026_09_10.py`.
    assert "denní ZÁLOHA" in zaloha.message
    assert "kopie záloh na NAS" in kopie.message
    assert "ZÁLOHA CELÉHO SERVERU" in server.message
    for definice in (zaloha, kopie, server):
        assert "NEPROBĚHLA" not in definice.message
    assert len({zaloha.message, kopie.message, server.message}) == 3
    assert "{hours}" in server.reminder
    assert server.path == "/system"
    # ⭐ Explicitní zotavení — bez něj by se text skládal náhradami z `message`
    # a zpráva o zotavení by pořád obsahovala „NEPROBĚHLA".
    assert server.recovery and "NEPROBĚHLA" not in server.recovery


# ═══════════════════════════════════════════════════════════════════════════
# 4 · KARTA NA `/system`
# ═══════════════════════════════════════════════════════════════════════════


def _stranka(tmp_path: Path, *, server: object | None) -> str:
    cesta = tmp_path / "server_backup_status.json"
    if server is not None:
        _write(cesta, server)
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        backup_status_path=str(tmp_path / "backup_status.json"),
        nas_copy_status_path=str(tmp_path / "nas_copy_status.json"),
        server_backup_status_path=str(cesta),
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


def _cerstvy(**over) -> dict:
    return {
        **STATUS,
        "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **over,
    }


def _blok(html: str) -> str:
    return html.split("🖥️ Záloha celého serveru", 1)[1].split("</section>", 1)[0]


def test_karta_existuje_a_ma_svuj_nazev(tmp_path):
    html = _stranka(tmp_path, server=_cerstvy())
    assert "🖥️ Záloha celého serveru" in html
    assert "server_backup_status.finished_at" in html


def test_karta_ukazuje_ze_je_to_zasifrovane_a_OVERENE(tmp_path):
    """⭐ „Zašifrováno" i „ověřeno rozšifrováním" jsou dvě různá tvrzení
    a obě musí být na kartě vidět — jinak si člověk domyslí to lepší."""
    blok = _blok(_stranka(tmp_path, server=_cerstvy()))
    assert "zašifrováno" in blok
    assert "gpg-symmetric-aes256" in blok
    assert "ověřeno rozšifrováním: full" in blok


def test_karta_ukazuje_varovani_tar(tmp_path):
    """⭐ Exit 1 se ⛔ NEUMLČEL — je vidět číslem."""
    blok = _blok(_stranka(tmp_path, server=_cerstvy(tar_warnings=7)))
    assert "server_backup_status.tar_warnings" in blok
    assert "7×" in blok


def test_karta_nezasifrovane_zalohy_je_CERVENA_a_rekne_ze_jde_o_unik(tmp_path):
    blok = _blok(_stranka(tmp_path, server=_cerstvy(encrypted=False)))
    assert 'class="status-badge state-error"' in blok
    assert "NENÍ ZAŠIFROVÁNO" in blok
    assert "únik" in blok


def test_karta_chybejici_soubor_je_NEVIME_a_poradi_s_mountem(tmp_path):
    blok = _blok(_stranka(tmp_path, server=None))
    assert 'class="status-badge state-unknown"' in blok
    assert "status se k dohledu nedostal" in blok
    assert "nedoletěl mountem" in blok
    # ⭐ RUN10 / V-7: popisek obecně (⛔ autorův deploy/redeploy.sh);
    # vysvětlivky karty v šabloně jsou samostatná položka RUN10.
    assert "kterým dohled spouštíte" in blok
    from app.backup_status import REASON_LABELS
    assert "redeploy.sh" not in REASON_LABELS["not_mounted"]
    assert 'class="status-badge state-error"' not in blok


def test_karta_NESLIBUJE_obnovitelnost_a_pripomina_escrow(tmp_path):
    """⭐ „Čerstvý status" ⛔ NENÍ důkaz, že z toho jde postavit server —
    a hlavně: ⛔ **záloha zašifrovaná heslem, které bylo jen na mrtvém stroji,
    je nepoužitelná** (`51-OFFSITE-ZALOHY-NAVRH.md` §5.2). Karta to musí říct
    sama, jinak si to člověk domyslí špatným směrem."""
    blok = _blok(_stranka(tmp_path, server=_cerstvy()))
    assert "neznamená, že z toho jde postavit server" in blok
    assert "escrow" in blok
    assert "50-ZALOHA-KLICU.md" in blok


def test_karta_rekne_ze_sama_na_obnovu_GlucoBite_NESTACI(tmp_path):
    """⛔ `glucobite/backups` je z archivu vyloučené — a to musí být napsané,
    ⛔ ne skryté. Jinak by se v katastrofě hledalo něco, co tam není."""
    blok = _blok(_stranka(tmp_path, server=_cerstvy()))
    assert "NESTAČÍ k obnově GlucoBite" in blok
    assert "jellyfin/config/cache" in blok


def test_karta_nese_JEDEN_odznak(tmp_path):
    """⛔ `dashboard.js` počítá stav platformy z KAŽDÉHO `status-badge`.
    Sedm odznaků na kartě = jedna porucha nahlášená sedmkrát."""
    assert _blok(_stranka(tmp_path, server=_cerstvy())).count('class="status-badge') == 1


def test_stranka_prezije_uplne_rozbity_status(tmp_path):
    """⛔ Kosmetický údaj nesmí shodit celou obrazovku Systém."""
    html = _stranka(tmp_path, server="{{{ rozbité")
    assert "🖥️ Záloha celého serveru" in html
    assert 'class="status-badge state-unknown"' in _blok(html)


# ═══════════════════════════════════════════════════════════════════════════
# 5 · MOUNT + SKRIPT — statické kontroly, ať se to nerozejde
# ═══════════════════════════════════════════════════════════════════════════


# G-2 (19. 11. 2026): test_redeploy_mountuje_i_treti_status_soubor a test_skript_* (4) -> test_server_backup_status_soukrome_2026_11_19.py
# (čtou soukromé deploy/redeploy.sh a scripts/server/backup-server.sh, veřejný export je nenese).


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
