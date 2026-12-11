"""Model A SHADOW service — izolovaná inference + actual-fill (jen user_id=1).

Tenhle modul je „čistý slot", do kterého se zaklapne Codexův model, PLUS logika,
která z jeho predikcí a z reality staví záznamy do ``model_a_shadow_predictions``.

ŽELEZNÉ VLASTNOSTI (viz tasks/model_shadow_sync.py pro orchestraci):
* **Naprostá izolace.** Nesahá na bolus/IOB/notifikace/alerty. Jediný zápis je do
  vlastní shadow tabulky. Čte jen ``glucose_readings`` (read-only).
* **Fail-safe.** Volání modelu je vždy v ``asyncio.wait_for`` + try/except; jakékoli
  selhání/pomalost = ``status='unavailable'``, NIKDY pád, NIKDY náhradní číslo.
* **abstain != fallback.** Když model/kontrakt řekne „nevím" → ``unavailable`` +
  ``reason`` proč; predicted_value zůstane NULL.

── Jak se zaklapne Codexův model ────────────────────────────────────────────────
Slot je symbol ``infer`` v ``services/model_service.py``:

    infer(contract: CgmDataContract, at: datetime) -> ModelInferResult | <duck>

* Dokud ``infer`` neexistuje (dnešní stav — model_service má jen
  ``ModelAServingService.predict``), import spadne na ImportError → ``_model_infer
  = None`` → shadow loguje ``unavailable/model_not_deployed`` (deployne se DORMANT).
* Až Codex přidá ``infer`` (sync i async se podporuje), začne se volat automaticky.
  Návratová hodnota smí být buď :class:`ModelInferResult` (sdílený tvar), nebo
  jakýkoli objekt s atributy ``status`` + ``prediction_mmol``/``predicted_value``
  atd. — :func:`_coerce_infer_result` ho bezpečně převede (Codexův
  ``PredictionResponse`` sedí přímo). ``status='available'`` se normalizuje na
  ``'ok'``.

── Bit-identičnost reality s tréninkem ──────────────────────────────────────────
``run_actual_fill`` NEPOČÍTÁ realitu vlastní logikou — staví ``CgmDataContract``
(``cgm-contract-v2``) nad readingy uživatele a volá STEJNOU funkci jako trénink:
``construct_label(decision)`` → ``LabelResult.value``. Tím je „realita" (CGM
±2:30 od t+30, same-session, source-aware gap) bit-identická s labelem, na
kterém se model učil.

⭐ INT06 (V6-C, 2026-09-26): ``decision`` se při doplňování reality ⛔ NEVYBÍRÁ
znovu (``select_source`` nad daty, která mezitím dorazila). Používá se KOTVA
uložená v okamžiku predikce (``anchor_*`` sloupce, migrace 0094) — jinak by
pozdě dorazivší Libre umělo přepsat Dexcom label (5 → 20 mmol/l). Řádek bez
kotvy (před migrací) se uzavře bez reality (DK11: neznalost, ne vymyšlené číslo).
"""
from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Deque, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from models.glucose_reading import GlucoseReading
from models.model_shadow_prediction import ModelAShadowPrediction
from services.cgm_data_contract import (
    CONTRACT_VERSION,
    CgmDataContract,
    ContractConfig,
    LabelResult,
    RawCgmReading,
    SourceDecision,
)
from services.model_shadow import MODEL_SELF_ABSTAIN_REASONS, is_eligible_shadow_attempt
from utils.logging import get_logger

logger = get_logger(__name__)

# ── Model slot ───────────────────────────────────────────────────────────────
# Záměrně širší než jen ImportError: partiálně rozbitý Codexův modul (jakákoli
# chyba při importu) NESMÍ shodit start aplikace (router/task ho importují) →
# fail-safe na dormant slot. Codex dodá services/model_service.py::infer.
try:  # pragma: no cover - závisí na tom, zda už Codex dodal `infer`
    from services.model_service import infer as _model_infer  # type: ignore
except Exception:  # noqa: BLE001 - viz komentář výše (isolation guardrail)
    _model_infer = None


# ── Sdílený tvar výsledku inference (stub i Codexův model) ──────────────────────
@dataclass(frozen=True)
class ModelInferResult:
    """Kanonický tvar jednoho výsledku inference. Pořadí polí je závazné (kontrakt
    se stubem i s Codexovým modelem)."""

    status: str  # 'ok' | 'unavailable'
    reason: str
    predicted_value: Optional[float]
    interval_low: Optional[float]
    interval_high: Optional[float]
    model_id: Optional[str]
    contract_version: Optional[str]
    latency_ms: Optional[float]
    # U7-9 (15. 10. 2026): 90% interval pro bránu M4 — AŽ NA KONCI s defaultem,
    # ať pozicní konstrukce (8 polí) dál platí. None = model ho nedodal.
    interval_90_low: Optional[float] = None
    interval_90_high: Optional[float] = None


# ── Ladicí konstanty ────────────────────────────────────────────────────────
# ⭐ VV-S3 (29. 10. 2026): SCOPE guardrail — celý subsystém běží jen pro JEDEN
# účet, ale ⛔ už ne natvrdo `1`: z konfigurace (`MODEL_SHADOW_USER_ID`,
# výchozí prázdné = nikdo ⇒ sběr neběží a dohled řekne proč). Čte se při
# KAŽDÉM volání (ne konstanta při importu) ⇒ sběr i dohled vidí totéž.
SHADOW_NENASTAVEN_REASON = "shadow_user_not_configured"


def shadow_user_id() -> Optional[int]:
    """Účet, pro který běží shadow Model A (``None`` = nenastaveno ⇒ nic)."""
    from config import settings

    uid = getattr(settings, "model_shadow_user_id", None)
    return int(uid) if uid is not None else None


MODEL_TIMEOUT_SEC = 2.0  # tvrdý strop na jedno volání modelu (fail-safe).

HISTORY_LOOKBACK = timedelta(hours=3)  # kolik historie krmíme do kontraktu.
LABEL_TAIL = timedelta(minutes=5)  # okno za target_at pro nalezení labelu.
MAX_BACKFILL = timedelta(hours=2)  # po zapnutí/výpadku nezpracováváme starší data.
ACTUAL_MIN_AGE = timedelta(minutes=2)  # actual-fill až target_at <= now-2min.
TERMINAL_AGE = timedelta(hours=24)  # po 24 h bez labelu → terminálně uzavři řádek.

MAX_DECISIONS_PER_TICK = 30  # strop nových predikcí za tik (ať tik nezahltí).
ACTUAL_FILL_LIMIT = 60  # strop doplnění reality za tik (ČERSTVÉ pásmo).

# Zdroje, které NEJSOU CGM měření → netriggerují decision point.
NON_TRIGGER_SOURCES = ("manual", "mock")

# Značka pro shadow řádek bez známého zdroje. Sloupec je od migrace 0073
# NOT NULL (je v unikátním klíči) — držet v souladu s
# `migrations/versions/0073_model_a_shadow_unique_per_source.UNKNOWN_SOURCE`.
UNKNOWN_SENSOR_SOURCE = "unknown"

# ── Vysoká čára PER ZDROJ (2026-08-26) ─────────────────────────────────────
# PŮVODNĚ byla čára JEDNA GLOBÁLNÍ: `since = max(max(decision_at), now-2h)` a
# trigger dotaz pak bral `glucose_readings.timestamp > since`.
#
# Jenže `timestamp` je čas MĚŘENÍ, ne čas PŘÍJMU:
#   * Libre chodí přes telefonní poller a zapisuje s `timestamp ≈ now` každou
#     minutu → čáru tlačí nepřetržitě dopředu;
#   * Dexcom chodí přes serverový poller a zapisuje ZPĚTNĚ — `timestamp` je
#     okamžik měření, INSERT nastane o minuty později.
# Každý Dexcom reading, který se do DB dostal až poté, co ho Libre „přejelo"
# čárou, tedy nikdy nedostal decision point — a NIKDE se to nezalogovalo.
# NAMĚŘENO: Dexcom 207 shadow řádků za ~23 h proti ~276 očekávaným
# (~12 měření/h) → ztráta ~25 %.
#
# ŘEŠENÍ = varianta (a): `max(decision_at) GROUP BY sensor_source` a vlastní
# trigger dotaz pro každý zdroj. Uvnitř JEDNOHO zdroje je pořadí zápisu podle
# `timestamp` monotónní (poller táhne od nejstaršího), takže čára per zdroj
# vlastní data nepřeskakuje.
#
# PROČ NE varianta (b) — čára přes `glucose_readings.created_at` / `id`:
#   1. `id`/`created_at` NENÍ commit order. Dva pollery (mobilní Libre +
#      serverový Dexcom) zapisují souběžně; transakce, která si vzala nižší
#      `id`, může committnout POZDĚJI než ta s vyšším. `max(id)` takový řádek
#      navždy přeskočí — přesně stejná třída tiché ztráty, jakou opravujeme,
#      jen hůř viditelná (nezávisí na zdroji, ale na časování transakcí).
#   2. Historické re-syncy z mobilu (a `sync_from_db(minutes=1440)` u Dexcomu)
#      by při čáře na pořadí zápisu naráz zpřístupnily 24 h historie → musí se
#      stejně zastropovat podlahou na stáří (`MAX_BACKFILL`), takže se čas
#      z rovnice nakonec vyloučit nedá.
#   3. Decision point vzniklý ze staré hodnoty PŘEDSTÍRÁ kauzalitu: kontrakt
#      mapuje `available_at = timestamp`, takže by se tvářil, že v ten okamžik
#      data existovala, ačkoli dorazila o den později. Shadow dataset by tím
#      dostal řádky, které v produkci nikdy nemohly nastat.
#   4. Na `created_at` není index → buď seq scan, nebo další index na horké
#      zápisové cestě `glucose_readings`.
# Zbytkové riziko varianty (a) je jediné: kdyby jeden zdroj zapisoval SÁM V
# SOBĚ mimo pořadí (zpětné doplnění vlastní mezery), čára ho pořád přeskočí.
# Proto se to od téhle změny alespoň MĚŘÍ — viz `_log_cycle_state`.
LATE_ARRIVAL_LOOKBACK = timedelta(minutes=15)  # okno pro detekci pozdních zápisů.

# ── Férové dělení rozpočtu mezi zdroje ────────────────────────────────────
# `MAX_DECISIONS_PER_TICK` je strop na CELÝ tik (5 min, viz tasks/
# model_shadow_sync.CHECK_INTERVAL_SEC). V ustáleném stavu je rezerva veliká:
# Libre ~60/h + Dexcom ~12/h = ~72/h = **~6 na tik** proti stropu 30.
#
# Hladovění hrozí až při DOHÁNĚNÍ (restart, výpadek pollera, spuštění flagu):
# ve 2h okně `MAX_BACKFILL` čeká až ~120 Libre + ~24 Dexcom readingů. Kdyby se
# rozpočet bral prostě „30 nejstarších přes všechny zdroje", spolkl by ho
# hustší zdroj a řídčí by čekal — a protože podlaha `now - MAX_BACKFILL` se
# každý tik posouvá o 5 minut, přeskočené Dexcom readingy by mezitím propadly
# pod podlahu a byly by ztracené NAVŽDY. Proto se z každého zdroje načte až
# `MAX_DECISIONS_PER_TICK` kandidátů a výsledek se skládá ROUND-ROBIN
# (`merge_fair_share`): každý zdroj dostane aspoň `budget // počet_zdrojů`
# míst, pokud je umí zaplnit, a nevyužitá místa automaticky přetečou ostatním
# (žádný rozpočet se nezahodí). Při dvou zdrojích to je 15/15, což ustálený
# provoz (3 + 1 na tik) pokryje s velkou rezervou.

# ── Head-of-line blokáda (2026-08-26) ──────────────────────────────────────
# `run_actual_fill` bral `ORDER BY target_at ASC LIMIT 60` a řádek, který se
# nepodařilo doplnit, se NIJAK NEOZNAČIL. Příští tik tedy dostal přesně těch
# samých 60 nejstarších — fronta neposkakovala dopředu, čekala, až se hlava
# rozpustí přes TERMINAL_AGE (24 h).
#
# Dokud běžel jeden senzor, skoro všechno se doplnilo na první pokus a fronta
# byla krátká. 24. 8. 2026 přibyl druhý CGM zdroj → vznikl stálý proud řádků,
# které se nedoplní nikdy (`concurrent_sensor_conflict`) nebo až na druhý pokus
# (Dexcom má oproti Libre ingest latenci). Jakmile souvislá hlava nedoplnitelných
# řádků přerostla 60, spálil každý tik celý rozpočet na nich.
#
# NAMĚŘENO: 25. 8. od 06:00 UTC **NULA spárovaných řádků u OBOU zdrojů** —
# nepřetržitě 23 hodin, zatímco 24. 8. dopoledne to bylo 59/59 a 60/60.
# Stáří hlavy fronty přesně 23:53 h, tedy těsně pod TERMINAL_AGE.
#
# Řešení = tři nezávislé pasáže s vlastními rozpočty (viz `run_actual_fill`),
# aby čerstvé řádky NIKDY nemohly čekat na staré.
FRESH_FILL_WINDOW = timedelta(hours=2)  # „čerstvé" pásmo — tady se label ještě čeká.
BACKLOG_FILL_LIMIT = 20  # menší rozpočet na retry starších řádků (2 h–24 h).
TERMINAL_CLOSE_LIMIT = 2000  # strop hromadného uzavírání (ochrana tiku).

# ── Auto-disable (rollback) prahy — POTVRDIT S CODEXEM ─────────────────────────
# Zrcadlí services/model_shadow.RollbackPolicy (minimum_eligible_availability_pct=
# 95.0, maximum_p95_latency_ms=250.0). Když za posledních ROLLBACK_WINDOW volání
# modelu klesne availability pod práh NEBO p95 latence překročí strop → shadow
# přestane model volat (loguje 'shadow_rolled_back') do restartu / re-enablu.
# Availability je zmrazená jako eligible availability. Legitimizní kontraktový
# abstain (např. chybějící lagy nebo konflikt senzorů) do jmenovatele nevstupuje;
# runtime selhání nad jinak způsobilým vstupem ano.
ROLLBACK_MIN_AVAILABILITY_PCT = 95.0
ROLLBACK_MAX_P95_LATENCY_MS = 250.0
ROLLBACK_WINDOW = 200  # kolik posledních volání modelu držíme (deque maxlen).
ROLLBACK_MIN_SAMPLES = 30  # dokud okno nemá tolik vzorků, rollback nevyhodnocujeme.
# #17 (majitel 26. 10. 2026, varianta (b')): abstence MODELU („interval je moc
# široký", services.model_shadow.MODEL_SELF_ABSTAIN_REASONS) NENÍ provozní
# selhání ⇒ availability pojistky = ok / (vzorky − abstence). Aby se porouchaný
# model za abstence neschoval: podíl abstencí v okně (od ROLLBACK_MIN_SAMPLES
# vzorků) NAD touto mezí ⇒ rollback se spouštěčem „model_abstain_rate".
# ⛔ Zmrazená M4 metrika (is_eligible_shadow_attempt) se tím NEMĚNÍ.
ROLLBACK_MAX_MODEL_ABSTAIN_PCT = 50.0


# ── In-process rollback stav (per proces; restart / kill-switch off ho vynuluje) ─
@dataclass
class _ShadowRuntimeState:
    window: Deque[Tuple[str, Optional[float]]]
    rolled_back: bool = False


_shadow_state = _ShadowRuntimeState(window=deque(maxlen=ROLLBACK_WINDOW))


def reset_shadow_runtime_state() -> None:
    """Vynuluje rollback stav. Volá scheduler, když je kill-switch OFF → toggle
    MODEL_SHADOW_ENABLED false→true funguje jako manuální reset po rollbacku."""
    try:
        _shadow_state.window.clear()
        _shadow_state.rolled_back = False
    except Exception:  # noqa: BLE001 - stav nikdy nesmí shodit tik
        pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_float(value: object) -> Optional[float]:
    """float nebo None (odmítne NaN/inf i neparsovatelné). Nikdy nevyhodí."""
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _append_reason(existing: Optional[str], tag: str) -> str:
    base = (existing or "").strip()
    combined = f"{base}|{tag}" if base else tag
    return combined[:255]


# ── INT06: kotva rozhodnutí (migrace 0094) ─────────────────────────────────
# Důvody, se kterými se řádek uzavře HNED (realita z kotvy nikdy nebude):
#   * legacy_no_anchor — řádek z doby před migrací, zdroj v okamžiku predikce
#     už nejde doložit (⛔ znovu nevybírat — přesně to byla chyba),
#   * source_abstained_at_decision — kontrakt v okamžiku predikce žádný bod
#     nevybral (konflikt senzorů / nic čerstvého) ⇒ není k čemu realitu párovat.
# Ostatní důvody (např. label ještě nedorazil) nechávají řádek otevřený.
ANCHOR_TERMINAL_REASONS = frozenset({"legacy_no_anchor", "source_abstained_at_decision"})


def _sensor_key_sha256(sensor_key: str) -> str:
    """Otisk klíče senzoru (⛔ sériové číslo se do shadow tabulky neukládá)."""
    return sha256(str(sensor_key).encode("utf-8")).hexdigest()


def _anchor_columns(decision: SourceDecision) -> dict:
    """Sloupce ``anchor_*`` pro INSERT z výběru kontraktu v okamžiku predikce.

    ``anchor_available_at`` doplní :func:`run_shadow_cycle` z ``created_at``
    (kdy bod reálně dorazil na server) — kontrakt ho nezná."""
    selected = decision.selected
    if selected is None:
        return dict(
            anchor_decision=decision.reason[:64],
            anchor_reading_id=None, anchor_source=None, anchor_timestamp=None,
            anchor_available_at=None, anchor_sensor_key_sha256=None,
        )
    return dict(
        anchor_decision=decision.reason[:64],
        anchor_reading_id=str(selected.reading_id)[:64],
        anchor_source=selected.source,
        anchor_timestamp=selected.timestamp,
        anchor_available_at=None,
        anchor_sensor_key_sha256=_sensor_key_sha256(selected.sensor_key),
    )


def _anchor_from_row(row) -> Optional[dict]:
    """Kotva uložená u shadow řádku; ``None`` = starý řádek bez kotvy."""
    decision = getattr(row, "anchor_decision", None)
    if decision is None:
        return None
    return {
        "decision": decision,
        "reading_id": getattr(row, "anchor_reading_id", None),
        "source": getattr(row, "anchor_source", None),
        "timestamp": getattr(row, "anchor_timestamp", None),
        "sensor_key_sha256": getattr(row, "anchor_sensor_key_sha256", None),
    }


def _construct_anchored_label(
    *,
    decision_at: datetime,
    target_at: datetime,
    readings: Sequence[RawCgmReading],
    anchor: Optional[Mapping],
) -> LabelResult:
    """Realita k uloženému řádku přes KOTVU z okamžiku predikce (INT06).

    Zdroj se ⛔ znovu nevybírá: najde se přesně ten bod, který kontrakt vybral
    při predikci (id + zdroj + čas měření + otisk senzoru), a label se staví
    STEJNÝM ``construct_label`` jako v tréninku (stejná session, ±2:30, gap).
    Session ID se nepárují — závisí na začátku načteného okna, bod ne.
    """
    cfg = ContractConfig()
    if decision_at + cfg.label_horizon != target_at:
        raise ValueError("target_mismatch")
    if not anchor or anchor.get("decision") is None:
        return LabelResult(decision_at, target_at, None, "legacy_no_anchor")
    if anchor.get("reading_id") is None:
        return LabelResult(decision_at, target_at, None, "source_abstained_at_decision")

    lo = decision_at - HISTORY_LOOKBACK
    hi = target_at + LABEL_TAIL
    subset = [reading for reading in readings if lo <= reading.timestamp <= hi]
    contract = CgmDataContract(subset, config=cfg)
    anchor_ts = anchor.get("timestamp")
    matches = [
        item
        for item in contract.readings
        if str(item.reading_id) == str(anchor["reading_id"])
        and item.source == anchor.get("source")
        and anchor_ts is not None
        and item.timestamp == anchor_ts
        and _sensor_key_sha256(item.sensor_key) == anchor.get("sensor_key_sha256")
    ]
    if len(matches) != 1:
        # Bod zmizel (smazán / vyřazen jako duplicita) nebo se změnil ⇒ nevíme.
        return LabelResult(decision_at, target_at, None, "anchor_missing_or_changed")
    decision = SourceDecision(decision_at, matches[0], "persisted_decision_anchor")
    label = contract.construct_label(decision)
    if label.target_at != target_at:
        raise ValueError("target_mismatch")
    return label


# ── Model call (fail-safe) ──────────────────────────────────────────────────
def _coerce_interval_90(
    raw: object, low80: float, high80: float
) -> Tuple[Optional[float], Optional[float]]:
    """U7-9: 90% meze z výsledku modelu, jen když jsou platné a nested.

    Přijme ``interval_90_low/high`` (ModelInferResult) i
    ``interval_90_low_mmol/high_mmol`` (PredictionResponse). Chybí, není číslo,
    nekříží se nebo neobsahuje 80% interval ⇒ ``(None, None)`` — 80% řádek se
    tím NIKDY neshodí ani nezmění.
    """
    try:
        low = getattr(raw, "interval_90_low", None)
        if low is None:
            low = getattr(raw, "interval_90_low_mmol", None)
        high = getattr(raw, "interval_90_high", None)
        if high is None:
            high = getattr(raw, "interval_90_high_mmol", None)
        low_f = _safe_float(low)
        high_f = _safe_float(high)
        if low_f is None or high_f is None:
            return None, None
        if not (low_f <= low80 and high80 <= high_f):
            return None, None
        return low_f, high_f
    except Exception:  # noqa: BLE001 - 90 % je doplněk, nikdy důvod k pádu
        return None, None


def _coerce_infer_result(raw: object, latency_ms: float) -> ModelInferResult:
    """Bezpečně převede návrat ``infer`` na :class:`ModelInferResult`.

    Přijme buď přímo ModelInferResult, nebo duck-typed objekt (Codexův
    PredictionResponse: prediction_mmol/interval_*_mmol, status='available').
    Cokoli neočekávaného → unavailable (nikdy nevyhodí, nikdy nefabrikuje číslo).
    """
    try:
        if isinstance(raw, ModelInferResult):
            latency_ms = (
                raw.latency_ms if raw.latency_ms is not None else latency_ms
            )

        status = getattr(raw, "status", None)
        reason = getattr(raw, "reason", "") or ""
        model_id = getattr(raw, "model_id", None)
        contract_version = getattr(raw, "contract_version", None) or CONTRACT_VERSION

        pred = getattr(raw, "predicted_value", None)
        if pred is None:
            pred = getattr(raw, "prediction_mmol", None)
        low = getattr(raw, "interval_low", None)
        if low is None:
            low = getattr(raw, "interval_low_mmol", None)
        high = getattr(raw, "interval_high", None)
        if high is None:
            high = getattr(raw, "interval_high_mmol", None)

        norm_status = "ok" if status in ("ok", "available") else "unavailable"
        pred_f = _safe_float(pred)
        if norm_status == "ok" and pred_f is None:
            # Model tvrdí ok, ale nedodal použitelné číslo → nefabrikujeme.
            return ModelInferResult(
                "unavailable", reason or "model_output_missing_value",
                None, None, None, model_id, contract_version, latency_ms,
            )
        low_f = _safe_float(low)
        high_f = _safe_float(high)
        if norm_status == "ok" and (low_f is None or high_f is None):
            return ModelInferResult(
                "unavailable", "model_output_missing_interval",
                None, None, None, model_id, contract_version, latency_ms,
            )
        if norm_status == "ok" and low_f > high_f:
            return ModelInferResult(
                "unavailable", "crossing_prediction_interval",
                None, None, None, model_id, contract_version, latency_ms,
            )
        if norm_status == "ok" and not low_f <= pred_f <= high_f:
            # The canonical serving service already envelopes its unchanged
            # point estimate.  Keep this second boundary guard so an alternate
            # duck-typed shadow model can never persist an incoherent "ok" row.
            return ModelInferResult(
                "unavailable", "point_outside_prediction_interval",
                None, None, None, model_id, contract_version, latency_ms,
            )
        low90_f, high90_f = (
            _coerce_interval_90(raw, low_f, high_f)
            if norm_status == "ok"
            else (None, None)
        )
        return ModelInferResult(
            norm_status,
            reason or ("model_prediction" if norm_status == "ok" else "unavailable"),
            pred_f if norm_status == "ok" else None,
            low_f if norm_status == "ok" else None,
            high_f if norm_status == "ok" else None,
            model_id,
            contract_version,
            latency_ms,
            low90_f,
            high90_f,
        )
    except Exception:  # noqa: BLE001 - nečitelný výstup modelu != pád shadow
        return ModelInferResult(
            "unavailable", "model_output_unparseable",
            None, None, None, None, CONTRACT_VERSION, latency_ms,
        )


def _record_rollback_sample(result: ModelInferResult) -> None:
    """Zaznamená jedno REÁLNÉ volání modelu (ok/abstain/timeout/error) do okna a
    případně spustí rollback. model_not_deployed/shadow_rolled_back sem nechodí
    (ta volání se k modelu nedostanou). Nikdy nevyhodí.

    #17 (b′, 26. 10. 2026): abstence modelu (MODEL_SELF_ABSTAIN_REASONS) jde do
    okna jako vzorek „model_abstain" — latence se počítá do p95, ale do
    availability ne (availability = ok / neabstenční vzorky, vyhodnocuje se až
    od ROLLBACK_MIN_SAMPLES neabstenčních). Příliš mnoho abstencí v okně
    (> ROLLBACK_MAX_MODEL_ABSTAIN_PCT) ⇒ spouštěč „model_abstain_rate".
    Skutečná selhání (timeout, error, nečitelný výstup…) se počítají jako dřív."""
    try:
        if not is_eligible_shadow_attempt(
            status=result.status,
            reason=result.reason,
        ):
            return
        is_model_abstain = (
            result.status != "ok"
            and (result.reason or "").strip() in MODEL_SELF_ABSTAIN_REASONS
        )
        _shadow_state.window.append(
            ("model_abstain" if is_model_abstain else result.status, result.latency_ms)
        )
        if _shadow_state.rolled_back:
            return
        window = _shadow_state.window
        if len(window) < ROLLBACK_MIN_SAMPLES:
            return
        ok = sum(1 for status, _ in window if status == "ok")
        abstain = sum(1 for status, _ in window if status == "model_abstain")
        non_abstain = len(window) - abstain
        availability: Optional[float] = (
            100.0 * ok / non_abstain if non_abstain >= ROLLBACK_MIN_SAMPLES else None
        )
        abstain_pct = 100.0 * abstain / len(window)
        latencies = sorted(lat for _, lat in window if lat is not None)
        p95: Optional[float] = None
        if latencies:
            idx = max(0, min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1))
            p95 = latencies[idx]

        triggers: List[str] = []
        if availability is not None and availability < ROLLBACK_MIN_AVAILABILITY_PCT:
            triggers.append("availability")
        if p95 is not None and p95 > ROLLBACK_MAX_P95_LATENCY_MS:
            triggers.append("p95_latency")
        if abstain_pct > ROLLBACK_MAX_MODEL_ABSTAIN_PCT:
            triggers.append("model_abstain_rate")

        if triggers:
            _shadow_state.rolled_back = True
            logger.error(
                "model_shadow.rollback_triggered",
                triggers=",".join(triggers),
                availability_pct=round(availability, 2) if availability is not None else None,
                p95_latency_ms=round(p95, 2) if p95 is not None else None,
                model_abstain_count=abstain,
                model_abstain_pct=round(abstain_pct, 2),
                window=len(window),
            )
    except Exception:  # noqa: BLE001 - rollback účetnictví nesmí shodit cyklus
        pass


async def _call_model(contract: CgmDataContract, at: datetime) -> ModelInferResult:
    """Zavolá slot ``infer`` s timeoutem. Selhání/pomalost/nedostupnost → vždy
    ``unavailable`` (nikdy pád, nikdy fallback číslo)."""
    if _shadow_state.rolled_back:
        return ModelInferResult(
            "unavailable", "shadow_rolled_back",
            None, None, None, None, CONTRACT_VERSION, None,
        )
    if _model_infer is None:
        return ModelInferResult(
            "unavailable", "model_not_deployed",
            None, None, None, None, CONTRACT_VERSION, None,
        )

    started = time.perf_counter()
    try:
        if asyncio.iscoroutinefunction(_model_infer):
            raw = await asyncio.wait_for(
                _model_infer(contract, at), timeout=MODEL_TIMEOUT_SEC
            )
        else:
            # Sync (LightGBM) → do threadu, ať neblokuje event loop; timeout drží.
            loop = asyncio.get_running_loop()
            raw = await asyncio.wait_for(
                loop.run_in_executor(None, _model_infer, contract, at),
                timeout=MODEL_TIMEOUT_SEC,
            )
        latency_ms = (time.perf_counter() - started) * 1000.0
        result = _coerce_infer_result(raw, latency_ms)
    except asyncio.TimeoutError:
        latency_ms = (time.perf_counter() - started) * 1000.0
        result = ModelInferResult(
            "unavailable", "model_timeout",
            None, None, None, None, CONTRACT_VERSION, latency_ms,
        )
    except Exception:  # noqa: BLE001 - jakékoli selhání modelu = unavailable
        latency_ms = (time.perf_counter() - started) * 1000.0
        result = ModelInferResult(
            "unavailable", "model_error",
            None, None, None, None, CONTRACT_VERSION, latency_ms,
        )

    _record_rollback_sample(result)
    return result


# ── DB → contract mapping (bit-identicky s public adaptéry: available_at=timestamp) ─
async def _load_raw_readings(
    db, user_id: int, start: datetime, end: datetime
) -> List[RawCgmReading]:
    """Načte ne-smazané readingy uživatele v okně a namapuje na RawCgmReading.

    ``available_at`` = ``timestamp`` (glucose_readings nemá available_at; stejná
    konvence jako services/public_data adaptéry). Vyloučení manual/mock/calibration
    řeší SÁM kontrakt (exclusion_reason) → krmíme ho vším ne-smazaným v okně."""
    rows = (
        await db.execute(
            select(
                GlucoseReading.id,
                GlucoseReading.value,
                GlucoseReading.timestamp,
                GlucoseReading.source,
                GlucoseReading.sensor_serial,
                GlucoseReading.is_calibration,
                GlucoseReading.is_deleted,
            )
            .where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.is_deleted == False,  # noqa: E712
                GlucoseReading.timestamp >= start,
                GlucoseReading.timestamp <= end,
            )
            .order_by(GlucoseReading.timestamp.asc())
        )
    ).all()
    return [
        RawCgmReading(
            reading_id=row.id,
            value=float(row.value),
            timestamp=row.timestamp,
            source=row.source,
            sensor_serial=row.sensor_serial,
            is_calibration=row.is_calibration,
            is_deleted=row.is_deleted,
            available_at=row.timestamp,
        )
        for row in rows
    ]


async def _load_ingest_times(
    db, user_id: int, reading_ids: Iterable[object]
) -> Dict[str, datetime]:
    """INT06: ``created_at`` (kdy bod dorazil na server) pro kotvy tiku.

    Jen audit kotvy (``anchor_available_at``) — do výběru zdroje ani do
    featur ⛔ nevstupuje (to by změnilo, co shadow model vidí; otázka majiteli,
    viz záznam V6-C). Neparsovatelné id se přeskočí (= nevíme)."""
    ids: List[int] = []
    for value in reading_ids:
        try:
            ids.append(int(value))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(GlucoseReading.id, GlucoseReading.created_at).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.id.in_(sorted(set(ids))),
            )
        )
    ).all()
    return {str(row.id): row.created_at for row in rows if row.created_at is not None}


# ── Cyklus 1: nové predikce ─────────────────────────────────────────────────
def _rapid_change_at(contract: CgmDataContract, decision_at: datetime) -> Optional[bool]:
    """Kanonický rapid flag v okamžiku ``decision_at`` (kontrakt rapid-breakdown):
    ``|OLS slope za posledních 30 min CGM| ≥ RAPID_RATE_MMOL_PER_MIN`` (0.10) přes
    SDÍLENÝ ``services.cgm_backtest.linear_slope`` — týž helper jako Model B
    contract i A-v2 ablace (žádná druhá definice). Kauzálně: jen readingy
    ``available_at ≤ decision_at`` v okně 30 min, ze session nejnovějšího readingu.
    ``None`` = slope neurčitelný (< 3 body / span < 10 min / diskontinuita) →
    netagováno (dashboard to bere jako ne-instrumentováno, ne jako ne-rapid)."""
    from services.cgm_backtest import RAPID_RATE_MMOL_PER_MIN, linear_slope

    window_start = decision_at - timedelta(minutes=30)
    recent = [
        r for r in contract.readings
        if r.available_at <= decision_at
        and window_start <= r.timestamp <= decision_at
    ]
    if len(recent) < 3:
        return None
    anchor_session = recent[-1].session_id
    recent = [r for r in recent if r.session_id == anchor_session]
    slope = linear_slope(recent)
    if slope is None:
        return None
    return abs(slope) >= RAPID_RATE_MMOL_PER_MIN


# ── Čistá (DB-free) logika plánování tiku — testovatelná bez Postgresu ──────
@dataclass(frozen=True)
class ShadowTrigger:
    """Jeden kandidát na decision point (řádek z ``glucose_readings``)."""

    timestamp: datetime
    source: str


@dataclass(frozen=True)
class SourceWindow:
    """Vysoká čára jednoho CGM zdroje pro tenhle tik."""

    source: str
    since: datetime


def plan_source_windows(
    sources: Iterable[str],
    watermarks: Mapping[str, Optional[datetime]],
    floor: datetime,
) -> List[SourceWindow]:
    """Pro každý aktivní zdroj spočítá jeho VLASTNÍ vysokou čáru.

    ``floor`` (= ``now - MAX_BACKFILL``) je společná podlaha na stáří — po
    zapnutí/výpadku se nedohání starší data, a to i u zdroje, který ještě žádný
    shadow řádek nemá. Zdroje bez watermarku (nový senzor) startují na podlaze.
    Výsledek je seřazený podle jména zdroje → deterministické pořadí tiku.
    """
    windows: List[SourceWindow] = []
    for source in sorted({s for s in sources if s}):
        watermark = watermarks.get(source)
        windows.append(
            SourceWindow(
                source=source,
                since=floor if watermark is None else max(watermark, floor),
            )
        )
    return windows


def merge_fair_share(
    per_source: Mapping[str, Sequence[ShadowTrigger]], budget: int
) -> List[ShadowTrigger]:
    """Round-robin výběr z per-zdrojových front do společného rozpočtu.

    Zaručuje, že hustší zdroj nevyhladoví řidší (každý dostane aspoň
    ``budget // len(per_source)`` míst, umí-li je zaplnit), a zároveň
    nezahodí ani jedno místo — co jeden zdroj nevyužije, přeteče ostatním.
    Uvnitř zdroje se drží pořadí vstupu (nejstarší napřed), takže se dohání
    odspodu a nic nepropadne pod podlahu ``MAX_BACKFILL``.
    """
    if budget <= 0:
        return []
    order = sorted(per_source)
    cursors: Dict[str, int] = {source: 0 for source in order}
    picked: List[ShadowTrigger] = []
    while len(picked) < budget:
        progressed = False
        for source in order:
            if len(picked) >= budget:
                break
            rows = per_source[source]
            index = cursors[source]
            if index < len(rows):
                picked.append(rows[index])
                cursors[source] = index + 1
                progressed = True
        if not progressed:  # všechny fronty vyčerpané
            break
    return picked


def dedupe_triggers(triggers: Sequence[ShadowTrigger]) -> List[ShadowTrigger]:
    """Zahodí kandidáty se shodným ``(source, timestamp)``.

    Dvojí ingest téže hodnoty se v ``glucose_readings`` stát může. Bez tohohle
    kroku by šly do jednoho INSERTu dva řádky s identickým unikátním klíčem
    (zbytečné volání modelu navíc) — a spoléhat na to, že to ON CONFLICT DO
    NOTHING uvnitř jednoho příkazu vyřeší, nechceme. Pořadí se zachovává.
    """
    seen = set()
    out: List[ShadowTrigger] = []
    for trigger in triggers:
        key = (trigger.source, trigger.timestamp)
        if key in seen:
            continue
        seen.add(key)
        out.append(trigger)
    return out


# ── Tenké DB helpery (monkeypatchovatelné v testech) ────────────────────────
async def _load_source_watermarks(db, user_id: int) -> Dict[str, datetime]:
    """``max(decision_at) GROUP BY sensor_source`` — čára pro každý zdroj zvlášť."""
    rows = (
        await db.execute(
            select(
                ModelAShadowPrediction.sensor_source,
                func.max(ModelAShadowPrediction.decision_at),
            )
            .where(ModelAShadowPrediction.user_id == user_id)
            .group_by(ModelAShadowPrediction.sensor_source)
        )
    ).all()
    return {
        (row[0] or UNKNOWN_SENSOR_SOURCE): row[1]
        for row in rows
        if row[1] is not None
    }


async def _load_active_sources(db, user_id: int, floor: datetime) -> List[str]:
    """CGM zdroje, které v okně ``> floor`` vůbec něco zapsaly.

    Zdroj, který nic nezapsal, nemá co zpracovávat; naopak nový zdroj se objeví
    hned v prvním tiku po prvním readingu (nečeká na existující shadow řádek).
    """
    rows = (
        await db.execute(
            select(GlucoseReading.source)
            .where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.is_deleted == False,  # noqa: E712
                GlucoseReading.is_calibration == False,  # noqa: E712
                GlucoseReading.source.notin_(NON_TRIGGER_SOURCES),
                GlucoseReading.timestamp > floor,
            )
            .distinct()
        )
    ).scalars().all()
    return [source for source in rows if source]


async def _load_source_triggers(
    db, user_id: int, source: str, since: datetime, limit: int
) -> List[ShadowTrigger]:
    """Kandidáti jednoho zdroje nad jeho vlastní čárou (nejstarší napřed)."""
    rows = (
        await db.execute(
            select(GlucoseReading.timestamp, GlucoseReading.source)
            .where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.is_deleted == False,  # noqa: E712
                GlucoseReading.is_calibration == False,  # noqa: E712
                GlucoseReading.source == source,
                GlucoseReading.timestamp > since,
            )
            .order_by(GlucoseReading.timestamp.asc())
            .limit(limit)
        )
    ).all()
    return [ShadowTrigger(timestamp=row.timestamp, source=row.source) for row in rows]


async def _count_late_arrivals(
    db, user_id: int, windows: Sequence[SourceWindow], floor: datetime, now: datetime
) -> Dict[str, int]:
    """Readingy, které DORAZILY nedávno, ale leží POD čárou svého zdroje.

    Přesně tahle množina se tiše přeskakuje. Cross-source případ (Libre přejelo
    Dexcom) tahle změna odstraňuje, ale intra-source varianta — zdroj zpětně
    doplní vlastní mezeru — zůstává možná. Pravidlo „pozitivní detekce": měříme
    STAV, ne příznak selhání, takže se to loguje i když je výsledek nula.
    """
    if not windows:
        return {}
    per_source_cond = [
        and_(
            GlucoseReading.source == window.source,
            GlucoseReading.timestamp <= window.since,
        )
        for window in windows
    ]
    rows = (
        await db.execute(
            select(GlucoseReading.source, func.count())
            .where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.is_deleted == False,  # noqa: E712
                GlucoseReading.is_calibration == False,  # noqa: E712
                GlucoseReading.source.notin_(NON_TRIGGER_SOURCES),
                GlucoseReading.timestamp > floor,
                GlucoseReading.created_at >= now - LATE_ARRIVAL_LOOKBACK,
                or_(*per_source_cond),
            )
            .group_by(GlucoseReading.source)
        )
    ).all()
    return {row[0]: int(row[1]) for row in rows if row[0]}


async def _insert_predictions(db, rows: Sequence[dict]) -> None:
    """Idempotentní INSERT shadow řádků.

    ⚠️ ``index_elements`` MUSÍ odpovídat unikátu z migrace 0073. Proti staré DB
    (bez 0073) tenhle příkaz skončí chybou → migrovat PŘED restartem aplikace.
    """
    stmt = (
        pg_insert(ModelAShadowPrediction)
        .values(list(rows))
        .on_conflict_do_nothing(
            index_elements=["user_id", "decision_at", "sensor_source"]
        )
    )
    await db.execute(stmt)
    await db.commit()


async def _log_cycle_state(
    db,
    user_id: int,
    windows: Sequence[SourceWindow],
    floor: datetime,
    now: datetime,
    picked: Mapping[str, int],
) -> None:
    """POZITIVNÍ DETEKCE stavu tiku — nikdy nevyhodí (jen měření, ne logika)."""
    try:
        late = await _count_late_arrivals(db, user_id, windows, floor, now)
        for window in windows:
            logger.info(
                "model_shadow.cycle_source",
                sensor_source=window.source,
                # Stáří čáry: když u jednoho zdroje roste a u druhého ne,
                # znamená to, že se ten zdroj přestal zpracovávat.
                watermark_age_min=int((now - window.since).total_seconds() // 60),
                picked=int(picked.get(window.source, 0)),
                # >0 = zdroj zapsal do minulosti pod vlastní čáru (zbytkové
                # riziko varianty (a) — viz komentář u LATE_ARRIVAL_LOOKBACK).
                late_arrivals=int(late.get(window.source, 0)),
            )
    except Exception:  # noqa: BLE001 - měření nesmí shodit cyklus
        pass


async def run_shadow_cycle(db, user_id: Optional[int] = None) -> int:
    """Zaloguj predikce pro nové CGM readingy uživatele.

    Vysoká čára je **per CGM zdroj** (``max(decision_at) GROUP BY
    sensor_source``) se společnou podlahou ``now - MAX_BACKFILL``; rozpočet
    ``MAX_DECISIONS_PER_TICK`` se mezi zdroje dělí round-robin. Idempotentně
    přes unique ``(user_id, decision_at, sensor_source)``. Vrací počet
    zpracovaných decision pointů.

    ⭐ VV-S3: bez ``user_id`` ⇒ :func:`shadow_user_id`; nenastaveno ⇒ 0 (nic).
    """
    if user_id is None:
        user_id = shadow_user_id()
        if user_id is None:
            return 0
    now = _utcnow()
    floor = now - MAX_BACKFILL

    sources = await _load_active_sources(db, user_id, floor)
    if not sources:
        return 0

    watermarks = await _load_source_watermarks(db, user_id)
    windows = plan_source_windows(sources, watermarks, floor)

    # Z každého zdroje si vezmeme až CELÝ rozpočet kandidátů — teprve
    # `merge_fair_share` rozhodne, kolik jich projde. Díky tomu může jeden zdroj
    # využít místo, které druhý nepotřebuje, a přitom nikoho nevyhladoví.
    per_source: Dict[str, List[ShadowTrigger]] = {}
    for window in windows:
        per_source[window.source] = dedupe_triggers(
            await _load_source_triggers(
                db, user_id, window.source, window.since, MAX_DECISIONS_PER_TICK
            )
        )

    triggers = merge_fair_share(per_source, MAX_DECISIONS_PER_TICK)

    picked_counts: Dict[str, int] = {}
    for trigger in triggers:
        picked_counts[trigger.source] = picked_counts.get(trigger.source, 0) + 1
    await _log_cycle_state(db, user_id, windows, floor, now, picked_counts)

    if not triggers:
        return 0

    # Deterministické pořadí + korektní okno historie pro kontrakt.
    triggers.sort(key=lambda t: (t.timestamp, t.source))

    # Jeden kontrakt na tik: historie od nejstaršího decision_at - lookback po
    # nejnovější. Kauzalitu hlídá select_source/features_at podle `at` (budoucí
    # readingy v kontraktu nevadí — filtrují se available_at<=at, jako v backtestu).
    hist_start = triggers[0].timestamp - HISTORY_LOOKBACK
    hist_end = triggers[-1].timestamp
    raws = await _load_raw_readings(db, user_id, hist_start, hist_end)
    contract = CgmDataContract(raws, config=ContractConfig())
    horizon = contract.config.label_horizon

    # Dva zdroje se stejným `decision_at` dávají DVA řádky (různý sensor_source),
    # ale model i rapid flag jsou funkcí jen (contract, decision_at) — zdroj do
    # nich nevstupuje. Počítáme je proto jednou a sdílíme: ušetří to volání
    # modelu a hlavně to nezdvojuje vzorky v rollback okně (jedno volání
    # modelu = jeden vzorek).
    # INT06: i výběr zdroje (kotva) je funkcí jen (contract, decision_at).
    per_decision: Dict[datetime, Tuple[ModelInferResult, Optional[bool], dict]] = {}

    to_insert: List[dict] = []
    for trigger in triggers:
        decision_at = trigger.timestamp
        cached = per_decision.get(decision_at)
        if cached is None:
            cached = (
                await _call_model(contract, decision_at),
                _rapid_change_at(contract, decision_at),
                _anchor_columns(contract.select_source(decision_at)),
            )
            per_decision[decision_at] = cached
        result, rapid, anchor = cached
        to_insert.append(
            dict(
                user_id=user_id,
                model_id=result.model_id,
                contract_version=result.contract_version,
                sensor_source=trigger.source or UNKNOWN_SENSOR_SOURCE,
                **anchor,
                decision_at=decision_at,
                target_at=decision_at + horizon,
                predicted_value=result.predicted_value,
                interval_low=result.interval_low,
                interval_high=result.interval_high,
                # U7-9: migrace 0103 (nullable; None = model 90 % nedodal).
                interval_90_low=result.interval_90_low,
                interval_90_high=result.interval_90_high,
                status=result.status,
                reason=result.reason,
                latency_ms=result.latency_ms,
                actual_cgm=None,
                actual_filled_at=None,
                # FÁZE 2: kanonický rapid tag ve stejném kauzálním okamžiku
                # jako predikce (contract má readingy pro tento tik).
                is_rapid_change=rapid,
            )
        )

    # INT06: kdy kotevní bod reálně dorazil na server (audit; max(timestamp,
    # created_at)). Jen když nějaká kotva je — tik bez kotvy DB nezatěžuje.
    anchor_ids = {row["anchor_reading_id"] for row in to_insert if row["anchor_reading_id"]}
    if anchor_ids:
        ingest = await _load_ingest_times(db, user_id, anchor_ids)
        for row in to_insert:
            created = ingest.get(row["anchor_reading_id"] or "")
            if created is not None and row["anchor_timestamp"] is not None:
                row["anchor_available_at"] = max(row["anchor_timestamp"], created)

    await _insert_predictions(db, to_insert)
    return len(to_insert)


# ── Cyklus 2: doplnění reality (actual-fill) ────────────────────────────────
async def run_actual_fill(db, user_id: Optional[int] = None) -> int:
    """Doplň ``actual_cgm`` u řádků, jimž uplynul target_at. Realitu staví STEJNÝ
    ``CgmDataContract.construct_label`` jako trénink (bit-identičnost) nad
    KOTVOU uloženou při predikci (INT06 — zdroj se znovu nevybírá). Řádky bez
    labelu po TERMINAL_AGE uzavře terminálně (reason += 'no_label'). Vrací počet
    (do)vyřešených řádků. ⭐ VV-S3: bez ``user_id`` jako ``run_shadow_cycle``."""
    if user_id is None:
        user_id = shadow_user_id()
        if user_id is None:
            return 0
    now = _utcnow()

    # ── PASÁŽ 1: terminální uzavření (hromadně, BEZ kontraktu) ──────────────
    # Řádky starší než TERMINAL_AGE už label nedostanou — jejich CGM okno je
    # dávno pryč. Uzavíráme je jedním UPDATEm: nepotřebují ani readingy, ani
    # `construct_label`. Musí to být PRVNÍ pasáž, jinak by dál držely hlavu
    # fronty a braly rozpočet čerstvým řádkům (viz komentář u konstant výše).
    terminal_ids = (
        (
            await db.execute(
                select(ModelAShadowPrediction.id)
                .where(
                    ModelAShadowPrediction.user_id == user_id,
                    ModelAShadowPrediction.actual_filled_at.is_(None),
                    ModelAShadowPrediction.target_at < now - TERMINAL_AGE,
                )
                .order_by(ModelAShadowPrediction.target_at.asc())
                .limit(TERMINAL_CLOSE_LIMIT)
            )
        )
        .scalars()
        .all()
    )
    closed = 0
    if terminal_ids:
        await db.execute(
            update(ModelAShadowPrediction)
            .where(ModelAShadowPrediction.id.in_(terminal_ids))
            .values(
                actual_cgm=None,
                actual_filled_at=now,
                # Stejná značka jako u řádkové cesty níže, ať se to v `reason`
                # analyzuje jednotně.
                reason=func.concat(
                    func.coalesce(ModelAShadowPrediction.reason, ""), "|no_label"
                ),
            )
        )
        closed = len(terminal_ids)
        logger.info("model_shadow.fill_terminal_closed", count=closed)

    # ── PASÁŽ 2: ČERSTVÉ pásmo (priorita) ──────────────────────────────────
    # Nejnovější napřed. Tyhle řádky mají label reálně k dispozici (nebo ho
    # za chvíli dostanou) a NESMÍ čekat na frontu starých pokusů.
    fresh = (
        (
            await db.execute(
                select(ModelAShadowPrediction)
                .where(
                    ModelAShadowPrediction.user_id == user_id,
                    ModelAShadowPrediction.actual_filled_at.is_(None),
                    ModelAShadowPrediction.target_at <= now - ACTUAL_MIN_AGE,
                    ModelAShadowPrediction.target_at >= now - FRESH_FILL_WINDOW,
                )
                .order_by(ModelAShadowPrediction.target_at.desc())
                .limit(ACTUAL_FILL_LIMIT)
            )
        )
        .scalars()
        .all()
    )

    # ── PASÁŽ 3: BACKLOG (2 h – 24 h), menší rozpočet ──────────────────────
    # Staré řádky se dál zkoušejí — jen z ODDĚLENÉHO, malého rozpočtu, takže
    # nemůžou zabrat místo čerstvým. Bez téhle pasáže by se řádky mezi 2 h
    # a 24 h nikdy neretryovaly a padaly rovnou do terminálního uzavření.
    backlog = (
        (
            await db.execute(
                select(ModelAShadowPrediction)
                .where(
                    ModelAShadowPrediction.user_id == user_id,
                    ModelAShadowPrediction.actual_filled_at.is_(None),
                    ModelAShadowPrediction.target_at < now - FRESH_FILL_WINDOW,
                    ModelAShadowPrediction.target_at >= now - TERMINAL_AGE,
                )
                .order_by(ModelAShadowPrediction.target_at.desc())
                .limit(BACKLOG_FILL_LIMIT)
            )
        )
        .scalars()
        .all()
    )

    rows = list(fresh) + list(backlog)
    if not rows:
        if closed:
            await db.commit()
        return closed

    # Jedno DB čtení pro sjednocené okno; per-řádek kontrakt slicujeme in-memory
    # na [decision_at - lookback, target_at + tail] (přesně jak předepisuje spec).
    win_start = min(r.decision_at for r in rows) - HISTORY_LOOKBACK
    win_end = max(r.target_at for r in rows) + LABEL_TAIL
    raws = await _load_raw_readings(db, user_id, win_start, win_end)

    resolved = 0
    for row in rows:
        try:
            # INT06: realita přes KOTVU z okamžiku predikce, ⛔ ne nový výběr.
            label = _construct_anchored_label(
                decision_at=row.decision_at,
                target_at=row.target_at,
                readings=raws,
                anchor=_anchor_from_row(row),
            )

            if label.value is not None:
                row.actual_cgm = float(label.value)
                row.actual_filled_at = now
                resolved += 1
            elif label.reason in ANCHOR_TERMINAL_REASONS:
                # Realita k tomuhle řádku nikdy nebude (viz konstanta) ⇒ uzavřít
                # hned jako NEZNÁMOU (DK11), ⛔ nevymýšlet ji novým výběrem.
                row.actual_cgm = None
                row.actual_filled_at = now
                row.reason = _append_reason(row.reason, f"label:{label.reason}")
                resolved += 1
            elif row.target_at < now - TERMINAL_AGE:
                # Záchranná síť: terminální uzavření řeší PASÁŽ 1 hromadně,
                # sem se řádek dostane leda při souběhu tiků. Necháváme —
                # stojí to nic a je to fail-safe.
                row.actual_cgm = None
                row.actual_filled_at = now
                row.reason = _append_reason(row.reason, "no_label")
                resolved += 1
            else:
                # 2026-08-26 POZOROVATELNOST: dřív se `label.reason` zahazoval
                # a po 24 h zbylo jen generické „no_label". Proto se nedalo
                # z databáze zjistit, PROČ se Dexcom páruje 15× hůř než Libre
                # (`source_abstained` / `missing_target_in_session` /
                # `label_path_crosses_gap` jsou úplně jiné poruchy).
                # Zapisujeme jen PRVNÍ výskyt, ať `reason` neroste s retry.
                tag = getattr(label, "reason", None)
                if tag and f"label:{tag}" not in (row.reason or ""):
                    row.reason = _append_reason(row.reason, f"label:{tag}")
                # Label ještě může dorazit → řádek zůstává otevřený.
        except Exception as e:  # noqa: BLE001 - jeden vadný řádek nezhodí celý fill
            if str(e) == "target_mismatch":
                row.reason = _append_reason(row.reason, "target_mismatch")
            # Sanitizováno (jen třída chyby) — žádné PHI/hodnoty do logu.
            logger.error("model_shadow.fill_row_error", error=type(e).__name__)

    await db.commit()
    # POZITIVNÍ DETEKCE: stáří hlavy fronty je jediné číslo, které by tenhle
    # incident nahlásilo první minutu. Logujeme ho každý tik.
    head = (
        await db.execute(
            select(func.min(ModelAShadowPrediction.target_at)).where(
                ModelAShadowPrediction.user_id == user_id,
                ModelAShadowPrediction.actual_filled_at.is_(None),
                ModelAShadowPrediction.target_at <= now - ACTUAL_MIN_AGE,
            )
        )
    ).scalar()
    logger.info(
        "model_shadow.fill_done",
        resolved=resolved,
        closed=closed,
        fresh=len(fresh),
        backlog=len(backlog),
        queue_head_age_min=(
            int((now - head).total_seconds() // 60) if head is not None else 0
        ),
    )
    return resolved + closed
