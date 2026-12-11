"""Serverová strana telemetrie chyb — ``app_error_log`` také ze SERVERU (2026-08).

PROČ TENHLE MODUL VZNIKL
------------------------
Telemetrie ``app_error_log`` (0065) sbírala **jen chyby z mobilu**. Serverové
chyby zůstávaly v docker logu, kam se nikdo nedívá. Doklad z produkce — při
KAŽDÉM generování reportu se měsíce dělo::

    WARNI [routers.export_report] {'section': 'nutrition',
                                   'error_class': 'AttributeError',
                                   'event': 'report.section_degraded'}

…a dohledová sekce „Chyby appky" u toho ukazovala **prázdno**. Postavili jsme
systém na sbírání chyb, který sbíral půlku.

JAK TO CHYTÁME (a proč přes structlog processor)
------------------------------------------------
Napojení je na **jednom místě** — jako structlog processor v
``utils/logging.setup_logging``. Tím se bez jediné úpravy volajících pokryje
zároveň:

  * ``@app.exception_handler(Exception)`` (500) — ten už dnes dělá
    ``logger.error("unhandled_exception", …)``,
  * každé ``logger.error`` / ``logger.critical`` kdekoli v backendu,
  * **selhání schedulerů a pollerů** (CGM/Dexcom/Libre/Garmin/Oura) — ty dnes
    chyby JEN logují (``logger.error("dexcom.tick.error", …)``),
  * ``logger.warning`` s příznakem chyby (``error_class`` / ``error_type`` /
    ``exc_info``) — tudy chodí právě ``report.section_degraded``.

Alternativa „dopsat volání do všech routerů a tasků" by znamenala desítky
zásahů do klinických cest (CGM, alarmy) a jistotu, že se na něco zapomene.
Processor je jeden bod, který se nedá obejít.

FAIL-SAFE (nejdůležitější vlastnost)
------------------------------------
1. ``capture()`` je **čistě paměťová operace** — žádné DB, žádný await, žádná
   síť. Nemůže tedy zpozdit request ani tik CGM/alarm smyčky.
2. Celé tělo je v ``try/except Exception: pass``. Chyba telemetrie NIKDY
   nesmí shodit log, request ani scheduler.
3. Do DB se zapisuje AŽ na pozadí (``flush_loop``), v samostatné session,
   s vlastním rollbackem. Selhání zápisu se jen započítá a zaloguje.
4. Buffer je **ohraničený** (``MAX_KEYS``): po naplnění se nové druhy chyb
   zahazují a jen se počítají (``dropped``) — zacyklený error log nikdy
   nevyžere paměť ani DB.

ROZHODNUTÍ 1 — SOUHLAS: serverové chyby POD ``analytics_diagnostics` NESPADAJÍ
-----------------------------------------------------------------------------
Mobilní ingest (``routers/app_errors.py``) je fail-closed pod opt-in souhlasem
``analytics_diagnostics``. **Serverové chyby pod tenhle souhlas nedáváme** a
tady je proč:

  * **Jiný právní režim.** Diagnostika z mobilu je sběr údajů *ze zařízení
    uživatele* o *jeho* používání appky — nepovinné, odmítnutelné bez dopadu
    na službu, tedy klasický opt-in (GDPR čl. 6/1/a). Chybový log *vlastní
    infrastruktury* je provozní a bezpečnostní záznam správce systému:
    právní základ je oprávněný zájem (čl. 6/1/f) ve spojení s povinností
    zajistit bezpečnost a integritu zpracování (čl. 32). Provozovatel nemůže
    „dostat souhlas" s tím, že smí vědět, že mu hoří vlastní server.
  * **Kdyby to bylo pod souhlasem, nefungovalo by to.** Souhlas je per-uživatel.
    Systémová chyba (spadlá migrace, mrtvý poller, 500 na veřejném reportu)
    žádného uživatele nemá — musela by se buď zahodit, nebo přiřadit někomu,
    komu nepatří. Obojí je horší než ji nesbírat pod souhlasem.
  * **Bezpečnost pacienta.** Tohle je appka pro DM1. „Nevím, že se serverová
    část rozbila" je samo o sobě klinické riziko (tichý výpadek CGM cesty,
    degradovaný report). Detekce vlastní poruchy nesmí být volitelná.

Za tuhle výjimku se ale platí **tvrdou minimalizací**:

  * **Sběr chyby na souhlasu nezávisí** — chyba se zaznamená vždy, i když
    uživatel souhlas nedal (nebo žádný uživatel neexistuje).
  * **Jmenovka (``user_id``) na souhlasu závisí** — viz ROZHODNUTÍ 1b níž.
  * Uživatelské endpointy (``/app-errors/summary``, ``/recent``) jsou
    user-scoped na ``user_id`` — serverové řádky bez souhlasu se v nich
    neobjeví vůbec, se souhlasem uživatel vidí jen ty svoje.
  * Retence je společná a krátká (30 dní, ``cleanup_app_error_log``).

ROZHODNUTÍ 1b — PODMÍNĚNÉ ``user_id`` (2026-08)
-----------------------------------------------
Původní tvrdé „``user_id`` je VŽDY NULL" mělo cenu, kterou nikdo nechtěl platit:
v dohledu nešlo říct „komu se to stalo", takže hlášku „appka mi nejde"
nešlo spárovat s chybou serveru. Kompromis:

    má-li uživatel udělený souhlas ``analytics_diagnostics``, serverový řádek
    nese jeho ``user_id``; jinak (a při JAKÉKOLI nejistotě) ``NULL``.

Tři vlastnosti, na kterých ten kompromis stojí:

  1. **Horká cesta zůstává čistě paměťová.** ``capture()`` NESMÍ sáhnout na DB
     ani ``await`` — visí na ní alarmy a CGM. Kandidát na ``user_id`` se jen
     odloží do bufferu (z ``event_dict`` nebo z contextvaru requestu).
  2. **Rozhodnutí padá až v background flushi**, který DB session má
     (``_resolve_consented_users``). Souhlas se cachuje (TTL v řádu minut),
     takže flush nedělá N dotazů na N chyb.
  3. **Fail-closed.** Nejistota = NULL. Chybí kandidát, selže dotaz na souhlas,
     spadne cache, sejde se v jednom záznamu víc uživatelů (``capture()`` slévá
     opakování) → ``user_id`` je NULL a chyba se **stejně zaznamená**. Nikdy to
     nefunguje obráceně (neznámý stav ≠ přiřadit).

``user_id`` je **typovaný sloupec**, ne kus volného textu: do
``LOG_CONTEXT_ALLOWLIST`` nepatří a z textového kontextu logu se dál zahazuje
(viz test). PHI se tímhle rozhodnutím nemění ani o písmeno.

**Odvolání souhlasu** nemaže serverové řádky — jen jim **vynuluje jmenovku**
(``UPDATE … SET user_id = NULL``, viz ``services/diagnostics_purge.py``).
Chyba infrastruktury je provozní záznam a musí přežít; osobní vazba mizí.
Zároveň se zahodí cache souhlasu i kandidáti v bufferu
(``on_consent_revoked``), aby po odvolání nedosedl žádný další řádek s ID.

ROZHODNUTÍ 2 — PHI: tři vrstvy, žádná sama o sobě nestačí
---------------------------------------------------------
Serverový log a stack trace jsou nejhorší možný zdroj: prolétá jimi vše, co
kdo do logu napsal (``bg=3.2``, jméno jídla v hlášce, dávka v ``ValueError``).

  1. **Strukturální (klíče).** Kontext logu projde
     ``log_redaction.redact_log_context`` = ALLOWLIST názvů klíčů. Neznámý
     klíč se zahodí i s hodnotou; vrací se jen POČET zahozených, ne názvy
     (i název ``glucose`` je informace).
  2. **Strukturální (tvar řádku).** Volný text jde do ``detail`` přes STEJNÝ
     ``services.app_error_service.sanitize_detail`` jako mobil — allowlist
     ``message``/``stack``/``context``, coercion na string, délkový strop.
     Typované sloupce jsou enumy a normalizované tvary.
  3. **Obsahová redakce.** Každý volný text projde ``redact_technical``
     (tajemství, e-maily, série, rodná čísla, glykémie/dávky/sacharidy).

A nad tím: ``detail`` se do DB ukládá **Fernetem zašifrovaný** (D-02, děje se
to v repositáři) — takže i kdyby něco propadlo, v SQL to nejde vyhledat.

Prokazuje to ``tests/test_server_error_telemetry_2026_08.py`` (sekce
s „nepřátelským" logem plným PHI).
"""
from __future__ import annotations

import contextvars
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from utils.log_redaction import (
    merge_dropped_text,
    normalize_error_kind,
    redact_log_context,
    sanitize_technical_text,
)

# ── Zdroje serverových řádků ────────────────────────────────────────────────
# ⚠️ ZÁMĚRNĚ oddělené od ``services.app_error_service.SOURCES`` (klientský
# allowlist). Kdyby byly ve stejné množině, mohl by přihlášený mobil poslat
# ``source="server_log"`` a vydávat svoje chyby za serverové — a filtr
# „mobil vs. server" v dohledu by se dal zfalšovat. Testy to hlídají.
SOURCE_SERVER_EXCEPTION = "server_exception"  # neošetřená výjimka (500)
SOURCE_SERVER_LOG = "server_log"              # logger.error / warning s chybou
SOURCE_SERVER_TASK = "server_task"            # scheduler / poller
SERVER_SOURCES: frozenset = frozenset({
    SOURCE_SERVER_EXCEPTION, SOURCE_SERVER_LOG, SOURCE_SERVER_TASK,
})

# ``platform`` serverového řádku — druhý (a jednodušší) filtr v dohledu.
SERVER_PLATFORM = "server"
# ``app_version`` je NOT NULL a u mobilu drží verzi APK. Server nemá APK;
# vlastní verzi drží jako samostatný „kbelík", ať se řez podle verze nerozpadne.
SERVER_APP_VERSION = "server"

# Úroveň logu → severity v app_error_log.
_LEVEL_TO_SEVERITY = {
    "critical": "fatal",
    "fatal": "fatal",
    "error": "error",
    "exception": "error",
    "warning": "warning",
    "warn": "warning",
}
# Úrovně, které se sbírají vždy.
_ALWAYS_LEVELS = frozenset({"error", "critical", "exception", "fatal"})
# Warning se sbírá JEN s příznakem chyby — jinak by telemetrie spolkla každé
# provozní varování (a hlavně: šum by utopil skutečné poruchy).
#
# ⭐ 2026-09-07 — PŘIBYLO `errors` (MNOŽNÉ ČÍSLO). Chyběl tu a byla to tichá
# díra: `tasks/wearables_sync.py` („wearables.oura.done") i
# `services/oura_sync_service.py` („oura.sync_partial") hlásí selhání Oury
# jako WARNING s klíčem `errors=` — což ⛔ NENÍ `error`, takže marker nesedl
# a chyba do `/errors` ani do notifikace „nová chyba" nikdy nedotekla.
# ⛔ Přesně tudy odešel výpadek Oury 1.–4. 9. 2026 (tři dny ticha, našel to
# člověk). Dohled tvrdil „žádná nová chyba" a měl formálně pravdu.
#
# ⚠️ ZAHLCENÍ: `errors=` je v celém backendu jen na těch dvou místech (obě
# v 6h smyčce, tedy ≤ 4 řádky/den/uživatel) — ⛔ žádná záplava. Kdyby marker
# někdo použil v request-path loggeru, patří tam `telemetry=False`.
_WARNING_ERROR_MARKERS = ("error", "errors", "error_type", "error_class",
                          "exception", "exception_type", "exc_type", "exc_info")

# Klíče, které se z kontextu neopakují (jsou už v typovaných sloupcích).
# ``user_id`` je tu od 2026-08: bere se z něj KANDIDÁT na jmenovku řádku
# (typovaný sloupec, podmíněný souhlasem — ROZHODNUTÍ 1b). Do volného textu
# kontextu se nekopíruje; na ``LOG_CONTEXT_ALLOWLIST` nebyl a není.
_CONTEXT_SKIP = frozenset({
    "event", "level", "logger", "timestamp", "exception", "error", "message",
    "msg", "detail", "path", "endpoint", "url", "route", "method",
    "http_method", "status_code", "http_status", "status",
    "error_type", "error_class", "exception_type", "exc_type",
    "user_id",
})

# Loggery, jejichž chyby se NESBÍRAJÍ — jinak by selhání zápisu telemetrie
# vyrábělo telemetrii o sobě samém (bounded, ale zbytečné).
_SELF_LOGGERS = ("utils.logging_telemetry", "repositories.app_error_log_repo")

# ════════════════════════════════════════════════════════════════════════════
# JMENOVITÉ VÝJIMKY ZE SBĚRU (2026-09-11)
# ════════════════════════════════════════════════════════════════════════════
# ⭐⭐ Chybový log je MĚŘIDLO. ⛔ Když do něj teče OČEKÁVANÝ provoz, přestane
# měřit. Je to táž nemoc, jakou projekt 10. 9. léčil u poplachů o zálohách:
# stav, který je v pořádku, se hlásí jako chyba — a v tom šumu pak zapadne
# skutečná porucha (10. 9. to byl jediný řádek `_TypeError` mezi ~40 řádky
# hluku; nikdo ho nedohledal).
#
# ⛔⛔ TENHLE SEZNAM NENÍ ZPŮSOB, JAK UMLČET NEPOHODLNOU CHYBU. Platí pro něj
# tři tvrdá pravidla:
#
#   1. ⛔ JMENOVITĚ, ⛔ nikdy podle druhu. Pravidlo musí sedět na KONKRÉTNÍ
#      logger A ZÁROVEŇ na konkrétní text. ⛔ Nikdy „všechny AttributeError"
#      ani „celý passlib" — o skutečnou chybu passlibu (nebo o AttributeError
#      odjinud) ⛔ nesmíme přijít.
#   2. ⭐ SPOČÍTATELNĚ. Každé zabrání se počítá (`pipeline_status()["noise_filtered"]`) a
#      každý stý zásah jde do docker logu. ⛔ Filtr, o kterém není vidět, že
#      funguje, je sám tichá díra — a přesně proti tichým dírám tahle
#      telemetrie je.
#   3. ⭐ ZDŮVODNĚNĚ. U každého pravidla musí být napsáno, PROČ je jev
#      neškodný a co ho hlídá místo telemetrie.
#
# ── PRAVIDLO 1: passlib × bcrypt 4.x ────────────────────────────────────────
# `passlib==1.7.4` při načtení backendu čte `bcrypt.__about__.__version__`
# (`passlib/handlers/bcrypt.py`, řádek 622), jenže `bcrypt==4.1.2` atribut
# `__about__` už nemá (odstraněn v bcryptu 4.1.0). Passlib výjimku SÁM CHYTÁ
# (`except: log.warning("(trapped) …", exc_info=True); version = '<unknown>'`)
# a pokračuje dál — ⭐ verze se používá jen pro `log.debug`. HASHOVÁNÍ HESEL
# TÍM NENÍ DOTČENÉ; kdyby bylo, neprojde přihlášení a to pozná každý test
# i každý uživatel okamžitě (= pozitivní detekce jinde, ne v chybovém logu).
# Doklad z provozu: 33 výskytů za 4 dny, vždy při startu procesu, a přitom
# přihlašování funguje.
# ⚠️ Čistší oprava je bez filtru (`passlib` 1.7.5+ / pin bcryptu < 4.1) — viz
# doporučení v `docs/changelog/CHANGELOG-BACKEND.md` k 1.12.5. ⛔ Závislosti
# na hashování hesel neměníme mimochodem, u úklidu logu.
#
# ── ODKUD SE SEZNAM BERE (2026-09-23) ───────────────────────────────────────
# ⭐⭐ Seznam žije v JEDNOM datovém souboru `utils/log_noise_rules.json` a čte
# ho i `scripts/health-check.ps1` (počítání traceback/critical v docker logu).
# Do 23. 9. tu byl opis a v health-checku druhý opis — a dva opisy téhož se
# vždycky rozejdou. Že se neliší, hlídá
# `tests/test_log_noise_rules_single_source_2026_09_23.py`.
#
# ⭐ FAIL-SAFE: když soubor chybí nebo je rozbitý, je seznam PRÁZDNÝ (⇒ sbírá
# se VŠECHNO, tj. hlásí se víc, ne míň) a důvod je vidět v
# `pipeline_status()["noise_rules_error"]`. ⛔ Import modulu tím nesmí padnout
# — tenhle modul se importuje jako první věc v main.py.
#
# Tvar pravidla v paměti (nemění se): (id, přesné jméno loggeru, začátek zprávy).
_NOISE_RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log_noise_rules.json")


def _load_noise_rules(path: str = _NOISE_RULES_PATH) -> tuple[tuple, Optional[str]]:
    """Načte pravidla z JSON. Vrací (pravidla, chyba-nebo-None). Nikdy nevyhazuje.

    ⛔ Vadný soubor = ŽÁDNÁ pravidla (ne „část pravidel"): kdyby prošla jen
    polovina, filtr by potichu polykal jinak než health-check.
    """
    try:
        import json

        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("rules") if isinstance(doc, dict) else None
        if not isinstance(raw, list):
            return (), f"{os.path.basename(path)}: chybí pole 'rules'"
        rules: list[tuple] = []
        seen: set[str] = set()
        for i, r in enumerate(raw):
            if not isinstance(r, dict):
                return (), f"pravidlo #{i} není objekt"
            rid, lg, pfx = r.get("id"), r.get("logger"), r.get("message_prefix")
            if not (isinstance(rid, str) and re.fullmatch(r"[a-z0-9_]+", rid)):
                return (), f"pravidlo #{i}: neplatné id {rid!r}"
            if rid in seen:
                return (), f"pravidlo #{i}: duplicitní id {rid!r}"
            if not (isinstance(lg, str) and lg and " " not in lg):
                return (), f"pravidlo {rid}: neplatný logger {lg!r}"
            # ≥ 10 znaků = totéž, co hlídá test „every rule is named and specific".
            # Apostrof/nový řádek by rozbily bash v health-check.ps1 — a pravidlo,
            # které by platilo jen v jednom měřidle, je přesně to, co tu nechceme.
            if not (isinstance(pfx, str) and len(pfx) >= 10) or "'" in pfx or "\n" in pfx:
                return (), f"pravidlo {rid}: neplatný message_prefix {pfx!r}"
            seen.add(rid)
            rules.append((rid, lg, pfx))
        return tuple(rules), None
    except Exception as e:  # noqa: BLE001 — fail-safe, viz komentář výše
        return (), f"{type(e).__name__}: {e}"


_NOISE_FILTER_RULES, _NOISE_RULES_ERROR = _load_noise_rules()
# Každý N-tý zásah pravidla se připomene v docker logu (INFO, tedy ⛔ ne zpátky
# do telemetrie). ⭐ Aby se nedalo zapomenout, že tu filtr je.
_NOISE_LOG_EVERY = 100

_MSG_MAX = 600
_STACK_MAX = 4000
_CTX_MAX = 300

_RE_MODULE = re.compile(r"[^a-z0-9_.\-]+")
# První řádek naformátované výjimky: "AttributeError: 'NoneType' object …"
_RE_EXC_CLASS = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning|Exit|Interrupt))\b")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(int(os.getenv(name, str(default))), hi))
    except (TypeError, ValueError):
        return default


# ── Konfigurace (čte se z env, ne z config.py) ───────────────────────────────
# ZÁMĚRNĚ přes os.getenv: tenhle modul importuje `utils/logging.py`, které se
# volá jako úplně první věc v main.py. Import `config`/`database` odsud by
# vyrobil cyklus a svázal by logování se startem DB vrstvy.
def _enabled() -> bool:
    return _env_bool("SERVER_ERROR_TELEMETRY_ENABLED", True)


def _capture_warnings() -> bool:
    return _env_bool("SERVER_ERROR_TELEMETRY_CAPTURE_WARNINGS", True)


FLUSH_INTERVAL_SEC = _env_int("SERVER_ERROR_TELEMETRY_FLUSH_SECONDS", 60, 5, 3600)
MAX_KEYS = _env_int("SERVER_ERROR_TELEMETRY_MAX_KEYS", 500, 10, 10000)
# Časový kbelík řádku: táž chyba se v rámci kbelíku slévá do JEDNOHO řádku
# s ``occurrence_count``. 5 min = dost jemné na „kdy to začalo", dost hrubé na
# to, aby zacyklená chyba nevyrobila tisíce řádků.
BUCKET_MINUTES = _env_int("SERVER_ERROR_TELEMETRY_BUCKET_MINUTES", 5, 1, 60)
# Jak dlouho se drží zjištěný stav souhlasu ``analytics_diagnostics`` v paměti.
# Bez cache by flush dělal N dotazů na N různých uživatelů v bufferu. Krátká
# TTL je kompromis mezi tím a oknem, po které může po odvolání ještě dosednout
# řádek se jmenovkou — okno se navíc srazí na ~0 tím, že revoke cache aktivně
# zahodí (``on_consent_revoked``); TTL je jen pojistka pro případ, že by
# odvolání proběhlo v jiném procesu (víc uvicorn workerů).
CONSENT_CACHE_TTL_SEC = _env_int(
    "SERVER_ERROR_TELEMETRY_CONSENT_TTL_SECONDS", 300, 0, 3600
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── Kdo je „u toho" (kandidát na jmenovku řádku) ─────────────────────────────
# ⚠️ ZÁMĚRNĚ obyčejný ContextVar, NE ``structlog.contextvars`` — ten by se
# přimíchal do KAŽDÉHO řádku docker logu (tj. ``user_id`` by přibylo do všech
# logů, včetně těch, které se nikam neukládají). Tenhle var je čistě paměťová
# stopa pro telemetrii.
#
# Izolace: každý HTTP request běží v Starlette ve vlastním asyncio tasku, takže
# hodnota nastavená v ``AuthService.get_current_user_from_token`` platí jen pro
# ten request a NEPROTEČE do jiného ani do schedulerů (ty startují z lifespanu,
# kde nikdy nastavená nebyla → tikají s None = systémová chyba bez uživatele).
_request_user_id: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "gb_telemetry_request_user_id", default=None
)


def _coerce_user_id(value: Any) -> Optional[int]:
    """Cokoli → kladné celé číslo, nebo None. Nikdy nevyhazuje."""
    try:
        if value is None or isinstance(value, bool):
            return None
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def bind_request_user(user_id: Any) -> None:
    """Ulož ID přihlášeného uživatele pro tenhle request (paměť, O(1))."""
    try:
        _request_user_id.set(_coerce_user_id(user_id))
    except Exception:  # pragma: no cover — nesmí shodit autentizaci
        pass


def current_request_user() -> Optional[int]:
    try:
        return _request_user_id.get()
    except Exception:  # pragma: no cover
        return None


# ── Cache souhlasu ``analytics_diagnostics`` ────────────────────────────────
# {user_id: (má_souhlas, platí_do_monotonic)} — chráněná zámkem, protože se do
# ní sahá z flush tasku i z revoke cesty.
_consent_cache: dict[int, tuple[bool, float]] = {}
_consent_cache_lock = threading.Lock()
# LOG02 (audit 2026-09-23, V5-C): GENERACE cache souhlasu. Každá invalidace ji
# zvýší. `_resolve_consented_users` si ji přečte PŘED dotazem do DB a výsledek
# uloží/použije jen tehdy, když se mezitím nezměnila. Jinak by odvolání, které
# proběhne během awaitu SELECTu, přepsal starý „granted" a řádky chyb by
# dostávaly jmenovku až do vypršení TTL (5 min).
_consent_gen = 0
# ⭐ SO-NEW-01 (audit 27. 9., rozhodnutí majitele 28. 9. 2026 — Q-D3 A):
# KDY (ve které generaci) byl který uživatel naposledy invalidován. Díky tomu
# jde po awaitu (dotaz do DB, otevření zapisovací session) zjistit, jestli
# KONKRÉTNÍ kandidát mezitím neodvolal — a to i u toho, kdo byl „granted"
# rovnou z cache (LOG02 chránil jen výsledek dotazu, ⛔ ne cache hit).
# `_consent_clear_gen` = generace posledního zahození CELÉ cache (⇒ všichni).
_consent_user_inval_gen: dict[int, int] = {}
_consent_clear_gen = 0
#: Strop slovníku invalidací; při překročení se ⭐ fail-closed chová jako
#: zahození celé cache (nikdo rozpracovaný jmenovku nedostane).
_CONSENT_INVAL_MAX = 10_000


def invalidate_consent_cache(user_id: Optional[int] = None) -> None:
    """Zahoď cache souhlasu (celou, nebo jednoho uživatele). Nikdy nevyhazuje."""
    global _consent_gen, _consent_clear_gen
    try:
        with _consent_cache_lock:
            _consent_gen += 1
            if user_id is None:
                _consent_cache.clear()
                _consent_clear_gen = _consent_gen
                _consent_user_inval_gen.clear()
            else:
                uid = int(user_id)
                _consent_cache.pop(uid, None)
                if len(_consent_user_inval_gen) >= _CONSENT_INVAL_MAX:
                    _consent_user_inval_gen.clear()
                    _consent_clear_gen = _consent_gen
                _consent_user_inval_gen[uid] = _consent_gen
    except Exception:  # pragma: no cover
        pass


def _drop_invalidated_since(user_ids: set[int], generation: int) -> set[int]:
    """⭐ SO-NEW-01: z ``user_ids`` vyhoď každého, kdo byl invalidován PO
    ``generation`` (odvolání během awaitu). Fail-closed: chyba ⇒ prázdná množina
    (řádek se zapíše bez jmenovky, ⛔ nikdy obráceně)."""
    try:
        with _consent_cache_lock:
            if _consent_clear_gen > generation:
                return set()
            return {u for u in user_ids
                    if _consent_user_inval_gen.get(u, -1) <= generation}
    except Exception:  # pragma: no cover
        return set()


def _consent_generation() -> int:
    with _consent_cache_lock:
        return _consent_gen


def _cached_consent(user_ids: set[int]) -> tuple[set[int], set[int]]:
    """(jistě povolení, ještě neznámí). Prošlé záznamy se zahodí."""
    granted: set[int] = set()
    unknown: set[int] = set()
    now = time.monotonic()
    with _consent_cache_lock:
        for uid in user_ids:
            hit = _consent_cache.get(uid)
            if hit is None or hit[1] <= now:
                unknown.add(uid)
                continue
            if hit[0]:
                granted.add(uid)
    return granted, unknown


def _store_consent(results: dict[int, bool], expected_gen: Optional[int] = None) -> bool:
    """Ulož výsledek dotazu do cache. S ``expected_gen`` (LOG02) jen tehdy,
    když od přečtení generace neproběhla žádná invalidace; vrací, zda se
    uložilo (False ⇒ výsledek je zastaralý a nesmí se použít)."""
    expires = time.monotonic() + CONSENT_CACHE_TTL_SEC
    with _consent_cache_lock:
        if expected_gen is not None and expected_gen != _consent_gen:
            return False
        for uid, value in results.items():
            _consent_cache[uid] = (bool(value), expires)
    return True


def _diagnostics_purpose() -> str:
    """Klíč účelu souhlasu. Lazy + s literálovým fallbackem.

    ``utils/diagnostics_consent`` (kanonický zdroj) táhne FastAPI a routery;
    importovat ho z logovací vrstvy by byl kruh. Testy hlídají, že se obě
    hodnoty shodují.
    """
    try:
        from models.consent_purpose import ConsentPurpose

        purpose = getattr(ConsentPurpose, "ANALYTICS_DIAGNOSTICS", None)
        if purpose is not None:
            return purpose.value
    except Exception:  # pragma: no cover — degradace, ne pád
        pass
    return "analytics_diagnostics"


async def _resolve_consented_users(user_ids: set[int]) -> set[int]:
    """Z kandidátů vyber ty, kdo mají ``analytics_diagnostics`` GRANTED.

    FAIL-CLOSED: cokoli se nepovede zjistit (výpadek DB, chybějící tabulka,
    rozbitá session) → uživatel v návratové množině NENÍ, takže se řádek uloží
    s ``user_id = NULL``. Chyba samotná se zapíše tak jako tak.

    ⚠️ Běží ve VLASTNÍ session, ne v té zapisovací: kdyby dotaz spadl (typicky
    ``UndefinedTable`` na DB bez migrace), otrávil by v Postgresu celou
    transakci a shodil by i zápis chyb, který má přednost.
    """
    if not user_ids:
        return set()
    # ⭐ SO-NEW-01: generace na ZAČÁTKU — i „granted" z cache se po awaitu
    # znovu ověří (viz konec funkce).
    gen_na_zacatku = _consent_generation()
    granted, unknown = _cached_consent(user_ids)
    if not unknown:
        return granted
    # LOG02: generace PŘED dotazem (viz `_consent_gen`).
    gen_pred_dotazem = _consent_generation()
    try:
        from sqlalchemy import select

        from database import AsyncSessionLocal
        from models.user_consent import UserConsent

        purpose = _diagnostics_purpose()
        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(
                        UserConsent.user_id,
                        UserConsent.status,
                        UserConsent.id,
                    )
                    .where(
                        UserConsent.user_id.in_(sorted(unknown)),
                        UserConsent.purpose == purpose,
                    )
                    .order_by(UserConsent.id.asc())
                )
            ).all()
        # (user_id, purpose) není v DB UNIQUE — service drží invariant „jeden
        # živý řádek", ale kdyby jich bylo víc, platí NEJNOVĚJŠÍ (stejně jako
        # ``ConsentRepository.get``). Řazení vzestupně + přepis = poslední vyhraje.
        fresh: dict[int, bool] = {uid: False for uid in unknown}
        for uid, status, _id in rows:
            key = _coerce_user_id(uid)
            if key is not None:
                fresh[key] = status == "granted"
        if _store_consent(fresh, expected_gen=gen_pred_dotazem):
            granted |= {uid for uid, ok in fresh.items() if ok}
        # else: během dotazu přišlo odvolání (invalidace) ⇒ výsledek je
        # neznámý ⇒ FAIL-CLOSED: nikdo z `unknown` jmenovku nedostane
        # (`user_id = NULL`); příští flush se zeptá znovu.
    except Exception as exc:  # noqa: BLE001 — nejistota = NULL, ne pád
        try:
            from utils.logging import get_logger

            get_logger(__name__).warning(
                "server_error_telemetry.consent_lookup_failed",
                error=type(exc).__name__,
                users=len(unknown),
            )
        except Exception:
            pass
    # ⭐⭐ SO-NEW-01 (1): po čekání na DB se znovu podívej do paměti souhlasů.
    # 🪤 CO TU BYLO: kandidát A „granted" z cache, kandidát B neznámý ⇒ dotaz
    # do DB; během něj A odvolal (invalidace) — generace ochránila jen B,
    # A se vrátil jako „granted" a jeho chyba dostala jmenovku (audit
    # `proof_privacy.py` LOG02_cached_race ⇒ `[101]`).
    return _drop_invalidated_since(granted, gen_na_zacatku)


def on_consent_revoked(user_id: int) -> None:
    """Odvolání ``analytics_diagnostics`` → okamžitě zapomeň jmenovku.

    Volá se z ``services/diagnostics_purge`` (jediná cesta odvolání). Dělá dvě
    věci, obě čistě paměťové a obě best-effort:

      1. zahodí cache souhlasu → další flush se zeptá DB znovu (a dostane
         „revoked"),
      2. vynuluje kandidáty na ``user_id`` v UŽ NASBÍRANÉM bufferu → ani chyba
         zachycená před odvoláním nedosedne se jmenovkou.

    Historické řádky v DB řeší ``UPDATE … SET user_id = NULL`` v purge modulu.
    """
    uid = _coerce_user_id(user_id)
    if uid is None:
        return
    invalidate_consent_cache(uid)
    try:
        collector.forget_user(uid)
    except Exception:  # pragma: no cover
        pass


def _norm_module(raw: Optional[str]) -> Optional[str]:
    """Jméno loggeru → grupovací klíč ("routers.export_report").

    Ukládá se do sloupce ``screen``. U mobilu ``screen`` znamená „kde v appce",
    u serveru „kde v systému" — je to táž otázka a týž řez v dohledu.
    """
    if not raw:
        return None
    s = _RE_MODULE.sub("_", str(raw).strip().lower()).strip("_.")
    return s[:60] or None


def _exception_class(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    for line in str(text).splitlines():
        m = _RE_EXC_CLASS.search(line)
        if m:
            return m.group(1)[:80]
    return None


def _first_str(event_dict: dict, *keys: str) -> Optional[str]:
    for key in keys:
        value = event_dict.get(key)
        if isinstance(value, str) and value.strip():
            return value
        if value is not None and not isinstance(value, (dict, list, tuple, set)):
            text = str(value).strip()
            if text:
                return text
    return None


def _first_int(event_dict: dict, *keys: str) -> Optional[int]:
    for key in keys:
        value = event_dict.get(key)
        if isinstance(value, bool):
            continue
        try:
            if value is None:
                continue
            number = int(value)
        except (TypeError, ValueError):
            continue
        if 100 <= number <= 599:
            return number
    return None


def _normalize_endpoint(raw: Optional[str]) -> Optional[str]:
    """Lazy most na ``services.app_error_service.normalize_endpoint``.

    Import je uvnitř funkce schválně: ``services`` táhne modely a DB vrstvu a
    tenhle modul se importuje z ``utils/logging`` ještě před jejich inicializací.
    Když import z jakéhokoli důvodu selže, raději endpoint zahodíme, než abychom
    do sloupce pustili syrovou URL i s query stringem (tam bývají tokeny).
    """
    if not raw:
        return None
    try:
        from services.app_error_service import normalize_endpoint

        return normalize_endpoint(raw)
    except Exception:  # pragma: no cover — degradace, ne pád
        return None


class ServerErrorCollector:
    """Ohraničený paměťový sběrač serverových chyb (thread-safe).

    Klíč slučování = ``(source, severity, error_kind, error_code, http_status,
    endpoint, module)``. Táž chyba tisíckrát = jeden záznam s ``count=1000``.
    Zámek je obyčejný ``threading.Lock``: drží se jen na pár slovníkových
    operací (bez I/O), takže event loop nemá jak se o něj zdržet, a chrání to
    i cestu přes stdlib handler, která běží mimo event loop.
    """

    def __init__(self, max_keys: int = MAX_KEYS) -> None:
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._buffer: dict[tuple, dict] = {}
        # Provozní čítače pro POZITIVNÍ DETEKCI (viz docs/KB-PRAVIDLO-
        # pozitivni-detekce): dohled musí umět odlišit „nic se nerozbilo" od
        # „sběr chyb je rozbitý". Bez těchhle čísel by prázdná tabulka vypadala
        # stejně v obou případech.
        self.captured_total = 0
        self.dropped_total = 0
        self.written_total = 0
        self.attributed_total = 0
        self.flush_count = 0
        # ⭐ Kolikrát zabral JMENOVITÝ filtr (`_NOISE_FILTER_RULES`). Bez tohohle
        # čísla by byl filtr sám tichá díra: nešlo by odlišit „jev přestal" od
        # „filtr polyká víc, než měl".
        self.noise_filtered_total = 0
        self.noise_filtered_by_rule: dict[str, int] = {}
        self.last_capture_at: Optional[datetime] = None
        self.last_flush_at: Optional[datetime] = None
        self.last_flush_error: Optional[str] = None
        self.started_at: Optional[datetime] = None

    # ── zápis do bufferu ────────────────────────────────────────────────────
    def capture(
        self,
        *,
        source: str,
        severity: str,
        error_kind: str,
        error_code: Optional[str] = None,
        module: Optional[str] = None,
        endpoint: Optional[str] = None,
        http_method: Optional[str] = None,
        http_status: Optional[int] = None,
        message: Optional[str] = None,
        stack: Optional[str] = None,
        context: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
        count: int = 1,
        user_id: Any = None,
    ) -> bool:
        """Zaznamenej chybu DO PAMĚTI. Nikdy nevyhazuje, nikdy nesahá na DB.

        ``user_id`` je jen KANDIDÁT na jmenovku (ROZHODNUTÍ 1b). Tady se
        **nezjišťuje souhlas** — to by znamenalo dotaz do DB na cestě, na které
        visí alarmy a CGM. Odloží se do bufferu a rozhodne se až při flushi.
        Není-li předán, vezme se z contextvaru requestu (mimo request = None =
        systémová chyba bez uživatele).

        Vrací True, když se to opravdu zapsalo (False = vypnuto / plný buffer /
        nepoužitelný vstup). Návratovou hodnotu potřebují jen testy.
        """
        try:
            if not error_kind:
                return False
            source = source if source in SERVER_SOURCES else SOURCE_SERVER_LOG
            severity = severity if severity in {"warning", "error", "fatal"} else "error"
            module = _norm_module(module)
            # ── Druh chyby = KRÁTKÝ IDENTIFIKÁTOR (2026-09-11) ──────────────
            # ⭐ Jediné místo, kterým projde KAŽDÁ serverová chyba (processor
            # i `record_server_error`) — proto se normalizuje tady, ne
            # u volajícího. Podrobné zdůvodnění pravidla: `utils/log_redaction.
            # normalize_error_kind`.
            # ⛔ Kbelík pro nerozpoznaný tvar je VÁZANÝ NA MODUL: kdyby byl
            # jeden globální, schovala by se nová chyba z jedné knihovny do
            # šumu druhé a poplach „nová chyba" by mlčel.
            bucket = f"unstructured_log.{module}"[:80] if module else "unstructured_log"
            kind_raw = sanitize_technical_text(
                str(error_kind).split("\n", 1)[0], _MSG_MAX, collapse_ws=True
            )
            kind = normalize_error_kind(kind_raw, max_len=80, fallback=bucket)
            if not kind:
                return False
            code_raw = sanitize_technical_text(error_code, _MSG_MAX, collapse_ws=True)
            # ⚠️ U kódu je fallback ZÁMĚRNĚ `None`: `error_code` je volitelný
            # doplněk k druhu chyby. Radši prázdno než další kbelík, který by
            # jen zdvojoval ten v `error_kind`.
            code = normalize_error_kind(code_raw, max_len=60, fallback=None)
            candidate = _coerce_user_id(user_id)
            if candidate is None:
                candidate = current_request_user()
            key = (source, severity, kind, code, http_status, endpoint, module)

            with self._lock:
                self.captured_total += count
                self.last_capture_at = occurred_at or _now()
                entry = self._buffer.get(key)
                if entry is not None:
                    # Opakování: JEN inkrement. Žádná redakce, žádná alokace —
                    # tohle je ta „levná" větev, kterou projde 99 % zásahů.
                    entry["count"] += count
                    entry["last_at"] = self.last_capture_at
                    # ⚠️ ``user_id`` ZÁMĚRNĚ NENÍ součástí slučovacího klíče:
                    # jinak by jedna chyba u 500 uživatelů udělala 500 položek
                    # a vyžrala strop bufferu (a v dohledu 500 řádků místo
                    # jednoho). Cena: sejde-li se v jedné položce víc různých
                    # uživatelů, jmenovka se zahodí (fail-closed — přiřadit ji
                    # prvnímu by byla lež).
                    if entry["user_id"] != candidate:
                        entry["user_id"] = None
                    return True
                if len(self._buffer) >= self._max_keys:
                    self.dropped_total += count
                    return False
                # ⛔ ŽÁDNÁ INFORMACE SE NEZAHAZUJE: co normalizace uřízla
                # z `error_kind`/`error_code`, patří do `detail` (a to se do DB
                # ukládá Fernetem zašifrované — tedy tam, kam volný text patří).
                # Platí se za to až tady, v „drahé" větvi nového druhu chyby.
                message = merge_dropped_text(
                    message, (kind_raw, kind), (code_raw, code)
                )
                # Nový druh chyby → teprve teď se platí za redakci textu.
                self._buffer[key] = {
                    "count": count,
                    "first_at": occurred_at or _now(),
                    "last_at": occurred_at or _now(),
                    "user_id": candidate,
                    "http_method": (http_method or "").strip().upper()[:8] or None,
                    "detail": {
                        k: v
                        for k, v in (
                            ("message", sanitize_technical_text(
                                message, _MSG_MAX, collapse_ws=True)),
                            ("stack", sanitize_technical_text(
                                (stack or "")[:_STACK_MAX * 2], _STACK_MAX)),
                            ("context", sanitize_technical_text(
                                context, _CTX_MAX, collapse_ws=True)),
                        )
                        if v
                    },
                }
                return True
        except Exception:  # pragma: no cover — telemetrie nesmí shodit log
            try:
                self.dropped_total += 1
            except Exception:
                pass
            return False

    def note_noise_filtered(self, rule_id: str) -> int:
        """Započítej zabrání jmenovitého filtru; vrať nový počet TOHO pravidla.

        Čistě paměťová operace pod týmž zámkem jako ``capture()``.
        """
        with self._lock:
            count = self.noise_filtered_by_rule.get(rule_id, 0) + 1
            self.noise_filtered_by_rule[rule_id] = count
            self.noise_filtered_total += 1
            return count

    # ── čtení bufferu ───────────────────────────────────────────────────────
    def drain(self) -> list[dict]:
        """Vyber a VYPRÁZDNI buffer. Vrací syrové položky (bez DB tvaru)."""
        with self._lock:
            items = [
                {"key": key, **value} for key, value in self._buffer.items()
            ]
            self._buffer.clear()
        return items

    def pending(self) -> int:
        with self._lock:
            return len(self._buffer)

    def forget_user(self, user_id: int) -> int:
        """Vynuluj kandidáty na ``user_id`` v bufferu (odvolání souhlasu).

        Paměťová operace pod stejným zámkem jako ``capture()`` — drží se na pár
        set průchodů slovníkem, žádné I/O. Vrací počet dotčených položek.
        """
        touched = 0
        with self._lock:
            for entry in self._buffer.values():
                if entry.get("user_id") == user_id:
                    entry["user_id"] = None
                    touched += 1
        return touched

    def status(self) -> dict:
        """Stav pipeline pro dohled (POZITIVNÍ DETEKCE — „funguje sběr?").

        Bez tohohle by prázdná tabulka v dohledu znamenala „nic se nerozbilo"
        i „telemetrie je mrtvá". Viz ``docs/KB-PRAVIDLO-pozitivni-detekce``.
        """
        with self._lock:
            return {
                "enabled": _enabled(),
                "capture_warnings": _capture_warnings(),
                "flush_interval_sec": FLUSH_INTERVAL_SEC,
                "max_keys": self._max_keys,
                "pending": len(self._buffer),
                "captured": self.captured_total,
                "written": self.written_total,
                "dropped": self.dropped_total,
                # Kolik zapsaných řádků dostalo jmenovku (= uživatel měl
                # souhlas). Pro dohled: „0 přiřazených" při stovkách chyb může
                # znamenat, že se rozbilo zjišťování souhlasu, ne že nikdo
                # souhlas nedal.
                "attributed": self.attributed_total,
                # ⭐ Jmenovité filtry: kolikrát dohromady a kolikrát které.
                # Dohled tak vidí, že se něco NEsbírá — a proč.
                "noise_filtered": self.noise_filtered_total,
                "noise_filter_rules": dict(self.noise_filtered_by_rule),
                "flush_count": self.flush_count,
                "started_at": self.started_at,
                "last_capture_at": self.last_capture_at,
                "last_flush_at": self.last_flush_at,
                "last_flush_error": self.last_flush_error,
            }

    def reset(self) -> None:
        """Jen pro testy."""
        invalidate_consent_cache()
        with self._lock:
            self._buffer.clear()
            self.captured_total = 0
            self.dropped_total = 0
            self.written_total = 0
            self.attributed_total = 0
            self.flush_count = 0
            self.noise_filtered_total = 0
            self.noise_filtered_by_rule = {}
            self.last_capture_at = None
            self.last_flush_at = None
            self.last_flush_error = None
            self.started_at = None


collector = ServerErrorCollector()


# ── structlog processor ─────────────────────────────────────────────────────

def telemetry_processor(logger: Any, method_name: str, event_dict: dict) -> dict:
    """Structlog processor — odbočka z každého ERROR/CRITICAL logu do telemetrie.

    ⚠️ KONTRAKT: ``event_dict`` se vrací **beze změny** a funkce NIKDY nevyhodí.
    Kdyby vyhodila, přestalo by fungovat logování celé aplikace — včetně logů
    z CGM a alarmové cesty. Proto je celé tělo v ``try/except``.
    """
    try:
        if not _enabled():
            return event_dict

        # 2026-08-16: výslovné odhlášení z telemetrie — `logger.warning(..., telemetry=False)`.
        #
        # ⚠️ POUŽÍVAT JEN TAM, KDE EXISTUJE POZITIVNÍ DETEKCE téhož rizika.
        # Není to způsob, jak umlčet nepohodlnou chybu — je to způsob, jak
        # nedělat poplach z jevu, který se sám zahojí a jehož SKUTEČNÝ dopad
        # hlídá jiná, stavová kontrola.
        #
        # První použití: `libre.fetch_failed` s přechodným síťovým timeoutem
        # (`services/libre_link_up_poller.py`). Reálná data: 2 timeouty za 48 h,
        # a přitom 4458 uložených měření souvisle. Že data opravdu chodí, hlídá
        # `libre.ingest_stale` v `tasks/libre_sync.py` — stárnutí dat, ne
        # absence chybové hlášky. Řádek zůstává v docker logu k dohledání.
        if event_dict.get("telemetry") is False:
            return event_dict

        level = (method_name or "").lower()
        if level in _ALWAYS_LEVELS:
            pass
        elif level in ("warning", "warn"):
            if not _capture_warnings():
                return event_dict
            if not any(m in event_dict for m in _WARNING_ERROR_MARKERS):
                return event_dict
        else:
            return event_dict

        module = event_dict.get("logger") or getattr(logger, "name", None)
        if isinstance(module, str) and module.startswith(_SELF_LOGGERS):
            return event_dict

        # Jmenovitá výjimka (očekávaný provoz, který se hlásí jako chyba).
        # ⛔ Řádek zůstává v docker logu — nesbírá se jen do MĚŘIDLA.
        rule_id = _noise_filter_rule(module, event_dict.get("event"))
        if rule_id is not None:
            _note_noise_filtered(rule_id)
            return event_dict

        _capture_event_dict(level, module, event_dict)
    except Exception:  # pragma: no cover — nesmí shodit logování
        pass
    return event_dict


def _noise_filter_rule(logger_name: Any, event: Any) -> Optional[str]:
    """Sedí na tenhle řádek některé JMENOVITÉ pravidlo? Vrací jeho id, nebo None.

    ⛔ Shoda musí být na OBOU stranách: přesné jméno loggeru A začátek zprávy.
    ⭐ Díky tomu `AttributeError` z jiného loggeru (ani jiný warning passlibu)
    filtrem neprojde — hlídá to test.
    """
    if not isinstance(logger_name, str) or not isinstance(event, str):
        return None
    for rule_id, wanted_logger, prefix in _NOISE_FILTER_RULES:
        if logger_name == wanted_logger and event.startswith(prefix):
            return rule_id
    return None


def _note_noise_filtered(rule_id: str) -> None:
    """Započítej zabrání filtru a každý stý zásah připomeň v docker logu."""
    try:
        count = collector.note_noise_filtered(rule_id)
        if count % _NOISE_LOG_EVERY == 1 or count % _NOISE_LOG_EVERY == 0:
            from utils.logging import get_logger

            # INFO ⇒ ⛔ nejde zpátky do telemetrie (sbírá se error/warning),
            # ⭐ ale v logu je vidět, že filtr žije a kolikrát zabral.
            get_logger(__name__).info(
                "server_error_telemetry.noise_filtered",
                rule=rule_id,
                count=count,
            )
    except Exception:  # pragma: no cover — účetnictví filtru nesmí shodit log
        pass


def _capture_event_dict(level: str, module: Any, event_dict: dict) -> None:
    event = event_dict.get("event")
    # ⚠️ 2026-09-11: strop byl 60 znaků, protože se z toho rovnou stával
    # `error_code`. U NAŠICH logů je `event` slug („dexcom.fetch_failed") a je
    # to správně; u CIZÍCH knihoven (pydexcom, passlib, uvicorn — jedou přes
    # stdlib `logging` a `foreign_pre_chain`) je `event` CELÁ HLÁŠKA, klidně
    # i výřez odpovědi serveru. Uřezávat ji na 60 znaků a lepit do grupovacího
    # sloupce je ta vada, kvůli které tenhle blok vznikl. ⭐ Teď se veze celá
    # a `collector.capture()` z ní udělá krátký identifikátor — zbytek uloží
    # do (šifrovaného) `detail`.
    event_name = sanitize_technical_text(
        str(event) if event is not None else None, _MSG_MAX, collapse_ws=True
    )
    exception_text = _first_str(event_dict, "exception")
    error_kind = (
        _first_str(event_dict, "error_class", "error_type", "exception_type", "exc_type")
        or _exception_class(exception_text)
        or event_name
        or "unknown_error"
    )
    message = _first_str(event_dict, "error", "message", "msg", "detail", "reason")
    context, dropped = redact_log_context(event_dict, skip_keys=_CONTEXT_SKIP)
    if dropped:
        # Počet (ne názvy) zahozených klíčů — ať je v dohledu vidět, že se
        # kontext ořezal, a nikdo si nemyslí, že log nic dalšího neobsahoval.
        context = f"{context} dropped_keys={dropped}" if context else f"dropped_keys={dropped}"

    endpoint = _normalize_endpoint(
        _first_str(event_dict, "path", "endpoint", "route", "url")
    )
    is_task = bool(event_dict.get("task_name") or event_dict.get("task")) or (
        isinstance(module, str) and module.startswith("tasks.")
    )
    source = SOURCE_SERVER_TASK if is_task else SOURCE_SERVER_LOG
    if event_name == "unhandled_exception":
        source = SOURCE_SERVER_EXCEPTION

    collector.capture(
        source=source,
        severity=_LEVEL_TO_SEVERITY.get(level, "error"),
        error_kind=error_kind,
        error_code=event_name,
        module=module,
        endpoint=endpoint,
        http_method=_first_str(event_dict, "method", "http_method"),
        http_status=_first_int(event_dict, "status_code", "http_status", "status"),
        message=message,
        stack=exception_text,
        context=context,
        # Kandidát na jmenovku: ``user_id=`` z logu (velká část volání ho už
        # dnes posílá), jinak contextvar requestu. Souhlas se řeší až ve
        # flushi — tady se nesmí sáhnout na DB.
        user_id=event_dict.get("user_id"),
    )


def record_server_error(
    *,
    error_kind: str,
    error_code: Optional[str] = None,
    source: str = SOURCE_SERVER_LOG,
    severity: str = "error",
    module: Optional[str] = None,
    endpoint: Optional[str] = None,
    http_method: Optional[str] = None,
    http_status: Optional[int] = None,
    message: Optional[str] = None,
    stack: Optional[str] = None,
    context: Optional[str] = None,
    user_id: Any = None,
) -> bool:
    """Explicitní zápis do telemetrie (mimo logger). Nikdy nevyhazuje.

    ``user_id`` je jen kandidát na jmenovku; bez souhlasu se zahodí (viz
    ROZHODNUTÍ 1b). Nevyplněný = vezme se z contextvaru requestu.
    """
    return collector.capture(
        source=source,
        severity=severity,
        error_kind=error_kind,
        error_code=error_code,
        module=module,
        endpoint=_normalize_endpoint(endpoint),
        http_method=http_method,
        http_status=http_status,
        message=message,
        stack=stack,
        context=context,
        user_id=user_id,
    )


# ── zápis na pozadí ─────────────────────────────────────────────────────────

def _bucket(moment: datetime, minutes: int = BUCKET_MINUTES) -> datetime:
    minute = (moment.minute // minutes) * minutes
    return moment.replace(minute=minute, second=0, microsecond=0)


def build_rows(
    items: list[dict],
    *,
    now: Optional[datetime] = None,
    consented_users: Optional[Iterable[int]] = None,
) -> list[dict]:
    """Položky z bufferu → řádky ``app_error_log`` (už plně sanitizované).

    ``consented_users`` = množina uživatelů s PLATNÝM souhlasem
    ``analytics_diagnostics``, zjištěná ve flushi (jediné místo, které má DB
    session). Kandidát, který v ní není, dostane ``user_id = None``.

    **FAIL-CLOSED:** funkce je čistě výpočetní a defaultně nepřiřazuje NIC —
    kdo ji zavolá bez ``consented_users`` (testy, budoucí volající), dostane
    řádky s ``user_id = None``. Nejistota nikdy neznamená „přiřaď".
    """
    from services.app_error_service import compute_fingerprint, sanitize_detail

    allowed = frozenset(consented_users or ())
    moment = now or _now()
    bucket = _bucket(moment)
    stamp = int(bucket.timestamp())
    rows: dict[str, dict] = {}
    for item in items:
        source, severity, kind, code, http_status, endpoint, module = item["key"]
        # `scope` nese zdroj I závažnost. Zdroj odděluje serverové skupiny od
        # mobilních; závažnost proto, že klíč bufferu ji obsahuje — bez ní by
        # `warning` a `error` téže chyby daly TÝŽ idempotency_key ve stejném
        # kbelíku a Postgres by upsert odmítl ("cannot affect row a second
        # time"). Slévání níž je druhá pojistka na totéž.
        fingerprint = compute_fingerprint(
            kind, code, http_status, endpoint, module,
            scope=f"{source}:{severity}",
        )
        occurred = item.get("first_at") or moment
        candidate = _coerce_user_id(item.get("user_id"))
        owner = candidate if candidate in allowed else None
        # ⚠️ Jmenovka MUSÍ být součástí idempotency klíče. Constraint
        # ``uq_app_error_log_idem`` je ``(user_id, idempotency_key)``; kdyby
        # měl řádek uživatele A i systémový řádek TÝŽ klíč, upsert by je
        # slil dohromady (nebo spadl na cizí unikátní index). Suffix je jen
        # technický rozlišovač, ne další kopie osobního údaje.
        # ⭐ B8-DIAG (1. 10. 2026): ⛔ suffix ``:u<id>`` NESMÍ přežít
        # odjmenování. Odvolání souhlasu proto přepisuje i klíč na
        # ``anon:<id řádku>`` (``AppErrorLogRepository.unlink_server_rows_
        # for_user``) — jinak by ID zůstalo čitelné v klíči a druhé odvolání
        # ve stejném kbelíku narazilo na ``uq_app_error_log_system_idem``.
        key =(f"srv:{fingerprint}:{stamp}" + (f":u{owner}" if owner else ""))[:64]
        existing = rows.get(key)
        if existing is not None:
            existing["occurrence_count"] += max(1, int(item.get("count") or 1))
            existing["occurred_at"] = min(
                existing["occurred_at"], min(occurred, moment)
            )
            continue
        rows[key] = {
            "user_id": owner,
            "occurred_at": min(occurred, moment),
            "source": source,
            "severity": severity,
            "error_kind": kind,
            "error_code": code,
            "http_status": http_status,
            "http_method": item.get("http_method"),
            "endpoint": endpoint,
            "screen": module,
            "app_version": SERVER_APP_VERSION,
            "platform": SERVER_PLATFORM,
            "os_version": None,
            "os_sdk": None,
            "device_manufacturer": None,
            "device_model": None,
            "fingerprint": fingerprint,
            "occurrence_count": max(1, min(int(item.get("count") or 1), 1_000_000)),
            # Druhý průchod TÝMŽ allowlistem, jakým prochází mobilní dávka.
            "detail": sanitize_detail(item.get("detail")),
            "idempotency_key": key,
        }
    return list(rows.values())


async def flush_once(now: Optional[datetime] = None) -> int:
    """Zapiš buffer do ``app_error_log``. Vrací počet zapsaných/aktualizovaných.

    TADY (a nikde jinde) padá rozhodnutí o jmenovce: ``_resolve_consented_users``
    se zeptá na souhlas ``analytics_diagnostics`` a jen povoleným kandidátům
    zůstane ``user_id``. Selže-li dotaz, množina je prázdná → všechno se zapíše
    s NULL, ale **zapíše se** (chyba je důležitější než její jmenovka).

    NIKDY nevyhazuje. Při selhání se položky **nevrací** zpět do bufferu —
    záměrně: cyklus „selže zápis → vrátíme → zase selže" by buffer jen nafukoval
    a při trvalém výpadku DB by dojel do stropu. Ztráta pár řádků provozního
    logu je přijatelná; zaseknutá appka není.
    """
    items = collector.drain()
    if not items:
        collector.flush_count += 1
        collector.last_flush_at = now or _now()
        return 0
    try:
        from database import AsyncSessionLocal
        from repositories.app_error_log_repo import AppErrorLogRepository

        # Souhlas se zjišťuje PŘED otevřením zapisovací session a ve vlastní
        # (viz _resolve_consented_users) — selhání dotazu nesmí otrávit
        # transakci, ve které se zapisují chyby.
        candidates = {
            uid
            for uid in (_coerce_user_id(item.get("user_id")) for item in items)
            if uid is not None
        }
        gen_pred_resolve = _consent_generation()
        consented = await _resolve_consented_users(candidates)
        async with AsyncSessionLocal() as db:
            # ⭐ SO-NEW-01 (3): TĚSNĚ před zápisem ještě jednou přefiltruj —
            # odvolání mohlo přijít během resolve nebo otevírání session
            # (typicky invalidace PO commitu odvolání, viz ConsentService.revoke).
            consented = _drop_invalidated_since(consented, gen_pred_resolve)
            rows = build_rows(items, now=now, consented_users=consented)
            try:
                written = await AppErrorLogRepository(db).upsert_system_rows(rows)
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        collector.written_total += written
        collector.attributed_total += sum(
            1 for row in rows if row.get("user_id") is not None
        )
        collector.last_flush_error = None
        collector.flush_count += 1
        collector.last_flush_at = now or _now()
        return written
    except Exception as exc:  # noqa: BLE001 — zápis telemetrie nesmí nic shodit
        collector.last_flush_error = type(exc).__name__
        collector.flush_count += 1
        collector.last_flush_at = now or _now()
        # Log JDE ven (do docker logu), ale telemetrii o sobě nevyrábí:
        # _SELF_LOGGERS obsahuje tenhle modul.
        try:
            from utils.logging import get_logger

            get_logger(__name__).warning(
                "server_error_telemetry.flush_failed",
                error=type(exc).__name__,
                items=len(items),
            )
        except Exception:
            pass
        return 0


async def schedule_server_error_flush() -> None:
    """Scheduler smyčka: každých ``FLUSH_INTERVAL_SEC`` vyprázdní buffer do DB.

    Používá stejný graceful-stop kontrakt jako ostatní monitory (AUD8-035):
    ``scheduler_stopping()`` + ``scheduler_sleep()``, takže se při vypínání
    probudí okamžitě a rozdělaný tik doběhne.
    """
    from tasks.task_registry import (
        TASK_SERVER_ERROR_FLUSH,
        record_error,
        record_success,
        record_tick,
    )
    from utils.tasks import scheduler_sleep, scheduler_stopping

    collector.started_at = _now()
    while not scheduler_stopping():
        record_tick(TASK_SERVER_ERROR_FLUSH, interval_sec=FLUSH_INTERVAL_SEC)
        try:
            written = await flush_once()
            record_success(TASK_SERVER_ERROR_FLUSH, processed=written)
        except Exception as exc:  # pragma: no cover — flush_once už polyká
            record_error(TASK_SERVER_ERROR_FLUSH, exc)
        await scheduler_sleep(FLUSH_INTERVAL_SEC)


async def final_flush(timeout: float = 3.0) -> int:
    """Poslední vyprázdnění při vypínání appky (ohraničené časem).

    Bez tohohle by se ztratily chyby z posledního intervalu — což je přesně to
    okno, kdy se nejčastěji něco děje (restart bývá reakce na poruchu).
    """
    import asyncio

    try:
        return await asyncio.wait_for(flush_once(), timeout=timeout)
    except Exception:  # noqa: BLE001 — shutdown se nesmí zaseknout ani spadnout
        return 0


def pipeline_status() -> dict:
    """Stav sběru pro dohled. Nikdy nevyhazuje."""
    try:
        status = collector.status()
        last_flush = status.get("last_flush_at")
        # „Alive" = smyčka se v poslední době opravdu protočila. NE „nemáme
        # chyby, tak je asi vše OK" — to je právě ta falešná zelená.
        if not status.get("enabled"):
            state = "disabled"
        elif last_flush is None:
            state = "starting" if status.get("started_at") else "not_started"
        elif _now() - last_flush > timedelta(
            seconds=max(FLUSH_INTERVAL_SEC * 3, 180)
        ):
            state = "stalled"
        elif status.get("last_flush_error"):
            state = "degraded"
        else:
            state = "alive"
        return {
            **status,
            "state": state,
            # ⭐ Kolik jmenovitých pravidel se načetlo a proč případně žádné
            # (fail-safe: nenačtený seznam = sbírá se všechno). Bez tohohle by
            # „noise_filtered: 0" vypadalo jako „jev zmizel", ne „filtr nežije".
            "noise_rules_loaded": len(_NOISE_FILTER_RULES),
            "noise_rules_error": _NOISE_RULES_ERROR,
        }
    except Exception:  # pragma: no cover
        return {"state": "unknown"}
