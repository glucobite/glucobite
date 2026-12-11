"""Serverová redakce TECHNICKÝCH logů — druhá obranná linie proti PHI.

PROČ EXISTUJE
-------------
Diagnostická telemetrie (``app_error_log``, migrace 0065) sbírá chyby z mobilu:
typ výjimky, stack, HTTP kód, endpoint, obrazovku, verzi APK. Redakce běží
**na mobilu** (``core/utils/log_redaction.dart``) — ale klient je nedůvěryhodná
strana: starý APK, rozbitý build, nebo prostě chyba v redakčním regexu na
telefonu znamená, že se do DB dostane, co se dostat nemá.

Projekt tuhle zkušenost má: **AUD8-024** — do release logů (a tím do sdíleného
exportu diagnostiky) se dostávala sériová čísla pera a CGM hodnoty. Proto se
každý volný text redaguje JEŠTĚ JEDNOU tady, na serveru, těsně před zápisem.

CO REDAGUJEME
-------------
1. **Tajemství** — Bearer/JWT tokeny, hesla, PINy, API klíče, DB klíče.
2. **Identifikátory** — e-maily, sériová čísla zařízení (→ stabilní otisk),
   rodná čísla, dlouhé číselné řady (telefon).
3. **PHI (klinická data)** — glykémie s jednotkou (``5.4 mmol/L``), jednotky
   inzulínu (``3,5 j.``), sacharidy (``45 g sacharidů``) a jakýkoli
   ``klíč=hodnota`` s klinickým názvem klíče (``glucose=``, ``bolus=``,
   ``carbs=``, ``poznamka=`` …).

CO ZÁMĚRNĚ NEREDAGUJEME
-----------------------
Obecná čísla (``line 42``, ``#0``, ``0x7f``) — tím by se zničily stack trace,
kvůli kterým celá tabulka vzniká. Cílíme na jednoznačné vzory. Bezpečnost
proti PHI stojí primárně na **strukturálním** omezení (allowlist klíčů +
coercion na string + délkový strop, viz ``services/app_error_service.py``);
tenhle modul je pojistka nad tím, ne jediná obrana.

Modul nemá projektové závislosti (jen stdlib) → je importovatelný odkudkoli
včetně testů bez DB.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional

# ── 1) Tajemství ────────────────────────────────────────────────────────────
_RE_BEARER = re.compile(r"bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE)
_RE_JWT = re.compile(r"eyJ[A-Za-z0-9._\-]{10,}")
# ⚠️ 2026-09-11: mezi klíčem a `:` smí být UVOZOVKA. Cizí knihovny (pydexcom,
# SQLAlchemy) logují celé slovníky — `{'password': 'x'}` — a tam za klíčem
# následuje `'`, ⛔ takže původní `\b\s*[:=]` na to nesedlo a hodnota prošla.
_RE_SECRET_KV = re.compile(
    r"""\b(password|passwd|pwd|pin|token|secret|authorization|api[_-]?key"""
    r"""|access[_-]?token|refresh[_-]?token|cipher[_-]?key|encryption[_-]?key"""
    r"""|db[_-]?key)\b['\"]?\s*[:=]\s*['\"]?[^\s'\",;}&]+""",
    re.IGNORECASE,
)
_RE_URL_SECRET = re.compile(
    r"([?&](?:password|token|access_token|refresh_token|api_key|auth)=)[^&\s]+",
    re.IGNORECASE,
)
_RE_PRAGMA_KEY = re.compile(
    r"""(pragma\s+(?:re)?key\s*=\s*)['\"]?[^\s'\";]+""", re.IGNORECASE
)

# ── 2) Identifikátory ───────────────────────────────────────────────────────
_RE_EMAIL = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", re.IGNORECASE
)
_RE_SERIAL_KV = re.compile(
    r"""\b((?:pen[_ -]?|sensor[_ -]?|device[_ -]?)?serial(?:[_ -]?number)?"""
    r"""|seriove[_ -]?cislo)\b['\"]?\s*[:=]\s*['\"]?([A-Za-z0-9][A-Za-z0-9\-]{3,})""",
    re.IGNORECASE,
)
# Rodné číslo (CZ/SK): 6 číslic / 3–4 číslice.
_RE_BIRTH_NUMBER = re.compile(r"\b\d{6}\s*/\s*\d{3,4}\b")
# Dlouhá číselná řada (telefon, IMEI…). 9+ číslic v kuse; ID v stacku bývá kratší.
_RE_LONG_DIGITS = re.compile(r"(?<![\w.])\d{9,}(?![\w.])")

# ── 3) PHI (klinická data) ──────────────────────────────────────────────────
# Glykémie s jednotkou — "5.4 mmol/L", "5,4mmol", "97 mg/dl".
_RE_GLUCOSE_UNIT = re.compile(
    r"\b\d{1,3}(?:[.,]\d{1,2})?\s*(mmol\s*/?\s*l|mmol|mg\s*/?\s*dl)\b",
    re.IGNORECASE,
)
# Inzulín — "3.5 IU", "3,5 j.", "12 U" (velké U, ať nechytá "u" v textu).
_RE_INSULIN_UNIT = re.compile(
    r"\b\d{1,3}(?:[.,]\d{1,2})?\s*(IU|U\b|j\.|jednotek|jednotky)",
)
# Sacharidy — "45 g sacharidů", "45g carbs".
_RE_CARBS_UNIT = re.compile(
    r"\b\d{1,4}\s*g\s*(sacharid\w*|carb\w*)", re.IGNORECASE
)
# Klinický klíč = hodnota. Sem patří VŠECHNO, co je v appce zdravotní údaj.
_RE_PHI_KV = re.compile(
    r"""\b(glucose|glycemia|glykemie|glykémie|bg|cgm|sgv|mmol|mgdl"""
    r"""|carbs|sacharidy|sacharid|insulin|inzulin|inzulín|bolus|basal|bazal"""
    r"""|dose|davka|dávka|iob|cob|isf|icr|hba1c|weight|vaha|váha"""
    r"""|systolic|diastolic|tlak|note|notes|poznamka|poznámka"""
    r"""|meal|jidlo|jídlo|birth|narozeni|narození)\b['\"]?\s*[:=]\s*"""
    r"""['\"]?[^\s'\",;}\]&]+""",
    re.IGNORECASE,
)

# Číslo v TĚSNÉ BLÍZKOSTI klinického slova — pokrývá české skloňování v
# hláškách ze serveru („Glykémii 3.2 nelze uložit", „dávka 4,5 je nad limit").
# Mezera mezi slovem a číslem NESMÍ obsahovat ``. : /`` → tím se z pravidla
# vyřadí stack trace typu ``insulin_dose_repository.dart:120:5`` (jinak by se
# redagovalo číslo řádku a přišli bychom o to nejcennější).
_RE_PHI_NEAR = re.compile(
    r"\b(glyk\w*|glucose\w*|cukr\w*|sacharid\w*|carb\w*|davk\w*|dávk\w*"
    r"|bolus\w*|bazal\w*|basal\w*|inzul\w*|insulin\w*|hmotnost\w*|vah\w*"
    r"|váh\w*|tlak\w*|cgm|sgv|iob|cob|hba1c)([^\d\n:./]{0,20})"
    r"\d{1,4}(?:[.,]\d{1,2})?\b",
    re.IGNORECASE,
)
# ``bg`` samostatně — jen když číslo následuje TĚSNĚ (``bg_3.2``, ``bg=5,1``,
# ``bg 4.2``). Volnější pravidlo by rozbilo provozní klíče background smyčky
# (``bg_consecutive_failures 3``), které v logu potřebujeme číst.
_RE_PHI_BG = re.compile(r"\bbg[ _\-=:]?\d{1,3}(?:[.,]\d{1,2})?\b", re.IGNORECASE)

_PHI_PLACEHOLDER = "<phi>"


def mask_serial(serial: Optional[str]) -> str:
    """Sériové číslo → stabilní neidentifikující otisk ``sn#a3f1c2d4``.

    Zrcadlí ``mobile/lib/core/utils/log_redaction.dart::maskSerial`` (stejný
    algoritmus i formát), aby log z mobilu a ze serveru říkaly totéž.
    ⚠️ Není to tajemství — je to hash krátkého řetězce; cílem je, aby se série
    neválela v logu doslovně, ne kryptografická nevystopovatelnost.
    """
    if not serial:
        return "sn#—"
    digest = hashlib.sha256(serial.encode("utf-8", "replace")).hexdigest()
    return f"sn#{digest[:8]}"


def redact_technical(text: Optional[str]) -> Optional[str]:
    """Zredaguj tajemství / identifikátory / PHI z technického textu.

    ``None`` projde beze změny. Nikdy nevyhazuje výjimku — redakce se nesmí
    stát důvodem, proč se chybová hláška ztratí (a už vůbec ne důvodem 500).
    """
    if text is None:
        return None
    try:
        s = str(text)
        if not s:
            return s

        # 1) tajemství (PŘED obecnými pravidly)
        s = _RE_PRAGMA_KEY.sub(lambda m: f"{m.group(1)}<redacted>", s)
        s = _RE_BEARER.sub("Bearer <redacted>", s)
        s = _RE_JWT.sub("<redacted-jwt>", s)
        s = _RE_SECRET_KV.sub(lambda m: f"{m.group(1)}=<redacted>", s)
        s = _RE_URL_SECRET.sub(lambda m: f"{m.group(1)}<redacted>", s)

        # 2) identifikátory
        s = _RE_EMAIL.sub("<redacted-email>", s)
        s = _RE_SERIAL_KV.sub(
            lambda m: f"{m.group(1)}={mask_serial(m.group(2))}", s
        )
        s = _RE_BIRTH_NUMBER.sub("<redacted-id>", s)

        # 3) PHI — klinické klíče PŘED jednotkami (jinak by jednotkové pravidlo
        #    sežralo jen číslo a klíč by zůstal s částí hodnoty).
        s = _RE_PHI_KV.sub(lambda m: f"{m.group(1)}={_PHI_PLACEHOLDER}", s)
        s = _RE_PHI_NEAR.sub(
            lambda m: f"{m.group(1)}{m.group(2)}{_PHI_PLACEHOLDER}", s
        )
        s = _RE_PHI_BG.sub(f"bg{_PHI_PLACEHOLDER}", s)
        s = _RE_GLUCOSE_UNIT.sub(_PHI_PLACEHOLDER, s)
        s = _RE_CARBS_UNIT.sub(_PHI_PLACEHOLDER, s)
        s = _RE_INSULIN_UNIT.sub(_PHI_PLACEHOLDER, s)

        # 2b) dlouhé číselné řady AŽ NAKONEC (ať se do nich nezamotá epoch ms
        #     v už zredagovaných částech; stack trace nemá 9cifrová čísla).
        s = _RE_LONG_DIGITS.sub("<redacted-num>", s)
        return s
    except Exception:  # pragma: no cover — redakce nikdy nesmí shodit zápis
        return "<redaction-failed>"


def sanitize_technical_text(
    text: Optional[str], max_len: int, *, collapse_ws: bool = False
) -> Optional[str]:
    """[redact_technical] + tvrdý strop délky (a volitelně sbalení bílých znaků).

    ``None`` / prázdný string → ``None`` (nullable sloupce zůstanou prázdné,
    ať se v DB neválí ``""``).
    """
    red = redact_technical(text)
    if red is None:
        return None
    if collapse_ws:
        red = re.sub(r"\s+", " ", red).strip()
    red = red.strip()
    if not red:
        return None
    return red[:max_len]


# ════════════════════════════════════════════════════════════════════════════
# DRUH CHYBY — `error_kind` / `error_code` jako KRÁTKÝ IDENTIFIKÁTOR (2026-09-11)
# ════════════════════════════════════════════════════════════════════════════
# ⭐⭐ PRAVIDLO, KVŮLI KTERÉMU TOHLE VZNIKLO:
#
#     Chybový log je MĚŘIDLO. ⛔ Když do něj teče očekávaný provoz — nebo když
#     se do grupovacích sloupců dostane volný text — přestane měřit.
#
# 🔴 CO SE STALO. Do `app_error_log.error_kind` (plaintext, String(80)) se
# dostal uříznutý slovník z odpovědi Dexcomu::
#
#     {'timestamp': <redacted-num>, 'path': '/ShareWebServices/Ser
#
# `error_kind` vstupuje do `fingerprint` (viz `services/app_error_service.
# compute_fingerprint`) a je to grupovací klíč poplachu „nová/narůstající
# chyba" v dohledu. Každý takový payload má tedy VLASTNÍ druh chyby ⇒ ⛔ nic
# se nespočítá dohromady, porucha se v agregaci rozdrolí na jednotlivé řádky
# a kolem zbyde hromada šumu. ⚠️ Přesně v tom šumu 10. 9. 2026 zapadl jediný
# řádek `_TypeError` (nová chyba) — nikdo ho nedohledal a našel se až druhý
# den cíleným SQL dotazem.
#
# 🪤 A druhý, tišší problém: `error_kind`/`error_code` jsou ZÁMĚRNĚ plaintext
# (jinak by nešly agregovat v SQL), zatímco volný text patří do `detail`,
# které se ukládá Fernetem zašifrované. Výřez cizí HTTP odpovědi v plaintext
# sloupci je tedy i porušení návrhu z `models/app_error_log.py`.
#
# ⭐ PRAVIDLO (pořadí = priorita):
#   1. **Jeden token bez mezer** (`_TypeError`, `json.decoder.JSONDecodeError`,
#      `DioException.badResponse.409`, `504`) ⇒ ⛔ NEMĚNÍME. To je drtivá
#      většina provozu a nesmí se jí hnout ani otisk.
#   2. **`TřídaError: text`** ⇒ jméno třídy (`AttributeError`). Klasický tvar
#      naformátované výjimky.
#   3. **Věta** ⇒ „slovní otisk": první nejvýš tři ČISTĚ ABECEDNÍ slova
#      zleva, malými, spojená `_` („JSON decode error: error code: 504" →
#      `json_decode_error`). ⭐ Čísla, cesty a payloady se do klíče nedostanou,
#      takže dvě různá provedení TÉŽE hlášky dají TÝŽ druh ⇒ agregace je zase
#      spojí. ⛔ Jakmile narazíme na token, který není slovo, končíme — ⛔ slova
#      se nesbírají zevnitř payloadu.
#   4. **Nic z toho** (začíná `{`, `'`, `<`, `(`…) ⇒ `fallback` volajícího.
#
# ⚠️ ASCII-ONLY slova nejsou přehlédnutí, ale pojistka: české hlášky
# (a v nich potenciálně jméno jídla) se do plaintext klíče skoro nikdy
# nedostanou — `uložit` kvůli `ž` neprojde a sbírání slov na něm skončí.
#
# ⛔ ZTRÁTA INFORMACE SE NEKONÁ: co se z klíče odřízne, volající ukládá do
# `detail.message` (šifrované) — viz `utils/logging_telemetry.capture` a
# `services/app_error_service.build_row`.

# 1) jeden token bez bílých znaků — smí začínat i `_` (Dart `_TypeError`)
_RE_KIND_TOKEN = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-+/]*$")
# 2) „AttributeError: …", „json.decoder.JSONDecodeError: …", „Exception: …"
# ⚠️ Předpona je ZÁMĚRNĚ nepovinná — bez toho by se holé `Exception: <věta>`
# nerozpoznalo jako třída (první znak spolkne `[A-Za-z_]`) a spadlo by to na
# slovní otisk, tedy by se do plaintext sloupce vtáhlo první slovo věty.
_RE_KIND_CLASS = re.compile(
    r"^((?:[A-Za-z_][A-Za-z0-9_.]*)?(?:Error|Exception|Warning|Exit|Interrupt))\b"
)
# 3) čistě abecední slovo (bez číslic, bez diakritiky, bez interpunkce)
_RE_KIND_WORD = re.compile(r"^[A-Za-z][A-Za-z_\-]*$")
_KIND_WORDS_MAX = 3
# Interpunkce, která smí viset na KONCI slova („error:", „reading,").
_KIND_TRAIL = ".,:;!?)]}\"'"
# ⛔ KLINICKÁ SLOVA DO PLAINTEXT KLÍČE NEPATŘÍ. Hodnoty (`3.2 mmol/L`) sice
# redakce vyčistí, ale i samotné slovo je informace o pacientovi (viz
# `redact_log_context` — proto se nevracejí ani NÁZVY zahozených klíčů).
# Slovní otisk se na takovém slově ZASTAVÍ; věta i tak zůstane v šifrovaném
# `detail`. Diakritika je odfiltrovaná už tím, že slovo musí být ASCII.
_KIND_WORD_STOP = frozenset({
    "glucose", "glycemia", "glykemie", "bg", "cgm", "sgv", "mmol", "mgdl",
    "carbs", "sacharidy", "sacharid", "insulin", "inzulin", "bolus", "basal",
    "bazal", "dose", "davka", "iob", "cob", "isf", "icr", "hba1c",
    "weight", "vaha", "systolic", "diastolic", "tlak", "note", "notes",
    "poznamka", "meal", "jidlo", "birth", "narozeni", "email", "serial",
})


def normalize_error_kind(
    raw: Optional[str],
    *,
    max_len: int = 80,
    fallback: Optional[str] = "unstructured_log",
) -> Optional[str]:
    """Cokoli → krátký identifikátor typu chyby (grupovací klíč).

    Vrací ``None``, jen když na vstupu po redakci nic nezbylo — ⭐ „prázdný
    druh chyby" si volající řeší sám (mobilní ingest ho odmítá, serverový
    sběrač ho zahazuje) a ⛔ tahle funkce mu to rozhodnutí nesmí přebít.

    ``fallback`` se použije, když text BYL, ale nešlo z něj poctivě odvodit
    identifikátor. ⭐ Volající tam posílá kbelík vázaný na modul
    (``unstructured_log.pydexcom``), ⛔ ne jeden globální — jinak by se nová
    chyba z jiné knihovny schovala do už existující skupiny a poplach
    „nová chyba" by o ní mlčel.

    ⛔ NIKDY nevyhazuje — redakce ani normalizace nesmí být důvod, proč se
    chyba ztratí.
    """
    try:
        text = sanitize_technical_text(
            str(raw).split("\n", 1)[0] if raw is not None else None,
            max(max_len, 200),
            collapse_ws=True,
        )
        if not text:
            return None
        # 1) už je to identifikátor / kód — beze změny (jen strop délky)
        if _RE_KIND_TOKEN.match(text):
            return text[:max_len]
        # 2) naformátovaná výjimka → jméno třídy
        match = _RE_KIND_CLASS.match(text)
        if match:
            return match.group(1)[:max_len]
        # 3) slovní otisk věty
        words: list[str] = []
        for token in text.split(" "):
            token = token.rstrip(_KIND_TRAIL)
            if not _RE_KIND_WORD.match(token):
                break
            if token.lower() in _KIND_WORD_STOP:
                break
            words.append(token.lower())
            if len(words) >= _KIND_WORDS_MAX:
                break
        if words:
            return "_".join(words)[:max_len]
        # 4) payload / uvozovka / závorka — do klíče nepatří vůbec nic z toho
        return fallback[:max_len] if fallback else fallback
    except Exception:  # pragma: no cover — normalizace nesmí shodit zápis
        return fallback


def merge_dropped_text(
    message: Optional[str], *pairs: "tuple[Optional[str], Optional[str]]"
) -> Optional[str]:
    """Vrať `message` doplněnou o texty, které normalizace uřízla z klíčů.

    ``pairs`` jsou dvojice ``(syrový_text, normalizovaná_hodnota)``. Co se
    liší, ⭐ se předřadí do zprávy (odděleno ``|``), ⛔ co už ve zprávě je, se
    nekopíruje podruhé.

    ⚠️ PROČ: ``error_kind``/``error_code`` jsou plaintext grupovací sloupce a
    nesmí v nich být věta. ⛔ Ta věta se ale nesmí ani ztratit — bez ní by
    v dohledu zbyl druh chyby bez jediného slova o tom, co se stalo. ⭐ Patří
    do ``detail`` (šifrované).
    """
    parts: list[str] = []
    existing = message or ""
    for raw, normalized in pairs:
        if not raw or raw == normalized:
            continue
        if raw in existing or raw in parts:
            continue
        parts.append(raw)
    if not parts:
        return message
    if existing:
        parts.append(existing)
    return " | ".join(parts)


# ════════════════════════════════════════════════════════════════════════════
# SERVEROVÉ LOGY — redakce STRUKTUROVANÉHO kontextu (2026-08)
# ════════════════════════════════════════════════════════════════════════════
# Serverová telemetrie chyb (utils/logging_telemetry.py) bere kontext ze
# structlog eventu, tedy z LIBOVOLNÝCH kwargů, které kdokoli v kódu napsal:
#
#     logger.error("dose.save_failed", user_id=1, bg=3.2, carbs=45, dose=4.5)
#
# Redakce hodnot (redact_technical) je tu až DRUHÁ obrana. První je
# STRUKTURÁLNÍ — jako u mobilní cesty (services/app_error_service.sanitize_detail):
# projde jen to, co je na allowlistu KLÍČŮ. Cokoli jiného se zahodí i s hodnotou,
# takže se nová klinická proměnná v logu nemůže „propašovat" tím, že ji redakční
# regex nezná.
#
# Proč allowlist a ne denylist: denylist by musel předvídat každý budoucí název
# klinické proměnné v celém backendu. Allowlist musí předvídat jen to, co je
# užitečné pro ladění — a když někdo přidá nový technický klíč, nejhorší dopad
# je, že v telemetrii chybí (ne že v ní je glykémie).
#
# ⛔ `user_id` NENÍ a NESMÍ být na allowlistu. Serverová chyba se ukládá jako
#    PROVOZNÍ (systémový) záznam bez vazby na osobu — viz rozhodnutí o souhlasu
#    v docstringu utils/logging_telemetry.py.
LOG_CONTEXT_ALLOWLIST: frozenset = frozenset({
    # kde v systému
    "event", "logger", "level", "module", "component", "section", "func",
    "task", "task_name", "job", "scheduler", "stage", "step", "phase",
    # HTTP
    "path", "endpoint", "route", "url", "method", "http_method",
    "status", "status_code", "http_status",
    # co se stalo
    "error", "error_type", "error_class", "error_code", "exception",
    "exception_type", "exc_type", "reason", "cause", "code", "detail",
    "message", "msg", "kind", "category", "state", "result", "outcome",
    # kolik / jak dlouho (čistě technické metriky)
    "attempt", "attempts", "retry", "retries", "count", "rows", "items",
    "processed", "accepted", "rejected", "duplicates", "batch", "batch_size",
    "limit", "offset", "window", "days", "duration_ms", "elapsed_ms",
    "timeout", "timeout_s", "interval",
    # provoz
    "source", "source_key", "provider", "operation", "op", "table",
    "migration", "revision", "schema_version", "version", "environment",
    # 2026-09-02: verze APK z hlavičky `X-App-Version` (chybové handlery
    # v main.py). ⚠️ Bez tohohle klíče by se hodnota TIŠE zahodila jako
    # neznámý klíč a v telemetrii by zbylo jen `dropped_keys+1` — funkce by
    # vypadala hotová a nefungovala by.
    # ⛔ Není to PHI: je to číslo buildu appky ("1.0.1+2"), ne údaj o člověku.
    # Hodnota navíc prochází `sanitize_technical_text` jako každá jiná.
    "app_version",
    # 2026-08-24: stavové kontroly (pozitivní detekce). Bez těchhle klíčů byl
    # poplach `libre.ingest_stale` k ničemu — v detailu zbylo doslova
    # `dropped_keys=5` a majitel se nedozvěděl to jediné podstatné: JAK DLOUHO
    # data nechodí. Poplach, ze kterého nepoznáš závažnost, nutí lezt do logů;
    # a co nutí lézt do logů, na to se časem přestane koukat.
    #
    # ⚠️ Žádný z nich není PHI: `stale_sec` je délka mezery v sekundách,
    # `sensor_present` je boolean „hlásí poskytovatel senzor?". Naměřené
    # hodnoty glykémie se sem nikdy nedostanou — ty nejsou a nebudou
    # na allowlistu.
    "stale_sec", "stale_min", "last_status", "last_reason", "last_stage",
    "sensor_present", "reached_provider", "flagged", "fetched", "transient",
    # 2026-08-25: startup kontrola vendorovaného Chart.js
    # (`report.vendor_assets_missing`). `missing` je čárkou oddělený seznam
    # JMEN SOUBORŮ knihoven, `hint` je návod, co spustit. Žádné PHI.
    # ⚠️ `missing` se do logu předává jako STRING, ne list — redakce níže
    # zahazuje list/dict/tuple i pro klíče na allowlistu.
    "missing", "missing_count", "hint",
    # ⭐ V5-Z2 (26. 9. 2026) — V5-B Předat 4 + P4 (c). Bez nich by z nových
    # událostí v telemetrii zbylo jen `dropped_keys` (DK11: poplach, ze kterého
    # nepoznáš rozsah, je napůl tichý). Všechno jsou POČTY nebo pořadí položky
    # v dávce — ⛔ žádná glykémie, ⛔ žádné ID osoby:
    #   * `index`, `rejected_unknown_source` — příjem glykémie odmítl položku
    #     s neznámým zdrojem (starý most Juggluco),
    #   * `files_pending` — kolik souborů smazaného účtu zůstalo v koši,
    #   * `artifacts_failed` — kolik de-id artefaktů se nepodařilo smazat,
    #   * `potlaceno`, `zablokovano`, `vadne_radky` — souhrn přehrání deníku
    #     odvolání (`services/erasure_ledger.py`),
    #   * `smazano`, `zbylo`, `purged`, `failed` — souhrn týdenního dočištění
    #     (`cleanup_tasks.cleanup_erasure_leftovers`).
    # ⛔ ZÁMĚRNĚ CHYBÍ `trash_path`: cesta má tvar `<upload_dir>/.trash/<uid>-<čas>`
    #    ⇒ nese user_id, který na allowlistu být nesmí (viz výš). Počet
    #    `files_pending` k poplachu stačí; cestu najde člověk v logu serveru.
    "index", "rejected_unknown_source",
    "files_pending", "artifacts_failed",
    "potlaceno", "zablokovano", "vadne_radky",
    "smazano", "zbylo", "purged", "failed",
    # ⭐ PA-P1 (27. 9. 2026, O48 / O138 B): souhrn příjmu dávek glykémie
    # a inzulinu — POČET položek odmítnutých validací (DK11). ⛔ Žádná
    # hodnota, ⛔ žádné ID osoby. (Jména vadných polí `fields` ⛔ ZÁMĚRNĚ ne —
    # v telemetrii nejsou potřeba, stačí `error_code`.)
    "rejected_invalid",
})

# Strop na jednu hodnotu kontextu (celý kontext má vlastní strop u volajícího).
_CTX_VALUE_MAX = 120


def redact_log_context(
    event_dict: dict, *, skip_keys: "frozenset[str] | set[str] | None" = None
) -> "tuple[Optional[str], int]":
    """Structlog event_dict → jeden redagovaný řetězec ``k=v k=v`` + počet
    zahozených klíčů.

    Vrací ``(context_string_or_None, dropped_count)``. ``dropped_count`` je
    ZÁMĚRNĚ jen číslo — názvy zahozených klíčů se nevracejí, protože i samotný
    název (``glucose``, ``meal_name``) je informace o pacientovi.

    Nikdy nevyhazuje výjimku (telemetrie nesmí být důvod pádu logu).
    """
    if not isinstance(event_dict, dict):
        return None, 0
    skip = skip_keys or frozenset()
    parts: list[str] = []
    dropped = 0
    try:
        for key in sorted(event_dict.keys()):
            if not isinstance(key, str) or key.startswith("_"):
                dropped += 1
                continue
            if key in skip:
                continue
            if key not in LOG_CONTEXT_ALLOWLIST:
                dropped += 1
                continue
            value = event_dict[key]
            if value is None or isinstance(value, (dict, list, tuple, set, bytes)):
                # Vnořené struktury do kontextu nepatří — nejde je rozumně
                # zredagovat a bývají v nich celé payloady.
                dropped += 1
                continue
            cleaned = sanitize_technical_text(
                str(value), _CTX_VALUE_MAX, collapse_ws=True
            )
            if cleaned:
                parts.append(f"{key}={cleaned}")
        if not parts:
            return None, dropped
        return " ".join(parts), dropped
    except Exception:  # pragma: no cover — redakce nikdy nesmí shodit log
        return "<redaction-failed>", dropped
