"""F9-S: dokumenty k darování (informace, zásady, souhlas…) pro appku.

⭐ Texty leží v ``backend/contracts/donation/texts/<jazyk>.json`` (cs / en / sk);
``status="approved"`` od 1. 12. 2026 (majitel 25. a 26. 11. 2026: právní texty
souhlasu jsou dořešené; texty samotné beze změny, verze ``0.3.0-2026-11-13``).
``draft`` zůstává povolený stav. Appka od RUN10 (13. 11. 2026) žádný pruh
„NÁVRH“ neukazuje a texty jsou bez označení.
⭐ Funguje i při vypnutém darování (dokumenty jsou vidět).
Chybí jazyk ⇒ cs. Vadný soubor ⇒ ``status="unavailable"`` + ``reason_code``
(DK11), ⛔ nikdy výjimka ven. ⛔ Žádný HTTP klient (H-4).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from utils.logging import get_logger

logger = get_logger(__name__)

JAZYKY: tuple[str, ...] = ("cs", "en", "sk")
VYCHOZI_JAZYK = "cs"
STAVY = ("draft", "approved")
R_DOCUMENTS_UNAVAILABLE = "documents_unavailable"

SLOZKA_TEXTU = Path(__file__).resolve().parents[2] / "contracts" / "donation" / "texts"


def normalizuj_jazyk(lang: Optional[str]) -> str:
    kod = (lang or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return kod if kod in JAZYKY else VYCHOZI_JAZYK


def _nacti(cesta: Path) -> Optional[dict]:
    """Načte a ověří tvar; vadný ⇒ ``None`` (⛔ výjimka)."""
    try:
        data = json.loads(cesta.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("status") not in STAVY:
            return None
        verze = data.get("version")
        dok = data.get("documents")
        if not isinstance(verze, str) or not verze or not isinstance(dok, list) or not dok:
            return None
        out = []
        for d in dok:
            if not isinstance(d, dict):
                return None
            i, t, b = d.get("id"), d.get("title"), d.get("body_markdown")
            if not all(isinstance(x, str) and x.strip() for x in (i, t, b)):
                return None
            out.append({"id": i, "title": t, "body_markdown": b})
        if len({d["id"] for d in out}) != len(out):
            return None
        return {"status": data["status"], "version": verze, "documents": out}
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.documents_unreadable", error=type(exc).__name__)
        return None


#: ⭐ F0 F (majitel 3. 11. 2026): správce a kontakt v návrzích textů se dosazují
#: z konfigurace serveru (``DONATION_CONTROLLER_NAME`` / ``_EMAIL``) — ⛔ jméno
#: natvrdo v textech (veřejné repo). Nenastaveno ⇒ text řekne „nenastaveno" (DK11).
ZASTUPNE_SPRAVCE = "{spravce}"
ZASTUPNE_EMAIL = "{spravce_email}"
NENASTAVENO: dict[str, tuple[str, str]] = {
    "cs": ("správce tohoto serveru (jméno nenastaveno)", "(kontakt nenastaven)"),
    "en": ("the operator of this server (name not set)", "(contact not set)"),
    "sk": ("prevádzkovateľ tohto servera (meno nenastavené)", "(kontakt nenastavený)"),
}


def spravce_z_konfigurace(jazyk: str) -> tuple[str, str]:
    """(jméno, e-mail) správce darovaných dat; prázdné ⇒ věta „nenastaveno"."""
    from config import settings

    jmeno = (settings.donation_controller_name or "").strip()
    email = (settings.donation_controller_email or "").strip()
    vychozi = NENASTAVENO.get(jazyk, NENASTAVENO[VYCHOZI_JAZYK])
    return (jmeno or vychozi[0], email or vychozi[1])


def _dosad(data: dict, jazyk: str) -> dict:
    jmeno, email = spravce_z_konfigurace(jazyk)
    docs = [
        {**d, "body_markdown": d["body_markdown"]
         .replace(ZASTUPNE_EMAIL, email).replace(ZASTUPNE_SPRAVCE, jmeno)}
        for d in data["documents"]
    ]
    return {**data, "documents": docs}


def dokumenty(lang: Optional[str], slozka: Optional[Path] = None) -> dict:
    """→ tvar ``DonationDocumentsOut``. Chybí / vadný jazyk ⇒ cs."""
    slozka = slozka or SLOZKA_TEXTU
    jazyk = normalizuj_jazyk(lang)
    for kandidat in dict.fromkeys((jazyk, VYCHOZI_JAZYK)):
        cesta = slozka / f"{kandidat}.json"
        if not cesta.exists():
            continue
        data = _nacti(cesta)
        if data is not None:
            return {**_dosad(data, kandidat), "lang": kandidat, "reason_code": None}
    return {"status": "unavailable", "version": None, "lang": jazyk, "documents": [],
            "reason_code": R_DOCUMENTS_UNAVAILABLE}
