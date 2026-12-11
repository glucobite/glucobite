"""F2 (2026-07): Notification outcome monitor — background task.

Ke každé vyvolané notifikaci (`notification_log`) zpětně zhodnotí, jestli se
„naplnila" (alarm/predikce se opravdu stal), a zapíše krátký `outcome` string
+ `evaluated_at`. Z logu notifikací se tím stává signál kvality hlídání
(false-alarm rate) — viz docs/DESIGN-logging-feature.md (Fáze 2).

Vyhodnocují se JEN notifikace starší než ~1.5 h (vyhodnocovací okno 60 min už
doběhlo + rezerva na dosync CGM), které mají outcome IS NULL. Logika (první
verze, záměrně jednoduchá + dobře okomentovaná):
  - hypo/low (typ obsahuje 'hypo'/'low', nebo predicted_value < 4): „hit" když
    CGM v okně kleslo < 3.9, jinak „miss".
  - high/hyper (typ obsahuje 'high'/'hyper'): „hit" když CGM v okně překročilo
    práh (threshold, jinak 10.0), jinak „miss".
  - post_meal (post_meal / post_meal_high / post_meal_low): úroveň z názvu typu
    nebo z extra.alert_level; high → „hit" když CGM překročilo práh, low → „hit"
    když CGM kleslo pod práh (jinak 3.9).
  - jinak (obecný fallback): porovná predicted_value vs. reálné CGM ve směru
    predikce (proti cgm_value v čase alarmu); bez predikce → „na".

Outcome string: "hit" | "miss" | "na" (viz model NotificationLog.outcome).
⚠️ HISTORIE (v1, do 25. 9.): CGM se četlo přes VŠECHNY zdroje (i manuální
glukometr), jen bez soft-smazaných, a stačilo jediné čtení v okně.
⭐ Od v2 viz sekce „2026-09-25“ níž (senzor, jeden zdroj, pokrytí okna).

Pattern zrcadlí tasks/post_meal_monitor.py: tenký scheduler loop, per-user
try/except, vlastní DB session, select(User.id) přes VŠECHNY uživatele.

## 2026-09-24 — výsledek se nově i MĚŘÍ (`record_outcome`) a dá se TRÉNOVAT

Do 24. 9. tenhle task výsledek sice počítal, ⛔ ale ukládal ho JEN do sloupce
`notification_log.outcome`. ⇒ Nikdo nedokázal říct, **kolik varování bylo
trefných** — dohled ta čísla neviděl a modelům chyběly dvě věci, bez kterých
je řádek k tréninku slabý: **jak dlouho předem** se varovalo a **z jakého
zdroje** přišlo potvrzení. Přibylo proto (⛔ beze změny prahů a klasifikace):

  1. `tasks/task_registry.record_outcome` — procesní součty hit / miss /
     ❔ unknown per smyčka; čte je `GET /api/health/ops`. ⭐ Idempotentní přes
     klíč `notif:<id>` (týž alarm dvakrát ⇒ ⛔ ne dva záznamy).
  2. `notification_log.extra["outcome_eval"]` — plaintext JSONB (⭐ záměrně
     dotazovatelný „pro budoucí model") s `vysledek` / `lead_min` / `zdroj` /
     `pocet_cteni` / `okno_min` / `kontrakt`. ⛔ Žádná migrace.

🔴🔴 ALARMOVÁ CESTA: obojí je **best-effort** a děje se **až ~90 min PO**
doručení, v téhle samostatné smyčce. Selhání zápisu se zaloguje a jede se dál
(`tests/test_vysledek_upozorneni_2026_09_24.py`).
⚖️ SOUHLAS `care_analytics` je fail-closed — ⛔ bez něj se ⛔ nezapíše nic, co
jde spojit s pacientem. ⛔ Doručení alarmu za tím zámkem ⛔ NENÍ (hlídá
`tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py`).
⭐ Vypínač: `TASK_OUTCOME_RECORDING_ENABLED=false`.

## 2026-09-25 — kontrakt v2: „nevíme“ ⛔ není „planý poplach“ (NEW01/NEW02/C16)

⭐⭐ Doktrína DK11: *„Naměřená 0 je výsledek; chybějící údaj je neznalost.“*
Verze v1 (24. 9.) zapsala ``miss`` i z JEDINÉHO čtení v okně a četla VŠECHNY
zdroje najednou (ruční glukometr i neprioritní senzor). Od v2:

  * **Pokrytí okna (NEW01):** ``miss`` jen když má klasifikační zdroj v celém
    okně [alarm, +60 min] max. mezeru ≤ 15 min (včetně začátku a konce okna).
    Jinak ❔ — sloupec ``outcome`` zůstane NULL a zkusí se znovu (dosync);
    ``na`` + ❔ ``unknown`` se zapíše, až okno vypadá z lookbacku
    (``NEVIME_UZAVRIT_PO``). ⭐ Naměřený ``hit`` (práh opravdu překročen)
    platí i z řídkých dat — jen ``miss`` potřebuje pokrytí.
  * **Jeden zdroj (NEW02, DK2):** klasifikuje se z PRIORITNÍHO zdroje
    (``user_profiles.data_source_preferences["cgm"]``), jinak z toho jediného
    / nejhustšího. Ruční glukometr, kalibrace a smazaná čtení ⛔ nevstupují
    (filtr jako ``glucose_reading_repo.list_recent_for_arbitration``).
    Záznam nese počet zdrojů, min/max po zdrojích a příznak ``rozpor``
    (> 1 mmol/l ve stejné chvíli) ⇒ rozpor = ❔ ``unknown``.
  * **Zásah (C16):** rescue v okně hypo alarmu ⇒ ⛔ ne ``miss`` (❔, ``na``).
  * Záznam v ``extra["outcome_eval"]`` má ``kontrakt = notif-outcome-v2-…``.
    ⛔ Staré v1 řádky se nepřepisují (vyhodnocují se jen řádky s
    ``outcome IS NULL``); při tréninku filtrovat podle ``kontrakt``.

🔴 Na doručení alarmu se ⛔ nic nemění — tohle je zpětné vyhodnocení ~90 min PO.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

# structlog get_logger jako zbytek backendu (kwargs v logu) — viz sesterské tasky.
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
# 2026-09-24: + record_outcome — procesní součet, JAK dopadla upozornění.
from tasks.task_registry import (
    OUTCOME_UNKNOWN as REG_UNKNOWN,
    TASK_NOTIFICATION_OUTCOME,
    record_error,
    record_outcome,
    record_success,
    record_tick,
)

# S-01 (AUDIT-CODEX-3 2026-07): multi-instance koordinace scheduler smyček
# přes Postgres advisory lock (single instance = zámek vždy volný → no-op).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

CHECK_INTERVAL_SEC = 30 * 60  # 30 min

# Vyhodnocovací okno po vyvolání notifikace + odklad, než začneme vyhodnocovat
# (okno musí doběhnout + rezerva na dosync CGM z mobilu/cloudu).
EVAL_WINDOW_MIN = 60
EVAL_AFTER_MIN = 90  # ~1.5 h — „older than ~1–2h" ze specu
# Starší notifikace neřešíme (ať donekonečna nerescanujeme staré NULL řádky).
MAX_LOOKBACK_DAYS = 14

_HYPO = 3.9  # mmol/L — klinická mez hypoglykémie
_DEFAULT_HIGH = 10.0  # mmol/L — fallback horní práh, když threshold chybí
_TOLERANCE = 0.5  # mmol/L — tolerance u obecného fallbacku (predicted vs. real)

# Model NotificationLog.outcome je String(20). Držíme se 3 hodnot ze specu.
OUTCOME_HIT = "hit"  # alarm/predikce se naplnil(a)
OUTCOME_MISS = "miss"  # nenaplnil(a) — planý poplach
OUTCOME_NA = "na"  # nelze vyhodnotit (chybí predikce, nezařaditelné)

# ── 2026-09-24: výsledek i pro DOHLED a pro MODELY A/B/C ───────────────────
#
# ⭐ Překlad lokálního slovníku na slovník registru. „na" (nelze vyhodnotit)
# ⇒ ❔ ``unknown``, ⛔ **NE** ``miss``. Planý poplach a nevyhodnotitelný případ
# ⛔ nesmí splynout — jinak by výpadek CGM vyrobil statistiku o planých
# poplaších a někdo by podle ní alarmy utlumil.
_NA_REGISTR: dict[str, str] = {
    OUTCOME_HIT: "hit",
    OUTCOME_MISS: "miss",
    OUTCOME_NA: REG_UNKNOWN,
}

#: Klíč v ``notification_log.extra`` (plaintext JSONB — ZÁMĚRNĚ dotazovatelný
#: „pro budoucí model", viz docstring ``models/notification_log``).
EXTRA_KLIC = "outcome_eval"
#: Verze tvaru záznamu. ⭐ Stejná disciplína jako
#: ``services/model_b_data_contract.MODEL_B_CONTRACT_VERSION`` — kdo trénuje,
#: musí poznat, podle jakých pravidel řádek vznikl. ⛔ Změna významu polí =
#: nová verze, ⛔ ne tiché přepsání.
#:
#: ⭐ 2026-09-25 (NEW01/NEW02/C16): v2 — ``miss`` jen při pokrytí okna,
#: klasifikace z jednoho (prioritního) zdroje, rozpor/zásah ⇒ ❔ ``unknown``,
#: nové klíče (viz :func:`_vyhodnot_okno`). ⛔ v1 řádky zůstávají, jak jsou.
VYSLEDEK_KONTRAKT_VERZE_V1 = "notif-outcome-v1-2026-09-24"
VYSLEDEK_KONTRAKT_VERZE = "notif-outcome-v2-2026-09-25"

# ── 2026-09-25: pravidla v2 ────────────────────────────────────────────────
#: Max. mezera mezi čteními klasifikačního zdroje (včetně začátku a konce
#: okna), aby šlo tvrdit ``miss``. 15 min = týž práh „mám data“ jako DK2
#: a ``cgm_source_priority.PREFERRED_STALE_AFTER``.
MAX_MEZERA_MIN = 15.0
#: Rozpor senzorů: dvě CGM ve stejné chvíli (± ``ROZPOR_SOUCASNE``) se liší
#: o víc než ``ROZPOR_MMOL`` (zadání NEW02: „> 1 mmol/l současně“).
ROZPOR_MMOL = 1.0
ROZPOR_SOUCASNE = timedelta(minutes=5)
#: Dokud dosync může přijít, nedostatek dat ⇒ zkusit znovu (outcome NULL).
#: Uzavřít jako ``na`` / ❔ až těsně předtím, než řádek vypadne z lookbacku
#: (STAV NEW01: „až když okno vypadne z lookbacku“) ⇒ ⛔ nic nezmizí potichu.
NEVIME_UZAVRIT_PO = timedelta(days=MAX_LOOKBACK_DAYS - 1)

#: Důvody ❔ v záznamu v2.
DUVOD_MALO_DAT = "malo_dat"
DUVOD_ROZPOR = "rozpor"
DUVOD_ZASAH = "zasah"
DUVOD_NEZARAZENO = "nezarazeno"


def _classify(
    ntype: Optional[str],
    cgm_value: Optional[float],
    predicted_value: Optional[float],
    threshold: Optional[float],
    values: list[float],
    extra: Optional[dict] = None,
) -> str:
    """Rozhodne outcome jedné notifikace z reálných CGM hodnot v okně.

    `values` je NEPRÁZDNÁ posloupnost CGM v okně [fired_at, +60min] (prázdný
    případ řeší volající skipem). `cgm_value` = glykemie v čase alarmu.
    `extra` = JSONB řádku (u obecného `post_meal` z něj čteme `alert_level`).
    """
    lo = min(values)
    hi = max(values)
    t = (ntype or "").lower()

    # V1-eval-fix (2026-07): post-meal notifikace (hlídání glykemie po jídle).
    # Dřív typy jako `post_meal` (bez hypo/low/high/hyper v názvu) propadaly do
    # obecného fallbacku → bez predikce vždy "na". Úroveň bereme z názvu typu
    # (`post_meal_high` / `post_meal_low`) NEBO z `extra.alert_level` (obecný
    # `post_meal`). Robustní k oběma variantám.
    alert_level = ""
    if isinstance(extra, dict):
        alert_level = str(extra.get("alert_level") or "").lower()
    if "post_meal" in t or "postmeal" in t:
        is_pm_high = ("high" in t) or ("hyper" in t) or ("high" in alert_level) or ("hyper" in alert_level)
        is_pm_low = ("low" in t) or ("hypo" in t) or ("low" in alert_level) or ("hypo" in alert_level)
        if is_pm_high:
            thr = threshold if threshold is not None else _DEFAULT_HIGH
            return OUTCOME_HIT if hi > thr else OUTCOME_MISS
        if is_pm_low:
            thr = threshold if threshold is not None else _HYPO
            return OUTCOME_HIT if lo < thr else OUTCOME_MISS
        # post_meal bez určené úrovně → spadne do obecného fallbacku níže.

    # --- hypo/low: čekáme reálný pokles pod 3.9 ----------------------------
    is_hypo = ("hypo" in t) or ("low" in t) or (
        predicted_value is not None and predicted_value < 4.0
    )
    if is_hypo:
        return OUTCOME_HIT if lo < _HYPO else OUTCOME_MISS

    # --- high/hyper: čekáme reálné překročení prahu ------------------------
    is_hyper = ("high" in t) or ("hyper" in t)
    if is_hyper:
        thr = threshold if threshold is not None else _DEFAULT_HIGH
        return OUTCOME_HIT if hi > thr else OUTCOME_MISS

    # --- obecný fallback: predicted_value vs. reálné CGM ve směru predikce --
    if predicted_value is not None and cgm_value is not None:
        if predicted_value < cgm_value:  # predikce poklesu
            return OUTCOME_HIT if lo <= predicted_value + _TOLERANCE else OUTCOME_MISS
        if predicted_value > cgm_value:  # predikce vzestupu
            return OUTCOME_HIT if hi >= predicted_value - _TOLERANCE else OUTCOME_MISS
        # predikce ≈ aktuální stav → naplní se, když se glykemie moc nehnula
        return OUTCOME_HIT if abs(hi - lo) <= _TOLERANCE else OUTCOME_MISS

    # Nezařaditelné (žádný typ hypo/hyper, chybí predikce) → nelze vyhodnotit.
    return OUTCOME_NA


def _prvni_potvrzeni(
    ntype: Optional[str],
    cgm_value: Optional[float],
    predicted_value: Optional[float],
    threshold: Optional[float],
    values: list[float],
    extra: Optional[dict],
) -> Optional[int]:
    """Index PRVNÍHO čtení, ve kterém se upozornění naplnilo (``hit``), jinak None.

    ⭐ PROČ PŘES PREFIXY a ⛔ ne vlastní podmínkou: kdybych tu zopakoval prahy
    (3.9 / threshold / tolerance), vznikly by DVĚ definice téhož a jednoho dne
    by se rozešly. Místo toho pouštím nezměněné :func:`_classify` na rostoucí
    předponu posloupnosti a beru první, kde vyjde ``hit`` — výsledek je tím
    pádem s klasifikací shodný z definice. Posloupnost má řádově jednotky až
    nízké desítky prvků (60 min CGM), takže na ceně ⛔ nezáleží.

    🪤 ⛔ NEVOLAT na miss/na — u nich žádné potvrzení neexistuje a smyčka by
    jen zbytečně běžela.
    """
    for i in range(1, len(values) + 1):
        if _classify(
            ntype, cgm_value, predicted_value, threshold, values[:i], extra
        ) == OUTCOME_HIT:
            return i - 1
    return None


# ═══════════════════════════════════════════════════════════════════════════
# 2026-09-25 — v2: pokrytí okna, jeden (prioritní) zdroj, rozpor, zásah
# ═══════════════════════════════════════════════════════════════════════════
#
# ⭐ Čisté funkce (bez DB) — :func:`_classify` a jeho prahy se ⛔ NEMĚNÍ;
# v2 jen rozhoduje, Z JAKÝCH dat se klasifikuje a KDY smí výsledek platit.


def _max_mezera_min(
    casy: list[datetime], w_start: datetime, w_end: datetime
) -> float:
    """Největší díra (min) v okně [w_start, w_end] — ⭐ včetně začátku a konce.

    Prázdné okno ⇒ celé okno. Body mimo okno se ignorují.
    """
    body = sorted(t for t in casy if t is not None and w_start <= t <= w_end)
    hrany = [w_start, *body, w_end]
    nejvic = max(
        (hrany[i + 1] - hrany[i]).total_seconds() for i in range(len(hrany) - 1)
    )
    return round(nejvic / 60.0, 1)


def _id_zdroje(source_value: Optional[str]) -> Optional[str]:
    """``glucose_readings.source`` → ID zdroje; ruční zadání ⇒ ``None``.

    Známé CGM ⇒ ID z registru (``libre_api`` → ``libre_linkup``). Neznámá
    hodnota ⇒ bere se jako VLASTNÍ zdroj (⛔ nic nezmizí potichu), ⛔ ale
    nikdy se nesloučí s jiným.
    """
    if not source_value or source_value == "manual":
        return None
    try:
        from services.cgm_source_priority import source_id_for_reading

        return source_id_for_reading(source_value) or source_value
    except Exception:  # noqa: BLE001
        return source_value


def _po_zdrojich(rows: list) -> dict[str, list]:
    """``[(value, ts, source), …]`` → ``{id_zdroje: [(value, ts, source), …]}``
    (chronologicky, bez ručních zadání)."""
    out: dict[str, list] = {}
    for r in rows:
        sid = _id_zdroje(r[2])
        if sid is None:
            continue
        out.setdefault(sid, []).append((float(r[0]), r[1], r[2]))
    for rady in out.values():
        rady.sort(key=lambda x: x[1])
    return out


def _vyber_zdroj(
    po_zdrojich: dict[str, list], preferovany: Optional[str]
) -> Optional[str]:
    """DK2: dvě CGM ⇒ prioritní; jen jedno ⇒ ten jeden. Bez nastavené priority
    ⇒ nejhustší zdroj (stabilně podle ID při shodě)."""
    if not po_zdrojich:
        return None
    if preferovany and preferovany in po_zdrojich:
        return preferovany
    return sorted(po_zdrojich, key=lambda s: (-len(po_zdrojich[s]), s))[0]


def _je_rozpor(po_zdrojich: dict[str, list]) -> bool:
    """Dvě CGM ve stejné chvíli (± 5 min, nejbližší bod) se liší o > 1 mmol/l."""
    ids = sorted(po_zdrojich)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            for va, ta, _ in po_zdrojich[a]:
                blizko = [
                    (abs((tb - ta).total_seconds()), vb)
                    for vb, tb, _ in po_zdrojich[b]
                    if abs((tb - ta).total_seconds()) <= ROZPOR_SOUCASNE.total_seconds()
                ]
                if not blizko:
                    continue
                _, vb = min(blizko)
                if abs(va - vb) > ROZPOR_MMOL:
                    return True
    return False


def _je_hypo_smer(
    ntype: Optional[str],
    cgm_value: Optional[float],
    predicted_value: Optional[float],
    extra: Optional[dict],
) -> bool:
    """Varuje alarm před POKLESEM? (Jen tam má rescue smysl jako zásah.)"""
    t = (ntype or "").lower()
    level = ""
    if isinstance(extra, dict):
        level = str(extra.get("alert_level") or "").lower()
    if any(k in t for k in ("hypo", "low", "fall")) or any(
        k in level for k in ("hypo", "low")
    ):
        return True
    if predicted_value is not None:
        if predicted_value < 4.0:
            return True
        if cgm_value is not None and predicted_value < cgm_value:
            return True
    return False


def _je_stabilni_predikce(
    ntype: Optional[str],
    cgm_value: Optional[float],
    predicted_value: Optional[float],
    extra: Optional[dict],
) -> bool:
    """Obecný fallback „predikce ≈ aktuální“ — ``hit`` tam vyjde i z jediného
    bodu (rozptyl 0), takže ⛔ NENÍ naměřené potvrzení a potřebuje pokrytí."""
    t = (ntype or "").lower()
    level = ""
    if isinstance(extra, dict):
        level = str(extra.get("alert_level") or "").lower()
    if any(k in t for k in ("hypo", "low", "high", "hyper")):
        return False
    if ("post_meal" in t or "postmeal" in t) and any(
        k in level for k in ("hypo", "low", "high", "hyper")
    ):
        return False
    if predicted_value is None or cgm_value is None or predicted_value < 4.0:
        return False
    return predicted_value == cgm_value


def _vyhodnot_okno(
    *,
    ntype: Optional[str],
    cgm_value: Optional[float],
    predicted_value: Optional[float],
    threshold: Optional[float],
    extra: Optional[dict],
    rows: list,
    w_start: datetime,
    w_end: datetime,
    preferovany: Optional[str],
    zasah: bool,
    uzavrit: bool,
) -> dict:
    """Vyhodnocení jednoho okna podle kontraktu v2. ⛔ Nikdy nevyhodí na datech.

    Vrací dict:
      * ``sloupec`` — hodnota pro ``notification_log.outcome``
        (``hit`` / ``miss`` / ``na``) nebo ``None`` = zatím nevíme, zkusit znovu;
      * ``outcome`` — lokální slovník pro :func:`_zapis_vysledek`;
      * ``lead_min`` / ``zdroj`` / ``pocet_cteni`` — pole v1;
      * ``doplnek`` — pole v2 do ``extra["outcome_eval"]``.
    """
    po_zdrojich = _po_zdrojich(rows)
    sid = _vyber_zdroj(po_zdrojich, preferovany)
    rady = po_zdrojich.get(sid, []) if sid else []
    values = [v for v, _, _ in rady]
    mezera = _max_mezera_min([t for _, t, _ in rady], w_start, w_end)
    pokryti_ok = bool(rady) and mezera <= MAX_MEZERA_MIN
    rozpor = _je_rozpor(po_zdrojich)

    zaklad = (
        _classify(ntype, cgm_value, predicted_value, threshold, values, extra)
        if values else None
    )

    lead_min = None
    zdroj = None
    if zaklad == OUTCOME_HIT:
        idx = _prvni_potvrzeni(
            ntype, cgm_value, predicted_value, threshold, values, extra
        )
        if idx is not None:
            potvrzeni_at = rady[idx][1]
            zdroj = rady[idx][2]
            if potvrzeni_at is not None and w_start is not None:
                lead_min = round((potvrzeni_at - w_start).total_seconds() / 60.0, 1)

    hypo_smer = _je_hypo_smer(ntype, cgm_value, predicted_value, extra)
    namereny_hit = zaklad == OUTCOME_HIT and not _je_stabilni_predikce(
        ntype, cgm_value, predicted_value, extra
    )

    duvod: Optional[str] = None
    if rozpor:
        sloupec, outcome, duvod = OUTCOME_NA, OUTCOME_NA, DUVOD_ROZPOR
    elif zasah and hypo_smer and zaklad != OUTCOME_HIT:
        sloupec, outcome, duvod = OUTCOME_NA, OUTCOME_NA, DUVOD_ZASAH
    elif zaklad == OUTCOME_HIT and (pokryti_ok or namereny_hit):
        sloupec = outcome = OUTCOME_HIT
    elif zaklad == OUTCOME_MISS and pokryti_ok:
        sloupec = outcome = OUTCOME_MISS
    elif zaklad == OUTCOME_NA:
        # Nezařaditelný typ / chybí predikce — ⛔ data nepomůžou (jako v1: „na“).
        sloupec, outcome, duvod = OUTCOME_NA, OUTCOME_NA, DUVOD_NEZARAZENO
    elif uzavrit:
        # Dosync už nepřijde ⇒ ❔ natrvalo. ⛔ Ne miss, ⛔ ne tiché zmizení.
        sloupec, outcome, duvod = OUTCOME_NA, OUTCOME_NA, DUVOD_MALO_DAT
    else:
        sloupec, outcome, duvod = None, OUTCOME_NA, DUVOD_MALO_DAT

    if outcome != OUTCOME_HIT:
        lead_min = None
        zdroj = None

    return {
        "sloupec": sloupec,
        "outcome": outcome,
        "lead_min": lead_min,
        "zdroj": zdroj,
        "pocet_cteni": len(values),
        "doplnek": {
            "pokryti_ok": pokryti_ok,
            "max_mezera_min": mezera,
            "zdroj_klasifikace": sid,
            "pocet_zdroju": len(po_zdrojich),
            "zdroje": {
                s: {
                    "min": round(min(v for v, _, _ in r), 2),
                    "max": round(max(v for v, _, _ in r), 2),
                    "n": len(r),
                }
                for s, r in sorted(po_zdrojich.items())
            },
            "rozpor": rozpor,
            "zasah": bool(zasah),
            "duvod": duvod,
            # Co by řekl sám klasifikační zdroj (pro modely; ❔ = None).
            "vysledek_zdroje": _NA_REGISTR.get(zaklad) if zaklad else None,
        },
    }


def _zapis_vysledek(
    *,
    notif_id: Optional[int],
    outcome: str,
    souhlas: bool,
    lead_min: Optional[float] = None,
    zdroj: Optional[str] = None,
    pocet_cteni: Optional[int] = None,
    doplnek: Optional[dict] = None,
) -> Optional[dict]:
    """BEST-EFFORT záznam výsledku. Vrací dict do ``extra`` nebo ``None``.

    ⭐ 2026-09-25 (v2): ``doplnek`` = pole v2 z :func:`_vyhodnot_okno`
    (pokrytí, zdroje, rozpor, zásah, důvod ❔). Přidávají se k základním
    klíčům v1 (⛔ žádný z nich nemění význam — jen ``vysledek`` nově může být
    ❔ i tam, kde v1 řekla ``miss``; proto nová verze kontraktu).

    🔴🔴 ⛔ NIKDY NEVYHODÍ. Volá se **až PO** doručení upozornění (o ~90 min
    později, v samostatné smyčce) ⇒ ⛔ nemůže shodit, zdržet ani umlčet alarm.
    Jakákoli výjimka se zaloguje a jede se dál. Pojistka:
    ``tests/test_vysledek_upozorneni_2026_09_24.py``.

    ⚖️ ``souhlas`` = má uživatel ``care_analytics``? ⛔ Bez něj se ⛔ nezapíše
    NIC, co jde spojit s pacientem — ⛔ ani do registru (i když ten sám o sobě
    pacienta nenese, jeho jediným zdrojem je tenhle konkrétní člověk).
    🔴 ⚠️ Tenhle zámek je ⛔ VÝHRADNĚ na ZÁZNAMU VÝSLEDKU. Doručení alarmu za
    ním ⛔ NIKDY není — ta cesta je jinde (``routers/notifications``,
    ``tasks/proactive_alerts_monitor``) a hlídá ji
    ``tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py``.
    """
    try:
        # ⭐ JEDEN přepínač na celou věc (config TASK_OUTCOME_RECORDING_ENABLED).
        # Vypnuto ⇒ ⛔ ani součet v registru, ⛔ ani klíč v `extra`. Vyhodnocení
        # samo (sloupec `outcome`) i alarmy běží ⛔ beze změny.
        from config import settings

        if not getattr(settings, "task_outcome_recording_enabled", False):
            return None
        if not souhlas:
            return None
        v_registru = _NA_REGISTR.get(outcome, REG_UNKNOWN)
        # Idempotence: klíč = konkrétní řádek notifikace. Týž alarm vyhodnocený
        # dvakrát ⇒ JEDEN záznam (registr si klíč pamatuje).
        record_outcome(
            TASK_NOTIFICATION_OUTCOME,
            v_registru,
            key=f"notif:{notif_id}" if notif_id is not None else None,
        )
        # ⭐ Tvar pro MODELY A/B/C: co se předpovědělo (predicted_value /
        # threshold / type jsou už sloupce řádku), co se stalo (`vysledek`),
        # JAK DLOUHO PŘEDEM (`lead_min`) a JAKÝ BYL ZDROJ (`zdroj`).
        # ⛔ Žádné user_id ani volný text — řádek sám je user-scoped a `extra`
        # je záměrně plaintext/dotazovatelné (viz models/notification_log).
        zaznam = {
            "vysledek": v_registru,
            "lead_min": lead_min,
            "zdroj": zdroj,
            "pocet_cteni": pocet_cteni,
            "okno_min": EVAL_WINDOW_MIN,
            "kontrakt": VYSLEDEK_KONTRAKT_VERZE,
        }
        if doplnek:
            # ⛔ doplněk nesmí přepsat základní klíče (vysledek/kontrakt…).
            for k, v in doplnek.items():
                zaznam.setdefault(k, v)
        return zaznam
    except Exception as e:  # noqa: BLE001 — ⛔ zápis výsledku ⛔ nesmí nic shodit
        try:
            logger.warning(
                "notif_outcome.record_failed",
                notif_id=notif_id,
                chyba=type(e).__name__,
            )
        except Exception:
            pass
        return None


async def _ma_souhlas_care_analytics(db, user_id: int) -> bool:
    """⚖️ Má uživatel ``care_analytics``? ⭐ FAIL-CLOSED — když se nejde zeptat,
    ⛔ nezapisuje se.

    ⚠️ ⛔ Pozor na záměnu s ``utils/consent_pro_ulohy`` (fail-OPEN): tam jde
    o SBĚR CGM, jehož zastavení = noc bez alarmů. ⭐ Tady jde o MĚŘENÍ
    úspěšnosti — jeho výpadek ⛔ nikomu neublíží, takže smí být přísné.

    ⭐ Proč ``care_analytics`` a ⛔ ne ``model_training``: tohle je analytika
    vlastní péče uvnitř appky (text účelu doslova jmenuje *„statistiky, vzorce,
    alerty"*). Do trénovacích sad se ⛔ nic nedostane tudy — tam vede
    ``services/consent_data_gate`` (``model_training``), který se ptá znovu.
    ⇒ DVĚ brány za sebou, ⛔ ne jedna. (Nový účel by musel mít vlastní právní
    text — viz ``models/consent_purpose``.)
    """
    try:
        from models.consent_purpose import ConsentPurpose
        from services.consent_service import ConsentService

        return await ConsentService(db).has_consent(
            user_id, ConsentPurpose.CARE_ANALYTICS.value
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "notif_outcome.consent_check_failed",
            user_id=user_id,
            chyba=type(e).__name__,
        )
        return False


async def _preferovany_zdroj(db, user_id: int) -> Optional[str]:
    """ID prioritního CGM zdroje (režim ``prefer``), jinak ``None``.

    ⭐ Tatáž preference a tentýž parser jako kalkulačka
    (``cgm_source_priority.parse_preference``). Selhání ⇒ ``None`` (⛔ nepadat).
    """
    try:
        from models.user_profile import UserProfile
        from services.cgm_source_priority import parse_preference

        prefs = (
            await db.execute(
                select(UserProfile.data_source_preferences).where(
                    UserProfile.user_id == user_id
                )
            )
        ).scalar()
        pref = parse_preference(prefs)
        return None if pref.is_latest else pref.preferred
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "notif_outcome.preference_failed", user_id=user_id, chyba=type(e).__name__
        )
        return None


async def _casy_zasahu(db, user_id: int, od: datetime, do: datetime) -> list[datetime]:
    """Časy nesmazaných rescue záznamů (léčba hypa) v [od, do].

    Selhání ⇒ ``[]`` — horší případ je pak jako v1 (⛔ nic se neztratí,
    jen se zásah nepozná).
    """
    try:
        from models.rescue_event import RescueEvent

        r = await db.execute(
            select(RescueEvent.timestamp).where(
                RescueEvent.user_id == user_id,
                RescueEvent.is_deleted == False,  # noqa: E712
                RescueEvent.timestamp >= od,
                RescueEvent.timestamp <= do,
            )
        )
        return [t for t in r.scalars().all() if t is not None]
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "notif_outcome.rescue_failed", user_id=user_id, chyba=type(e).__name__
        )
        return []


async def _evaluate_user(user_id: int) -> int:
    """Vyhodnotí čekající notification outcomes jednoho uživatele. Vrací počet."""
    from database import AsyncSessionLocal
    from models.glucose_reading import GlucoseReading
    from models.notification_log import NotificationLog

    now = datetime.now(timezone.utc)
    eval_before = now - timedelta(minutes=EVAL_AFTER_MIN)
    lookback_after = now - timedelta(days=MAX_LOOKBACK_DAYS)

    async with AsyncSessionLocal() as db:
        notif_r = await db.execute(
            select(NotificationLog).where(
                NotificationLog.user_id == user_id,
                NotificationLog.outcome.is_(None),
                NotificationLog.fired_at <= eval_before,
                NotificationLog.fired_at >= lookback_after,
            )
        )
        notifs = list(notif_r.scalars().all())
        if not notifs:
            return 0

        # ⚖️ 2026-09-24: souhlas se ptá JEDNOU za uživatele (⛔ ne za každý
        # řádek) — a JEN kvůli novému záznamu výsledku. Sloupec
        # ``notification_log.outcome`` se plní dál bez ohledu na něj (je starší
        # než tahle změna a chová se beze změny).
        souhlas = await _ma_souhlas_care_analytics(db, user_id)

        # ⭐ 2026-09-25 (v2, DK2): prioritní CGM zdroj a časy zásahů (rescue)
        # JEDNOU za uživatele. Selhání ⇒ bez priority / bez zásahů (⛔ nepadat).
        preferovany = await _preferovany_zdroj(db, user_id)
        zasahy = await _casy_zasahu(db, user_id, lookback_after, now)
        uzavrit_pred = now - NEVIME_UZAVRIT_PO

        processed = 0
        for n in notifs:
            w_start = n.fired_at
            w_end = n.fired_at + timedelta(minutes=EVAL_WINDOW_MIN)

            # Následná SENZOROVÁ čtení v okně. ⭐ 2026-09-25 (v2): filtry jako
            # ``glucose_reading_repo.list_recent_for_arbitration`` — bez
            # smazaných, bez kalibrací, bez ručních zadání (prst ⛔ není
            # průběžné měření a pokrytí okna z něj nevznikne), nic z budoucnosti.
            rows_r = await db.execute(
                select(
                    GlucoseReading.value,
                    GlucoseReading.timestamp,
                    GlucoseReading.source,
                )
                .where(
                    GlucoseReading.user_id == user_id,
                    GlucoseReading.is_deleted == False,  # noqa: E712
                    GlucoseReading.is_calibration == False,  # noqa: E712
                    GlucoseReading.source != "manual",
                    GlucoseReading.timestamp >= w_start,
                    GlucoseReading.timestamp <= w_end,
                    GlucoseReading.timestamp <= now,
                )
                .order_by(GlucoseReading.timestamp.asc())
            )
            rows = list(rows_r.all())

            # extra = plain JSONB (revert D-02 → NEšifrované). Čteme přímo do
            # lokální proměnné; n.extra nemutujeme na místě.
            extra_plain = n.extra
            v2 = _vyhodnot_okno(
                ntype=n.type,
                cgm_value=n.cgm_value,
                predicted_value=n.predicted_value,
                threshold=n.threshold,
                extra=extra_plain,
                rows=rows,
                w_start=w_start,
                w_end=w_end,
                preferovany=preferovany,
                zasah=any(w_start <= t <= w_end for t in zasahy),
                uzavrit=n.fired_at <= uzavrit_pred,
            )
            if v2["sloupec"] is None:
                # ❔ Zatím nevíme (málo dat) → zkusíme příště (dosync), dokud
                # řádek nedojde k ``NEVIME_UZAVRIT_PO``. ⛔ Předčasně nic.
                continue

            n.outcome = v2["sloupec"]
            n.evaluated_at = now
            processed += 1

            # ── 2026-09-24: BEST-EFFORT záznam výsledku ────────────────────
            # 🔴 Celý blok je obalený try/except a ⛔ nic z něj ⛔ nesmí shodit
            # vyhodnocení ani (o 90 min dřív doručený) alarm.
            try:
                zaznam = _zapis_vysledek(
                    notif_id=n.id,
                    outcome=v2["outcome"],
                    souhlas=souhlas,
                    lead_min=v2["lead_min"],
                    zdroj=v2["zdroj"],
                    pocet_cteni=v2["pocet_cteni"],
                    doplnek=v2["doplnek"],
                )
                if zaznam is not None:
                    # ⚠️ NOVÝ dict (⛔ ne mutace na místě) — JSONB sloupec pozná
                    # změnu spolehlivě jen při přiřazení. Původní klíče z
                    # alarmové cesty zůstávají nedotčené.
                    n.extra = {**(extra_plain or {}), EXTRA_KLIC: zaznam}
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "notif_outcome.enrich_failed",
                    notif_id=getattr(n, "id", None),
                    chyba=type(e).__name__,
                )

        if processed:
            await db.commit()
            logger.info("notif_outcome.evaluated", user_id=user_id, count=processed)
        return processed


async def check_all_users() -> int:
    """Jeden tik — fan-out přes VŠECHNY uživatele (multi-user). Vrací počet vyhodnocených."""
    from database import AsyncSessionLocal
    from models.user import User

    async with AsyncSessionLocal() as db:
        # AUD7-018 (2026-07): analyzuj JEN aktivní účty. Deaktivace nastaví
        # users.is_active=False (data_subject_service.deactivate); bez filtru
        # by na deaktivovaném účtu dál běžela analýza/integrace/notifikace.
        result = await db.execute(
            select(User.id).where(User.is_active == True)  # noqa: E712
        )
        user_ids = [r[0] for r in result.fetchall()]

    total = 0
    for uid in user_ids:
        try:
            total += await _evaluate_user(uid)
        except Exception as e:
            logger.error(f"notif_outcome.check_error user={uid}: {e}")
    if total > 0:
        logger.info("notif_outcome.batch_complete", total_evaluated=total)
    return total


async def schedule_notification_outcome_monitor() -> None:
    """Hlavní smyčka — běží každých CHECK_INTERVAL_SEC. Startuje se přes
    asyncio.create_task v main.py (vedle ostatních monitorů)."""
    logger.info(
        "notification_outcome_monitor.started", interval_sec=CHECK_INTERVAL_SEC
    )
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_NOTIFICATION_OUTCOME, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_NOTIFICATION_OUTCOME) as got_lock:
                if got_lock:
                    processed = await check_all_users()
                else:
                    logger.info("notification_outcome_monitor.skip_locked")
                    processed = 0
            record_success(TASK_NOTIFICATION_OUTCOME, processed=processed or 0)
        except Exception as e:
            record_error(TASK_NOTIFICATION_OUTCOME, e)
            logger.error(f"notification_outcome_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
