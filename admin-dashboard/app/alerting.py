"""Izolovaný read-only watcher a jednosměrný Home Assistant webhook."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from typing import Awaitable, Callable, Container
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from app.api_client import ApiError, BackendCredentials, DashboardApiClient
from app.versions import (
    APP_COMPATIBILITY,
    VERDICT_KNOWN_ISSUE,
    app_update_url_set_from_system,
    app_update_verdict,
    latest_app_version_from_system,
    semver_core,
)
from app.policy import (
    APK_OUTDATED_PREFIX,
    BACKUP_FAIL_PHONE_AFTER_CONSECUTIVE,
    BACKUP_FAIL_PHONE_AFTER_HOURS,
    BACKUP_LOG_PATH,
    CGM_INGEST_SOURCES,
    CLEANUP_LOG_PATH,
    CONSENT_COLLECTION_COMPONENT,
    CRITICAL_STATES,
    ERROR_BASELINE_CYCLES,
    ERROR_KEY_COOLDOWN_HOURS,
    ERROR_NAMES_IN_MESSAGE,
    ERROR_NEW_MIN_EVENTS,
    ERROR_NOTICE_COOLDOWN_MINUTES,
    ERROR_SPIKE_FACTOR,
    ERROR_SPIKE_MIN_DELTA,
    INGEST_EXPECTED_WITHIN_SECONDS,
    INGEST_NOT_CONFIGURED,
    INGEST_SOURCES_IN_MESSAGE,
    NAS_COPY_LOG_PATH,
    PAIRED_WINDOW_CRITICAL_MAX,
    PATIENT_ALERT_PREFIX,
    PATIENT_PAGING_STATES,
    PATIENT_REASONS_IN_MESSAGE,
    SHADOW_MIN_ELIGIBLE,
    SHADOW_PAIRED_RATIO_CLEAR,
    SERVER_BACKUP_LOG_PATH,
    SHADOW_PAIRED_RATIO_MIN,
    SHADOW_STALL_CYCLES,
    WATCHER_AUTH_COMPONENT,
    WATCHER_AUTH_CYCLES,
    bez_pripominky,
    classify_ingest,
    garmin_metric_summary,
    ingest_source_list,
    is_unhealthy,
    patient_reason_text,
)


LOGGER = logging.getLogger("glucobite.admin_dashboard.alerting")
PRAGUE = ZoneInfo("Europe/Prague")
AUTH_ERRORS = {"unauthenticated", "admin_required"}
UNAVAILABLE_ERRORS = {
    "source_unavailable", "timeout", "upstream_error", "schema_mismatch", "secret_unavailable"
}
#: 👁️ VM-56-1 (19. 11. 2026): kódy „backend neodpověděl“ (spojení odmítnuto /
#: 503, vypršel čas) ⇒ `/ready` ``backend_auth: unreachable``. ⛔ Jen pro
#: informační pole `backend_auth`, poplachy na tom nezávisí.
UNREACHABLE_ERRORS = {"source_unavailable", "timeout"}
#: ⭐ VM 16. 11. 2026: komponenta jednorázové zprávy po spuštění hlídače
#: (`HAAlertWatcher._startup_payload`). ⛔ Není ve stavovém stroji.
STARTUP_COMPONENT = "watcher_started"
STARTUP_NAMES_IN_MESSAGE = 5


@dataclass(frozen=True)
class AlertDefinition:
    message: str
    reminder: str
    path: str
    #: Explicitní text zotavení. Když chybí, odvodí se z ``message`` textovými
    #: náhradami (historický mechanismus níž). U dynamických per-pacientských
    #: alertů se náhrady nedají použít (text obsahuje jména nálezů), takže se
    #: zotavení píše natvrdo — jinak by přišlo „pacient P-x je zase zdravý",
    #: což o pacientovi netvrdíme a tvrdit nesmíme.
    recovery: str | None = None


ALERTS = {
    "backend": AlertDefinition("GlucoBite dohled: backend není zdravý — podívejte se do dohledu", "GlucoBite dohled: backend pořád není zdravý (déle než {hours} h) — podívejte se do dohledu", "/system"),
    "database": AlertDefinition("GlucoBite dohled: databáze není zdravá — podívejte se do dohledu", "GlucoBite dohled: databáze pořád není zdravá (déle než {hours} h) — podívejte se do dohledu", "/system"),
    "migrations": AlertDefinition("GlucoBite dohled: migrace nejsou zdravé — podívejte se do dohledu", "GlucoBite dohled: migrace pořád nejsou zdravé (déle než {hours} h) — podívejte se do dohledu", "/system"),
    "scheduler": AlertDefinition("GlucoBite dohled: plánované úlohy neběží — podívejte se do dohledu", "GlucoBite dohled: plánované úlohy pořád neběží (déle než {hours} h) — podívejte se do dohledu", "/system"),
    # 🔐 SECOPS18 (2026-09-25): hlídač se nepřihlásí / nemá práva (401/403
    # ≥ `WATCHER_AUTH_CYCLES` cyklů po sobě). ⛔ Dohled pak NEVIDÍ pacienty ani
    # server — a deadman ping se ⛔ neposílá (viz `_cteni_prokazane`).
    WATCHER_AUTH_COMPONENT: AlertDefinition(
        "GlucoBite dohled: hlídač se nemůže přihlásit k backendu (401/403) — "
        "⛔ NEVIDÍ stav pacientů ani serveru. Zkontrolujte servisní klíč a účet hlídače",
        "GlucoBite dohled: hlídač se pořád nemůže přihlásit k backendu (déle než "
        "{hours} h) — ⛔ dohled je slepý",
        "/system",
        recovery="GlucoBite dohled: hlídač se zase přihlásí k backendu a vidí data",
    ),
    # 2026-08-04: úložiště /app/data. Bind-mount přebije chown z Dockerfile →
    # adresář je root:root a kontejner do něj nezapíše. Projev: nahrané lékařské
    # dokumenty tiše mizí a cache reportu se neuloží. Backend to teď hlásí
    # skutečným zápisovým testem (utils/storage_health.py).
    "storage": AlertDefinition("GlucoBite dohled: nejde zapisovat do úložiště (dokumenty/report) — podívejte se do dohledu", "GlucoBite dohled: do úložiště pořád nejde zapisovat (déle než {hours} h) — podívejte se do dohledu", "/system"),
    # 2026-08-26: 6. 8. zálohy tiše neběžely 22 dní. Text říká „neproběhla",
    # ne „selhala" — přesně to je ten rozdíl, který nás tehdy stál 22 dní.
    # ⚠️ `recovery` je tu od 2026-09-02 a je to OPRAVA: bez něj se zotavení
    # skládá textovými náhradami z `message` (viz `_payload`) — a na „ZÁLOHA
    # NEPROBĚHLA" nesedí ani jedna náhrada, takže by zpráva o zotavení dorazila
    # se slovy „ZÁLOHA NEPROBĚHLA" a lišila by se jen strojovým polem
    # `severity`, kterého si v notifikaci nikdo nevšimne.
    #
    # ⛔⛔ 2026-09-10 — TEXT PŘEPSÁN ZE STEJNÉHO DŮVODU JAKO U KOPIE NA NAS.
    # `scripts/backup.sh:143` zapisuje potvrzenku **fail-open** (`if [ -w … ]`),
    # ⛔ přesně tak jako `backup-to-nas.sh`, který dneska vyrobil dvě falešná
    # buzení. ⇒ „ZÁLOHA NEPROBĚHLA" je tvrzení o SVĚTĚ, které dohled ⛔ nemá
    # z čeho udělat — ⭐ ví jen, že **nemá čerstvý důkaz**.
    #
    # ⭐⭐ ⛔ CO SE TÍM ⛔ NEMĚNÍ (a měnit se nesmí): stav zůstává ⛔ `error`,
    # karta červená a poplach ⛔ chodí úplně stejně. U hlavní zálohy je totiž
    # sázka jiná než u druhé kopie — když opravdu neběžela, ⛔ nejsou data
    # za ten den NIKDE. ⇒ ⭐ Naléhavost zůstává, ⭐ mění se jen pravdivost.
    # 📌 Konkrétní stáří a rada „mrkni do logu" se skládají za běhu
    # v `backup_definition`; tohle je nejslabší věta, která platí vždycky.
    "backup": AlertDefinition(
        "GlucoBite dohled: NEVÍME, jestli denní ZÁLOHA proběhla — chybí "
        f"čerstvá potvrzenka. Ověřte to HNED: {BACKUP_LOG_PATH}",
        "GlucoBite dohled: o denní ZÁLOZE pořád nemáme důkaz (déle než "
        "{hours} h) — ⛔ neodkládejte to, " + BACKUP_LOG_PATH,
        "/system",
        recovery="GlucoBite dohled: záloha zase probíhá (čerstvá potvrzenka)",
    ),
    # ⭐ 2026-09-02: DRUHÁ KOPIE záloh na NAS (`scripts/backup-to-nas.sh`,
    # cron 4:20). Text mluví o „kopii", ⛔ ne o „záloze" — jsou to dvě různé
    # věci a při poplachu ve čtyři ráno se to nesmí plést: „ZÁLOHA NEPROBĚHLA"
    # znamená, že za ten den nejsou data nikde, kdežto tohle znamená, že
    # zůstala jen jedna kopie.
    #
    # ⛔⛔ 2026-09-10 — TEXT PŘEPSÁN. Do dneška tu stálo „KOPIE ZÁLOH NA NAS
    # NEPROBĚHLA" a ⭐ ten poplach dorazil 10. 9. ve 12:13 a 14:33 **nad
    # kopiemi, které proběhly každou noc.** Dohled ⛔ NEVĚDĚL, že kopie
    # neproběhla — věděl jen, že ⭐ **nemá čerstvý důkaz** (potvrzenku přestalo
    # jít přepsat, skript je fail-open a kopíroval dál).
    #
    # ⭐ TŘI STAVY, ⛔ NE DVA: víme OK · víme problém · ❔ NEVÍME.
    #   ⇒ Tenhle STATICKÝ text je ⭐ ta nejslabší věta, kterou smíme říct vždy
    #     (❔ nevíme). ⛔ Silnější tvrzení („SELHALA") se skládá až za běhu
    #     z konkrétního `reason` — viz `_nas_copy_definition`.
    #   ⇒ ⛔ Slovo „NEPROBĚHLA" tu ⛔ NESMÍ být. Hlídá to regresní test
    #     `tests/test_nas_poplach_rika_pravdu_2026_09_10.py`.
    #
    # ⚠️ „Falešný poplach je neškodný" ⛔ NENÍ pravda: dvě hlášky „zálohy
    # neběží" nad běžícími zálohami jsou ⭐ **trénink ignorovat varování** —
    # a potřetí se odklikne bez čtení právě tu noc, kdy neběžely doopravdy.
    "backup_nas": AlertDefinition(
        "GlucoBite dohled: NEVÍME, jestli kopie záloh na NAS proběhla — "
        f"chybí čerstvá potvrzenka. Log: {NAS_COPY_LOG_PATH}",
        "GlucoBite dohled: o kopii záloh na NAS pořád NEVÍME (déle než {hours} h) — "
        f"{NAS_COPY_LOG_PATH}",
        "/system",
        # ⭐ Až je potvrzenka zase čerstvá, ⭐ VÍME to (píše se po ověření
        # `gzip -t` na cíli) — tady se tedy tvrdit smí.
        recovery="GlucoBite dohled: kopie záloh na NAS zase probíhá (čerstvá potvrzenka)",
    ),
    # ⭐ 2026-09-02: ZÁLOHA CELÉHO SERVERU (`scripts/server/backup-server.sh`,
    # cron 4:45) — konfigurace `/opt/docker` + docker volumes, zašifrovaná.
    #
    # ⛔⛔ Vzniklo to z nálezu, že předchůdce (`/opt/scripts/backup_all.sh`,
    # ⛔ mimo git) padal na `tar` KAŽDOU NOC měsíce a jeho jediný hlásič —
    # `trap … ERR` + `mail` za `|| true` — byl rozbitý taky. ⇒ Selhání hlásiče
    # nic neohlásilo. Tenhle poplach je jeho náhrada, ⭐ stejnou cestou jako
    # ostatní zálohy (⛔ žádný nový mechanismus, ⛔ žádný mail).
    #
    # ⚠️ Text mluví o „SERVERU", ⛔ ne o „záloze" ani „kopii" — ve čtyři ráno
    # se ty tři nesmí plést:
    #   „ZÁLOHA NEPROBĚHLA"            → ten den nejsou data pacienta nikde
    #   „KOPIE ZÁLOH NA NAS"           → dat je pořád dost, jen v jedné kopii
    #   „ZÁLOHA CELÉHO SERVERU"        → data jsou v pořádku; chybí to, z čeho
    #                                    by se stroj po smrti znovu postavil
    #
    # ⛔⛔ 2026-09-10 — TEXT PŘEPSÁN (TÁŽ ÚVAHA JAKO U `backup` A `backup_nas`).
    # `scripts/server/backup-server.sh:913` je při zápisu potvrzenky **taky
    # fail-open** ⇒ „NEPROBĚHLA" je i tady tvrzení, které dohled ⛔ nemá jak
    # doložit. ⚠️ Stav zůstává ⛔ `error` a poplach chodí beze změny.
    "server_backup": AlertDefinition(
        "GlucoBite dohled: NEVÍME, jestli ZÁLOHA CELÉHO SERVERU proběhla — "
        f"chybí čerstvá potvrzenka. Ověřte: {SERVER_BACKUP_LOG_PATH}",
        "GlucoBite dohled: o ZÁLOZE CELÉHO SERVERU pořád nemáme důkaz "
        "(déle než {hours} h) — " + SERVER_BACKUP_LOG_PATH,
        "/system",
        recovery="GlucoBite dohled: záloha celého serveru zase probíhá "
        "(čerstvá potvrzenka)",
    ),
    # 🔐 2026-09-08. ⚠️ Text ZÁMĚRNĚ říká DŮSLEDEK, ⛔ ne jen fakt: „certifikát
    # vyprší" nikoho neprobudí, „hodinky přestanou posílat data" ano.
    # ⭐ Práh je 21 dní = certbot měl obnovit před ~9 dny a neobnovil ⇒ tohle
    # není „blíží se konec", je to **selhala automatika** a zbývají 3 týdny.
    # ⚠️ 2026-09-10: statický text ⛔ UŽ NEŘÍKÁ „obnova selhala".
    # 🪤 Ta věta seděla na JEDEN ze čtyř důvodů (`expiring_soon`). U
    # `wrong_issuer` byla ⛔ zavádějící (obnova proběhnout mohla — jen nginx
    # servíruje cizí/self-signed certifikát) a u `expiring_soon_stale` ⛔ tvrdila
    # jistotu z **dopočtu ze zestárlé potvrzenky**, o kterém `read_cert_status`
    # sám píše, že umí jen podstřelit. ⇒ Konkrétní důvod se skládá za běhu
    # v `cert_definition`; tady zůstala ta část, která platí vždycky —
    # ⭐ a je to pořád DŮSLEDEK („hodinky přestanou"), ⛔ ne fakt o expiraci.
    "cert": AlertDefinition(
        "GlucoBite dohled: TLS CERTIFIKÁT není v pořádku — hodinky i appka brzy přestanou posílat data",
        "GlucoBite dohled: certifikát pořád není v pořádku ({hours} h) — Garmin i appka přestanou fungovat",
        "/system",
        recovery="GlucoBite dohled: certifikát je zase v pořádku",
    ),
    # 🧹 2026-09-17. ÚKLID DAT (`scripts/cleanup.sh`, cron **neděle 4:00**).
    # ⭐ Potvrzenka `cleanup_status.json` se psala od 26. 8. a ⛔ NIKDO JI
    # NEČETL — vypadalo to jako hotová funkce, protože zapisovatel existoval.
    # ⭐ *Potvrzenka bez čtenáře není potvrzenka.*
    #
    # ⛔⛔ TEXT ⛔ NIKDY NEŘÍKÁ „ÚKLID NEPROBĚHL". `cleanup.sh:70-83` zapisuje
    # potvrzenku **fail-open**, takže její nepřítomnost pokrývá i stav
    # „uklidilo se a jen o tom nevíme". ⇒ Smí se říct nejvýš ❔ „NEVÍME".
    # 📌 Táž úvaha, kterou 10. 9. dostaly `backup`, `backup_nas` i `server_backup`.
    #
    # ⚠️ DŮSLEDEK, ⛔ NE FAKT: „úklid neproběhl" nikoho nezvedne ze židle.
    # „Data pacienta leží déle, než slibujeme" ano — ⭐ a je to i to, co
    # se ⚖️ píše v souhlasu.
    "cleanup": AlertDefinition(
        "GlucoBite dohled: NEVÍME, jestli proběhl ÚKLID DAT — data pacienta "
        f"možná leží déle, než slibujeme. Ověřte: {CLEANUP_LOG_PATH}",
        "GlucoBite dohled: o ÚKLIDU DAT pořád nemáme důkaz (déle než {hours} h) — "
        + CLEANUP_LOG_PATH,
        "/system",
        recovery="GlucoBite dohled: úklid dat zase probíhá (čerstvá potvrzenka)",
    ),
    "model_a_runtime": AlertDefinition("GlucoBite dohled: Model A neběží správně — podívejte se do dohledu", "GlucoBite dohled: Model A pořád neběží správně (déle než {hours} h) — podívejte se do dohledu", "/models"),
    "model_a_rollback": AlertDefinition("GlucoBite dohled: Model A je po rollbacku — podívejte se do dohledu", "GlucoBite dohled: Model A je stále po rollbacku (déle než {hours} h) — podívejte se do dohledu", "/models"),
    "shadow_pairing": AlertDefinition("GlucoBite dohled: shadow přestal párovat — podívejte se do dohledu", "GlucoBite dohled: shadow pořád nepáruje (déle než {hours} h) — podívejte se do dohledu", "/"),
    # ⭐ 2026-09-07: text přepsaný z „pipeline je neznámá" na „nepřitékají
    # data". Do té doby poplach střílel JEN na `unknown` z k-anonymizované
    # karty, takže při méně než pěti účtech ⛔ nemohl vzniknout nikdy — a tři
    # dny bez Oury (1.–4. 9.) neměly kudy ven. Teď reaguje i na `stale`
    # z platformní sondy (viz `HAAlertWatcher._apply_ingest_flow`).
    # ⭐ 2026-09-18: a od sundání prahu k≥5 i z té karty samotné — obě cesty
    # míří do TÉHOŽ klíče `ingest_pipeline`, takže ⛔ nemůže vzniknout dvojitý
    # poplach ani dvojí připomínka.
    # ⚠️ `recovery` je vypsané natvrdo: textové náhrady v `_payload` na nový
    # text nesedí a zotavení by dorazilo se slovy „nepřitékají data".
    # 📌 Dynamická varianta (se JMÉNY zdrojů) se staví za běhu do `_dynamic`;
    # tenhle statický text je fallback a text zotavení.
    # ⭐ 2026-09-07 (odpoledne): CGM se hlídá JAKO SKUPINA — ven se jde, až když
    # ⛔ ŽÁDNÝ CGM zdroj nemá čerstvá data (`policy.CGM_INGEST_SOURCES`).
    # ⇒ Dynamický text pak zní „NEPŘITÉKÁ GLYKÉMIE — mlčí VŠECHNY CGM zdroje";
    # „jeden ze dvou mlčí" ⛔ webhook nevyrobí vůbec (je to jen na obrazovce).
    "ingest_pipeline": AlertDefinition("GlucoBite dohled: NEPŘITÉKAJÍ DATA ze zdroje — podívejte se do dohledu", "GlucoBite dohled: data ze zdroje pořád nepřitékají (déle než {hours} h) — podívejte se do dohledu", "/system", recovery="GlucoBite dohled: data ze zdrojů zase přitékají"),
    # 2026-08: sběrač SERVEROVÝCH chyb. Pozitivní detekce — když přestane žít,
    # dohled by jinak ukazoval prázdno, které vypadá jako „nic se nerozbilo".
    "error_telemetry": AlertDefinition("GlucoBite dohled: sběr serverových chyb neběží — podívejte se do dohledu", "GlucoBite dohled: sběr serverových chyb pořád neběží (déle než {hours} h) — podívejte se do dohledu", "/errors"),
    # ── ⚖️🔴 2026-09-22: SBĚR BEZ DOLOŽENÉHO SOUHLASU ────────────────────────
    #
    # 🔴 Dosud jediná stopa po tomhle stavu byl `consent.task_missing_consent`
    # v logu serveru — a ten řetězec měl v celém `admin-dashboard/` ⛔ **nula
    # výskytů**. ⇒ Fail-open byl sice vědomý, ⛔ ale **neviditelný**.
    #
    # ⚠️ Text říká DŮSLEDEK, ⛔ ne mechaniku: „úloha nenašla řádek souhlasu"
    # nikoho nezvedne ze židle, ⭐ „sbíráme data bez dokladu o souhlasu" ano —
    # ⚖️ a je to přesně ta věta, která by padla při kontrole ÚOOÚ.
    #
    # ⛔⛔ CO TEXT ⛔ NEŘÍKÁ — a ⛔ říkat nesmí: ⛔ **že se něco vyplo.**
    # ⭐ Sběr běží dál (⇒ alarmy jedou) a to je ZÁMĚR, ⛔ ne porucha. Kdyby
    # zpráva zněla jako výpadek, hnal by se majitel opravovat sběr, ⭐ který
    # funguje — a ⛔ minul by to jediné, co se opravit má: **požádat o obnovení
    # souhlasu**. 🪤 Táž past jako u zálohy serveru 10. 9., kde zpráva o ÚNIKU
    # dorazila jako zpráva o vynechaném cronu.
    #
    # ⭐ Statický text je fallback a text připomínky; ⭐ konkrétní počty se
    # skládají za běhu v `_apply_consent_collection` (⛔ stejný vzor jako
    # `ingest_pipeline` a potvrzenky záloh).
    # ⛔ `reminder` se v provozu ⛔ NEPOUŽIJE — komponenta je v
    # `policy.BEZ_PRIPOMINKY` (⭐ stav, ⛔ ne připomínka). Text tu přesto je:
    # 🪤 kdyby ji někdo ze seznamu vyndal, ⛔ nesmí zbýt prázdno.
    CONSENT_COLLECTION_COMPONENT: AlertDefinition(
        "GlucoBite dohled: ⚖️ SBÍRÁME DATA BEZ DOLOŽENÉHO SOUHLASU — sběr "
        "záměrně běží dál (kvůli alarmům), ⛔ ale doklad chybí. Appka požádá "
        "o obnovení; podívejte se do dohledu",
        "GlucoBite dohled: ⚖️ pořád sbíráme bez doloženého souhlasu (déle než "
        "{hours} h) — podívejte se do dohledu",
        "/accounts-consents",
        # ⭐ Tady se tvrdit SMÍ: zelená nastane ⛔ jen tehdy, když se počet
        # **spočítal** a vyšel 0 (❔ `None` poplach ani nevyhlásí, ani nezruší).
        recovery="GlucoBite dohled: ⚖️ souhlas se sběrem je zase doložený "
        "u všech účtů",
    ),
}

# ── ⭐⭐ „NEVÍME" SE MUSÍ OZVAT, ⛔ ALE NESMÍ LHÁT (2026-09-10) ──────────────
#
# ⛔ DOKTRÍNA, KTERÁ PLATÍ DÁL: ❔ `unknown` z `backup_status` **nebudí**
# (`_apply_backup_files`). Budit kvůli „nevím" by naučilo majitele poplachy
# ignorovat — a `not_mounted` / `unreadable` / `unparseable` znamenají, že se
# ⛔ nerozbila záloha, ale ⭐ **sám pozorovatel** (chybějící mount, práva).
# ⇒ To patří na obrazovku, ⛔ ne do telefonu.
#
# ⭐ JEDNA VÝJIMKA, A JE PODSTATNÁ: ⏳ `stale`. Ta se od ostatních ❔ liší tím,
# že **jsme důkaz JEDNOU MĚLI a přestali ho dostávat**. To je změna, a změna
# se ozvat musí — jinak by porucha, která zabije zápis potvrzenky, umlčela
# i samotné hlídání (přesně to se stalo 6. 8. 2026: 22 dní ticha).
#
# ⚠️ Rozdíl proti stavu do 10. 9. je ⛔ **jen v tom, CO se řekne**, ⛔ ne v tom,
# jestli se něco řekne: dřív z toho byl ⛔ `error` + věta „NEPROBĚHLA", teď je
# to ❔ `unknown` + věta „NEVÍME, jestli proběhla". ⛔ Poplach ⛔ nezmizel a
# práh se ⛔ neposunul.
#
# ⛔ `cert` tu ZÁMĚRNĚ NENÍ: zestárlá potvrzenka o certifikátu opravdu znamená
# jen „přestali jsme se dívat" a skutečnou expiraci hlídá dopočet `days_left`
# (`backup_status.read_cert_status`). ⛔ `backup` a `server_backup` tu taky
# nejsou — u nich je stará potvrzenka pořád `error` a to je samostatné
# rozhodnutí (viz `backup_status.choose_nas_copy`).
WAKE_ON_STALE_UNKNOWN = frozenset({"backup_nas"})

#: ⛔ Důvody, u kterých potvrzenka **sama tvrdí, že něco je špatně**. ⭐ Jen
#: u nich smí zpráva říct „SELHALA" — všude jinde se smí říct nejvýš „NEVÍME".
#: ⚠️ `stale` tu ⛔ NENÍ a ⛔ nikdy být nesmí: skript při zápisu potvrzenky
#: **fail-open**, takže „potvrzenka je stará" pokrývá i stav „kopíruje se dál
#: a jen o tom nevíme". ⇒ ⛔ Není to důkaz poruchy, je to nepřítomnost důkazu.
#: ⭐ V5-D (SECOPS17, Q24 A, 26. 9. 2026): třetí DOLOŽENÁ porucha je
#: ``failing`` — skript SÁM zapsal do deníku ``*_failures.json``, že selhal
#: (21. 9. se to na obrazovce už říkalo, ⛔ ale do telefonu dál chodilo
#: „NEVÍME"). ⚠️ Do téhle množiny ho ⛔ NEPŘIDÁVÁM (je zamčená testem
#: `test_stale_NENI_v_prokazanych_poruchach` a její věty mluví o PRÁZDNÉM
#: souboru) — každá definice ho má jako vlastní větev PŘED ní a text staví
#: :func:`_selhala_definition`.
PROVEN_FAILURE_REASONS = frozenset({"empty_artifact", "not_encrypted"})


def _selhala_definition(status: dict, *, predmet: str, log: str) -> AlertDefinition:
    """⭐ V5-D (Q24 A): „{předmět} SELHALA N× po sobě" — deník to dokládá.

    ⚠️ Důvod ze skriptu jde ⭐ jen do první zprávy (zkrácený): ``reminder`` se
    formátuje přes ``.format(hours=…)`` a ``{`` v chybové hlášce by ho shodil.
    """
    pocet = status.get("failures_count")
    kolikrat = (
        f" {pocet}× po sobě"
        if isinstance(pocet, int) and not isinstance(pocet, bool)
        else ""
    )
    chyba = status.get("last_error")
    duvod = f" — {chyba[:160]}" if isinstance(chyba, str) and chyba else ""
    stari = status.get("age_hours")
    dobra = (
        f". Poslední dobrá je {stari:.0f} h stará"
        if isinstance(stari, (int, float)) and not isinstance(stari, bool)
        else ""
    )
    return AlertDefinition(
        message=f"GlucoBite dohled: {predmet} SELHALA{kolikrat}{duvod}{dobra}. Log: {log}",
        reminder=(
            f"GlucoBite dohled: {predmet} pořád SELHÁVÁ (déle než {{hours}} h) "
            f"— viz {log}"
        ),
        path="/system",
    )


#: ⭐ 2026-09-10 — komponenta → funkce, která jí postaví text podle ``reason``.
#: ⛔ Naplní se až za definicemi níž (Python čte soubor shora dolů); drží se
#: ⭐ tady nahoře jen jako **seznam toho, co má vlastní text** — a to je právě
#: ta věc, na kterou se 10. 9. přišlo, že chybí u tří ze čtyř potvrzenek.
_DEFINICE_POTVRZENEK: dict[str, Callable[[dict], AlertDefinition]] = {}


def _q24_do_telefonu(status: dict) -> bool:
    """⚖️ Q24 B (V5-D, 26. 9. 2026): smí tenhle stav zálohy do TELEFONU?

    ``False`` ⭐ JEN pro nový stav z V5-D — „poslední pokus selhal, ale
    poslední dobrá kopie je ještě čerstvá" (``failing_po_uspechu``) — a to
    jen dokud nejsou ⭐ 2 selhání po sobě a dobrá kopie není starší než 52 h.
    ⛔ Všechno, co budilo před V5-D (zestárlá potvrzenka, prázdný archiv,
    nešifrovaná záloha), ⛔ budí beze změny — nic se neztišuje (DK5).
    """
    if status.get("reason") != "failing" or not status.get("failing_po_uspechu"):
        return True
    pocet = status.get("failures_count")
    if isinstance(pocet, int) and not isinstance(pocet, bool):
        if pocet >= BACKUP_FAIL_PHONE_AFTER_CONSECUTIVE:
            return True
    stari = status.get("age_hours")
    return (
        isinstance(stari, (int, float))
        and not isinstance(stari, bool)
        and stari >= BACKUP_FAIL_PHONE_AFTER_HOURS
    )


def stari_potvrzenky(status: dict) -> str:
    """⭐ „ — potvrzenka je stará N h", nebo ⭐ „ — chybí čerstvá potvrzenka".

    ⛔ JEDNA funkce pro všechny tři zálohy schválně: kdyby si každá počítala
    stáří po svém, mohly by se rozejít v zaokrouhlení a ve chvíli, kdy člověk
    porovnává notifikaci s kartou na `/system`, ⛔ by to vypadalo jako dvě
    různá čísla o téže věci.

    ⚠️ ``bool`` je v Pythonu podtyp ``int`` ⇒ ⛔ musí se vyloučit zvlášť, jinak
    by z ``True`` vzniklo „stará 1 h".
    """
    stari = status.get("age_hours")
    if isinstance(stari, (int, float)) and not isinstance(stari, bool):
        return f" — potvrzenka je stará {stari:.0f} h"
    return " — chybí čerstvá potvrzenka"


def nas_copy_definition(status: dict) -> AlertDefinition:
    """⭐ Text poplachu o kopii na NAS **podle toho, co dohled opravdu ví**.

    ⛔ Jeden `reason` = jedna věta. Do 10. 9. 2026 končily **čtyři různé reálné
    situace** touž větou „KOPIE ZÁLOH NA NAS NEPROBĚHLA":

      1. ⭐ potvrzenku nejde přepsat (práva) — kopie ⭐ BĚŽÍ    ⇒ ❔ NEVÍME
      2. cron neběžel / visí zámek po mrtvém NFS               ⇒ ❔ NEVÍME
      3. kopie opravdu selhala (`fail`: mount pryč, plný NAS)  ⇒ ❔ NEVÍME
         ⚠️ ANO, i tohle: skript při selhání status ⛔ NEPÍŠE, takže se to
         k dohledu dostane ⛔ k nerozeznání od 1) a 2) — jen jako stará
         potvrzenka. ⭐ Rozdíl je vidět **jedině v logu na serveru.**
      4. skript umřel MEZI hotovou kopií a zápisem statusu     ⇒ ❔ NEVÍME

    ⇒ ⭐ Ze všech čtyř umí dohled poctivě říct jen ⭐ **„nemám čerstvý důkaz"**.
    ⭐ Jediné, co skutečně **prokazuje poruchu**, je potvrzenka, která ⭐ sama
    hlásí nulovou velikost (`empty_artifact`) — ⭐ tam a jen tam se smí tvrdit,
    že kopie selhala.

    ⚠️ Do zprávy patří **cesta k logu**: majitel 10. 9. hledal poruchu, která
    byla vyvrácená na prvním řádku ``/var/log/glucobite-nas-copy.log``.
    ⛔ Notifikace jde do telefonu ⇒ ⭐ krátce; detail patří na `/system`.
    """
    reason = status.get("reason")
    if reason == "failing":
        # ⭐ V5-D (Q24 A): deník dokládá selhání ⇒ ⛔ už ne „NEVÍME".
        return _selhala_definition(
            status, predmet="kopie záloh na NAS", log=NAS_COPY_LOG_PATH
        )
    if reason in PROVEN_FAILURE_REASONS:
        return AlertDefinition(
            message=(
                "GlucoBite dohled: kopie záloh na NAS SELHALA — poslední kopie "
                f"je PRÁZDNÁ (nulová velikost). Log: {NAS_COPY_LOG_PATH}"
            ),
            reminder=(
                "GlucoBite dohled: kopie záloh na NAS pořád SELHÁVÁ "
                "(déle než {hours} h) — prázdný soubor na NASu, viz "
                + NAS_COPY_LOG_PATH
            ),
            path="/system",
        )

    # ⭐ Výchozí (a u `stale` jediná poctivá) věta. ⛔ Bez `reason` se sem
    # spadne taky — ⭐ fail-safe směrem k slabšímu tvrzení: raději říct míň,
    # než tvrdit poruchu, kterou neumíme doložit.
    kdy = stari_potvrzenky(status)
    return AlertDefinition(
        message=(
            f"GlucoBite dohled: NEVÍME, jestli kopie záloh na NAS proběhla{kdy}. "
            f"⚠️ Možná běží dál. Log: {NAS_COPY_LOG_PATH}"
        ),
        reminder=(
            "GlucoBite dohled: o kopii záloh na NAS pořád NEVÍME "
            "(déle než {hours} h) — pravdu má " + NAS_COPY_LOG_PATH
        ),
        path="/system",
    )


def backup_definition(status: dict) -> AlertDefinition:
    """⭐ Text poplachu o HLAVNÍ (denní) záloze — ⛔ taky podle toho, co víme.

    ⭐⭐ PROČ TAHLE FUNKCE VZNIKLA HNED VEDLE ``nas_copy_definition`` (2026-09-10)
    ---------------------------------------------------------------------------
    Past, která 10. 9. vyrobila dvě falešná buzení, ⛔ **není vlastnost kopie na
    NAS** — je to vlastnost zápisu potvrzenky, a ten mají všechny tři skripty
    stejný (`scripts/backup.sh:143`):

        if [ -w "$STATUS_FILE" ]; then …zapiš… ; else log "heartbeat přeskočen"; fi

    ⇒ ⭐ „Potvrzenka je stará" znamená i tady jen ⭐ **„nemám čerstvý důkaz"**.
    ⛔ Že by to u hlavní zálohy vybouchlo míň, ⛔ není pravda — jen se to zatím
    nestalo.

    ⛔⛔ ROZDÍL PROTI KOPII NA NAS, KTERÝ SE ⛔ NESMÍ SETŘÍT
    ------------------------------------------------------
    Stav zůstává ⛔ ``error`` (⛔ ne ❔ ``unknown`` jako u NAS kopie — viz
    ``backup_status.choose_nas_copy``), protože sázka je jiná: chybějící druhá
    kopie znamená „zbyla jedna", chybějící hlavní záloha znamená ⛔ **za ten
    den nejsou data nikde**. ⇒ ⭐ Text tedy ⛔ nesmí znít jako informace: říká
    „NEVÍME", ⭐ **a k tomu, že se to má ověřit HNED**.

    ⚠️ ``empty_artifact`` je i tady ⭐ prokázaná porucha: potvrzenka **sama**
    nese nulovou velikost. ⛔ Prázdná záloha je horší než žádná — vypadá jako
    splněná povinnost.
    """
    if status.get("reason") == "failing":
        # ⚠️ Hlavní záloha deník (zatím) nemá — větev je tu, aby `failing`
        # v PROVEN_FAILURE_REASONS nikdy neskončil větou o PRÁZDNÉ záloze.
        return _selhala_definition(status, predmet="denní ZÁLOHA", log=BACKUP_LOG_PATH)
    if status.get("reason") in PROVEN_FAILURE_REASONS:
        return AlertDefinition(
            message=(
                "GlucoBite dohled: denní ZÁLOHA SELHALA — poslední záloha je "
                f"PRÁZDNÁ (nulová velikost). Log: {BACKUP_LOG_PATH}"
            ),
            reminder=(
                "GlucoBite dohled: denní ZÁLOHA pořád SELHÁVÁ (déle než "
                "{hours} h) — prázdný soubor, viz " + BACKUP_LOG_PATH
            ),
            path="/system",
        )

    kdy = stari_potvrzenky(status)
    return AlertDefinition(
        message=(
            f"GlucoBite dohled: NEVÍME, jestli denní ZÁLOHA proběhla{kdy}. "
            f"⛔ Ověřte to HNED: {BACKUP_LOG_PATH}"
        ),
        reminder=(
            "GlucoBite dohled: o denní ZÁLOZE pořád nemáme důkaz (déle než "
            "{hours} h) — ⛔ neodkládejte to, " + BACKUP_LOG_PATH
        ),
        path="/system",
    )


def server_backup_definition(status: dict) -> AlertDefinition:
    """⭐ Text poplachu o ZÁLOZE CELÉHO SERVERU. ⛔ Tři důvody, tři věty.

    ⛔⛔ NEJDŮLEŽITĚJŠÍ JE TA PROSTŘEDNÍ VĚTEV, a ⛔ nebyla tu vůbec:
    ``not_encrypted`` (potvrzenka hlásí hotovou, ale ⛔ NEZAŠIFROVANOU zálohu)
    posílal dohled do 10. 9. ven jako *„ZÁLOHA CELÉHO SERVERU NEPROBĚHLA"*.
    ⇒ Zpráva o **úniku** dorazila jako zpráva o **vynechaném cronu**, a to je
    ⛔ nejen nepravda, ale ⛔ nepravda, která posílá člověka řešit špatnou věc:
    záloha ⭐ proběhla, ⛔ jenže na NASu (777, bez autentizace) leží čitelně
    šifrovací klíče a zdravotní data cizí osoby.

    ⚠️ Zbytek je stejný jako u ostatních dvou: `backup-server.sh:913` zapisuje
    potvrzenku fail-open ⇒ zestárlá potvrzenka = ❔ „nemáme důkaz".
    """
    reason = status.get("reason")
    if reason == "not_encrypted":
        return AlertDefinition(
            message=(
                "GlucoBite dohled: záloha serveru NENÍ ZAŠIFROVANÁ — ⛔ na NASu "
                "leží čitelně klíče i zdravotní data. Řešte to HNED (únik)"
            ),
            reminder=(
                "GlucoBite dohled: záloha serveru je pořád NEZAŠIFROVANÁ "
                "(déle než {hours} h) — ⛔ je to únik, ne provozní chyba"
            ),
            path="/system",
        )
    if reason == "failing":
        # ⭐ V5-D (Q24 A): deník dokládá selhání ⇒ ⛔ už ne „NEVÍME".
        return _selhala_definition(
            status, predmet="ZÁLOHA CELÉHO SERVERU", log=SERVER_BACKUP_LOG_PATH
        )
    if reason in PROVEN_FAILURE_REASONS:
        return AlertDefinition(
            message=(
                "GlucoBite dohled: ZÁLOHA CELÉHO SERVERU SELHALA — archiv je "
                f"PRÁZDNÝ (nulová velikost). Log: {SERVER_BACKUP_LOG_PATH}"
            ),
            reminder=(
                "GlucoBite dohled: záloha celého serveru pořád SELHÁVÁ (déle "
                "než {hours} h) — prázdný archiv, viz " + SERVER_BACKUP_LOG_PATH
            ),
            path="/system",
        )

    kdy = stari_potvrzenky(status)
    return AlertDefinition(
        message=(
            "GlucoBite dohled: NEVÍME, jestli ZÁLOHA CELÉHO SERVERU proběhla"
            f"{kdy}. Ověřte: {SERVER_BACKUP_LOG_PATH}"
        ),
        reminder=(
            "GlucoBite dohled: o ZÁLOZE CELÉHO SERVERU pořád nemáme důkaz "
            "(déle než {hours} h) — " + SERVER_BACKUP_LOG_PATH
        ),
        path="/system",
    )


def cleanup_definition(status: dict) -> AlertDefinition:
    """🧹 Text poplachu o ÚKLIDU DAT — „SELHAL" jen s deníkem, jinak ❔ „NEVÍME".

    ⚠️ Odstavec níž platil do 26. 9. 2026 (V5-Z3), kdy přibyl deník selhání
    — viz konec docstringu. ⭐ Pro potvrzenku SAMOTNOU platí dál.

    ⭐⭐ PROČ TU ⛔ NENÍ VĚTEV „SELHALO"
    Ostatní tři potvrzenky umějí doložit **prokázanou poruchu** (prázdný
    archiv, nezašifrovaná záloha) a tam se smí říct „SELHALA". Tahle
    potvrzenka obsahuje ⛔ jen ``finished_at`` — nemá čím poruchu doložit.
    ⇒ Jediné, co o ní dohled poctivě ví, je ❔ **„nemáme důkaz"**.
    ⛔ Přidat sem větev „úklid SELHAL" by znamenalo tvrdit víc, než víme.

    ⚠️ ``PROVEN_FAILURE_REASONS`` se proto ⛔ netestuje — ⭐ ne omylem.
    Kdyby potvrzenka někdy dostala pole navíc (kolik řádků padlo, na čem to
    spadlo), tahle funkce je to místo, kam větev přibude.

    ⭐ Zpráva říká DŮSLEDEK („data leží déle, než slibujeme"), ⛔ ne fakt
    („cron neproběhl") — ⚖️ protože tohle je ta věc, kterou máme v souhlasu.

    ⭐⭐ 2026-09-26 (V5-Z3): ⭐ TA VĚTEV PŘIBYLA. Od V5-A píše `cleanup.sh`
    deník ``cleanup_failures.json`` a dohled ho čte (``reason == "failing"``)
    ⇒ selhání je DOLOŽENÉ a smí se říct „SELHAL". ⚠️ Vlastní text, ⛔ ne
    :func:`_selhala_definition` — ta je v ženském rodě („SELHALA").
    ⛔ Bez deníku (``stale``) zůstává ❔ „NEVÍME" beze změny.
    """
    if status.get("reason") == "failing":
        pocet = status.get("failures_count")
        kolikrat = (
            f" {pocet}× po sobě"
            if isinstance(pocet, int) and not isinstance(pocet, bool)
            else ""
        )
        return AlertDefinition(
            message=(
                f"GlucoBite dohled: ÚKLID DAT SELHAL{kolikrat} — data pacienta "
                f"leží déle, než slibujeme. Log: {CLEANUP_LOG_PATH}"
            ),
            reminder=(
                "GlucoBite dohled: ÚKLID DAT pořád SELHÁVÁ (déle než {hours} h) "
                "— " + CLEANUP_LOG_PATH
            ),
            path="/system",
            recovery=ALERTS["cleanup"].recovery,
        )
    kdy = stari_potvrzenky(status)
    return AlertDefinition(
        message=(
            "GlucoBite dohled: NEVÍME, jestli proběhl ÚKLID DAT"
            f"{kdy} — data pacienta možná leží déle, než slibujeme. "
            f"Ověřte: {CLEANUP_LOG_PATH}"
        ),
        reminder=(
            "GlucoBite dohled: o ÚKLIDU DAT pořád nemáme důkaz (déle než "
            "{hours} h) — " + CLEANUP_LOG_PATH
        ),
        path="/system",
        recovery=ALERTS["cleanup"].recovery,
    )


#: 🔐 Důvod z ``read_cert_status`` → (věta do telefonu, věta do připomínky).
#: ⭐ Držené jako data, ⛔ ne jako čtyři ``if`` — ať je na jednom místě vidět,
#: že ⛔ **žádná z těch čtyř situací není totéž co ostatní tři**.
_CERT_ALERT_TEXTS = {
    # ⭐ Jediný důvod, u kterého se „obnova selhala" tvrdit SMÍ: změřeno
    # ZVENKU, čerstvě, a certbot obnovuje při 30 dnech ⇒ pod 21 dny je obnova
    # zpožděná o víc než týden.
    "expiring_soon": (
        "GlucoBite dohled: TLS CERTIFIKÁT — obnova selhala, hodinky brzy "
        "přestanou posílat data",
        "GlucoBite dohled: certifikát pořád není obnovený ({hours} h) — "
        "Garmin i appka přestanou fungovat",
    ),
    # ⛔ TADY UŽ NE. `days_left` je **dopočet ze zestárlé potvrzenky** a
    # `read_cert_status` o něm sám píše, že umí jen podstřelit: kdyby mezitím
    # obnova proběhla, rezerva by byla větší. ⇒ ⛔ „obnova selhala" by bylo
    # tvrzení z údaje, o kterém víme, že je zastaralý.
    # ⭐ Naléhavost ale zůstává — ⚠️ protože mrtvá je i sama kontrola.
    "expiring_soon_stale": (
        "GlucoBite dohled: TLS CERTIFIKÁT možná dochází (DOPOČET ze staré "
        "potvrzenky) a ⛔ nefunguje ani kontrola — změř to ručně, jinak "
        "hodinky přestanou posílat data",
        "GlucoBite dohled: certifikát je pořád jen DOPOČTENÝ ({hours} h) — "
        "⛔ kontrola neběží, openssl s_client to řekne jistě",
    ),
    # ⛔ Úplně jiná porucha než expirace: obnova mohla proběhnout, jen nginx
    # servíruje cizí (nejspíš self-signed) certifikát. ⚠️ Ten má platnost
    # i 10 let ⇒ podle počtu dní vypadá výborně a Garmin ho přesto ODMÍTNE.
    "wrong_issuer": (
        "GlucoBite dohled: TLS CERTIFIKÁT je od CIZÍ autority (nejspíš "
        "self-signed) — Garmin ho odmítne, hodinky přestanou posílat data",
        "GlucoBite dohled: certifikát je pořád od cizí autority ({hours} h) — "
        "⛔ počet dní vypadá dobře, ale hodinkám je to k ničemu",
    ),
    # ⭐ V5-D (OPS02): řetěz / jméno neprošly ověřením (`verify_ok: false`)
    # ⇒ Garmin certifikát odmítne, i když počet dní vypadá dobře.
    "verify_failed": (
        "GlucoBite dohled: TLS CERTIFIKÁT neprošel ověřením (řetěz nebo jméno "
        "serveru) — Garmin ho odmítne, hodinky přestanou posílat data",
        "GlucoBite dohled: certifikát pořád neprošel ověřením ({hours} h) — "
        "⛔ počet dní vypadá dobře, ale hodinkám je to k ničemu",
    ),
    # ⛔ `days_left: 0` — skript zápornou hodnotu ořízne na nulu právě proto,
    # aby to spadlo sem. ⇒ Tohle ⛔ není „blíží se", tohle už JE.
    "empty_artifact": (
        "GlucoBite dohled: TLS CERTIFIKÁT VYPRŠEL — hodinky ani appka už "
        "neposílají data",
        "GlucoBite dohled: certifikát je pořád propadlý ({hours} h) — "
        "⛔ Garmin i appka mlčí",
    ),
}


def cert_definition(status: dict) -> AlertDefinition:
    """🔐 Text poplachu o certifikátu **podle důvodu**, ⛔ ne jeden pro čtyři.

    ⚠️ Neznámý důvod ⇒ ⭐ statický text z ``ALERTS["cert"]`` (ten mluví
    o DŮSLEDKU a ⛔ netvrdí příčinu). ⛔ Fail-safe směrem ke slabšímu tvrzení,
    stejně jako u záloh.
    """
    texty = _CERT_ALERT_TEXTS.get(str(status.get("reason")))
    if texty is None:
        return ALERTS["cert"]
    zprava, pripominka = texty
    return AlertDefinition(
        message=zprava,
        reminder=pripominka,
        path="/system",
        recovery=ALERTS["cert"].recovery,
    )


# ⛔ AŽ TADY, za všemi čtyřmi funkcemi. ⭐ Klíče se musí krýt s komponentami
# v `_apply_backup_files`; hlídá to test — jinak by nová potvrzenka tiše
# spadla zpátky na statický text a ⛔ nikdo by si toho nevšiml.
_DEFINICE_POTVRZENEK.update(
    {
        "backup": backup_definition,
        "backup_nas": nas_copy_definition,
        "server_backup": server_backup_definition,
        "cert": cert_definition,
        # 🧹 2026-09-17 — pátá potvrzenka. ⭐ Klíč se MUSÍ krýt s komponentou
        # ve `snapshot()` i se seznamem v `_apply_backup_files`; hlídá to test.
        "cleanup": cleanup_definition,
    }
)


# Souhrnná notifikace o nových/narůstajících chybách. NENÍ v ALERTS schválně:
# nemá stav „kritické / zotavené" (chyba se sama neodvolá), takže by ji
# stavový stroj v run_cycle poslal jako recovery. Má vlastní dedup a cooldown.
ERROR_ALERT_COMPONENT = "app_errors"
ERROR_ALERT_PATH = "/errors"

# Znaky povolené ve jméně typu chyby uvnitř zprávy pro Home Assistant.
# Klíče jsou technické (`AttributeError`, `/api/v1/meal-events/{id}`) a už
# prošly serverovou redakcí — tohle je poslední síto, aby se do webhooku
# nedostalo nic, co by v něm být nemělo (a aby zpráva nešla rozbít formátem).
_RE_ERROR_KEY = re.compile(r"[^A-Za-z0-9_.:/{}\- ]+")
_ERROR_KEY_MAX = 48


def _listed(keys: list[str]) -> str:
    """Zdroje česky, ⭐ nejvýš ``INGEST_SOURCES_IN_MESSAGE`` jmenovitě.

    ⛔ Zbytek se shrne jako „a N další" — dlouhá zpráva se v notifikaci ořízne
    a uřízlo by se jméno zdroje, tedy to jediné, podle čeho se dá jednat.
    """
    named = keys[:INGEST_SOURCES_IN_MESSAGE]
    listed = ingest_source_list(named)
    rest = len(keys) - len(named)
    if rest > 0:
        listed += f" a {rest} další"
    return listed


def pocet_uctu_cesky(pocet: int) -> str:
    """⭐ „1 účet SBÍRÁ" · „2 účty SBÍRAJÍ" · „5 účtů SBÍRÁ".

    ⚠️ ⛔ Není to kosmetika. Tuhle větu čte člověk ve tři ráno a
    ⭐ *„2 účtů sbírá"* ho na okamžik zastaví — ⛔ a zastavit se nad
    **gramatikou** místo nad **obsahem** je přesně ta vteřina, kterou
    poplach nemá nazbyt. 📌 Táž úvaha jako u `ingest_source_list`.
    """
    if pocet == 1:
        return "1 účet SBÍRÁ"
    if 2 <= pocet <= 4:
        return f"{pocet} účty SBÍRAJÍ"
    return f"{pocet} účtů SBÍRÁ"


def _state(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("state"), str):
        return value["state"]
    return None


def _auth_odmitnuto(sources: dict[str, dict]) -> bool:
    """Odmítl backend tenhle cyklus aspoň jedno čtení kvůli oprávnění (401/403)?"""
    return any(
        isinstance(source, dict) and source.get("error_code") in AUTH_ERRORS
        for source in sources.values()
    )


def _backend_nedosazitelny(sources: dict[str, dict]) -> bool:
    """👁️ VM-56-1: neodpověděl backend na klíčová čtení (`overview`, `patients`)?

    Při výpadku backendu s PŘEVZATÝM tokenem `DashboardApiClient.get` nehází,
    jen vrátí náhradní obálku s ``error_code`` ``source_unavailable`` — dřív
    proto `backend_auth` zůstal ``ok`` celý výpadek (VM 18. 11. 2026, bod 5).
    """
    return any(
        isinstance(sources.get(key), dict)
        and sources[key].get("error_code") in UNREACHABLE_ERRORS
        for key in ("overview", "patients")
    )


def _cteni_prokazane(sources: dict[str, dict]) -> bool:
    """⭐ SECOPS18: smí se poslat deadman ping „dohled žije A VIDÍ backend"?

    Jen když (1) ⛔ žádné čtení neskončilo na 401/403 a (2) ⭐ `overview`
    i `patients` přišly jako platná data (bez `error_code` — ten nese každá
    náhradní „unknown" obálka z `DashboardApiClient._unknown_envelope`).
    Dřív stačilo „backend není nedostupný" — jenže 401/403 ⛔ nedostupnost
    není (a být nesmí, viz `evaluate_sources`), takže slepý hlídač pingal dál.
    """
    if _auth_odmitnuto(sources):
        return False
    for key in ("overview", "patients"):
        envelope = sources.get(key)
        if not isinstance(envelope, dict) or envelope.get("error_code"):
            return False
    return True


def evaluate_sources(
    sources: dict[str, dict], *, ingest_expected: Container[str] | None = None
) -> dict[str, bool]:
    """Vrátí jen komponenty, jejichž stav šel z odpovědí poctivě určit.

    :param ingest_expected: ⭐ 2026-09-18 — protizáplavová západka „zdroje,
        u kterých MÁME DŮVOD ČEKAT DATA" (``HAAlertWatcher._ingest_expected``).
        Předává se do `classify_ingest` pro kartu `/system/ingest-health`, která
        se sundáním prahu k≥5 poprvé začala alarmovat. ``None`` = neomezovat
        (tak to volá obrazovka a starší testy); ⛔ v provozu ji `run_cycle`
        předává VŽDY — viz komentář u větve `ingest_pipeline` níž.


    ── ⛔⛔ POŘADÍ VKLÁDÁNÍ = POŘADÍ WEBHOOKŮ ───────────────────────────────
    `result` je slovník a Python drží pořadí vkládání; `HAAlertWatcher.run_cycle`
    v tomtéž pořadí posílá webhooky a **každý má timeout až 4 s na kanál**
    (a kanály jsou dva). Osm infra poplachů před pacientem tedy umí odsunout
    zprávu „tomuhle člověku nefungují alarmy" o desítky sekund.

    ⭐ **Proto jde PACIENT PRVNÍ** (2026-09-02). Mrtvý CGM alarm je vždycky
    přednější než plný disk: infra poplach říká „něco se pokazilo a ráno to
    spravíš", pacientský říká „teď v noci nikdo nezazvoní". Pořadí je tedy:

        1. **pacienti**   — `evaluate_patients` (co nesnese odklad)
        2. **infra**      — backend/db/migrace/scheduler/úložiště/model/ingest
        3. **zálohy**     — `_apply_backup_files` až v `run_cycle`, úplně nakonec

    ⛔ Nepřehazovat. Zamčeno testem `tests/test_alert_order_2026_09_02.py`.
    """
    result: dict[str, bool] = {}
    # ⛔ PRVNÍ, ⛔ ne poslední (do 2026-09-02 to bylo obráceně — viz docstring).
    result.update(evaluate_patients(sources))
    envelopes = list(sources.values())
    result["backend"] = any(
        envelope.get("state") in CRITICAL_STATES
        or envelope.get("error_code") in UNAVAILABLE_ERRORS
        for envelope in envelopes
    )

    overview_data = sources.get("overview", {}).get("data") or {}
    system_data = sources.get("system", {}).get("data") or {}
    components = {**(overview_data.get("system") or {}), **system_data}
    for source_key, component in (
        ("database", "database"),
        ("migrations", "migrations"),
        ("schedulers", "scheduler"),
        # 2026-08-04: úložiště — backend emituje ok/degraded/unknown, takže
        # stejně jako database/migrations se musí vyhodnocovat POZITIVNĚ.
        ("storage", "storage"),
    ):
        state = _state(components.get(source_key))
        if state is not None:
            # AUD8-M6-001: dřív `state in CRITICAL_STATES` — jenže backend pro
            # database/migrations emituje jen ok/unknown resp. ok/degraded/
            # unknown, takže do CRITICAL nikdy nespadly a alert se NEPOSLAL.
            # Teď pozitivně: co není prokazatelně zdravé, je porucha (viz
            # policy.is_unhealthy). Scheduler se takhle vyhodnocoval už dřív —
            # tímhle se všechny tři sjednotily na jedno pravidlo.
            result[component] = is_unhealthy(state)

    # 2026-08-26: ZÁLOHY — poslední dluh z OPS vlny 0.
    #
    # 6. 8. zálohy tiše neběžely 22 dní a nikdo se to nedozvěděl, protože se
    # hlídalo „spadla záloha?" místo „proběhla záloha?". Backend teď vystavuje
    # STÁŘÍ poslední ÚSPĚŠNÉ zálohy (`/api/health/ops` → `backup`), tady z toho
    # děláme poplach.
    #
    # ⚠️ `ok: None` (backend neumí odpovědět / starý backend) se ZÁMĚRNĚ
    # nevyhodnocuje jako porucha — nechceme budit kvůli chybějícímu poli.
    # Zato `never_ran`, `stale` i `empty_artifact` poplach vyvolají: prázdná
    # záloha je horší než žádná, protože vypadá jako splněná povinnost.
    #
    # ⛔⛔ NÁLEZ 2026-09-02: TAHLE VĚTEV SE V PROVOZU NIKDY NESPUSTÍ.
    # Backend pole `backup` do projekce pro dohled VŮBEC NEPOSÍLÁ — hledej
    # `backup` v `backend/services/admin_dashboard_service.py` (`get_overview`
    # i `get_system`) a nenajdeš ho. Existuje jen na `/api/health/ops`
    # (`backend/main.py:430-477`), kam ale dohled nechodí (viz `_fetch_sources`).
    # ⇒ Od 26. 8. tu byla definice, testy i detektor — a poplach „ZÁLOHA
    # NEPROBĚHLA" přesto nemohla vyvolat žádná reálná odpověď backendu.
    # Přesně stejná třída chyby jako AUD8-M6-001 (mrtvá cesta u DB/migrací).
    #
    # ⛔ Kód se tu NERUŠÍ: až backend to pole doplní, tahle větev má přednost
    # (je autoritativnější — backend čte soubor, který sám vlastní).
    # Záložní cestou je od dneška ČTENÍ SOUBORU v `_apply_backup_files`, které
    # se použije jen tehdy, když backend nic neposlal (`setdefault`), takže
    # ⛔ nemůže vzniknout dvojitý poplach.
    backup_data = components.get("backup")
    if isinstance(backup_data, dict) and backup_data.get("ok") is not None:
        result["backup"] = not bool(backup_data.get("ok"))

    model_data = sources.get("model_a", {}).get("data") or {}
    runtime = _state(model_data.get("runtime_state"))
    if runtime is not None:
        result["model_a_runtime"] = runtime in CRITICAL_STATES
    rollback = _state(model_data.get("rollback_state"))
    if rollback is not None:
        result["model_a_rollback"] = rollback != "clear"

    shadow_data = sources.get("shadow", {}).get("data") or {}
    attempts, paired = shadow_data.get("attempt_count"), shadow_data.get("paired_count")
    if isinstance(attempts, (int, float)) and isinstance(paired, (int, float)):
        result["shadow_pairing"] = attempts > 0 and paired <= PAIRED_WINDOW_CRITICAL_MAX

    # ⭐ 2026-09-07: k `unknown` přibyl `stale`. K-anonymizovaná karta hlásí
    # `pipeline_state = "stale"`, když ze zdroje neteče ANI JEDNOMU z pěti+
    # připojených účtů — to je porucha, ⛔ ne provozní drobnost.
    #
    # ⭐ 2026-09-07 (odpoledne): i tady se CGM vyhodnocuje **jako skupina**
    # (`policy.classify_ingest`) — ⛔ ne po jednom.
    # ⚠️ Řádek bez `source_key` (karta ho u části řádků neposílá) se ⛔ nepovažuje
    # za CGM ⇒ chová se jako dřív, tedy sám za sebe. To je fail-safe směr:
    # neznámý zdroj radši ohlásíme, než abychom ho tiše schovali do skupiny.
    #
    # ── 🔴 2026-09-18: TAHLE VĚTEV SE PRÁVĚ PROBUDILA ────────────────────────
    #
    # Do dneška ji umlčoval sám práh: pod k≥5 chodila karta
    # `/system/ingest-health` celá `suppressed` ⇒ `classify_ingest` neměl co
    # rozřadit ⇒ poplach z ní ⛔ NEMOHL vzniknout NIKDY (viz `policy.py`, blok
    # „TOK DAT ZE ZDROJŮ"). Sundáním prahu (rozhodnutí majitele — backend
    # `admin_dashboard_service.K_THRESHOLD`) karta začne posílat skutečné
    # stavy ⇒ větev ožívá.
    #
    # ⛔ A bez brzd by ožila ROVNOU JAKO SMRŠŤ: Libre mlčí od 7/2026 (majitel
    # je na Dexcomu) ⇒ `stale` ⇒ poplach každý cyklus, napořád. Přesně to
    # 7. 9. ráno posílalo „NEPŘITÉKAJÍ DATA — Libre, Health Connect" a přesně
    # kvůli tomu má `_apply_ingest_flow` PĚT BRZD.
    #
    # ⭐ ŘEŠENÍ: ⛔ nevymýšlet šesté pravidlo, ale ⭐ použít TÝŽ VZOR —
    # `watched=` (brzda č. 2 + západka č. 3 z `_apply_ingest_flow`).
    # Do `evaluate_sources` se proto předává `ingest_expected`; brzdy č. 1
    # (jen `stale`/`unknown`), č. 4 (jedna komponenta) a č. 5 (CGM jako
    # skupina) obstarává `classify_ingest` sám.
    #
    # ⚠️ `ingest_expected is None` (volání bez západky — starší testy, ruční
    # spuštění) znamená „neomezovat", stejně jako u obrazovky. V PROVOZU ji
    # `run_cycle` předává vždy.
    # 🪤 V PRVNÍM cyklu po startu je západka prázdná ⇒ tahle větev nevyhlásí
    # nic. ⛔ Není to díra: `_apply_ingest_flow` běží hned za ní nad platformní
    # sondou (která k-anonymitu nikdy neměla), západku naplní a poplach
    # vyhlásí sám. Od druhého cyklu mají obě cesty tutéž západku.
    ingest_data = sources.get("ingest", {}).get("data") or {}
    ingest_sources = ingest_data.get("sources")
    if isinstance(ingest_sources, list) and ingest_sources:
        verdict = classify_ingest(
            ((item.get("source_key"),
              _state(item.get("pipeline_state") or item.get("state")))
             for item in ingest_sources
             if isinstance(item, dict)),
            watched=ingest_expected,
        )
        result["ingest_pipeline"] = bool(verdict.alerting)

    # 2026-08: žije sběrač serverových chyb? Bez téhle kontroly by „telemetrie
    # umřela" a „nic se nerozbilo" vypadaly v dohledu úplně stejně.
    pipeline_state = _error_pipeline_state(sources)
    if pipeline_state is not None:
        # `disabled` je vědomé nastavení provozovatele, ne porucha — nehlásí se.
        result["error_telemetry"] = pipeline_state not in {"alive", "disabled"}

    # ⛔ Pacienti se sem UŽ NEVKLÁDAJÍ — jsou nahoře, PŘED infra komponentami
    # (viz docstring). Kdo je vrátí sem, odsune poplach o pacientovi za osm
    # infra webhooků s timeoutem 4 s na kanál.
    return result


def patient_definitions(sources: dict[str, dict]) -> dict[str, AlertDefinition]:
    """Texty poplachů pro pacienty viděné v tomhle cyklu (dynamické součásti).

    Vyrábí se z týchž dat jako ``evaluate_patients`` — aby zpráva nikdy
    nemluvila o jiném stavu, než na který se poplach spustil.
    """
    definitions: dict[str, AlertDefinition] = {}
    for patient in _patient_rows(sources):
        label = patient.get("label")
        if not isinstance(label, str):
            continue
        reasons = [r for r in (patient.get("reasons") or []) if isinstance(r, str)]
        named = reasons[:PATIENT_REASONS_IN_MESSAGE]
        listed = "; ".join(patient_reason_text(reason) for reason in named)
        rest = len(reasons) - len(named)
        if rest > 0:
            listed += f" a {rest} další"
        definitions[PATIENT_ALERT_PREFIX + label] = AlertDefinition(
            message=f"GlucoBite dohled: pacient {label} — {listed} — podívejte se do dohledu",
            reminder=(
                f"GlucoBite dohled: pacient {label} je pořád v problému "
                "(déle než {hours} h) — podívejte se do dohledu"
            ),
            # ⚠️ „už je to v pořádku" se týká SLEDOVÁNÍ, ne pacienta. O jeho
            # zdraví tohle nevypovídá nic a nesmí to tak znít.
            recovery=f"GlucoBite dohled: pacient {label} — sledování zase funguje",
            path="/patients",
        )
    return definitions


def _patient_rows(sources: dict[str, dict]) -> list[dict]:
    envelope = sources.get("patients") or {}
    if envelope.get("error_code") or envelope.get("state") in {"unknown", "stale"}:
        # Nečitelná odpověď = NEVÍME. Radši nic netvrdit než tvrdit „ok"
        # (a zároveň nevyhlašovat poplach na výpadek dohledu — ten hlásí
        # komponenta `backend`).
        return []
    data = envelope.get("data")
    if not isinstance(data, dict):
        return []
    patients = data.get("patients")
    return [item for item in patients if isinstance(item, dict)] if isinstance(patients, list) else []


def evaluate_patients(sources: dict[str, dict]) -> dict[str, bool]:
    """⭐ Per-pacientský poplach: „tomuhle člověku teď nefungují alarmy".

    Jedna komponenta na pacienta (ne na nález) — viz ``policy.PATIENT_ALERT_PREFIX``.
    Stavový stroj v :meth:`HAAlertWatcher.run_cycle` pak sám zajistí, že
    trvalý problém pošle JEDNU zprávu a pak už jen připomínky à N hodin.
    """
    result: dict[str, bool] = {}
    for patient in _patient_rows(sources):
        label = patient.get("label")
        state = patient.get("state")
        if not isinstance(label, str) or not isinstance(state, str):
            continue
        result[PATIENT_ALERT_PREFIX + label] = state in PATIENT_PAGING_STATES
    return result


def _error_pipeline_state(sources: dict[str, dict]) -> str | None:
    data = sources.get("errors", {}).get("data") or {}
    server = (data.get("channels") or {}).get("server") or {}
    state = (server.get("pipeline") or {}).get("state")
    return state if isinstance(state, str) else None


@dataclass(frozen=True)
class _ErrorSlice:
    """Jeden typ chyby z `/errors/top`: kolikrát + KDY NAPOSLED.

    ``last_seen`` je ``MAX(occurred_at)`` skupiny (`app_error_log_repo.aggregate`
    na backendu) — jediný FAKT o stáří, který máme. ``None`` = backend ho
    neposlal nebo se nedal přečíst ⇒ stáří NEVÍME a zpráva to musí přiznat.
    """

    events: int
    last_seen: datetime | None


def _parse_seen_at(value: object) -> datetime | None:
    """ISO razítko z backendu (`+00:00` i `Z`) → aware datetime, jinak None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _error_slices(sources: dict[str, dict]) -> dict[str, _ErrorSlice] | None:
    """Řez „podle typu chyby" → {klíč: (počet, naposledy)}. ``None`` = nedá se číst.

    Bere `channels.server.slices.kind` (serverové chyby) i celkový
    `slices.kind`, ale serverové klíče prefixuje, aby se `AttributeError`
    z backendu nesloučil s `AttributeError` z mobilu — jinak by se náraz
    jednoho schoval v šumu druhého.

    ⭐ 2026-09-19 (backlog „poplach hlásí starou chybu jako novou"): dřív se
    tady `last_seen` ZAHODIL a dál šel jen počet. Detektor pak o chybě věděl
    jen „je / není v minulém cyklu" — a to ⛔ NENÍ stáří. Backend řez ořezává
    na top 10 (`_ERRORS_TOP_N`) nad sedmidenním oknem: jak hlučnější chyby
    z okna vypadnou, vyleze do desítky chyba stará šest dní a detektor ji
    ohlásí jako „nový". Razítko se proto nese až do zprávy.
    """
    envelope = sources.get("errors") or {}
    if envelope.get("error_code") or envelope.get("state") in {"unknown", "stale"}:
        return None
    data = envelope.get("data")
    if not isinstance(data, dict):
        return None
    slices: dict[str, _ErrorSlice] = {}
    server_keys: set[str] = set()
    server_slices = ((data.get("channels") or {}).get("server") or {}).get("slices") or {}
    for item in (server_slices.get("kind") or []):
        key = _safe_error_key(item.get("key"))
        events = item.get("events")
        if key and isinstance(events, (int, float)):
            server_keys.add(key)
            slices["server:" + key] = _ErrorSlice(
                int(events), _parse_seen_at(item.get("last_seen"))
            )
    for item in (data.get("slices") or {}).get("kind") or []:
        key = _safe_error_key(item.get("key"))
        events = item.get("events")
        if not key or not isinstance(events, (int, float)):
            continue
        if key in server_keys:
            # Už započítáno v serverové větvi; celkový řez obsahuje obojí a
            # rozdíl by byl jen odhad — radši nevymýšlet číslo, které neznáme.
            continue
        slices[key] = _ErrorSlice(int(events), _parse_seen_at(item.get("last_seen")))
    return slices


#: Razítko dál v budoucnosti než tohle je nedůvěryhodné (rozjeté hodiny) —
#: pak radši „stáří neznámé" než „před 0 min". Stejná tolerance jako u
#: potvrzenek záloh (`backup_status._FUTURE_TOLERANCE_HOURS`).
_ERROR_SEEN_FUTURE_TOLERANCE = timedelta(hours=1)


def _error_age_label(last_seen: datetime | None, now: datetime) -> str:
    """Stáří posledního výskytu pro zprávu do HA — z FAKTU, ⛔ ne z odhadu.

    ❔ Bez razítka se ⛔ NESMÍ tvrdit „teď": vrací „stáří neznámé“. Jednotky
    se volí tak, aby šlo na první pohled rozeznat „před 12 min" od „před
    6 d" — přesně ten rozdíl, který poplach dřív zamlčel.
    """
    if last_seen is None:
        return "stáří neznámé"
    age = now - last_seen
    if age < -_ERROR_SEEN_FUTURE_TOLERANCE:
        return "stáří neznámé"
    minutes = max(0, int(age.total_seconds() // 60))
    if minutes < 60:
        return f"naposledy před {minutes} min"
    hours = minutes // 60
    if hours < 48:
        return f"naposledy před {hours} h"
    return f"naposledy před {hours // 24} d"


def _safe_error_key(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = _RE_ERROR_KEY.sub("", value).strip()
    return cleaned[:_ERROR_KEY_MAX] or None


async def post_webhook(url: str, payload: dict[str, str], timeout_seconds: float = 4.0) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    def send() -> None:
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                if not 200 <= response.status < 300:
                    raise OSError("webhook_status")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise OSError("webhook_unavailable") from None

    await asyncio.to_thread(send)


async def _default_ping(url: str, timeout_seconds: float = 4.0) -> None:
    """GET na dead-man endpoint externí služby (healthchecks.io a spol.).

    Nic neposílá a nic nečte — zajímá nás jen to, že požadavek prošel. Krátký
    timeout je záměr: dohled se kvůli hlídce nesmí zdržet.
    """

    def send() -> None:
        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                if not 200 <= response.status < 300:
                    raise OSError("ping_status")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise OSError("ping_unavailable") from None

    await asyncio.to_thread(send)


class HAAlertWatcher:
    def __init__(
        self,
        *,
        client: DashboardApiClient,
        admin_username: str,
        admin_password: str,
        webhook_url: str,
        dashboard_url: str,
        interval_seconds: float = 300,
        reminder_hours: float = 3,
        sender: Callable[[str, dict[str, str]], Awaitable[None]] = post_webhook,
        now: Callable[[], datetime] | None = None,
        secondary_webhook_url: str | None = None,
        deadman_ping_url: str | None = None,
        pinger: Callable[[str], Awaitable[None]] | None = None,
        backup_reader: Callable[[], dict[str, dict]] | None = None,
        announce_startup: bool = False,
    ) -> None:
        if not re.fullmatch(r"https?://[^\s]+", webhook_url):
            raise ValueError("invalid_webhook_url")
        for optional in (secondary_webhook_url, deadman_ping_url):
            if optional and not re.fullmatch(r"https?://[^\s]+", optional):
                raise ValueError("invalid_webhook_url")
        self._client = client
        self._username = admin_username
        self._password = admin_password
        self._webhook_url = webhook_url
        # ── NEZÁVISLÁ CESTA VEN (2026-08-31) ────────────────────────────────
        # ⛔ Home Assistant běží na TOMTÉŽ stroji jako backend i dohled. Když
        # stroj umře, zmizí zdroj poplachu i cesta ven současně — a ticho
        # vypadá úplně stejně jako klid. Proto dvě doplňky:
        #
        #  * `secondary_webhook_url` — druhý, MIMO tenhle stroj (ntfy.sh,
        #    Pushover, Telegram bot…). Posílá se do obou nezávisle; selhání
        #    jednoho neovlivní druhý.
        #  * `deadman_ping_url` — obrácená logika: dohled sám PINGUJE externí
        #    službu (healthchecks.io a spol.) po každém cyklu, ve kterém
        #    PROKAZATELNĚ přečetl backend. Když pingy přestanou chodit,
        #    zakřičí ta služba — tedy někdo, kdo nesdílí osud tohohle stroje.
        #
        # ⚠️ Ping se posílá JEN při úspěšném čtení (pozitivní detekce). Kdyby
        # se pingalo „vždycky, když se otočila smyčka", měli bychom přesně tu
        # chybu, kterou projekt už jednou platil u `record_success`.
        self._secondary_webhook_url = secondary_webhook_url or None
        self._deadman_ping_url = deadman_ping_url or None
        self._pinger = pinger or _default_ping
        # ── STAV ZÁLOH ZE SOUBORU (2026-09-02) ──────────────────────────────
        # Vrací `{"backup": {...}, "backup_nas": {...}}` z
        # `app.backup_status.snapshot`. ⛔ Nechodí přes backend schválně: jde
        # o soubory na hostu mountnuté read-only do tohohle kontejneru, takže
        # se o stavu záloh dozvíme i tehdy, když backend neodpovídá.
        # `None` = dohled o zálohách nic nezjišťuje (např. v testech).
        self._backup_reader = backup_reader
        self._dashboard_url = dashboard_url.rstrip("/")
        self._interval = max(1.0, interval_seconds)
        self._reminder_after = timedelta(hours=max(0.0, reminder_hours))
        self._reminder_hours_label = f"{max(0.0, reminder_hours):g}"
        self._sender = sender
        self._now = now or (lambda: datetime.now(PRAGUE))
        self._credentials: BackendCredentials | None = None
        self._critical: dict[str, bool] = {}
        self._last_sent_at: dict[str, datetime] = {}
        # 🔐 SECOPS18: kolik cyklů PO SOBĚ backend odmítl hlídače (401/403).
        self._auth_fail_cycles = 0
        self._shadow_snapshot: tuple[float, float] | None = None
        self._shadow_stall_cycles = 0
        self._shadow_stalled = False
        # ⭐ Zdroje, u kterých MÁME DŮVOD ČEKAT DATA (viz `_apply_ingest_flow`).
        # ⛔ Je to ZÁPADKA (jednou dovnitř, ven až restartem) schválně: bez ní
        # by zdroj, který je rozbitý dýl než okno „očekáváme", tiše vypadl
        # z hlídání — a stavový stroj by na to poslal zprávu o ZOTAVENÍ.
        # Poplach, který lže o vyléčení, je horší než žádný.
        self._ingest_expected: set[str] = set()
        # ── Stav dedup/cooldown pro notifikace o CHYBÁCH ────────────────────
        # `_error_baseline`  = kolik výskytů měl který typ chyby minulý cyklus
        # `_error_cycles`    = kolik cyklů už jsme viděli (učení na začátku)
        # `_error_alerted_at`= kdy naposled šel ven KTERÝ klíč (per-key cooldown)
        # `_error_pending`   = co čeká na odeslání, protože běží globální brzda
        #                      (nezahazuje se — jinak by se to už nikdy
        #                      nenahlásilo, klíč mezitím přestane být „nový")
        #                      hodnota = (důvod, razítko posledního výskytu)
        self._error_baseline: dict[str, int] = {}
        self._error_cycles = 0
        self._error_alerted_at: dict[str, datetime] = {}
        self._error_pending: dict[str, tuple[str, datetime | None]] = {}
        self._error_last_notice_at: datetime | None = None
        #: Texty pro dynamické (per-pacientské) komponenty tohohle cyklu.
        self._dynamic: dict[str, AlertDefinition] = {}
        # ── ⭐ ZPRÁVA PO SPUŠTĚNÍ (VM 16. 11. 2026, BACKLOG body 2 a 5) ──────
        # Stav „ohlášeno" žije jen v paměti (kontejner je `read_only`, /tmp je
        # tmpfs) ⇒ restart dohledu zapomene ohlášené poplachy a zpráva
        # o ZOTAVENÍ už nepřijde nikdy: správce opravil webhook nebo servisní
        # klíč, `restart dohled` — a ticho. Ticho po opravě vypadá stejně jako
        # ticho rozbitého kanálu.
        # ⇒ Po spuštění pošle hlídač ⭐ JEDNU zprávu, a to až v prvním cyklu,
        # kdy ⭐ PROKAZATELNĚ přečetl backend (`_cteni_prokazane`): „běží,
        # vidí data, aktivní poplachy: …". Nedoručeno ⇒ zkusí se v příštím
        # cyklu (pravidlo SECOPS04). ⛔ Nic jiného se tím nemění: poplachy
        # a zotavení chodí dál stavovým strojem, tahle zpráva jde POSLEDNÍ.
        # Proč ne ukládat stav na disk: dohled nemá kam zapisovat (⛔ read-only
        # kontejner — to je bezpečnostní vlastnost, ne nedodělek) a uložený
        # stav by po `up -d` (nový kontejner) stejně zmizel.
        # `False` = výchozí kvůli testům, které měří přesný počet zpráv;
        # ⭐ v provozu ho zapíná `app.main._build_alert_watcher`.
        self._startup_pending = bool(announce_startup)
        # 🔐 Fakt z posledního cyklu pro `/ready` a `/health`:
        # ``ok`` | ``unauthenticated`` (401/403) | ``unreachable`` (backend
        # neodpověděl, VM-56-1) | ``unknown`` (❔ neověřeno).
        self._backend_auth = "unknown"

    @property
    def backend_auth(self) -> str:
        """Přihlásil se hlídač v posledním cyklu k backendu a smí číst?

        ⭐ VM 16. 11. 2026 (BACKLOG bod 5): `/ready` hlásil ``ready … armed``
        i když backend hlídači vracel 401 (špatný servisní klíč) — `armed`
        říká jen „hlídač se postavil". Tohle pole říká, jestli VIDÍ.
        """
        return self._backend_auth

    @property
    def has_secondary_channel(self) -> bool:
        """Vidí TENHLE běžící kontejner sekundární webhook secret?

        ⭐ 2026-09-01: dřív k tomu nebyl žádný veřejný přístup zvenčí —
        dashboard neuměl ukázat, jestli je kanál vůbec vidět, natož jestli
        to sedí s tím, co si operátor myslí, že na hostu nastavil. Používá
        `/system` (`app.main.alerting_channels`).
        """
        return self._secondary_webhook_url is not None

    @property
    def has_deadman_ping(self) -> bool:
        """Vidí TENHLE běžící kontejner deadman-ping secret? Viz ``has_secondary_channel``."""
        return self._deadman_ping_url is not None

    def _fetch_sources(self) -> dict[str, dict]:
        """Přihlásit se (je-li potřeba) a přečíst všechny zdroje.

        ⭐ VM 16. 11. 2026 (BACKLOG „Nálezy z auditu serveru ve VM“ bod 3):
        hlídač držel access token přes výpadek backendu. Když token mezitím
        přestal platit (vypršel / nový `JWT_SECRET_KEY`), první cyklus po
        návratu dostal 401 na VŠECH zdrojích, token zahodil a znovu se
        přihlásil až o cyklus (5 min) později. ⇒ Teď: 401/403 nad ⭐ PŘEVZATÝM
        tokenem = token zahodit a ⭐ hned v tomtéž cyklu se jednou přihlásit
        znovu. ⛔ Nad čerstvým přihlášením se ⛔ neopakuje nic — to je skutečné
        odmítnutí (špatný servisní klíč / účet hlídače) a počítá se do
        `WATCHER_AUTH_CYCLES` stejně jako dřív (⛔ poplach se neztiší).
        """
        reused = self._credentials is not None
        sources = self._read_all()
        if reused and _auth_odmitnuto(sources):
            LOGGER.info("alert_watcher.relogin_after_auth_error")
            self._credentials = None
            sources = self._read_all()
        if _auth_odmitnuto(sources):
            self._credentials = None
        return sources

    def _read_all(self) -> dict[str, dict]:
        if self._credentials is None:
            self._credentials = self._client.login(self._username, self._password)
        token = self._credentials.access_token
        return {
            "overview": self._client.get("/overview", token),
            "system": self._client.get("/system", token),
            "models": self._client.get("/models", token),
            "ingest": self._client.get("/system/ingest-health", token),
            "model_a": self._client.get("/model-a/status", token),
            "shadow": self._client.get("/model-a/shadow", token, window="7d"),
            # 2026-08: telemetrie chyb (mobil + server). Okno 7d schválně —
            # kratší by u řídkých chyb skákalo, delší by rozmělnilo náraz.
            "errors": self._client.get("/errors/top", token, window="7d"),
            # ⭐ 2026-08-31: per-pacientský provozní stav. Jde přes
            # `get_patient_ops`, protože ten má fail-closed kontrolu soukromí —
            # obyčejné `.get()` by řez propustilo nezkontrolovaný.
            "patients": self._client.get_patient_ops(token),
            # ⚖️🔴 2026-09-22: kohortní stav souhlasů. ⛔ Jdou odsud ⛔ jen
            # POČTY — `api_client._assert_aggregate_anonymous` by cokoli
            # s identifikátorem osoby stejně zahodil (⇒ ❔ `unknown`,
            # ⛔ ne poplach).
            "accounts": self._client.get("/accounts-consents", token),
        }

    def _definition(self, component: str) -> AlertDefinition | None:
        """Statická definice, nebo ta dynamická (per pacient) z tohohle cyklu.

        ``None`` = komponentu neumíme popsat → zpráva se NEPOSÍLÁ. To nastane
        jen u pacienta, který mezitím z řezu zmizel; poslat „neznámý poplach"
        bez textu by bylo horší než mlčet o už neexistujícím nálezu.

        ⭐ 2026-09-07: DYNAMICKÁ definice má PŘEDNOST před statickou. Pacienti
        ve ``ALERTS`` nejsou, takže se pro ně nic nemění; ``ingest_pipeline``
        tam ale je, a bez téhle přednosti by zpráva nikdy neřekla, KTERÝ zdroj
        neteče („Oura" vs. obecné „nepřitékají data" je rozdíl mezi zprávou,
        podle které se dá jednat, a zprávou, kterou musíš teprve vyšetřit).
        Když se dynamická definice ten cyklus nepostavila (typicky při
        zotavení), spadne se zpátky na statický text.
        """
        return self._dynamic.get(component) or ALERTS.get(component)

    def _payload(self, component: str, severity: str, now: datetime) -> dict[str, str] | None:
        definition = self._definition(component)
        if definition is None:
            return None
        if severity == "recovery" and definition.recovery:
            return {
                "severity": severity,
                "component": component,
                "message": definition.recovery,
                "url": self._dashboard_url + definition.path,
                "at": now.astimezone(PRAGUE).isoformat(timespec="seconds"),
            }
        message = definition.message if severity == "critical" else definition.message.replace(
            " není zdravý", " je zase zdravý"
        ).replace(
            " neběží", " zase běží"
        ).replace(
            " neběží správně", " zase běží správně"
        ).replace(
            " je po rollbacku", " už není po rollbacku"
        ).replace(
            " přestal párovat", " zase páruje"
        ).replace(
            " je neznámá", " je zase v pořádku"
        )
        if severity == "reminder":
            message = definition.reminder.format(hours=self._reminder_hours_label)
        return {
            "severity": severity,
            "component": component,
            "message": message,
            "url": self._dashboard_url + definition.path,
            "at": now.astimezone(PRAGUE).isoformat(timespec="seconds"),
        }

    def _apply_ingest_flow(
        self, sources: dict[str, dict], observed: dict[str, bool]
    ) -> None:
        """⭐ „Nepřitékají data ze zdroje" — poplach, který 1.–4. 9. chyběl.

        Čte **platformní sondu** ``/system → data.ingest``
        (``admin_dashboard_service._ingest_freshness``). Ta k-anonymitu nemá
        a při výpadku Oury měla jako jediná pravdu — jenže ji nikdo nečetl
        ani nevykresloval. Karta ``/system/ingest-health`` (kterou hlídač četl)
        byla pod k≥5 celá ``suppressed``, takže z ní poplach ⛔ nemohl vzniknout.

        ⭐ 2026-09-18: práh je sundaný, takže ta karta poplach vyhlásit UMÍ —
        ⛔ ale jen se STEJNOU západkou, jakou používá tahle metoda
        (``evaluate_sources(..., ingest_expected=…)``). ⇒ Obě cesty sdílejí
        obě pravidla: `classify_ingest` i „očekávané zdroje".

        ── ⚠️ PĚT BRZD PROTI ZAHLCENÍ ──────────────────────────────────────
        1. **Jen `stale`/`unknown`.** ``degraded`` (data stárnou) je ranní
           pohled, ⛔ ne buzení.
        2. **Jen očekávané zdroje.** Zdroj, ze kterého v posledních
           ``INGEST_EXPECTED_WITHIN_DAYS`` dnech nic nepřiteklo, se nehlídá —
           majitel je od 7/2026 na Dexcomu, takže Libre je měsíce zastaralé
           a bez tohohle by poplach zvonil nepřetržitě.
        3. **Západka.** Jednou očekávaný zdroj zůstane očekávaný (viz
           ``_ingest_expected``), aby trvalá porucha nevypadla z hlídání
           a nevyrobila falešné „zase to teče".
        4. **Jedna komponenta pro všechny zdroje** — ⛔ ne jedna na zdroj.
           Stavový stroj tak pošle JEDNU zprávu a pak jen připomínky.
        5. ⭐⭐ **CGM se hlídá JAKO SKUPINA** (2026-09-07 odpoledne,
           ``policy.classify_ingest``). ⛔ Brzda č. 2 sama nestačila: Libre
           přestalo téct teprve před 10,6 dne ⇒ do okna 30 dní spadlo a ráno
           kvůli němu zvonil poplach, i když Dexcom tekl 2 minuty zpátky.
           ⭐ Otázka není „teče Libre?", ale ⭐⭐ „vím, kolik mám cukru?".
           ⇒ Ven se jde, až když ⛔ **žádný** CGM zdroj nemá čerstvá data;
           „jeden ze dvou mlčí" je ⚠️ **tichá poznámka na obrazovce**
           (``policy.ingest_group_summary`` na `/system`), ⛔ ne notifikace.

        ⛔ Pořadí front (pacient → infra → zálohy) se tím nemění: klíč
        ``ingest_pipeline`` je v ``observed`` už z ``evaluate_sources``,
        takže se jen přepíše hodnota, ⛔ ne pozice.
        """
        system_data = sources.get("system", {}).get("data") or {}
        probe = system_data.get("ingest")
        if not isinstance(probe, list) or not probe:
            return  # starší backend / nečitelná odpověď → ⛔ netvrdíme nic

        rows: list[tuple[str, str | None]] = []
        # ⚪ Zdroje, které se v TOMHLE cyklu ukázaly jako „nikdo nemá" a
        # přitom byly v západce (= dřív jsme na ně čekali).
        dropped_expectation: list[str] = []
        for item in probe:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if not isinstance(key, str) or not key:
                continue
            state = _state(item.get("state"))
            age = item.get("age_seconds")
            if state == INGEST_NOT_CONFIGURED:
                # ⭐ 2026-09-09 (rozbor D-09): ⚪ „nikdo ho nemá" ⛔ NESYTÍ
                # západku „očekávané zdroje" — ani když je věk dat v okně
                # 30 dní (odpojený prsten nechá data v DB). A když už
                # v západce byl, ⭐ vypadne: kdo Ouru odpojil, na toho se
                # nečeká — a kdyby ji za měsíc připojil znovu, západku zase
                # nasytí věk čerstvých dat. ⛔ Tohle je JEDINÁ cesta ze
                # západky ven kromě restartu; je vázaná na explicitní stav
                # z backendu, ⛔ ne na věk dat (ten by pustil ven i poruchu).
                if key in self._ingest_expected:
                    self._ingest_expected.discard(key)
                    dropped_expectation.append(key)
            elif (
                isinstance(age, (int, float))
                and not isinstance(age, bool)
                and age <= INGEST_EXPECTED_WITHIN_SECONDS
            ):
                self._ingest_expected.add(key)
            rows.append((key, state))

        # ⭐ Rozřazení dělá `policy.classify_ingest` — TÁŽ funkce, ze které si
        # obrazovka `/system` staví skupinový verdikt. ⛔ Dvě cesty by se mohly
        # rozejít a panel by tvrdil „glykémie teče", zatímco by chodily zprávy
        # „NEPŘITÉKAJÍ DATA".
        verdict = classify_ingest(rows, watched=self._ingest_expected)
        offenders = list(verdict.alerting)

        # ⛔ `or`: karta `/system/ingest-health` (`evaluate_sources`) smí poplach
        # vyhlásit sama; tahle sonda ho jen umí vyhlásit i tam, kde ta karta
        # mlčí. ⛔ Nikdy ho neruší.
        # ⚠️ 2026-09-18: od sundání prahu ta karta v provozu opravdu mlčí jen
        # tehdy, když nemá co říct — ⛔ ne proto, že by byla `suppressed`.
        observed["ingest_pipeline"] = bool(observed.get("ingest_pipeline")) or bool(
            offenders
        )
        if not offenders:
            # ⚠️ Sem to spadne i v situaci „Dexcom teče, Libre 255 h mlčí".
            # ⭐ To je ZÁMĚR: pacient je v bezpečí, ⛔ jen přišel o zálohu ⇒
            # patří to na obrazovku (`policy.ingest_group_summary`), ⛔ ne do
            # notifikace. ⛔ Nedělej z toho `severity: "warning"` webhook —
            # poplach, který chodí pořád, se přestane číst.
            if dropped_expectation and self._critical.get("ingest_pipeline"):
                # ⚪ Poplach běžel a zdroj mezitím přestal být očekávaný (někdo
                # ho odpojil). Stavový stroj pošle „zotavení" — ⛔ ale text
                # „data zase přitékají" by LHAL: nic nepřiteklo, jen se
                # přestalo čekat. ⭐ Poctivá věta místo statické.
                statika = ALERTS["ingest_pipeline"]
                self._dynamic["ingest_pipeline"] = AlertDefinition(
                    message=statika.message,
                    reminder=statika.reminder,
                    path=statika.path,
                    recovery=(
                        "GlucoBite dohled: poplach o toku dat končí — "
                        f"{ingest_source_list(dropped_expectation)} už nikdo "
                        "nepoužívá (zdroj odpojen), ⛔ data nepřitekla"
                    ),
                )
            return
        listed = _listed(offenders)
        # ⌚ 2026-09-23 (`GB-CIQ-FRESH`): když je mezi viníky Garmin, řekni
        # KTERÁ metrika nechodí — „Garmin (tep, SpO₂)". Bez toho by majitel
        # koukal na hodinky, které kroky posílají dál, a hledal poruchu jinde.
        # ⭐ Táž funkce jako na obrazovce (`policy.garmin_metric_summary`).
        if "garmin" in offenders:
            garmin_row = next(
                (item for item in probe if isinstance(item, dict) and item.get("key") == "garmin"),
                None,
            )
            souhrn = garmin_metric_summary(garmin_row)
            if souhrn["stale"]:
                listed += f" (Garmin: nechodí {souhrn['stale_label']})"
        # ⭐ Když mlčí VŠECHNY CGM zdroje, zpráva to musí říct rovnou: rozdíl
        # mezi „nepřitékají data" a „nevím, kolik mám cukru" je rozdíl mezi
        # ranní opravou a nočním zásahem.
        # ⛔ CGM a ostatní zdroje se ve zprávě NEMÍCHAJÍ do jedné závorky:
        # „mlčí VŠECHNY CGM zdroje (Dexcom, Libre, Oura)" by tvrdilo, že Oura
        # je CGM. ⚠️ Nepřesnost ve větě, kterou čteš ve tři ráno, je chyba.
        cgm_down = [key for key in offenders if key in CGM_INGEST_SOURCES]
        others = [key for key in offenders if key not in CGM_INGEST_SOURCES]
        glucose_dead = verdict.glucose_flowing is False and bool(cgm_down)
        if glucose_dead:
            jadro = (
                "NEPŘITÉKÁ GLYKÉMIE — mlčí VŠECHNY CGM zdroje "
                f"({ingest_source_list(cgm_down)})"
            )
            if others:
                jadro += f", mlčí i {_listed(others)}"
        self._dynamic["ingest_pipeline"] = AlertDefinition(
            message=(
                f"GlucoBite dohled: {jadro} — podívejte se do dohledu"
                if glucose_dead
                else f"GlucoBite dohled: NEPŘITÉKAJÍ DATA — {listed} — podívejte se do dohledu"
            ),
            reminder=(
                "GlucoBite dohled: glykémie pořád nepřitéká "
                f"({ingest_source_list(cgm_down)}, "
                "déle než {hours} h) — podívejte se do dohledu"
                if glucose_dead
                else f"GlucoBite dohled: data pořád nepřitékají ({listed}, "
                "déle než {hours} h) — podívejte se do dohledu"
            ),
            # ⛔ Zotavení se z dynamické definice nebere: až zdroje zase
            # potečou, žádný `offender` nebude a definice se ten cyklus
            # nepostaví — spadne se na statický text z `ALERTS`.
            path="/system",
        )

    def _apply_consent_collection(
        self, sources: dict[str, dict], observed: dict[str, bool]
    ) -> None:
        """⚖️🔴 „Sbíráme bez doloženého souhlasu" — poplach, který 22. 9. chyběl.

        Čte `/accounts-consents` → ``data.sber_bez_souhlasu``
        (``backend/services/reconsent_potreba.prehled_pro_dohled``).

        ── ⭐ POZITIVNÍ DETEKCE, TŘI STAVY ──────────────────────────────────
        ⛔ Poplach se vyhlásí ⛔ **jen z čísla, které se opravdu spočítalo**:

          ✅ ``sbira_bez_souhlasu > 0``  ⇒ poplach (⭐ doložený stav)
          ✅ ``== 0`` a ``nevime == 0``  ⇒ klid / zotavení (⭐ taky doložený)
          ❔ ``== 0``, ale ``nevime`` > 0 / chybí ⇒ ⛔ NIC (V5-D, UX06)
          ❔ ``None`` / pole chybí / nečitelná odpověď ⇒ ⛔ **NIC**

        ⛔⛔ TO TŘETÍ JE TU TO PODSTATNÉ, a ⛔ není to opatrnost:
        ``prehled_pro_dohled`` vrací ❔ ``None`` mimo jiné tehdy, když
        ⛔ **neodpověděla databáze**. Kdyby se ❔ počítalo jako poplach,
        vyrobil by každý výpadek DB zprávu ⛔ *„sbíráme bez souhlasu"* — tedy
        obvinění z porušení souhlasů, které by bylo ⛔ jen o tom, že se dohled
        nemohl zeptat. ⭐ Ze všech falešných poplachů je zrovna tenhle
        nejdražší: posílá člověka řešit **právní** problém, který neexistuje.
        🪤 A obráceně: kdyby se ❔ počítalo jako nula, přišla by zpráva
        o **ZOTAVENÍ** — ⛔ poplach, který lže o vyléčení, je horší než žádný.
        ⇒ Proto se u ❔ klíč do ``observed`` ⛔ **nevkládá vůbec**: stavový
        stroj si u něj podrží starou hodnotu a ⛔ neřekne ani ⇗, ani ⇘.

        ⚠️ ``suppressed`` (návrat prahu k≥5) sem spadne jako ❔ — a je to
        ⭐ správně: pod prahem backend počty lidí ⛔ neposílá.
        🪤 Přesně tahle past umlčela `ingest_pipeline` až do 18. 9. ⇒ kdyby
        se práh vracel, ⛔ tohle číslo potřebuje vlastní cestu ven.

        ── ⛔ POŘADÍ ────────────────────────────────────────────────────────
        ⭐ Volá se **až za** `_apply_ingest_flow`, takže klíč přistane na
        konci infra fronty — ⛔ před zálohami, ⛔ ale za vším, co je urgentní.
        ⚖️ Chybějící doklad o souhlasu ⛔ není mlčící noční alarm.
        """
        envelope = sources.get("accounts") or {}
        if envelope.get("error_code") or envelope.get("state") in {
            "unknown",
            "stale",
            "suppressed",
        }:
            return  # ❔ nečitelné ⇒ ⛔ netvrdíme nic
        data = envelope.get("data")
        if not isinstance(data, dict):
            return
        prehled = data.get("sber_bez_souhlasu")
        if not isinstance(prehled, dict):
            return  # ❔ starší backend to pole neposílá ⇒ ⛔ nic
        pocet = prehled.get("sbira_bez_souhlasu")
        # ⚠️ ``bool`` je podtyp ``int`` ⇒ ⛔ musí se vyloučit zvlášť, jinak by
        # z ``True`` vzniklo „1 účet" (táž past jako v `stari_potvrzenky`).
        if not isinstance(pocet, (int, float)) or isinstance(pocet, bool):
            return  # ❔ včetně `None` ⇒ ⛔ ani poplach, ⛔ ani zotavení
        pocet = int(pocet)
        if pocet <= 0:
            # ⭐ V5-D (UX06, 26. 9. 2026): nula ⭐ PROKÁZANÝCH ⛔ není „vše
            # v pořádku", když u části účtů ❔ nevíme (``nevime > 0``, nebo
            # číslo chybí). Dřív tu padlo `False` ⇒ ⛔ zpráva o ZOTAVENÍ nad
            # účty, o kterých dohled neví nic. ⇒ Zotavení jen z doložené
            # nuly v OBOU číslech; jinak se klíč ⛔ nevkládá (drží se stav).
            nevime = prehled.get("nevime")
            if (
                not isinstance(nevime, (int, float))
                or isinstance(nevime, bool)
                or nevime != 0
            ):
                return
            observed[CONSENT_COLLECTION_COMPONENT] = False
            # ⭐ Zotavení si vezme statický `recovery` z `ALERTS` (⛔ dynamická
            # definice se ten cyklus nepostaví) — ⭐ týž vzor jako u záloh.
            return
        observed[CONSENT_COLLECTION_COMPONENT] = True

        # ⭐ Rozpad podle důvodu do zprávy: ⭐ „odvolal" a „chybí záznam" jsou
        # ⛔ dvě různé věci a vedou k ⛔ dvěma různým krokům.
        #   ⭐ odvolal      ⇒ člověk řekl NE a přesto se sbírá — ⚖️ to je
        #                     porušení jeho vůle, ⛔ ne technická drobnost.
        #   ⭐ chybí záznam ⇒ tichá porucha (obnova zálohy, ruční zásah v DB).
        casti: list[str] = []
        for klic, popis in (
            ("odvolano", "odvolaný souhlas"),
            ("chybi", "chybí záznam o souhlasu"),
        ):
            hodnota = prehled.get(klic)
            if (
                isinstance(hodnota, (int, float))
                and not isinstance(hodnota, bool)
                and hodnota > 0
            ):
                casti.append(f"{int(hodnota)}× {popis}")
        rozpad = f" ({', '.join(casti)})" if casti else ""
        statika = ALERTS[CONSENT_COLLECTION_COMPONENT]
        self._dynamic[CONSENT_COLLECTION_COMPONENT] = AlertDefinition(
            message=(
                f"GlucoBite dohled: ⚖️ {pocet_uctu_cesky(pocet)} BEZ "
                f"DOLOŽENÉHO SOUHLASU{rozpad} — sběr záměrně běží dál "
                "(kvůli alarmům), ⛔ ale doklad chybí. Appka požádá "
                "o obnovení; podívejte se do dohledu"
            ),
            reminder=statika.reminder,
            path=statika.path,
            recovery=statika.recovery,
        )

    def _apply_app_outdated(self, sources: dict[str, dict], observed: dict[str, bool]) -> None:
        """📱 „Pacient P-xxxx má starší APK a potřebuje novou" (2026-09-24).

        🗣️ Majitel: *„HA upozornění, že NĚKDO z pacientů používá starší APK
        než je nové — i s informací, zda je APK kompletně kompatibilní, nebo
        to chce poslat novou verzi danému uživateli, protože distribuce je
        teď jedině takhle."*

        Čte per-pacientský řez (``patients`` → ``p.app.version``) a z ``system``
        → ``data.backend.latest_app_version`` (⭐ totéž číslo, které server
        říká telefonu). Verdikt dělá ``versions.app_update_verdict`` — ⛔ tady
        se nic nepřepočítává, aby obrazovka a poplach nemohly říct každý
        něco jiného.

        ── ⭐ ČTYŘI STAVY → CO SE POŠLE ─────────────────────────────────────
          🔴 starší, potřebuje novou  ⇒ ``observed[...] = True``  (poplach, JEDNOU)
          ⚠️ starší, ale stačí        ⇒ ``observed[...] = False`` (klid / zotavení)
          ✅ má aktuální              ⇒ ``observed[...] = False`` (klid / zotavení)
          ❔ nevíme                   ⇒ ⛔ klíč se NEVKLÁDÁ — ani poplach, ani
                                        zotavení; stavový stroj drží starou hodnotu

        ⛔⛔ To poslední je to podstatné: ❔ přijde i tehdy, když backend
        ``latest_app_version`` neposlal (starší build, výpadek ``/system``).
        Kdyby se ❔ počítalo jako „v pořádku", vyrobil by každý výpadek
        zprávu o ZOTAVENÍ nad pacientem, který pořád má starou APK.

        ── ⛔ NEPŘIPOMÍNÁ ──────────────────────────────────────────────────
        Komponenty ``apk_outdated:*`` jsou v ``policy.bez_pripominky``:
        zpráva jde ⭐ jednou při vzniku stavu a pak už jen zotavení, až
        heartbeat přinese novou verzi. ⛔ Ne „denně dokola" — poslat APK
        je věc, kterou majitel udělá, až se k tomu dostane, a stav je
        trvale vidět na ``/patients``.

        ⚖️ Ve zprávě je ⛔ jen pseudonym ``P-xxxx`` (``api_client.get_patient_ops``
        fail-closed odmítne cokoli, co vypadá jako e-mail) a čísla verzí.
        """
        system = sources.get("system") or {}
        latest = latest_app_version_from_system(system)
        if latest is None:
            return  # ❔ backend neřekl, co je nejnovější ⇒ ⛔ netvrdíme nic
        url_set = app_update_url_set_from_system(system)
        latest_core = semver_core(latest) or latest
        for patient in _patient_rows(sources):
            label = patient.get("label")
            if not isinstance(label, str):
                continue
            app = patient.get("app")
            version = app.get("version") if isinstance(app, dict) else None
            verdict = app_update_verdict(version, latest)
            if verdict["verdict"] == "unknown":
                continue  # ❔ ⇒ ⛔ ani poplach, ⛔ ani zotavení
            component = APK_OUTDATED_PREFIX + label
            observed[component] = bool(verdict["needs_update"])
            core = semver_core(version) or str(version)
            if url_set:
                distribuce = (
                    "odkaz ke stažení je nastavený, appka mu ho nabídne sama — "
                    "kdyby si ji nestáhl, pošlete mu APK"
                )
            else:
                distribuce = "distribuce je ruční, pošlete mu APK"
            # V3-OPRAVY (26. 9. 2026, V3-REVIZE L6): u ⛔ „známé závady"
            # (`VERDICT_KNOWN_ISSUE` — alarmy / sběr dat můžou stát bez
            # varování) ⛔ NE slabé „funguje jen s omezeními". Řádek matice
            # se čte stejně jako v `app_update_verdict` (jádro semveru).
            entry = APP_COMPATIBILITY.get(core) or {}
            if entry.get("verdict") == VERDICT_KNOWN_ISSUE:
                stav = (
                    f"⛔ známá závada — na {core} můžou bez varování stát alarmy "
                    "nebo sběr dat (co přesně, viz kompatibilita na dohledu), "
                    "pošlete novou APK co nejdřív"
                )
            else:
                stav = (
                    f"{core} funguje jen s omezeními (viz kompatibilita na dohledu)"
                )
            message = (
                f"GlucoBite dohled: 📱 pacient {label} má APK {core}, aktuální je "
                f"{latest_core} — {stav}. ⭐ {distribuce}"
            )
            self._dynamic[component] = AlertDefinition(
                message=message,
                # ⛔ Připomínka se u téhle komponenty NIKDY neposílá
                # (`policy.bez_pripominky`); text je tu jen proto, že ho
                # `AlertDefinition` vyžaduje — a kdyby se někdy poslal, ať
                # aspoň říká totéž co první zpráva.
                reminder=message,
                path="/patients",
                # ⚠️ Zotavení mluví o APK, ⛔ ne o pacientovi („je zase v
                # pořádku" by znělo jako věta o jeho zdraví).
                recovery=(
                    f"GlucoBite dohled: 📱 pacient {label} už má APK {core}, "
                    "kterou není potřeba měnit"
                ),
            )

    def _apply_shadow_stall(self, sources: dict[str, dict], observed: dict[str, bool]) -> None:
        """Detekce „shadow přestal párovat".

        ── PŘEPSÁNO 2026-08-26 ─────────────────────────────────────────────
        Původní verze byla **derivace kumulativního čítače přes 7denní okno,
        vzorkovaná po 5 minutách**: poplach padl, když ve dvou cyklech po sobě
        `attempt_count` rostl a `paired_count` ne.

        Tři vady, které to mělo:

        1. **Blikalo to i ve zdravém stavu.** Backendový shadow tik a
           alertovací cyklus jsou dva NEZÁVISLÉ pětiminutové scheduler y.
           Stačí jitter a dva alertovací cykly po sobě nechytí ani jeden fill
           tik → falešný „přestal párovat", další cyklus → „zase páruje".
           25. 8. takhle přišlo šest zpráv za odpoledne. **Poplach, kterému se
           přestane věřit, je horší než žádný.**
        2. **Falešně negativní větev.** Když `paired_count` v rolling okně
           KLESL (řádky vypadly zadem), detektor to bral jako „posun okna",
           vynuloval čítač a poplach UMLČEL. Jenže klesající počet spárovaných
           je přesně to, co se má hlásit — porušovalo to pravidlo pozitivní
           detekce.
        3. **Nic neřeklo o závažnosti.** Z „přestal párovat" nepoznáš, jestli
           chybí jeden řádek, nebo dvacet hodin dat.

        Nově se hlídá **STAV, ne derivace**: podíl spárovaných z pokusů, které
        už měly mít label. Prahy jsou v `policy.py`.

        ⚠️ Latence párování je ~30 min (label je CGM v `decision_at + 30`),
        takže se čerstvé pokusy ZÁMĚRNĚ nezapočítávají — jinak by detektor
        hlásil poruchu z principu. To řeší `eligible_attempt_count`, který
        backend počítá jen z pokusů starších než horizont.
        """
        data = sources.get("shadow", {}).get("data") or {}
        eligible = data.get("eligible_attempt_count")
        paired = data.get("paired_count")
        if not isinstance(eligible, (int, float)) or not isinstance(
            paired, (int, float)
        ):
            return
        # Málo dat = nerozhodujeme. Po restartu nebo na čerstvé instalaci by
        # poměr z hrstky řádků skákal a budil bez důvodu.
        if eligible < SHADOW_MIN_ELIGIBLE:
            self._shadow_stall_cycles = 0
            self._shadow_stalled = False
            observed["shadow_pairing"] = observed.get("shadow_pairing", False)
            return

        ratio = float(paired) / float(eligible)
        # Hystereze: poplach se rozsvítí pod dolním prahem, zhasne až NAD
        # horním. Bez ní by hodnota kmitající kolem prahu vyrobila přesně to
        # blikání, kvůli kterému se to přepisuje.
        if ratio < SHADOW_PAIRED_RATIO_MIN:
            self._shadow_stall_cycles += 1
            if self._shadow_stall_cycles >= SHADOW_STALL_CYCLES:
                self._shadow_stalled = True
        elif ratio >= SHADOW_PAIRED_RATIO_CLEAR:
            self._shadow_stall_cycles = 0
            self._shadow_stalled = False
        # Mezi prahy: stav se NEMĚNÍ (to je ta hystereze).

        observed["shadow_pairing"] = (
            observed.get("shadow_pairing", False) or self._shadow_stalled
        )

    def _apply_backup_files(self, observed: dict[str, bool]) -> None:
        """⭐ Stav záloh přečtený PŘÍMO ZE SOUBORU (hlavní záloha + kopie na NAS).

        ── PROČ ZE SOUBORU A NE Z BACKENDU ─────────────────────────────────
        `evaluate_sources` umí `backup` číst z odpovědi backendu, jenže
        backend to pole do projekce pro dohled neposílá (podrobně u té větve
        výš) — poplach byl od 26. 8. mrtvý. A `nas_copy_status.json`
        (druhá kopie na NAS) nezná backend vůbec. Read-only bind-mount je
        tedy nejkratší cesta, jak obojí oživit ⛔ bez rebuildu produkce.

        ── ⛔ POŘADÍ: TOHLE SE VOLÁ AŽ ÚPLNĚ NAKONEC ────────────────────────
        `observed` je slovník a Python drží pořadí vkládání — a `run_cycle`
        v tom pořadí posílá webhooky, každý s timeoutem až 4 s na kanál.
        ⛔ Poplach o záloze proto NESMÍ stát před poplachem o pacientovi:
        nezkopírovaná záloha může počkat, nefungující noční hypo alarm ne.
        ⭐ Od 2026-09-02 vkládá `evaluate_sources` pacienty jako **PRVNÍ**
        (dřív poslední) a infra až za ně; tahle metoda se pořád musí volat
        **až po ní**, aby `backup` / `backup_nas` / `server_backup` skončily
        na konci fronty. ⛔ Nepřesouvat výš — ⭐ celé pořadí (pacient → infra
        → zálohy) hlídá `tests/test_alert_order_2026_09_02.py`.

        ── ⛔ TŘI STAVY ────────────────────────────────────────────────────
        `unknown` (soubor není / nejde přečíst / nedává smysl) se ZÁMĚRNĚ
        NEHLÁSÍ. Vidět musí být — na `/system` má vlastní ❔ stav — ale budit
        kvůli „nevím" by naučilo majitele poplachy ignorovat. Rozdíl proti
        `alert-deadman-ping-url` je ten, že tam se nedalo poznat vůbec nic;
        tady to obrazovka přizná nahlas.

        ⭐ JEDINÁ VÝJIMKA (2026-09-10): ⏳ `stale` u komponent ve
        ``WAKE_ON_STALE_UNKNOWN``. „Důkaz jsme měli a přestali ho dostávat" je
        ⭐ ZMĚNA, ⛔ ne trvalé ticho — a musí se ozvat, jinak by porucha zápisu
        potvrzenky umlčela i hlídání. ⚠️ Zpráva pak ale ⛔ netvrdí „NEPROBĚHLA",
        ⭐ nýbrž „NEVÍME, jestli proběhla" (viz ``nas_copy_definition``).
        """
        if self._backup_reader is None:
            return
        try:
            snapshot = self._backup_reader()
        except Exception:
            # ⛔ Čtení souboru nesmí shodit celý cyklus — jinak by rozbitý
            # mount umlčel i poplachy o pacientech.
            LOGGER.warning("alert_watcher.backup_read_failed")
            return
        if not isinstance(snapshot, dict):
            return
        # ⛔ POŘADÍ V TOMHLE SEZNAMU JE POŘADÍ WEBHOOKŮ (dict drží vkládání).
        # Nejdřív chybějící data pacienta, pak jejich druhá kopie, a až
        # nakonec konfigurace stroje — ta počká nejdéle ze všech.
        # 🔐 `cert` je v seznamu ZÁMĚRNĚ vedle záloh: je to čtvrtá věc, která
        # umí tiše přestat fungovat a projeví se až tím, že hodinky mlčí.
        # ⛔ Jeho `unknown` (potvrzenka chybí / je stará) NEBUDÍ — stejně jako
        # u záloh. „Přestali jsme se dívat" ⛔ není „certifikát propadl".
        # 🧹 `cleanup` je v seznamu ÚPLNĚ POSLEDNÍ schválně: ze všech pěti
        # potvrzenek počká nejdéle. Vynechaný úklid znamená, že data leží
        # o týden déle, než slibujeme — ⛔ není to díra v ochraně dat jako
        # chybějící druhá kopie a ⛔ už vůbec ne mlčící noční alarm.
        for component in ("backup", "backup_nas", "server_backup", "cert", "cleanup"):
            status = snapshot.get(component)
            if not isinstance(status, dict):
                continue
            state = status.get("state")
            reason = status.get("reason")
            # ⭐ 2026-09-10: ❔ „potvrzenka ZESTÁRLA" u vyjmenovaných komponent
            # budí dál (viz `WAKE_ON_STALE_UNKNOWN`) — ⛔ ale s textem „NEVÍME",
            # ⛔ ne „NEPROBĚHLA". Ostatní ❔ (chybí / nejde přečíst / nesmysl)
            # ⛔ nebudí, protože znamenají poruchu POZOROVATELE, ⛔ ne zálohy.
            probud_na_stale = (
                state == "unknown"
                and reason == "stale"
                and component in WAKE_ON_STALE_UNKNOWN
            )
            if state not in {"ok", "error"} and not probud_na_stale:
                continue  # ❔ nevíme → ⛔ nebudíme (viz docstring)
            if not _q24_do_telefonu(status):
                # ⚖️ Q24 B (V5-D): 1. selhání nad ještě čerstvou dobrou kopií
                # ⇒ obrazovka 🔴 ano, telefon ⛔ zatím ne. ⛔ Klíč se ⛔ nevkládá
                # (stavový stroj drží předchozí stav) ⇒ ⛔ ani falešné
                # „zotavení", kdyby poplach už běžel.
                continue
            critical = state != "ok"
            stavitel = _DEFINICE_POTVRZENEK.get(component)
            if stavitel is not None and critical:
                # ⭐ Text se skládá z `reason`, ⛔ ne z jednoho statického
                # řetězce pro čtyři různé situace. `self._dynamic` má
                # v `_definition` přednost před `ALERTS`.
                # ⛔ Staví se JEN při poplachu: při zotavení se ⛔ nepostaví,
                # takže `_payload` spadne na statický `recovery` z `ALERTS`
                # („zase probíhá") — ⭐ stejný vzor jako u `ingest_pipeline`.
                # ⭐ 2026-09-10: platí to pro VŠECHNY ČTYŘI potvrzenky, ⛔ ne
                # jen pro kopii na NAS — viz `_DEFINICE_POTVRZENEK`.
                self._dynamic[component] = stavitel(status)
            if component == "backup":
                # ⛔ `setdefault`: kdyby backend `backup` někdy začal posílat,
                # má přednost ON. Soubor je jen záchranná síť, ⛔ ne druhý
                # nezávislý poplach na tutéž věc.
                observed.setdefault(component, critical)
            else:
                observed[component] = critical

    # ── Notifikace o nových / narůstajících chybách ─────────────────────────
    def _collect_error_notables(
        self, sources: dict[str, dict], now: datetime
    ) -> None:
        """Porovnej telemetrii s minulým cyklem a naplň frontu `_error_pending`.

        Tři brzdy proti spamu, každá na jiný druh záplavy:
          1. **Učící cyklus** — první ``ERROR_BASELINE_CYCLES`` průchody jen
             ukládají baseline. Bez toho by restart dashboardu ohlásil VŠECHNY
             existující typy chyb jako nové.
          2. **Práh** — nový typ musí mít aspoň ``ERROR_NEW_MIN_EVENTS``
             výskytů; známý typ musí narůst absolutně (``ERROR_SPIKE_MIN_DELTA``)
             I násobkem (``ERROR_SPIKE_FACTOR``). Běžné kolísání neprojde.
          3. **Per-key cooldown** — týž klíč se znovu nehlásí
             ``ERROR_KEY_COOLDOWN_HOURS``.
        Odeslání samotné má ještě čtvrtou brzdu (globální cooldown) — viz
        :meth:`_flush_error_notice`.

        ⚠️ „nový" tu znamená *nový oproti minulému cyklu* (klíč nebyl
        v baseline), ⛔ NE *stal se teď*. Baseline vidí jen top 10 nad
        sedmidenním oknem, takže sem může vlézt chyba stará šest dní. Proto
        se s důvodem nese i `last_seen` — a stáří říká zpráva, ne důvod.
        """
        slices = _error_slices(sources)
        if slices is None:
            return  # nečitelná odpověď: baseline NEPŘEPISUJEME (jinak by se
            # po výpadku backendu všechno tvářilo jako „nové")
        counts = {key: item.events for key, item in slices.items()}
        self._error_cycles += 1
        if self._error_cycles <= ERROR_BASELINE_CYCLES:
            self._error_baseline = counts
            return

        cooldown = timedelta(hours=max(0.0, ERROR_KEY_COOLDOWN_HOURS))
        for key, item in slices.items():
            events = item.events
            previous = self._error_baseline.get(key)
            if previous is None:
                if events < ERROR_NEW_MIN_EVENTS:
                    continue
                reason = "nový"
            else:
                delta = events - previous
                if delta < ERROR_SPIKE_MIN_DELTA:
                    continue
                if previous > 0 and events < previous * ERROR_SPIKE_FACTOR:
                    continue
                reason = "náraz"
            last = self._error_alerted_at.get(key)
            if last is not None and now - last < cooldown:
                continue
            # dict → týž klíč se ve frontě neobjeví dvakrát (dedup)
            self._error_pending[key] = (reason, item.last_seen)
        # Co čeká ve frontě (globální brzda), mohlo mezitím spadnout ZNOVU —
        # a známý klíč se bez nárazu do smyčky výš už nedostane. Razítko se
        # proto obnoví zvlášť, ať zpráva neříká „před 6 d", když to před
        # chvílí přišlo zas. ⛔ Nikdy se nepřepisuje známé razítko za None.
        for key, (reason, seen) in list(self._error_pending.items()):
            current = slices.get(key)
            if current is None or current.last_seen is None:
                continue
            if seen is None or current.last_seen > seen:
                self._error_pending[key] = (reason, current.last_seen)
        self._error_baseline = counts

    def _error_notice_payload(self, now: datetime) -> dict[str, str]:
        keys = sorted(self._error_pending)
        named = keys[:ERROR_NAMES_IN_MESSAGE]
        rest = len(keys) - len(named)
        # ⭐ Každý klíč nese důvod I stáří: „(nový, naposledy před 6 d)" se od
        # „(nový, naposledy před 3 min)" pozná na první pohled. Bez razítka
        # ❔ „stáří neznámé" — ⛔ nikdy se z chybějícího údaje nedělá „teď".
        parts = []
        for key in named:
            reason, seen = self._error_pending[key]
            parts.append(f"{key} ({reason}, {_error_age_label(seen, now)})")
        listed = ", ".join(parts)
        if rest > 0:
            listed += f" a {rest} další"
        message = (
            f"GlucoBite dohled: {len(keys)}× nová/narůstající chyba — "
            f"{listed} — podívejte se do dohledu"
        )
        return {
            "severity": "critical",
            "component": ERROR_ALERT_COMPONENT,
            "message": message,
            "url": self._dashboard_url + ERROR_ALERT_PATH,
            "at": now.astimezone(PRAGUE).isoformat(timespec="seconds"),
        }

    async def _flush_error_notice(self, now: datetime) -> None:
        """JEDNA souhrnná notifikace za celou frontu, ne jedna za typ chyby.

        Globální brzda: mezi dvěma zprávami o chybách musí uběhnout aspoň
        ``ERROR_NOTICE_COOLDOWN_MINUTES``. Co se mezitím nasbírá, počká ve
        frontě a odejde v té příští — nic se nezahazuje, jen se to sloučí.
        """
        if not self._error_pending:
            return
        gap = timedelta(minutes=max(0.0, ERROR_NOTICE_COOLDOWN_MINUTES))
        if (
            self._error_last_notice_at is not None
            and now - self._error_last_notice_at < gap
        ):
            return
        payload = self._error_notice_payload(now)
        keys = list(self._error_pending)
        # ⭐ V5-D (PREDAT P13, 26. 9. 2026): frontu vyprázdnit a cooldown
        # zapsat ⭐ AŽ PO doručení (pravidlo SECOPS04). Do té doby se fronta
        # vyprázdnila PŘED pokusem ⇒ při výpadku Home Assistantu se zpráva
        # o nových chybách ⛔ ztratila navždy (klíč mezitím přestal být
        # „nový"). ⇒ Nedoručeno ⇒ fronta zůstává, zkusí se v příštím cyklu.
        if not await self._deliver(ERROR_ALERT_COMPONENT, payload):
            return
        self._error_last_notice_at = now
        for key in keys:
            self._error_alerted_at[key] = now
            self._error_pending.pop(key, None)

    async def _deliver(self, component: str, payload: dict[str, str] | None) -> bool:
        """Pošli zprávu VŠEMI nakonfigurovanými cestami, každou izolovaně.

        ⛔ Selhání jedné cesty nesmí zabránit druhé — smysl druhé cesty je
        právě to, že první nefunguje.

        ⭐ SECOPS04 (2026-09-25): vrací ``True``, když zprávu převzala ⭐ aspoň
        jedna cesta (``payload is None`` = není co poslat ⇒ taky ``True``,
        chování beze změny). ``False`` = ⛔ nedoručeno NIKAM ⇒ `run_cycle`
        stav přechodu nezapíše a v příštím cyklu to zkusí znovu.
        """
        if payload is None:
            return True
        delivered = False
        for url in (self._webhook_url, self._secondary_webhook_url):
            if not url:
                continue
            try:
                await self._sender(url, payload)
                delivered = True
            except Exception:
                LOGGER.warning("alert_watcher.webhook_failed component=%s", component)
        return delivered

    async def _ping_deadman(self) -> None:
        """Řekni externí službě „dohled žije a vidí backend".

        Nic to neposílá o obsahu — jen to, že tenhle cyklus proběhl a data
        šla přečíst. Poplach vyhlásí ta služba, když pingy PŘESTANOU chodit;
        tedy i tehdy, když celý stroj (backend + dohled + Home Assistant)
        naráz zmlkne. To je jediný scénář, který webhookem pokrýt nejde.
        """
        if not self._deadman_ping_url:
            return
        try:
            await self._pinger(self._deadman_ping_url)
        except Exception:
            LOGGER.warning("alert_watcher.deadman_ping_failed")

    async def run_cycle(self) -> None:
        statuses: dict[str, dict] | None = None
        # 🔐 SECOPS18: True = backend hlídače odmítl (401/403), False = přihlášení
        # i čtení prošlo, None = ❔ nevíme (např. backend vůbec neodpověděl).
        auth_odmitnuto: bool | None = None
        # 👁️ VM-56-1 (19. 11. 2026): backend neodpověděl (výpadek) ⇒ `/ready`
        # ``backend_auth: unreachable``. ⛔ Jen informační pole — poplachy,
        # `observed`, počítadla ani deadman ping se tím nemění.
        nedosazitelny = False
        try:
            statuses = await asyncio.to_thread(self._fetch_sources)
            auth_odmitnuto = _auth_odmitnuto(statuses)
            nedosazitelny = not auth_odmitnuto and _backend_nedosazitelny(statuses)
            # ⭐ 2026-09-18: západka „očekávané zdroje" se předává i sem —
            # karta `/system/ingest-health` se sundáním prahu k≥5 probudila
            # a bez brzdy by zvonila na Libre, které majitel nepoužívá.
            observed = evaluate_sources(
                statuses, ingest_expected=self._ingest_expected
            )
            self._apply_shadow_stall(statuses, observed)
            self._dynamic = patient_definitions(statuses)
            # ⛔ AŽ ZA `patient_definitions` — to `self._dynamic` PŘEPISUJE.
            # `_apply_ingest_flow` do něj svoji definici jen přidává.
            self._apply_ingest_flow(statuses, observed)
            # ⚖️ ⛔ AŽ NAKONEC z infra: chybějící doklad o souhlasu ⛔ není
            # mlčící noční alarm. (⭐ Zálohy jdou ještě za ním — níž.)
            self._apply_consent_collection(statuses, observed)
            # 📱 Až za souhlasy: „pošli mu APK" je to nejméně naléhavé, co
            # tudy chodí — ⛔ nesmí ve frontě předběhnout nic z výše uvedeného.
            self._apply_app_outdated(statuses, observed)
        except (ApiError, OSError, ValueError) as exc:
            # ⭐ VM 16. 11. 2026 (bod 3): důvod do logu, jinak se „read_failed
            # až do restartu" nedá vyšetřit. `ApiError.code` je pevný
            # sanitizovaný kód (`source_unavailable`, `unauthenticated`…);
            # u ostatních ⛔ jen název třídy — zpráva by mohla nést adresu.
            reason = exc.code if isinstance(exc, ApiError) else type(exc).__name__
            LOGGER.warning("alert_watcher.read_failed reason=%s", reason)
            # ⭐ Fail-closed: po JAKÉKOLI chybě čtení se držený token zahodí
            # a příští cyklus začne čerstvým přihlášením (stejně jako nový
            # hlídač po restartu — ten podle VM „prošel").
            self._credentials = None
            # 🔐 Odmítnutý LOGIN (špatné heslo / servisní klíč) je taky ztráta
            # oprávnění. ⛔ Jiná chyba přihlášení (timeout, 503…) ⛔ není ⇒ ❔.
            if isinstance(exc, ApiError) and exc.code in AUTH_ERRORS:
                auth_odmitnuto = True
            # 👁️ VM-56-1: přihlášení / čtení neprošlo, protože backend
            # neodpověděl ⇒ `unreachable` (⛔ ne `unknown` ani staré `ok`).
            if isinstance(exc, ApiError) and exc.code in UNREACHABLE_ERRORS:
                nedosazitelny = True
            # ⚠️ ŽÁDNÝ ping: nepřečetli jsme nic, takže netvrdíme, že je živo.
            #
            # ⭐ 2026-09-02: ⛔ ALE UŽ SE TU NEKONČÍ. Stav záloh se čte ZE
            # SOUBORU (viz `_apply_backup_files`), takže na nedostupném
            # backendu nezávisí — a „nemáme zálohu" je informace, kterou chceš
            # ⭐ obzvlášť tehdy, když je backend na kolenou. Prázdný `observed`
            # znamená, že o VŠECH ostatních komponentách se tenhle cyklus
            # netvrdí nic (smyčka níž je přeskočí a `self._critical` si u nich
            # podrží starou hodnotu) — ⛔ žádná falešná zpráva o zotavení.
            statuses = None
            observed = {}
        now = self._now()
        # 🔐 SECOPS18: trvalá ztráta oprávnění (≥ WATCHER_AUTH_CYCLES po sobě).
        # ⛔ Jeden 401 cyklus = expirace access tokenu ⇒ klíč se ⛔ nevkládá
        # (❔ drží se starý stav) — ⛔ žádný falešný poplach ani zotavení.
        # ⛔ A ⛔ nepočítá se to do `backend` (to by bylo „nedostupný").
        if auth_odmitnuto is True:
            self._auth_fail_cycles += 1
            if self._auth_fail_cycles >= WATCHER_AUTH_CYCLES:
                observed[WATCHER_AUTH_COMPONENT] = True
        elif auth_odmitnuto is False:
            self._auth_fail_cycles = 0
            observed[WATCHER_AUTH_COMPONENT] = False
        if auth_odmitnuto is True:
            self._backend_auth = "unauthenticated"
        elif nedosazitelny:
            self._backend_auth = "unreachable"
        else:
            self._backend_auth = {False: "ok"}.get(auth_odmitnuto, "unknown")
        cteni_prokazane = statuses is not None and _cteni_prokazane(statuses)
        # Pozitivní detekce: pingujeme jen tehdy, když backend PROKAZATELNĚ
        # odpověděl. Dohled, který pinguje i s mrtvým backendem, drží externí
        # hlídku v přesvědčení, že je vše v pořádku.
        # ⭐ SECOPS18 (2026-09-25): „odpověděl" = ⭐ přihlásil nás A dal platná
        # data (overview + patients) — viz `_cteni_prokazane`. Dřív pingal
        # i hlídač, kterého backend odmítal (401/403) a který neviděl nic.
        if (
            statuses is not None
            and not observed.get("backend", False)
            and _cteni_prokazane(statuses)
        ):
            await self._ping_deadman()
        if statuses is not None:
            self._collect_error_notables(statuses, now)
        # ⛔ AŽ TADY, za pacienty i za infra (viz docstring `_apply_backup_files`):
        # stav záloh se do fronty webhooků zařadí jako POSLEDNÍ, aby nemohl
        # zdržet poplach o pacientovi. ⚠️ Nepřesouvat před `evaluate_sources`.
        # ⭐ Výsledná fronta: pacienti → infra → zálohy.
        self._apply_backup_files(observed)
        for component, critical in observed.items():
            previous = self._critical.get(component)
            self._critical[component] = critical
            if previous is None and not critical:
                continue
            if previous == critical:
                last_sent = self._last_sent_at.get(component)
                if (
                    critical
                    # ⭐⭐ 2026-09-22: *Připomínka je tlak. Oznámení o stavu
                    # je informace.* Komponenty v `policy.BEZ_PRIPOMINKY`
                    # pošlou zprávu ⭐ jednou (a pak zotavení), ⛔ nikdy
                    # připomínku — ⛔ protože je nenapraví ten, kdo ji čte.
                    # ⚠️ Stav tím ⛔ nemizí: je trvale na obrazovce.
                    and not bez_pripominky(component)
                    and self._reminder_after.total_seconds() > 0
                    and last_sent is not None
                    and now - last_sent >= self._reminder_after
                ):
                    # ⭐ V5-D (PREDAT P13, 26. 9. 2026): stejné pravidlo jako
                    # SECOPS04 — čas se zapíše ⭐ AŽ PO doručení. Do té doby se
                    # zapsal PŘED pokusem ⇒ když zrovna nešel Home Assistant,
                    # připomínka se ztratila a další přišla až za 3 h.
                    # ⇒ Nedoručeno nikam ⇒ zkusí se v příštím cyklu (⭐ max
                    # 1 pokus/cyklus, jako u přechodů).
                    if await self._deliver(
                        component, self._payload(component, "reminder", now)
                    ):
                        self._last_sent_at[component] = now
                continue
            severity = "critical" if critical else "recovery"
            # ⭐⭐ SECOPS04 (2026-09-25): stav i čas odeslání se zapíšou ⭐ AŽ PO
            # úspěšném doručení. Do dneška se zapsaly PŘED pokusem a chyba se
            # spolkla ⇒ když zrovna nešel Home Assistant, další cyklus viděl
            # „beze změny" a první zpráva přišla až připomínkou za 3 h —
            # u `bez_pripominky` (souhlasy, 📱 stará APK) ⛔ NIKDY.
            # ⇒ Nedoručeno nikam ⇒ vrátit předchozí stav; příští cyklus (5 min)
            # to uvidí znovu jako přechod a zkusí to znovu (⭐ max 1 pokus/cyklus).
            delivered = await self._deliver(
                component, self._payload(component, severity, now)
            )
            if not delivered:
                if previous is None:
                    self._critical.pop(component, None)
                else:
                    self._critical[component] = previous
                continue
            if critical:
                self._last_sent_at[component] = now
            else:
                self._last_sent_at.pop(component, None)

        # Až po stavových alertech: jedna souhrnná zpráva za VŠECHNY nové /
        # narůstající typy chyb (viz _flush_error_notice).
        await self._flush_error_notice(now)
        # ⭐ Úplně poslední: jednorázová zpráva po spuštění (viz `__init__`).
        if self._startup_pending and cteni_prokazane:
            if await self._deliver(
                STARTUP_COMPONENT, self._startup_payload(observed, now)
            ):
                self._startup_pending = False

    def _startup_payload(self, observed: dict[str, bool], now: datetime) -> dict[str, str]:
        """„Hlídač běží a vidí data" + co je právě aktivní.

        ⛔ Neříká „vše v pořádku", když není: aktivní komponenty (tenhle cyklus
        nebo dřív ohlášené a nezotavené) se vyjmenují a zpráva má
        ``severity=reminder`` (= „pořád trvá"). Bez aktivních ``recovery``.
        Jen stávající hodnoty `severity` — automatizace v Home Assistantu
        nemusí nic nového znát.
        """
        aktivni = sorted(
            {c for c, v in observed.items() if v}
            | {c for c, v in self._critical.items() if v}
        )
        zaklad = (
            "GlucoBite dohled: hlídač po spuštění běží, přihlásil se k backendu "
            "a vidí data"
        )
        if aktivni:
            jmena = ", ".join(aktivni[:STARTUP_NAMES_IN_MESSAGE])
            zbytek = len(aktivni) - STARTUP_NAMES_IN_MESSAGE
            if zbytek > 0:
                jmena += f" a {zbytek} další"
            message = (
                f"{zaklad} — aktivní poplachy: {len(aktivni)} ({jmena}) — "
                "podívejte se do dohledu"
            )
            severity = "reminder"
        else:
            message = (
                f"{zaklad} — žádný aktivní poplach. Upozornění k vám docházejí"
            )
            severity = "recovery"
        return {
            "severity": severity,
            "component": STARTUP_COMPONENT,
            "message": message,
            "url": self._dashboard_url + "/system",
            "at": now.astimezone(PRAGUE).isoformat(timespec="seconds"),
        }

    async def run(self) -> None:
        while True:
            try:
                await self.run_cycle()
            except Exception:
                # Ani neočekávanou výjimku nevypisujeme: cizí message může obsahovat
                # URL/credential detail. Provozní kód stačí, watcher pokračuje.
                LOGGER.warning("alert_watcher.cycle_failed")
            await asyncio.sleep(self._interval)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
