"""F9: odchozí složka — zápis ``.tmp`` → atomické ``os.replace``, limity, mazání.

⭐ Soubory v ``<outbox>/<user_id>/<donation_id>.gbdonation``. ⛔ Nic se odsud
neposílá — člověk si balíček stáhne přes API a sdílí sám.
⭐ Složka = ``settings.donation_outbox_dir``; prázdné ⇒ SOUROZENEC ``upload_dir``
(``<rodič upload_dir>/donation_outbox``) — v testech tak automaticky leží
v dočasné složce (SECOPS08), ⛔ nikdy pod ``upload_dir``.
"""
from __future__ import annotations

import os
import shutil
from typing import Optional

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)


class MaloMista(Exception):
    pass


class NelzeZapsat(Exception):
    pass


def koren() -> str:
    if settings.donation_outbox_dir:
        return os.path.abspath(settings.donation_outbox_dir)
    upload = os.path.abspath(settings.upload_dir)
    return os.path.join(os.path.dirname(upload), "donation_outbox")


def slozka_uzivatele(user_id: int) -> str:
    return os.path.join(koren(), str(int(user_id)))


def cesta_souboru(user_id: int, file_name: str) -> str:
    if os.path.basename(file_name) != file_name or not file_name:
        raise ValueError("neplatný název souboru")
    return os.path.join(slozka_uzivatele(user_id), file_name)


def volne_misto(cesta: str) -> Optional[int]:
    try:
        os.makedirs(cesta, exist_ok=True)
        return shutil.disk_usage(cesta).free
    except OSError:
        return None


def celkova_velikost() -> int:
    celkem = 0
    for root, _dirs, names in os.walk(koren()):
        for n in names:
            try:
                celkem += os.path.getsize(os.path.join(root, n))
            except OSError:
                pass
    return celkem


def zapis_atomicky(user_id: int, file_name: str, data: bytes) -> str:
    """Zapíše ``.tmp`` a atomicky přejmenuje. Málo místa ⇒ ``MaloMista``."""
    d = slozka_uzivatele(user_id)
    try:
        os.makedirs(d, exist_ok=True)
    except OSError as exc:
        raise NelzeZapsat(type(exc).__name__) from exc
    volno = volne_misto(d)
    if volno is None:
        raise NelzeZapsat("disk_usage")
    if volno - len(data) < settings.donation_min_free_disk_bytes:
        raise MaloMista(str(volno))
    cil = cesta_souboru(user_id, file_name)
    tmp = cil + ".tmp"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, cil)
    except OSError as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise NelzeZapsat(type(exc).__name__) from exc
    return cil


def smaz(user_id: int, file_name: Optional[str]) -> bool:
    """True = soubor už neexistuje (smazán nebo nebyl)."""
    if not file_name:
        return True
    try:
        os.remove(cesta_souboru(user_id, file_name))
        return True
    except FileNotFoundError:
        return True
    except (OSError, ValueError) as exc:
        logger.error("donation.outbox_delete_failed", user_id=user_id, error=type(exc).__name__)
        return False


def precti(user_id: int, file_name: str) -> Optional[bytes]:
    try:
        with open(cesta_souboru(user_id, file_name), "rb") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def uklid_tmp(user_id: int) -> None:
    d = slozka_uzivatele(user_id)
    try:
        for n in os.listdir(d):
            if n.endswith(".tmp"):
                os.remove(os.path.join(d, n))
    except OSError:
        pass
