"""AUD8-020 — tajemství v URL se NESMÍ dostat do logu.

PROČ TENHLE MODUL VZNIKL
------------------------
Odkaz na report pro lékaře má tvar ``/report/{token}``, kde ``token`` je
``secrets.token_urlsafe(32)`` s **48hodinovým přístupem ke kompletní zdravotní
dokumentaci pacienta** (žádné přihlášení, token JE heslo). Ten token se ale
ocital hned ve TŘECH záznamech:

  1. **nginx access log** — výchozí formát ``combined`` loguje ``$request``,
     tedy celou cestu i s tokenem (řeší ``nginx/nginx.conf``, viz tam).
  2. **uvicorn access log** — ``'%s - "%s %s HTTP/%s" %d'``, kde třetí argument
     je ``get_path_with_query_string(scope)`` = cesta **i s query stringem**.
     Jde do stdout kontejneru → ``docker logs glucobite``.
  3. **``app_error_log`` v DATABÁZI** (0068 telemetrie) — nejhorší z těch tří.
     ``main.unhandled_exception_handler`` loguje ``path=request.url.path``;
     structlog processor to odbočí do tabulky ``app_error_log.endpoint``
     a dohledové centrum to ukáže v seznamu chyb. ``normalize_endpoint()``
     sice zahazuje query a šablonuje číselná/hex/UUID ID, ale token
     ``token_urlsafe`` je base64url (velká písmena + ``-``/``_``), takže mu
     projde **celý** a **uloží se natrvalo**.

Tenhle modul je společná redakce pro (2) a (3). Pro (1) je ekvivalentní
opatření v nginx configu (vlastní ``log_format`` bez ``$request``).

CO ZŮSTÁVÁ (a proč to stačí)
----------------------------
Cílem NENÍ přestat vědět, že se odkaz otevřel — to je požadavek D-05. Auditní
stopa je vedená **v aplikaci, ne v access logu**:
``routers/report_html._record_access`` při každém SKUTEČNÉM odeslání reportu

  * bumpne ``report_tokens.access_count`` + ``last_accessed_at``,
  * zapíše ``audit_log`` s ``action="report.viewed"``, ``user_id`` vlastníka,
    ``entity_id`` tokenu, **IP adresou a user-agentem** čtenáře.

Access log tedy o audit nepřicházi — ztrácí jen tu jedinou položku, která tam
nikdy neměla být (samotný token). Redigovaný řádek dál nese IP, čas, metodu,
status, velikost odpovědi a user-agenta.

FAIL-SAFE
---------
Filtr běží v logging cestě, kterou používají i CGM/alarm smyčky. Proto:
  * je čistě řetězcový (žádné I/O, žádný await, žádná regex katastrofa —
    vzory jsou lineární),
  * je idempotentní (opakovaná instalace nepřidá druhý filtr),
  * při JAKÉKOLI vlastní chybě záznam **zahodí** (``return False``), ne pustí.
    Fail-open by tady znamenal únik PHI; fail-closed znamená jeden chybějící
    access řádek — a ten je nahraditelný (viz auditní stopa výše).
"""
from __future__ import annotations

import logging
import re

__all__ = [
    "AccessLogPathRedactionFilter",
    "install_access_log_redaction",
    "install_uvicorn_error_redaction",
    "UvicornErrorIntegrityRedactionFilter",
    "redact_url_path",
    "REDACTED",
]

REDACTED = "[REDACTED]"

# Query parametry, jejichž HODNOTA je tajemství. Redaguje se hodnota, název
# zůstává — v logu je pak vidět, že tam parametr byl, ale ne co v něm bylo.
_SECRET_QUERY_KEYS = frozenset({
    "token", "access_token", "refresh_token", "id_token", "reset_token",
    "code", "key", "api_key", "apikey", "secret", "client_secret",
    "password", "passwd", "pwd", "signature", "sig", "auth", "authorization",
    "session", "sid",
    # ⭐ BE-3 (29. 10. 2026): OAuth `state` (Oura /callback?code=…&state=…) —
    # podepsaný záložní `state` nese user_id + podpis a do 10 min jde uplatnit.
    "state",
    # ⭐ R2-4 (29. 10. 2026): zvací kód domácnosti (`glucobite://register?invite_code=…`,
    # `/auth/invite/…?invite_code=…`) — kdo ho z logu opíše, založí si účet.
    "invite_code",
})

# Cesty, jejichž N-tý segment je tajemství:  prefix -> index segmentu.
# Indexuje se od 0 na výsledku ``path.strip("/").split("/")``.
#   /report/{token}            -> ["report", "{token}"]                 idx 1
#   /report/{token}/pdf        -> ["report", "{token}", "pdf"]          idx 1
#   /report/{token}/status     -> ["report", "{token}", "status"]       idx 1
_SECRET_PATH_SEGMENT = {"report": 1}

# Segmenty, které pod výše uvedeným indexem tajemství NEJSOU — jsou to pevné
# literály, které si drží sám backend (``/report/_assets/chart.js``). Nechat je
# čitelné se hodí: podle nich se pozná, jestli se reportu vůbec načetly grafy.
_PUBLIC_SEGMENTS = frozenset({"_assets"})

# Detekce „tohle vypadá jako neredigované tajemství" pro záznamy, kterým
# nerozumíme (jiná verze uvicornu → jiný tvar ``record.args``).
# `(?!\[)` a `(?!\[REDACTED\])` zabraňují tomu, aby už zredigovaný text
# spustil zahození záznamu.
_SUSPECT_RE = re.compile(
    r"/report/(?!_assets(?:/|$|\?))(?!\[)[A-Za-z0-9_.~-]{8,}"
    r"|(?:token|access_token|refresh_token|code|secret|password|sig|signature|key)"
    r"=(?!\[REDACTED\])[^&\s\"']+",
    re.IGNORECASE,
)


def _redact_path(path: str) -> str:
    """``/report/AbC-123…/pdf`` → ``/report/[REDACTED]/pdf``."""
    if "/" not in path:
        return path
    leading = "/" if path.startswith("/") else ""
    trailing = "/" if path.endswith("/") and len(path) > 1 else ""
    segments = [seg for seg in path.split("/") if seg]
    if not segments:
        return path
    index = _SECRET_PATH_SEGMENT.get(segments[0].lower())
    if index is None or index >= len(segments):
        return path
    if segments[index] in _PUBLIC_SEGMENTS or segments[index] == REDACTED:
        return path
    segments[index] = REDACTED
    return leading + "/".join(segments) + trailing


def _redact_query(query: str) -> str:
    """``token=abc&lang=cs`` → ``token=[REDACTED]&lang=cs``."""
    parts = []
    for part in query.split("&"):
        name, eq, _value = part.partition("=")
        if eq and name.strip().lower() in _SECRET_QUERY_KEYS:
            parts.append(f"{name}={REDACTED}")
        else:
            parts.append(part)
    return "&".join(parts)


def redact_url_path(raw: object) -> object:
    """Odstraní tajemství z cesty (a případného query stringu).

    Nic jiného nemění — vstup bez tajemství se vrací **beze změny**, takže se
    dá volat plošně. Ne-řetězcový vstup projde beze změny (volající často
    předává ``None``).
    """
    if not isinstance(raw, str) or not raw:
        return raw
    path, sep, query = raw.partition("?")
    redacted_path = _redact_path(path)
    if not sep:
        return redacted_path
    return f"{redacted_path}?{_redact_query(query)}"


def _safe_message(record: logging.LogRecord) -> str:
    try:
        return record.getMessage()
    except Exception:  # pragma: no cover — poškozený záznam
        return f"{record.msg!r} {record.args!r}"


class AccessLogPathRedactionFilter(logging.Filter):
    """Vymaže tajemství z access log záznamů uvicornu.

    Uvicorn (0.11 → 0.34 včetně 0.27.1, kterou tenhle projekt pinuje) loguje
    přístup jako::

        logger.info('%s - "%s %s HTTP/%s" %d',
                    client_addr, method, full_path, http_version, status_code)

    tj. ``record.args`` je pětice a **cesta je na indexu 2**. Tenhle tvar čte
    i ``uvicorn.logging.AccessFormatter``, takže přepsání ``args[2]`` je jediný
    zásah, který stačí — a nezávisí na tom, jestli je formatter uvicorní nebo
    vyměněný.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            args = record.args
            if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
                redacted = redact_url_path(args[2])
                if redacted != args[2]:
                    record.args = (args[0], args[1], redacted, args[3], args[4])
                return True
            # Neznámý tvar záznamu → nevíme, kde přesně tajemství je.
            # Pustíme ho jen tehdy, když v něm prokazatelně žádné není.
            return _SUSPECT_RE.search(_safe_message(record)) is None
        except Exception:  # pragma: no cover — fail-closed, viz docstring
            return False


_FILTER = AccessLogPathRedactionFilter()

# Loggery, na kterých access log reálně vzniká. ``uvicorn.access`` má
# ``propagate = False`` a vlastní handler, takže se ke kořenovému (structlog)
# handleru nikdy nedostane — filtr proto musí viset přímo na něm.
_ACCESS_LOGGER_NAMES = ("uvicorn.access", "hypercorn.access", "gunicorn.access")


def install_access_log_redaction(
    logger_names: tuple[str, ...] = _ACCESS_LOGGER_NAMES,
) -> list[str]:
    """Pověsí redakci na access loggery. Idempotentní; vrací dotčená jména.

    Pořadí vůči uvicornu je bezpečné v obou směrech:
      * uvicorn konfiguruje logging v ``Config.__init__``, tedy JEŠTĚ PŘED tím,
        než naimportuje ``main:app`` — v provozu tedy instalujeme až po něm;
      * kdyby se pořadí obrátilo (testy, embedded běh), ``logging.config``
        při konfiguraci loggeru odstraňuje jen *handlery*, filtry na loggeru
        nechává → instalace přežije i tak.

    Filtr se věší i na existující handlery daného loggeru (pás i šle: kdyby
    někdo záznam poslal handleru napřímo).
    """
    touched: list[str] = []
    for name in logger_names:
        target = logging.getLogger(name)
        changed = False
        if not any(isinstance(f, AccessLogPathRedactionFilter) for f in target.filters):
            target.addFilter(_FILTER)
            changed = True
        for handler in list(target.handlers):
            if not any(isinstance(f, AccessLogPathRedactionFilter) for f in handler.filters):
                handler.addFilter(_FILTER)
                changed = True
        if changed:
            touched.append(name)
    return touched


# ── ⭐ R3-3 (3. 11. 2026): traceback v `uvicorn.error` bez `Key (email)=…` ──
# R2-8 (29. 10.) vyčistilo NÁŠ zápis neošetřené výjimky (`main.
# _popis_neosetrene_chyby`). Starlette (`ServerErrorMiddleware`) ale výjimku po
# našem handleru ZNOVU vyhodí a uvicorn ji zaloguje do `uvicorn.error`
# („Exception in ASGI application“) i s celým textem — u porušené unikátnosti
# asyncpg DETAIL ``Key (email)=(jan@…) already exists`` a SQLAlchemy text
# INSERTu s parametry (e-mail, bcrypt hash). Ten řádek jde do stdout kontejneru.
# ⇒ Filtr na `uvicorn.error`: když záznam nese výjimku, jejíž řetěz obsahuje
# IntegrityError (nebo text „Key (…)=“), traceback se ZAHODÍ a místo něj zůstane
# typ + název constraintu (jméno ze schématu, ⛔ žádná hodnota).
# ⛔ Záznam se NEZAHAZUJE (víme, že něco padlo) a ostatní výjimky beze změny.
_KEY_DETAIL_RE = re.compile(r"Key \([^)]*\)=")
_CONSTRAINT_RE = re.compile(r'constraint "([A-Za-z0-9_]{1,63})"')
_ERROR_LOGGER_NAMES = ("uvicorn.error",)


def _retez_vyjimek(exc: BaseException | None) -> list[BaseException]:
    vysledek: list[BaseException] = []
    while exc is not None and len(vysledek) < 10 and exc not in vysledek:
        vysledek.append(exc)
        dalsi = getattr(exc, "orig", None)
        if not isinstance(dalsi, BaseException) or dalsi in vysledek:
            dalsi = exc.__cause__ or exc.__context__
        exc = dalsi
    return vysledek


def _je_citliva_integrity(exc: BaseException) -> bool:
    for e in _retez_vyjimek(exc):
        jmena = {t.__name__ for t in type(e).__mro__}
        if "IntegrityError" in jmena or "IntegrityConstraintViolationError" in jmena:
            return True
        try:
            if _KEY_DETAIL_RE.search(str(e)):
                return True
        except Exception:  # noqa: BLE001 — str() výjimky nesmí shodit log
            return True
    return False


def _constraint_z_retezu(exc: BaseException) -> str | None:
    for e in _retez_vyjimek(exc):
        nazev = getattr(e, "constraint_name", None)
        if isinstance(nazev, str) and nazev:
            return nazev[:63]
    for e in _retez_vyjimek(exc):
        try:
            m = _CONSTRAINT_RE.search(str(e))
        except Exception:  # noqa: BLE001
            m = None
        if m:
            return m.group(1)
    return None


class UvicornErrorIntegrityRedactionFilter(logging.Filter):
    """R3-3: z tracebacku v `uvicorn.error` vyřadí text IntegrityError."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            info = record.exc_info
            exc = None
            if isinstance(info, BaseException):
                exc = info
            elif isinstance(info, tuple) and len(info) == 3:
                exc = info[1]
            if exc is None or not _je_citliva_integrity(exc):
                return True
            constraint = _constraint_z_retezu(exc) or "unknown"
            zprava = _safe_message(record)
            record.msg = (f"{zprava} [{type(exc).__name__} "
                          f"(constraint={constraint}): <hidden — R2-8/R3-3>]")
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            return True
        except Exception:  # pragma: no cover — fail-closed: radši bez záznamu
            return False


_ERROR_FILTER = UvicornErrorIntegrityRedactionFilter()


def install_uvicorn_error_redaction(
    logger_names: tuple[str, ...] = _ERROR_LOGGER_NAMES,
) -> list[str]:
    """Pověsí R3-3 filtr na `uvicorn.error` (+ jeho handlery). Idempotentní."""
    touched: list[str] = []
    for name in logger_names:
        target = logging.getLogger(name)
        changed = False
        if not any(isinstance(f, UvicornErrorIntegrityRedactionFilter)
                   for f in target.filters):
            target.addFilter(_ERROR_FILTER)
            changed = True
        for handler in list(target.handlers):
            if not any(isinstance(f, UvicornErrorIntegrityRedactionFilter)
                       for f in handler.filters):
                handler.addFilter(_ERROR_FILTER)
                changed = True
        if changed:
            touched.append(name)
    return touched
