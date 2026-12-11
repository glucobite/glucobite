"""🔴 POPLACH O KOPII NA NAS ⛔ NESMÍ TVRDIT VÍC, NEŽ DOHLED VÍ (2026-09-10).

⛔⛔ CO SE STALO
---------------
10. 9. 2026 ve **12:13** a **14:33** dorazila majiteli do telefonu hláška:

    „GlucoBite dohled: KOPIE ZÁLOH NA NAS NEPROBĚHLA — mrkni na dohled"

🔴 **Byla to nepravda.** `/var/log/glucobite-nas-copy.log` na serveru dokládá
kopii **každou noc** — 7., 8., 9. i 10. 9. ve 4:20, všechny tři soubory
„zkopírován a ověřen", NFS mount v pořádku.

⭐ SKUTEČNÁ PŘÍČINA: od 9. 9. nemohl `scripts/backup-to-nas.sh` přepsat
potvrzenku `data/nas_copy_status.json` (rekurzivní `chown` v deployi jí přepsal
vlastníka; skript běží jako provozní uživatel). Skript je při zápisu potvrzenky
**fail-open**, takže kopíroval dál a jen zalogoval „status přeskočen".
⇒ Dohled měl poslední důkaz z **8. 9. 04:20**, překročil práh 52 h a vyhlásil
poplach.

⭐⭐ POINTA — TŘI STAVY, ⛔ NE DVA
---------------------------------
Dohled ⛔ **nevěděl**, že kopie neproběhla. Věděl jen, že ⭐ **nemá čerstvý
důkaz**. To jsou dvě různé věci:

    ✅ víme, že je OK   ·   ⛔ víme, že je problém   ·   ❔ NEVÍME

🪤 A všimni si **asymetrie skriptu**, ze které to celé plyne:
  * při **kopírování** je fail-CLOSED (radši nezkopíruje, než by zkopíroval
    na lokální disk),
  * při **zápisu potvrzenky** je fail-OPEN (radši nezapíše, než by zahodil
    hotovou práci).
⇒ ⛔ „Potvrzenka chybí / je stará" ⛔ **NENÍ** důkaz, že kopie selhala. Je to
  důkaz, že ❔ **nevíme**.

⛔ CO TENHLE TEST **NEHLÍDÁ**
-----------------------------
⛔ Že poplachů bude míň. ⭐ Cílem ⛔ **není** méně poplachů — cílem je poplach,
který **říká pravdu**. Práh (`policy.NAS_COPY_STALE_AFTER_HOURS = 52`) se
⛔ neposunul a poplach ⛔ nezmlkl; hlídají to testy níž
(`test_stara_potvrzenka_POŘÁD_budi…`).

📌 Proč na tom tak záleží: **varování nad stavem, který je ve skutečnosti
v pořádku, ⛔ není neškodné — je to TRÉNINK IGNOROVAT VAROVÁNÍ.** Majitel
dostal 2× „zálohy neběží" nad zálohami, které běžely. Potřetí to odklikne bez
čtení — a to bude ta noc, kdy neběžely doopravdy.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from app.alerting import (
    ALERTS,
    PROVEN_FAILURE_REASONS,
    WAKE_ON_STALE_UNKNOWN,
    HAAlertWatcher,
    nas_copy_definition,
)
from app.backup_status import (
    STATE_ERROR,
    STATE_OK,
    STATE_UNKNOWN,
    choose_nas_copy,
    read_status,
    snapshot,
)
from app.policy import (
    CRITICAL_STATES,
    NAS_COPY_LOG_PATH,
    NAS_COPY_STALE_AFTER_HOURS,
    WARNING_STATES,
)

from tests.test_alerting import WatchClient


# ── ⭐ DOSLOVNÁ REKONSTRUKCE 10. 9. 2026 ────────────────────────────────────
#: Poslední potvrzenka, kterou skript stihl zapsat, než mu deploy přepsal
#: vlastníka souboru. ⛔ Ne vymyšlený tvar — pole odpovídají tomu, co
#: `backup-to-nas.sh` doopravdy píše.
POTVRZENKA_8_ZARI = {
    "finished_at": "2026-09-08T02:20:11Z",  # 4:20 pražského času
    "mount": "/mnt/nas/zaloha",
    "fstype": "nfs",
    "dest": "/mnt/nas/zaloha/glucobite",
    "source_age_hours": 1,
    "db_bytes": 10345859,
    "uploads_bytes": 667229,
    "model_registry_bytes": 930390,
    "copied": 0,
    "skipped": 3,
}

#: ⏰ Okamžik první falešné notifikace. Stáří potvrzenky = ~56 h > práh 52 h.
TEHDY = datetime(2026, 9, 10, 10, 13, tzinfo=timezone.utc)  # 12:13 v Praze


def _stav(tmp_path: Path, payload: object, *, now: datetime = TEHDY) -> dict:
    """Potvrzenka → tentýž slovník, jaký vidí karta `/system` i hlídač."""
    cesta = tmp_path / "nas_copy_status.json"
    cesta.write_text(
        payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8"
    )
    return choose_nas_copy(
        read_status(cesta, stale_after_hours=NAS_COPY_STALE_AFTER_HOURS, now=now)
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1 · 🔴 REGRESNÍ TEST NA DNEŠEK — kvůli němu to celé vzniklo
# ═══════════════════════════════════════════════════════════════════════════


def test_REGRESE_10_zari_veta_o_neprobehnuti_uz_nikdy(tmp_path):
    """🔴 Potvrzenka z 8. 9. 04:20, „teď" je 10. 9. 12:13.

    ⛔ V žádné podobě — poplach, připomínka, zotavení ani karta — se ⛔ NESMÍ
    objevit tvrzení, že kopie NEPROBĚHLA. Kopie té noci **proběhla**.
    """
    stav = _stav(tmp_path, POTVRZENKA_8_ZARI)
    assert stav["reason"] == "stale"
    assert stav["age_hours"] == pytest.approx(55.9, abs=0.2)

    definice = nas_copy_definition(stav)
    zpravy = [
        definice.message,
        definice.reminder,
        ALERTS["backup_nas"].message,
        ALERTS["backup_nas"].reminder,
        ALERTS["backup_nas"].recovery or "",
    ]
    for text in zpravy:
        # ⛔ Ani křikem, ani potichu, ani v žádném pádu.
        assert "NEPROBĚHLA" not in text, text
        assert "neproběhl" not in text.lower(), text
        assert "přestala chodit" not in text, text

    # ⭐ Popisek na kartě to slovo obsahovat SMÍ — ⛔ ale jen v ZÁPORU
    # („to NEZNAMENÁ, že kopie neproběhla"), což je přesně ta věta, kvůli které
    # tenhle úkol vznikl. ⇒ hlídá se, že tam ten zápor doopravdy je.
    popisek = str(stav["reason_label"])
    assert "NEZNAMENÁ, že kopie neproběhla" in popisek
    assert "přestala chodit" not in popisek


def test_REGRESE_10_zari_zprava_do_telefonu_rika_NEVIME_a_kam_se_podivat(tmp_path):
    """⭐ Co dohled ví, to říct musí — a k tomu, KDE se hledá pravda.

    ⚠️ Majitel toho dne strávil čas hledáním poruchy, která byla vyvrácená na
    **prvním řádku logu**. ⇒ Cesta k logu patří do zprávy, ⛔ ne jen do runbooku.
    """
    definice = nas_copy_definition(_stav(tmp_path, POTVRZENKA_8_ZARI))
    assert "NEVÍME, jestli kopie záloh na NAS proběhla" in definice.message
    assert "potvrzenka je stará 56 h" in definice.message
    # ⭐ „Možná běží dál" je ta věta, která majiteli ušetří hodinu hledání.
    assert "Možná běží dál" in definice.message
    assert NAS_COPY_LOG_PATH in definice.message
    assert NAS_COPY_LOG_PATH in definice.reminder
    # ⛔ Notifikace jde do TELEFONU — dlouhá zpráva se ořízne a uřízlo by se
    # právě to, podle čeho se dá jednat. Detail patří na `/system`.
    assert len(definice.message) <= 180


def test_REGRESE_10_zari_cely_cyklus_hlidace_posle_pravdivou_zpravu(tmp_path):
    """⭐ Ne jen definice — ⭐ celý `run_cycle` end-to-end, jak to šlo do HA."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    cesty = {
        jmeno: tmp_path / f"{jmeno}.json"
        for jmeno in ("backup", "nas", "server", "cert")
    }
    cesty["nas"].write_text(json.dumps(POTVRZENKA_8_ZARI), encoding="utf-8")
    # ⭐ Hlavní záloha běží — poplach tedy může přijít JEN od kopie na NAS.
    cesty["backup"].write_text(
        json.dumps(
            {
                **POTVRZENKA_8_ZARI,
                "finished_at": (TEHDY - timedelta(hours=9)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
            }
        ),
        encoding="utf-8",
    )

    watcher = HAAlertWatcher(
        client=WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=sender,
        now=lambda: TEHDY,
        backup_reader=lambda: snapshot(
            backup_path=cesty["backup"],
            nas_copy_path=cesty["nas"],
            server_backup_path=cesty["server"],
            cert_path=cesty["cert"],
            # 🧹 `cleanup_path` je POVINNÝ (2026-09-17) — viz docstring `snapshot`.
            cleanup_path=tmp_path / "chybi_cleanup.json",
            now=TEHDY,
        ),
    )
    asyncio.run(watcher.run_cycle())

    assert [p["component"] for p in sent] == ["backup_nas"]
    assert sent[0]["severity"] == "critical"
    assert "NEVÍME, jestli kopie záloh na NAS proběhla" in sent[0]["message"]
    assert "NEPROBĚHLA" not in sent[0]["message"]
    assert NAS_COPY_LOG_PATH in sent[0]["message"]
    assert sent[0]["url"] == "https://192.0.2.10:9443/system"


# ═══════════════════════════════════════════════════════════════════════════
# 2 · ⭐ KOLIK RŮZNÝCH SITUACÍ KONČILO TOUŽ VĚTOU
#
# ⭐ Do 10. 9. 2026 **čtyři** — a dohled je od sebe ⛔ neumí odlišit, protože
# skript při selhání status ⛔ vůbec nepíše. ⇒ Ze všech čtyř umí poctivě říct
# jen „nemám čerstvý důkaz".
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "situace",
    [
        "potvrzenku nejde přepsat (dnešek) — kopie BĚŽÍ",
        "cron 4:20 neběžel",
        "kopie opravdu selhala (mount pryč / plný NAS)",
        "skript umřel mezi hotovou kopií a zápisem statusu",
    ],
)
def test_ctyri_ruzne_situace_vypadaji_stejne_takze_se_tvrdi_jen_NEVIME(
    tmp_path, situace
):
    """🪤 Všechny čtyři dorazí k dohledu ⛔ K NEROZEZNÁNÍ — jako stará
    potvrzenka. ⇒ ⛔ Zpráva ⛔ nesmí hádat, která z nich to je."""
    definice = nas_copy_definition(_stav(tmp_path, POTVRZENKA_8_ZARI))
    assert "NEVÍME" in definice.message, situace
    assert "SELHALA" not in definice.message, situace


def test_stale_NENI_v_prokazanych_poruchach():
    """⛔ Kdyby `stale` mezi prokázané poruchy někdy přibyl, vrátila by se
    přesně ta lež z 10. 9. ⇒ zamčeno."""
    assert "stale" not in PROVEN_FAILURE_REASONS
    assert PROVEN_FAILURE_REASONS == {"empty_artifact", "not_encrypted"}


# ═══════════════════════════════════════════════════════════════════════════
# 3 · ⛔ KDYŽ TO SKRIPT OPRAVDU OHLÁSÍ, TVRDIT SE SMÍ
# ═══════════════════════════════════════════════════════════════════════════


def test_prazdna_kopie_je_PROKAZANA_porucha_a_text_smi_rict_SELHALA(tmp_path):
    """⭐ Tady potvrzenka **sama tvrdí**, že je něco špatně (nulová velikost).

    ⛔ Prázdná záloha je horší než žádná — vypadá jako splněná povinnost.
    ⇒ Tohle je ⛔ `error`, ⛔ ne ❔, a zpráva smí říct „SELHALA".
    """
    stav = _stav(
        tmp_path,
        {
            **POTVRZENKA_8_ZARI,
            "finished_at": (TEHDY - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "db_bytes": 0,
        },
    )
    assert stav["state"] == STATE_ERROR
    assert stav["reason"] == "empty_artifact"

    definice = nas_copy_definition(stav)
    assert "kopie záloh na NAS SELHALA" in definice.message
    assert "PRÁZDNÁ" in definice.message
    assert "NEVÍME" not in definice.message
    assert NAS_COPY_LOG_PATH in definice.message
    assert "{hours}" in definice.reminder


def test_bez_reason_se_tvrdi_to_SLABSI(tmp_path):
    """⭐ Fail-safe směrem k slabšímu tvrzení: neznámý důvod ⇒ „NEVÍME".

    ⛔ Opačné pořadí („když nevím proč, řeknu SELHALA") je přesně ta chyba,
    kterou tenhle soubor odstraňuje.
    """
    definice = nas_copy_definition({"state": STATE_ERROR})
    assert "NEVÍME" in definice.message
    assert "SELHALA" not in definice.message
    assert "chybí čerstvá potvrzenka" in definice.message


# ═══════════════════════════════════════════════════════════════════════════
# 4 · ⛔ POPLACH SE ⛔ NESMĚL ZTIŠIT — jen přeformulovat
# ═══════════════════════════════════════════════════════════════════════════


def _watcher(sender, reader, *, now=TEHDY):
    return HAAlertWatcher(
        client=WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: now,
        backup_reader=reader,
    )


def _snapshot_nas(state: str, reason: str) -> dict:
    return {"backup_nas": {"state": state, "reason": reason, "age_hours": 56.0}}


def test_stara_potvrzenka_PORAD_budi_i_kdyz_je_stav_NEVIME():
    """🔴 ⛔ TOHLE JE POJISTKA PROTI „OPRAVĚ", KTERÁ BY POPLACH UMLČELA.

    ⭐ `stale` je teď ❔ `unknown` — a ostatní ❔ ZÁMĚRNĚ nebudí. Kdyby se
    tenhle jeden případ svezl s nimi, přestal by se ozývat i skutečný výpadek
    kopírování. ⇒ ⭐ „Důkaz jsme MĚLI a přestali ho dostávat" je ZMĚNA a musí
    jít ven.
    """
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    asyncio.run(
        _watcher(sender, lambda: _snapshot_nas(STATE_UNKNOWN, "stale")).run_cycle()
    )
    assert [p["component"] for p in sent] == ["backup_nas"]
    assert sent[0]["severity"] == "critical"


@pytest.mark.parametrize(
    "reason", ["not_mounted", "unreadable", "unparseable", "clock_skew"]
)
def test_ostatni_NEVIME_dal_NEBUDI(reason):
    """⛔ Doktrína zůstává: chybějící / nečitelná potvrzenka znamená poruchu
    POZOROVATELE (mount, práva), ⛔ ne zálohy. ⇒ obrazovka ano, telefon ne."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = _watcher(sender, lambda: _snapshot_nas(STATE_UNKNOWN, reason))
    asyncio.run(watcher.run_cycle())
    assert sent == []
    assert "backup_nas" not in watcher._critical


def test_prah_52h_se_neposunul():
    """⛔ „Míň poplachů" ⛔ NENÍ cíl. Práh je pořád tentýž."""
    assert NAS_COPY_STALE_AFTER_HOURS == 52.0


def test_budi_jen_kopie_na_NAS_ne_certifikat():
    """⛔ `cert` má zestárlou potvrzenku ZÁMĚRNĚ tichou: tam „přestali jsme se
    dívat" opravdu neznamená poruchu a expiraci hlídá dopočet `days_left`."""
    assert WAKE_ON_STALE_UNKNOWN == {"backup_nas"}


def test_zotaveni_porad_funguje_a_smi_tvrdit_ze_kopie_bezi(tmp_path):
    """⭐ Čerstvá potvrzenka = ⭐ důkaz (píše se až po `gzip -t` na cíli).
    ⇒ Tady se tvrdit SMÍ — a text ⛔ nesmí zůstat u „NEVÍME"."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    stav = {"nas": _snapshot_nas(STATE_UNKNOWN, "stale")}
    watcher = _watcher(sender, lambda: stav["nas"])
    asyncio.run(watcher.run_cycle())
    assert sent[0]["severity"] == "critical"

    stav["nas"] = {"backup_nas": {"state": STATE_OK, "reason": "fresh"}}
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 2
    assert sent[1]["severity"] == "recovery"
    assert "zase probíhá" in sent[1]["message"]
    assert "NEVÍME" not in sent[1]["message"]
    assert "NEPROBĚHLA" not in sent[1]["message"]


def test_pripominka_po_trech_hodinach_taky_rika_NEVIME(tmp_path):
    """⭐ Připomínka je zpráva jako každá jiná — ⛔ i ona musí říkat pravdu.
    ⚠️ `{hours}` se v ní musí dát dosadit, jinak `_payload` spadne."""
    sent: list[dict] = []

    async def sender(_url, payload):
        sent.append(payload)

    cas = {"ted": TEHDY}
    watcher = HAAlertWatcher(
        client=WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: cas["ted"],
        backup_reader=lambda: _snapshot_nas(STATE_UNKNOWN, "stale"),
    )
    asyncio.run(watcher.run_cycle())
    cas["ted"] = TEHDY + timedelta(hours=4)
    asyncio.run(watcher.run_cycle())

    assert [p["severity"] for p in sent] == ["critical", "reminder"]
    assert "o kopii záloh na NAS pořád NEVÍME (déle než 3 h)" in sent[1]["message"]
    assert "NEPROBĚHLA" not in sent[1]["message"]


# ═══════════════════════════════════════════════════════════════════════════
# 5 · ⭐ ❔ NA OBRAZOVCE — ⛔ a POZOR na barvení celé platformy
# ═══════════════════════════════════════════════════════════════════════════


def test_stara_potvrzenka_ma_stav_NEVIME_ale_mechanismus_zustava(tmp_path):
    stav = _stav(tmp_path, POTVRZENKA_8_ZARI)
    assert stav["state"] == STATE_UNKNOWN
    # ⛔ `mechanism = None` by v šabloně schovalo celý blok s velikostmi,
    # cílem a počty — tedy právě to, co člověk při poruše potřebuje.
    assert stav["mechanism"] == "push"
    assert stav["db_bytes"] == POTVRZENKA_8_ZARI["db_bytes"]
    assert stav["finished_at"] == POTVRZENKA_8_ZARI["finished_at"]
    # ⭐ Karta pošle do logu, ⛔ ne na hádání.
    assert NAS_COPY_LOG_PATH in str(stav["reason_label"])
    assert "NEMÁME ČERSTVÝ DŮKAZ" in str(stav["reason_label"])


def test_NEVIME_barvi_platformu_zlute_a_ne_cervene():
    """🪤 ZNÁMÁ PAST: `dashboard.js` čte stav platformy z tříd `status-badge`.

    ⭐ `unknown` je ve `WARNING_STATES` ⇒ platforma ⛔ nezůstane zelená (to by
    bylo změkčení), ⭐ ale ani nezčervená nad kopiemi, které běží.
    ⛔ Žádný nový odznak se nepřidává — karta má pořád jeden.
    """
    assert STATE_UNKNOWN in WARNING_STATES
    assert STATE_UNKNOWN not in CRITICAL_STATES
    assert STATE_ERROR in CRITICAL_STATES


def test_cerstva_potvrzenka_je_dal_OK(tmp_path):
    """⛔ Pojistka proti přestřelení: ⭐ zdravý stav se ⛔ nesměl pohnout."""
    stav = _stav(
        tmp_path,
        {
            **POTVRZENKA_8_ZARI,
            "finished_at": (TEHDY - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )
    assert stav["state"] == STATE_OK
    assert stav["reason"] == "fresh"
    assert stav["mechanism"] == "push"


def test_karta_na_system_ukaze_grep_do_logu():
    """⭐ Obrazovka má říct ⛔ nejen „nevíme", ale ⭐ **co s tím** — konkrétní
    příkaz, ⛔ ne obecné „mrkni na server"."""
    html = (
        Path(__file__).parents[1] / "app" / "templates" / "system.html"
    ).read_text(encoding="utf-8")
    assert "nas.reason == 'stale'" in html
    assert "status přeskočen" in html
    assert NAS_COPY_LOG_PATH in html
    # ⛔ Rada s mountem se u zestárlé potvrzenky ⛔ nesmí vykreslit.
    assert "nas.state == 'unknown' and nas.reason != 'stale'" in html


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
