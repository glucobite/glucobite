"""Model A SHADOW predictions — izolovaný sběr predikce↔realita (jen user_id=1).

SHADOW deployment „Modelu A": model počítá CGM(t+30), uživateli se NIC neukazuje,
jen se loguje „predikoval jsem X → realita byla Y". Tahle tabulka je JEDINÝ nový
perzistentní artefakt celého subsystému; existující tabulky ani klinická cesta
(bolus/IOB/notifikace/alerty) se nemění.

Životní cyklus řádku:
1. ``run_shadow_cycle`` INSERTne řádek v okamžiku ``decision_at`` (= timestamp nové
   CGM hodnoty): ``predicted_value``/interval z modelu (nebo NULL + ``status=
   'unavailable'`` když model abstains / není nasazen). ``target_at = decision_at
   + 30 min``. ``actual_*`` zůstává NULL.
2. ``run_actual_fill`` po ``target_at`` doplní ``actual_cgm`` (přes STEJNÝ
   ``CgmDataContract.construct_label`` jako trénink → bit-identická realita) a
   ``actual_filled_at``. Když label nikdy nedorazí (>24 h) → terminálně
   ``actual_filled_at=now()``, ``actual_cgm=NULL`` + do ``reason`` „no_label".

Indexy (write-path je horký → držíme minimum):
* UNIQUE ``(user_id, decision_at, sensor_source)`` — idempotence INSERTu (kolizi
  spolkne ON CONFLICT DO NOTHING). ``sensor_source`` je v klíči od migrace 0073:
  dva CGM zdroje běžící současně se pravidelně trefí do stejné vteřiny a starý
  klíč ``(user_id, decision_at)`` druhý řádek TIŠE zahazoval. Pořadí sloupců je
  zvolené tak, aby prefix ``(user_id, decision_at)`` dál obsluhoval read/view
  dotaz routeru (equality user_id + range/order decision_at) → samostatný
  ne-unikátní ``(user_id, decision_at)`` index by byl redundantní (nevytváříme).
* PARTIAL ``(user_id, target_at) WHERE actual_filled_at IS NULL`` — actual-fill
  job čte jen nedoplněné řádky.

Revize viz migrations/versions/0055_model_a_shadow.py (vznik) a
0073_model_a_shadow_unique_per_source.py (unikát per zdroj) a
0094_model_shadow_anchor.py (kotva rozhodnutí, INT06).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ModelAShadowPrediction(Base):
    __tablename__ = "model_a_shadow_predictions"
    __table_args__ = (
        # Idempotence: jeden shadow řádek na (uživatel, decision_at, ZDROJ).
        # Zdroj v klíči od 0073 — bez něj se druhý CGM zdroj se stejným
        # timestampem tiše zahodil přes ON CONFLICT DO NOTHING.
        # Pořadí sloupců je záměrné: prefix (user_id, decision_at) obsluhuje i
        # read dotaz routeru (order by decision_at desc).
        UniqueConstraint(
            "user_id",
            "decision_at",
            "sensor_source",
            name="uq_model_a_shadow_user_decision_source",
        ),
        # Actual-fill job: jen řádky, kterým ještě chybí realita.
        Index(
            "ix_model_a_shadow_fill",
            "user_id",
            "target_at",
            postgresql_where=text("actual_filled_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Identita nasazeného modelu + zamrznutého kontraktu (audit predikce).
    model_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    contract_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Zdroj CGM readingu, který predikci spustil (libre_api / dexcom_g7 / ...).
    # NOT NULL od migrace 0073 — je součástí unikátního klíče a NULL by v PG
    # unikát pro takové řádky úplně vypnul (NULLS DISTINCT). server_default
    # 'unknown' = fail-safe pro případ, že by zapisovatel sloupec vynechal
    # (shadow je nekritická vrstva, nesmí shodit tik).
    sensor_source: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="unknown"
    )

    # Kauzální čas rozhodnutí a cíl +30 min (obojí tz-aware).
    decision_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    target_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # Predikce (NULL když status='unavailable' — model/kontrakt abstains).
    predicted_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    interval_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    interval_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # U7-9 (migrace 0103, 15. 10. 2026): 90% interval pro formální bránu M4.
    # NULL = starý řádek / model 90 % nedodal / neplatný (neobsahoval 80 %).
    # ⛔ Brány abstence se jím neřídí (jen 80 %).
    interval_90_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    interval_90_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # 'ok' = predikce k dispozici; 'unavailable' = abstain / model není nasazen /
    # timeout / chyba / rollback. NIKDY náhradní číslo (abstain != fallback).
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(
        String(255), nullable=False, server_default=""
    )

    # Latence inferenčního volání (ms); NULL když se model vůbec nevolal.
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Realita (doplní actual-fill po target_at). actual_cgm zůstane NULL i
    # terminálně (label nikdy nedorazil) — pak je vyplněno actual_filled_at.
    actual_cgm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    actual_filled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # FÁZE 2 (rapid-breakdown): kanonický rapid flag v okamžiku decision_at —
    # |OLS slope za 30 min CGM| ≥ 0.10 mmol/L/min (services.cgm_backtest). NULL =
    # netagováno (řádky před migrací 0058 / slope neurčitelný). Čte dashboard
    # rapid-breakdown agregát; klinické cesty se NEdotýká.
    is_rapid_change: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    # ── INT06 (V6-C, 2026-09-26, migrace 0094): KOTVA rozhodnutí ────────────
    # Který CGM bod kontrakt vybral V OKAMŽIKU predikce. Actual-fill podle ní
    # hledá realitu (stejný senzor, stejná session) a ⛔ znovu nevybírá zdroj —
    # dřív pozdě dorazivší Libre umělo „přepsat" Dexcom label (5 → 20 mmol/l).
    # `anchor_decision` = důvod výběru z `CgmDataContract.select_source`
    # (vyplněn u KAŽDÉHO nového řádku; NULL = starý řádek bez kotvy ⇒ fill ho
    # uzavře bez vymyšlené reality). Při abstenci je `anchor_decision` vyplněný
    # a zbytek NULL. `anchor_available_at` = kdy bod reálně dorazil na server
    # (max(timestamp, glucose_readings.created_at)); NULL = nevíme.
    # Sériové číslo senzoru se neukládá — jen SHA-256 klíče senzoru.
    anchor_decision: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    anchor_reading_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    anchor_source: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    anchor_timestamp: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    anchor_available_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    anchor_sensor_key_sha256: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )
