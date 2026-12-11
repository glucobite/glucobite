"""F9: deterministický ZIP + šifrování age (spec §5.5). ČISTÉ funkce.

⭐ ``sestav_balicek`` použije i importér (agent B) v integračním testu.
⭐ ``pyrage`` se importuje LÍNĚ ⇒ chybí-li, ``SifrovaniNedostupne``
(``reason_code='encryption_unavailable'``) a start aplikace ⛔ nespadne.
"""
from __future__ import annotations

import io
import zipfile

ZIP_CAS = (1980, 1, 1, 0, 0, 0)


class SifrovaniNedostupne(Exception):
    pass


class PrijemciNeplatni(Exception):
    pass


def zip_deterministicky(soubory: dict[str, bytes]) -> bytes:
    """Abecední pořadí, pevný čas, jen ploché názvy, DEFLATE ⇒ stejné bajty."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for nazev in sorted(soubory):
            if "/" in nazev or "\\" in nazev or ".." in nazev or not nazev:
                raise ValueError(f"neplochý název souboru: {nazev!r}")
            info = zipfile.ZipInfo(nazev, date_time=ZIP_CAS)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 0
            zf.writestr(info, soubory[nazev])
    return buf.getvalue()


def zasifruj(data: bytes, recipients: list[str]) -> bytes:
    """Binární age pro VŠECHNY příjemce (``age1…``)."""
    if not recipients:
        raise PrijemciNeplatni("zadny_prijemce")
    try:
        import pyrage
        from pyrage import x25519
    except Exception as exc:  # noqa: BLE001
        raise SifrovaniNedostupne(type(exc).__name__) from exc
    try:
        rec = [x25519.Recipient.from_str(r) for r in recipients]
    except Exception as exc:  # noqa: BLE001
        raise PrijemciNeplatni(type(exc).__name__) from exc
    return pyrage.encrypt(data, rec)


def sestav_balicek(soubory: dict[str, bytes], recipients: list[str]) -> bytes:
    """``{název: bajty}`` → zašifrovaný ``.gbdonation`` / ``.gbrevoke``."""
    return zasifruj(zip_deterministicky(soubory), recipients)


def rozbalena_velikost(soubory: dict[str, bytes]) -> int:
    return sum(len(b) for b in soubory.values())
