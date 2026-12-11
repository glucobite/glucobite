"""Zásady ochrany osobních údajů — texty ze SERVERU, ne z appky.

⭐ Majitel 17. 11. 2026: *„zásady ochrany dat dej na server a ne do appky“*.
Text dřív žil v mobilu (``app_cs.arb`` klíč ``privacyPolicyText``) a byl
zastaralý; teď ho appka stahuje z ``GET /api/v1/app/privacy`` (router
``routers/app_privacy.py``).

⭐ Texty leží v ``backend/contracts/privacy/texts/<jazyk>.json`` (cs / en / sk).
Chybí / vadný jazyk ⇒ cs. Vadný i cs ⇒ ``None`` (router vrátí 503 + důvod,
DK11), ⛔ nikdy výjimka ven.

⭐ Správce = PROVOZOVATEL serveru (každý si GlucoBite může nainstalovat sám).
Jméno a kontakt jdou z EXISTUJÍCÍ konfigurace ``DONATION_CONTROLLER_NAME`` /
``DONATION_CONTROLLER_EMAIL`` (stejný správce jako u darování dat,
``services/donation/dokumenty.py``) — ⛔ žádný nový klíč v ``.env``,
⛔ e-mail natvrdo v textech (veřejné repo). Nenastaveno ⇒ ``None``.

⛔ Žádný dotaz do DB, žádný HTTP klient — endpoint je veřejný (musí jít
přečíst před přihlášením).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from utils.logging import get_logger

logger = get_logger(__name__)

JAZYKY: tuple[str, ...] = ("cs", "en", "sk")
VYCHOZI_JAZYK = "cs"
R_PRIVACY_UNAVAILABLE = "privacy_unavailable"

SLOZKA_TEXTU = Path(__file__).resolve().parents[1] / "contracts" / "privacy" / "texts"


def normalizuj_jazyk(lang: Optional[str]) -> str:
    """``cs-CZ`` / ``SK`` / ``en_US`` ⇒ základní kód; neznámý ⇒ cs."""
    kod = (lang or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return kod if kod in JAZYKY else VYCHOZI_JAZYK


def _neprazdny_text(x: object) -> bool:
    return isinstance(x, str) and bool(x.strip())


def _nacti(cesta: Path) -> Optional[dict]:
    """Načte a ověří tvar; vadný ⇒ ``None`` (⛔ výjimka)."""
    try:
        data = json.loads(cesta.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        verze, datum, nazev = data.get("version"), data.get("updated"), data.get("title")
        oddily = data.get("sections")
        if not all(_neprazdny_text(x) for x in (verze, datum, nazev)):
            return None
        if not isinstance(oddily, list) or not oddily:
            return None
        out = []
        for o in oddily:
            if not isinstance(o, dict):
                return None
            h, b = o.get("heading"), o.get("body")
            if not (_neprazdny_text(h) and _neprazdny_text(b)):
                return None
            out.append({"heading": h, "body": b})
        return {"version": verze, "updated": datum, "title": nazev, "sections": out}
    except Exception as exc:  # noqa: BLE001
        logger.error("privacy.texts_unreadable", error=type(exc).__name__)
        return None


def spravce_z_konfigurace() -> tuple[Optional[str], Optional[str]]:
    """(jméno, e-mail) provozovatele serveru; prázdné / jen mezery ⇒ ``None``."""
    from config import settings

    jmeno = (settings.donation_controller_name or "").strip()
    email = (settings.donation_controller_email or "").strip()
    return (jmeno or None, email or None)


def zasady(lang: Optional[str], slozka: Optional[Path] = None) -> Optional[dict]:
    """→ tvar ``PrivacyPolicyOut`` (``routers/app_privacy.py``), nebo ``None``,
    když nejde načíst ani česká verze."""
    slozka = slozka or SLOZKA_TEXTU
    jazyk = normalizuj_jazyk(lang)
    jmeno, email = spravce_z_konfigurace()
    for kandidat in dict.fromkeys((jazyk, VYCHOZI_JAZYK)):
        cesta = slozka / f"{kandidat}.json"
        if not cesta.exists():
            continue
        data = _nacti(cesta)
        if data is not None:
            return {
                "version": data["version"],
                "lang": kandidat,
                "updated": data["updated"],
                "title": data["title"],
                "sections": data["sections"],
                "controller_name": jmeno,
                "controller_email": email,
            }
    return None
