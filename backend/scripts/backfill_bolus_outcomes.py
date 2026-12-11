"""Jednorázový backfill: dopočítat `bolus_suggestions.outcome` zpětně přes celou
historii + (volitelně) fuzzy re-link návrh↔dávka. Zvětšuje labeled dataset pro model.

═══ PROČ ═══
Outcome monitor (tasks/bolus_outcome_monitor) od C1-fixu (2026-07) počítá outcome JEN
pro návrhy s navázanou reálnou dávkou (`insulin_doses.bolus_suggestion_id`) a JEN 14 dní
zpět (MAX_LOOKBACK_DAYS). Jenže mobil ten link historicky skoro neposílá (v praxi ~0/1812),
takže drtivá většina z 169 návrhů nemá outcome — i když senzorové CGM v okně existuje.
Tenhle skript to dožene ZPĚTNĚ, bez 14denního limitu.

═══ CO DĚLÁ ═══
  Fáze 1 (RE-LINK, volitelná — jen když --relink-window-min > 0):
     Ke každému návrhu (suggested_dose>0, outcome IS NULL) BEZ navázané dávky najde
     NEJBLIŽŠÍ rapid (ne-prime) dávku v okně ±N min od času návrhu a nastaví jí
     `bolus_suggestion_id`. Předpoklad (drží u tohoto uživatele, viz dose_enrichment.py):
     „1 bolus na jídlo, pár minut od jídla" → párování časem je spolehlivé.
     ⚠️ Kotva času návrhu = `bolus_suggestions.created_at` (čas, kdy server návrh vytvořil).
        U online použití ≈ čas dávky; u offline/opožděného syncu se může lišit → drž okno úzké.

  Fáze 2 (OUTCOME): pro každý návrh s navázanou dávkou a outcome IS NULL spočítá outcome
     ze senzorového CGM v okně [dávka, +4h] — STEJNÝ výpočet jako monitor (_compute_outcome),
     jen BEZ 14denního limitu. Málo čtení (<MIN_READINGS) → přeskočí (necháno NULL).
     ⭐ C16 (2026-09-25, doplněno V1-Z): STEJNÁ kontrola pokrytí okna jako monitor —
     max. mezera mezi čteními (včetně začátku a konce okna) > MAX_MEZERA_MIN ⇒
     přeskočí (NULL). Jinak by backfill zapsal „4h outcome" z kusu okna, který
     monitor sám odmítne.

═══ BEZPEČNOST ═══
  * Default = DRY-RUN — NIC nezapíše, jen spočítá a vypíše, co by udělal.
  * Reálný zápis až s --apply. Idempotentní (přeskočí už navázané / už vyhodnocené).
  * Tenant-scoped, respektuje is_deleted / is_prime. Před --apply doporučeně ZÁLOHA DB.

    python -m scripts.backfill_bolus_outcomes                              # dry-run: jen outcome pro už navázané
    python -m scripts.backfill_bolus_outcomes --relink-window-min 20       # dry-run: + fuzzy re-link ±20 min
    python -m scripts.backfill_bolus_outcomes --relink-window-min 20 --apply  # ZAPÍŠE
    python -m scripts.backfill_bolus_outcomes --user 1 --relink-window-min 20 --apply
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import exists, select

from database import AsyncSessionLocal
from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.user import User

# Přepoužíváme výpočet i konstanty z monitoru → shodná sémantika outcome.
from tasks.bolus_outcome_monitor import (
    MAX_MEZERA_MIN,
    MIN_READINGS,
    SETTLE_HOURS,
    _compute_outcome,
    _max_mezera_min,
)


async def _relink_user(session, user_id: int, window_min: int) -> tuple[int, int]:
    """Fáze 1. Vrací (kandidátů bez dávky, nově navázáno)."""
    win = timedelta(minutes=window_min)
    # Návrhy bez navázané dávky, terapeutické, zatím bez outcome.
    sug_rows = (await session.execute(
        select(BolusSuggestion)
        .where(
            BolusSuggestion.user_id == user_id,
            BolusSuggestion.suggested_dose > 0,
            BolusSuggestion.outcome.is_(None),
            ~exists().where(InsulinDose.bolus_suggestion_id == BolusSuggestion.id),
        )
        .order_by(BolusSuggestion.created_at.asc())
    )).scalars().all()

    linked = 0
    for sug in sug_rows:
        anchor = sug.created_at
        if anchor is None:
            continue
        # Volné rapid (ne-prime) dávky v okně ±win, ještě nenavázané na žádný návrh.
        cands = (await session.execute(
            select(InsulinDose).where(
                InsulinDose.user_id == user_id,
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime == False,  # noqa: E712
                InsulinDose.insulin_type == "rapid",
                InsulinDose.bolus_suggestion_id.is_(None),
                InsulinDose.timestamp >= anchor - win,
                InsulinDose.timestamp <= anchor + win,
            )
        )).scalars().all()
        if not cands:
            continue
        # Nejbližší v čase k návrhu.
        best = min(cands, key=lambda d: abs((d.timestamp - anchor).total_seconds()))
        best.bolus_suggestion_id = sug.id
        linked += 1
        await session.flush()  # ať to Fáze 2 v téže transakci vidí
    return len(sug_rows), linked


async def _outcome_user(session, user_id: int) -> tuple[int, int]:
    """Fáze 2. Vrací (kandidátů s dávkou bez outcome, nově spočítáno)."""
    now = datetime.now(timezone.utc)
    settle_before = now - timedelta(hours=SETTLE_HOURS)

    rows = (await session.execute(
        select(BolusSuggestion, InsulinDose.timestamp)
        .join(InsulinDose, InsulinDose.bolus_suggestion_id == BolusSuggestion.id)
        .where(
            BolusSuggestion.user_id == user_id,
            InsulinDose.user_id == user_id,
            BolusSuggestion.outcome.is_(None),
            BolusSuggestion.suggested_dose > 0,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.timestamp <= settle_before,   # okno [dávka,+4h] už doběhlo
            # ⚠️ ZÁMĚRNĚ bez MAX_LOOKBACK_DAYS — to je celý smysl backfillu.
        )
        .order_by(InsulinDose.timestamp.asc())
    )).all()

    seen: set[int] = set()
    computed = 0
    candidates = 0
    for sug, dose_ts in rows:
        if sug.id in seen:
            continue
        seen.add(sug.id)
        candidates += 1
        window_end = dose_ts + timedelta(hours=SETTLE_HOURS)
        cteni = list((await session.execute(
            select(GlucoseReading.value, GlucoseReading.timestamp).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.source != "manual",
                GlucoseReading.is_calibration == False,  # noqa: E712
                GlucoseReading.is_deleted == False,  # noqa: E712
                GlucoseReading.timestamp >= dose_ts,
                GlucoseReading.timestamp <= window_end,
            ).order_by(GlucoseReading.timestamp.asc())
        )).all())
        values = [float(r[0]) for r in cteni]
        if len(values) < MIN_READINGS:
            continue  # málo CGM v okně → nechat NULL
        # ⭐ C16: díra v okně (výpadek CGM) ⇒ ❔ nevíme ⇒ NULL (jako monitor).
        if _max_mezera_min([r[1] for r in cteni], dose_ts, window_end) > MAX_MEZERA_MIN:
            continue
        sug.outcome = _compute_outcome(values, sug.current_cgm)
        sug.outcome_evaluated_at = now
        computed += 1
    return candidates, computed


async def _run(user: Optional[int], window_min: int, apply: bool) -> None:
    mode = "APPLY (zapisuje)" if apply else "DRY-RUN (nic nezapisuje)"
    print(f"[backfill bolus outcomes] režim: {mode} · relink okno: "
          f"{window_min if window_min > 0 else 'VYPNUTO'} min")

    tot_relink = tot_linked = tot_cand = tot_out = 0
    async with AsyncSessionLocal() as session:
        if user is not None:
            user_ids = [user]
        else:
            user_ids = [r[0] for r in (await session.execute(
                select(User.id).where(User.is_active == True).order_by(User.id)  # noqa: E712
            )).all()]

        for uid in user_ids:
            relink_cand = relinked = 0
            if window_min > 0:
                relink_cand, relinked = await _relink_user(session, uid, window_min)
            cand, computed = await _outcome_user(session, uid)
            tot_relink += relink_cand
            tot_linked += relinked
            tot_cand += cand
            tot_out += computed
            if relink_cand or cand:
                print(f"  user {uid:>3}: re-link {relinked}/{relink_cand} · outcome {computed}/{cand}")

        if apply:
            await session.commit()
        else:
            await session.rollback()  # dry-run: zahoď vše (i flushnuté re-linky)

    print("─" * 60)
    print(f"  Fuzzy re-link : nově navázáno {tot_linked} (z {tot_relink} nenavázaných návrhů)")
    print(f"  Outcome       : nově spočítáno {tot_out} (z {tot_cand} návrhů s dávkou bez outcome)")
    if not apply:
        print("  → DRY-RUN: NIC nezapsáno. Spusť s --apply pro skutečný zápis (nejdřív záloha DB).")


def main() -> None:
    ap = argparse.ArgumentParser(description="Backfill outcome bolus návrhů + volitelný fuzzy re-link.")
    ap.add_argument("--user", type=int, default=None, help="jen tento user_id (jinak všichni aktivní)")
    ap.add_argument("--relink-window-min", type=int, default=0,
                    help="okno pro fuzzy re-link návrh↔dávka v minutách (0 = re-link vypnutý)")
    ap.add_argument("--apply", action="store_true", help="skutečně zapiš (bez tohoto flagu jen DRY-RUN)")
    args = ap.parse_args()
    asyncio.run(_run(args.user, args.relink_window_min, args.apply))


if __name__ == "__main__":
    main()
