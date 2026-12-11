"""Jednotné pravidlo síly hesla (K0 — severka).

Autorita je SERVER. Používá se v register (K1), reset-password i change-password
— **jedno pravidlo, tři místa** (dřív nejednotné: reset 6, change 8). Hesla se
NIKDY nelogují — do validace jde jen délka + shoda s blocklistem, ne obsah, a
chybová hláška je obecná (neobsahuje heslo).
"""
from __future__ import annotations

# Délka: bcrypt bezpečně řeší ≤72 bajtů; horní strop kvůli DoS na hashování.
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

# Blocklist triviálních hesel (malá množina, ne celý HaveIBeenPwned). Porovnává
# se case-insensitive na přesnou shodu. Rozšiřitelné.
_BLOCKLIST = frozenset({
    "password", "passw0rd", "password1", "12345678", "123456789", "1234567890",
    "qwertyui", "qwertzui", "11111111", "00000000", "iloveyou", "welcome1",
    "glucobite", "diabetes", "insulin", "letmein1", "admin123", "heslo123",
})


class PasswordPolicyError(ValueError):
    """Heslo nesplňuje pravidla. Message je OBECNÁ (nikdy neobsahuje heslo)."""


def validate_password(password: str) -> None:
    """Ověří sílu hesla. Vyhodí :class:`PasswordPolicyError` s obecnou hláškou.
    Volat PŘED ``hash_password()``. Nic neloguje."""
    if not isinstance(password, str):
        raise PasswordPolicyError("Neplatné heslo.")
    length = len(password)
    if length < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"Heslo musí mít alespoň {MIN_PASSWORD_LENGTH} znaků.")
    if length > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"Heslo může mít nejvýše {MAX_PASSWORD_LENGTH} znaků.")
    if password.lower() in _BLOCKLIST:
        raise PasswordPolicyError("Heslo je příliš běžné, zvol prosím jiné.")
