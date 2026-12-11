"""Pozitivni detekce zapisovatelnosti uloziste (``settings.upload_dir``).

PROC TENHLE MODUL VZNIKL (incident 2026-08-04)
----------------------------------------------
Hostitelsky adresar ``${GB_HOME}/data`` patril ``root:root``, kontejner
bezi jako ``uid=100(glucobite)``. Bind-mount ``../data:/app/data`` **prekryje**
adresar z obrazu, takze ``chown`` z Dockerfile na nej nema zadny vliv — plati
prava z hostitele. Zapis do ``/app/data`` tedy tise selhaval:

* cache reportu se neulozila -> report se pocital znovu pri KAZDEM otevreni (~10 s),
* a hlavne **nesly nahrat lekarske dokumenty** (``medical_documents``), protoze
  ``/app/data`` je ``settings.upload_dir``. To by se ukazalo az u pacientky.

Selhani zapisu bylo pritom korektne zalogovane (``report.cache_write_failed``,
uroven ERROR) — jenze se hlidal jen PRIZNAK ("spadl request?"), ne STAV
("funguje uloziste?"). Cache, ktera tise nefunguje, vypada jako pomaly kod.

CO TENHLE MODUL DELA
--------------------
Projektove pravidlo: **pojistky hlidaji STAV, ne priznaky selhani.** Modul proto
dela SKUTECNY zapisovy test (vytvor soubor -> precti -> porovnej obsah -> smaz)
a vysledek drzi jako stav, ktery se da precist z:

* logu (INFO ``storage.upload_dir.ok`` / ERROR ``storage.upload_dir.not_writable``),
* ``GET /api/health``   -> ``checks.storage.status`` (neautentizovane -> jen status),
* ``GET /api/health/ops`` -> ``storage`` (chraneno X-API-Key -> + faze a trida chyby),
* dohledoveho centra (``/api/internal/admin-dashboard/v1/system`` a ``/overview``).

FAIL-LOUD, NE FAIL-STOP
-----------------------
Modul **nikdy nevyhazuje** a start aplikace **nikdy neblokuje**. Report i uploady
jsou mene dulezite nez alarmy a CGM cesta — nefunkcni uloziste musi byt hlucne
videt, ale nesmi shodit aplikaci. Vsechny funkce jsou proto obalene a v nejhorsim
vrati stav ``unknown``.

CO SE DO ODPOVEDI NEDOSTANE
---------------------------
Cesta k adresari ani text vyjimky nejdou do zadne HTTP odpovedi (``/api/health``
je verejny) — jen do logu. V odpovedich je nanejvys trida vyjimky a faze testu.
"""
from __future__ import annotations

import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

# Stavy (schvalne stejne retezce jako ``state`` v dohledovem centru).
STATE_OK = "ok"
STATE_ERROR = "error"
STATE_UNKNOWN = "unknown"

# Jak stary smi byt vysledek, nez ho cteni pres HTTP obnovi. Test je jeden maly
# soubor (jednotky ms), ale ``/api/health`` polluje deploy skript i monitoring,
# takze se nemuze delat pri kazdem requestu.
_DEFAULT_MAX_AGE_SECONDS = 300

# Obsah zkusebniho souboru se ZPETNE OVERUJE. Read-only bind-mount nebo plny disk
# se totiz umi projevit i tak, ze se zapis "povede", ale data nedosednou.
_PROBE_PAYLOAD = b"glucobite-storage-probe\n"

# Prefix zacina teckou, aby zkusebni soubor nikdy nekolidoval s obsahem
# upload_dir (per-user adresare jsou ciselne) a aby ho pripadny uklid ignoroval.
_PROBE_PREFIX = ".storage-probe-"

_STATE: dict[str, Any] = {
    "state": STATE_UNKNOWN,
    "writable": None,
    "checked_at": None,   # ISO 8601 UTC
    "stage": None,        # mkdir|write|read|verify|delete
    "error_type": None,   # jen trida vyjimky, nikdy text
}
_LAST_CHECK_MONOTONIC: Optional[float] = None


def _snapshot() -> dict[str, Any]:
    return dict(_STATE)


def last_result() -> dict[str, Any]:
    """Posledni znamy stav BEZ jakehokoli I/O (bezpecne volat odkudkoli)."""
    return _snapshot()


def probe_upload_dir_sync() -> dict[str, Any]:
    """Skutecny zapisovy test do ``settings.upload_dir``. Nikdy nevyhazuje.

    Postup: ``mkdir -p`` -> zapis + fsync -> zpetne precteni -> porovnani obsahu
    -> smazani. Kterykoli krok muze selhat (prava, read-only mount, plny disk) a
    ``stage`` pak rekne KTERY, aniz by odpoved obsahovala cestu nebo text chyby.
    """
    directory = Path(settings.upload_dir)
    probe_path: Optional[Path] = None
    stage = "mkdir"
    try:
        directory.mkdir(parents=True, exist_ok=True)

        stage = "write"
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=directory, prefix=_PROBE_PREFIX, suffix=".tmp",
            delete=False,
        ) as handle:
            probe_path = Path(handle.name)
            handle.write(_PROBE_PAYLOAD)
            handle.flush()
            os.fsync(handle.fileno())

        stage = "read"
        readback = probe_path.read_bytes()

        stage = "verify"
        if readback != _PROBE_PAYLOAD:
            raise OSError("storage probe readback mismatch")

        stage = "delete"
        probe_path.unlink()
        probe_path = None
    except Exception as exc:  # noqa: BLE001 — stav uloziste nesmi nic shodit
        # Ukliditelny zbytek po nedokoncenem testu (napr. selhalo az cteni).
        if probe_path is not None:
            try:
                probe_path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass
        return {
            "state": STATE_ERROR,
            "writable": False,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "stage": stage,
            "error_type": type(exc).__name__,
            # Jen pro LOG, do HTTP odpovedi se nepredava (viz `public_status`).
            "_path": str(directory),
            "_error": str(exc),
        }
    return {
        "state": STATE_OK,
        "writable": True,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "stage": None,
        "error_type": None,
        "_path": str(directory),
        "_error": None,
    }


def _store(result: dict[str, Any]) -> dict[str, Any]:
    global _LAST_CHECK_MONOTONIC
    _STATE.update({
        "state": result["state"],
        "writable": result["writable"],
        "checked_at": result["checked_at"],
        "stage": result["stage"],
        "error_type": result["error_type"],
    })
    _LAST_CHECK_MONOTONIC = time.monotonic()
    return _snapshot()


def _log(result: dict[str, Any], *, at_startup: bool) -> None:
    path = result.get("_path")
    if result["state"] == STATE_OK:
        logger.info(
            "storage.upload_dir.ok",
            path=path,
            at_startup=at_startup,
        )
        return
    # ERROR schvalne: structlog processor `telemetry_processor` z nej udela
    # zaznam v `app_error_log`, takze to vidi i dohledove centrum (karta chyb),
    # ne jen kdo cte docker logy.
    logger.error(
        "storage.upload_dir.not_writable",
        path=path,
        stage=result["stage"],
        error_type=result["error_type"],
        error=result.get("_error"),
        at_startup=at_startup,
        impact=(
            "nahravani lekarskych dokumentu a cache reportu NEFUNGUJI "
            "(uploady tise selhavaji, report se pocita znovu pri kazdem otevreni)"
        ),
        remediation=(
            "na hostiteli: chown -R 100:101 <host cesta k /app/data> "
            "&& chmod -R u+rwX <host cesta k /app/data> "
            "(bind-mount prebije chown z Dockerfile)"
        ),
    )


async def check_upload_dir(
    *,
    force: bool = False,
    max_age_seconds: int = _DEFAULT_MAX_AGE_SECONDS,
    at_startup: bool = False,
) -> dict[str, Any]:
    """Vrat aktualni stav uloziste; kdyz je vysledek stary, zmer ho znovu.

    Blokujici I/O jde do vlakna, aby test nikdy nezdrzel event loop (a tedy ani
    alarmovou/CGM cestu). Nikdy nevyhazuje — pri neceakane chybe vrati
    ``state="unknown"``.
    """
    import asyncio

    if not force and _LAST_CHECK_MONOTONIC is not None:
        if (time.monotonic() - _LAST_CHECK_MONOTONIC) < max_age_seconds:
            return _snapshot()
    try:
        result = await asyncio.to_thread(probe_upload_dir_sync)
    except Exception as exc:  # noqa: BLE001 — ani selhani samotneho testu nic neshodi
        logger.error(
            "storage.upload_dir.probe_failed",
            error_type=type(exc).__name__,
            error=str(exc),
        )
        return _snapshot()
    snapshot = _store(result)
    _log(result, at_startup=at_startup)
    return snapshot


def public_status() -> dict[str, Any]:
    """Minimalni projekce pro NEAUTENTIZOVANY ``/api/health`` — jen status."""
    return {"status": _STATE["state"]}


def ops_status() -> dict[str, Any]:
    """Projekce pro chranene rozhrani (``/api/health/ops``, dohledove centrum).

    Bez cesty a bez textu vyjimky — jen stav, cas mereni, faze a trida chyby.
    """
    return {
        "state": _STATE["state"],
        "writable": _STATE["writable"],
        "checked_at": _STATE["checked_at"],
        "stage": _STATE["stage"],
        "error_type": _STATE["error_type"],
    }


def reset_for_tests() -> None:
    """Jen pro testy — zahodi cache vysledku."""
    global _LAST_CHECK_MONOTONIC
    _LAST_CHECK_MONOTONIC = None
    _STATE.update({
        "state": STATE_UNKNOWN,
        "writable": None,
        "checked_at": None,
        "stage": None,
        "error_type": None,
    })
