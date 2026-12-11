"""Ucet podle stitku dohledu (P-xxxxxx) -> JEN POCTY a DATA. Nic nemeni.

K cemu: spravce serveru vidi v dohledu jen stitky P-xxxxxx (pseudonymy). Tenhle skript k stitku vypise
interni ID, jestli je ucet aktivni, souhlas s darovanim a pocty zaznamu / balicku - napr. pred smazanim
nebo pred znovuzpristupnenim uctu (deploy/spravce/ucet_znovu_aktivovat.py).

Pravidla:
  * jen SELECT + vypis slozky (pocet souboru); zadny zapis, zadny commit;
  * ve vystupu NIKDY e-mail, jmeno, hodnoty glykemie / terapie, obsah balicku;
  * vystup = interni ID, ano/ne, pocty, data (den + cas UTC).

Spusteni na serveru ve slozce GlucoBite (soubor je cisty ASCII, posila se na stdin):
  docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite python3 - --seznam < deploy/spravce/pacient_pocty_jen_cteni.py
  docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite python3 - P-xxxxxx < deploy/spravce/pacient_pocty_jen_cteni.py

  --seznam   vypise jen stitky + ID + aktivni

Navratovy kod: 0 nalezeno / 2 nenalezeno / 3 vic shod / 1 chyba.
"""
import asyncio
import os
import sys
from collections import Counter

for p in ("/app", os.getcwd()):
    if p not in sys.path:
        sys.path.insert(0, p)


def _d(x):
    return x.strftime("%Y-%m-%d %H:%M UTC") if x is not None else "-"


async def main(argv):
    from sqlalchemy import func, select

    from config import settings
    from database import AsyncSessionLocal
    from models.device_monitor_heartbeat import DeviceMonitorHeartbeat
    from models.device_token import DeviceToken
    from models.donation import DonationIdentity, DonationPackage, DonationSettings
    from models.glucose_reading import GlucoseReading
    from models.user import User
    from models.user_consent import UserConsent
    from services.patient_ops_service import pseudonym

    salt = getattr(settings, "patient_ops_pseudonym_salt", "") or ""
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(User.id, User.is_active))).all()
        if "--seznam" in argv:
            for uid, akt in sorted(rows):
                print(f"{pseudonym(uid, salt)}  id={uid}  aktivni={'ano' if akt else 'ne'}")
            print(f"uctu celkem: {len(rows)}")
            return 0

        hledany = next((a for a in argv if a.startswith("P-")), "")
        if not hledany:
            print("CHYBA: zadej stitek P-xxxxxx (nebo --seznam)")
            return 1
        shoda = [(u, a) for u, a in rows if pseudonym(u, salt) == hledany]
        if not shoda:
            print(f"{hledany}: NENALEZENO (uctu celkem {len(rows)})")
            return 2
        if len(shoda) > 1:
            print(f"{hledany}: VIC SHOD ({len(shoda)}) -> ZASTAV")
            return 3
        uid, aktivni = shoda[0]

        created = (await db.execute(
            select(User.created_at).where(User.id == uid))).scalar_one()
        print(f"stitek: {hledany}")
        print(f"interni ID: {uid}")
        print(f"aktivni: {'ano' if aktivni else 'ne'}   zalozen: {_d(created)}")

        # --- posledni aktivita (jen casy) ---
        g = (await db.execute(select(func.max(GlucoseReading.timestamp))
                              .where(GlucoseReading.user_id == uid))).scalar()
        hb = (await db.execute(
            select(DeviceMonitorHeartbeat.received_at, DeviceMonitorHeartbeat.app_version)
            .where(DeviceMonitorHeartbeat.user_id == uid)
            .order_by(DeviceMonitorHeartbeat.received_at.desc()).limit(1))).first()
        tk = (await db.execute(select(func.max(DeviceToken.last_seen_at))
                               .where(DeviceToken.user_id == uid))).scalar()
        print(f"posledni zaznam glykemie (jen cas): {_d(g)}")
        print(f"posledni heartbeat: {_d(hb[0]) if hb else '-'}   verze appky: {hb[1] if hb else '-'}")
        print(f"posledni pouziti tokenu: {_d(tk)}")

        # --- souhlasy darovani ---
        sc = (await db.execute(
            select(UserConsent.purpose, UserConsent.status, UserConsent.granted_at,
                   UserConsent.revoked_at)
            .where(UserConsent.user_id == uid,
                   UserConsent.purpose.in_(("data_donation", "data_donation_cycle"))))).all()
        if not sc:
            print("souhlas darovani: zadny zaznam")
        for purpose, status, ga, ra in sc:
            print(f"souhlas {purpose}: {status}   udelen {_d(ga)}   odvolan {_d(ra)}")

        ds = (await db.execute(
            select(DonationSettings.enabled, DonationSettings.last_package_at,
                   DonationSettings.next_due_at)
            .where(DonationSettings.user_id == uid))).first()
        if ds:
            print(f"darovani zapnuto: {'ano' if ds[0] else 'ne'}   posledni balicek {_d(ds[1])}"
                  f"   dalsi na rade {_d(ds[2])}")
        else:
            print("nastaveni darovani: zadne")
        ids = (await db.execute(
            select(DonationIdentity.state).where(DonationIdentity.user_id == uid))).scalars().all()
        print(f"identita darce: {dict(Counter(ids)) or 'zadna'}")

        # --- balicky (jen pocty podle druhu / stavu) ---
        pk = (await db.execute(
            select(DonationPackage.kind, DonationPackage.status, func.count(),
                   func.max(DonationPackage.sent_at))
            .where(DonationPackage.user_id == uid)
            .group_by(DonationPackage.kind, DonationPackage.status))).all()
        if not pk:
            print("balicky darovani: zadne")
        for kind, status, n, sent in pk:
            print(f"balicky {kind}/{status}: {n}   posledni odeslani {_d(sent)}")
        cekaji = sum(n for _, status, n, _ in pk if status in ("building", "ready"))
        odeslane = sum(n for _, status, n, _ in pk if status == "sent")
        print(f"SOUHRN balicky: odeslano {odeslane}, ceka na serveru {cekaji}")

    # --- odchozi slozka (jen pocet souboru) ---
    try:
        from services.donation.odchozi import slozka_uzivatele
        sl = slozka_uzivatele(uid)
        n = sum(len(f) for _, _, f in os.walk(sl)) if os.path.isdir(sl) else 0
        print(f"soubory v odchozi slozce: {n}")
    except Exception as e:  # noqa: BLE001
        print(f"odchozi slozka: nelze zjistit ({type(e).__name__})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main(sys.argv[1:])))
    except Exception as e:  # noqa: BLE001
        print(f"CHYBA: {type(e).__name__}")
        sys.exit(1)
