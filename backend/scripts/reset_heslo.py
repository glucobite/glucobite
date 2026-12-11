"""P1 (RUN9, 9. 11. 2026) — obnova zapomenutého hesla SPRÁVCEM na serveru bez e-mailu (SMTP).

Proč: na vlastním serveru často není nastavené SMTP ⇒ „Zapomenuté heslo“ v appce nepošle
nic (``password_reset.smtp_not_configured``) a uživatel se nemá jak dostat zpět.

Co dělá (⭐ konzervativně, přes EXISTUJÍCÍ logiku obnovy hesla):
  * vystaví JEDNORÁZOVÝ kód obnovy (stejný ``PasswordResetToken`` jako e-mail, v DB jen
    otisk ``hash_token``), platný krátce (výchozí 60 min, 5–120);
  * předchozí nepoužité kódy téhož účtu zneplatní (platí jen ten poslední);
  * kód + odkazy vypíše JEN do terminálu správce (⛔ do logu, ⛔ do audit logu);
  * nové heslo si nastaví uživatel sám v appce (``POST /api/v1/auth/reset-password``):
    tam platí pravidla síly hesla a po změně se odhlásí všechna jeho zařízení
    (``revoke_all_for_user``) — stejně jako po e-mailu;
  * do audit logu zapíše ``auth.password_reset_admin_code`` (kdo / kdy / platnost, ⛔ kód).

Správce heslo uživatele NIKDY nezná (backend neumí „musí si změnit heslo“, proto ne dočasné
heslo).

Spuštění (na serveru, z kořene repa): ``python3 deploy/glucobite.py reset-heslo uzivatel@example.org``
(obal pustí uvnitř kontejneru ``glucobite``: ``python scripts/reset_heslo.py uzivatel@example.org``).

Kódy: 0 = kód vystaven, 2 = špatný vstup / účet neexistuje, 3 = účet je deaktivovaný.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import pkgutil
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Spouští se jako `python scripts/reset_heslo.py` z /app ⇒ balíčky aplikace o úroveň výš.
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

AKCE_AUDITU = "auth.password_reset_admin_code"
PLATNOST_VYCHOZI_MIN = 60  # R3 majitel 10. 11. 2026
PLATNOST_MIN_MIN = 5
PLATNOST_MAX_MIN = 120


class ResetHeslaChyba(Exception):
    """Očekávaný stav (neexistující / deaktivovaný účet) s kódem pro shell."""

    def __init__(self, zprava: str, kod: int) -> None:
        super().__init__(zprava)
        self.kod = kod


@dataclass(frozen=True)
class VydanyKod:
    user_id: int
    email: str
    kod: str  # ⛔ nikam nelogovat
    plati_do: datetime
    zneplatneno_predchozich: int


def _registruj_modely() -> None:
    """Všechny modely kvůli relacím SQLAlchemy (gotcha samostatných skriptů)."""
    import models

    for _, jmeno, _ in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"models.{jmeno}")


def over_platnost(minuty: int) -> int:
    if not (PLATNOST_MIN_MIN <= minuty <= PLATNOST_MAX_MIN):
        raise ResetHeslaChyba(
            f"Platnost kodu musi byt {PLATNOST_MIN_MIN} az {PLATNOST_MAX_MIN} minut (zadano {minuty}).", 2)
    return minuty


async def vydej_kod(db, email: str, platnost_minut: int = PLATNOST_VYCHOZI_MIN,
                    ted: datetime | None = None) -> VydanyKod:
    """Vystaví jednorázový kód obnovy hesla pro účet ``email`` a zapíše audit (bez kódu)."""
    from sqlalchemy import func, select, update

    from models.password_reset_token import PasswordResetToken
    from models.user import User
    from repositories.audit_repo import AuditRepository
    from utils.security import hash_token

    platnost_minut = over_platnost(platnost_minut)
    email = (email or "").strip()
    if "@" not in email or len(email) > 255:
        raise ResetHeslaChyba("Zadej e-mail uctu (napr. uzivatel@example.org).", 2)
    ted = ted or datetime.now(timezone.utc)

    uzivatele = (await db.execute(
        select(User).where(func.lower(User.email) == email.lower())
    )).scalars().all()
    if not uzivatele:
        raise ResetHeslaChyba("Ucet s timto e-mailem na serveru neni (zkontroluj preklep).", 2)
    if len(uzivatele) > 1:
        raise ResetHeslaChyba("Tenhle e-mail ma vic uctu (lisi se jen velikosti pismen) - zadej ho presne.", 2)
    user = uzivatele[0]
    if not user.is_active:
        raise ResetHeslaChyba(
            "Ucet je deaktivovany - obnova hesla by nepomohla (prihlaseni deaktivovaneho uctu nejde). "
            "Kod NEBYL vystaven.", 3)

    zneplatneno = (await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used == False)  # noqa: E712  # SQL filtr
        .values(used=True)
    )).rowcount or 0

    kod = PasswordResetToken.generate_token()
    plati_do = ted + timedelta(minutes=platnost_minut)
    db.add(PasswordResetToken(user_id=user.id, token=hash_token(kod), expires_at=plati_do, created_at=ted))
    await AuditRepository(db).create(
        action=AKCE_AUDITU,
        user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        new_value={"zdroj": "spravce_na_serveru", "platnost_minut": platnost_minut,
                   "zneplatneno_predchozich": int(zneplatneno)},
    )
    await db.commit()
    return VydanyKod(user_id=user.id, email=user.email, kod=kod, plati_do=plati_do,
                     zneplatneno_predchozich=int(zneplatneno))


def text_pro_spravce(v: VydanyKod, public_base_url: str = "") -> str:
    """Co uvidí správce v terminálu (jediné místo, kde se kód objeví)."""
    radky = [
        "OK: jednorazovy kod pro obnovu hesla je pripraveny.",
        f"  Ucet:     {v.email}",
        f"  Plati do: {v.plati_do.strftime('%Y-%m-%d %H:%M')} UTC - a jen JEDNOU.",
    ]
    if v.zneplatneno_predchozich:
        radky.append(f"  Starsi nepouzite kody tohoto uctu ({v.zneplatneno_predchozich}) uz neplati.")
    radky.append("")
    radky.append("Posli uzivateli JEDEN z odkazu (zpravou, kterou cte na telefonu s GlucoBite).")
    radky.append("Po klepnuti se otevre aplikace a uzivatel si nastavi nove heslo sam.")
    if public_base_url:
        radky += ["",
                  "1) Odkaz pres tvuj server (otevre aplikaci, kdyz je nastaveny assetlinks.json):",
                  f"   {public_base_url.rstrip('/')}/reset-password?token={v.kod}"]
    radky += ["",
              ("2)" if public_base_url else "1)")
              + " Primy odkaz do aplikace (nektere chatovaci aplikace ho neumi otevrit klepnutim):",
              f"   glucobite://reset-password?token={v.kod}",
              "",
              "Co se stane potom: po nastaveni noveho hesla se uzivatel odhlasi na vsech zarizenich",
              "(stara prihlaseni prestanou platit) a prihlasi se novym heslem.",
              "",
              "POZOR: kdo ma tenhle odkaz, muze si nastavit heslo k tomuto uctu. Neukladej ho, neposilej",
              "ho nikomu jinemu. Kod neni v logu ani v databazi (tam je jen jeho otisk).",
              "Kdyz vyprsi, spust prikaz znovu."]
    return "\n".join(radky)


async def _main_async(email: str, platnost_minut: int) -> int:
    _registruj_modely()
    from database import AsyncSessionLocal, wait_for_db
    from routers.password_reset import PUBLIC_BASE_URL
    from services.garmin_pair_service import mask_email
    from utils.logging import get_logger

    await wait_for_db()
    async with AsyncSessionLocal() as db:
        try:
            v = await vydej_kod(db, email, platnost_minut)
        except ResetHeslaChyba as chyba:
            print(f"STOP: {chyba}")
            return chyba.kod
    # ⛔ kód do logu nikdy — jen kdo a na jak dlouho
    get_logger(__name__).info("password_reset.admin_code_issued", user_id=v.user_id,
                              email=mask_email(v.email), platnost_minut=platnost_minut)
    print(text_pro_spravce(v, PUBLIC_BASE_URL))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="reset_heslo",
        description="Jednorazovy kod pro obnovu zapomenuteho hesla (server bez e-mailu).")
    ap.add_argument("email", help="e-mail uctu, ktery zapomnel heslo")
    ap.add_argument("--platnost-minut", type=int, default=PLATNOST_VYCHOZI_MIN,
                    help=f"jak dlouho kod plati ({PLATNOST_MIN_MIN}-{PLATNOST_MAX_MIN}, vychozi {PLATNOST_VYCHOZI_MIN})")
    a = ap.parse_args(argv)
    try:
        over_platnost(a.platnost_minut)
    except ResetHeslaChyba as chyba:
        print(f"STOP: {chyba}")
        return chyba.kod
    return asyncio.run(_main_async(a.email, a.platnost_minut))


if __name__ == "__main__":
    sys.exit(main())
