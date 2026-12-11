"""
Vytvoří / aktualizuje DEDIKOVANÝ admin účet pro dohledové centrum (dashboard).

Spouštět INTERAKTIVNĚ v containeru (heslo se NEzobrazuje a nejde do historie):
    docker exec -it glucobite python /tmp/create_dashboard_admin.py
(nebo z /app: docker exec -it glucobite python scripts/create_dashboard_admin.py)

Idempotentní: když účet s daným emailem existuje, jen zajistí is_admin=True,
is_active=True a nastaví nové heslo. Jinak vytvoří nový (unikátní username).
Reuses utils.security.hash_password (bcrypt) → login pak funguje. NIKDY nevypíše
heslo ani hash. Odděleno od osobního účtu → snadná rotace / deaktivace / audit.
"""
import sys

# Skript může běžet z /tmp; zajisti, že najde balíčky aplikace (/app).
sys.path.insert(0, "/app")

import asyncio
import getpass
import importlib
import logging
import pkgutil

# ⭐ VM 16. 11. 2026 (BACKLOG „Nálezy z auditu serveru ve VM“ bod 4): passlib 1.7.4
# čte `bcrypt.__about__.__version__`, které bcrypt ≥ 4.1 už nemá ⇒ zaloguje
# „(trapped) error reading bcrypt version“ s tracebackem
# `AttributeError: module 'bcrypt' has no attribute '__about__'`. Jde jen
# o zjištění ČÍSLA VERZE pro log — hash i ověření hesla jdou dál stejně
# (`utils.security.pwd_context`, rounds=12, beze změny). Samostatný skript nemá
# nastavené logování, takže se traceback vypsal na obrazovku a začátečník si
# myslel, že účet nevznikl. ⇒ Ztišit JEN tenhle jeden logger pod úroveň ERROR;
# skutečné chyby (ERROR a výš) projdou dál.
logging.getLogger("passlib.handlers.bcrypt").setLevel(logging.ERROR)


def _register_all_models() -> None:
    """Naimportuje všechny model moduly, aby SQLAlchemy znal všechny tabulky/
    relace (gotcha standalone skriptů se session.commit)."""
    import models
    for _, name, _ in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"models.{name}")


async def main() -> int:
    _register_all_models()
    from sqlalchemy import select
    from database import AsyncSessionLocal, wait_for_db
    from models.user import User
    from utils.security import hash_password

    email = input("Dashboard admin email: ").strip().lower()
    if not email or "@" not in email:
        print("❌ Neplatny email.")
        return 1
    pw1 = getpass.getpass("Heslo (min 12 znaku, nezobrazuje se): ")
    if len(pw1) < 12:
        print("❌ Heslo prilis kratke (min 12 znaku).")
        return 1
    if getpass.getpass("Heslo znovu: ") != pw1:
        print("❌ Hesla se neshoduji.")
        return 1

    await wait_for_db()
    async with AsyncSessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == email))
        ).scalar_one_or_none()

        if user is not None:
            user.is_admin = True
            user.is_active = True
            user.hashed_password = hash_password(pw1)
            uname = user.username
            action = "AKTUALIZOVAN (is_admin=True + nove heslo)"
        else:
            base = (email.split("@")[0] or "dashboard")[:80]
            uname = base
            i = 2
            while (
                await db.execute(select(User).where(User.username == uname))
            ).scalar_one_or_none() is not None:
                uname = f"{base}-{i}"
                i += 1
            db.add(
                User(
                    email=email,
                    username=uname,
                    hashed_password=hash_password(pw1),
                    is_active=True,
                    is_admin=True,
                )
            )
            action = "VYTVOREN (is_admin=True)"

        await db.commit()

    print(f"✅ Ucet {email} {action}.  username={uname}")
    print("   (heslo se nikde nevypsalo ani nezalogovalo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
