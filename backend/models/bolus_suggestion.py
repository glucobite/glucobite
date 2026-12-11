"""M261: BolusSuggestion — log kazdeho doporuceni kalkulatoru.

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class BolusSuggestion(Base):
    __tablename__ = "bolus_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    meal_protocol_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("meal_protocols.id", ondelete="SET NULL"))
    meal_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("meals.id", ondelete="SET NULL"))

    # Input
    current_cgm: Mapped[Optional[float]] = mapped_column(Float)
    current_iob: Mapped[Optional[float]] = mapped_column(Float)
    current_trend: Mapped[Optional[str]] = mapped_column(String(20))

    # Calculation
    midi_avg: Mapped[Optional[float]] = mapped_column(Float)
    midi_count: Mapped[Optional[int]] = mapped_column(Integer)
    correction_dose: Mapped[Optional[float]] = mapped_column(Float)
    iob_adjustment: Mapped[Optional[float]] = mapped_column(Float)
    trend_adjustment: Mapped[Optional[float]] = mapped_column(Float)

    # Output
    suggested_dose: Mapped[float] = mapped_column(Float, nullable=False)
    actual_dose: Mapped[Optional[float]] = mapped_column(Float)
    override_amount: Mapped[Optional[float]] = mapped_column(Float)
    # ⭐ M18 / Q9 B (2026-09-25, migrace 0089): „SKUTEČNĚ PODÁNO“ — suma, kterou
    # po PŘIJETÍ návrhu nahlásilo pero (NFC sken) nebo ruční zápis dávky.
    # Plní ji `confirm_suggestion` z DRUHÉHO confirmu bez revalidačních polí
    # (tak ho dnes posílá mobil), první zápis platí. ⛔ `actual_dose` = přijatý
    # PLÁN se tím nepřepisuje (AUD7-008). NULL = NEVÍME (historie, sken
    # nepřišel) — ⛔ ne „0 U“. Do výpočtu dávky ⛔ nevstupuje.
    observed_dose: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B2.1 (medicínský audit 2026-10, O7; migrace 0096): kdy uživatel
    # POPRVÉ klepl na „Ukázat spočtenou dávku (bez stropu)" u stropu
    # aktivního inzulinu (G2). Jen pro rozbory („kolikrát chtěl víc než
    # strop"); ⛔ nic dalšího neovlivní, ⛔ do výpočtu nevstupuje.
    # NULL = neklepl (nebo starší APK).
    strop_odkryt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ⭐ B3 (medicínský audit 2026-10, M-003/M-004; migrace 0098): s jakým
    # ISF a korekčním cílem návrh počítal — pro rozpad dávky v historii jídel.
    # NULL = starší návrh / hypo blok (korekce se nepočítala).
    isf_used: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    target_used: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B3 NANEČISTO: nový základ „Z historie" (medián části „jídlo" za
    # katalogovou porci, `services.historie_rozpad`). ⛔ Do dávky nevstupuje.
    midi_avg_new: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B14.2 / B14.8 (jen sloupce v migraci B3, plní se v B14): co appka
    # radila „kdy píchnout" a kontext pohybu 2 h před návrhem.
    kdy_pichnout_kod: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    kdy_pichnout_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kontext_aktivity: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # ⭐ B30.1 fáze 1 NANEČISTO (B+): dávka podle B+ vedle dnešní a použité
    # složky aktivního inzulinu. ⛔ Do dávky nevstupuje (zapnutí = O15).
    # NULL = nepočítalo se (hypo blok, bez dávky, výzva k jídlu, chyba).
    davka_bplus: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    iob_jidlo_pouzity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    iob_korekce_pouzity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B6 (medicínský audit 2026-10, M-014; migrace 0099): hodnota „Na pero",
    # kterou karta ukázala k HLAVNÍMU návrhu (zaokrouhleno na krok pera).
    # ⛔ Jen ZOBRAZENÍ — `suggested_dose` zůstává přesný; do výpočtu ⛔ nevstupuje.
    # NULL = nezobrazilo se (starší server/APK, „méně než krok", hypo blok…).
    pen_dose_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B10 (medicínský audit 2026-10, kolo 10; migrace 0100): druh návrhu —
    # 'jidlo' (návrh k jídlu, `/suggest`) | 'korekce' (kalkulačka korekce bez
    # jídla, `/korekce`, `meal_id` NULL). Výchozí 'jidlo' (server_default ⇒
    # i staré řádky). Jen pro rozbory (dotaz 6: kolik korekcí jde podle
    # appky); ⛔ do výpočtu nevstupuje.
    druh: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True, server_default="jidlo"
    )

    # Pizza
    delayed_absorption: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    # 2026-08-07 (migrace 0072): ČÍM byl příznak podložený —
    # 'declared' (řekl uživatel) / 'detected' (naměřila appka) / 'both' (shoda).
    # NULL u historických řádků se čte jako 'detected' — jiný zdroj tehdy
    # neexistoval. Bez tohohle sloupce by report sčítal jablka s hruškami.
    delayed_absorption_source: Mapped[Optional[str]] = mapped_column(String(12))
    # ⛔ Jednotky druhé dávky pocházejí VÝHRADNĚ z naměřených protokolů.
    # Ruční zadání sem nikdy nesahá — viz services/delayed_absorption.py.
    suggested_second_dose: Mapped[Optional[float]] = mapped_column(Float)
    suggested_second_delay_min: Mapped[Optional[int]] = mapped_column(Integer)
    actual_second_dose: Mapped[Optional[float]] = mapped_column(Float)

    # Metadata
    confidence: Mapped[Optional[str]] = mapped_column(String(20))
    guardrails_triggered: Mapped[Optional[list]] = mapped_column(JSONB, server_default="[]")

    # F1 (2026-07): post-dose outcome evaluace. Background task (jiný task) zhodnotí
    # CGM v okně [dávka, +4h] a zapíše sem {min_cgm, hypo, tir, end_cgm, delta} +
    # kdy proběhlo (outcome_evaluated_at). Tady jen sloupce, ať je kam zapsat.
    outcome: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    outcome_evaluated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
