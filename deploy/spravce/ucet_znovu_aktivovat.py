"""Znovu zpristupneni DEAKTIVOVANEHO uctu podle stitku dohledu (P-xxxxxx).

Ucel (web 14. kolo 3.2, majitel 25. 11. 2026 "udelej vsecko"): appka pri deaktivaci slibuje "ucet lze znovu
zpristupnit", ale zadny nastroj na to nebyl (jen rucni SQL). Tenhle skript vrati is_active=True - NIC JINEHO
(data, hesla, souhlasy, darovani beze zmeny) + zaznam do auditu account.reactivated (jen ostry beh).
Clovek se pak prihlasi svym puvodnim heslem.

Pojistky:
  * bez --ostre jen vypise stav, nic nemeni;
  * --ostre musi mit --potvrzuji se STEJNYM stitkem (preklep => STOP);
  * ucet uz aktivni => nic nedela (kod 0);
  * ve vystupu nikdy e-mail, jmeno ani hodnoty - jen ID a stav.

Spusteni na serveru ve slozce GlucoBite (soubor je cisty ASCII, posila se na stdin):
  docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite python3 - P-xxxxxx < deploy/spravce/ucet_znovu_aktivovat.py
  docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite python3 - P-xxxxxx --ostre --potvrzuji P-xxxxxx < deploy/spravce/ucet_znovu_aktivovat.py
Stitek najdes: deploy/spravce/pacient_pocty_jen_cteni.py --seznam (jen cte).

Navratovy kod: 0 OK / 2 nenalezeno / 3 vic shod / 5 potvrzeni nesedi / 1 chyba.
"""
import asyncio
import os
import sys

for p in ("/app", os.getcwd()):
    if p not in sys.path:
        sys.path.insert(0, p)


def _arg(argv, jmeno):
    if jmeno in argv:
        i = argv.index(jmeno)
        return argv[i + 1] if i + 1 < len(argv) else ""
    return None


async def main(argv):
    from sqlalchemy import select

    from config import settings
    from database import AsyncSessionLocal
    from models.user import User
    from services.audit_service import AuditService
    from services.patient_ops_service import pseudonym

    hledany = next((a for a in argv if a.startswith("P-")), "")
    ostre = "--ostre" in argv
    potvrzeni = _arg(argv, "--potvrzuji")
    if not hledany:
        print("CHYBA: zadej stitek P-xxxxxx")
        return 1
    if ostre and potvrzeni != hledany:
        print(f"STOP: --ostre chce --potvrzuji {hledany} (stejny stitek). Nic jsem nezmenil.")
        return 5

    salt = getattr(settings, "patient_ops_pseudonym_salt", "") or ""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(User.id))).scalars().all()
        shoda = [u for u in rows if pseudonym(u, salt) == hledany]
        if not shoda:
            print(f"{hledany}: NENALEZENO (uctu celkem {len(rows)}). Nic jsem nezmenil.")
            return 2
        if len(shoda) > 1:
            print(f"{hledany}: VIC SHOD ({len(shoda)}) -> STOP. Nic jsem nezmenil.")
            return 3
        uid = shoda[0]
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        print(f"stitek: {hledany}   interni ID: {uid}   aktivni: {'ano' if user.is_active else 'ne'}")
        if user.is_active:
            print("Ucet je aktivni - neni co delat.")
            return 0
        if not ostre:
            print("SUCHY BEH - nic jsem nezmenil. Ostre: pridej --ostre --potvrzuji " + hledany)
            return 0
        user.is_active = True
        # V-3 (auditor KONTROLA-VYDANI-1.49.0): audit jako deaktivace (data_subject_service.deactivate),
        # jen pri ostrem behu; ve stejne transakci jako zmena.
        await AuditService(db).log(
            action="account.reactivated",
            user_id=uid,
            entity_type="user",
            entity_id=uid,
            old_value={"is_active": False},
            new_value={"is_active": True},
            user_agent="admin-skript ucet_znovu_aktivovat",
        )
        await db.commit()

    async with AsyncSessionLocal() as db:
        aktivni = (await db.execute(select(User.is_active).where(User.id == uid))).scalar_one_or_none()
        print("KONTROLA: ucet " + ("je znovu AKTIVNI - clovek se prihlasi svym heslem" if aktivni else "PORAD NEAKTIVNI -> CHYBA"))
        return 0 if aktivni else 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main(sys.argv[1:])))
    except Exception as e:  # noqa: BLE001
        print(f"CHYBA: {type(e).__name__}")
        sys.exit(1)
