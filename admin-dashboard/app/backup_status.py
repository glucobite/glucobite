"""Čtení status souborů záloh (`backup_status.json`, `nas_copy_status.json`).

⭐ PROČ TENHLE SOUBOR EXISTUJE (2026-09-02)
-------------------------------------------
`scripts/backup-to-nas.sh` píše po **prokázaném** úspěchu
`data/nas_copy_status.json` (kopie denní zálohy na NAS, cron 4:20).
⛔ **Do dneška ten soubor nikdo nečetl** — „kopie na NAS přestala chodit"
byla porucha, o které se nedalo dozvědět jinak než tím, že si na ni člověk
sám vzpomene a přihlásí se na server.

⚠️ A při té příležitosti se ukázalo něco horšího: **poplach na HLAVNÍ zálohu
byl mrtvý taky.** `app/alerting.py:evaluate_sources` četl stav zálohy z
`overview.data.system.backup`, jenže backend to pole v projekci pro dohled
**vůbec neposílá** (`backend/services/admin_dashboard_service.py`
`get_overview`/`get_system` — `backup` tam není). Backend ho vystavuje jen na
`/api/health/ops`, kam dohled nechodí. ⇒ Definice `ALERTS["backup"]` i testy
existovaly, ale žádná reálná odpověď backendu je nedokázala vyvolat. Přesně
ta samá třída chyby jako AUD8-M6-001 (mrtvá cesta u DB/migračních alertů).

Proto se oba soubory čtou **přímo ze souboru** (read-only bind-mount do
kontejneru dohledu, `deploy/redeploy.sh`), ⛔ ne přes backend:

  * ⭐ backend se nemusí přebuildit ani restartovat (produkce se nedotkne),
  * ⭐ hlídač nezávisí na tom, jestli hlídaný backend zrovna odpovídá —
    a „záloha neproběhla" je informace, kterou chceš i tehdy, když je
    backend na kolenou,
  * ⛔ za cenu toho, že dohled sahá na soubor z hosta, ne přes API.

⭐ TŘI STAVY, ⛔ NE DVA
-----------------------
Doktrína projektu: **víme OK / víme problém / NEVÍME.**

  ``ok``       — soubor je, dá se přečíst, je čerstvý a artefakty nejsou prázdné
  ``error``    — soubor je, ale je **starý** (nebo hlásí prázdnou zálohu)
                 → prokázaná porucha, jde poplach
  ``unknown``  — soubor **není / nejde přečíst / nedává smysl**
                 → ⛔ NESMÍ vypadat jako ✅ ani jako ⛔

⚠️⚠️ 2026-09-10 — U KOPIE NA NAS SE ROZŘAZENÍ VÝŠ **OPRAVILO**.
``stale`` (potvrzenka zestárla) tam ⛔ **NENÍ „prokázaná porucha"** — je to
❔ **NEVÍME** (přeznačuje :func:`choose_nas_copy`). Důvod je konkrétní a stál
majitele dvě falešná noční buzení, viz ``policy.NAS_COPY_LOG_PATH``:
``backup-to-nas.sh`` je při zápisu potvrzenky **fail-open**, takže „potvrzenka
je stará" pokrývá i stav *„kopíruje se dál a jen o tom nevíme"*.
⭐ Poplach ⛔ NEZMLKL — jde ven dál (viz ``alerting.WAKE_ON_STALE_UNKNOWN``),
⭐ jen **říká pravdu**: ⛔ ne „NEPROBĚHLA", ale ❔ „NEVÍME, jestli proběhla".
⛔ Hlavní zálohy (``backup``) ani zálohy serveru (``server_backup``) se
**přeznačení stavu netýká**: u nich zůstává ⏳ ``stale`` = ⛔ ``error``
(červená karta, poplach beze změny), protože tam stará potvrzenka může
znamenat, že ⛔ neexistuje ŽÁDNÁ kopie dat. To je samostatné rozhodnutí a
⛔ nemění se mimochodem v opravě textu.

⭐⭐ ⛔ **TEXTŮ se to ale týká VŠECH TŘÍ.** Fail-open zápis potvrzenky mají
všechny tři skripty stejně (``policy.BACKUP_LOG_PATH``), takže věta
*„{subject} přestala chodit"* byla u hlavní zálohy i u zálohy serveru přesně
tak nepodložená jako u kopie na NAS — jen to u nich zatím nevybouchlo.
⇒ ⭐ Popisky říkají ❔ **„nemáme čerstvý důkaz"** a posílají do logu
příslušného skriptu; ⛔ závažnost (barva, poplach) se ⛔ nehnula.

⚠️ Ten třetí stav je tu kvůli konkrétní zkušenosti: `alert-deadman-ping-url`
byl na hostu založený, ale `redeploy.sh` ho nemountoval — a v dohledu to
vypadalo úplně stejně jako „nikdy nenastaveno". Proto je součástí výsledku
i ``path`` (kde to dohled hledal **uvnitř kontejneru**), aby šlo „nikdy se
nezaložilo" odlišit od „je to na hostu, ale nedoletlo mountem".

⛔ ``unknown`` ZÁMĚRNĚ NEBUDÍ (nejde z něj webhook). Budit kvůli „nevím"
by naučilo majitele poplachy ignorovat, a to je nejhorší možný výsledek —
vidět to ale musí být na první pohled na `/system`.

🪤 PASTI, KTERÉ TENHLE ČTEČ ZNÁ
-------------------------------
1. ``copied: 0`` **NENÍ chyba.** Kopie je idempotentní: když už jsou soubory
   na NASu kompletní (ověřeno velikostí + ``gzip -t``), jen se přeskočí a
   status se stejně zapíše. Hlídá se **STAV** („je to tam a je to čerstvé?"),
   ⛔ ne akce („kopírovalo se dneska?").
2. ``model_registry_bytes: 0`` je **legitimní** — model-registry záloha
   vzniká jen když běží Model A shadow (`scripts/backup.sh:87`). Prázdnost
   se proto testuje jen na DB a uploads, stejně jako to dělal backend.
3. Čas z budoucnosti (rozjeté hodiny, špatné pásmo) se ⛔ nepočítá jako
   „čerstvé" — je to ``unknown``, protože takovému razítku nelze věřit.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from app.policy import (
    BACKUP_LOG_PATH,
    BACKUP_STALE_AFTER_HOURS,
    CERT_EXPECTED_ISSUER_CONTAINS,
    CERT_EXPIRY_WARN_DAYS,
    CERT_STATUS_STALE_AFTER_HOURS,
    CLEANUP_LOG_PATH,
    CLEANUP_STALE_AFTER_HOURS,
    NAS_COPY_LOG_PATH,
    NAS_COPY_STALE_AFTER_HOURS,
    SERVER_BACKUP_LOG_PATH,
    SERVER_BACKUP_STALE_AFTER_HOURS,
)


STATE_OK = "ok"
STATE_ERROR = "error"
STATE_UNKNOWN = "unknown"

#: Strojový důvod → český text pro obrazovku. Jeden zdroj pravdy, ať karta a
#: poplach nemůžou říkat každý něco jiného.
#: ⚠️ ``{subject}`` se doplní podle zdroje („kopie" / „záloha serveru") — texty
#: se pak nemusí duplikovat a ⛔ nemůže se stát, že karta zálohy serveru mluví
#: o „kopii". Obě dosazovaná slova jsou ženského rodu, aby seděla shoda.
#: ⚠️ ``{log}`` se doplní z parametru ``log_path`` — viz :func:`read_status`.
#: Když volající log nemá, dosadí se prázdný řetězec (větu to nerozbije).
def precti_denik(path: "str | Path | None") -> dict[str, object]:
    """Přečti deník selhání (``*_failures.json``). ⛔ NIKDY nevyhazuje.

    ⭐⭐ PROČ EXISTUJE (21. 9. 2026): kopie na NAS padala pět dní po sobě
    a dohled o tom hlásil ❔ *„NEVÍME, jestli proběhla"*. Skript přitom
    **věděl**, že selhal — měl to v logu, jen to neuměl nikomu říct.
    ⭐ *Pojistka, která zná svou chybu a mlčí o ní, vypadá jako „zatím nic".*

    ⚠️ ``consecutive=None`` znamená ❔ **nevíme** (deník není, nejde přečíst,
    je rozbitý) — ⛔ **ne nulu**. Nula je tvrzení *„neselhalo"*, a to bychom
    tvrdit nesměli.
    """
    prazdny: dict[str, object] = {
        "consecutive": None,
        "last_error": None,
        "failed_at": None,
    }
    if not path:
        return prazdny
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return prazdny
    try:
        data = json.loads(raw)
    except ValueError:
        return prazdny
    if not isinstance(data, dict):
        return prazdny
    chyba = data.get("last_error")
    kdy = data.get("failed_at")
    return {
        "consecutive": _int_or_none(data.get("consecutive")),
        "last_error": chyba if isinstance(chyba, str) and chyba else None,
        "failed_at": kdy if isinstance(kdy, str) else None,
    }


def selhani_po_potvrzence(denik: dict[str, object], finished: datetime | None) -> bool:
    """⭐ V5-D (SECOPS17 / UX04, Q24 A): selhal POSLEDNÍ pokus — po posledním úspěchu?

    ⭐⭐ PROČ: do 26. 9. 2026 se deník četl JEN nad zestárlou potvrzenkou.
    Kopie na NAS, která selhala v úterý po pondělním úspěchu, proto svítila
    ✅ „čerstvá" až do středečního odpoledne (práh 52 h) — přestože skript
    od úterka 4:20 **věděl**, že selhal. ⭐ *Poslední pokus selhal ⇒ vidět hned.*

    ``True`` jen když je to **DOLOŽENÉ**: ``consecutive >= 1`` **a** razítko
    selhání je čitelné **a** je NOVĚJŠÍ než potvrzenka o úspěchu.
    ⛔ Bez čitelného ``failed_at`` nejde říct, co bylo dřív ⇒ ``False``
    (⛔ netvrdíme poruchu, kterou neumíme doložit — a ⛔ nestavíme ani ❔:
    deník je fail-open a u čerstvé potvrzenky by ❔ svítilo nad funkční zálohou).
    ⚠️ Skripty při úspěchu deník přepíšou na ``consecutive: 0`` (``denik_uspech``)
    — porovnání časů je pojistka pro případ, že se ten zápis nepovedl.
    """
    pocet = denik.get("consecutive")
    if not isinstance(pocet, int) or pocet < 1 or finished is None:
        return False
    selhalo = _parse_iso(denik.get("failed_at"))
    return selhalo is not None and selhalo > finished


REASON_LABELS = {
    # ⭐ 2026-09-21 — NOVÝ STAV. ⛔ Nahrazuje ❔ „nevíme" POUZE tehdy, když
    # skript sám prokazatelně hlásí, že selhal (deník `*_failures.json`).
    # ⚠️ Závažnost se ⛔ NEMĚNÍ (zůstává `error`) — mění se jen to, CO se tvrdí.
    # ⭐⭐ Rozdíl je zásadní: ❔ „nevíme" nutí člověka pátrat, 🔴 „selhalo 5×
    # a tady je proč" ho posílá rovnou k příčině.
    "failing": (
        "🔴 {subject} SELHALA {pocet}× PO SOBĚ — ⛔ tohle NENÍ „nevíme\". "
        "Skript to sám hlásí. Poslední chyba: {chyba} "
        "⇒ celý průběh je v {log}."
    ),
    # ⭐ V5-D (SECOPS17, Q24 A, 26. 9. 2026): selhání NOVĚJŠÍ než poslední
    # (ještě čerstvá) potvrzenka. Strojový důvod zůstává `failing` (poplach
    # i karta s ním počítají stejně), liší se jen věta: ⭐ říká OBĚ fakta —
    # poslední pokus selhal + jak stará je poslední DOBRÁ {subject}.
    # ⚠️ Holý text (šablona ho nevykresluje přes `note_html`) ⇒ ⛔ žádné `**`.
    "failing_po_uspechu": (
        "🔴 POSLEDNÍ POKUS SELHAL ({pocet}× po sobě) — ⛔ tohle NENÍ ✅ ani "
        "„nevíme“: skript to sám hlásí. Poslední DOBRÁ {subject} je {stari} h "
        "stará (potvrzenka je z doby PŘED selháním). Poslední chyba: {chyba} "
        "⇒ celý průběh je v {log}. 📱 Do telefonu to jde až po 2. selhání po "
        "sobě nebo po 52 h (rozhodnutí Q24)."
    ),
    # ⭐⭐ 2026-09-10 — PŘEPSÁNO. Do dneška tu stálo „{subject} prokazatelně
    # doběhla a byla ověřená **na cíli**".
    # ⛔ To je u HLAVNÍ zálohy (`scripts/backup.sh`) **nepravda**: ta žádný cíl
    # nemá a ⛔ nic neověřuje — potvrzenka nese jen `finished_at` a tři
    # velikosti ze `stat -c%s` (`backup.sh:144-150`). ⇒ Dohled z ní ví
    # ⭐ „skript doběhl až na konec a soubory nejsou nulové", ⛔ ne „záloha je
    # v pořádku a jde otevřít".
    # ⭐ Silnější (a pravdivé) znění mají ty dvě potvrzenky, které cíl doopravdy
    # ověřují — každá ve svém slovníku níž (:data:`_NAS_REASON_LABELS`,
    # :data:`_SERVER_BACKUP_REASON_LABELS`).
    # ⛔ Obecné znění tedy tvrdí to NEJSLABŠÍ, co platí vždycky.
    "fresh": (
        "Potvrzenka je čerstvá — {subject} podle ní doběhla celá "
        "(zapisuje se až na konci) a artefakty nejsou prázdné."
    ),
    # ⭐⭐ 2026-09-10 — PŘEPSÁNO ZE STEJNÉHO DŮVODU JAKO U KOPIE NA NAS.
    # ⛔ Do dneška: „{subject} přestala chodit." ⇒ ⛔ tvrzení o SVĚTĚ, které
    # dohled ⛔ nemá jak ověřit. Všechny tři záložní skripty jsou při zápisu
    # potvrzenky **fail-open** (viz `policy.BACKUP_LOG_PATH`), takže „potvrzenka
    # je stará" pokrývá i stav ⭐ „zálohuje se dál a jen o tom nevíme".
    # ⚠️ ⛔ Neplete se to se závažností: u hlavní zálohy i u zálohy serveru
    # zůstává stav ⛔ `error` a poplach jde ven jako dřív (⛔ na rozdíl od NAS
    # kopie se ⛔ nepřeznačuje na ❔) — mění se ⭐ jen to, CO se tvrdí.
    "stale": (
        # ⚠️ ⛔ ŽÁDNÉ `**tučně**` ani `` `kód` ``: `reason_label` se v šabloně
        # vykresluje jako HOLÝ TEXT (`system.html:263-375`), ⛔ ne přes filtr
        # `note_html`. ⇒ Hvězdičky by se vypsaly doslova — přesně ta ostuda,
        # kterou 10. 9. (dohled 1.11.4) opravovaly poznámky matice verzí.
        "❔ Potvrzenka zestárla nad práh — ⛔ to NEZNAMENÁ, že {subject} "
        "neproběhla. Znamená to, že o ní NEMÁME ČERSTVÝ DŮKAZ: skript ji "
        "zapisuje FAIL-OPEN, takže když do souboru nemůže psát (typicky "
        "mu deploy přepsal vlastníka), ⭐ zálohuje dál a jen si postěžuje do "
        "logu. ⭐ PRVNÍ KROK: podívejte se na serveru do {log} — ⚠️ teprve když "
        "tam běh NENÍ, hledejte příčinu: spadlý NFS mount, plný cíl, vypnutý cron."
    ),
    "empty_artifact": (
        "⛔ Kopie se ohlásila jako hotová, ale některý soubor má nulovou "
        "velikost. Prázdná záloha je horší než žádná — vypadá jako splněná povinnost."
    ),
    # ⭐ RUN10 / V-7 (13. 11. 2026): dřív „Buď kopie ještě nikdy neproběhla …
    # (viz deploy/redeploy.sh)“ — u hlavní zálohy nejde o kopii a redeploy.sh
    # je skript produkce autora ⇒ obecně, pro každou instalaci.
    "not_mounted": (
        "❔ Status soubor na téhle cestě uvnitř kontejneru není. Buď ho "
        "záložní skript ještě nikdy nezapsal, nebo soubor na serveru existuje, "
        "ale do kontejneru dohledu nedoletěl mountem — zkontrolujte připojené "
        "soubory ve skriptu nebo compose, kterým dohled spouštíte."
    ),
    "unreadable": (
        "❔ Soubor tam je, ale nejde přečíst (práva?). Dohled o stavu záloh neví."
    ),
    "unparseable": (
        "❔ Soubor tam je, ale jeho obsah nedává smysl (rozbitý zápis?). "
        "Dohled o stavu záloh neví."
    ),
    "clock_skew": (
        "❔ Razítko v souboru je z budoucnosti — hodinám nebo pásmu se nedá "
        "věřit, takže se stáří nedá spočítat."
    ),
    # ⭐ 2026-09-02, záloha celého serveru: TRIPWIRE PROTI TICHÉ REGRESI.
    # `scripts/server/backup-server.sh` bez hesla k šifrování ZÁMĚRNĚ vůbec
    # neběží a ⛔ NIKDY nedělá nešifrovaný fallback — v `/opt/docker` je
    # `glucobite/.env` (šifrovací klíče) i zdravotní data cizí osoby a NAS je
    # `777` bez autentizace. Kdyby ale někdy někdo tu bránu obešel, ⛔ nesmí to
    # projít jako „záloha proběhla": nešifrovaná záloha na takovém úložišti
    # vypadá jako splněná povinnost a přitom je to únik.
    "not_encrypted": (
        "⛔ Záloha se ohlásila jako hotová, ale NENÍ ZAŠIFROVANÁ. Na NASu "
        "(sdílený, bez autentizace) tím leží šifrovací klíče i zdravotní data "
        "čitelně. ⛔ Řešte to hned — je to únik, ne jen provozní chyba."
    ),
}

#: Kolik hodin do budoucnosti se ještě toleruje, než razítko prohlásíme za
#: nedůvěryhodné. Malý posun hodin/pásma nemá dělat poplach ani „nevím".
_FUTURE_TOLERANCE_HOURS = 1.0


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # Naivní razítko bereme jako UTC — skripty píšou `date -u`, ale kdyby
    # někdo zapsal čas bez zóny, je lepší počítat s UTC než spadnout.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _int_or_none(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


#: Pole navíc, která nese status zálohy CELÉHO SERVERU
#: (`scripts/server/backup-server.sh`). ⭐ Držené tady, a ne v šabloně, aby
#: karta i poplach četly týž seznam a nemohly se rozejít.
SERVER_BACKUP_KEYS = (
    "encrypted",
    "cipher",
    "verified",
    "docker_root_bytes",
    "volumes_count",
    "volumes_bytes",
    "total_bytes",
    "tar_warnings",
    "ha_synced",
    "retention_deleted",
    "excluded",
    # ⭐ 2026-09-03: `push` (server tlačí na NAS) vs `local` (archiv zůstane na
    # serveru a NAS si ho přijde vzít). ⛔ Musí být VIDĚT — jinak by po otočení
    # směru karta tvrdila „na NASu", i když by archiv ležel na serveru.
    "mode",
)


def read_status(
    path: str | Path,
    *,
    stale_after_hours: float,
    now: datetime | None = None,
    required_positive: tuple[str, ...] = ("db_bytes", "uploads_bytes"),
    require_true: tuple[str, ...] = (),
    extra_keys: tuple[str, ...] = (),
    subject: str = "kopie",
    log_path: str = "",
    failures_path: "str | Path | None" = None,
) -> dict[str, object]:
    """Přečti status soubor zálohy. ⛔ NIKDY nevyhazuje — vrací tři stavy.

    Výsledek je čistý slovník (⛔ ne dataclass), aby ho šlo bez překladu
    předat šabloně i testu a aby se stejně jako u ostatních zdrojů dalo
    v Jinja psát ``nas.state``.

    ``required_positive``
        Pole, jejichž **nula znamená poruchu** (prázdná záloha vypadá jako
        splněná povinnost). ⚠️ Je to parametr, ⛔ ne konstanta: u kopie na NAS
        je to ``db_bytes``/``uploads_bytes``, u zálohy serveru
        ``docker_root_bytes``. ⭐ A ⛔ ZÁMĚRNĚ tam nepatří všechno, co je
        v souboru — ``model_registry_bytes`` i ``volumes_count`` smějí být
        legitimně nulové.
    ``require_true``
        Pole, která musí být ``true``, jinak je to **prokázaná porucha**
        (⛔ ne „nevíme"). Používá se na ``encrypted`` u zálohy serveru — viz
        ``REASON_LABELS["not_encrypted"]``.
    ``extra_keys``
        Další pole, která se jen propíšou do výsledku pro obrazovku.
    ``log_path``
        ⭐ 2026-09-10. Log **toho** skriptu, který tuhle potvrzenku píše —
        dosadí se do popisku u ⏳ ``stale``. ⛔ Není to kosmetika: potvrzenka
        je jen ZÁZNAM o práci a všechny tři skripty ji zapisují fail-open,
        takže ⭐ **jediné místo, kde je vidět, co se té noci opravdu stalo, je
        log**. ⚠️ 10. 9. 2026 majitel hledal poruchu, která byla vyvrácená na
        prvním řádku logu — ⇒ cesta patří do popisku, ⛔ ne do runbooku.
    """
    moment = now or datetime.now(timezone.utc)
    result: dict[str, object] = {
        "state": STATE_UNKNOWN,
        "reason": "not_mounted",
        "path": str(path),
        "stale_after_hours": stale_after_hours,
        "finished_at": None,
        "age_hours": None,
        "source_age_hours": None,
        "db_bytes": None,
        "uploads_bytes": None,
        "model_registry_bytes": None,
        "copied": None,
        "skipped": None,
        "dest": None,
        "mount": None,
        "fstype": None,
    }
    for key in extra_keys:
        result[key] = None

    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return _labelled(result, subject, log_path)
    except (OSError, UnicodeDecodeError):
        # Práva, rozbitý mount, cokoli. ⛔ Neuhodneme co → „nevíme", ne porucha.
        result["reason"] = "unreadable"
        return _labelled(result, subject, log_path)

    try:
        data = json.loads(raw)
    except ValueError:
        result["reason"] = "unparseable"
        return _labelled(result, subject, log_path)
    if not isinstance(data, dict):
        result["reason"] = "unparseable"
        return _labelled(result, subject, log_path)

    finished = _parse_iso(data.get("finished_at"))
    if finished is None:
        result["reason"] = "unparseable"
        return _labelled(result, subject, log_path)

    # Údaje se vyplní i u poruchy — když kopie zestárla, je jméno cíle a
    # velikost té POSLEDNÍ povedené kopie přesně to, co člověk potřebuje vidět.
    result.update(
        {
            "finished_at": data.get("finished_at"),
            "source_age_hours": _int_or_none(data.get("source_age_hours")),
            "db_bytes": _int_or_none(data.get("db_bytes")),
            "uploads_bytes": _int_or_none(data.get("uploads_bytes")),
            "model_registry_bytes": _int_or_none(data.get("model_registry_bytes")),
            "copied": _int_or_none(data.get("copied")),
            "skipped": _int_or_none(data.get("skipped")),
            "dest": data.get("dest") if isinstance(data.get("dest"), str) else None,
            "mount": data.get("mount") if isinstance(data.get("mount"), str) else None,
            "fstype": data.get("fstype") if isinstance(data.get("fstype"), str) else None,
        }
    )
    for key in extra_keys:
        value = data.get(key)
        if isinstance(value, bool) or isinstance(value, str):
            result[key] = value
        elif isinstance(value, (int, float)):
            result[key] = _int_or_none(value)

    age_hours = (moment - finished).total_seconds() / 3600.0
    if age_hours < -_FUTURE_TOLERANCE_HOURS:
        result["reason"] = "clock_skew"
        return _labelled(result, subject, log_path)
    result["age_hours"] = round(age_hours, 2)

    # ⛔ ŠIFROVÁNÍ SE TESTUJE PRVNÍ. Nezašifrovaná záloha na sdíleném NASu je
    # únik, ⛔ ne provozní drobnost — a nesmí ji zastínit ani „je zestárlá".
    for key in require_true:
        if result.get(key) is not True:
            result["state"] = STATE_ERROR
            result["reason"] = "not_encrypted" if key == "encrypted" else "empty_artifact"
            return _labelled(result, subject, log_path)

    # ⚠️ `model_registry_bytes` (a u serveru `volumes_count`) se ZÁMĚRNĚ
    # netestují — nula je u nich legitimní stav.
    if any(
        result.get(key) is not None and result.get(key) <= 0  # type: ignore[operator]
        for key in required_positive
    ):
        result["state"] = STATE_ERROR
        result["reason"] = "empty_artifact"
        return _labelled(result, subject, log_path)

    if age_hours > stale_after_hours:
        result["state"] = STATE_ERROR
        # ⭐ 2026-09-21 — ZESTÁRLÁ POTVRZENKA UŽ NEMUSÍ ZNAMENAT ❔ „nevíme".
        # ⚠️ (V5-D, 26. 9.: deník se od té doby čte i nad čerstvou
        # potvrzenkou — viz blok za touhle větví.)
        # ⚠️ `consecutive >= 1` je DŮKAZ poruchy; `None` i `0` jsou
        # ❔ „o žádném selhání nevíme" ⇒ zůstává `stale`.
        denik = precti_denik(failures_path)
        pocet = denik.get("consecutive")
        if isinstance(pocet, int) and pocet >= 1:
            result["reason"] = "failing"
            result["failures_count"] = pocet
            result["last_error"] = denik.get("last_error")
            result["failed_at"] = denik.get("failed_at")
        else:
            result["reason"] = "stale"
        return _labelled(result, subject, log_path)

    # ⭐ V5-D (SECOPS17, Q24 A, 26. 9. 2026): deník se čte ⭐ I NAD ČERSTVOU
    # potvrzenkou. ⛔ Premisa „u čerstvé potvrzenky je deník nepodstatný"
    # (21. 9.) neplatila: selhání NOVĚJŠÍ než poslední úspěch je přesně ta
    # zpráva, která má být vidět hned. ⚠️ Starší selhání (už spravené
    # úspěchem) ⛔ nebarví nic — viz :func:`selhani_po_potvrzence`.
    if failures_path is not None:
        denik = precti_denik(failures_path)
        if selhani_po_potvrzence(denik, finished):
            result["state"] = STATE_ERROR
            result["reason"] = "failing"
            result["failing_po_uspechu"] = True
            result["failures_count"] = denik.get("consecutive")
            result["last_error"] = denik.get("last_error")
            result["failed_at"] = denik.get("failed_at")
            return _labelled(result, subject, log_path)

    result["state"] = STATE_OK
    result["reason"] = "fresh"
    # ⚠️ `subject` se sem doplnil 8. 9. 2026. ⛔ Do té doby tahle JEDINÁ větev
    # ze šesti brala výchozí „kopie" — u záloh to náhodou sedělo, takže si
    # toho nikdo nevšiml, a certifikát pak hlásil „kopie prokazatelně doběhla
    # a byla ověřená na cíli". ⭐ Výchozí hodnota, která je pro tři ze čtyř
    # volajících správná, je ⛔ past, ⛔ ne pohodlí.
    return _labelled(result, subject, log_path)


def _labelled(
    result: dict[str, object], subject: str = "kopie", log_path: str = ""
) -> dict[str, object]:
    klic = str(result["reason"])
    if klic == "failing" and result.get("failing_po_uspechu"):
        klic = "failing_po_uspechu"  # ⭐ V5-D — viz REASON_LABELS
    raw = REASON_LABELS.get(klic, klic)
    stari = result.get("age_hours")
    # ⛔ `format` nesmí shodit render kvůli textu — neznámý placeholder radši
    # necháme být, než abychom přišli o celou obrazovku Systém.
    # ⚠️ ``log`` bez hodnoty se dosadí jako obecná věta, ⛔ ne jako prázdno:
    # „podívej se do " a tečka by vypadalo jako uříznutý text.
    try:
        result["reason_label"] = raw.format(
            subject=subject,
            log=log_path or "logu toho skriptu na serveru",
            # ⚠️ Dosazují se i u popisků, které je nepoužijí — `format` je
            # ignoruje. ⛔ Chybějící klíč by naopak shodil celý popisek.
            pocet=result.get("failures_count") or "?",
            # ⭐ ❔ „nevíme" ⛔ není prázdný řetězec: prázdno by v textu
            # vypadalo jako uříznutá věta.
            chyba=result.get("last_error") or "⛔ skript ji nezapsal",
            stari=(
                f"{stari:.0f}"
                if isinstance(stari, (int, float)) and not isinstance(stari, bool)
                else "?"
            ),
        )
    except (KeyError, IndexError, ValueError):
        result["reason_label"] = raw
    return result


#: ⭐ 2026-09-10 — POPISKY SPECIFICKÉ PRO KOPII NA NAS.
#:
#: ⛔ Sdílené :data:`REASON_LABELS` u ``stale`` tvrdila *„kopie přestala
#: chodit"*. ⚠️ To je **víc, než se z potvrzenky dá vyčíst** — a 10. 9. 2026 to
#: byla prokazatelně **nepravda** (kopie běžely každou noc, jen se nedal přepsat
#: záznam o nich). ⭐ Stejný trik jako u certifikátu (:data:`_CERT_REASON_LABELS`):
#: doména si přepíše jen ty popisky, které pro ni obecné znění zkresluje.
#: ⛔ Ostatní karty (hlavní záloha, záloha serveru) se tím ⛔ NEMĚNÍ.
_NAS_REASON_LABELS = {
    # ⭐ Tady se tvrdit SMÍ: `backup-to-nas.sh` píše potvrzenku až po tom, co
    # na CÍLI porovná velikost a pustí `gzip -t`. ⇒ „ověřená na cíli" je fakt,
    # ⛔ ne fráze. (Obecné znění v :data:`REASON_LABELS` je od 10. 9. slabší,
    # protože u hlavní zálohy by lhalo — viz komentář tam.)
    "fresh": (
        "Potvrzenka je čerstvá — kopie doběhla a byla ověřená NA NASU "
        "(velikost + gzip -t), ⛔ ne jen odeslána."
    ),
    "stale": (
        "❔ Potvrzenka zestárla nad práh — ⛔ to NEZNAMENÁ, že kopie neproběhla. "
        "Znamená to, že o ní NEMÁME ČERSTVÝ DŮKAZ. Skript backup-to-nas.sh je "
        "při zápisu potvrzenky fail-open: když do souboru nemůže zapsat "
        "(typicky mu deploy přepsal vlastníka), ⭐ kopíruje dál a jen si "
        "postěžuje do logu. ⇒ ⭐ PRVNÍ KROK: podívejte se na serveru do "
        f"{NAS_COPY_LOG_PATH} — tam je vidět, jestli kopie té noci doběhla. "
        "⚠️ Teprve když v logu kopie NENÍ, hledejte příčinu: spadlý NFS mount, "
        "plný NAS, vypnutý cron 4:20."
    ),
}


def choose_nas_copy(push: dict[str, object]) -> dict[str, object]:
    """⭐ Druhá kopie dat: **existuje čerstvý důkaz, že vznikla?**

    ⭐ CO TA FUNKCE DĚLÁ: k přečtenému statusu doplní ``mechanism`` (⭐ jak
    kopie vznikla) a ``push_*`` údaje pro kartu na `/system`. Chování je
    jednoduché a ⛔ ZÁMĚRNĚ nemá žádnou volbu:

      * potvrzenka se dala **přečíst** (✅ čerstvá / ⛔ prázdná / ⏳ zestárlá)
        → ``mechanism = "push"``,
      * potvrzenka **není / nejde přečíst / nedává smysl** → ``mechanism = None``.
        ⛔ Nevíme, že cokoli funguje — a karta ⛔ nesmí tvrdit víc, než ví.
        ⇒ pomlčka na řádku „Jak druhá kopie vzniká", ⛔ ne „push".

    ⭐ A od 2026-09-10 dělá ⭐ **druhou** věc, kvůli které vůbec existuje:
    přeznačuje ⏳ ``stale`` z ⛔ ``error`` na ❔ ``unknown`` — viz komentář
    v těle funkce. ⛔ Poplach tím ⛔ nemizí, ⭐ mění se jen to, **co tvrdí**.

    ⛔⛔ HISTORIE, KTEROU JE POTŘEBA ZNÁT (⛔ ne kosmetika)
    ------------------------------------------------------
    3. 9. 2026 tahle funkce **skládala dvě** potvrzenky: `nas_copy_status.json`
    (server tlačí) a `nas_pull_status.json` (NAS si tahá přes SSH); vyhrávala
    čerstvější. ⛔ Varianta „pull" byla **téhož dne zamítnuta** nezávislou
    revizí (`rsync` bez `--ignore-existing` přepisuje na místě ⇒ ransomware ze
    serveru by se propsal i na NAS) a ⛔ **nikdy neběžela** — ten druhý soubor
    tedy nikdy nevznikl. Kód pro něj byl **mrtvý** a odstranil se 4. 9. 2026
    (dohled 1.9.2). ⭐ Chování zůstalo **bit po bitu totéž**: s trvale chybějící
    druhou potvrzenkou vracela stará funkce vždycky push.
    📌 Náhrada „pullu" = **nezměnitelný adresář na NASu**,
    `docs/prirucka/54-ARCHITEKTURA-ZALOH.md`. **Push zůstává.**

    ⚠️ ⛔ **Kdyby se směr záloh někdy přece jen otáčel, ⛔ NEOTÁČEJ ho tady.**
    Karta by v mezidobí buď svítila červeně nad funkčním systémem, nebo by
    druhá kopie neměla žádného pozorovatele — obojí je horší než dnešek.
    ⭐ Správně je nejdřív **nezávislý hlásič venku** (healthchecks.io), teprve
    pak vypnout to staré.
    """
    chosen = dict(push)
    puvodni_stav = chosen.get("state")
    # ⛔ `mechanism` se počítá z PŮVODNÍHO stavu, ⛔ ne z toho přeznačeného níž.
    # Zestárlou potvrzenku pořád UMÍME přečíst, takže pořád víme, ČÍM ta
    # poslední kopie vznikla. ⚠️ A hlavně: kdyby `mechanism` spadlo na `None`,
    # šablona by schovala celý blok s velikostmi, cílem a počty — ⛔ tedy právě
    # ty údaje, které člověk při poruše potřebuje nejvíc.
    chosen["mechanism"] = None if puvodni_stav == STATE_UNKNOWN else "push"

    # ── ⭐⭐ 2026-09-10: ZESTÁRLÁ POTVRZENKA = ❔ NEVÍME, ⛔ NE ⛔ PORUCHA ────
    #
    # 🪤 CO SE STALO: 10. 9. ve 12:13 a 14:33 dorazilo do telefonu „KOPIE ZÁLOH
    # NA NAS NEPROBĚHLA". ⛔ Byla to **nepravda** — log dokládá kopii každou noc
    # (7.–10. 9. ve 4:20, všechny tři soubory „zkopírován a ověřen"). Skutečná
    # příčina: `chown -R` v deployi přepsal potvrzence vlastníka, skript ji od
    # 9. 9. nemohl přepsat a — protože je při zápisu **fail-open** — kopíroval
    # dál a jen zalogoval „status přeskočen".
    #
    # ⭐ DVĚ RŮZNÉ VĚCI, KTERÉ SE TU MÍCHALY DO JEDNÉ:
    #     „kopie neproběhla"  … tvrzení o SVĚTĚ    ⇒ dohled to ⛔ NEVÍ
    #     „nemám důkaz"       … tvrzení o SOBĚ     ⇒ ⭐ tohle ví
    # ⇒ Karta ukáže ❔, ⛔ ne ⛔/červenou. ⚠️ To ⛔ NENÍ změkčení: `state`
    #   `unknown` je ve `policy.WARNING_STATES`, takže platformu pořád zbarví
    #   (žlutě) — a **poplach jde ven dál**, jen s textem „NEVÍME"
    #   (`alerting.WAKE_ON_STALE_UNKNOWN`). ⭐ Cílem ⛔ není méně poplachů,
    #   ⭐ cílem je poplach, který **říká pravdu**.
    #
    # ⛔ ASYMETRIE, KTERÁ JE ZÁMĚR: `backup` (hlavní záloha) a `server_backup`
    # se takhle ⛔ NEPŘEZNAČUJÍ. U nich stará potvrzenka znamená, že možná
    # ⛔ neexistuje ŽÁDNÁ kopie dat — a takové rozhodnutí se dělá zvlášť,
    # ⛔ ne mimochodem v opravě textu druhé kopie.
    if puvodni_stav == STATE_ERROR and chosen.get("reason") == "stale":
        chosen["state"] = STATE_UNKNOWN

    # ⭐ Cesta a stav jdou na kartu VŽDY — z „nevíme" pak jde poznat, KDE to
    # dohled uvnitř kontejneru hledal, ⛔ místo hádání. (Přesně tuhle past už
    # tu byl `alert-deadman-ping-url`: na hostu byl, nemountoval se, a
    # v dohledu to vypadalo k nerozeznání od „nikdy nenastaveno".)
    chosen["push_path"] = push.get("path")
    # ⛔ ZÁMĚRNĚ přeznačený stav, ⛔ ne ten syrový: kdyby karta ukazovala ❔ a
    # tenhle údaj vedle ⛔, čtenář by nevěděl, kterému z nich věřit.
    chosen["push_state"] = chosen.get("state")
    chosen["push_age_hours"] = push.get("age_hours")
    _nas_labelled(chosen)
    return chosen


def _nas_labelled(result: dict[str, object]) -> dict[str, object]:
    """⭐ Přepíše popisek na ten specifický pro kopii na NAS, ⛔ když existuje."""
    popisek = _NAS_REASON_LABELS.get(str(result.get("reason")))
    if popisek:
        result["reason_label"] = popisek
    return result


#: ⭐ 2026-09-10 — POPISEK SPECIFICKÝ PRO ZÁLOHU CELÉHO SERVERU.
#: ⛔ Jen ``fresh``: `backup-server.sh` archiv po zašifrování **rozšifruje
#: a rozbalí** (`verify_archive`, `:789`), takže na rozdíl od hlavní zálohy
#: doopravdy ví, že jde otevřít. ⭐ Obecné znění to od 10. 9. netvrdí (u hlavní
#: zálohy by lhalo), tak se to sem vrací tam, kde to platí.
#: ⚠️ ``stale`` se ZÁMĚRNĚ **nepřepisuje** — obecné znění je pro něj správné
#: a doplní se mu jen cesta k logu přes ``log_path``. ⛔ Jeden text míň, který
#: se může rozejít.
_SERVER_BACKUP_REASON_LABELS = {
    "fresh": (
        "Potvrzenka je čerstvá — záloha serveru doběhla a archiv byl "
        "ověřený ROZŠIFROVÁNÍM a rozbalením, ⛔ ne jen vytvořen."
    ),
}


def _server_backup_labelled(result: dict[str, object]) -> dict[str, object]:
    """⭐ Totéž co :func:`_nas_labelled`, jen pro zálohu serveru."""
    popisek = _SERVER_BACKUP_REASON_LABELS.get(str(result.get("reason")))
    if popisek:
        result["reason_label"] = popisek
    return result


def read_cert_status(
    path: str | Path,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """🔐 Potvrzenka o TLS certifikátu — ⛔ nikdy nevyhazuje, tři stavy.

    ⭐ PROČ TO NENÍ JEN `read_status`
    U záloh je otázka *„proběhlo to nedávno?"*. Tady jsou otázky **dvě**
    a ta druhá je důležitější:

      1. ⭐ **Díváme se ještě vůbec?** → stáří potvrzenky (to umí `read_status`)
      2. ⭐⭐ **Je ten certifikát v pořádku?** → ``days_left`` a ``issuer``

    ⚠️ Rozdíl proti zálohám: stará potvrzenka ⛔ **neznamená** propadlý
    certifikát. Znamená, že jsme se přestali dívat. ⇒ `unknown`, ⛔ ne poplach.

    🪤 A ⛔ **`days_left` samo o sobě NESTAČÍ.** Kdyby nginx spadl na
    self-signed certifikát (10 let platnosti), vypadalo by to ⭐ výborně —
    a Garmin Connect Mobile by server přesto odmítl, protože vyžaduje
    **veřejnou CA**. ⇒ Kontroluje se i vydavatel.

    ⭐ Práh 21 dní se neptá „blíží se konec?", ale **„selhala automatika?"**:
    certbot obnovuje při 30 zbývajících dnech, takže pod 21 dny je obnova
    zpožděná o víc než týden.

    ⭐⭐ A ZESTÁRLÁ POTVRZENKA SE ŘEŠÍ JINAK NEŽ U ZÁLOH
    ------------------------------------------------------
    U záloh znamená starý status **prokázanou poruchu** ⇒ ⛔ poplach.
    Tady by to bylo ⛔ **lež**: certifikát může být v naprostém pořádku, jen
    jsme se přestali dívat. ⇒ ❔ `unknown`, ⛔ nebudíme.

    🪤 ⛔ **Jenže „❔ navždy" je tady NEBEZPEČNÉ.** Kdyby cron umřel, karta by
    tiše svítila ❔ a certifikát by za pár týdnů propadl — ⛔ přesně to selhání,
    kvůli kterému tahle karta vznikla.

    ⭐ Řešení: **datum expirace je absolutní fakt.** Ten se tím, že jsme
    přestali měřit, ⛔ nezmění. Ze starého razítka a starého ``days_left``
    se tedy spočítá, kolik dní zbývá **dnes** — a pod prahem je to ⛔ poplach
    i z týden staré potvrzenky.

    ⚠️ Ten dopočet umí jen **podstřelit**, ⛔ nikdy nadstřelit: kdyby mezitím
    proběhla obnova, skutečná rezerva by byla **větší**. ⇒ Cena za omyl je
    jeden zbytečný e-mail o tom, že **kontrola certifikátu je mrtvá** —
    ⭐ což je stejně pravda a stejně se to musí spravit.
    """
    base = read_status(
        path,
        stale_after_hours=CERT_STATUS_STALE_AFTER_HOURS,
        now=now,
        # ⛔ `days_left: 0` = vypršelo. Skript zápornou hodnotu ořízne na nulu
        # právě proto, aby to spadlo sem.
        required_positive=("days_left",),
        extra_keys=("host", "not_after", "days_left", "issuer", "verify_ok", "verify_code"),
        subject="kontrola certifikátu",
    )

    # ⭐ Práh cestuje S DATY, ⛔ ne přes globální `policy` v šabloně.
    # 🪤 Panel `/system` původně sahal na `policy.CERT_EXPIRY_WARN_DAYS` —
    # ⛔ jenže `policy` v globálech šablon VŮBEC NENÍ. ⇒ Jakmile by potvrzenka
    # existovala, celá stránka Systém by ⛔ spadla na `UndefinedError`.
    # ⚠️ Testy to nechytily, protože v nich byl certifikát vždycky ❔ a ta
    # větev se ⛔ nikdy nevyhodnotila. ⭐ Údaj, který obrazovka potřebuje,
    # patří do slovníku, který jí posíláme.
    base["warn_days"] = CERT_EXPIRY_WARN_DAYS

    stav = base.get("state")
    duvod = base.get("reason")

    # ⛔ Soubor není / nejde přečíst / nedává smysl ⇒ ❔ a ⛔ nic nedopočítáváme.
    if stav != STATE_OK and duvod != "stale":
        return _cert_labelled(base)

    dnu = base.get("days_left")
    vydavatel = base.get("issuer")

    if not isinstance(dnu, int):
        base["state"] = STATE_UNKNOWN
        base["reason"] = "no_days_left"
        return _cert_labelled(base)

    # ⭐ ZESTÁRLÁ POTVRZENKA: ⛔ z poruchy (jak to čte `read_status` u záloh)
    # se dělá ❔ — a ``days_left`` se dopočítá o uplynulé dny (viz docstring).
    if duvod == "stale":
        stari_h = base.get("age_hours")
        if isinstance(stari_h, (int, float)):
            dnu = max(0, dnu - int(stari_h // 24))
            base["days_left_extrapolated"] = dnu
        base["state"] = STATE_UNKNOWN

    # ⛔ Vydavatel se testuje jen z ČERSTVÉ potvrzenky — u staré nevíme, jestli
    # se mezitím nezměnil, a ⛔ tvrdit poruchu ze zastaralého údaje se nesmí.
    if duvod != "stale":
        # ⭐ V5-D (OPS02, 26. 9. 2026): skript ověřuje řetěz + jméno v TÉMŽE
        # spojení (`verify_ok`). ⛔ `false` = Garmin by ho odmítl ⇒ 🔴.
        if base.get("verify_ok") is False:
            base["state"] = STATE_ERROR
            base["reason"] = "verify_failed"
            return _cert_labelled(base)
        if isinstance(vydavatel, str) and vydavatel:
            if CERT_EXPECTED_ISSUER_CONTAINS.lower() not in vydavatel.lower():
                base["state"] = STATE_ERROR
                base["reason"] = "wrong_issuer"
                return _cert_labelled(base)
            if base.get("verify_ok") is not True:
                # ❔ Starší skript (bez `verify_ok`) nebo se ověření nezapsalo.
                base["state"] = STATE_UNKNOWN
                base["reason"] = "no_verify"
        else:
            # ⭐ V5-D (OPS02): prázdný / chybějící vydavatel ⛔ UŽ NENÍ ✅.
            # Do té doby se kontrola vydavatele prostě přeskočila ⇒ selhané
            # druhé spojení (`|| ISSUER=""`) vypadalo jako zdravý certifikát.
            base["state"] = STATE_UNKNOWN
            base["reason"] = "no_issuer"

    if dnu < CERT_EXPIRY_WARN_DAYS:
        # ⭐ Tohle přebije i ❔ ze zestárlé potvrzenky — ⛔ mlčet o docházejícím
        # certifikáty jen proto, že nám umřel cron, je ta horší ze dvou chyb.
        base["state"] = STATE_ERROR
        base["reason"] = "expiring_soon_stale" if duvod == "stale" else "expiring_soon"

    return _cert_labelled(base)


#: ⛔ Popisky ze záloh mluví o NFS mountu, plném NASu a „stavu záloh" —
#: u certifikátu by to byl ⛔ nesmysl, který pošle člověka hledat úplně jinam.
_CERT_REASON_LABELS = {
    "fresh": (
        "Certifikát byl změřen zvenku (tak, jak ho vidí Garmin) a má rezervu."
    ),
    "stale": (
        "❔ Potvrzenka je starší než práh — ⛔ neznamená to propadlý certifikát, "
        # ⚠️ 2026-09-10: bylo tu `**přestalo dívat**`. ⛔ `reason_label` se
        # vykresluje jako holý text ⇒ hvězdičky se vypisovaly doslova.
        "ale že se na něj PŘESTALO DÍVAT. Zkontrolujte cron 5:35 na serveru "
        "a mount cert_status.json v redeploy.sh."
    ),
    "expiring_soon": (
        "⛔ Certifikát dochází. Certbot obnovuje při 30 dnech, takže tohle "
        "znamená, že OBNOVA SELHALA — ⛔ ne že se blíží datum. Zbývají ~3 týdny: "
        "sudo certbot renew a ověřte, že je port 80 zvenku otevřený (HTTP-01)."
    ),
    "expiring_soon_stale": (
        "⛔ Certifikát dochází PODLE DOPOČTU ze zestárlé potvrzenky — a navíc "
        "je mrtvá i sama kontrola. ⚠️ Dopočet umí jen podstřelit (obnova by "
        "rezervu zvětšila), ⛔ takže první krok je změřit to ručně: "
        "openssl s_client -connect {host}:443."
    ),
    "wrong_issuer": (
        "⛔ Certifikát nevydala očekávaná autorita. Nejspíš nginx spadl na "
        "náhradní/self-signed cert — ⚠️ ten má platnost i 10 let, takže podle "
        "počtu dní vypadá výborně, a Garmin ho přesto ODMÍTNE."
    ),
    # ⭐ V5-D (OPS02, 26. 9. 2026) — tři nové důvody.
    "verify_failed": (
        "⛔ Certifikát NEPROŠEL OVĚŘENÍM (řetěz k důvěryhodné autoritě nebo "
        "jméno serveru) — přesně tak, jak se ptá Garmin, a Garmin ho ODMÍTNE, "
        "i když počet dní vypadá dobře. Důvod od openssl je v potvrzence "
        "(verify_code). Změř ručně: openssl s_client -connect "
        "{host}:443 -servername {host} -verify_hostname "
        "{host}."
    ),
    "no_issuer": (
        "❔ Potvrzenka nenese vydavatele certifikátu — kontrola se nedozvěděla, "
        "KDO certifikát vydal, takže ⛔ nejde tvrdit, že je v pořádku. "
        "Spusťte scripts/check-cert-expiry.sh ručně a podívejte se na výstup."
    ),
    "no_verify": (
        "❔ Potvrzenka nenese výsledek ověření řetězu a jména (verify_ok) — "
        "zřejmě ji psala starší verze skriptu. Počet dní i vydavatel vypadají "
        "dobře, ⛔ ale ověřené to není. Další běh (cron 5:35) to doplní."
    ),
    "no_days_left": (
        "❔ Potvrzenka neobsahuje počet dní — zřejmě ji psala starší verze "
        "skriptu. Spusťte scripts/check-cert-expiry.sh znovu."
    ),
    "not_mounted": (
        "❔ Potvrzenka v kontejneru není. Buď kontrola nikdy neběžela "
        "(chybí cron 5:35), nebo soubor na hostu je, ale nedoletěl mountem "
        "(viz deploy/redeploy.sh)."
    ),
}


def _host_certifikatu(result: dict[str, object]) -> str:
    """⭐ VV-D2 (29. 10. 2026): jméno serveru do návodu ``openssl`` — ⛔ už ne
    doména majitele natvrdo. Pořadí: host z potvrzenky (změřil ho skript) →
    ``DASHBOARD_PUBLIC_SERVER_HOST`` → zástupný text (nenastaveno)."""
    from app.config import ZASTUPNA_ADRESA_SERVERU, verejny_host_serveru

    host = str(result.get("host") or "").strip()
    if host and all(ch.isalnum() or ch in ".-" for ch in host):
        return host
    return verejny_host_serveru() or ZASTUPNA_ADRESA_SERVERU


def _cert_labelled(result: dict[str, object]) -> dict[str, object]:
    """⭐ Přepíše popisek na certifikátový, ⛔ když pro ten důvod existuje."""
    popisek = _CERT_REASON_LABELS.get(str(result.get("reason")))
    if popisek:
        result["reason_label"] = popisek.replace("{host}", _host_certifikatu(result))
    return result


#: 🧹 V5-Z3 (26. 9. 2026): texty pro DOLOŽENÉ selhání úklidu (deník
#: ``cleanup_failures.json``). ⚠️ Vlastní, ⛔ ne obecné z :data:`REASON_LABELS`:
#: ty jsou v ženském rodě („{subject} SELHALA", „poslední DOBRÁ {subject}")
#: a „úklid" je mužského rodu. ⚠️ Holý text (šablona ho nevykresluje přes
#: `note_html`) ⇒ ⛔ žádné `**`.
_CLEANUP_FAILING_LABELS = {
    "failing": (
        "🔴 Úklid dat SELHAL {pocet}× PO SOBĚ — ⛔ tohle NENÍ „nevíme“. "
        "Skript to sám hlásí (data/cleanup_failures.json). Poslední chyba: {chyba} "
        "⇒ celý průběh je v {log}. Data pacienta mezitím leží déle, než slibujeme."
    ),
    "failing_po_uspechu": (
        "🔴 POSLEDNÍ POKUS SELHAL ({pocet}× po sobě) — ⛔ tohle NENÍ ✅ ani "
        "„nevíme“: skript to sám hlásí. Poslední DOLOŽENÝ úklid je {stari} h "
        "starý (potvrzenka je z doby PŘED selháním). Poslední chyba: {chyba} "
        "⇒ celý průběh je v {log}."
    ),
}


def _cleanup_failing_labelled(result: dict[str, object]) -> dict[str, object]:
    """⭐ Přepíše popisek `failing` na úklidový (mužský rod). Jinak nic nemění."""
    if result.get("reason") != "failing":
        return result
    klic = "failing_po_uspechu" if result.get("failing_po_uspechu") else "failing"
    pocet = result.get("failures_count")
    chyba = result.get("last_error")
    stari = result.get("age_hours")
    result["reason_label"] = _CLEANUP_FAILING_LABELS[klic].format(
        pocet=pocet if isinstance(pocet, int) else "?",
        chyba=chyba if isinstance(chyba, str) and chyba else "(skript důvod nezapsal)",
        log=CLEANUP_LOG_PATH,
        stari=f"{stari:.0f}" if isinstance(stari, (int, float)) else "?",
    )
    return result


def read_cleanup_status(
    path: str | Path,
    *,
    now: datetime | None = None,
    failures_path: "str | Path | None" = None,
) -> dict[str, object]:
    """🧹 Potvrzenka o ÚKLIDU dat — ⛔ nikdy nevyhazuje, tři stavy.

    ⭐ PROČ JE TOHLE NEJJEDNODUŠŠÍ ZE VŠECH PĚTI
    Úklid nemá co doložit velikostí ani vydavatelem. Jediná otázka zní
    **„proběhl nedávno?"** ⇒ čistý `read_status` bez dopočtů.

    ⛔⛔ A PROTO TAKY ⛔ ŽÁDNÉ ``required_positive``
    Výchozí hodnota `read_status` je ``("db_bytes", "uploads_bytes")`` — pole,
    která tahle potvrzenka ⛔ VŮBEC NEMÁ. Kdyby se sem výchozí hodnota pustila,
    karta by hlásila ⛔ **poruchu pokaždé**, i když úklid proběhl bez chybičky.
    🪤 Přesně ta past, kterou 8. 9. odhalil certifikát a 10. 9. hlavní záloha:
    ⭐ *výchozí hodnota, která je pro většinu volajících správná, je past.*

    ⚠️⚠️ TÝDENNÍ KADENCE, ⛔ NE DENNÍ
    Cron je `0 4 * * 0` (neděle 4:00) ⇒ práh `CLEANUP_STALE_AFTER_HOURS`
    je **180 h**, ⛔ ne 36–52 h jako u záloh. S denním prahem by karta svítila
    oranžově šest dní v týdnu a ⭐ naučila by člověka barvu přehlížet.

    ⛔⛔ CO SE ⛔ NESMÍ ŘÍCT
    `scripts/cleanup.sh:70-83` zapisuje potvrzenku **fail-open** (když soubor
    nejde zapsat, jen si to poznamená do logu a běží dál) ⇒ chybějící nebo
    stará potvrzenka pokrývá i stav „uklidilo se a jen o tom nevíme".
    ⇒ Smí se říct nejvýš **„NEVÍME, jestli úklid proběhl"**,
    ⛔ NIKDY „úklid NEPROBĚHL". 📌 Táž úvaha jako `PROVEN_FAILURE_REASONS`.

    ⭐⭐ ALE POZOR — ⛔ „NEVÍME" ⛔ NEZNAMENÁ „MLČET"
    ------------------------------------------------
    Zestárlá potvrzenka zůstává ⛔ ``error`` (⛔ ⭐ nepřeznačuje se na ❔ jako
    u kopie na NAS a u certifikátu) ⇒ **poplach dorazí**. Je to přesně to
    rozdělení, které dostaly 10. 9. hlavní záloha a záloha serveru:
    ⭐ *mění se PRAVDIVOST textu, ⛔ ne naléhavost ani práh.*

    🪤 Kdyby se tu z `error` udělalo ❔, komponenta by vypadla ze všech
    poplachů (`_apply_backup_files` propouští jen `ok`/`error` plus
    ``WAKE_ON_STALE_UNKNOWN``) a vznikla by ⛔ **další pojistka, která mlčí** —
    tedy přesně ta třída poruchy, kvůli které tahle karta vůbec vzniká.
    ⇒ ``cleanup`` ⛔ nepotřebuje být ve ``WAKE_ON_STALE_UNKNOWN``: budí ⭐ sám.

    ⚠️ ROZDÍL MEZI „CHYBÍ" A „JE STARÁ" — a je podstatný:
      · soubor ⛔ vůbec není / nejde přečíst ⇒ ❔ ``not_mounted`` ⇒ ⛔ NEBUDÍ
        (to je porucha POZOROVATELE, ⛔ ne úklidu — vidět je na `/system`)
      · potvrzenka existuje, ale je stará ⇒ ⛔ ``error`` ⇒ ⭐ BUDÍ
        („důkaz jsme měli a přestali ho dostávat" je ⭐ ZMĚNA)

    ⭐⭐ 2026-09-26 (V5-Z3) — TŘETÍ STAV: DOLOŽENÉ SELHÁNÍ
    Od V5-A (OPS01) `cleanup.sh` při selhání ⛔ nezapíše potvrzenku a zapíše
    deník ``cleanup_failures.json``. ``failures_path`` ho sem přivede stejnou
    cestou jako u kopie na NAS (``read_status``): ``consecutive >= 1`` nad
    starou potvrzenkou, nebo selhání NOVĚJŠÍ než čerstvá potvrzenka ⇒
    🔴 ``failing`` („úklid SELHAL N×"). ⛔ Chybějící deník / nula ⇒ beze změny.
    """
    return _cleanup_failing_labelled(
        read_status(
            path,
            stale_after_hours=CLEANUP_STALE_AFTER_HOURS,
            now=now,
            # ⛔ ZÁMĚRNĚ PRÁZDNÉ — viz docstring. Potvrzenka má jen `finished_at`.
            required_positive=(),
            subject="úklid dat",
            log_path=CLEANUP_LOG_PATH,
            failures_path=failures_path,
        )
    )


def snapshot(
    *,
    backup_path: str | Path,
    nas_copy_path: str | Path,
    server_backup_path: str | Path,
    cert_path: str | Path,
    cleanup_path: str | Path,
    now: datetime | None = None,
    # ⭐ 2026-09-21 — deníky selhání. ⚠️ ZÁMĚRNĚ volitelné (na rozdíl od
    # `server_backup_path`): u nich je „chybí" legitimní stav — skript je
    # zakládá až při prvním selhání, a to je ❔ „nevíme", ⛔ ne porucha.
    nas_copy_failures_path: "str | Path | None" = None,
    server_backup_failures_path: "str | Path | None" = None,
    # 🧹 2026-09-26 (V5-Z3): deník selhání úklidu (`scripts/cleanup.sh`).
    cleanup_failures_path: "str | Path | None" = None,
) -> dict[str, dict[str, object]]:
    """Všech **pět** potvrzenek naráz — pro `/system` i pro hlídač alertů.

    ⚠️ 17. 9. 2026: tahle věta říkala „všechny tři" ještě ve chvíli, kdy jich
    bylo pět. ⭐ Počet v popisu ⛔ nevydrží; drží se tu proto, že je to JEDINÉ
    místo, kde je seznam úplný — a rozejití s ním hlídá test.

    ⭐ JEDNA funkce pro obrazovku i pro poplach je záměr: kdyby to byly dvě
    cesty, mohly by se rozejít a dashboard by ukazoval něco jiného, než na
    co se posílá webhook.

    ⚠️ ``server_backup_path`` je ZÁMĚRNĚ **povinný** parametr, ⛔ ne volitelný
    s výchozí hodnotou. Volitelný by dovolil, aby na někoho nový zdroj tiše
    „zapomněl" — a přesně tak vypadá porucha, kterou tenhle modul existuje
    odhalovat.
    """
    return {
        # ⭐ 2026-09-10: ⛔ UŽ NE výchozí `subject="kopie"`.
        # 🪤 Hlavní záloha ⛔ NENÍ kopie a ⛔ nemá cíl — a přesto o sobě do
        # dneška na `/system` psala „kopie prokazatelně doběhla a byla ověřená
        # na cíli". ⚠️ Je to TÁŽ past, kterou 8. 9. odhalil certifikát: výchozí
        # hodnota, která je pro většinu volajících správná, je ⛔ past.
        "backup": read_status(
            backup_path,
            stale_after_hours=BACKUP_STALE_AFTER_HOURS,
            now=now,
            subject="záloha",
            log_path=BACKUP_LOG_PATH,
        ),
        # ⭐ Druhá kopie dat (`scripts/backup-to-nas.sh`, cron 4:20).
        "backup_nas": choose_nas_copy(
            read_status(
                nas_copy_path,
                stale_after_hours=NAS_COPY_STALE_AFTER_HOURS,
                now=now,
                log_path=NAS_COPY_LOG_PATH,
                failures_path=nas_copy_failures_path,
            )
        ),
        # ⭐ 2026-09-02: ZÁLOHA CELÉHO SERVERU (`scripts/server/backup-server.sh`).
        # Jiná pole než u těch dvou výš, proto vlastní `required_positive`
        # a `require_true` — viz docstring `read_status`.
        "server_backup": _server_backup_labelled(
            read_status(
                server_backup_path,
                stale_after_hours=SERVER_BACKUP_STALE_AFTER_HOURS,
                now=now,
                required_positive=("docker_root_bytes",),
                require_true=("encrypted",),
                extra_keys=SERVER_BACKUP_KEYS,
                subject="záloha serveru",
                log_path=SERVER_BACKUP_LOG_PATH,
                failures_path=server_backup_failures_path,
            )
        ),
        # 🔐 2026-09-08: PLATNOST TLS CERTIFIKÁTU (`scripts/check-cert-expiry.sh`).
        # ⭐ Měří se ZVENKU, tedy tak, jak se ptá Garmin — a proto to sem patří
        # vedle záloh: je to další věc, která umí tiše přestat fungovat a
        # projeví se až tím, že hodinky mlčí.
        "cert": read_cert_status(cert_path, now=now),
        # 🧹 2026-09-17: ÚKLID DAT (`scripts/cleanup.sh`, cron **neděle 4:00**).
        # ⭐ Potvrzenka se psala od 26. 8. a ⛔ nikdo ji nečetl — vypadalo to
        # jako hotová funkce, protože zapisovatel existoval. ⭐ *Potvrzenka bez
        # čtenáře není potvrzenka.*
        # ⚠️ ⛔ POSLEDNÍ v pořadí schválně: pořadí tohoto slovníku je pořadí
        # webhooků (viz `_apply_backup_files`) a vynechaný úklid počká ze všech
        # nejdéle — data jen leží o týden déle, ⛔ není to díra v ochraně.
        "cleanup": read_cleanup_status(
            cleanup_path, now=now, failures_path=cleanup_failures_path
        ),
    }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
