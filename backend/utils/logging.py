import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import structlog

from utils.logging_telemetry import telemetry_processor


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def _add_file_handler(root: logging.Logger, formatter: logging.Formatter) -> None:
    """Druhý výstup logu do souboru v ``/app/logs`` — aby PŘEŽIL recreate kontejneru.

    PROČ (2026-08-25): Docker drží stdout log **uvnitř kontejneru**. Každý
    ``docker compose up -d`` po přebuildu vyrobí NOVÝ kontejner → historie
    začíná od nuly. 25. 8. to znamenalo, že ``docker compose logs --since 72h``
    vrátil **7 řádků** a zpětně dohledat noční průběh nešlo. U aplikace, která
    hlídá noční hypoglykémie, je to vážné: když v noci něco selže a ráno není
    jak zjistit co, tak se to nikdy neopraví.

    ``/app/logs`` je bind-mount na hostitele (``docker-compose.yml``), takže
    soubor recreate přežije. Rotace ``LOG_FILE_MAX_BYTES`` × ``LOG_FILE_BACKUP_COUNT``
    (výchozí 50 MB × 5 ≈ 300 MB strop) — bez ní by log časem zaplnil disk.

    ⚠️ **FAIL-SAFE, NIKDY NEVYHAZUJE.** Bind-mount přebíjí ``chown`` z Dockerfile
    (přesně to potkalo ``/app/data`` 4. 8.: tiše nešel report ani nahrávání
    lékařských dokumentů). Když se sem nedá psát, logování na stdout **jede dál**
    a jen se o tom nahlas ví.

    ⚠️ **POZITIVNÍ DETEKCE.** Selhání se hlásí jako ERROR (→ telemetrie →
    dohledový dashboard), úspěch jako INFO s cestou. Bez toho by „logy se
    neukládají" byl přesně ten typ poruchy, který nikdo nezpozoruje — až ve
    chvíli, kdy je potřebuje.

    Vypnout: ``LOG_TO_FILE=false``.
    """
    if os.getenv("LOG_TO_FILE", "true").strip().lower() in {"0", "false", "no", "off"}:
        logging.getLogger(__name__).info("logging.file_handler.disabled")
        return

    directory = Path(os.getenv("LOG_DIR", "/app/logs"))
    target = directory / "glucobite.log"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            target,
            maxBytes=_env_int("LOG_FILE_MAX_BYTES", 50 * 1024 * 1024),
            backupCount=_env_int("LOG_FILE_BACKUP_COUNT", 5),
            encoding="utf-8",
        )
    except OSError as exc:
        logging.getLogger(__name__).error(
            "logging.file_handler_failed",
            extra={"error_type": type(exc).__name__},
        )
        return

    handler.setFormatter(formatter)
    root.addHandler(handler)
    logging.getLogger(__name__).info("logging.file_handler.ok")


#: K-F9S-2 (28. 10. 2026): knihovny, které na INFO logují CELOU adresu
#: každého požadavku (``HTTP Request: PUT https://…/v1/drop/<klíč> …``).
#: Adresa přijímací schránky darování obsahuje odvozený klíč objektu
#: (a obecně URL může nést token) ⇒ ⛔ nesmí do logu.
_HLUCNE_HTTP_LOGGERY: tuple[str, ...] = ("httpx", "httpcore")


def ztlum_http_knihovny() -> None:
    """Loggery ``httpx`` / ``httpcore`` jen od WARNING (⛔ URL požadavků v logu).

    Idempotentní, nikdy nevyhazuje. Volá ``setup_logging`` a pro jistotu i
    ``services/donation_schranka.py`` při importu (testy / jiné vstupy, které
    ``setup_logging`` nevolají). Varování a chyby knihoven zůstávají vidět."""
    for name in _HLUCNE_HTTP_LOGGERY:
        try:
            logging.getLogger(name).setLevel(logging.WARNING)
        except Exception:  # noqa: BLE001 — logování nesmí shodit start
            pass


def setup_logging(debug: bool = False) -> None:
    """
    Configure structlog with JSON output (production) or pretty console (debug).
    Call once at app startup before any logger is used.
    """
    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.ExceptionRenderer(),
        # 2026-08: odbočka každé serverové chyby do `app_error_log`.
        # ⚠️ MUSÍ být AŽ ZA ExceptionRenderer — ten teprve převede `exc_info`
        # na hotový text v `event_dict["exception"]`, což je stack trace, kvůli
        # kterému to celé je.
        # ⚠️ MUSÍ být PŘED wrap_for_formatter (ten event_dict zabalí pro
        # stdlib formatter a další processory ho už nevidí jako slovník).
        # Processor je čistě paměťový a nikdy nevyhazuje — viz docstring
        # utils/logging_telemetry.py, sekce FAIL-SAFE. Do `foreign_pre_chain`
        # se dostane přes tentýž seznam, takže se pokryjí i chyby knihoven
        # logované přes stdlib `logging` (uvicorn, SQLAlchemy).
        telemetry_processor,
    ]

    renderer = structlog.dev.ConsoleRenderer() if debug else structlog.processors.JSONRenderer()

    structlog.configure(
        processors=shared_processors
        + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processor=renderer,
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    # K-F9S-2: i v debug režimu ⛔ URL požadavků z httpx/httpcore.
    ztlum_http_knihovny()

    # Až PO stdout handleru — kdyby soubor nešel založit, má se ta zpráva
    # kam vypsat.
    _add_file_handler(root, formatter)


def get_logger(name: str = __name__) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger. Use key=value pairs, never f-strings."""
    return structlog.get_logger(name)
