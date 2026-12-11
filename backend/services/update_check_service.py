"""📣 P3 — kontrola nové verze serveru na veřejném GitHubu (RUN9b, 10. 11. 2026).

🗣️ Majitel 10. 11. 2026 doslova: *„pokud to bude nakukovat na github to mi
dava smysl -> github je verejne repo -> to klidne at kouka to je super napad!
to chceme !!!! rovnou zapracovat prosim !!"* a *„slo by nejakou notifikaci
v aplikaci? … tohle by chtelo kldine v dohledu ale i jako nejaky prouzek
v apce"*.

CO DĚLÁ
  * Nejvýš 1× za :data:`INTERVAL` (24 h) jeden ``GET`` na
    ``https://api.github.com/repos/<UPDATE_CHECK_REPO>/releases/latest``.
  * Výsledek drží v paměti procesu; čtou ho dohled (``/system``) a přihlášený
    endpoint ``GET /api/v1/app/server-update`` (appka → proužek).
  * Kontrola se spouští **líně** (při čtení stavu), na pozadí — čtení nikdy
    nečeká na GitHub.

⛔ CO NEDĚLÁ (soukromí)
  * žádná data o instalaci: bez hlaviček s verzí, jménem stroje, adresou
    serveru, počtem uživatelů; ``User-Agent`` je obecný (:data:`USER_AGENT`);
  * žádné tokeny / přihlášení na GitHub;
  * vlastní host ⛔ — adresa API je pevná, z konfigurace jde jen
    ``vlastnik/repo`` (ověřeno regexem :data:`_REPO_RE`).

🤫 TICHÉ SELHÁNÍ
  Veřejné repo do Dne D neexistuje ⇒ 404. 404, limit API, síť, timeout,
  nečitelná odpověď ⇒ stav ``unavailable`` („nelze ověřit"), ⛔ poplach,
  ⛔ ERROR v logu (jen ``info`` se jménem typu chyby).

🔒 PROČ NE VE VEŘEJNÉM ``/version-info``
  ``version-info`` je bez přihlášení a záměrně neprozrazuje verzi serveru
  (``build_info.py``). „Na serveru je k dispozici novější verze" = „tenhle
  server je zastaralý" ⇒ info pro útočníka. Proto jen za přihlášením.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from build_info import BACKEND_VERSION, RELEASE_TAG
from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

#: Nejvýš jedna kontrola (i neúspěšná) za tuto dobu.
INTERVAL = 24 * 3600
#: Krátký timeout — GitHub nesmí nic zdržet.
TIMEOUT_S = 5.0
#: Obecný User-Agent (GitHub ho vyžaduje) — ⛔ verze, ⛔ jméno stroje.
USER_AGENT = "GlucoBite-update-check"
API_BASE = "https://api.github.com"
RELEASE_URL_PREFIX = "https://github.com/"

_REPO_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_TAG_RE = re.compile(r"^v?(\d{1,4})\.(\d{1,4})\.(\d{1,6})$")
#: 🚆 VS-1 (20. 11. 2026): tag vydání sestavy (příručka 70) — vlastní jmenný
#: prostor, porovnává se jen sestava se sestavou.
_SESTAVA_RE = re.compile(r"^sestava-(\d{1,4})\.(\d{1,4})\.(\d{1,6})$")

# Stav v paměti procesu (po restartu prázdný ⇒ nová kontrola).
_state: dict[str, Any] = {
    "status": "unknown",  # unknown | ok | unavailable | disabled | invalid_repo
    "latest_release": None,
    "release_url": None,
    "checked_at": None,
}
_last_attempt: float | None = None
_task: asyncio.Task | None = None


def _repo() -> str | None:
    repo = (settings.update_check_repo or "").strip()
    return repo if _REPO_RE.match(repo) and ".." not in repo else None


def _rozloz(tag: str | None) -> tuple[str, tuple[int, int, int]] | None:
    """Tag ⇒ ``(schéma, trojice)``; schéma ``sestava`` | ``vlak`` | ``semver``.

    ``sestava-1.0.0`` ⇒ ``("sestava", (1, 0, 0))``; ``v2027.01.1`` ⇒ vlak
    (první číslo vypadá jako rok); ``v1.55.0`` / ``1.55.0`` ⇒ semver backendu.
    Jiný tvar ⇒ ``None``.
    """
    if not isinstance(tag, str):
        return None
    t = tag.strip()
    m = _SESTAVA_RE.match(t)
    if m:
        return "sestava", (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _TAG_RE.match(t)
    if not m:
        return None
    v = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return ("vlak" if _je_vlak(v) else "semver"), v


def parse_tag(tag: str | None) -> tuple[int, int, int] | None:
    """``v2027.01.1`` / ``1.55.0`` / ``sestava-1.0.0`` ⇒ trojice čísel; jiný tvar ⇒ ``None``.

    ⚠️ Jen čísla — schéma (sestava × vlak × semver) rozlišuje :func:`newer_available`.
    """
    r = _rozloz(tag)
    return r[1] if r else None


def _je_vlak(v: tuple[int, int, int]) -> bool:
    """Tag „vlaku" (rok.měsíc.n) ⇔ první číslo vypadá jako rok."""
    return v[0] >= 2000


def own_release() -> str:
    """S čím se porovnává: tag vydání, jinak semver backendu."""
    return RELEASE_TAG.strip() or BACKEND_VERSION


def newer_available(latest: str | None, own: str | None = None) -> bool | None:
    """``True`` / ``False``; ``None`` = nelze porovnat (různé schéma, nečitelné).

    Porovnává se jen stejné schéma: sestava × sestava, vlak × vlak,
    semver × semver. ⛔ Sestava × ``BACKEND_VERSION`` (prázdný ``RELEASE_TAG``)
    ⇒ ``None`` — nikdy falešné „vyšla nová verze".
    """
    lr = _rozloz(latest)
    orr = _rozloz(own if own is not None else own_release())
    if lr is None or orr is None or lr[0] != orr[0]:
        return None
    return lr[1] > orr[1]


async def _fetch_latest(repo: str) -> tuple[str, str | None] | None:
    """Jeden GET; ``(tag, url)`` nebo ``None`` (= nelze ověřit). ⛔ Nevyhazuje."""
    import httpx

    url = f"{API_BASE}/repos/{repo}/releases/latest"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False) as client:
            resp = await client.get(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/vnd.github+json",
                },
            )
        if resp.status_code != 200:
            logger.info("update_check.unavailable", http_status=resp.status_code)
            return None
        data = resp.json()
        if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
            logger.info("update_check.unavailable", reason="not_a_release")
            return None
        tag = data.get("tag_name")
        if parse_tag(tag) is None:
            logger.info("update_check.unavailable", reason="tag_format")
            return None
        html = data.get("html_url")
        if not (isinstance(html, str) and html.startswith(RELEASE_URL_PREFIX + repo + "/")):
            html = None
        return str(tag).strip(), html
    except Exception as exc:  # noqa: BLE001 — síť / JSON / cokoli ⇒ ticho
        logger.info("update_check.unavailable", error=type(exc).__name__)
        return None


async def refresh_now() -> None:
    """Provede kontrolu hned (volá :func:`maybe_refresh`; testy přímo)."""
    global _last_attempt
    _last_attempt = time.monotonic()
    repo = _repo()
    if repo is None:
        _state.update(status="invalid_repo", latest_release=None, release_url=None)
        return
    vysledek = await _fetch_latest(repo)
    _state["checked_at"] = int(time.time())
    if vysledek is None:
        _state.update(status="unavailable")
        return
    tag, html = vysledek
    _state.update(status="ok", latest_release=tag, release_url=html)


def maybe_refresh(*, i_v_testech: bool = False) -> None:
    """Spustí kontrolu na pozadí, když je zapnutá a od minulé uplynulo 24 h.

    ⛔ V testovacím prostředí (``ENVIRONMENT=test``) se samo nespouští — žádný
    test (např. ``/system`` dohledu) nesmí nechtěně sáhnout na síť. Testy
    kontroly volají ``i_v_testech=True`` s podvrženým transportem.
    """
    global _task
    if not settings.update_check_enabled:
        return
    if (settings.environment or "").lower() == "test" and not i_v_testech:
        return
    if _task is not None and not _task.done():
        return
    if _last_attempt is not None and time.monotonic() - _last_attempt < INTERVAL:
        return
    try:
        _task = asyncio.get_running_loop().create_task(refresh_now())
    except RuntimeError:  # mimo event loop (skript) ⇒ nic
        return


def get_state(*, trigger: bool = True) -> dict[str, Any]:
    """Stav pro dohled a appku (⛔ adresy, ⛔ data instalace)."""
    if not settings.update_check_enabled:
        return {
            "enabled": False,
            "status": "disabled",
            "latest_release": None,
            "release_url": None,
            "newer_available": None,
            "checked_at": None,
        }
    if trigger:
        maybe_refresh()
    latest = _state.get("latest_release") if _state.get("status") == "ok" else None
    return {
        "enabled": True,
        "status": _state.get("status", "unknown"),
        "latest_release": latest,
        "release_url": _state.get("release_url") if latest else None,
        "newer_available": newer_available(latest) if latest else None,
        "checked_at": _state.get("checked_at"),
    }


def _reset_for_tests() -> None:
    global _last_attempt, _task
    _last_attempt = None
    _task = None
    _state.update(status="unknown", latest_release=None, release_url=None, checked_at=None)
