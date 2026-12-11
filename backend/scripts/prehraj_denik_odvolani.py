"""Přehrání deníku odvolání po obnově zálohy (SECOPS06, rozhodnutí Q23 A).

═══ O CO JDE ═══
Obnova zálohy (``scripts/restore.sh``) vrátí databázi do stavu v čase zálohy.
Kdo PO záloze odvolal souhlas s tréninkem nebo si smazal účet, ten by byl po
obnově „zpátky" (souhlas udělen, účet aktivní). Deník odvolání
(``/app/data/erasure_ledger.jsonl``, služba ``services/erasure_ledger.py``)
žije MIMO databázi a tenhle skript ho nad obnovenou databází přehraje:

  * odvolání tréninku / smazání účtu ⇒ znovu vloží tombstone
    (``training_suppressions``) a dočistí de-id kopie, které smazat nešlo,
  * obnovený SMAZANÝ účet ⇒ ZABLOKUJE (``is_active=False``, integrace
    vypnuté, přihlášení odvolaná). ⛔ Nic NEMAŽE — smazání je výslovný krok,
  * účet založený AŽ PO události (čísla účtů se po obnově mohou použít znovu)
    ⇒ ⛔ neblokuje, jen vypíše,
  * odvolání JINÝCH účelů (např. integrace) jen VYPÍŠE k ruční kontrole —
    dotýká se sběru, na kterém mohou viset alarmy ⇒ rozhoduje člověk.

═══ BEZPEČNOST ═══
  * Výchozí režim = NANEČISTO: jen vypíše, co by udělal (nic nezapíše).
  * ``--zaloha`` = kopie ``training_suppressions`` a stavů ``is_active``
    (users + připojení Dexcom / Libre / Garmin / Oura) do nových tabulek
    ``*_zaloha_denik_<RRRRMMDD_HHMMSS>`` (zůstanou i po nanečisto).
  * ``--ostre`` zapíše. ⛔ Bez ``--zaloha`` odmítne. Jedna transakce.
  * Idempotentní: druhý běh nic nezmění.
  * ⛔ Spouští MAJITEL po obnově zálohy, ⛔ nikdy ne subagent / automat.
  * ⛔ ``restore.sh`` se tímhle NEBLOKUJE (DK10) — je to povinný krok PO obnově.

═══ POUŽITÍ (na serveru) ═══
    docker exec glucobite python -m scripts.prehraj_denik_odvolani                    # 1) nanečisto
    docker exec glucobite python -m scripts.prehraj_denik_odvolani --zaloha --ostre   # 2) záloha + ostře
    docker exec glucobite python -m scripts.prehraj_denik_odvolani                    # 3) kontrola: nic k přehrání
    (``--denik /app/data/erasure_ledger_z_nas.jsonl`` = jiná kopie deníku, např. z NAS,
     když lokální disk nepřežil)
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import pkgutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

import models as _models_pkg

# models/__init__ je NEÚPLNÝ ⇒ načti všechny modely (jinak NoReferencedTableError).
for _m in pkgutil.iter_modules(_models_pkg.__path__):
    importlib.import_module(f"models.{_m.name}")

from database import AsyncSessionLocal  # noqa: E402
from services.erasure_ledger import cesta_deniku, prehrat_denik  # noqa: E402

# (tabulka, sloupce) — co se zálohuje před ostrým během
_ZALOHA = (
    ("training_suppressions", "*"),
    ("users", "id, is_active"),
    ("dexcom_connections", "id, user_id, is_active"),
    ("libre_connections", "id, user_id, is_active"),
    ("garmin_connections", "id, user_id, is_active"),
    ("oura_tokens", "id, user_id, is_active"),
)


async def _zaloha(db) -> list[str]:
    razitko = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    vytvoreno: list[str] = []
    for tabulka, sloupce in _ZALOHA:
        cil = f"{tabulka}_zaloha_denik_{razitko}"
        await db.execute(text(f"CREATE TABLE {cil} AS SELECT {sloupce} FROM {tabulka}"))
        vytvoreno.append(cil)
    await db.commit()
    return vytvoreno


async def _run(args: argparse.Namespace) -> int:
    cesta = Path(args.denik) if args.denik else cesta_deniku()
    print(f"Deník odvolání: {cesta}")
    if not cesta.exists():
        print(
            "⚠️  Deník NEEXISTUJE. Když lokální disk nepřežil, nahraj kopii z NAS "
            "a pusť skript s --denik <cesta>. Bez deníku nejde odvolání po záloze obnovit."
        )
        return 2

    async with AsyncSessionLocal() as db:
        if args.zaloha:
            for t in await _zaloha(db):
                print(f"Záloha: {t}")
        souhrn = await prehrat_denik(db, cesta=cesta, ostre=args.ostre)

    print(json.dumps(souhrn, ensure_ascii=False, indent=2, default=str))
    if souhrn["vadne_radky"]:
        print(f"⚠️  Nečitelné řádky deníku (čísla): {souhrn['vadne_radky']} — zkontroluj ručně.")
    if souhrn["preskoceno_novy_ucet"]:
        print(
            "ℹ️  Účty založené až PO události v deníku (jiný člověk se stejným číslem) "
            f"se neblokují: {souhrn['preskoceno_novy_ucet']}"
        )
    if souhrn["jina_odvolani_k_rucni_kontrole"]:
        print(
            "ℹ️  Odvolání jiných účelů po záloze — skript je NEPŘEHRÁVÁ, zkontroluj ručně "
            "(např. vypnuté integrace): "
            f"{souhrn['jina_odvolani_k_rucni_kontrole']}"
        )
    if souhrn["zablokovat_ucty"]:
        print(
            "ℹ️  Obnovené SMAZANÉ účty "
            + ("byly zablokovány" if args.ostre else "by se zablokovaly")
            + f": {souhrn['zablokovat_ucty']} — smazání je potřeba zopakovat výslovně."
        )
    if not args.ostre:
        print("NANEČISTO — nic se nezapsalo. Ostře: --zaloha --ostre")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="Přehrání deníku odvolání po obnově zálohy")
    ap.add_argument("--denik", help="cesta k deníku (výchozí /app/data/erasure_ledger.jsonl)")
    ap.add_argument("--zaloha", action="store_true", help="před během zálohovat dotčené tabulky")
    ap.add_argument("--ostre", action="store_true", help="opravdu zapsat (vyžaduje --zaloha)")
    args = ap.parse_args()
    if args.ostre and not args.zaloha:
        print("⛔ --ostre bez --zaloha odmítnuto. Pusť: --zaloha --ostre")
        sys.exit(2)
    sys.exit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
