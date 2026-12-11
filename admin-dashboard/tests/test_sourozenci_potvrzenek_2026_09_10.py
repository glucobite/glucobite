"""🔴 TÁŽ LEŽ U ZBYLÝCH TŘÍ POTVRZENEK (2026-09-10).

⛔⛔ CO SE STALO A PROČ TENHLE SOUBOR NENÍ O KOPII NA NAS
---------------------------------------------------------
10. 9. 2026 poslal dohled 2× *„KOPIE ZÁLOH NA NAS NEPROBĚHLA"* nad kopiemi,
které proběhly každou noc. Příčina ⛔ nebyla v NASu: `scripts/backup-to-nas.sh`
nemohl od 9. 9. přepsat potvrzenku (deploy jí rekurzivním `chown` přepsal
vlastníka) a protože je při jejím zápisu **fail-open**, ⭐ kopíroval dál a jen
si postěžoval do logu. Opravu textu drží
`tests/test_nas_poplach_rika_pravdu_2026_09_10.py`.

🔴 **Jenže ten fail-open ⛔ NENÍ vlastnost kopie na NAS.** Všechny tři záložní
skripty zapisují potvrzenku týmž vzorem:

    if [ -w "$STATUS_FILE" ]; then …zapiš… ; else log "status přeskočen"; fi

    `scripts/backup.sh:143`               → `backup_status.json`
    `scripts/backup-to-nas.sh`            → `nas_copy_status.json`   ← shořelo
    `scripts/server/backup-server.sh:913` → `server_backup_status.json`

⇒ ⭐ *„ZÁLOHA NEPROBĚHLA"* a *„ZÁLOHA CELÉHO SERVERU NEPROBĚHLA"* byly stejně
nepodložené jako ta věta o kopii — ⛔ jen u nich to zatím nevybouchlo.
📌 Čekat, až vybouchne každá zvlášť, ⛔ není plán.

⭐ CO SE TÍM ⛔ NEMĚNÍ (a co tenhle soubor hlídá nejpřísněji)
------------------------------------------------------------
⛔ **Poplachy chodí dál a jsou dál `critical`.** U hlavní zálohy a u zálohy
serveru zůstává i stav ⛔ ``error`` (⛔ na rozdíl od kopie na NAS se
⛔ nepřeznačuje na ❔) — protože sázka je jiná: chybějící druhá kopie znamená
„zbyla jedna", chybějící HLAVNÍ záloha znamená ⛔ **za ten den nejsou data
nikde**. ⇒ ⭐ Mění se **pravdivost**, ⛔ ne naléhavost ani práh.

⭐ A TŘETÍ NÁLEZ, KTERÝ NEBYL O ZESTÁRLÉ POTVRZENCE
---------------------------------------------------
⛔ ``not_encrypted`` u zálohy serveru (potvrzenka hlásí **hotovou, ale
nezašifrovanou** zálohu) chodil ven jako *„ZÁLOHA CELÉHO SERVERU NEPROBĚHLA"*.
⇒ Zpráva o **úniku** dorazila jako zpráva o vynechaném cronu — a poslala
člověka řešit úplně jinou věc, než která hoří.

⛔ Totéž u certifikátu: jedna věta *„obnova selhala"* pokrývala čtyři různé
důvody včetně ``wrong_issuer`` (obnova mohla proběhnout — jen nginx servíruje
cizí certifikát) a ``expiring_soon_stale`` (⛔ tvrzení z **dopočtu**, o kterém
`read_cert_status` sám píše, že umí jen podstřelit).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from app.alerting import (
    _DEFINICE_POTVRZENEK,
    ALERTS,
    WAKE_ON_STALE_UNKNOWN,
    HAAlertWatcher,
    backup_definition,
    cert_definition,
    cleanup_definition,
    server_backup_definition,
    stari_potvrzenky,
)
from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    STATE_UNKNOWN,
    read_status,
    snapshot,
)
from app.policy import (
    BACKUP_LOG_PATH,
    BACKUP_STALE_AFTER_HOURS,
    CERT_STATUS_STALE_AFTER_HOURS,
    CLEANUP_STALE_AFTER_HOURS,
    NAS_COPY_STALE_AFTER_HOURS,
    SERVER_BACKUP_LOG_PATH,
    SERVER_BACKUP_STALE_AFTER_HOURS,
)

from tests.test_alerting import WatchClient


TEHDY = datetime(2026, 9, 10, 10, 13, tzinfo=timezone.utc)  # 12:13 v Praze

#: Potvrzenka hlavní zálohy — ⭐ přesně ta čtyři pole, která `backup.sh`
#: doopravdy píše (`:148`). ⛔ Nic o cíli, ⛔ nic o ověření: proto o tom
#: karta ani poplach ⛔ nesmějí mluvit.
ZALOHA = {
    "finished_at": "2026-09-08T01:00:00Z",
    "db_bytes": 10345859,
    "uploads_bytes": 667229,
    "model_registry_bytes": 930390,
}

#: Potvrzenka zálohy celého serveru (`backup-server.sh:914`), zkrácená na to,
#: co čte `read_status`.
SERVER = {
    "finished_at": "2026-09-08T02:45:00Z",
    "mode": "push",
    "mount": "/mnt/nas/zaloha",
    "fstype": "nfs",
    "dest": "/mnt/nas/zaloha/server",
    "encrypted": True,
    "cipher": "gpg-symmetric-aes256",
    "verified": "full",
    "docker_root_bytes": 1234567890,
    "volumes_count": 2,
    "volumes_bytes": 456,
    "total_bytes": 1234568346,
    "tar_warnings": 0,
    "ha_synced": True,
    "retention_deleted": 1,
    "excluded": "jellyfin",
}

#: ⛔ Slova, kterými dohled tvrdí, že běh **selhal**. Ze zestárlé potvrzenky
#: ⛔ nesmí padnout ani jedno — ⭐ z ní plyne jen „nemám důkaz".
ZAKAZANA_SLOVA_U_ZESTARLE = ("NEPROBĚHLA", "neproběhl", "přestala chodit", "SELHALA")


def _stav(tmp_path: Path, jmeno: str, obsah: dict | None, *, now=TEHDY) -> dict:
    """Přečti potvrzenky TOU SAMOU cestou jako produkce (`snapshot`).

    ⛔ ZÁMĚRNĚ ⛔ ne `read_status` s ručně opsanými parametry: `subject`
    i `log_path` se nastavují právě ve `snapshot`, takže ručně opsaný test by
    hlídal jiný text, než jaký uvidí majitel.
    """
    cesty = {
        klic: tmp_path / f"{klic}.json"
        for klic in ("backup", "nas", "server", "cert", "cleanup")
    }
    if obsah is not None:
        cesty[jmeno].write_text(json.dumps(obsah), encoding="utf-8")
    return snapshot(
        backup_path=cesty["backup"],
        nas_copy_path=cesty["nas"],
        server_backup_path=cesty["server"],
        cert_path=cesty["cert"],
        # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
        cleanup_path=cesty["cleanup"],
        now=now,
    )


def _watcher(sender, reader, *, now=TEHDY, reminder_hours=3):
    return HAAlertWatcher(
        client=WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=reminder_hours,
        sender=sender,
        now=lambda: now() if callable(now) else now,
        backup_reader=reader,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1 · 🔴 HLAVNÍ ZÁLOHA — ⛔ netvrdit selhání, ⭐ ale pořád budit
# ═══════════════════════════════════════════════════════════════════════════


def test_hlavni_zaloha_zestarla_potvrzenka_NETVRDI_selhani(tmp_path):
    """🔴 Potvrzenka z 8. 9. 01:00, „teď" je 10. 9. 12:13 (~57 h > práh 36 h).

    ⛔ V žádné z těch vět — poplach, připomínka, zotavení, karta — ⛔ nesmí
    padnout slovo, které tvrdí, že záloha **selhala**. ⭐ Dohled to neví.
    """
    stav = _stav(tmp_path, "backup", ZALOHA)["backup"]
    assert stav["reason"] == "stale"

    definice = backup_definition(stav)
    for text in (
        definice.message,
        definice.reminder,
        ALERTS["backup"].message,
        ALERTS["backup"].reminder,
        ALERTS["backup"].recovery or "",
    ):
        for slovo in ZAKAZANA_SLOVA_U_ZESTARLE:
            assert slovo not in text, (slovo, text)

    # ⭐ Popisek na kartě to slovo obsahovat SMÍ — ⛔ ale jen v ZÁPORU
    # („to NEZNAMENÁ, že záloha neproběhla"). ⇒ hlídá se, že ten zápor tam
    # doopravdy je; ⛔ jinak by prošla i věta, která selhání tvrdí.
    popisek = str(stav["reason_label"])
    assert "NEZNAMENÁ, že záloha neproběhla" in popisek
    assert "přestala chodit" not in popisek
    assert "NEMÁME ČERSTVÝ DŮKAZ" in popisek


def test_hlavni_zaloha_rekne_co_vi_a_kam_se_podivat(tmp_path):
    """⭐ „Nevíme" samo o sobě nestačí — člověk musí vědět, CO má udělat."""
    definice = backup_definition(_stav(tmp_path, "backup", ZALOHA)["backup"])
    assert "NEVÍME, jestli denní ZÁLOHA proběhla" in definice.message
    assert "potvrzenka je stará 57 h" in definice.message
    # ⭐ Naléhavost: ⛔ z poplachu se ⛔ nesmí stát pouhá informace.
    assert "HNED" in definice.message
    assert BACKUP_LOG_PATH in definice.message
    assert BACKUP_LOG_PATH in definice.reminder
    # ⛔ Notifikace jde do TELEFONU — dlouhá zpráva se ořízne právě tam, kde je
    # to, podle čeho se dá jednat.
    assert len(definice.message) <= 180


def test_hlavni_zaloha_PORAD_BUDI_a_je_to_CRITICAL(tmp_path):
    """🔴 ⛔ NEJDŮLEŽITĚJŠÍ TEST V SOUBORU — pojistka proti „opravě", která by
    poplach umlčela.

    ⭐ Cílem ⛔ **není méně poplachů**. Kdyby přeformulování textu shodilo
    závažnost, vznikla by přesně ta porucha, kterou dohled má odhalovat:
    22 dní bez záloh a ticho (6. 8. 2026).
    """
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    snap = _stav(tmp_path, "backup", ZALOHA)
    asyncio.run(_watcher(sender, lambda: snap).run_cycle())

    assert [p["component"] for p in sent] == ["backup"]
    assert sent[0]["severity"] == "critical"
    # ⛔ A stav v datech zůstal PORUCHA — ⛔ nepřeznačuje se na ❔ jako u NAS.
    assert snap["backup"]["state"] == STATE_ERROR
    assert "NEVÍME, jestli denní ZÁLOHA proběhla" in sent[0]["message"]
    assert sent[0]["url"] == "https://192.0.2.10:9443/system"


def test_hlavni_zaloha_prazdna_JE_prokazana_porucha_a_smi_rict_SELHALA(tmp_path):
    """⭐ Tady potvrzenka **sama** hlásí nulovou velikost ⇒ ⛔ víme, že je zle.

    ⛔ Prázdná záloha je horší než žádná — vypadá jako splněná povinnost.
    """
    stav = _stav(
        tmp_path,
        "backup",
        {
            **ZALOHA,
            "finished_at": (TEHDY - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "db_bytes": 0,
        },
    )["backup"]
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "empty_artifact"

    definice = backup_definition(stav)
    assert "denní ZÁLOHA SELHALA" in definice.message
    assert "PRÁZDNÁ" in definice.message
    assert "NEVÍME" not in definice.message


def test_hlavni_zaloha_zotaveni_dorazi_a_nelze_ho_splest(tmp_path):
    """⭐ Čerstvá potvrzenka ⇒ zotavení. ⛔ A ⛔ nesmí v něm zůstat „NEVÍME"
    (to by znělo, že problém trvá) ani „NEPROBĚHLA"."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    stav = {"snap": _stav(tmp_path, "backup", ZALOHA)}
    watcher = _watcher(sender, lambda: stav["snap"])
    asyncio.run(watcher.run_cycle())
    assert sent[0]["severity"] == "critical"

    stav["snap"] = _stav(
        tmp_path,
        "backup",
        {
            **ZALOHA,
            "finished_at": (TEHDY - timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 2
    assert sent[1]["severity"] == "recovery"
    assert "záloha zase probíhá" in sent[1]["message"]
    assert "NEVÍME" not in sent[1]["message"]
    assert "NEPROBĚHLA" not in sent[1]["message"]


# ═══════════════════════════════════════════════════════════════════════════
# 2 · 🔴 ZÁLOHA CELÉHO SERVERU
# ═══════════════════════════════════════════════════════════════════════════


def test_zaloha_serveru_zestarla_potvrzenka_NETVRDI_selhani(tmp_path):
    stav = _stav(tmp_path, "server", SERVER)["server_backup"]
    assert stav["reason"] == "stale"
    assert stav["state"] == STATE_ERROR  # ⛔ závažnost se ⛔ nehnula

    definice = server_backup_definition(stav)
    for text in (
        definice.message,
        definice.reminder,
        ALERTS["server_backup"].message,
        ALERTS["server_backup"].reminder,
        ALERTS["server_backup"].recovery or "",
    ):
        for slovo in ZAKAZANA_SLOVA_U_ZESTARLE:
            assert slovo not in text, (slovo, text)

    # ⭐ Na kartě jen v ZÁPORU — viz protějšek u hlavní zálohy.
    popisek = str(stav["reason_label"])
    assert "NEZNAMENÁ, že záloha serveru neproběhla" in popisek
    assert "přestala chodit" not in popisek
    assert "NEVÍME, jestli ZÁLOHA CELÉHO SERVERU proběhla" in definice.message
    assert SERVER_BACKUP_LOG_PATH in definice.message


def test_zaloha_serveru_PORAD_BUDI(tmp_path):
    """🔴 Druhá pojistka proti umlčení (viz protějšek u hlavní zálohy)."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    snap = _stav(tmp_path, "server", SERVER)
    asyncio.run(_watcher(sender, lambda: snap).run_cycle())
    assert [p["component"] for p in sent] == ["server_backup"]
    assert sent[0]["severity"] == "critical"


def test_NEZASIFROVANA_zaloha_mluvi_o_UNIKU_ne_o_neprobehnuti(tmp_path):
    """🔴 ⛔ NÁLEZ, KTERÝ NENÍ O ZESTÁRLÉ POTVRZENCE.

    ⭐ Záloha **proběhla** — ⛔ jenže nezašifrovaná, na NASu, který je 777 a bez
    autentizace. ⇒ Leží tam čitelně šifrovací klíče i zdravotní data cizí
    osoby. ⛔ Do 10. 9. o tom dorazila věta „ZÁLOHA CELÉHO SERVERU NEPROBĚHLA",
    tedy zpráva o vynechaném cronu — ⛔ nepravda, která posílá řešit jinou věc.
    """
    stav = _stav(
        tmp_path,
        "server",
        {
            **SERVER,
            "finished_at": (TEHDY - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "encrypted": False,
        },
    )["server_backup"]
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "not_encrypted"

    definice = server_backup_definition(stav)
    assert "NENÍ ZAŠIFROVANÁ" in definice.message
    assert "únik" in definice.message
    # ⛔ Ani náznak, že by běh nedoběhl — doběhl.
    assert "NEPROBĚHLA" not in definice.message
    assert "NEVÍME" not in definice.message
    assert "únik" in definice.reminder


def test_prazdny_archiv_serveru_smi_rict_SELHALA(tmp_path):
    stav = _stav(
        tmp_path,
        "server",
        {
            **SERVER,
            "finished_at": (TEHDY - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "docker_root_bytes": 0,
        },
    )["server_backup"]
    assert stav["reason"] == "empty_artifact"
    assert "ZÁLOHA CELÉHO SERVERU SELHALA" in server_backup_definition(stav).message


# ═══════════════════════════════════════════════════════════════════════════
# 3 · 🔐 CERTIFIKÁT — ⛔ jedna věta na čtyři různé poruchy
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "reason, musi_obsahovat, nesmi_obsahovat",
    [
        # ⭐ Jediný důvod, u kterého se „obnova selhala" tvrdit SMÍ: měřeno
        # zvenku, čerstvě, a certbot obnovuje při 30 dnech.
        ("expiring_soon", "obnova selhala", "DOPOČET"),
        # ⛔ Dopočet ze zestárlé potvrzenky ⛔ není důkaz o obnově.
        ("expiring_soon_stale", "DOPOČET", "obnova selhala"),
        # ⛔ Úplně jiná porucha: obnova mohla proběhnout, jen nginx servíruje
        # cizí certifikát. ⚠️ Self-signed má platnost 10 let ⇒ podle počtu dní
        # vypadá výborně a Garmin ho přesto odmítne.
        ("wrong_issuer", "CIZÍ autority", "obnova selhala"),
        # ⛔ Tohle už není „blíží se" — tohle JE.
        ("empty_artifact", "VYPRŠEL", "obnova selhala"),
    ],
)
def test_certifikat_kazdy_duvod_ma_svou_vetu(reason, musi_obsahovat, nesmi_obsahovat):
    definice = cert_definition({"state": STATE_ERROR, "reason": reason})
    assert musi_obsahovat in definice.message
    assert nesmi_obsahovat not in definice.message
    # ⭐ Důsledek („hodinky/appka/Garmin") musí zůstat — ⛔ „certifikát vyprší"
    # nikoho neprobudí.
    assert any(
        slovo in definice.message.lower() for slovo in ("hodinky", "appka", "garmin")
    ), definice.message


def test_certifikat_neznamy_duvod_spadne_na_STATICKY_text():
    """⭐ Fail-safe ke slabšímu tvrzení: neznámý důvod ⇒ text, který mluví
    o DŮSLEDKU a ⛔ netvrdí příčinu."""
    definice = cert_definition({"state": STATE_ERROR, "reason": "neco_noveho"})
    assert definice is ALERTS["cert"]
    assert "obnova selhala" not in definice.message
    assert "není v pořádku" in definice.message


# ═══════════════════════════════════════════════════════════════════════════
# 4 · ⛔ POJISTKY: prahy, rozlišitelnost, úplnost
# ═══════════════════════════════════════════════════════════════════════════


def test_zadny_prah_se_neposunul():
    """⛔ „Míň poplachů" ⛔ NENÍ cíl. ⭐ Ztlumit otravný poplach zvýšením prahu
    je přesně to, před čím projekt varuje ve vlastní kapitole gotchas."""
    assert BACKUP_STALE_AFTER_HOURS == 36.0
    assert NAS_COPY_STALE_AFTER_HOURS == 52.0
    assert SERVER_BACKUP_STALE_AFTER_HOURS == 52.0
    assert CERT_STATUS_STALE_AFTER_HOURS == 48.0
    # 🧹 2026-09-17: ⭐⭐ TENHLE PRÁH JE ŘÁDOVĚ JINÝ NEŽ OSTATNÍ ČTYŘI — ZÁMĚRNĚ.
    # Úklid běží `0 4 * * 0`, tedy **týdně** ⇒ mezi běhy je 168 h.
    # ⛔ Kdyby sem někdo „pro pořádek" sjednotil hodnotu s ostatními (36–52 h),
    # karta by svítila oranžově šest dní v týdnu a ⭐ naučila by majitele
    # barvu přehlížet. 180 h = 168 + 12 h odklad.
    assert CLEANUP_STALE_AFTER_HOURS == 180.0
    assert CLEANUP_STALE_AFTER_HOURS > 168.0, "musí přežít celý týdenní interval"


def test_kazda_z_PETI_potvrzenek_ma_SVUJ_stavitel_textu():
    """⛔ Kdyby nová potvrzenka na seznam nepřibyla, tiše by spadla zpátky na
    statický text pro všechny důvody — ⭐ tedy na tu chybu, kterou tenhle
    balík odstraňuje. ⇒ Seznam se hlídá, ⛔ nepamatuje.

    ⚠️ 2026-09-17: ze čtyř je pět (`cleanup`). ⭐ A přesně proto tenhle test
    existuje: jméno funkce i množina se musely změnit **spolu s kódem**,
    ⛔ nešlo na to zapomenout.
    """
    assert set(_DEFINICE_POTVRZENEK) == {
        "backup",
        "backup_nas",
        "server_backup",
        "cert",
        "cleanup",
    }
    # ⭐ Klíče se musí krýt s tím, co obchází `_apply_backup_files`.
    # 🪤 Tenhle assert ČTE ZDROJÁK — je to berlička, ⛔ ne důkaz chování.
    # ⭐ Proto pod ním následuje test, který totéž ověří SPUŠTĚNÍM
    # (`test_cleanup_potvrzenka_projde_az_do_poplachu`).
    zdroj = (Path(__file__).parents[1] / "app" / "alerting.py").read_text(
        encoding="utf-8"
    )
    assert (
        'for component in ("backup", "backup_nas", "server_backup", "cert", "cleanup")'
        in zdroj
    )


def test_cleanup_potvrzenka_je_ctena_a_ma_tydenni_prah(tmp_path):
    """🧹 ⭐ Čerstvá potvrzenka ⇒ ✅, stará ⇒ ❔ — a hranice sedí na TÝDEN.

    ⛔ ZÁMĚRNĚ jde přes `snapshot`, ⛔ ne přes `read_cleanup_status` napřímo:
    do 17. 9. 2026 byl celý problém v tom, že soubor existoval a ⛔ **nikdo
    ho nevolal**. Test, který by volal čtečku ručně, by tu díru ⛔ neodhalil.
    """
    # ⚠️ `TEHDY` je 10. 9. 2026 12:13 v Praze ⇒ poslední neděle byla 6. 9.
    # (~102 h zpátky). ⛔ Datum v BUDOUCNOSTI by `read_status` odmítl — a
    # tenhle test to při psaní udělal, takže: ⭐ potvrzenka se datuje DOZADU.
    cerstva = _stav(tmp_path, "cleanup", {"finished_at": "2026-09-06T04:00:00Z"})
    assert "cleanup" in cerstva, "úklid musí být ve snapshotu — jinak ho nikdo nečte"
    assert cerstva["cleanup"]["state"] == STATE_OK

    # ⛔ A po DEVÍTI dnech (216 h > 180 h) je to ⛔ `error` — hlídač se OZVE.
    # ⭐⭐ ⛔ Ne ❔: kdyby se to přeznačilo na „nevíme", komponenta by vypadla
    # ze všech poplachů (`_apply_backup_files` propouští `ok`/`error`) a
    # vznikla by ⛔ další pojistka, která mlčí. ⭐ Mění se PRAVDIVOST TEXTU,
    # ⛔ ne naléhavost — přesně jako u hlavní zálohy a zálohy serveru 10. 9.
    zestarla = _stav(
        tmp_path,
        "cleanup",
        {"finished_at": "2026-09-01T04:00:00Z"},
    )["cleanup"]
    assert zestarla["state"] == STATE_ERROR
    assert zestarla["reason"] == "stale"

    # ⭐ 6 dní po běhu (144 h) je pořád ✅ — týdenní kadence.
    # 🪤 S prahem ze záloh (52 h) by tohle bylo ❔ a karta by lhala.
    sesty_den = _stav(
        tmp_path,
        "cleanup",
        {"finished_at": "2026-09-07T04:00:00Z"},
        now=datetime(2026, 9, 13, 4, 0, tzinfo=timezone.utc),
    )["cleanup"]
    assert sesty_den["state"] == STATE_OK, "6 dní po týdenním úklidu ⛔ není porucha"


def test_cleanup_chybejici_potvrzenka_neni_dukaz_poruchy(tmp_path):
    """⛔⛔ Chybějící potvrzenka ⛔ NESMÍ vyrobit větu „úklid NEPROBĚHL".

    `scripts/cleanup.sh:70-83` je **fail-open**: když soubor nejde zapsat,
    skript si to poznamená do logu a uklidí dál. ⇒ Nepřítomnost potvrzenky
    pokrývá i stav „uklidilo se a jen o tom nevíme".
    ⭐ Táž úvaha, kterou 10. 9. dostaly zálohy — a ⛔ tehdy chyběla.
    """
    chybi = _stav(tmp_path, "cleanup", None)["cleanup"]
    assert chybi["state"] == STATE_UNKNOWN

    texty = [
        cleanup_definition(chybi).message,
        cleanup_definition(chybi).reminder,
        ALERTS["cleanup"].message,
        ALERTS["cleanup"].reminder,
    ]
    for text in texty:
        assert "NEVÍME" in text or "nemáme důkaz" in text
        assert "NEPROBĚHL" not in text.replace("NEPROBĚHLA", "")
        assert "SELHAL" not in text


def test_cleanup_zestarla_potvrzenka_PROJDE_AZ_DO_POPLACHU(tmp_path):
    """⭐⭐ ⛔ Ne jen definice — ⭐ celý `run_cycle`, jak to půjde do telefonu.

    🪤 Tohle je ⛔ jediný test, který by odhalil původní poruchu: `cleanup.sh`
    potvrzenku **psal od 26. 8.** a ⛔ nikdo ji nečetl. Test volající čtečku
    napřímo by byl celou tu dobu zelený.

    ⭐ A druhá věc, kterou hlídá: `cleanup` ⛔ NENÍ ve `WAKE_ON_STALE_UNKNOWN`
    — ⛔ a přesto budí, protože zestárlá potvrzenka je ⛔ `error`.
    ⇒ Kdyby ji někdo „pro jistotu" přeznačil na ❔, tenhle test zčervená
    a ⛔ nevznikne další pojistka, která mlčí.
    """
    poslane: list[dict] = []

    async def sender(_url, payload):
        poslane.append(payload)

    cesty = {
        klic: tmp_path / f"{klic}.json"
        for klic in ("backup", "nas", "server", "cert", "cleanup")
    }
    # ⭐ Ostatní čtyři potvrzenky ⛔ neexistují ⇒ ❔ ⇒ ⛔ nebudí.
    # ⇒ Cokoli, co v `poslane` skončí, přišlo JEN od úklidu.
    cesty["cleanup"].write_text(
        json.dumps({"finished_at": "2026-09-01T04:00:00Z"}), encoding="utf-8"
    )

    watcher = _watcher(
        sender,
        lambda: snapshot(
            backup_path=cesty["backup"],
            nas_copy_path=cesty["nas"],
            server_backup_path=cesty["server"],
            cert_path=cesty["cert"],
            cleanup_path=cesty["cleanup"],
            now=TEHDY,
        ),
    )
    asyncio.run(watcher.run_cycle())

    assert [p["component"] for p in poslane] == ["cleanup"]
    zprava = poslane[0]["message"]
    assert "NEVÍME" in zprava
    for slovo in ZAKAZANA_SLOVA_U_ZESTARLE:
        assert slovo not in zprava, (slovo, zprava)
    # ⛔ Notifikace jde do TELEFONU — dlouhá zpráva se ořízne.
    assert len(zprava) <= 180

    assert "cleanup" not in WAKE_ON_STALE_UNKNOWN
    assert WAKE_ON_STALE_UNKNOWN == frozenset({"backup_nas"})


@pytest.mark.parametrize(
    "definice",
    [
        backup_definition({"state": STATE_ERROR, "reason": "stale", "age_hours": 57.0}),
        backup_definition({"state": STATE_ERROR, "reason": "empty_artifact"}),
        server_backup_definition({"state": STATE_ERROR, "reason": "stale"}),
        server_backup_definition({"state": STATE_ERROR, "reason": "not_encrypted"}),
        server_backup_definition({"state": STATE_ERROR, "reason": "empty_artifact"}),
        cert_definition({"state": STATE_ERROR, "reason": "wrong_issuer"}),
        cert_definition({"state": STATE_ERROR, "reason": "expiring_soon_stale"}),
    ],
)
def test_pripominka_jde_naformatovat(definice):
    """⚠️ `_payload` volá `reminder.format(hours=…)`. ⛔ Chybějící `{hours}`
    by neshodilo test textu, ale ⭐ **připomínku v provozu** — a to je ta
    zpráva, která přijde ve chvíli, kdy problém trvá."""
    assert "{hours}" in definice.reminder
    assert "3 h" in definice.reminder.format(hours="3")


def test_ctyri_zpravy_zustaly_rozlisitelne():
    """⛔ Ve čtyři ráno se to nesmí plést. ⭐ Čtyři různé věci, čtyři věty."""
    zpravy = [
        ALERTS["backup"].message,
        ALERTS["backup_nas"].message,
        ALERTS["server_backup"].message,
        ALERTS["cert"].message,
    ]
    assert len(set(zpravy)) == 4
    assert "denní ZÁLOHA" in zpravy[0]  # ten den nejsou data nikde
    assert "kopie záloh na NAS" in zpravy[1]  # zůstala jedna kopie
    assert "ZÁLOHA CELÉHO SERVERU" in zpravy[2]  # z čeho se stroj postaví
    assert "TLS CERTIFIKÁT" in zpravy[3]  # hodinky přestanou mluvit


# ═══════════════════════════════════════════════════════════════════════════
# 5 · ⭐ KARTA NA `/system` — ⛔ „ověřená na cíli" jen tam, kde se ověřuje
# ═══════════════════════════════════════════════════════════════════════════


def test_hlavni_zaloha_NETVRDI_ze_byla_overena_na_cili(tmp_path):
    """🔴 NÁLEZ 2026-09-10: karta hlavní zálohy hlásila *„kopie prokazatelně
    doběhla a byla ověřená **na cíli**"*.

    ⛔ Dvakrát vedle: ⛔ hlavní záloha ⛔ NENÍ kopie a ⛔ žádný cíl nemá —
    `backup.sh:144-150` zapíše `finished_at` a tři velikosti ze `stat -c%s`.
    ⇒ ⭐ Dohled o ní ví, že skript doběhl až na konec a soubory nejsou nulové.
    ⛔ Nic o tom, že jde archiv otevřít.

    ⚠️ Je to TÁŽ past, kterou 8. 9. odhalil certifikát („kontrola certifikátu"
    se hlásila jako „kopie"): ⭐ výchozí hodnota, která je pro většinu
    volajících správná, je ⛔ past, ⛔ ne pohodlí.
    """
    stav = _stav(
        tmp_path,
        "backup",
        {
            **ZALOHA,
            "finished_at": (TEHDY - timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )["backup"]
    assert stav["state"] == STATE_OK
    popisek = str(stav["reason_label"])
    assert "ověřená na cíli" not in popisek
    assert "kopie" not in popisek  # ⛔ mluví o „záloze", ⛔ ne o kopii
    assert "záloha podle ní doběhla" in popisek


def test_kopie_a_zaloha_serveru_tvrdit_overeni_SMEJI(tmp_path):
    """⭐ Tam, kde se cíl doopravdy ověřuje, ⛔ se to zeslabovat nemá.

    `backup-to-nas.sh` pouští na NASu `gzip -t`; `backup-server.sh` archiv
    po zašifrování **rozšifruje a rozbalí** (`verify_archive`). ⇒ Silné tvrzení
    je tam podložené — ⛔ na rozdíl od hlavní zálohy.
    """
    cerstvy = (TEHDY - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    kopie = _stav(
        tmp_path,
        "nas",
        {
            "finished_at": cerstvy,
            "db_bytes": 1,
            "uploads_bytes": 1,
            "dest": "/mnt/nas/zaloha/glucobite",
        },
    )["backup_nas"]
    assert kopie["state"] == STATE_OK
    assert "gzip -t" in str(kopie["reason_label"])

    server = _stav(tmp_path, "server", {**SERVER, "finished_at": cerstvy})[
        "server_backup"
    ]
    assert server["state"] == STATE_OK
    assert "ROZŠIFROVÁNÍM" in str(server["reason_label"])


def test_karta_posle_do_logu_TOHO_skriptu(tmp_path):
    """⭐ 10. 9. hledal majitel poruchu, která byla vyvrácená na prvním řádku
    logu. ⇒ Cesta patří do popisku — ⛔ a musí to být log **toho** skriptu,
    ⛔ ne obecné „mrkni na server"."""
    zaloha = _stav(tmp_path, "backup", ZALOHA)["backup"]
    server = _stav(tmp_path, "server", SERVER)["server_backup"]
    assert BACKUP_LOG_PATH in str(zaloha["reason_label"])
    assert SERVER_BACKUP_LOG_PATH in str(server["reason_label"])
    # ⛔ Ať se logy nezamění — jsou to dva různé skripty.
    assert SERVER_BACKUP_LOG_PATH not in str(zaloha["reason_label"])


def test_stari_potvrzenky_nespocita_hodiny_z_boolu():
    """🪤 `bool` je v Pythonu podtyp `int` ⇒ bez explicitní kontroly by
    z `True` vznikla věta „potvrzenka je stará 1 h" — ⛔ vymyšlené číslo."""
    assert stari_potvrzenky({"age_hours": 55.9}) == " — potvrzenka je stará 56 h"
    assert stari_potvrzenky({"age_hours": True}) == " — chybí čerstvá potvrzenka"
    assert stari_potvrzenky({}) == " — chybí čerstvá potvrzenka"


def test_chybejici_potvrzenka_dal_NEBUDI(tmp_path):
    """⛔ Doktrína zůstává: soubor, který ⛔ není / nejde přečíst, znamená
    poruchu POZOROVATELE (mount, práva) ⇒ obrazovka ano, telefon ne.
    ⚠️ ⭐ Výjimka je jen ⏳ `stale` u kopie na NAS (`WAKE_ON_STALE_UNKNOWN`)."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    snap = _stav(tmp_path, "backup", None)  # ⛔ nezaložil se žádný soubor
    asyncio.run(_watcher(sender, lambda: snap).run_cycle())
    assert sent == []


def test_read_status_bez_logu_nevypise_uriznutou_vetu(tmp_path):
    """⚠️ Volající bez `log_path` (⛔ nikdo takový dnes není, ⭐ ale zítra může
    být) ⛔ nesmí dostat větu končící „podívej se do ." """
    cesta = tmp_path / "x.json"
    cesta.write_text(json.dumps(ZALOHA), encoding="utf-8")
    stav = read_status(cesta, stale_after_hours=1.0, now=TEHDY, subject="záloha")
    assert stav["reason"] == "stale"
    assert "{log}" not in str(stav["reason_label"])
    assert "logu toho skriptu na serveru" in str(stav["reason_label"])


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
