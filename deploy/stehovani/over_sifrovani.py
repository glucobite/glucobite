"""Over, ze sifrovana pole jdou po stehovani PRECIST (RUN7-HOST, 4. 11. 2026).

Bezi uvnitr BEZICIHO kontejneru backendu (over.sh: docker compose exec -T
<backend> python -c "<tento soubor>"). Pouziva PRESNE ty klice, ktere pouziva
aplikace (config.settings):
  * cred_encryption_key  -> prihlaseni Dexcom / LibreLinkUp / Garmin / Oura
  * data_encryption_key  -> notification_log.title/body, sifrovane soubory v uploads
⛔ Vypisuje jen POCTY (ok / chyba), nikdy obsah ani klic.
Navratovy kod: 0 = vse se rozsifrovalo, 1 = neco nejde rozsifrovat (spatny klic),
2 = klic chybi, prestoze sifrovana data existuji.
"""
from __future__ import annotations

import asyncio
import os
import sys

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text

from config import settings
from database import engine

PREFIX = "gAAAAA"
CRED = [
    ("dexcom_connections", ["enc_username", "enc_password"]),
    ("libre_connections", ["enc_email", "enc_password"]),
    ("garmin_connections", ["garmin_token_json"]),
    ("oura_tokens", ["access_token", "refresh_token"]),
]
DATA = [("notification_log", ["title", "body"])]
UPLOADS = os.environ.get("GB_UPLOAD_DIR", getattr(settings, "upload_dir", "/app/data/uploads"))
MAX_SOUBORU = 500


def _f(key: str):
    if not key:
        return None
    return Fernet(key.encode() if isinstance(key, str) else key)


async def _sloupce(conn, tabulka: str, sloupce: list[str]) -> list[str]:
    r = await conn.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=:t"),
        {"t": tabulka},
    )
    existuji = {x[0] for x in r}
    return [s for s in sloupce if s in existuji]


async def main() -> int:
    vysledek = 0
    fc = _f(settings.cred_encryption_key)
    fd = _f(settings.data_encryption_key)
    async with engine.connect() as conn:
        for skupina, fernet, nazev_klice in ((CRED, fc, "cred"), (DATA, fd, "data")):
            for tabulka, sloupce in skupina:
                for s in await _sloupce(conn, tabulka, sloupce):
                    r = await conn.execute(text(f'SELECT "{s}" FROM public."{tabulka}" WHERE "{s}" LIKE :p'), {"p": PREFIX + "%"})
                    hodnoty = [x[0] for x in r]
                    if not hodnoty:
                        print(f"{tabulka}.{s}: sifrovanych 0")
                        continue
                    if fernet is None:
                        print(f"{tabulka}.{s}: sifrovanych {len(hodnoty)}, KLIC ({nazev_klice}) CHYBI")
                        vysledek = max(vysledek, 2)
                        continue
                    ok = chyba = 0
                    for h in hodnoty:
                        try:
                            fernet.decrypt(h.encode("ascii"))
                            ok += 1
                        except (InvalidToken, ValueError):
                            chyba += 1
                    print(f"{tabulka}.{s}: sifrovanych {len(hodnoty)}, ok {ok}, chyba {chyba}")
                    if chyba:
                        vysledek = max(vysledek, 1)
    await engine.dispose()

    ok = chyba = celkem = 0
    if os.path.isdir(UPLOADS):
        for koren, _dirs, soubory in os.walk(UPLOADS):
            for jm in soubory:
                if celkem >= MAX_SOUBORU:
                    break
                cesta = os.path.join(koren, jm)
                try:
                    with open(cesta, "rb") as fh:
                        obsah = fh.read()
                except OSError:
                    continue
                if not obsah.startswith(PREFIX.encode()):
                    continue
                celkem += 1
                if fd is None:
                    chyba += 1
                    continue
                try:
                    fd.decrypt(obsah)
                    ok += 1
                except (InvalidToken, ValueError):
                    chyba += 1
    print(f"uploads (sifrovane soubory, max {MAX_SOUBORU}): {celkem}, ok {ok}, chyba {chyba}")
    if chyba:
        vysledek = max(vysledek, 1 if fd is not None else 2)
    return vysledek


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
