"""VV-I2 (28. 10. 2026) — ``.env.example`` (kořen repa) zná VŠECHNA pole ``config.Settings``.

⭐ Dnes spadne (chybělo 21 polí: ``DONATION_*``, ``SUPPORT_CONTACT_EMAIL``,
``PRIVACY_REVIEW_CONFIRMED_*``, ``REFRESH_TOKEN_MAX_LIFETIME_DAYS``…) → po
doplnění projde. Řádek smí být i zakomentovaný (``# KLIC=`` = výchozí hodnota).
⛔ Tajemství v example nikdy se skutečnou hodnotou: prázdné nebo ``CHANGE_ME…``.
⛔ Test ``.env`` nečte. Pole bere z ``Settings.model_fields`` (+ ``validation_alias``).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / ".env.example"

# Bez conftestu (statický běh) musí jít ``config`` naimportovat — stejné
# testovací hodnoty jako ``tests/conftest.py`` (⛔ žádné skutečné klíče).
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost:5432/test")
os.environ.setdefault("JWT_SECRET_KEY", "vv-i2-testovaci-klic-jen-pro-pytest-0123456789abcdef")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

from config import Settings  # noqa: E402

_RADEK = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=(.*)$")
# 13. 11. 2026 majitel: adresa schranky darovani patri do vzoru ("vzorove ENV ... STEJNE jak moje") => DROPBOX_URL uz neni tajemstvi.
_TAJEMSTVI = re.compile(r"(SECRET|PASSWORD|_KEY$|API_KEY)")


def _env_nazvy() -> dict[str, str]:
    out: dict[str, str] = {}
    for f, info in Settings.model_fields.items():
        alias = info.validation_alias
        out[(alias if isinstance(alias, str) else f).upper()] = f
    return out


def _example() -> dict[str, list[str]]:
    radky: dict[str, list[str]] = {}
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        m = _RADEK.match(line)
        if m:
            hodnota = m.group(2).split("#", 1)[0].strip()
            radky.setdefault(m.group(1), []).append(hodnota)
    return radky


def test_example_existuje_v_koreni_2026_10_28():
    assert EXAMPLE.is_file()


def test_kazde_pole_settings_ma_radek_v_example_2026_10_28():
    ex = _example()
    chybi = sorted(n for n in _env_nazvy() if n not in ex)
    assert not chybi, f".env.example nezná: {chybi}"


def test_tajemstvi_bez_skutecne_hodnoty_2026_10_28():
    ex = _example()
    spatne = []
    for nazev in _env_nazvy():
        if not _TAJEMSTVI.search(nazev):
            continue
        for h in ex.get(nazev, []):
            if h and not h.upper().startswith("CHANGE_ME"):
                spatne.append(nazev)
    assert not spatne, f"tajemství s hodnotou v .env.example: {spatne}"


def test_zruseny_entitlements_flag_neni_v_example_2026_10_28():
    assert "ENTITLEMENTS_ENFORCED" not in _example()
