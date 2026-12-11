"""C2/C5 (AUDIT-CODEX-2 2026-07) + S-01/S-03 (AUDIT-CODEX-3 2026-07):
Postgres advisory-lock helpery.

Sdílené zámky proti souběžným přepočtům (C2), check-then-set race u
auto-linku dávka→jídlo (C5), duplicitní práci background scheduler smyček
mezi více instancemi/workery (S-01) a souběžné startup migraci+seedu (S-03).
Advisory locky žijí ve DVOU oddělených
klíčových prostorech (jedno-int8 vs. dvou-int4); používáme VÝHRADNĚ dvou-int4
formu ``(lock_class, entity_id)``. ``lock_class`` je per-feature konstanta
(níže) — díky ní se ntice ``(class, id)`` NIKDY nekříží napříč featurami ve
sdíleném advisory prostoru databáze.

Bind parametry castujeme pomocí ``CAST(... AS INTEGER)`` (int4), protože asyncpg by holé Python
inty poslal jako bigint a resolvoval by neexistující ``pg_*advisory*(bigint,
bigint)`` overload. ``user_id`` i ``meal_event_id`` jsou int4 PK sloupce, do
int4 se vejdou vždy.
"""
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# ── Feature namespaces (key1 dvou-int4 advisory klíče) ───────────────────────
# Nezaměnit / nerecyklovat: shodné key1 = dvě různé featury sdílí jeden zámek.
LOCK_CLASS_MEAL_RECALC = 4201     # C2: meal AUC / missed bolus recalc; key2 = user_id
LOCK_CLASS_ISF_RECALC = 4202      # C2: ISF recalc; key2 = user_id
LOCK_CLASS_DOSE_MEAL_LINK = 4203  # C5: první rapid dávka → meal_event; key2 = meal_event_id
LOCK_CLASS_SCHEDULER = 4204       # S-01: background scheduler smyčky; key2 = SCHEDULER_LOCK_IDS[name]
LOCK_CLASS_STARTUP_MIGRATE = 4205 # S-03: startup migrace+seed; key2 = 0 (globální singleton)
LOCK_CLASS_DOSE_SUGGESTION_LINK = 4206  # forward-fix 2026-07: rapid dávka → bolus návrh; key2 = bolus_suggestion_id
LOCK_CLASS_MEAL_PROTOCOL_BUILD = 4207   # V2b-OPRAVY: sestavení protokolu jídla; key2 = meal_event_id

# ── S-01: key2 hodnoty pro (LOCK_CLASS_SCHEDULER, key2) ──────────────────────
# Jeden zámek na jednu scheduler smyčku. Názvy MUSÍ odpovídat kanonickým TASK_*
# konstantám v tasks/task_registry.py (schedulery je sem předávají). Čísla MUSÍ
# zůstat unikátní a stabilní — dvě instance téhož nasazení se koordinují přes
# shodnou dvojici (4204, id). Nový scheduler = přidej DALŠÍ volné číslo
# (10, 11, ...), NIKDY nerecykluj staré.
SCHEDULER_LOCK_IDS: dict[str, int] = {
    "risk_monitor": 1,
    "outcome_monitor": 2,
    "post_meal_monitor": 3,
    "recalc_monitor": 4,
    "wearables_sync": 5,
    "dexcom_sync": 6,
    "bolus_outcome_monitor": 7,
    "notification_outcome_monitor": 8,
    "proactive_alerts_monitor": 9,
    "libre_sync": 10,  # 2026-07: serverový LibreLinkUp poller (redundance Libre)
    "model_shadow": 11,  # 2026-07: SHADOW deployment „Modelu A" (sběr predikce↔realita)
    "meal_protocol_rebuild_monitor": 12,  # V2b (NEW16): týdenní přestavba historie jídel
    "donation_export_monitor": 13,  # F9 (23. 10. 2026): darování dat (odchozí složka)
}


@asynccontextmanager
async def user_recalc_lock(user_id: int, lock_class: int) -> AsyncIterator[bool]:
    """C2: per-user recalc zámek sdílený ručním (routers/statistics) i
    plánovaným (tasks/recalc_monitor) během.

    SESSION-level ``pg_try_advisory_lock(lock_class, user_id)`` na VLASTNÍ
    dedikované connection (ne na recalc session): session-level zámek se
    commitem NEuvolní, takže bezpečně přežije per-day commity uvnitř
    ``run_full_historical``. Non-blocking → když zámek drží jiný běh, vrátí
    ``False`` a volající přepočet PŘESKOČÍ (místo aby závodil na
    delete+insert / upsertu a zbytečně zatěžoval DB). Uvolní se explicitním
    unlockem i zavřením connection (asyncpg pool reset volá
    ``pg_advisory_unlock_all()`` jako pojistku).

    Yield: ``True`` = zámek získán (spusť přepočet), ``False`` = už běží (přeskoč).
    """
    from database import engine  # lazy (stejný idiom jako lokální AsyncSessionLocal importy)

    async with engine.connect() as conn:
        got = bool(
            (
                await conn.execute(
                    text(
                        "SELECT pg_try_advisory_lock("
                        "CAST(:c AS INTEGER), CAST(:u AS INTEGER))"
                    ),
                    {"c": lock_class, "u": user_id},
                )
            ).scalar()
        )
        # Ukonči implicitní transakci, ať connection není idle-in-transaction po
        # celou (klidně minutovou) dobu přepočtu — session-level zámek trvá dál.
        await conn.commit()
        try:
            yield got
        finally:
            if got:
                await conn.execute(
                    text(
                        "SELECT pg_advisory_unlock("
                        "CAST(:c AS INTEGER), CAST(:u AS INTEGER))"
                    ),
                    {"c": lock_class, "u": user_id},
                )
                await conn.commit()


async def try_dose_meal_link_lock(db: AsyncSession, meal_event_id: int) -> bool:
    """C5: non-blocking TRANSAKČNÍ advisory lock pro atomické přiřazení
    "první rapid dávky" konkrétnímu meal_eventu.

    ``pg_try_advisory_xact_lock(LOCK_CLASS_DOSE_MEAL_LINK, meal_event_id)`` na
    STÁVAJÍCÍ session — drží se do konce transakce (auto-release při commitu i
    rollbacku, žádný explicitní unlock, žádné dedikované spojení). Non-blocking
    → žádné riziko deadlocku: když zámek drží jiná souběžná dávka, vrátí
    ``False`` a volající tento meal jako kandidáta přeskočí (bezpečný default =
    dávka zůstane korekce / free IOB, nespojí se dvě dávky na totéž jídlo).

    Vědomě NE partial unique index: produkt umí (reverzibilně přes Phase-2
    ``enable_followup``) víc rapid dávek na jedno jídlo (pizza) — DB unique
    constraint by to rozbil. Advisory lock chrání jen atomicitu "první dávky",
    víc dávek na jídlo dál povoluje.
    """
    result = await db.execute(
        text(
            "SELECT pg_try_advisory_xact_lock("
            "CAST(:c AS INTEGER), CAST(:m AS INTEGER))"
        ),
        {"c": LOCK_CLASS_DOSE_MEAL_LINK, "m": meal_event_id},
    )
    return bool(result.scalar())


async def try_dose_suggestion_link_lock(db: AsyncSession, suggestion_id: int) -> bool:
    """Forward-fix (2026-07): non-blocking TRANSAKČNÍ advisory lock pro atomické
    přiřazení rapid dávky konkrétnímu bolus návrhu (services/dose_enrichment.
    auto_link_dose_to_suggestion).

    Zrcadlí :func:`try_dose_meal_link_lock`, jen v odděleném lock namespace
    (``LOCK_CLASS_DOSE_SUGGESTION_LINK``) a klíčováno na ``bolus_suggestion_id``.
    ``pg_try_advisory_xact_lock`` na STÁVAJÍCÍ session — drží se do konce
    transakce (auto-release při commitu i rollbacku, žádný explicitní unlock,
    žádné dedikované spojení). Non-blocking → žádné riziko deadlocku: když zámek
    drží jiná souběžná dávka (jiná transakce), vrátí ``False`` a volající návrh
    jako kandidáta přeskočí (bezpečný default = dávka zůstane bez linku,
    NEspojí se dvě dávky na týž návrh → garantuje "1 návrh → max 1 dávka" i pod
    souběhem). ``bolus_suggestion_id`` je int4 PK sloupec, do int4 se vejde vždy.
    """
    result = await db.execute(
        text(
            "SELECT pg_try_advisory_xact_lock("
            "CAST(:c AS INTEGER), CAST(:s AS INTEGER))"
        ),
        {"c": LOCK_CLASS_DOSE_SUGGESTION_LINK, "s": suggestion_id},
    )
    return bool(result.scalar())


async def meal_protocol_build_lock(db: AsyncSession, meal_event_id: int) -> None:
    """V2b-OPRAVY (revize V2b bod 1): BLOKUJÍCÍ transakční advisory lock kolem
    sestavení protokolu jednoho jídla (``meal_protocol_service.build_protocol``).

    Dřív: ``SELECT … WHERE meal_event_id`` → nic → ``INSERT`` bez zámku a bez
    unique ⇒ dvě souběžné přestavby (inline po jídle × po dávce, pozadí ×
    požadavek, skript × požadavek) mohly jídlu založit DVA protokoly.

    ``pg_advisory_xact_lock(LOCK_CLASS_MEAL_PROTOCOL_BUILD, meal_event_id)``
    na STÁVAJÍCÍ session: druhá souběžná přestavba téhož jídla POČKÁ, až první
    commitne (auto-release při commitu i rollbacku) a pak už svůj protokol
    najde a jen ho aktualizuje. ``meal_event_id`` je globální int4 PK ⇒ klíč
    je jednoznačný i bez ``user_id`` (build_protocol navíc filtruje uživatele).

    Záměrně blokující (ne try-lock): přeskočit přestavbu by znamenalo ztratit
    novou dávku z historie. Drží se jen po dobu jedné přestavby jednoho jídla.
    ⚠️ Uvnitř dlouhé vnější transakce (datový skript) se zámek drží až do
    jejího konce — souběžná přestavba téhož jídla počká.
    """
    await db.execute(
        text(
            "SELECT pg_advisory_xact_lock("
            "CAST(:c AS INTEGER), CAST(:m AS INTEGER))"
        ),
        {"c": LOCK_CLASS_MEAL_PROTOCOL_BUILD, "m": meal_event_id},
    )


@asynccontextmanager
async def scheduler_lock(name: str) -> AsyncIterator[bool]:
    """S-01 (AUDIT-CODEX-3 2026-07): per-scheduler zámek proti duplicitní práci
    při více instancích/workerech aplikace.

    Každá scheduler smyčka (tasks/*) si na ZAČÁTKU cyklu vezme non-blocking
    SESSION-level ``pg_try_advisory_lock(LOCK_CLASS_SCHEDULER, id)`` na VLASTNÍ
    dedikované connection — stejný vzor jako :func:`user_recalc_lock` (session
    zámek přežije commity, které práce dělá ve svých vlastních sessions). Když
    zámek drží jiná instance, yield ``False`` → volající cyklus PŘESKOČÍ (jen
    zaloguje a spí do dalšího tiku). Uvolní se explicitním unlockem i zavřením
    connection (asyncpg pool reset volá ``pg_advisory_unlock_all()`` jako
    pojistku), takže pád instance zámek nezablokuje navždy.

    Single instance (dnešní nasazení): zámek není nikdy obsazený → vždy
    ``True`` → chování beze změny (jen jeden lehký SELECT navíc za cyklus).

    Yield: ``True`` = zámek získán (pracuj), ``False`` = pracuje jiná instance
    (přeskoč).
    """
    lock_id = SCHEDULER_LOCK_IDS.get(name)
    if lock_id is None:
        raise ValueError(
            f"scheduler_lock: neznámý scheduler {name!r} — přidej ho do "
            "SCHEDULER_LOCK_IDS v utils/db_locks.py (další volné číslo)."
        )

    from database import engine  # lazy (stejný idiom jako user_recalc_lock)

    async with engine.connect() as conn:
        got = bool(
            (
                await conn.execute(
                    text(
                        "SELECT pg_try_advisory_lock("
                        "CAST(:c AS INTEGER), CAST(:k AS INTEGER))"
                    ),
                    {"c": LOCK_CLASS_SCHEDULER, "k": lock_id},
                )
            ).scalar()
        )
        # Ukonči implicitní transakci — connection nesmí viset idle-in-transaction
        # po celou dobu cyklu; session-level zámek commit přežije.
        await conn.commit()
        try:
            yield got
        finally:
            if got:
                await conn.execute(
                    text(
                        "SELECT pg_advisory_unlock("
                        "CAST(:c AS INTEGER), CAST(:k AS INTEGER))"
                    ),
                    {"c": LOCK_CLASS_SCHEDULER, "k": lock_id},
                )
                await conn.commit()


@asynccontextmanager
async def startup_migration_lock() -> AsyncIterator[None]:
    """S-03 (AUDIT-CODEX-3 2026-07): globální zámek kolem startup migrace+seedu.

    BLOKUJÍCÍ session-level ``pg_advisory_lock(LOCK_CLASS_STARTUP_MIGRATE, 0)``:
    při více instancích/workerech migruje (a seeduje) vždy jen JEDNA; ostatní
    na zámku POČKAJÍ a jejich následný ``command.upgrade(head)`` je no-op (DB
    už je na head), ``run_seed_if_empty()`` vidí neprázdnou users tabulku →
    skip. Záměrně BLOKUJÍCÍ (ne try-lock): instance nesmí začít servírovat nad
    napůl zmigrovaným schématem — počká, až vítěz domigruje. Pád držitele zámek
    uvolní (session-level lock zaniká se spojením), čekající se odblokují.

    Single instance (dnešní nasazení): zámek je volný → okamžité získání,
    chování beze změny (auto-migrace na startupu ZŮSTÁVÁ).
    """
    from database import engine  # lazy (stejný idiom jako user_recalc_lock)

    async with engine.connect() as conn:
        await conn.execute(
            text(
                "SELECT pg_advisory_lock("
                "CAST(:c AS INTEGER), CAST(:k AS INTEGER))"
            ),
            {"c": LOCK_CLASS_STARTUP_MIGRATE, "k": 0},
        )
        # Ukonči implicitní transakci (žádné idle-in-transaction po dobu
        # migrace); session-level zámek commit přežije.
        await conn.commit()
        try:
            yield None
        finally:
            await conn.execute(
                text(
                    "SELECT pg_advisory_unlock("
                    "CAST(:c AS INTEGER), CAST(:k AS INTEGER))"
                ),
                {"c": LOCK_CLASS_STARTUP_MIGRATE, "k": 0},
            )
            await conn.commit()
