"""
Async cleanup tasks run by scripts/cleanup.sh every Sunday at 04:00.

Can also be invoked manually:
    docker exec glucobite python -c "
    import asyncio; from cleanup_tasks import cleanup_all; asyncio.run(cleanup_all())"

⭐ OPRAVENO 2026-09-17 — TENHLE DOCSTRING LHAL O VLASTNÍM KÓDU.

Stálo tu, že `scripts/cleanup.sh` volá jen `cleanup_deleted_events`
a `cleanup_expired_tokens` a že zbytek se v produkci nespouští (AUD8-M4-005).
⛔ To přestalo platit **26. 8. 2026**, kdy se skript přepsal na `cleanup_all()`.
Od té doby běží v produkci **všech osm** úklidů (od V5-Z2, 26. 9. 2026, devět — přibylo
dočištění zbytků po výmazu `cleanup_erasure_leftovers`) — text tu zůstal dalších
tři týdny a tvrdil o produkci pravý opak toho, co dělá.

⭐ PRAVIDLO: *když opravuješ spouštěč, oprav i větu, která o spouštěči mluví.*
Nepravdivý komentář je horší než žádný — čte se jako doklad a člověk podle něj
přestane hledat. (Táž třída jako „test, který chrání mrtvou větev".)

⛔ Kdo sem přidá další úklid: přidej ho do `cleanup_all()` a ⛔ NIKAM JINAM —
`cleanup.sh` je záměrně hloupý a volá jedinou funkci, aby na nic nešlo
zapomenout.

⚠️ KADENCE: cron je `0 4 * * 0`, tedy **jednou týdně** (neděle 4:00).
⇒ Řádek s retencí „30 dní" reálně žije až **37 dní**. To je vlastnost, ⛔ ne
porucha — ale ⚖️ kdekoli slibujeme lhůtu navenek (souhlas, podklad pro
právničku), musí se tím počítat. 📌 Úkol #107.

🧹 Že úklid opravdu proběhl, dokládá potvrzenka `data/cleanup_status.json`
(`scripts/cleanup.sh:70-83`); čte ji dohled na `/system`, práh
`policy.CLEANUP_STALE_AFTER_HOURS` (180 h = týden + 12 h odklad).

Ruční spuštění samotného auditu růstu:

    docker exec glucobite python -c "
    import asyncio; from cleanup_tasks import audit_glucose_readings_growth
    print(asyncio.run(audit_glucose_readings_growth()))"
"""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, text, update

from database import AsyncSessionLocal, wait_for_db
from models.app_error_log import AppErrorLog
from models.app_event_log import AppEventLog
from models.meal_event import MealEvent
from models.notification_log import NotificationLog
from models.refresh_token import RefreshToken
from utils.logging import get_logger, setup_logging

logger = get_logger(__name__)

# S-04 (AUDIT-CODEX-3 2026-07): retention pro vysokoobjemový app_event_log
# (F4 = „logovat všechno", tabulka jinak roste donekonečna). Konfigurovatelné
# TADY (jediné místo). Maže se podle created_at (kdy event dorazil na server —
# server-autoritativní), záměrně NE podle event_ts (klientský čas může být
# rozbitý → data by se smazala hned, nebo nikdy). Delete kryje index
# ix_app_event_log_created_at (migrace 0049).
APP_EVENT_LOG_RETENTION_DAYS = 90

# app_error_log (0065) — diagnostická telemetrie chyb. KRATŠÍ okno než u
# app_event_log: chyba má provozní hodnotu dny až týdny („co rozbila poslední
# verze APK"), pak je to balast. Zároveň je to opt-in sběr → čím kratší
# retence, tím menší expozice. Maže se podle created_at (server-autoritativní).
APP_ERROR_LOG_RETENTION_DAYS = 30

# ── notification_log (0063) — DVOUSTUPŇOVÁ retence ───────────────────────────
# Zadání majitele je „ukládáme VŠE", protože je to podklad pro AI model
# i pro klinickou studii. Zároveň od 0063 držíme volný TEXT notifikace, což je
# PHI. Kompromis:
#   1) po NOTIFICATION_TEXT_RETENTION_DAYS se vynuluje jen `title`/`body`
#      (text má hodnotu hlavně pro uživatele „co mi appka poslala"; po roce už
#      ne). Typovaný signál (type/cgm_value/trend/predicted/threshold/extra/
#      outcome), ze kterého se učí model a který jde do studie, ZŮSTÁVÁ.
#   2) mazání CELÝCH řádků je VYPNUTÉ (0 = off) — typovaný řádek je pár desítek
#      bajtů a je to evidence. Kdyby se v budoucnu zapnulo, stačí sem dát počet
#      dní; delete kryje ix_notification_log_created_at (migrace 0063).
NOTIFICATION_TEXT_RETENTION_DAYS = 365
NOTIFICATION_LOG_RETENTION_DAYS = 0  # 0 = nikdy nemazat celé řádky

# ── garmin_realtime_readings (AUD8-028) — retence raw per-minute dat ─────────
# CIQ widget pushuje vzorek každou minutu → ~525 tis. řádků/rok/uživatele.
# Denní rollup (garmin_daily_data) je trvalý, takže raw je po retenčním okně
# jen balast v DB i v zálohách. Mazání je FAIL-SAFE: smaže se jen řádek, jehož
# pražský den UŽ MÁ rollup v garmin_daily_data (viz WHERE EXISTS níže) — nikdy
# nezahodíme data, která ještě nikdo neagregoval.
GARMIN_REALTIME_RETENTION_DAYS = 365

# ── garmin_ciq_samples (widget v2, migrace 0075) — retence dávkového ingestu ─
# Widget v2 posílá VŠECHNY vzorky ze `SensorHistory`, ne jen jednu hodnotu za
# 5 minut — objem je tedy řádově vyšší než u `garmin_realtime_readings`
# (~1 vzorek/min × počet metrik ≈ 2 mil. řádků/rok/uživatele).
# Stejné okno jako u realtime dat, ať se retenční politika nerozjede na dvě.
#
# ⚠️ FAIL-SAFE ROZDÍL PROTI `garmin_realtime_readings`: tam se maže jen den,
# který UŽ MÁ denní rollup. Tady žádný rollup neexistuje (tahle tabulka je
# surová řada pro model), takže se maže rovnou podle stáří. Čtyři metriky,
# na kterých visí dashboard a report, jsou navíc ZRCADLENÉ do
# `garmin_realtime_readings` a chrání je její vlastní, přísnější pravidlo.
GARMIN_CIQ_SAMPLES_RETENTION_DAYS = 365

# ═══════════════════════════════════════════════════════════════════════════
#  glucose_readings (B5, 2026-08) — ⛔ ZÁMĚRNĚ ŽÁDNÁ RETENCE, JEN MĚŘENÍ
# ═══════════════════════════════════════════════════════════════════════════
#
# ROZHODNUTÍ: glykémie se NEMAŽOU. Ani po roce, ani po pěti. Tenhle modul o nich
# jen sbírá čísla a hlásí růst. Proč (v tomhle pořadí důležitosti):
#
#   1. Je to PRIMÁRNÍ ZDRAVOTNÍ DOKUMENTACE pacienta, ne telemetrie. Smazání je
#      nevratná ztráta zdravotní historie — to je něco úplně jiného než smazat
#      `app_event_log`.
#   2. Je to TRÉNOVACÍ DATASET pro vlastní model („severka"). Modely A/B/C stojí
#      právě na téhle tabulce. Mazat staré řádky = mazat dataset, který se
#      nedá získat zpátky ani penězi.
#   3. Report umí ROČNÍ pohledy a `report_snapshots` porovnávají období
#      (`get_historical_trend` sahá 12 měsíců zpět). Krátká retence by je tiše
#      rozbila — čísla by nezmizela, jen by začala lhát.
#
# A KDY BY TO TEDY BYL PROBLÉM? (výpočet, ne dojem — stav 8/2026)
# ---------------------------------------------------------------
# Přírůstek: Libre ~1 440 řádků/den + Dexcom ~288 → ~1 700 řádků/den/uživatele.
#   Kontrola proti realitě: pozorovaných ~150 000 řádků za ~3 měsíce jednoho
#   uživatele = ~1 670/den. Sedí.
#
# Velikost jednoho řádku NA DISKU (PostgreSQL 15, tahle konkrétní tabulka):
#   * heap    ~165 B  (23 B hlavička řádku + ~137 B sloupců včetně zarovnání
#                      + 4 B ukazatel na stránce)
#   * indexy  ~210 B  v ŠESTI strukturách: PK(id), (user_id), (timestamp),
#                      (user_id,timestamp), UNIQUE(user_id,idempotency_key)
#                      ≈ 67 B = nejdražší, a (user_id,change_txid,change_seq)
#   → ~375 B/řádek celkem. ⚠️ INDEXY STOJÍ VÍC NEŽ SAMOTNÁ DATA. Kdyby někdy
#     bylo potřeba ušetřit místo, levnější a bezpečnější než mazat řádky je
#     zrušit redundantní index (`ix_glucose_readings_user_id` je prefixem
#     `ix_glucose_readings_user_timestamp`).
#
# Z toho:
#   1 uživatel  = 1 700 × 375 B ≈ 640 kB/den  ≈ 0,23 GB/rok
#   15 uživatelů (pilotní studie)              ≈ 3,5 GB/rok v DB
#
# ZÁLOHY JSOU VĚTŠÍ POLOŽKA NEŽ DB. `scripts/backup.sh` drží 30 denních
# + 12 týdenních + 12 měsíčních = **54 plných dumpů**. Komprimovaný pg_dump
# vychází na ~28 B/řádek, takže 15 uživatelů za rok (~9,3 mil. řádků) = ~0,26 GB
# na dump → ~14 GB jen v zálohách. Tedy ~4× víc než samotná tabulka.
#
# Součet ≈ 17,5 GB/rok při 15 uživatelích (3,5 DB + 14 zálohy). Když si na NUC
# vyhradíme 100 GB, dojde to zhruba za **5–6 let**; při 50 uživatelích za ~1,7
# roku. Do té doby narazíme na něco jiného (doba `restore`, doba renderu
# reportu), ne na disk.
#
# ZÁVĚR: mazání glykémií neřeší problém, který dnes existuje, a řeší ho tím
# nejdražším možným způsobem. Levnější páky, které NIC neztratí, v pořadí:
#   (a) zkrátit rotaci záloh / posunout staré dumpy offsite  → ušetří ~80 %,
#   (b) zrušit redundantní index                             → ušetří ~6 %,
#   (c) downsampling starých dat (např. > 2 roky → 1/15 min) → ušetří ~90 %,
#       ALE zahazuje přesně tu jemnou strukturu (MAGE/CONGA/rychlost změny),
#       na které stojí model → NEDĚLAT dřív, než bude model hotový a bude
#       jasné, co potřebuje.
#
# CO SE UŽ MAZAT UMÍ (a proč se to sem nemá duplikovat):
#   * SMAZANÝ ÚČET — `services/data_subject_service.py` (`OWNED_TABLES` má
#     `glucose_readings` na řádku s `GlucoseReading`, `hard_delete()` maže přes
#     registr v jedné transakci). GDPR cesta je funkční a je to JEDINÉ místo
#     v produkčním kódu, kde se glykémie fyzicky mažou. Ověřeno: nikde jinde
#     v `backend/` neexistuje `delete(GlucoseReading)` mimo testy.
#   * SOFT-DELETE — sloupec `is_deleted` existuje a report i statistiky ho
#     filtrují (`CGM_SENSOR_ONLY`). Hard-delete těchhle řádků se ZÁMĚRNĚ nedělá:
#     jsou to tombstony v2 change-feedu (`models/change_seq.py`); kdyby řádek
#     fyzicky zmizel, klient, který ještě nesynchronizoval, by se o smazání
#     nikdy nedozvěděl a nechal si hodnotu navždy v lokální DB.
#
# ⛔ TENHLE MODUL NEMÁ ŽÁDNOU DELETE CESTU NA `glucose_readings`. Není to
#    opomenutí, je to pojistka — viz `audit_glucose_readings_growth`.
GLUCOSE_READINGS_RETENTION_DAYS = 0  # 0 = NEMAZAT. Viz blok výše.

#: Kdy začít v logu křičet. ~20 mil. řádků ≈ 7,5 GB v tabulce ≈ 32 uživatelů
#: po roce — to je bod, kdy má smysl rozhodovat, ne kdy hoří.
GLUCOSE_GROWTH_WARN_ROWS = 20_000_000
GLUCOSE_GROWTH_WARN_BYTES = 20 * 1024 ** 3  # 20 GB včetně indexů

#: Horizonty, pro které audit hlásí „kolik by hypotetická retence smazala".
#: Číslo se jen POČÍTÁ a LOGUJE — nic se podle něj nemaže.
GLUCOSE_RETENTION_PREVIEW_DAYS = (365, 730, 1095)

# SQL držíme jako konstanty, ať se dají otestovat i bez běžící DB (stejný vzor
# jako GARMIN_REALTIME_CLEANUP_SQL výše). Vše je JEN ČTENÍ.
#
# Jeden průchod tabulkou, všechny počty přes FILTER — týdenní běh, takže i při
# desítkách milionů řádků jde o sekundy jednou za sedm dní.
GLUCOSE_GROWTH_COUNTS_SQL = """
SELECT
    count(*)                                                        AS total_rows,
    min(timestamp)                                                  AS oldest_ts,
    max(timestamp)                                                  AS newest_ts,
    count(*) FILTER (WHERE timestamp >= now() - interval '7 days')  AS rows_7d,
    count(*) FILTER (WHERE timestamp >= now() - interval '30 days') AS rows_30d,
    count(*) FILTER (WHERE is_deleted)                              AS soft_deleted,
    count(*) FILTER (WHERE source = 'mock')                         AS mock_rows,
    count(*) FILTER (WHERE is_calibration)                          AS calibration_rows,
    count(DISTINCT user_id)                                         AS users
FROM glucose_readings
"""

#: Skutečná velikost na disku VČETNĚ indexů a TOAST. `pg_total_relation_size`
#: je jediné číslo, které odpovídá tomu, co ubývá z disku NUC.
GLUCOSE_GROWTH_SIZE_SQL = """
SELECT
    pg_total_relation_size('glucose_readings') AS total_bytes,
    pg_relation_size('glucose_readings')       AS heap_bytes,
    pg_indexes_size('glucose_readings')        AS index_bytes
"""

#: Náhled „co by smazala retence N dní" — POUZE count, žádné DELETE.
GLUCOSE_RETENTION_PREVIEW_SQL = (
    "SELECT count(*) FROM glucose_readings "
    "WHERE timestamp < now() - make_interval(days => :days)"
)


async def cleanup_deleted_events(days: int = 90) -> None:
    """
    Hard-delete soft-deleted meal events older than `days` days.
    Soft-deleted events are safe to purge once past the retention window.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(MealEvent).where(
                MealEvent.deleted_at.is_not(None),
                MealEvent.deleted_at < cutoff,
            )
        )
        await db.commit()
        count = result.rowcount
    logger.info("cleanup.deleted_events", count=count, cutoff_days=days)


async def cleanup_expired_tokens(days_grace: int = 7) -> None:
    """
    Hard-delete expired refresh tokens (+ grace period).
    Grace period keeps recently-expired tokens for audit purposes.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_grace)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(RefreshToken).where(RefreshToken.expires_at < cutoff)
        )
        await db.commit()
        count = result.rowcount
    logger.info("cleanup.expired_tokens", count=count, grace_days=days_grace)


async def cleanup_app_event_log(
    days: int = APP_EVENT_LOG_RETENTION_DAYS,
) -> None:
    """
    S-04: Hard-delete app_event_log rows older than `days` days (retention).

    app_event_log je catch-all telemetrie z mobilu (F4) — po retention okně už
    nemá provozní hodnotu a jen nafukuje DB/backupy. Payloady jsou v DB šifrované
    (D-02), delete je maže i s obálkou. Mazání jde podle created_at (server čas),
    viz komentář u APP_EVENT_LOG_RETENTION_DAYS.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(AppEventLog).where(AppEventLog.created_at < cutoff)
        )
        await db.commit()
        count = result.rowcount
    logger.info("cleanup.app_event_log", count=count, cutoff_days=days)


async def cleanup_app_error_log(
    days: int = APP_ERROR_LOG_RETENTION_DAYS,
) -> None:
    """Retence `app_error_log` (0065, diagnostická telemetrie chyb).

    Kratší okno než u app_event_log: provozní chyba má hodnotu dny až týdny
    („co rozbila poslední verze APK"), pak je to jen balast v DB i v zálohách.
    Volný text v `detail` je šifrovaný (D-02), delete ho maže i s obálkou.
    Mazání podle created_at (serverový čas příjmu) — klientský `occurred_at`
    může být rozbitý, viz komentář u APP_EVENT_LOG_RETENTION_DAYS. Delete kryje
    index ix_app_error_log_created_at (migrace 0065).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(AppErrorLog).where(AppErrorLog.created_at < cutoff)
        )
        await db.commit()
        count = result.rowcount
    logger.info("cleanup.app_error_log", count=count, cutoff_days=days)


async def cleanup_notification_log(
    text_days: int = NOTIFICATION_TEXT_RETENTION_DAYS,
    delete_days: int = NOTIFICATION_LOG_RETENTION_DAYS,
) -> dict:
    """0063: dvoustupňová retence `notification_log`.

    1) `text_days` → vynuluje `title`/`body` u starších řádků (scrub PHI textu).
       Typovaný signál pro model/studii zůstává.
    2) `delete_days` > 0 → smaže celé staré řádky. Default 0 = VYPNUTO
       (majitel: „ukládáme VŠE").

    Obojí jede podle `created_at` (serverový čas příjmu) — stejně jako
    app_event_log a ze stejného důvodu (klientský `fired_at` může být rozbitý).
    """
    scrubbed = 0
    deleted = 0
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        if text_days and text_days > 0:
            cutoff = now - timedelta(days=text_days)
            result = await db.execute(
                update(NotificationLog)
                .where(
                    NotificationLog.created_at < cutoff,
                    (NotificationLog.title.is_not(None))
                    | (NotificationLog.body.is_not(None)),
                )
                .values(title=None, body=None)
            )
            scrubbed = result.rowcount or 0
        if delete_days and delete_days > 0:
            cutoff = now - timedelta(days=delete_days)
            result = await db.execute(
                delete(NotificationLog).where(NotificationLog.created_at < cutoff)
            )
            deleted = result.rowcount or 0
        await db.commit()
    logger.info(
        "cleanup.notification_log",
        text_scrubbed=scrubbed,
        rows_deleted=deleted,
        text_days=text_days,
        delete_days=delete_days,
    )
    return {"text_scrubbed": scrubbed, "rows_deleted": deleted}


# SQL držíme jako konstantu, ať se dá otestovat i bez běžící DB.
#
# TZ-PACIENT (2026-09-23): den se láme v zóně PACIENTA (`:tz` = IANA název),
# ⛔ už ne natvrdo v Praze. ⚠️ SVÁZANÁ DVOJICE s agregací
# (`services/garmin_service.AGG_LOCAL_DAY_SQL`): cleanup maže syrová data
# JEN tam, kde už existuje rollup se STEJNÝM klíčem dne. Kdyby se výrazy
# rozešly, smaže se, co se ještě nespočítalo — proto je výraz níž
# znak po znaku týž jako `AGG_LOCAL_DAY_SQL` (jen s aliasem `r.`; test
# `test_garmin_agregace_zona_pacienta_2026_09_23.py` to hlídá — ⛔ import
# `garmin_service` sem netahám, vlekl by `garminconnect`) a jede se
# PER UŽIVATEL se zónou z téhož `resolve_patient_zones`. Fail-safe: bez
# zóny ⇒ 'Europe/Prague' ⇒ SQL bit-identické s původním.
GARMIN_REALTIME_CLEANUP_SQL = (
    "DELETE FROM garmin_realtime_readings r "
    "WHERE r.user_id = :uid AND r.timestamp < :cutoff "
    # FAIL-SAFE: maž jen dny, které už mají denní rollup — jinak by cleanup
    # smazal data, která agregace (watermark) ještě nestihla zpracovat.
    "  AND EXISTS ("
    "    SELECT 1 FROM garmin_daily_data d "
    "    WHERE d.user_id = r.user_id "
    "      AND d.date = (timezone(CAST(:tz AS text), r.timestamp))::date"
    "  )"
)

# Kdo má vůbec co mazat (jen ti se syrovými řádky za hranicí retence).
GARMIN_REALTIME_CLEANUP_USERS_SQL = (
    "SELECT DISTINCT user_id FROM garmin_realtime_readings "
    "WHERE timestamp < :cutoff"
)


async def cleanup_garmin_realtime_readings(
    days: int = GARMIN_REALTIME_RETENTION_DAYS,
) -> int:
    """AUD8-028: retence/downsample raw CIQ dat.

    Smaže per-minutové `garmin_realtime_readings` starší než `days` dní, ALE
    jen pro (uživatel, lokální den PACIENTA), který už má řádek
    v `garmin_daily_data` — ten je trvalý downsample. Když agregace
    z jakéhokoli důvodu neproběhla, raw se NESMAŽE a příští běh to dožene.

    TZ-PACIENT (2026-09-23): zóna per uživatel (`user_profiles.timezone`,
    fail-safe Praha) — TÁŽ, kterou používá agregace. Viz komentář u SQL.
    """
    if not days or days <= 0:
        logger.info("cleanup.garmin_realtime.disabled")
        return 0
    from services.patient_ops_service import (  # lazy: modul dohledu
        TZ_SOURCE_FALLBACK,
        resolve_patient_zones,
    )

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    count = 0
    fallback_users = 0
    async with AsyncSessionLocal() as db:
        users = [
            row[0]
            for row in (
                await db.execute(
                    text(GARMIN_REALTIME_CLEANUP_USERS_SQL), {"cutoff": cutoff}
                )
            ).all()
        ]
        zones = await resolve_patient_zones(
            db, users, purpose="retence syrových dat Garminu"
        )
        for uid in users:
            tz, tz_source = zones[uid]
            if tz_source == TZ_SOURCE_FALLBACK:
                fallback_users += 1
            result = await db.execute(
                text(GARMIN_REALTIME_CLEANUP_SQL),
                {"uid": uid, "cutoff": cutoff, "tz": tz.key},
            )
            count += result.rowcount or 0
        await db.commit()
    logger.info(
        "cleanup.garmin_realtime",
        count=count,
        cutoff_days=days,
        users=len(users),
        tz_fallback_prague_users=fallback_users,
    )
    return count


# SQL jako konstanta, ať se dá otestovat i bez běžící DB (stejný vzor výše).
GARMIN_CIQ_SAMPLES_CLEANUP_SQL = (
    "DELETE FROM garmin_ciq_samples WHERE timestamp < :cutoff"
)


async def cleanup_garmin_ciq_samples(
    days: int = GARMIN_CIQ_SAMPLES_RETENTION_DAYS,
) -> int:
    """Retence surových vzorků z widgetu v2 (migrace 0075).

    Maže ``garmin_ciq_samples`` starší než `days` dní. Bez rollup-guardu, na
    rozdíl od `cleanup_garmin_realtime_readings` — tahle tabulka žádnou denní
    agregaci nemá (je to surová řada pro model) a čtyři metriky, na kterých
    visí dashboard a doktorský report, jsou zrcadlené v
    `garmin_realtime_readings`, kde je vlastní, přísnější pravidlo.

    ⚠️ Stejně jako ostatní úlohy v tomhle souboru **ji cron dnes nevolá**
    (`scripts/cleanup.sh` spouští jen `cleanup_deleted_events` a
    `cleanup_expired_tokens`) — viz otevřené AUD8-M4-005.
    """
    if not days or days <= 0:
        logger.info("cleanup.garmin_ciq_samples.disabled")
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            text(GARMIN_CIQ_SAMPLES_CLEANUP_SQL), {"cutoff": cutoff}
        )
        await db.commit()
        count = result.rowcount or 0
    logger.info("cleanup.garmin_ciq_samples", count=count, cutoff_days=days)
    return count


async def audit_glucose_readings_growth(*, dry_run: bool = True) -> dict:
    """B5: ZMĚŘ růst `glucose_readings` a nahlas ho. **Nikdy nic nemaže.**

    Tohle je celý výsledek úlohy „retence glykémií": nejbezpečnější varianta je
    nemazat nic a místo toho růst sledovat, aby rozhodnutí padlo z čísel a ne až
    z „došlo místo". Zdůvodnění včetně výpočtu je v komentáři u
    :data:`GLUCOSE_READINGS_RETENTION_DAYS`.

    Co se loguje (``cleanup.glucose_growth``):
      * kolik řádků tabulka má a kolik zabírá NA DISKU včetně indexů,
      * kolik řádků přibylo za 7 a 30 dní → přírůstek/den a projekce na rok,
      * kolik z toho je balast (soft-delete, `mock`, kalibrace),
      * **kolik řádků by smazala hypotetická retence** pro každý horizont
        z :data:`GLUCOSE_RETENTION_PREVIEW_DAYS` — tzn. „co by se smazalo" je
        vidět v logu dřív, než někdo vůbec začne uvažovat o mazání,
      * varování, když se překročí :data:`GLUCOSE_GROWTH_WARN_ROWS` /
        :data:`GLUCOSE_GROWTH_WARN_BYTES`.

    ⛔ ``dry_run=False`` je **záměrně nepodporované** a skončí ``RuntimeError``.
    Funkce žádnou DELETE větev neobsahuje; ten parametr tu je proto, aby bylo
    z volání na první pohled vidět, že jde o čtení, a aby případný budoucí
    „jen to přepnu" narazil na výjimku místo na smazaná zdravotní data.

    Přírůstek se počítá podle ``timestamp`` (kdy byla glykémie NAMĚŘENA), ne
    podle ``created_at`` — na `created_at` není index, takže by to byl další
    plný průchod, a u CGM je rozdíl mezi naměřením a uložením minuty.
    ⚠️ Jednorázový import historie (backfill) tím čísla za posledních 7/30 dní
    NEnafoukne, ale zvedne `total_rows` — když ta dvě čísla nesedí, koukni na
    backfill, ne na provoz.
    """
    if not dry_run:
        raise RuntimeError(
            "audit_glucose_readings_growth je JEN měření. Retence glykémií "
            "neexistuje a nemá vzniknout bez rozhodnutí popsaného u "
            "GLUCOSE_READINGS_RETENTION_DAYS (zdravotní dokumentace + trénovací "
            "dataset modelu + roční pohledy reportu)."
        )

    out: dict = {"dry_run": True, "retention_days": GLUCOSE_READINGS_RETENTION_DAYS}
    async with AsyncSessionLocal() as db:
        row = (await db.execute(text(GLUCOSE_GROWTH_COUNTS_SQL))).mappings().first()
        out.update({k: v for k, v in dict(row or {}).items()})

        try:
            size = (await db.execute(text(GLUCOSE_GROWTH_SIZE_SQL))).mappings().first()
            out.update({k: int(v) for k, v in dict(size or {}).items()})
        except Exception:
            # Nesmí shodit celý cleanup kvůli diagnostice (jiný dialekt v testu,
            # chybějící práva). Velikost je „nice to have", počty jsou jádro.
            logger.warning("cleanup.glucose_growth.size_unavailable", exc_info=True)

        # „Co by smazala retence N dní" — POUZE count.
        preview: dict[str, int] = {}
        for days in GLUCOSE_RETENTION_PREVIEW_DAYS:
            res = await db.execute(
                text(GLUCOSE_RETENTION_PREVIEW_SQL), {"days": days})
            preview[f"older_than_{days}d"] = int(res.scalar() or 0)
        out["would_delete_if_retention"] = preview

    total_rows = int(out.get("total_rows") or 0)
    rows_30d = int(out.get("rows_30d") or 0)
    total_bytes = int(out.get("total_bytes") or 0)

    # Přírůstek beru z 30denního okna (7denní je moc citlivé na výpadek senzoru).
    rows_per_day = round(rows_30d / 30.0, 1)
    out["rows_per_day"] = rows_per_day
    if total_rows > 0 and total_bytes > 0:
        bytes_per_row = total_bytes / total_rows
        out["bytes_per_row"] = round(bytes_per_row, 1)
        # Projekce = dnešní tempo × 365. Záměrně lineární: CGM kadence je
        # konstantní, růst je daný počtem uživatelů, ne časem.
        out["projected_bytes_per_year"] = int(rows_per_day * 365 * bytes_per_row)

    over_rows = total_rows >= GLUCOSE_GROWTH_WARN_ROWS
    over_bytes = total_bytes >= GLUCOSE_GROWTH_WARN_BYTES
    log = logger.warning if (over_rows or over_bytes) else logger.info
    log(
        "cleanup.glucose_growth",
        deleted=0,  # pozitivní detekce: „nic jsme nesmazali" musí být v logu vidět
        total_rows=total_rows,
        rows_per_day=rows_per_day,
        total_bytes=total_bytes,
        index_bytes=out.get("index_bytes"),
        users=out.get("users"),
        soft_deleted=out.get("soft_deleted"),
        mock_rows=out.get("mock_rows"),
        would_delete_if_retention=out.get("would_delete_if_retention"),
        over_threshold=bool(over_rows or over_bytes),
    )
    return out


async def cleanup_erasure_leftovers() -> dict:
    """⭐ V5-Z2 (V5-B Předat 2, SECOPS03/SECOPS05): dočištění zbytků po výmazu.

    1. ``data_subject_service.uklid_kose(db)`` — soubory smazaných účtů, které
       se při smazání nepovedlo odstranit (leží v ``<upload_dir>/.trash``).
       ⛔ Jen účty, které už v ``users`` nejsou, a položky starší než 24 h
       (V5-OPRAVY L2); koš živého účtu zůstane a hlásí se ERRORem.
    2. ``training_suppression.opakuj_nedokonceny_vymaz(db)`` + **commit** —
       de-id artefakty AKTIVNĚ potlačených subjektů, jejichž výmaz dřív selhal
       (funkce sama necommituje — bez commitu by se ``deleted_at`` zahodil).

    Bez tohohle by zbytky čekaly na další odvolání nebo přehrání deníku.
    DK11: selhání se hlásí ``logger.exception`` (ERROR ⇒ telemetrie dohledu)
    a ⛔ neshodí zbytek úklidu; zbytek, který smazat nejde, hlásí volané
    funkce samy ERRORem (``account.files_cleanup_pending``,
    ``training.artifacts_purge_incomplete``). Bezpečné opakovat.
    """
    from services import data_subject_service, training_suppression

    out: dict = {}
    # ⭐ V5-OPRAVY L2: koš potřebuje DB (maže jen položky účtů, které už
    # v `users` nejsou). DB nedostupná ⇒ výjimka ⇒ nesmaže se NIC.
    try:
        async with AsyncSessionLocal() as db:
            out["kos"] = await data_subject_service.uklid_kose(db)
    except Exception:
        logger.exception("cleanup.erasure_trash_failed")
    try:
        async with AsyncSessionLocal() as db:
            out["artefakty"] = await training_suppression.opakuj_nedokonceny_vymaz(db)
            await db.commit()
    except Exception:
        logger.exception("cleanup.erasure_artifacts_failed")
    kos = out.get("kos") or {}
    art = out.get("artefakty") or {}
    logger.info(
        "cleanup.erasure_leftovers",
        smazano=kos.get("smazano"),
        zbylo=kos.get("zbylo"),
        # ⭐ U7-5 (15. 10. 2026): nečitelný kořen koše (B8-SOUBORY) — dřív jen
        # ERROR přímo v `uklid_kose`; teď i v souhrnném info řádku úklidu.
        kos_neoveren=kos.get("kos_neoveren"),
        purged=art.get("purged"),
        failed=art.get("failed"),
    )
    return out


async def cleanup_all() -> None:
    """Run all cleanup tasks. Called by cleanup.sh."""
    await cleanup_deleted_events()
    await cleanup_expired_tokens()
    await cleanup_app_event_log()  # S-04 retention (AUDIT-CODEX-3 2026-07)
    await cleanup_app_error_log()  # 0065 — retence diagnostiky chyb (30 dní)
    await cleanup_notification_log()  # 0063 — scrub textu notifikací
    await cleanup_garmin_realtime_readings()  # AUD8-028 — retence raw CIQ dat
    await cleanup_garmin_ciq_samples()  # 0075 — retence dávkového ingestu v2
    # B5 — glykémie se NEMAŽOU, jen se měří růst (viz docstring funkce). Chyba
    # diagnostiky nesmí shodit ostatní úklid, který skutečně něco dělá.
    try:
        await audit_glucose_readings_growth()
    except Exception:
        logger.exception("cleanup.glucose_growth selhalo — ostatni uklid probehl")
    # V5-Z2 (V5-B Předat 2): koš smazaných účtů + nedokončený výmaz de-id
    # artefaktů. Chyby chytá funkce sama (⛔ neshodí zbytek úklidu).
    await cleanup_erasure_leftovers()
    logger.info("cleanup.all_done")


if __name__ == "__main__":
    setup_logging(debug=True)

    async def main() -> None:
        await wait_for_db()
        await cleanup_all()

    asyncio.run(main())
