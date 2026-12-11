"""⭐ R3-8 (31. 10. 2026) — jednorázový instalační kód (setup token) prvního správce.

Majitel 30. 10. 2026 doslova: *„bod 3 -> ok super udelat prosim!“*.

Proč: na PRÁZDNÉM serveru (tabulka ``users`` bez řádku, prázdné ``ADMIN_PASSWORD``)
se dřív správcem stal kdokoli, kdo se zaregistroval první — ``FIRST_ADMIN_EMAIL``
chrání jen před tím, kdo e-mail provozovatele neuhodne.

Jak:
  * při startu prázdného serveru (``seed.run_seed_if_empty``) se vygeneruje kód
    ``XXXX-XXXX-XXXX-XXXX`` (≈ 79 bitů, abeceda pozvánek domácnosti) a JEDNOU se
    vypíše do logu backendu (událost ``seed.first_admin_setup_token``);
  * první účet (= správce) vznikne jen s tímto kódem v poli ``invite_code``
    (v appce pole „Kód pozvánky“) — ``AuthService.register_first_admin``;
  * po vzniku správce kód zanikne; restart prázdného serveru vytvoří kód nový
    (starý přestane platit).

V paměti procesu je jen OTISK (``hash_token`` jako u pozvánek), ⛔ plaintext
se nikde neukládá, ⛔ nejde do HTTP odpovědí ani telemetrie.
⚠️ Paměť jednoho procesu: backend běží s ``--workers 1`` (``docker/Dockerfile``).
Kdyby běželo víc workerů, kód zná jen ten, který seedoval ⇒ ostatní registraci
prvního správce ODMÍTNOU (fail-closed, nikdy naopak).
Server, kde účty už jsou (majitel), kód nevytváří a nic z tohoto modulu nepoužije.
"""
from __future__ import annotations

import hmac
from typing import Optional

from services.household_invite_service import normalizuj_kod, otisk_kodu, vygeneruj_kod

_otisk: Optional[str] = None


def vytvor() -> str:
    """Nový kód (starý přestane platit). Vrací PLAINTEXT — jen pro jeden řádek logu."""
    global _otisk
    kod = vygeneruj_kod()
    _otisk = otisk_kodu(kod)
    return kod


def je_aktivni() -> bool:
    return _otisk is not None


def over(kod: Optional[str]) -> bool:
    """Sedí kód na aktivní instalační kód? (velikost písmen, mezery a pomlčky nevadí)"""
    otisk = _otisk
    if otisk is None or not normalizuj_kod(kod or ""):
        return False
    return hmac.compare_digest(otisk, otisk_kodu(kod or ""))


def zanikni() -> None:
    """Po vzniku prvního správce (a v testech) — kód už nikdy neplatí."""
    global _otisk
    _otisk = None
