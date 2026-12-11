"""D-02: idempotentní backfill — zašifruje UŽ EXISTUJÍCÍ (legacy plaintext) bloby.

Novým zápisům se app-vrstvé Fernet šifrování (utils/field_crypto) věnuje samo;
tenhle skript dožene HISTORICKÉ řádky/soubory, které vznikly PŘED nasazením D-02
(přechodné čtení je zvládá číst i tak, tohle je jen „úklid").

Šifruje at-rest tyto NEagregované bloby:
  * ``app_event_log.payload``    (JSONB → {"_enc": token})
  * ``report_snapshots.metrics`` (JSONB → {"_enc": token})
  * fotky jídel v ``settings.upload_dir`` (bytes → Fernet token soubor)

``notification_log.extra`` se ZÁMĚRNĚ NEŠIFRUJE — detaily notifikací zůstávají
plain JSONB (queryovatelné pro budoucí model; revert D-02).

Objemová DOTAZOVANÁ data (glucose_readings, insulin_doses, meal hodnoty, IOB,
cíle v profilu) se ZÁMĚRNĚ NEŠIFRUJÍ (pokrývá disk-level šifrování volume) —
skript se jich NEDOTÝKÁ.

IDEMPOTENCE: už zašifrované bloby se přeskočí (detekce ``_enc`` obálky u JSONB,
Fernet prefix "gAAAAA" u souborů) — skript lze pustit opakovaně.

⚠️ SPOUŠTÍ SE RUČNĚ, OPS ROZHODNE. Default = DRY-RUN (jen spočítá, NIC nezapíše).
Reálný zápis až s ``--apply``:

    python -m scripts.encrypt_existing_blobs            # dry-run (bezpečné)
    python -m scripts.encrypt_existing_blobs --apply    # skutečně zašifruje

Doporučení: PŘED ``--apply`` mít zálohu DB i upload_dir (rotace/rollback klíče).
"""
from __future__ import annotations

import argparse
import asyncio
import os

from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal
from models.app_event_log import AppEventLog
from models.report_snapshot import ReportSnapshot
from utils.field_crypto import (
    encrypt_bytes,
    encrypt_json,
    is_encrypted_bytes,
    is_encrypted_json,
)
from utils.logging import get_logger

logger = get_logger(__name__)

# Keyset stránkování (bounded paměť i u vysokoobjemového app_event_log).
_PAGE = 500


async def _backfill_jsonb(session, model, attr: str, *, apply: bool) -> tuple[int, int]:
    """Projde všechny řádky ``model`` a zašifruje legacy plaintext v JSONB
    sloupci ``attr``. Vrací (viděno, zašifrováno). Idempotentní (``_enc``
    obálku přeskočí). Keyset stránkování podle ``id``."""
    last_id = 0
    seen = 0
    changed = 0
    while True:
        rows = (
            await session.execute(
                select(model)
                .where(model.id > last_id)
                .order_by(model.id)
                .limit(_PAGE)
            )
        ).scalars().all()
        if not rows:
            break
        for row in rows:
            last_id = row.id
            seen += 1
            value = getattr(row, attr)
            if value is None or is_encrypted_json(value):
                continue  # nic k šifrování / už zašifrováno (idempotence)
            changed += 1
            if apply:
                setattr(row, attr, encrypt_json(value))
        if apply:
            await session.commit()
        else:
            session.expunge_all()  # dry-run: nic nedrž ani nezapisuj
    return seen, changed


def _iter_files(upload_dir: str):
    for root, _dirs, files in os.walk(upload_dir):
        for fn in files:
            yield os.path.join(root, fn)


def _backfill_photos(upload_dir: str, *, apply: bool) -> tuple[int, int]:
    """Zašifruje legacy plaintext fotky v ``upload_dir``. Vrací (viděno,
    zašifrováno). Idempotentní (Fernet prefix přeskočí). Atomický zápis
    (temp + os.replace), ať pád uprostřed soubor nezničí."""
    seen = 0
    changed = 0
    if not upload_dir or not os.path.isdir(upload_dir):
        return seen, changed
    for fpath in _iter_files(upload_dir):
        try:
            with open(fpath, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        seen += 1
        if is_encrypted_bytes(raw):
            continue  # už zašifrováno (idempotence)
        changed += 1
        if apply:
            enc = encrypt_bytes(raw)
            tmp = f"{fpath}.enc.tmp"
            with open(tmp, "wb") as fh:
                fh.write(enc)
            os.replace(tmp, fpath)  # atomicky
    return seen, changed


async def _run(apply: bool) -> None:
    mode = "APPLY (zapisuje)" if apply else "DRY-RUN (nic nezapisuje)"
    print(f"[D-02 backfill] režim: {mode}")

    async with AsyncSessionLocal() as session:
        ae = await _backfill_jsonb(session, AppEventLog, "payload", apply=apply)
        rs = await _backfill_jsonb(session, ReportSnapshot, "metrics", apply=apply)

    ph = _backfill_photos(settings.upload_dir, apply=apply)

    print(f"  app_event_log.payload    : videno={ae[0]:6d}  k_sifrovani={ae[1]}")
    print(f"  report_snapshots.metrics : videno={rs[0]:6d}  k_sifrovani={rs[1]}")
    print(f"  meal photos (soubory)    : videno={ph[0]:6d}  k_sifrovani={ph[1]}")
    if not apply:
        print("  → DRY-RUN: nic nezapsano. Spust s --apply pro skutecne sifrovani.")
    logger.info(
        "d02.backfill.done",
        apply=apply,
        app_events=ae[1], report_snapshots=rs[1],
        photos=ph[1],
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="D-02: idempotentní at-rest zašifrování existujících blobů."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="skutečně zapiš změny (bez tohoto flagu jen DRY-RUN).",
    )
    args = parser.parse_args()

    if args.apply and not settings.data_encryption_key:
        raise SystemExit(
            "DATA_ENCRYPTION_KEY (ani fallback CREDENTIALS_ENCRYPTION_KEY / "
            "GARMIN_ENCRYPTION_KEY) není nastaven — nelze šifrovat (fail-closed)."
        )

    asyncio.run(_run(args.apply))


if __name__ == "__main__":
    main()
