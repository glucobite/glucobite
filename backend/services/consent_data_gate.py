"""Consent brána pro EXTRAKCI dat do modelů (K7 prerekvizita; akceptační testy 3/4).

JEDINÉ místo pravdy: kdo smí do trénovacích / validačních / testovacích sad.
KAŽDÁ budoucí dataset-extrakce (de-id dataset, trénink, výběr kohort) MUSÍ projít
přes tuto bránu → zařadí se JEN účty s aktivním ``model_training`` granted.
Odmítající / neudělivší / odvolavší účet se ve výběru NIKDY neobjeví (útočný test =
odmítající účet ve výběru = FAIL).

Sémantika je totožná s ``ConsentService.has_consent`` (poslední řádek per účel,
status=='granted'). Zde navíc jako SET přes všechny uživatele jedním dotazem.
"""
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.consent_purpose import ConsentPurpose
from models.user_consent import UserConsent
from services.consent_service import STATUS_GRANTED, ConsentService
from utils.logging import get_logger

logger = get_logger(__name__)

_MODEL_TRAINING = ConsentPurpose.MODEL_TRAINING.value


async def is_training_eligible(db: AsyncSession, user_id: int) -> bool:
    """Smí data tohoto uživatele do modelů? = aktivní ``model_training`` granted.
    Deleguje na ``ConsentService.has_consent`` (poslední řádek, status granted)."""
    return await ConsentService(db).has_consent(user_id, _MODEL_TRAINING)


async def eligible_training_user_ids(db: AsyncSession) -> set[int]:
    """Množina ``user_id`` s aktivním ``model_training`` granted (napříč uživateli).

    Robustní i na víc řádků per (user_id, purpose): bere POSLEDNÍ řádek (max id) a
    zařadí jen když je 'granted' — stejně jako ``has_consent``. Odmítající /
    neudělivší / odvolavší účet ve výsledku NENÍ.
    """
    latest = (
        select(
            UserConsent.user_id.label("uid"),
            func.max(UserConsent.id).label("max_id"),
        )
        .where(UserConsent.purpose == _MODEL_TRAINING)
        .group_by(UserConsent.user_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(UserConsent.user_id)
            .join(latest, and_(UserConsent.id == latest.c.max_id))
            .where(UserConsent.status == STATUS_GRANTED)
        )
    ).scalars().all()
    zpusobili = set(rows)

    # ⚖️ VARIANTA C3 (18. 9. 2026) — kdo se po lhůtě nepotvrdil na nové znění,
    # z tréninkové množiny ⭐ VYPADNE.
    #
    # 🔴 PROČ SE TO ⛔ NEDÁ NECHAT NA `has_consent`: tahle funkce si dělá
    # **vlastní dávkové SQL** (jeden dotaz přes všechny uživatele) a
    # ⛔ `has_consent` vůbec nevolá. ⇒ Bez tohohle bloku by `model_training`
    # byl jediný ze čtyř zastavitelných účelů, který by se ⛔ nezastavil —
    # a nikdo by si toho nevšiml, protože ostatní tři by fungovaly.
    # 🪤 Přesně ta past: „opravil jsem to na jednom místě, tak to platí."
    #
    # ⏸️ Při vypnutém přepínači je `zastavene_ucely` no-op ⛔ bez dotazu do DB
    # ⇒ dnešní chování se ⛔ nemění ani o jeden SELECT.
    # ⭐ Fail-open: cokoli nejasného ⇒ uživatel ve výběru ZŮSTANE (⛔ porucha
    # serveru ⛔ nesmí lidem tiše odebírat to, co jednou povolili).
    from services.reconsent_stav import zastavene_ucely

    zastavene: set[int] = set()
    for uid in zpusobili:
        stav = await zastavene_ucely(db, uid)
        if _MODEL_TRAINING in stav:
            zastavene.add(uid)
    if zastavene:
        logger.info(
            "consent.trenink_vyrazeni_po_lhute",
            pocet=str(len(zastavene)),
            duvod="reconsent_po_lhute",
        )
    return zpusobili - zastavene
