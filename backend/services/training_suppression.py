"""K7 — Training suppression list + registr persistovaných artefaktů.

Dvě GDPR záruky nad de-id datasetem (consent akceptační testy 5 + 6):

  * **Test 5 — SLA výmaz:** odvolání ``model_training`` → smaž persistované
    de-id kopie obsahující subjekt (``purge_artifacts_for_subject``) + zapiš
    tombstone (``suppress_subject``).
  * **Test 6 — tombstone přežije obnovu:** ``build_deid_dataset`` vylučuje
    ``active_suppressed_subject_ids`` jako DRUHOU bránu → i kdyby se
    ``user_consents`` obnovou vrátil na 'granted', suppression drží subjekt venku.

Vše pracuje s ``subject_id`` (PSEUDONYM), NIKDY s user_id → moduly zůstávají
de-identifikované a bez import-cyklu (žádný import ``deid_dataset`` /
``consent_service``). Zápisy NEcommitují — commituje volající (revoke/grant/skript),
takže výmaz je atomický s consent operací.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.dataset_artifact import DatasetArtifact
from models.training_suppression import TrainingSuppression
from services.audit_service import AuditService
from utils.logging import get_logger

logger = get_logger(__name__)


# ── tombstone / suppression ──────────────────────────────────────────────────

async def suppress_subject(
    db: AsyncSession, subject_id: str, reason: str = "consent_revoked"
) -> TrainingSuppression:
    """Zapiš (nebo re-aktivuj) tombstone pro subjekt. Idempotentní: opakované
    odvolání jen aktualizuje řádek. Re-aktivace ruší předchozí ``superseded``."""
    row = (
        await db.execute(
            select(TrainingSuppression).where(
                TrainingSuppression.subject_id == subject_id
            )
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row is None:
        row = TrainingSuppression(subject_id=subject_id, reason=reason)
        db.add(row)
    else:
        row.superseded = False
        row.superseded_at = None
        row.reason = reason
        row.updated_at = now
    await db.flush()
    await AuditService(db).log(
        action="training.suppressed",
        entity_type="training_suppression",
        entity_id=row.id,
        new_value={"subject_id": subject_id, "reason": reason},
    )
    logger.info("training.suppressed", subject_id=subject_id, reason=reason)
    return row


async def supersede_suppression(db: AsyncSession, subject_id: str) -> bool:
    """EXPLICITNÍ re-consent → zruš výmaz (subjekt smí zpět do datasetu).
    Vrací True když se něco změnilo. Voláno JEN z ``ConsentService.grant``
    (ne odvozeno z obnovených timestampů)."""
    row = (
        await db.execute(
            select(TrainingSuppression).where(
                TrainingSuppression.subject_id == subject_id
            )
        )
    ).scalar_one_or_none()
    if row is None or row.superseded:
        return False
    row.superseded = True
    row.superseded_at = datetime.now(timezone.utc)
    await db.flush()
    await AuditService(db).log(
        action="training.suppression_superseded",
        entity_type="training_suppression",
        entity_id=row.id,
        new_value={"subject_id": subject_id},
    )
    logger.info("training.suppression_superseded", subject_id=subject_id)
    return True


async def active_suppressed_subject_ids(db: AsyncSession) -> set[str]:
    """Množina pseudonymů, které MUSÍ ven z datasetu (tombstone, nesuperseded)."""
    rows = (
        await db.execute(
            select(TrainingSuppression.subject_id).where(
                TrainingSuppression.superseded.is_(False)
            )
        )
    ).scalars().all()
    return set(rows)


# ── registr persistovaných artefaktů (SLA výmaz) ─────────────────────────────

async def register_artifact(
    db: AsyncSession,
    artifact_id: str,
    path: str,
    subject_ids: Iterable[str],
    row_count: int = 0,
) -> DatasetArtifact:
    """Zaeviduj zapsanou de-id kopii (cesta + pseudonymy) pro pozdější cílený
    výmaz. Volá skript ``export_deid_dataset --apply`` po zápisu souboru."""
    row = DatasetArtifact(
        artifact_id=artifact_id,
        path=path,
        subject_ids=list(subject_ids),
        row_count=row_count,
    )
    db.add(row)
    await db.flush()
    return row


def _smaz_soubor_artefaktu(path: Optional[str]) -> bool:
    """True = soubor PROKAZATELNĚ neexistuje (smazán teď, nebo už dřív).

    SECOPS05 / INT08 (audit 2026-09-23, vlna V5-B): ⛔ ``deleted_at`` se smí
    zapsat JEN po doloženém smazání. Dřív se při ``OSError`` (práva, zamčený
    disk) stejně zapsalo — kopie s daty odvolaného subjektu zůstala na disku
    a další výmaz ji už nevybral (hledá jen ``deleted_at IS NULL``).
    ⭐⭐ *Nic nezmizí potichu* (DK11) — a nic se ani potichu „nesmaže"."""
    if not path:
        return True  # záznam bez cesty — není co mazat
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True  # už smazaný = cíl splněn
    except OSError as e:
        logger.warning(
            "artifact_purge_file_failed", path=path, error=type(e).__name__,
        )
        return False


async def _purge_rows(
    db: AsyncSession, rows, subject_id: Optional[str]
) -> tuple[int, int]:
    """Projde artefakty; vrací (smazáno, selhalo). ``deleted_at`` jen u smazaných."""
    now = datetime.now(timezone.utc)
    n = 0
    failed = 0
    for art in rows:
        if _smaz_soubor_artefaktu(art.path):
            art.deleted_at = now
            n += 1
        else:
            failed += 1  # deleted_at zůstává NULL ⇒ příští pokus ho vybere znovu
    if n or failed:
        await db.flush()
        await AuditService(db).log(
            action="training.artifacts_purged",
            entity_type="dataset_artifact",
            new_value={
                "subject_id": subject_id,
                "artifacts": n,
                "artifacts_failed": failed,
            },
        )
    if failed:
        logger.error(
            "training.artifacts_purge_incomplete",
            subject_id=subject_id, artifacts=n, artifacts_failed=failed,
        )
    elif n:
        logger.info("training.artifacts_purged", subject_id=subject_id, artifacts=n)
    return n, failed


async def purge_artifacts_for_subject(db: AsyncSession, subject_id: str) -> int:
    """SLA výmaz: smaž soubory VŠECH živých artefaktů obsahujících subjekt +
    označ ``deleted_at``. Vrací počet PROKAZATELNĚ smazaných artefaktů.
    Chybějící soubor = úspěch (už smazán). Selhání mazání ⇒ ``deleted_at``
    zůstane NULL (další pokus: příští odvolání / smazání účtu,
    :func:`opakuj_nedokonceny_vymaz`, přehrání deníku odvolání) a do auditu
    jde ``artifacts_failed``."""
    rows = (
        await db.execute(
            select(DatasetArtifact).where(DatasetArtifact.deleted_at.is_(None))
        )
    ).scalars().all()
    cilove = [art for art in rows if subject_id in (art.subject_ids or [])]
    n, _failed = await _purge_rows(db, cilove, subject_id)
    return n


async def opakuj_nedokonceny_vymaz(db: AsyncSession) -> dict:
    """SECOPS05: zopakuj výmaz artefaktů, které obsahují AKTIVNĚ potlačený
    subjekt a ještě nejsou smazané (dřívější pokus selhal).

    ⛔ Necommituje (commit dělá volající — úklidová úloha / skript).
    Vrací ``{"purged": n, "failed": m}``. Bezpečné opakovat."""
    potlaceni = await active_suppressed_subject_ids(db)
    if not potlaceni:
        return {"purged": 0, "failed": 0}
    rows = (
        await db.execute(
            select(DatasetArtifact).where(DatasetArtifact.deleted_at.is_(None))
        )
    ).scalars().all()
    cilove = [
        art for art in rows if potlaceni.intersection(art.subject_ids or [])
    ]
    if not cilove:
        return {"purged": 0, "failed": 0}
    n, failed = await _purge_rows(db, cilove, None)
    return {"purged": n, "failed": failed}
