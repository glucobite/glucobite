"""Výmaz diagnostické telemetrie při odvolání souhlasu ``analytics_diagnostics``.

Vzor je stejný jako K7 u ``model_training`` (``services/training_suppression``):
**revoke → suppress + purge**. Suppress tady dělá sám consent řádek (fail-closed
gate ``utils/diagnostics_consent`` po odvolání okamžitě vrací 403, takže nic
dalšího nepřibude), purge dělá tenhle modul — smaže ``app_error_log`` daného
uživatele. Bez toho by odvolání znamenalo jen „nic nového se nesbírá" a už
nasbíraná diagnostika by ležela na serveru až do konce retence (30 dní).

DVĚ RŮZNÉ AKCE, PROTOŽE JSOU TO DVA RŮZNÉ ZÁZNAMY
-------------------------------------------------
1. **Řádky z MOBILU** = uživatelova diagnostika sbíraná na souhlas → ``DELETE``.
2. **Řádky ze SERVERU** = provozní log vlastní infrastruktury (jiný právní
   základ: oprávněný zájem + čl. 32, viz ``utils/logging_telemetry``). Ty se
   **nemažou** — jen se jim vynuluje jmenovka: ``UPDATE … SET user_id = NULL``.
   Chyba serveru zůstane (dohled a bezpečnost pacienta ji potřebují), zmizí
   vazba na osobu. Mazat je by znamenalo, že si uživatel odvoláním souhlasu
   umí smazat důkaz, že se backend rozbil.

A do třetice: ``on_consent_revoked`` zahodí paměťovou cache souhlasu a
kandidáty na jmenovku v ještě neuloženém bufferu, aby po odvolání nedosedl
další řádek s ``user_id``.

DVĚ ZÁRUKY, KTERÉ TENHLE MODUL MUSÍ SPLNIT
------------------------------------------
1. **Nesmí shodit odvolání souhlasu.** Odvolání je právo uživatele; kdyby
   selhalo kvůli tomu, že se nepodařilo smazat log, byl by výsledek horší než
   nic (souhlas platí dál). Proto je výmaz best-effort a chyba se jen loguje.
2. **Nesmí otrávit transakci.** V PostgreSQL jakákoli chyba příkazu (typicky
   ``UndefinedTable``, když DB ještě nemá migraci 0065) zneplatní CELOU
   transakci — následný ``COMMIT`` revoke by selhal. Proto DELETE běží ve
   vlastním SAVEPOINTu (``begin_nested``): když spadne, roll-backne se jen on
   a vnější transakce (zápis ``user_consents`` + audit) commitne normálně.

Zápis se ZÁMĚRNĚ necommituje — commituje volající (``ConsentService.revoke``),
takže výmaz je atomický s odvoláním: buď se odvolání i výmaz zapíšou, nebo ani
jedno (kromě popsaného fail-safe, kdy tabulka chybí a mazat není co).
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.app_error_log_repo import AppErrorLogRepository
from services.audit_service import AuditService
from utils.logging import get_logger
from utils.logging_telemetry import on_consent_revoked

logger = get_logger(__name__)


async def purge_diagnostics_for_user(db: AsyncSession, user_id: int) -> int:
    """Odvolání souhlasu → smaž mobilní diagnostiku, serverové řádky odjmenuj.

    Vrací počet SMAZANÝCH řádků (odjmenované se do návratové hodnoty nepočítají
    — nic nezmizelo, jen ztratily vazbu na osobu; jsou v auditu).

    Idempotentní (druhé zavolání smaže 0 a odjmenuje 0). Fail-safe: chybějící
    tabulka ``app_error_log`` (DB bez migrace 0065) nebo jakákoli jiná chyba →
    0 a varování v logu, odvolání souhlasu jede dál.

    Každý krok má VLASTNÍ SAVEPOINT — kdyby selhal jeden, druhý se stejně
    provede a vnější transakce (zápis souhlasu + audit) zůstane commitovatelná.
    """
    # Paměťová část: hned (nezávisí na DB a nesmí čekat na commit) — další
    # flush telemetrie už tomuhle uživateli jmenovku nedá.
    try:
        on_consent_revoked(user_id)
    except Exception:  # noqa: BLE001 — pragma: no cover
        pass

    deleted = await _run_step(
        "delete",
        user_id,
        db,
        lambda repo: repo.delete_for_user(user_id),
    )
    unlinked = await _run_step(
        "unlink",
        user_id,
        db,
        lambda repo: repo.unlink_server_rows_for_user(user_id),
    )

    if deleted or unlinked:
        await AuditService(db).log(
            action="diagnostics.purged",
            user_id=user_id,
            entity_type="app_error_log",
            new_value={
                "rows": deleted,
                "server_rows_unlinked": unlinked,
                "reason": "consent_revoked",
            },
        )
        logger.info(
            "diagnostics.purged",
            user_id=user_id,
            rows=deleted,
            server_rows_unlinked=unlinked,
        )
    return deleted


async def after_revoke_committed(db: AsyncSession, user_id: int) -> int:
    """⭐⭐ SO-NEW-01 (audit 27. 9., rozhodnutí majitele 28. 9. 2026 — Q-D3 A).

    Volá ``ConsentService.revoke`` AŽ PO ``commit`` odvolání
    ``analytics_diagnostics``. Vrací počet serverových řádků odjmenovaných
    v tomhle druhém kroku (obvykle 0).

    🪤 PROČ ZNOVU: ``purge_diagnostics_for_user`` zahodí paměť souhlasu ještě
    PŘED commitem. Flush telemetrie, který se v tom okně (ms) zeptá DB, vidí
    ještě „granted" (READ COMMITTED), generace sedí ⇒ uloží „granted" do cache
    na 300 s — a řádky zapsané po ``UPDATE … SET user_id = NULL`` by nesly
    jmenovku TRVALE. Proto po commitu:

      1. paměť souhlasu + kandidáty v bufferu zahodit ZNOVU
         (``on_consent_revoked``) — další flush už uvidí „revoked" v DB
         a rozpracovaný flush jmenovku odfiltruje těsně před zápisem;
      2. idempotentní druhé odjmenování serverových řádků (co mezitím dosedlo).

    ⛔ Nikdy nevyhazuje — odvolání je už zapsané a nesmí „selhat" dodatečně.
    """
    try:
        on_consent_revoked(user_id)
    except Exception:  # noqa: BLE001 — pragma: no cover
        pass
    try:
        unlinked = await _run_step(
            "unlink_after_commit",
            user_id,
            db,
            lambda repo: repo.unlink_server_rows_for_user(user_id),
        )
        # Commit jen když se opravdu něco odjmenovalo (UPDATE 0 řádků = nic
        # k zápisu; odvolání samo je už commitnuté).
        if unlinked:
            await db.commit()
    except Exception as exc:  # noqa: BLE001 — best-effort, viz docstring
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — pragma: no cover
            pass
        logger.warning("diagnostics.purge_failed", user_id=user_id,
                       step="after_commit", error=type(exc).__name__)
        return 0
    if unlinked:
        logger.info("diagnostics.unlinked_after_commit", user_id=user_id,
                    server_rows_unlinked=unlinked)
    return unlinked


async def _run_step(step: str, user_id: int, db: AsyncSession, action) -> int:
    """Jeden krok ve vlastním SAVEPOINTu. Chyba → 0 + varování, nikdy výjimka."""
    try:
        async with db.begin_nested():  # SAVEPOINT — viz docstring modulu
            return await action(AppErrorLogRepository(db))
    except Exception as exc:  # noqa: BLE001 — úmyslně široké, viz záruka č. 1
        logger.warning(
            "diagnostics.purge_failed",
            user_id=user_id,
            step=step,
            error=type(exc).__name__,
        )
        return 0
