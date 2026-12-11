from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from repositories.glucose_reading_repo import GlucoseReadingRepository
from services import cgm_ingest_guard as cgm_guard
from schemas.batch_polozky import VALIDACNI_KODY, rozdel_polozky
from schemas.glucose import (
    KNOWN_GLUCOSE_SOURCES,
    REJECT_CODE_UNKNOWN_SOURCE,
    GlucoseReadingIngestItem,
    GlucoseReadingItem,
    RejectedItem,
)
from services.audit_service import AuditService
from utils.logging import get_logger

logger = get_logger(__name__)

#: ⭐ B-3: strop kontextových bodů z DB na jeden zdroj a jednu dávku (ochrana
#: proti nečekaně velkému dotazu; 5min kadence ⇒ 90 min ≈ 19 bodů, i 1min
#: zdroj se vejde, dávka 1440 bodů ⇒ okno ~1 den = ≤ 1 440 bodů na 1min).
KONTEXT_GUARDU_MAX_BODU = 3000


@dataclass(frozen=True)
class _KontextovyBod:
    """Uložený bod jako vstup guardu (⛔ ne ORM objekt — guard nic nemění)."""

    value: float
    timestamp: datetime
    raw_value: Optional[int] = None


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)


class GlucoseService:
    """Business logic for glucose readings."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = GlucoseReadingRepository(db)
        self.audit = AuditService(db)

    async def prijmi_z_mobilu(
        self, polozky: list[Any], user_id: int
    ) -> tuple[int, int, list[RejectedItem]]:
        """⭐ PA-P1 (O138 B): příjem dávky z mobilu PO POLOŽKÁCH.

        Každá položka se validuje zvlášť (:class:`GlucoseReadingIngestItem`);
        vadná (``out_of_range`` / ``future_timestamp`` / ``invalid_item``) se
        odmítne SAMA s indexem do odeslaného pole, platné projdou
        :meth:`create_batch`. ⛔ Vadná položka se neuloží (meze beze změny).
        """
        platne, odmitnute = rozdel_polozky(
            polozky, GlucoseReadingIngestItem, udalost="glucose.batch_item_rejected"
        )
        items = [item for _, item in platne]
        # ⭐ B-3 (28. 10. 2026): guard kvality i pro zdroje, které zapisuje jen
        # telefon (dnes Syai). Jen OZNAČÍ, ⛔ nic neodmítne; chyba guardu ⇒
        # bez příznaků (CGM cesta se nesmí shodit ani zdržet).
        quality_flags = await self._priznaky_telefonnich_zdroju(items, user_id)
        return await self.create_batch(
            items,
            user_id,
            quality_flags=quality_flags,
            _indexy=[idx for idx, _ in platne],
            _odmitnuto_predem=odmitnute,
        )

    async def _priznaky_telefonnich_zdroju(
        self, items: list[GlucoseReadingItem], user_id: int
    ) -> Optional[list[Optional[str]]]:
        """⭐ B-3 — guard „zamrzlá řada" při příjmu z telefonu.

        Majitel 28. 10. 2026: *„ohledne tech 90 minut a zamrzle rady ->
        jednoznacne dodelat i na syai"* (schválená změna VSTUPU: označené body
        vypadnou z ISF z korekcí a z hodnocení protokolu jídla, stejně jako
        dnes u Dexcom / LibreLinkUp).

        Pro každý zdroj z :func:`cgm_ingest_guard.phone_ingest_guards` (bez
        serverového polleru — dnes Syai; Libre / Dexcom ⛔ beze změny) načte
        uložené body téhož uživatele a zdroje za ``frozen_span_minutes`` před
        nejstarším bodem dávky, pustí guard nad kontextem + dávkou a příznaky
        vrátí JEN pro položky dávky (index k indexu s ``items``).
        ⛔ Hypo se neoznačí nikdy (pravidlo guardu). ⛔ Nic se neodmítá.
        ``None`` = žádný telefonní zdroj v dávce nebo chyba (fail-open).
        """
        flags: list[Optional[str]] = [None] * len(items)
        nalezeno = False
        try:
            for guard in cgm_guard.phone_ingest_guards():
                if guard.frozen_span_minutes <= 0 or guard.frozen_min_points <= 0:
                    continue
                pozice = [
                    i for i, it in enumerate(items)
                    if it.source in guard.source_values
                ]
                if not pozice:
                    continue
                nalezeno = True
                davka = [items[i] for i in pozice]
                casy = [_aware(it.timestamp) for it in davka]
                od = min(casy) - timedelta(minutes=guard.frozen_span_minutes)
                do = max(casy)
                klice = {it.idempotency_key for it in davka}
                dotaz = (
                    select(
                        GlucoseReading.value,
                        GlucoseReading.timestamp,
                        GlucoseReading.raw_value,
                        GlucoseReading.idempotency_key,
                    )
                    .where(
                        GlucoseReading.user_id == user_id,
                        GlucoseReading.source.in_(guard.source_values),
                        GlucoseReading.timestamp >= od,
                        GlucoseReading.timestamp <= do,
                    )
                    .order_by(GlucoseReading.timestamp.desc())
                    .limit(KONTEXT_GUARDU_MAX_BODU)
                )
                # SAVEPOINT: kdyby dotaz selhal, nesmí otrávit session
                # (create_batch pak musí uložit VŠECHNO — fail-open).
                async with self.db.begin_nested():
                    radky = (await self.db.execute(dotaz)).all()
                # Body, které telefon posílá znovu (duplicity), jsou v dávce —
                # v kontextu by se započetly dvakrát.
                kontext = [
                    _KontextovyBod(
                        value=float(r.value),
                        timestamp=_aware(r.timestamp),
                        raw_value=r.raw_value,
                    )
                    for r in radky
                    if r.idempotency_key not in klice
                ]
                vstup = [
                    _KontextovyBod(
                        value=float(it.value),
                        timestamp=_aware(it.timestamp),
                        raw_value=it.raw_value,
                    )
                    for it in davka
                ]
                vysledek = cgm_guard.evaluate_with_context(
                    guard, vstup, kontext, now=datetime.now(timezone.utc)
                )
                for i, flag in zip(pozice, vysledek):
                    flags[i] = flag
                oznaceno = sum(1 for f in vysledek if f is not None)
                if oznaceno:
                    # DK11: označení je vidět v logu serveru (bez hodnot).
                    logger.info(
                        "glucose.phone_guard_flagged",
                        user_id=user_id,
                        guard=guard.id,
                        flagged=oznaceno,
                        batch=len(davka),
                        context=len(kontext),
                    )
        except Exception as exc:  # guard NESMÍ shodit ani zdržet CGM cestu
            logger.warning(
                "glucose.phone_guard_failed",
                user_id=user_id,
                error=type(exc).__name__,
            )
            return None
        return flags if nalezeno else None

    async def create_batch(
        self,
        items: list[GlucoseReadingItem],
        user_id: int,
        quality_flags: Optional[list[Optional[str]]] = None,
        *,
        _indexy: Optional[list[int]] = None,
        _odmitnuto_predem: Optional[list[RejectedItem]] = None,
    ) -> tuple[int, int, list[RejectedItem]]:
        """
        Process batch of glucose readings with idempotency.
        Returns (accepted_count, duplicate_count, rejected_items).

        ⭐ PA-P1: ``_indexy`` = původní index každé položky v ODESLANÉM poli
        (položky odmítnuté validací v ``_odmitnuto_predem`` v ``items`` chybí);
        ``rejected_items`` se vrací seřazené podle toho indexu. Bez nich
        (serverové pollery) beze změny. ``quality_flags`` se zarovnávají
        k ``items`` (ne k odeslanému poli).

        ``quality_flags`` (CGM GUARD 2026-08): volitelný seznam příznaků kvality
        zarovnaný INDEX K INDEXU s ``items`` — plní ho serverový ingest přes
        ``services.cgm_ingest_guard``. ``None`` (default) = žádné označení,
        chování beze změny. Označení NIKDY nezpůsobí, že se hodnota neuloží —
        zapisujeme VŠECHNO, jen s poznámkou (viz docstring guardu).
        """
        accepted = 0
        duplicates = 0
        flag_updates = 0
        unknown_source = 0
        rejected: list[RejectedItem] = list(_odmitnuto_predem or ())

        for pos, item in enumerate(items):
            # PA-P1: index do ODESLANÉHO pole (kontrakt rejected_items).
            idx = _indexy[pos] if _indexy is not None else pos
            # ⭐ V5-Z2 (NEW22 + P4 c, O2): neznámý zdroj (starý most Juggluco
            # ze staré APK, překlep, cizí klient) ⇒ odmítnout JEN tuhle položku,
            # zbytek dávky se uloží. DK11: odmítnutí je vidět — WARNING v logu
            # serveru, počítadlo v odpovědi i v souhrnném logu. ⚠️ Záměrně bez
            # markeru `error=` ⇒ nejde do telemetrie chyb (stará APK se
            # zapnutým mostem by ji zaplavila každým syncem).
            # ⛔ Nic se neukládá pod neznámým zdrojem.
            if item.source not in KNOWN_GLUCOSE_SOURCES:
                unknown_source += 1
                zdroj = str(item.source)[:50]
                logger.warning(
                    "glucose.batch_item_unknown_source",
                    index=idx,
                    source=zdroj,
                    error_code=REJECT_CODE_UNKNOWN_SOURCE,
                )
                rejected.append(RejectedItem(
                    index=idx,
                    reason=f"unknown glucose source '{zdroj}'",
                    code=REJECT_CODE_UNKNOWN_SOURCE,
                    permanent=True,
                ))
                continue
            try:
                flag = (
                    quality_flags[pos]
                    if quality_flags is not None and pos < len(quality_flags)
                    else None
                )
                existing = await self.repo.get_by_idempotency_key(
                    user_id, item.idempotency_key
                )
                if existing:
                    duplicates += 1
                    # CGM GUARD 2026-08: TÉŽE hodnotu často zapíše dřív TELEFON
                    # (stejný idempotency_key) a ten guard nemá. Doplníme příznak
                    # i zpětně — jinak by označení fungovalo jen když server
                    # předběhl mobil, a příznak by byl v praxi mrtvý.
                    # POUZE DOPLNĚNÍ: existující příznak se nikdy nepřepisuje ani
                    # nemaže (informace se tím nemůže ztratit).
                    if flag is not None and existing.quality_flag is None:
                        existing.quality_flag = flag
                        flag_updates += 1
                    continue

                # AUDIT-FIX 2026-07 (kap. 4.1): SAVEPOINT per polozka —
                # repo.create() dela flush(); IntegrityError jedne polozky
                # driv otravil session (PendingRollbackError) → cely zbytek
                # batche i finalni commit() tise selhaly. Tohle je HLAVNI
                # cesta prijmu CGM z mobilu. begin_nested() omezi rollback
                # jen na vadnou polozku (stejny vzor: sync_service.push_glucose).
                async with self.db.begin_nested():
                    await self.repo.create(
                        user_id=user_id,
                        value=item.value,
                        timestamp=item.timestamp,
                        source=item.source,
                        idempotency_key=item.idempotency_key,
                        sensor_serial=item.sensor_serial,
                        raw_value=item.raw_value,
                        is_calibration=item.is_calibration,
                        quality_flag=flag,
                    )
                accepted += 1
            except Exception as exc:
                logger.warning(
                    "glucose.batch_item_failed",
                    index=idx,
                    error=str(exc),
                )
                rejected.append(RejectedItem(index=idx, reason=str(exc)))

        if accepted > 0:
            await self.audit.log(
                action="glucose.batch_created",
                user_id=user_id,
                entity_type="glucose_reading",
                new_value={"accepted": accepted, "duplicates": duplicates},
            )
        # CGM GUARD 2026-08: commitni i tehdy, když se jen doplnily příznaky
        # u duplicit (jinak by zůstala „špinavá" session bez zápisu).
        if accepted > 0 or flag_updates > 0:
            await self.db.commit()

        rejected.sort(key=lambda r: r.index)
        logger.info(
            "glucose.batch_processed",
            user_id=user_id,
            accepted=accepted,
            duplicates=duplicates,
            rejected=len(rejected),
            rejected_unknown_source=unknown_source,
            # ⭐ PA-P1 (O138 B, DK11): kolik položek odmítla validace.
            rejected_invalid=sum(1 for r in rejected if r.code in VALIDACNI_KODY),
            flag_updates=flag_updates,
        )
        return accepted, duplicates, rejected

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 1440,
        newest_first: bool = False,
    ):
        return await self.repo.list_since(
            user_id, since=since, limit=limit, newest_first=newest_first
        )

    # ── ⭐ RUN8 B11 (5. 11. 2026): úprava a smazání RUČNÍ glykémie ─────────
    #
    # Majitel 5. 11. 2026: *„udělej rovnou v run8“* (B11). Pravidla:
    #   * jen ``source == 'manual'`` (glukometr) — ⛔ CGM ze senzoru,
    #   * jen vlastní záznam (cizí = jako neexistující ⇒ 404),
    #   * smazání je MĚKKÉ (``is_deleted``) ⇒ hodnota zůstane pro audit a
    #     v2 change-feed pošle tombstone ostatním zařízením,
    #   * audit ``audit_logs`` (kdo / kdy / původní a nová hodnota),
    #   * ⛔ nic se zpětně nepřepočítává (uložené návrhy dávek, protokoly
    #     jídel). Při PŘÍŠTÍ přestavbě protokolu se smazaná hodnota ⛔
    #     nepoužije jako „glykémie před jídlem“ (K-U3-2, 9c177df0).
    #   * ⛔ výpočet dávky se tu nevolá ani nemění.

    ZDROJ_RUCNI = "manual"

    async def _rucni_podle_klice(
        self, user_id: int, klic: str
    ) -> Optional[GlucoseReading]:
        return await self.repo.get_by_idempotency_key(user_id, klic)

    async def uprav_rucni(
        self,
        user_id: int,
        klic: str,
        *,
        value: Optional[float],
        timestamp: Optional[datetime],
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> tuple[str, Optional[GlucoseReading]]:
        """Vrací (stav, řádek): ``ok`` / ``nenalezeno`` / ``neni_rucni`` /
        ``smazano``."""
        r = await self._rucni_podle_klice(user_id, klic)
        if r is None:
            return "nenalezeno", None
        if r.source != self.ZDROJ_RUCNI:
            return "neni_rucni", r
        if r.is_deleted:
            return "smazano", r
        puvodni = {"value": r.value, "timestamp": _aware(r.timestamp).isoformat()}
        if value is not None:
            r.value = float(value)
        if timestamp is not None:
            r.timestamp = timestamp
        nove = {"value": r.value, "timestamp": _aware(r.timestamp).isoformat()}
        await self.audit.log(
            action="glucose.manual_updated",
            user_id=user_id,
            entity_type="glucose_reading",
            entity_id=r.id,
            old_value=puvodni,
            new_value=nove,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.db.commit()
        await self.db.refresh(r)
        logger.info("glucose.manual_updated", user_id=user_id, reading_id=r.id)
        return "ok", r

    async def smaz_rucni(
        self,
        user_id: int,
        klic: str,
        *,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> str:
        """Vrací ``ok`` / ``uz_smazano`` / ``nenalezeno`` / ``neni_rucni``."""
        r = await self._rucni_podle_klice(user_id, klic)
        if r is None:
            return "nenalezeno"
        if r.source != self.ZDROJ_RUCNI:
            return "neni_rucni"
        if r.is_deleted:
            return "uz_smazano"
        r.is_deleted = True
        await self.audit.log(
            action="glucose.manual_deleted",
            user_id=user_id,
            entity_type="glucose_reading",
            entity_id=r.id,
            old_value={"value": r.value,
                       "timestamp": _aware(r.timestamp).isoformat()},
            new_value={"is_deleted": True},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await self.db.commit()
        logger.info("glucose.manual_deleted", user_id=user_id, reading_id=r.id)
        return "ok"
