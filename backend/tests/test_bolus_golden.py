"""AUD8-019 (AUDIT #8, P1): golden / E2E testova sada pro BOLUS KALKULACKU.

PROC EXISTUJE
-------------
``services/bolus_calculator_service.suggest_dose()`` a ``confirm_suggestion()``
jsou klinicke jadro projektu. Audit #8
zjistil, ze pro ne NEEXISTUJE dedikovana golden sada — jen nekolik bodovych
regresnich testu k jednotlivym audit-fixum. Kombinace ICR + korekce + IOB +
stale CGM + guardraily tak mohla zregresovat bez jakehokoli gate.

Tento modul je ten gate. Kazdy test ma u sebe komentar PROC je klinicky
dulezity. Testy popisuji SKUTECNE chovani kodu (overene ctenim + spustenim),
NE zbozne prani — kde se chovani zda sporne, je to oznaceno `xfail` nebo
komentarem NALEZ, a NIC se neopravuje (matematika davky se nemeni).

JAK SPOUSTET
------------
    cd backend && python -m pytest tests/test_bolus_golden.py -q

Testy NEVYZADUJI PostgreSQL — DB vrstva je mockovana (FakeDb/FakeResult) a
session-scoped PG fixture `setup_schema` z conftest.py je pro tento modul
prepsana no-op verzi (stejny vzor jako tests/test_audit_fixes_2026_06.py).
Cast testu (sekce A/B/C/G) je ciste funkcni a nesaha na DB vubec.

CO POKRYVA
----------
  A  guardraily — ciste matematicke jadro `_apply_shared_guardrails`
  B  cerstvost CGM — `_is_cgm_stale` (stale / future / chybejici)
  C  IOB autorita — `_reconcile_iob_authority` (offline / nesync. davka)
  D  ISF + cilova glykemie — `_get_correction_params` (nedefaultni profil)
  E  golden E2E `suggest_dose` — MIDI vetev, ICR vetev, guardraily, hypo,
     mixed insulin, stale CGM, offline davka
  F  `confirm_suggestion` — idempotence/replay + fail-closed revalidace
  G  API schema — limity sacharidu, zaporne/nulove hodnoty

NALEZY — VSECHNY TRI OPRAVENY 2026-07-31 (davkova matematika NEDOTCENA):
  * NALEZ-1  `midi_avg` bylo pri portions != 1 nekonzistentni s pouzitou
             davkou (meal_dose = midi_avg × portions²). Opraveno: midi_avg =
             prumer prvnich davek = davka na JEDNU porci. Meni se jen
             reportovane/ukladane cislo, davka ne.
             (test_midi_avg_is_consistent_with_meal_dose_for_multiple_portions)
  * NALEZ-2  confirm vracel 409 pri JAKEKOLI nove/zmenene davce — vcetne te
             prave pichnute podle navrhu → blok parovani davka↔jidlo byl v
             beznem toku nedosazitelny. Opraveno: z poctu se vylucuje davka
             s `bolus_suggestion_id == suggestion_id`, `is_prime` a
             `is_deleted`. Bezpecnost drzi prisnejsi kontroly IOB.
             (test_confirm_dose_check_excludes_own_dose_prime_and_deleted,
              test_confirm_still_refuses_when_an_unrelated_dose_changed,
              test_confirm_normal_flow_inject_sync_confirm_reaches_dose_pairing)
  * NALEZ-3  confirm vracel 409 pri JAKEMKOLI novem CGM ctení (kadence 5 min
             vs TTL 5 min). Opraveno: misto poctu radku se cte HODNOTA
             nejnovejsiho mereni a blokuje se jen materialni zmena
             (> 0.5 mmol/L nebo prekroceni hranice guardrailu 3.9 / 4.5).
             (test_confirm_cgm_check_reads_newest_value_not_row_count a dalsi)
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import services.dose_enrichment as dose_enrichment
import services.meal_protocol_service as mps
from routers.bolus_calculator import (
    CARBS_ABSOLUTE_MAX_G,
    CARBS_DEFAULT_MAX_G,
    PORTIONS_ABSOLUTE_MAX,
    PORTIONS_MIN_VALUE,
    ConfirmRequest,
    SuggestRequest,
    _enforce_carbs_limit,
)
import routers.bolus_calculator as bc_router
from fastapi import HTTPException
from pydantic import ValidationError
from services import bolus_calculator_service as bcs
from utils.i18n import translator
from utils.validation_messages import describe_validation_errors
from utils.time_utils import PRAGUE_TZ

_TR = translator("cs")


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — golden sada nepotrebuje realnou DB."""
    yield


# ── V2c-B (25. 9. 2026, K5-2): vypočtený ISF mimo FakeDb ────────────────────
# ⭐ Rozhodnutí majitele K5-2 (KOLO-4.md): pořadí ISF je nově „vypočtený (blok →
# den) → ruční (jen zadaný) → 100/TDD". Vypočtený ISF se čte přes kontrakt V2c-A
# `isf_service.odhad_isf` (+ blok dne v zóně pacienta) v jediné funkci
# `bcs._nacti_vypocteny_isf`. Ta by z FakeDb spotřebovala 3 připravené výsledky
# navíc. Golden sada testuje ruční ISF / 100/TDD ⇒ pro ni „žádné čisté
# korekce" (blok odpoledne, 0 korekcí). Pořadí a počet OSTATNÍCH dotazů zůstává
# kontraktem jako dřív. Výběr podle vypočteného ISF testuje
# `tests/test_isf_vyber_blok_2026_09_2x.py` (skutečná DB) a sekce D níž.
def prazdny_odhad_isf():
    from services import isf_service as _isf
    return _isf.IsfOdhad(
        bloky={b: _isf._uroven([], _isf.MIN_KOREKCI_BLOK) for b in _isf.BLOKY},
        den=_isf._uroven([], _isf.MIN_KOREKCI_DEN),
        k_okamziku=datetime.now(timezone.utc),
        okno_dni=_isf.ODHAD_OKNO_DNI,
    )


@pytest.fixture(autouse=True)
def bez_vypocteneho_isf(monkeypatch):
    """Autouse: `_nacti_vypocteny_isf` bez DB ⇒ (odpoledne, 0 korekcí, 0 korekcí).

    Sady, které si FakeDb berou odsud, fixturu importují spolu s ní."""
    async def _nic(db, user_id, now):
        return "odpoledne", prazdny_odhad_isf(), prazdny_odhad_isf()
    monkeypatch.setattr(bcs, "_nacti_vypocteny_isf", _nic)


# ═════════════════════════════════════════════════════════════════════════════
# Fake DB vrstva
# ═════════════════════════════════════════════════════════════════════════════

class FakeResult:
    """Napodobuje vysledek `await db.execute(...)` v ruznych tvarech."""

    def __init__(self, *, scalars_all=None, scalar=None, fetchone=None,
                 scalar_one_or_none=None):
        self._scalars_all = scalars_all if scalars_all is not None else []
        self._scalar = scalar
        self._fetchone = fetchone
        self._soon = scalar_one_or_none

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._scalars_all))

    def scalar(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._soon

    def fetchone(self):
        return self._fetchone


class FakeDb:
    """Vraci pripravene FakeResult v poradi volani db.execute().

    ``remaining`` na konci testu MUSI byt 0 — jinak service provedl min dotazu,
    nez test ocekaval (nebo naopak vyhodi AssertionError, kdyz jich provede
    vic). Tim je pocet DB dotazu soucasti kontraktu: tichy pridany dotaz do
    klinicke cesty shodi golden test a vynuti si vedome prepocitani.
    """

    def __init__(self, results):
        self._results = list(results)
        self.consumed = 0
        self.added = []
        self.committed = False
        # AUD8-019: zachycene SELECTy — FakeDb zadne SQL nespousti, takze
        # WHERE klauzule revalidacnich dotazu se overuje ctenim zkompilovaneho
        # statementu (viz `_compiled`).
        self.statements = []

    async def execute(self, *args, **kwargs):
        if not self._results:
            raise AssertionError(
                f"suggest/confirm provedl vice db.execute() nez test pripravil "
                f"(spotrebovano {self.consumed})"
            )
        self.consumed += 1
        self.statements.append(args[0] if args else None)
        return self._results.pop(0)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def flush(self):
        pass

    async def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = 999

    @property
    def remaining(self) -> int:
        return len(self._results)


# ── stavebni kameny testovacich dat ──────────────────────────────────────────

def _proto(amount: float, linked: bool = True):
    """Uspesny MealProtocol s jednim bolusem (volitelne linknutym na jidlo)."""
    action = {"type": "bolus", "amount": amount}
    if linked:
        action["linked_to"] = "this_meal"
    return SimpleNamespace(actions=[action])


def _profile_row(*, isf_manual=2.0, target_postmeal=6.0,
                 target_low=4.0, target_high=8.0):
    """Radek user_profiles tak, jak ho cte `_get_correction_params`."""
    return SimpleNamespace(
        target_low=target_low, target_high=target_high,
        target_postmeal=target_postmeal, isf_manual=isf_manual,
    )


def _tdd_doses(units_per_day: float, days: int, insulin_type: str = "rapid"):
    """Davky, ktere daji `_get_tdd_stats` presne (units_per_day, days).

    Jedna davka na den, 12 h pred „ted" a dal po MISTNICH hodinach (Praha) →
    kazda davka jiny mistni den i pres zmenu casu. K-DST-1 (30. 10. 2026):
    drive krok 24 h v UTC ⇒ po konci letniho casu pri behu 11:00–11:59 SEC
    dve davky v jednom mistnim dni ⇒ 13 dnu misto 14 (STOP A3 run3 c. 2).

    K-Z133-1 (majitel 3. 11. 2026, „1 -> jednoznacne A“): TDD se pocita jen
    z UZAVRENYCH dnu (vcera … dnes-14) ⇒ davka i lezi v 12:00 mistniho dne
    dnes-1-i (drive „ted - i dni - 12 h“ = odpoledne DNESNI den ⇒ po zmene by
    vypadla a pocet dnu by zavisel na hodine behu). Hodnoty TDD i pocty dnu,
    ktere testy ocekavaji, zustavaji STEJNE — meni se jen umisteni testovych dat.
    """
    dnes = datetime.now(PRAGUE_TZ).date()
    out = []
    for i in range(days):
        den = dnes - timedelta(days=1 + i)
        out.append(SimpleNamespace(
            insulin_type=insulin_type,
            amount=units_per_day,
            timestamp=datetime(den.year, den.month, den.day, 12, 0,
                               tzinfo=PRAGUE_TZ),
        ))
    return out


async def _no_pizza(db, user_id, meal_id, **kwargs):
    # `**kwargs` od 2026-09-02: kalkulacka pizza detekci nove predava kontext
    # porce (`portion_multiplier`, `catalog_portion_value`) kvuli prepoctu
    # DRUHE davky. Golden testy overuji PRVNI davku — ta se nezmenila, takze
    # se kontext jen spolkne.
    return {"detected": False}


def _server_iob(value: float):
    """Izolace serveroveho IOB (2 DB dotazy + biexp model) — stejny vzor jako
    v tests/test_audit_fixes_2026_06.py. Golden testy overuji MATEMATIKU DAVKY,
    ne IOB model (ten ma vlastni sit v tests/test_iob_model.py)."""
    async def _inner(db, user_id):
        return value
    return _inner


def _fresh_cgm_ts():
    """Timestamp CGM, ktery je bezpecne uvnitr 15min okna cerstvosti."""
    return datetime.now(timezone.utc) - timedelta(minutes=2)


# ═════════════════════════════════════════════════════════════════════════════
# A. GUARDRAILY — ciste matematicke jadro `_apply_shared_guardrails`
#    (bez DB, bez mocku — nejcennejsi cast gate: bezi kdekoli a je exaktni)
# ═════════════════════════════════════════════════════════════════════════════

def test_clinical_constants_are_pinned():
    """Klinicke konstanty jsou soucast SPECIFIKACE, ne implementacni detail.

    U klinickeho jadra musi kazda zmena techle cisel projit vedomym
    rozhodnutim (a zmenou tohoto testu), ne tichym commitem. Zbytek sady
    testuje SEMANTIKU hranic (ostre vs. neostre) prave proti temto konstantam,
    takze bez tohoto testu by posun hodnoty prosel."""
    # B2 (majitel 1. 10. 2026, A2): tvrdy strop 30 U (do B2 20 U) +
    # upozorneni nad 40 % TDD (jen upozorneni, davku nemeni).
    assert bcs.ABSOLUTE_MAX_BOLUS_U == 30.0            # U na jeden bolus
    assert bcs.TDD_WARNING_FRACTION == 0.4             # podil TDD pro upozorneni
    assert bcs.CGM_FRESH_MAX_AGE_MIN == 15             # min (3 zmeskane body)
    assert bcs.IOB_AUTHORITY_MAX_UNSEEN_U == 0.5       # U (krok pera)
    assert bcs.IOB_REVALIDATION_TOLERANCE_U == 0.3     # U
    assert bcs.MIN_TDD_DAYS_FOR_FALLBACK == 5          # dnu s daty
    assert bcs.BOLUS_SUGGESTION_TTL == timedelta(minutes=5)
    # NALEZ-3: tolerance revalidace glykemie pri potvrzeni (mmol/L) +
    # hranice, na kterych kalkulacka meni chovani (G3 hypo blok / G4 ×0.8)
    assert bcs.CGM_REVALIDATION_TOLERANCE_MMOL == 0.5
    assert bcs._CGM_DECISION_THRESHOLDS == (3.9, 4.5)


def test_g4_low_glucose_boundary_exactly_45_does_not_reduce():
    """G4 hranice je OSTRA (< 4.5). Presne 4.5 uz NENI "nizka glykemie".

    Klinicky: posun hranice o 0.1 mmol/L meni davku o 20 % u kazdeho jidla
    v pasmu 4.5–5.0 — musi byt pribita testem."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        5.0, relative_cap=None, cap_label="t",
        current_cgm=4.5, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert dose == 5.0
    assert "G4_low_glucose_warning" not in g


def test_g4_low_glucose_just_below_boundary_reduces_by_20_pct():
    """CGM 4.49 → davka × 0.8. Doplnek predchoziho testu z druhe strany."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        5.0, relative_cap=None, cap_label="t",
        current_cgm=4.49, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert dose == 4.0
    assert "G4_low_glucose_warning" in g
    assert _TR("bolus.low_cgm") in w


def test_g4_is_applied_before_g1_relative_cap():
    """PORADI guardrailu je klinicky vyznamne.

    G4 (×0.8) MUSI bezet PRED G1 (relativni strop). Kdyby se poradi otocilo,
    dostal by pacient pri nizke glykemii jeste o 20 % mensi davku, nez ma
    dostat (8.0 → 6.4). Test je konstruovan tak, ze obe poradi daji JINY
    vysledek: G4-first = 8.0 (a G1 se vubec nespusti), G1-first = 6.4."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        10.0, relative_cap=8.0, cap_label="t",
        current_cgm=4.0, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert dose == 8.0
    assert "G4_low_glucose_warning" in g
    assert "G1_max_dose_cap" not in g


def test_g1_relative_cap_caps_and_reports():
    """G1: davka nikdy nesmi prekrocit 2× historicky prumer / 2× ICR davku."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        34.0, relative_cap=12.0, cap_label=_TR("bolus.cap.average"),
        current_cgm=8.0, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert dose == 12.0
    assert "G1_max_dose_cap" in g


def test_g2_kombiob_boundary_exactly_at_40_pct_tdd_is_allowed():
    """G2 hranice: IOB + davka == 40 % TDD je JESTE povoleno (ostre >).

    IOB 3.0 + davka 5.0 = 8.0 = 0.4 × TDD 20 → nesmi se nic orezavat."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        5.0, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=3.0, tdd=20.0, guardrails=g, warnings=w)
    assert dose == 5.0
    assert g == []


def test_g2_kombiob_limit_trims_dose_to_headroom():
    """Tesne nad hranici se davka orizne presne na zbyvajici prostor.

    Klinicky: tohle je hlavni pojistka proti stackingu — soucet aktivniho
    inzulinu a nove davky nesmi prekrocit 40 % TDD."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        5.1, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=3.0, tdd=20.0, guardrails=g, warnings=w)
    assert dose == 5.0  # 0.4*20 - 3.0
    assert "G2_kombiob_limit" in g


def test_g2_does_not_fire_when_dose_is_already_non_positive():
    """Pri jiz zaporne potrebe se G2 nespousti — neni co orezavat.

    Dulezite pro cistotu breakdownu: uzivatel nema videt "davka orezana",
    kdyz zadna davka nevznikla (rozhoduje vetev eat-carbs)."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        -4.0, relative_cap=10.0, cap_label="t",
        current_cgm=8.0, current_iob=10.0, tdd=20.0, guardrails=g, warnings=w)
    assert dose == -4.0
    assert "G2_kombiob_limit" not in g
    assert "G5_high_iob_warning" in g  # IOB 10 > 20 % TDD → varovani zustava


def test_g5_high_iob_warning_boundary_exactly_20_pct():
    """G5 hranice je ostra (> 20 % TDD). Presne 20 % jeste nevaruje."""
    g, w = [], []
    bcs._apply_shared_guardrails(
        1.0, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=4.0, tdd=20.0, guardrails=g, warnings=w)
    assert "G5_high_iob_warning" not in g

    g2, w2 = [], []
    bcs._apply_shared_guardrails(
        1.0, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=4.1, tdd=20.0, guardrails=g2, warnings=w2)
    assert "G5_high_iob_warning" in g2


def test_absolute_cap_wins_over_relative_tdd_cap_for_high_tdd():
    """G_abs_cap: tvrdy strop 30 U plati pri jakemkoli TDD.

    B2 (majitel 1. 10. 2026, A2 — prepsany zamceny test): drive tu bylo
    „30 U pri TDD 60 ⇒ G2 24 U ⇒ G_abs 20 U". Nove: G2 jen pri aktivnim
    inzulinu > 0 (A1), absolutni strop 30 U bez ohledu na TDD a 40 % TDD
    (24 U) je jen UPOZORNENI. ABSOLUTE_MAX_BOLUS_U je posledni backstop
    nezavisly na datech a MUSI byt posledni krok, ktery davku meni."""
    g, w = [], []
    limits = []
    dose = bcs._apply_shared_guardrails(
        35.0, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=0.0, tdd=100.0, guardrails=g, warnings=w,
        limits=limits)
    assert dose == bcs.ABSOLUTE_MAX_BOLUS_U == 30.0
    # IOB 0 ⇒ G2 nezasahuje (A1); strop 30 U i pri TDD 100 (40 % = 40 U)
    assert "G2_kombiob_limit" not in g
    assert "G_abs_cap" in g
    assert [e["guardrail"] for e in limits] == ["G_abs_cap"]
    # S aktivnim inzulinem a TDD 100: G2 (40 − 2 = 38 U), pak G_abs 30 U.
    g2, w2 = [], []
    dose2 = bcs._apply_shared_guardrails(
        45.0, relative_cap=None, cap_label="t",
        current_cgm=8.0, current_iob=2.0, tdd=100.0, guardrails=g2,
        warnings=w2)
    assert dose2 == 30.0
    assert "G2_kombiob_limit" in g2 and "G_abs_cap" in g2


def test_guardrail_codes_are_deduplicated_across_midi_and_icr_branches():
    """Sdilena funkce se vola 2× (MIDI + ICR vetev) nad TIMIZ seznamy.

    Kod guardrailu se nesmi zdvojit — jinak by UI/audit ukazoval "G4" 2×
    a pripadny automat pocitajici guardraily by mel spatna cisla."""
    g, w = [], []
    bcs._apply_shared_guardrails(
        10.0, relative_cap=5.0, cap_label="t",
        current_cgm=4.0, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    bcs._apply_shared_guardrails(
        10.0, relative_cap=5.0, cap_label="t",
        current_cgm=4.0, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert g.count("G4_low_glucose_warning") == 1
    assert g.count("G1_max_dose_cap") == 1


def test_zero_dose_passes_through_all_guardrails_unchanged():
    """Nulova davka nesmi zadnym guardrailem "narust" ani spadnout pod nulu."""
    g, w = [], []
    dose = bcs._apply_shared_guardrails(
        0.0, relative_cap=10.0, cap_label="t",
        current_cgm=4.0, current_iob=0.0, tdd=30.0, guardrails=g, warnings=w)
    assert dose == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# B. CERSTVOST CGM — `_is_cgm_stale` (bez DB)
#    Bezpecny default je "stale": korekce na glykemii se pocita JEN kdyz lze
#    cerstvost POZITIVNE potvrdit. Mobil posila fallback 6.0 mmol/L, kdyz CGM
#    nema — bez tehle brany by fallback prosel jako klinicky vstup.
# ═════════════════════════════════════════════════════════════════════════════

_NOW = datetime(2026, 7, 31, 12, 0, tzinfo=timezone.utc)


def test_cgm_fresh_recent_timestamp():
    assert bcs._is_cgm_stale(None, _NOW - timedelta(minutes=5), _NOW) is False


def test_cgm_freshness_boundary_exactly_15_minutes_is_still_fresh():
    """Hranice je ostra (> 15 min = stale). Presne 15 min projde.

    Klinicky: CGM meri po ~5 min, 15 min = 3 zmeskane body. Posun hranice
    meni, kdy se korekce na glykemii uplne vypina."""
    ts = _NOW - timedelta(minutes=bcs.CGM_FRESH_MAX_AGE_MIN)
    assert bcs._is_cgm_stale(None, ts, _NOW) is False


def test_cgm_freshness_one_second_past_boundary_is_stale():
    ts = _NOW - timedelta(minutes=bcs.CGM_FRESH_MAX_AGE_MIN, seconds=1)
    assert bcs._is_cgm_stale(None, ts, _NOW) is True


def test_cgm_timestamp_in_the_future_is_stale():
    """Bod v BUDOUCNOSTI = rozjete hodiny telefonu / podvrzeny vstup.

    Nesmi se z nej pocitat korekce (age_min < 0 → stale). Doplnuje
    mikrosekundovy pripad z test_audit_fixes_2026_06 o realny posun hodin."""
    assert bcs._is_cgm_stale(None, _NOW + timedelta(minutes=2), _NOW) is True
    assert bcs._is_cgm_stale(True, _NOW + timedelta(minutes=30), _NOW) is True


def test_client_flag_false_overrides_fresh_timestamp():
    """Kdyz klient sam rekne "necerstve", timestamp ho neprebije (fail-closed)."""
    assert bcs._is_cgm_stale(False, _NOW - timedelta(seconds=30), _NOW) is True


def test_no_freshness_information_at_all_is_stale():
    """Zadna informace o cerstvosti → stale. Presne tenhle pripad resil A1:
    mobilni fallback 6.0 mmol/L drive prosel jako duveryhodna glykemie."""
    assert bcs._is_cgm_stale(None, None, _NOW) is True


def test_client_flag_true_without_timestamp_is_trusted():
    """DOKUMENTACE CHOVANI: `cgm_fresh=True` bez timestampu = fresh.

    Server tu duveruje klientovi na slovo. Neni to bug (mobil priznak stavi
    z realneho ctení), ale je to jediny zpusob, jak API cerstvost "prohlasit"
    bez dukazu — proto je to pribito testem, aby se to nemenilo omylem."""
    assert bcs._is_cgm_stale(True, None, _NOW) is False


def test_naive_timestamp_is_treated_as_utc():
    """Defenziva: naivni datetime se bere jako UTC, ne jako lokalni cas.

    Klinicky: v Europe/Prague (UTC+2) by naivni cas jinak vypadal o 2 h
    v budoucnosti → vzdy stale → korekce by prestala fungovat."""
    naive = (_NOW - timedelta(minutes=5)).replace(tzinfo=None)
    assert bcs._is_cgm_stale(None, naive, _NOW) is False


# ═════════════════════════════════════════════════════════════════════════════
# C. IOB AUTORITA — `_reconcile_iob_authority` (bez DB)
#    Scenar "offline davka": pacient si pichnul bez site, davka je jen
#    v mobilu. Server ji nevidi → mensi odecet IOB → doporuci dalsi davku →
#    stacking → hypo. Musi to byt fail-closed.
# ═════════════════════════════════════════════════════════════════════════════

def test_iob_authority_ok_when_client_and_server_agree():
    """Normalni provoz: oba pocitaji stejny model nad stejnymi davkami."""
    iob, ok, reason = bcs._reconcile_iob_authority(
        client_iob=2.0, server_iob=2.0, client_unsynced_iob=0.0,
        client_dose_count_5h=1, client_max_dose_ts=None)
    assert (iob, ok, reason) == (2.0, True, None)


def test_iob_authority_tolerates_rounding_noise():
    """Zaokrouhlovaci sum (~0.05 U) nesmi shodit bezny bolus do fail-closed."""
    iob, ok, _ = bcs._reconcile_iob_authority(
        client_iob=2.05, server_iob=2.0, client_unsynced_iob=None,
        client_dose_count_5h=None, client_max_dose_ts=None)
    assert ok is True
    assert iob == 2.0


def test_iob_authority_boundary_exactly_at_threshold_is_still_ok():
    """Presne IOB_AUTHORITY_MAX_UNSEEN_U (0.5 U) je JESTE OK (ostre >).

    0.5 U = minimalni krok pera; pod tim nema smysl blokovat kalkulacku."""
    iob, ok, reason = bcs._reconcile_iob_authority(
        client_iob=2.0, server_iob=2.0,
        client_unsynced_iob=bcs.IOB_AUTHORITY_MAX_UNSEEN_U,
        client_dose_count_5h=None, client_max_dose_ts=None)
    assert ok is True
    assert reason is None


def test_offline_unsynced_dose_triggers_fail_closed_and_conservative_iob():
    """OFFLINE DAVKA (hlavni scenar GB-001): mobil hlasi nesynchronizovany
    inzulin nad prahem → server IOB uz NENI autoritativni a pro matematiku
    se pouzije konzervativni max(server, klient) = vetsi odecet."""
    iob, ok, reason = bcs._reconcile_iob_authority(
        client_iob=3.0, server_iob=1.0, client_unsynced_iob=2.0,
        client_dose_count_5h=2, client_max_dose_ts=_NOW)
    assert ok is False
    assert iob == 3.0
    assert "unsynced" in reason
    assert "client_doses_5h=2" in reason  # digest je v diagnostice


def test_client_server_gap_alone_triggers_fail_closed_for_old_clients():
    """AUD7-003: stary klient bez ledger digestu (unsynced=None).

    Rozpor se pozna z rozdilu client_iob − server_iob. Bez tohohle termu by
    davka chybejici v serverovem ledgeru prosla (fail-open → stacking)."""
    iob, ok, reason = bcs._reconcile_iob_authority(
        client_iob=4.0, server_iob=1.0, client_unsynced_iob=None,
        client_dose_count_5h=None, client_max_dose_ts=None)
    assert ok is False
    assert iob == 4.0
    assert "client_server_gap" in reason


def test_gap_triggers_even_when_client_claims_everything_is_synced():
    """Klient tvrdi unsynced=0, ale hlasi vic aktivniho inzulinu nez server.

    Presne AUD7-003: spolehnout se jen na sebehodnoceni klienta = fail-open."""
    iob, ok, _ = bcs._reconcile_iob_authority(
        client_iob=3.0, server_iob=1.0, client_unsynced_iob=0.0,
        client_dose_count_5h=None, client_max_dose_ts=None)
    assert ok is False
    assert iob == 3.0


def test_server_iob_higher_than_client_is_not_a_problem():
    """Server vidi VIC inzulinu nez klient → zaporny gap → clamp na 0.

    Je to bezpecny smer (vetsi odecet), kalkulacka nema duvod se blokovat."""
    iob, ok, reason = bcs._reconcile_iob_authority(
        client_iob=1.0, server_iob=4.0, client_unsynced_iob=None,
        client_dose_count_5h=None, client_max_dose_ts=None)
    assert (iob, ok, reason) == (4.0, True, None)


# ═════════════════════════════════════════════════════════════════════════════
# D. ISF + CILOVA GLYKEMIE — `_get_correction_params` (NEDEFAULTNI PROFIL)
#    Korekce = (CGM − target) / ISF. Chybny zdroj ISF/targetu je primo
#    chybna davka, takze priorita zdroju musi byt pribita.
# ═════════════════════════════════════════════════════════════════════════════

async def test_manual_isf_and_postmeal_target_win_without_computed_isf():
    """Rucni ISF od diabetologa + target_postmeal. Zadne dalsi dotazy.

    ⭐ V2c-B / K5-2 (KOLO-4.md, 25. 9. 2026): rucni uz NENI „priorita 1" —
    pred nim je vypocteny ISF (blok ≥ 5 → den ≥ 10). Tady vypocteny neni
    (autouse `bez_vypocteneho_isf`), takze vyhrava rucni. Drive:
    „PRIORITA 1 … win_over_everything" (D-BOLUS-002, nahrazeno K5-2)."""
    db = FakeDb([FakeResult(fetchone=_profile_row(
        isf_manual=2.5, target_postmeal=6.5, target_low=4.5, target_high=9.0))])
    target, isf, warning, source = await bcs._get_correction_params(db, 1)
    assert (target, isf, source) == (6.5, 2.5, "manual")
    assert warning is None
    assert db.remaining == 0


async def test_target_falls_back_to_midpoint_when_postmeal_missing():
    """Bez target_postmeal se cil odvodi ze STREDU pasma pacienta.

    Nedefaultni pasmo 4.5–9.0 → cil 6.8 (ne globalni default 7.0)."""
    db = FakeDb([FakeResult(fetchone=_profile_row(
        isf_manual=2.0, target_postmeal=None,
        target_low=4.5, target_high=9.0))])
    target, isf, _, _ = await bcs._get_correction_params(db, 1)
    assert target == 6.8
    assert isf == 2.0


async def test_defaults_when_user_has_no_profile_row():
    """Bez profilu: cil 7.0 (stred 3.9–10.0) a ISF se hleda dal."""
    db = FakeDb([
        FakeResult(fetchone=None),          # zadny profil
        # V2c-B (K5-2): dotaz na isf_estimates z navrhu zmizel (odhad_isf).
        FakeResult(scalars_all=[]),         # zadne davky → TDD None
    ])
    target, isf, warning, source = await bcs._get_correction_params(db, 1)
    assert target == 7.0
    assert isf is None and source is None
    assert warning == _TR("bolus.isf_unavailable")


def _odhad_isf(*, blok="vecer", blok_isf=None, blok_n=0, den_isf=None, den_n=0):
    """Odhad ISF (kontrakt V2c-A) s danymi pocty korekci — bez DB."""
    from services import isf_service as _isf
    prazdny = prazdny_odhad_isf()
    bloky = dict(prazdny.bloky)
    if blok_n:
        bloky[blok] = _isf.IsfUroven(
            isf=blok_isf, pocet_korekci=blok_n, min_korekci=_isf.MIN_KOREKCI_BLOK,
            pouzitelny=blok_n >= _isf.MIN_KOREKCI_BLOK)
    den = prazdny.den
    if den_n:
        den = _isf.IsfUroven(
            isf=den_isf, pocet_korekci=den_n, min_korekci=_isf.MIN_KOREKCI_DEN,
            pouzitelny=den_n >= _isf.MIN_KOREKCI_DEN)
    return _isf.IsfOdhad(bloky=bloky, den=den, k_okamziku=prazdny.k_okamziku,
                         okno_dni=prazdny.okno_dni)


def _vypocteny(monkeypatch, blok, odhad):
    async def _f(db, user_id, now):
        return blok, odhad, odhad
    monkeypatch.setattr(bcs, "_nacti_vypocteny_isf", _f)


async def test_computed_isf_requires_at_least_five_samples(monkeypatch):
    """Vypocteny ISF bloku az od 5 korekci, celodenni az od 10 (K5-1 bod 5).

    ⭐ V2c-B / K5-2 (KOLO-4.md): drive „AVG radku isf_estimates ≥ 5" (radky
    = denni snimky, jedna korekce v kazdem znovu — C10); nove kontrakt V2c-A
    `odhad_isf` (kazda korekce jednou, median). Klinicky: ISF z 1–4 korekci
    je sum, ne odhad citlivosti."""
    # blok 4 korekce, den 9 ⇒ nic vypocteneho ⇒ bez rucniho a TDD zadny ISF
    _vypocteny(monkeypatch, "vecer",
               _odhad_isf(blok_isf=2.7, blok_n=4, den_isf=2.7, den_n=9))
    db = FakeDb([
        FakeResult(fetchone=_profile_row(isf_manual=None)),
        FakeResult(scalars_all=[]),         # → padne az na TDD (prazdne)
    ])
    _, isf, _, source = await bcs._get_correction_params(db, 1)
    assert isf is None and source is None
    assert db.remaining == 0

    # blok 5 korekci ⇒ pouzije se (a PRED rucnim — K5-2), TDD se necte
    _vypocteny(monkeypatch, "vecer",
               _odhad_isf(blok_isf=2.7, blok_n=5, den_isf=2.4, den_n=9))
    db2 = FakeDb([FakeResult(fetchone=_profile_row(isf_manual=3.0))])
    _, isf2, _, source2 = await bcs._get_correction_params(db2, 1)
    assert (isf2, source2) == (2.7, "computed")
    assert db2.remaining == 0


async def test_k5_2_computed_whole_day_beats_manual(monkeypatch):
    """⭐ K5-2: celodenni vypocteny (≥ 10) ma prednost pred rucnim ISF."""
    _vypocteny(monkeypatch, "rano",
               _odhad_isf(blok="rano", blok_isf=1.9, blok_n=2, den_isf=1.5, den_n=22))
    db = FakeDb([FakeResult(fetchone=_profile_row(isf_manual=3.0))])
    t, isf, _, source, ev = await bcs._vyber_korekce(db, 1)
    assert (isf, source) == (1.5, "computed")
    assert ev["zdroj"] == "den" and ev["duvod"] == "blok_malo_korekci"
    assert db.remaining == 0


async def test_rule_of_100_fallback_needs_enough_days_of_data():
    """PRIORITA 3 (A3): Rule of 100 az od MIN_TDD_DAYS_FOR_FALLBACK dnu.

    Klinicky nejnebezpecnejsi tise selhavajici cesta: TDD ze 2 dnu za 14 je
    az 7× podhodnoceny → ISF 7× nadhodnoceny → hruby UNDERDOSE. Radeji
    korekci NEAPLIKOVAT nez vydat divoky ISF."""
    sparse = FakeDb([
        FakeResult(fetchone=_profile_row(isf_manual=None)),
        # V2c-B (K5-2): dotaz na isf_estimates z navrhu zmizel (odhad_isf).
        FakeResult(scalars_all=_tdd_doses(40.0, 3)),   # jen 3 dny
    ])
    _, isf, warning, source = await bcs._get_correction_params(sparse, 1)
    assert isf is None and source is None
    assert warning == _TR(
        "bolus.isf_tdd_sparse", days=3,
        minimum=bcs.MIN_TDD_DAYS_FOR_FALLBACK)

    enough = FakeDb([
        FakeResult(fetchone=_profile_row(isf_manual=None)),
        FakeResult(scalars_all=_tdd_doses(40.0, 5)),   # presne prah
    ])
    _, isf2, _, source2 = await bcs._get_correction_params(enough, 1)
    assert (isf2, source2) == (2.5, "rule_100")        # 100 / 40


async def test_icr_rule_500_fallback_needs_enough_days_of_data():
    """Stejny prah pro ICR (Rule of 500) — z ridkych dat radeji ZADNE ICR.

    Kalkulacka pak vyzve k rucnimu zadani misto absurdniho ICR ~88 g/U."""
    sparse = FakeDb([
        FakeResult(scalar=None),                      # zadne manualni ICR
        FakeResult(scalars_all=_tdd_doses(40.0, 4)),  # 4 dny < prah
    ])
    icr, source = await bcs._get_user_icr(sparse, 1)
    assert icr is None and source is None

    enough = FakeDb([
        FakeResult(scalar=None),
        FakeResult(scalars_all=_tdd_doses(40.0, 5)),
    ])
    icr2, source2 = await bcs._get_user_icr(enough, 1)
    assert (icr2, source2) == (12.5, "rule_500")      # 500 / 40


async def test_manual_icr_wins_over_rule_500():
    db = FakeDb([FakeResult(scalar=11.0)])
    assert await bcs._get_user_icr(db, 1) == (11.0, "manual")
    assert db.remaining == 0


# ═════════════════════════════════════════════════════════════════════════════
# E. GOLDEN E2E — `suggest_dose`
#    Poradi FakeResult odpovida poradi db.execute() v service:
#      1 mixed insulin guard, 2 protokoly (bucket), [3 fallback buckets],
#      [G7 total], profil (ISF), matched-IOB probe, TDD, G10 stacking,
#      historie protokolu, [ICR profil]
# ═════════════════════════════════════════════════════════════════════════════

async def test_golden_midi_carbs_correction_and_iob_subtraction(monkeypatch):
    """GOLDEN #1 — zakladni vypocet MIDI vetve, cely retez pohromade.

    jidlo 6.0 U + korekce (8.0−6.0)/2.0 = +1.0 U − IOB 1.5 U = 5.5 U.
    Tohle je referencni cislo cele kalkulacky; kdyz se zmeni, MUSI to byt
    vedome rozhodnuti, ne vedlejsi efekt."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin: zadny
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 uspesnych protokolu
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10: zadne bolusy
        FakeResult(scalars_all=[]),                    # historie protokolu
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 5.5
    assert r["primary_source"] == "midi"
    assert r["breakdown"]["meal_dose"] == 6.0
    assert r["breakdown"]["correction"] == 1.0
    assert r["breakdown"]["iob_adjustment"] == -1.5
    assert r["breakdown"]["trend_adjustment"] == 0.0
    assert r["breakdown"]["target_cgm"] == 6.0
    assert r["breakdown"]["isf"] == 2.0
    assert r["breakdown"]["isf_source"] == "manual"
    assert r["breakdown"]["iob_source"] == "server"
    assert r["breakdown"]["guardrails_applied"] == []
    assert r["confidence"] == "high"           # n = 5
    assert r["cgm_stale"] is False
    assert r["iob_authority_uncertain"] is False
    assert r["midi_suggestion"] == {
        "dose": 5.5, "confidence": "high", "count": 5,
        "midi_cluster": "same_bucket_medium",  # IOB 1.5 → bucket "medium"
        "current_iob_bucket": "medium",
        # ⭐ K5-3 (ROZHODNUTI-FINAL.md, V2b-A1 25. 9. 2026): nová pole —
        # 5 podání ≥ 3 ⇒ historie je předvybraná, ne jen informativní.
        # Dávka ani ostatní pole se nemění.
        "informativni": False, "min_podani": 3,
    }
    assert r["icr_suggestion"] is None
    assert _TR("bolus.disclaimer.v1") in r["warnings"]  # G11: vzdy
    # navrh je ulozeny (a tedy potvrditelny) presne s doporucenou davkou
    assert db.committed and db.added[0].suggested_dose == 5.5
    assert db.remaining == 0


async def test_golden_icr_branch_with_non_default_profile(monkeypatch):
    """GOLDEN #2 — ICR vetev + NEDEFAULTNI profil (jine ICR/ISF/cil).

    Bez historie jidla (napr. polozka z katalogu / carky kod) se davka pocita
    ze sacharidu: 60 g / ICR 12 = 5.0 U + korekce (10.0−6.5)/2.5 = +1.4 U
    − IOB 0 = 6.4 U. Overuje, ze se opravdu pouziji hodnoty PACIENTA, ne
    globalni defaulty."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # zadna MIDI historie
        FakeResult(fetchone=_profile_row(
            isf_manual=2.5, target_postmeal=6.5)),     # nedefaultni ISF/cil
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=_tdd_doses(40.0, 7)),   # TDD 40 U
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie
        FakeResult(scalar=12.0),                       # nedefaultni ICR
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=10.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=60.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 6.4
    assert r["primary_source"] == "icr"
    assert r["midi_suggestion"] is None
    assert r["icr_suggestion"] == {
        "dose": 6.4, "icr": 12.0, "icr_source": "manual", "carbs_grams": 60.0,
    }
    assert r["breakdown"]["target_cgm"] == 6.5
    assert r["breakdown"]["isf"] == 2.5
    assert r["breakdown"]["correction"] == 1.4
    assert r["confidence"] == "low"    # bez historie jidla nikdy vic nez low
    assert r["breakdown"]["guardrails_applied"] == []
    assert db.remaining == 0


async def test_golden_falling_trend_scales_correction_and_subtracts_half_unit(
        monkeypatch):
    """GOLDEN #3 — klesajici trend (G9): dve nezavisle konzervativni vrstvy.

    Korekce se prepocita z predikce za 30 min ((7.2−6.0)/2 = 0.6 misto 1.5)
    A NAVIC se odecte pevnych 0.5 U. Klinicky: davkovat plnou korekci do
    padajici glykemie je nejcastejsi cesta k hypoglykemii po jidle."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=9.0, current_iob=0.0,
        current_trend="falling", current_trend_rate=-0.06,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["breakdown"]["correction"] == 0.6        # misto 1.5
    assert r["breakdown"]["trend_adjustment"] == -0.5
    assert r["suggested_dose"] == 6.1                 # 6.0 + 0.6 − 0.5
    guards = r["breakdown"]["guardrails_applied"]
    assert "G9_falling_correction_scaled" in guards
    assert "G9_falling_trend" in guards
    assert db.remaining == 0


async def test_stale_cgm_removes_correction_and_downgrades_confidence(
        monkeypatch):
    """STALE CGM — bez informace o cerstvosti se korekce NEAPLIKUJE.

    Presne scenar A1: mobil bez CGM posila fallback 6.0 mmol/L. Davka za
    jidlo zustava (pacient jist bude), ale korekce na glykemii zmizi a navrh
    je oznacen low-confidence + cgm_stale, at UI vyzve k glukometru."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        # zadny timestamp, zadny priznak cerstvosti
    )
    assert r["cgm_stale"] is True
    assert r["breakdown"]["correction"] == 0.0
    assert r["suggested_dose"] == 4.5                 # 6.0 − 1.5, bez korekce
    assert r["confidence"] == "low"
    assert "G_cgm_stale" in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.cgm_stale.v1") in r["warnings"]
    assert db.remaining == 0


async def test_future_cgm_timestamp_removes_correction(monkeypatch):
    """FUTURE CGM — bod v budoucnosti (rozjete hodiny) je take "stale".

    Dulezite: bez teto vetve by kladny (CGM − target) z podvrzene budouci
    hodnoty prosel primo do korekce."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=14.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=datetime.now(timezone.utc) + timedelta(minutes=5),
        cgm_fresh=True,   # klient tvrdi cerstvost — timestamp ho prebije
    )
    assert r["cgm_stale"] is True
    assert r["breakdown"]["correction"] == 0.0
    assert r["suggested_dose"] == 6.0
    assert db.remaining == 0


async def test_offline_unsynced_dose_suppresses_positive_correction(
        monkeypatch):
    """OFFLINE DAVKA — E2E prubeh fail-closed rezimu.

    Pacient si pichnul bez site. Server tu davku nevidi. Kalkulacka musi:
    (1) pouzit konzervativni IOB, (2) NEDAT kladnou korekci, (3) srazit
    confidence na low a rict UI, at nechá uzivatele davky sladit."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        client_unsynced_iob=2.0, client_dose_count_5h=2,
    )
    assert r["iob_authority_uncertain"] is True
    assert r["server_ledger_behind"] is True
    assert r["iob_authority_reason"] == _TR("bolus.iob_unsynced.v1")
    assert r["breakdown"]["correction"] == 0.0        # kladna korekce potlacena
    assert r["breakdown"]["iob_source"] == "conservative_max"
    assert r["breakdown"]["iob_client_unsynced"] == 2.0
    assert r["suggested_dose"] == 4.5                 # 6.0 − 1.5
    assert r["confidence"] == "low"
    assert "G_iob_unsynced" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_offline_dose_keeps_negative_correction(monkeypatch):
    """Pri nejiste IOB autorite se ZAPORNA korekce ZACHOVA.

    Klinicky zasadni asymetrie: potlacit se ma jen korekce, ktera davku
    ZVYSUJE. Snizeni davky pri glykemii pod cilem je bezpecny smer a musi
    projit i ve fail-closed rezimu."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=5.0, current_iob=1.5,     # pod cilem 6.0
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        client_unsynced_iob=2.0,
    )
    assert r["iob_authority_uncertain"] is True
    assert r["breakdown"]["correction"] == -0.5
    assert r["suggested_dose"] == 4.0                 # 6.0 − 0.5 − 1.5
    assert db.remaining == 0


async def test_mixed_insulin_blocks_even_when_carbs_are_provided():
    """MIXED INSULIN — fail-closed i kdyz by ICR vetev "umela" davku spocitat.

    Smesny inzulin (premix) nelze bez validovaneho modelu rozdelit na rychlou
    a bazalni slozku. Blok MUSI byt driv, nez se cokoli spocita, a NESMI se
    dat obejit tim, ze klient posle sacharidy."""
    db = FakeDb([FakeResult(scalar=1)])   # 1 mixed davka v okne 14 dnu
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=12.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=80.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] is None
    assert r["confidence"] == "low"
    assert "G_mixed_insulin_unsupported" in r["breakdown"]["guardrails_applied"]
    assert r.get("icr_suggestion") is None
    assert db.added == []       # zadny navrh se neuklada → neni co potvrdit
    assert db.committed is False
    assert db.remaining == 0


async def test_mixed_insulin_block_is_localised_for_english_clients():
    """Zprava o odmitnuti musi byt srozumitelna i v EN klientovi.

    (Tahle vetev obchazi i18n katalog a ma texty natvrdo — proto test.)"""
    db = FakeDb([FakeResult(scalar=1)])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        cgm_fresh=True, locale="en",
    )
    assert "mixed insulin" in r["message"]


async def test_hypo_hard_block_takes_precedence_over_mixed_insulin():
    """PORADI POJISTEK: hypo blok je NADRAZENY vsemu ostatnimu.

    Pri probihajici hypoglykemii nesmi uzivatel dostat obecne "nelze spocitat",
    ale konkretni instrukci "snez ~15 g sacharidu". Test to overuje tim, ze
    FakeDb nema PRIPRAVEN ZADNY vysledek — kdyby se hypo blok nevratil jako
    prvni, spadl by dotaz na mixed insulin."""
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.2, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert r["suggested_dose"] == 0
    assert r["eat_carbs_instead"] is True
    assert r["recommended_carbs_g"] == 15
    assert "G3_hypo_block" in r["breakdown"]["guardrails_applied"]
    assert "G_mixed_insulin_unsupported" not in r["breakdown"]["guardrails_applied"]


async def test_hypo_hard_block_cannot_be_bypassed_by_sending_carbs():
    """Hypo blok nelze obejit sacharidy ani "temer normalni" glykemii 3.89.

    Hranice 3.9 je ostra; 3.89 uz je hypo → 0 U. (Hodnotu presne 3.9 pokryva
    tests/test_audit_fixes_2026_06.py z druhe strany.)"""
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=2.0,
        current_cgm=3.89, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=120.0, cgm_fresh=True,
    )
    assert r["suggested_dose"] == 0
    assert r["icr_suggestion"] is None
    assert r["confidence"] == "high"      # o hypo bloku neni pochyb


async def test_hypo_block_reports_neutral_iob_authority_state():
    """Pri hypo bloku se stav IOB autority hlasi NEUTRALNE.

    Zamerne: vysledek (0 U + osetri hypo) na IOB nezavisi a UI ho nesmi
    prekryt hlaskou "sladit davky"."""
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.0, current_iob=5.0,
        current_trend="stable", current_trend_rate=0.0,
        client_unsynced_iob=9.0,          # velky rozpor — presto se nehlasi
    )
    assert r["iob_authority_uncertain"] is False
    assert r["server_ledger_behind"] is False
    assert r["iob_authority_reason"] is None


async def test_zero_glucose_input_hits_hypo_block_not_an_exception():
    """Obrana do hloubky: CGM 0.0 (schema by ho odmitlo) nesmi spadnout."""
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=0.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert r["suggested_dose"] == 0
    assert "G3_hypo_block" in r["breakdown"]["guardrails_applied"]


async def test_insufficient_history_returns_no_dose_not_a_guess(monkeypatch):
    """G7 — pod 3 uspesnymi protokoly a bez sacharidu se NEHADA.

    Klinicky: zadne cislo je lepsi nez cislo z jednoho pozorovani."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                       # mixed
        FakeResult(scalars_all=[_proto(6.0)] * 2),  # jen 2 protokoly
        FakeResult(scalars_all=[_proto(6.0)] * 2),  # fallback vsechny buckety
        FakeResult(scalar=7),                       # celkovy pocet vyskytu
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] is None
    assert r["confidence"] == "insufficient"
    assert r["breakdown"]["guardrails_applied"] == ["G7_insufficient_data"]
    assert r["message"] == _TR("bolus.insufficient_history", total=7)
    assert db.remaining == 0


async def test_relative_cap_binds_before_absolute_cap(monkeypatch):
    """G1 pred G_abs_cap — E2E s extremni korekci (CGM 20, ISF 0.5).

    Bez relativniho stropu by "matematicky spravna" korekce 28 U vyustila
    v 34 U. Strop 2× historicky prumer (12 U) je prisnejsi nez absolutnich
    20 U a MUSI zabrat prvni."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row(isf_manual=0.5)),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),                 # TDD None
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=20.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["breakdown"]["correction"] == 28.0
    assert r["suggested_dose"] == 12.0               # 2 × 6.0
    assert "G1_max_dose_cap" in r["breakdown"]["guardrails_applied"]
    assert "G_abs_cap" not in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_low_glucose_reduces_the_whole_dose_by_20_pct(monkeypatch):
    """G4 E2E — pri CGM 4.2 se krati CELA davka (vc. jidelni slozky).

    Je to zamerne konzervativni: pri glykemii tesne nad hypo se radeji
    poddavkuje a doresi to pozdejsi korekce."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row(isf_manual=2.5)),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=4.2, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["breakdown"]["correction"] == -0.7      # (4.2 − 6.0) / 2.5
    assert r["suggested_dose"] == 4.2                # (6.0 − 0.7) × 0.8
    assert "G4_low_glucose_warning" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_tiny_positive_dose_is_shown_as_computed_no_floor(monkeypatch):
    """⭐ 2026-09-16: mala kladna davka se ukaze TAK, JAK VYSLA. ⛔ Zadna podlaha.

    🪤 Tenhle test drive tvrdil opak: "kladna davka pod 0.5 U se zvedne na
    0.5 U (rozliseni pera)" a assertoval `== 0.5`. Stalo to na PREMISE, ze
    pero neumi min nez 0.5 U. Majitel 16. 9. 2026: "pero umi podat minimalne
    1U ja nejsem schopny dat 0,5 U". ⇒ Podlaha zvedala davku na cislo, ktere
    se ⛔ NEDA PODAT — a delala to ZA stropem IOB, takze ho mohla prekrocit.

    ROZHODNUTI MAJITELE (vyslovne schvaleno): appka ukaze vypocet, ⛔ nezaokrouhluje
    za cloveka; kolik si pichne, rozhodne uzivatel a NFC to pak zmeri.

    ⚠️ Tenhle test je proto ZAMERNE prevraceny, ⛔ ne smazany — aby bylo
    videt, ze se zmenilo CHOVANI, ⛔ ne ze pojistka jen zmizela z dohledu.
    ⭐⭐ PRAVIDLO: cerveny test se neprepisuje do zelena tim, ze se vyhodi.

    Vypocet: meal 2.0 − IOB 1.8 + korekce 0 (cil 6.0 == CGM 6.0) = 0.2 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.8))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(2.0)] * 5),
        FakeResult(fetchone=_profile_row()),         # cil 6.0 == CGM → korekce 0
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=6.0, current_iob=1.8,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 0.2, (
        "🔴 Davka se ma ukazat tak, jak vysla z vypoctu. Kdyz tu vidis 0.5, "
        "podlaha G6 se vratila — ⛔ a zvedla davku na cislo, ktere pero "
        "majitele neumi podat."
    )
    assert "G6_min_floor" not in r["breakdown"]["guardrails_applied"], (
        "⛔ G6_min_floor uz nikdo generovat nesmi (odstranen 2026-09-16)."
    )
    assert db.remaining == 0


async def test_high_iob_in_icr_branch_recommends_carbs_instead_of_insulin(
        monkeypatch):
    """M279 "snez sacharidy" v ICR vetvi — cista potreba <= 0 → 0 U.

    Nejdulezitejsi bezpecnostni vetev cele kalkulacky: pri IOB 10 U a jidle
    za 5 U nesmi padnout ZADNY dalsi inzulin, naopak se doporuci sacharidy.
    Drive ICR vetev tyhle guardraily obchazela a podlazovala na 0.5 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(10.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),                    # bez MIDI historie
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),
        FakeResult(scalars_all=_tdd_doses(20.0, 5)),   # TDD 20 U
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=12.0),                       # ICR 12
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=10.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=60.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 0
    assert r["eat_carbs_instead"] is True
    assert r["recommended_carbs_g"] == 24          # |−4.0| × max(5, ISF×3)
    guards = r["breakdown"]["guardrails_applied"]
    assert "M279_eat_carbs" in guards
    assert "G5_high_iob_warning" in guards
    assert r["breakdown"]["iob_total"] == 10.0
    assert db.committed and db.added[0].suggested_dose == 0
    assert db.remaining == 0


async def test_stacking_alert_warns_but_does_not_change_the_dose(monkeypatch):
    """G10 — 2+ bolusy za 60 min je jen VAROVANI, davku nemeni.

    Dokumentuje zamer: proti stackingu chrani cislem az G2 (kombIOB strop),
    G10 je informace pro uzivatele. Kdyby nekdo G10 "vylepsil" na odecet,
    seclo by se to s odectem IOB dvakrat."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=2),                        # G10: 2 bolusy za 60 min
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 5.5                # stejne jako GOLDEN #1
    assert "G10_stacking_alert" in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.stacking") in r["warnings"]
    assert db.remaining == 0


async def test_meal_id_zero_is_stored_as_null_not_as_fk_zero(monkeypatch):
    """Polozka bez serveroveho ID (katalog / carovy kod) → meal_id NULL.

    Ulozit 0 by bylo poruseni FK na meals.id → HTTP 500 v okamziku, kdy
    pacient uz drzi pero."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=10.0),                     # ICR 10
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=0, portions=1.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=50.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 5.0                # 50 / 10, korekce 0
    assert db.added[0].meal_id is None
    assert db.remaining == 0


async def test_portions_scale_the_meal_dose(monkeypatch):
    """DOKUMENTACE CHOVANI: davka za jidlo = historicky prumer × porce.

    2 porce → 12.0 U misto 6.0 U. Pribito, protoze je to jediny nasobici
    faktor v cele kalkulacce (a schema pousti portions az 100)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=2.0,
        current_cgm=6.0, current_iob=0.0,            # CGM == cil → korekce 0
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["breakdown"]["meal_dose"] == 12.0
    assert r["suggested_dose"] == 12.0
    # NALEZ-1 OPRAVENO: midi_avg = davka na JEDNU porci (drive se delilo
    # pozadovanymi porcemi → 3.0, coz neodpovidalo pouzite davce).
    assert r["midi_avg"] == 6.0
    assert db.remaining == 0


async def test_midi_avg_is_consistent_with_meal_dose_for_multiple_portions(
        monkeypatch):
    """NALEZ-1 (AUD8-019, OPRAVENO): midi_avg × porce == davka za jidlo.

    `midi_avg` se VRACI do UI a UKLADA do `bolus_suggestions.midi_avg`
    (auditni stopa + vstup pro budouci model). Drive se pocital jako
    avg_first_dose / POZADOVANE porce, zatimco davka jako
    avg_first_dose * porce → pri portions=2 platilo
    meal_dose = midi_avg * portions², ne * portions. Davka byla spravne,
    reportovane cislo ne. Test pribiji novy invariant."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=2.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["breakdown"]["meal_dose"] == pytest.approx(r["midi_avg"] * 2.0)
    # a DAVKA SAMA se opravou nezmenila (12.0 U jako pred ni)
    assert r["breakdown"]["meal_dose"] == 12.0
    assert r["suggested_dose"] == 12.0


# ═════════════════════════════════════════════════════════════════════════════
# F. `confirm_suggestion` — IDEMPOTENCE + fail-closed revalidace
#    Poradi db.execute(): 1 navrh (FOR UPDATE), 2 zmenene davky, 3 zmenena
#    CGM ctení, [server IOB — mockovano], 4 vlastnictvi meal_eventu,
#    5 nejnovejsi nelinknuta davka
# ═════════════════════════════════════════════════════════════════════════════

def _suggestion(*, actual_dose=None, suggested_dose=5.5, current_cgm=8.0,
                current_iob=1.5, age_min=0.0, override_amount=None):
    return SimpleNamespace(
        id=42,
        created_at=datetime.now(timezone.utc) - timedelta(minutes=age_min),
        actual_dose=actual_dose,
        override_amount=override_amount,
        suggested_dose=suggested_dose,
        current_cgm=current_cgm,
        current_iob=current_iob,
        meal_protocol_id=None,
    )


async def test_confirm_happy_path_records_actual_dose_and_override(monkeypatch):
    """Prvni potvrzeni zapise skutecnou davku a odchylku od doporuceni.

    override_amount je auditni velicina (jak moc pacient doporuceni prebil)
    a vstupuje do vyhodnocovani protokolu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion()
    db = FakeDb([
        FakeResult(scalar=s),      # navrh
        FakeResult(scalar=0),      # zadna zmenena davka
        FakeResult(scalar=None),   # zadne novejsi CGM ctení (NALEZ-3: uz se
                                   # necte POCET radku, ale HODNOTA nejnovejsiho)
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "confirmed", "override_amount": 0.5}
    assert s.actual_dose == 6.0
    assert db.committed
    assert db.remaining == 0


async def test_confirm_replay_is_a_pure_noop(monkeypatch):
    """REPLAY / IDEMPOTENCE — opakovane potvrzeni NESMI davku zapocitat 2×.

    Nejdulezitejsi test cele sekce: retry site, dvojity tap, pozdni NFC
    round-trip. Druhe volani jen zopakuje puvodni vysledek, necini zadny
    dalsi DB dotaz, necommituje a NEPARUJE druhou davku ke stejnemu jidlu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(actual_dose=6.0, override_amount=0.5)
    db = FakeDb([FakeResult(scalar=s)])   # jediny povoleny dotaz
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        meal_event_id=77,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {
        "status": "confirmed", "override_amount": 0.5, "idempotent_replay": True,
    }
    assert db.committed is False
    assert db.consumed == 1
    assert db.remaining == 0


async def test_confirm_replay_never_overwrites_the_audited_dose(monkeypatch):
    """Replay s JINOU davkou nesmi prepsat jiz zaznamenanou skutecnost.

    Klinicky/pravne: `actual_dose` je auditni zaznam toho, co pacient opravdu
    dostal. Kdyby ho sel prepsat pozdejsim requestem, prestala by byt
    duveryhodna cela stopa (a v ni i podklad pro studii)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(actual_dose=6.0, override_amount=0.5)
    db = FakeDb([FakeResult(scalar=s)])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=99.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert s.actual_dose == 6.0
    assert s.override_amount == 0.5
    assert r["override_amount"] == 0.5


async def test_confirm_replay_works_even_after_ttl_expiry(monkeypatch):
    """Replay predchazi kontrole TTL — pozdni retry uz potvrzeneho navrhu
    vrati puvodni vysledek, nikoli 409 "expired".

    Klinicky spravne: davka uz byla podana, uzivatel nema byt nucen delat
    cokoli znovu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(actual_dose=6.0, override_amount=0.5, age_min=30.0)
    db = FakeDb([FakeResult(scalar=s)])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
    )
    assert r["status"] == "confirmed"
    assert r["idempotent_replay"] is True


async def test_confirm_unknown_or_foreign_suggestion_is_not_found():
    """Cizi/neexistujici navrh → not_found (dotaz je scope-ovany na user_id).

    Multi-tenant izolace: nikdo nesmi potvrdit cizi doporuceni davky."""
    db = FakeDb([FakeResult(scalar=None)])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "not_found"}


async def test_confirm_expires_exactly_at_ttl():
    """TTL 5 min: presne na hranici uz je navrh expirovany (>=).

    Klinicky: vstupy (glykemie, IOB, trend) starsi nez 5 min uz nemusi
    popisovat realitu — davka se musi prepocitat."""
    s = _suggestion(age_min=0.0)
    s.created_at = (
        datetime.now(timezone.utc) - bcs.BOLUS_SUGGESTION_TTL
        - timedelta(seconds=1)
    )
    db = FakeDb([FakeResult(scalar=s)])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "expired"}
    assert s.actual_dose is None


async def test_confirm_without_revalidation_inputs_is_refused():
    """Fail-closed: bez aktualni CGM/IOB se davka NEpotvrzuje.

    Stary klient, ktery revalidacni pole neposila, dostane 409 misto tiseho
    prijeti na zaklade neoveritelnych vstupu."""
    for kwargs in (
        {"current_cgm": None, "current_cgm_timestamp": _fresh_cgm_ts(),
         "current_iob": 1.5},
        {"current_cgm": 8.0, "current_cgm_timestamp": None, "current_iob": 1.5},
        {"current_cgm": 8.0, "current_cgm_timestamp": _fresh_cgm_ts(),
         "current_iob": None},
    ):
        s = _suggestion()
        db = FakeDb([FakeResult(scalar=s)])
        r = await bcs.confirm_suggestion(
            db=db, user_id=1, suggestion_id=42, actual_dose=6.0, **kwargs)
        assert r == {"status": "revalidation_required"}
        assert s.actual_dose is None


async def test_confirm_refuses_when_glucose_value_changed():
    """Zmenila-li se glykemie od vzniku navrhu, davka uz neplati."""
    s = _suggestion(current_cgm=8.0)
    db = FakeDb([FakeResult(scalar=s)])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.5, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "inputs_changed"}
    assert s.actual_dose is None


async def test_confirm_refuses_stale_and_future_cgm_timestamps():
    """Pri potvrzeni plati stejne okno cerstvosti CGM jako pri navrhu."""
    for ts in (
        datetime.now(timezone.utc) - timedelta(minutes=20),   # prilis stara
        datetime.now(timezone.utc) + timedelta(minutes=5),    # v budoucnosti
    ):
        s = _suggestion()
        db = FakeDb([FakeResult(scalar=s)])
        r = await bcs.confirm_suggestion(
            db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
            current_cgm=8.0, current_cgm_timestamp=ts, current_iob=1.5)
        assert r == {"status": "inputs_changed"}
        assert s.actual_dose is None


async def test_confirm_refuses_when_server_iob_drifted(monkeypatch):
    """Serverovy IOB se od vzniku navrhu posunul → vstupy neplati.

    Tolerance IOB_REVALIDATION_TOLERANCE_U (0.3 U) pokryva zaokrouhleni;
    0.5 U uz je jina klinicka situace. (Presne 0.3 se zamerne netestuje —
    je to hodnota na hrane binarni reprezentace floatu.)"""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.0))
    s = _suggestion(current_iob=1.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=2.0,
    )
    assert r == {"status": "inputs_changed"}
    assert s.actual_dose is None


async def test_confirm_tolerates_small_server_iob_drift(monkeypatch):
    """Drobny posun IOB (0.25 U) bezny bolus neblokuje."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.25))
    s = _suggestion(current_iob=1.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.25,
    )
    assert r["status"] == "confirmed"


async def test_confirm_refuses_when_client_reports_unseen_insulin(monkeypatch):
    """AUD7-007 — OFFLINE DAVKA na strane potvrzeni.

    Klient hlasi vic aktivniho inzulinu, nez server umi vysvetlit (2.5 vs
    1.5 U) → serveru chybi davka → navrh stoji na neplatnych vstupech.
    Kontrola serverIOB↔navrh tohle NEZACHYTI (serverovy ledger se nezmenil),
    rozpor je videt jen na klientske hodnote."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(current_iob=1.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=2.5,
    )
    assert r == {"status": "inputs_changed"}
    assert s.actual_dose is None


async def test_confirm_unseen_insulin_boundary_at_threshold_passes(monkeypatch):
    """Presne IOB_AUTHORITY_MAX_UNSEEN_U (0.5 U) jeste projde (ostre >).

    Stejny prah jako v suggest — obe cesty musi souhlasit, jinak by sel
    navrh vygenerovat a nesel potvrdit (nebo naopak)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(current_iob=1.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=2.0,   # 2.0 − 1.5 = presne 0.5
    )
    assert r["status"] == "confirmed"


# ── NALEZ-2: revalidace davek — co se z "zmenenych vstupu" vylucuje ─────────

def _compiled(stmt) -> str:
    """Zkompilovany SQL text statementu vcetne dosazenych hodnot.

    FakeDb SQL nespousti, takze WHERE klauzuli revalidacnich dotazu jinak
    NIC nehlida — a prave ta je u NALEZ-2 to jedine, co drzi bezpecnost."""
    return str(stmt.compile(compile_kwargs={"literal_binds": True}))


async def test_confirm_dose_check_excludes_own_dose_prime_and_deleted(
        monkeypatch):
    """NALEZ-2 (AUD8-019, OPRAVENO) — tvar revalidacniho dotazu na davky.

    Pocitani "zmenenych vstupu" NESMI zapocitat:
      * davku vzniklou Z TOHOTO navrhu (`bolus_suggestion_id == suggestion_id`)
        — jinak bezny tok "pich → sync → confirm" vzdy skonci 409,
      * `is_prime` (prutok pera) — nevstupuje do TDD/IOB/korekce,
      * `is_deleted` — smazany zaznam v ledgeru neni.
    Vse ostatni (cizi davky, davky bez linku) se pocita dal."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion()
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    sql = _compiled(db.statements[1]).replace("\n", " ")
    assert "count(insulin_doses.id)" in sql
    assert "insulin_doses.is_prime IS false" in sql
    assert "insulin_doses.is_deleted IS false" in sql
    # vlastni davka navrhu ven; davky BEZ linku se ale porad pocitaji
    assert "insulin_doses.bolus_suggestion_id IS NULL" in sql
    assert "insulin_doses.bolus_suggestion_id != 42" in sql


async def test_confirm_still_refuses_when_an_unrelated_dose_changed(
        monkeypatch):
    """BEZPECNOSTNI POLOVINA NALEZ-2: ochrana se NEVYPNULA.

    Davka, ktera k tomuhle navrhu nepatri (jina/zadna vazba, ne-prime,
    nesmazana), porad znamena 409 — vstupy vypoctu se zmenily a davka se
    musi prepocitat."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion()
    db = FakeDb([
        FakeResult(scalar=s),
        FakeResult(scalar=1),      # 1 CIZI davka po vzniku navrhu
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        meal_event_id=77,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "inputs_changed"}
    assert s.actual_dose is None
    assert db.remaining == 0       # k parovani davky se prubeh vubec nedostal


async def test_confirm_normal_flow_inject_sync_confirm_reaches_dose_pairing(
        monkeypatch):
    """NALEZ-2 — DOSAZITELNOST parovani davka↔jidlo v BEZNEM toku.

    Scenar: pacient si pichne podle navrhu → mobil davku nasynchronizuje
    (s `bolus_suggestion_id`) → teprve pak posle confirm. Diky vylouceni
    vlastni davky vrati revalidacni dotaz 0 a prubeh DOJDE az k bloku
    `link_r`, ktery davku spari s jidlem pres `set_dose_meal_link`
    (= snapshot sacharidu pro Model B). Pred opravou tenhle scenar koncil
    409 a link nikdy nevznikl."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    calls = []

    async def _fake_link(db, dose, meal_event):
        calls.append((dose, meal_event))

    monkeypatch.setattr(dose_enrichment, "set_dose_meal_link", _fake_link)

    s = _suggestion()
    meal_event = SimpleNamespace(id=77, user_id=1)
    # davka prisla PO vzniku navrhu, ale nese jeho id → do "zmenenych
    # vstupu" se nezapocita (proto count=0), a linkovaci dotaz ji najde
    injected = SimpleNamespace(id=555, meal_event_id=None, bolus_suggestion_id=42)
    db = FakeDb([
        FakeResult(scalar=s),
        FakeResult(scalar=0),                       # zadna CIZI zmenena davka
        FakeResult(scalar=None),                    # zadne novejsi CGM
        FakeResult(scalar_one_or_none=meal_event),
        FakeResult(scalar=injected),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        meal_event_id=77,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r["status"] == "confirmed"
    assert calls == [(injected, meal_event)]        # link fakticky vznikl
    assert db.committed
    assert db.remaining == 0


# ── NALEZ-3: revalidace glykemie — hodnota, ne pocet radku ──────────────────

async def test_confirm_cgm_check_reads_newest_value_not_row_count(monkeypatch):
    """NALEZ-3 (AUD8-019, OPRAVENO) — tvar revalidacniho dotazu na glykemii.

    Uz se nepocitaji radky (CGM zapisuje po ~5 min, TTL navrhu je 5 min →
    409 skoro pokazde). Cte se HODNOTA nejnovejsiho mereni, ktere vzniklo AZ
    PO tom, s nimz se navrh pocital. Filtr na `timestamp` (ne `updated_at`)
    je podstatny: davkovy backfill Libre nahraje desitky STARYCH ctení
    najednou — ta o aktualni glykemii nevypovidaji nic."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion()
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    sql = _compiled(db.statements[2]).replace("\n", " ")
    assert "count(" not in sql.lower()
    assert "glucose_readings.value" in sql
    assert "glucose_readings.timestamp >" in sql
    assert "ORDER BY glucose_readings.timestamp DESC" in sql
    assert "glucose_readings.is_deleted IS false" in sql


async def test_confirm_cgm_window_anchor_cannot_be_widened_by_the_client(
        monkeypatch):
    """Klient nesmi umlcet kontrolu glykemie posunutim `current_cgm_timestamp`.

    `cgm_ts` posila KLIENT. Kdyby byl kotvou okna sam o sobe, stacilo by
    poslat "moje ctení je z tehle vteriny" a zadne serverove mereni uz by se
    nepovazovalo za novejsi. Kotva je proto min(cgm_ts, created_at) —
    serverovy `created_at` je strop, takze klientsky vstup muze okno jen
    rozsirit."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(age_min=2.0)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0,
        current_cgm_timestamp=datetime.now(timezone.utc),   # "prave ted"
        current_iob=1.5,
    )
    sql = _compiled(db.statements[2]).replace("\n", " ")
    anchor = sql.split("glucose_readings.timestamp > ")[1].split(" AND")[0]
    anchor_dt = datetime.fromisoformat(anchor.strip("'"))
    if anchor_dt.tzinfo is None:
        anchor_dt = anchor_dt.replace(tzinfo=timezone.utc)
    # kotva sedi na created_at navrhu (pred 2 min), NE na "prave ted"
    assert abs((anchor_dt - s.created_at).total_seconds()) < 1.0


@pytest.mark.parametrize("latest", [8.0, 8.4, 7.6, 8.5, 7.5])
async def test_confirm_tolerates_new_cgm_reading_within_tolerance(
        monkeypatch, latest):
    """Nove ctení v ramci ±0.5 mmol/L navrh NEBLOKUJE.

    Klinicky: pri ISF 2.0 je 0.5 mmol/L rozdil 0.25 U — pod minimalnim
    krokem pera (0.5 U) i pod sumem senzoru (MARD ~9 %). Hranice 0.5 je
    inkluzivni (ostre >), aby ji sla vubec trefit i pres binarni
    reprezentaci floatu (8.5 − 8.0 = 0.5000000000000004)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(current_cgm=8.0)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=latest),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r["status"] == "confirmed"


@pytest.mark.parametrize("latest", [8.6, 9.5, 7.4, 5.0, 12.0])
async def test_confirm_refuses_when_new_cgm_reading_materially_differs(
        monkeypatch, latest):
    """BEZPECNOSTNI POLOVINA NALEZ-3: skutecna zmena glykemie porad blokuje.

    A navic je to PRISNEJSI nez pred opravou v jednom smeru: kontrola
    `suggestion.current_cgm == current_cgm` porovnava jen to, co posle
    klient (tedy stare cislo). Novejsi realitu na serveru zachyti az tenhle
    dotaz — pri 12.0 mmol/L uz je puvodni davka jina terapie."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(current_cgm=8.0)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=latest),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "inputs_changed"}
    assert s.actual_dose is None


@pytest.mark.parametrize("sug_cgm,latest", [
    (4.6, 4.4),    # prekroceni G4 (< 4.5 → davka ×0.8) — rozdil jen 0.2
    (4.0, 3.85),   # prekroceni G3 (< 3.9 = hypo HARD BLOCK) — rozdil 0.15
    (3.8, 4.0),    # a zpet nad hypo hranici (davka by byla JINA)
])
async def test_confirm_refuses_when_new_cgm_crosses_a_guardrail_threshold(
        monkeypatch, sug_cgm, latest):
    """Prekroceni rozhodovaci hranice blokuje BEZ OHLEDU na velikost kroku.

    Nejdulezitejsi test NALEZ-3: tolerance 0.5 mmol/L sama by nestacila —
    navrh spocteny pri 4.6 nema G4, pri 4.4 uz ma (×0.8), a pod 3.9 plati
    hypo hard block. Rozdil 0.2 mmol/L je tedy v tomhle pasmu klinicky
    materialni, i kdyz jinde neni."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(current_cgm=sug_cgm)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=latest),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=sug_cgm, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "inputs_changed"}


def test_cgm_material_change_helper_is_float_safe():
    """Prah 0.5 musi byt trefitelny presne (8.5 − 8.0 = 0.5000000000000004).

    Stejna trida chyby, kvuli ktere se u IOB tolerance 0.3 nedala otestovat
    hranice — proto `round(..., 3)` v `_cgm_materially_changed`."""
    assert bcs._cgm_materially_changed(8.0, 8.5) is False
    assert bcs._cgm_materially_changed(8.0, 8.51) is True
    assert bcs._cgm_materially_changed(8.0, 7.5) is False
    assert bcs._cgm_materially_changed(8.0, 7.49) is True
    # hranice guardrailu maji prednost pred toleranci
    assert bcs._cgm_materially_changed(4.6, 4.4) is True


async def test_confirm_iob_tolerance_boundary_is_deterministic(monkeypatch):
    """Presne IOB_REVALIDATION_TOLERANCE_U (0.3 U) jeste projde.

    Bez `round(..., 3)` davalo 1.8 − 1.5 = 0.30000000000000004 → 409, tedy
    jina tolerance, nez jakou kod dokumentuje. Klinicky je to bezvyznamny
    rozdil (4e-17 U), ale prah klinickeho jadra ma byt
    deterministicky a testovatelny."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.8))
    s = _suggestion(current_iob=1.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.8,
    )
    assert r["status"] == "confirmed"


async def test_confirm_ignores_meal_event_belonging_to_another_user(
        monkeypatch):
    """B6 — cizi/neexistujici meal_event se NELINKUJE (cross-tenant).

    Klient posila meal_event_id; kdyby se neoveril, propsalo by se cizi id
    na vlastni davku. Test: dotaz na vlastnictvi vrati None → linkovaci blok
    se preskoci (FakeDb uz nema dalsi vysledek — kdyby se pokusil hledat
    davku, spadne)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion()
    db = FakeDb([
        FakeResult(scalar=s),
        FakeResult(scalar=0),
        FakeResult(scalar=None),
        FakeResult(scalar_one_or_none=None),   # meal_event neni uzivatelov
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        meal_event_id=777,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r["status"] == "confirmed"
    assert s.actual_dose == 6.0
    assert db.remaining == 0


async def test_confirm_pairs_own_meal_event_with_latest_unlinked_dose(
        monkeypatch):
    """Sparovani davky s jidlem — jediny podporovany zpusob linku.

    Varianta "davka uz na serveru byla driv" (pre-bolus zaznamenany pred
    otevrenim kalkulacky). Bezny tok "pich → sync → confirm" pokryva
    test_confirm_normal_flow_inject_sync_confirm_reaches_dose_pairing (do
    opravy NALEZ-2 byl nedosazitelny). Test hlida, ze se
    link dela VYHRADNE pres `set_dose_meal_link` (helper zaroven mrazi
    snapshot sacharidu pro Model B); primy zapis meal_event_id by tichhle
    snapshot preskocil."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    calls = []

    async def _fake_link(db, dose, meal_event):
        calls.append((dose, meal_event))

    monkeypatch.setattr(dose_enrichment, "set_dose_meal_link", _fake_link)

    s = _suggestion()
    meal_event = SimpleNamespace(id=77, user_id=1)
    dose = SimpleNamespace(id=555, meal_event_id=None)
    db = FakeDb([
        FakeResult(scalar=s),
        FakeResult(scalar=0),
        FakeResult(scalar=None),
        FakeResult(scalar_one_or_none=meal_event),
        FakeResult(scalar=dose),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0,
        meal_event_id=77,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r["status"] == "confirmed"
    assert calls == [(dose, meal_event)]
    assert db.committed
    assert db.remaining == 0


async def test_confirm_records_zero_dose_when_user_refuses_the_suggestion(
        monkeypatch):
    """Pacient doporuceni odmitl (0 U) — musi jit zaznamenat.

    Klinicky: "nedal jsem si nic" je stejne cenna informace jako davka; bez
    ni by vyhodnoceni protokolu vypadalo, ze navrh nikdy neexistoval."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    s = _suggestion(suggested_dose=5.5)
    db = FakeDb([
        FakeResult(scalar=s), FakeResult(scalar=0), FakeResult(scalar=None),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=0.0,
        current_cgm=8.0, current_cgm_timestamp=_fresh_cgm_ts(),
        current_iob=1.5,
    )
    assert r == {"status": "confirmed", "override_amount": -5.5}
    assert s.actual_dose == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# G. API SCHEMA — limity sacharidu a zaporne/nulove hodnoty
#    Prvni obranna linie: nesmyslny vstup se nesmi dostat k matematice davky.
# ═════════════════════════════════════════════════════════════════════════════

def _valid_suggest_payload(**overrides):
    payload = {"meal_id": 10, "current_cgm": 8.0}
    payload.update(overrides)
    return payload


@pytest.mark.parametrize("cgm", [0.0, 0.9, -5.0, 30.1, 99.0])
def test_schema_rejects_implausible_glucose(cgm):
    """Glykemie mimo 1.0–30.0 mmol/L je porucha senzoru, ne klinicky vstup."""
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(current_cgm=cgm))


@pytest.mark.parametrize("cgm", [1.0, 30.0])
def test_schema_accepts_glucose_range_boundaries(cgm):
    assert SuggestRequest(**_valid_suggest_payload(current_cgm=cgm)).current_cgm == cgm


@pytest.mark.parametrize("carbs", [0.0, -1.0, -0.001, CARBS_ABSOLUTE_MAX_G + 0.1])
def test_schema_rejects_zero_negative_and_over_absolute_carbs(carbs):
    """Nulove/zaporne sacharidy = nesmyslna davka; nad absolutnim stropem
    (2000 g) uz jde skoro jiste o chybu zadani nebo utok."""
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(carbs_grams=carbs))


def test_schema_accepts_carbs_at_absolute_maximum():
    req = SuggestRequest(**_valid_suggest_payload(
        carbs_grams=CARBS_ABSOLUTE_MAX_G))
    assert req.carbs_grams == CARBS_ABSOLUTE_MAX_G


@pytest.mark.parametrize(
    "portions", [0.0, -1.0, 0.009, PORTIONS_ABSOLUTE_MAX + 0.1])
def test_schema_rejects_invalid_portions(portions):
    """Nula/zapor porci by dala nulovou nebo zapornou jidelni davku.

    INCIDENT-PORTION #5: horni mez uz NENI 100 (blokovala gramaz — 300 g
    cokolady koncilo 422 jeste pred handlerem), ale absolutni PORTIONS_ABSOLUTE_MAX.
    Semantiku (poměr ke katalogove porci) hlida vrstva ve service."""
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(portions=portions))


@pytest.mark.parametrize("iob", [-0.1, -5.0, 50.1])
def test_schema_rejects_impossible_iob(iob):
    """Zaporny IOB by se v `iob_adj = -IOB` zmenil na PRICTENI inzulinu.

    Nejtvrdsi mysltielny vstupni utok na kalkulacku — musi padnout uz na
    schematu (service sam zapornou hodnotu nekontroluje)."""
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(current_iob=iob))


def test_schema_rejects_negative_meal_id_but_allows_zero():
    """meal_id 0 = polozka bez serveroveho ID (katalog / carovy kod)."""
    assert SuggestRequest(**_valid_suggest_payload(meal_id=0)).meal_id == 0
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(meal_id=-1))


def test_schema_requires_timezone_aware_cgm_timestamp():
    """Naivni timestamp z klienta se odmita uz na hranici API.

    Bez zony nelze urcit stari ctení → cela brana cerstvosti CGM by se
    opirala o dohad."""
    with pytest.raises(ValidationError):
        SuggestRequest(**_valid_suggest_payload(
            current_cgm_timestamp=datetime(2026, 7, 31, 12, 0)))


@pytest.mark.parametrize("dose", [-0.1, -5.0, 100.1])
def test_confirm_schema_rejects_impossible_actual_dose(dose):
    with pytest.raises(ValidationError):
        ConfirmRequest(suggestion_id=1, actual_dose=dose)


def test_confirm_schema_requires_positive_suggestion_id():
    with pytest.raises(ValidationError):
        ConfirmRequest(suggestion_id=0, actual_dose=5.0)


def test_per_user_carbs_limit_defaults_to_500_g():
    """AUD7-011 — per-user strop sacharidu (zrcadli meal service).

    Bez profilu (nebo s NULL carbs_max_g) plati 500 g. Klinicky: 500 g
    sacharidu pri ICR 10 = 50 U jednim bolusem — preklep, ktery musi
    skoncit 422, ne davkou."""
    _enforce_carbs_limit(CARBS_DEFAULT_MAX_G, None)          # presne strop → OK
    with pytest.raises(HTTPException) as exc:
        _enforce_carbs_limit(CARBS_DEFAULT_MAX_G + 0.1, None)
    assert exc.value.status_code == 422

    profile_null = SimpleNamespace(carbs_max_g=None)
    with pytest.raises(HTTPException):
        _enforce_carbs_limit(600.0, profile_null)


def test_per_user_carbs_limit_can_be_raised_in_profile():
    """Pacient s vedome zvysenym stropem (napr. 2000 g) projde."""
    profile = SimpleNamespace(carbs_max_g=2000.0)
    _enforce_carbs_limit(1500.0, profile)                    # nevyhodi
    with pytest.raises(HTTPException):
        _enforce_carbs_limit(2000.1, profile)


def test_per_user_carbs_limit_ignores_missing_carbs():
    """Bez sacharidu (MIDI-only pozadavek) se strop neresi."""
    _enforce_carbs_limit(None, None)


# ═════════════════════════════════════════════════════════════════════════════
# H. INCIDENT-PORTION (2026-07-31) — SEMANTIKA PORCE, G12, TRANSPARENTNI CAPY
#
# SKUTECNY KLINICKY INCIDENT (produkcni data 4. 7. 2026):
#   08:35:30  jidlo "Musli", portion_value = 100, portion_unit = 'g'
#   08:35:48  navrh #151: suggested_dose 14.4 U, midi_avg 0.04, guardrail
#             G2_kombiob_limit
#   08:37:06  APLIKOVANO 11.0 U rapid
#   11:30–13:30  glykemie 3.6 → 2.9 → 3.4 → 3.1 (~3 h pod 4.0, minimum 2.9)
#
# Retez pricin: `portions` z API NENI pocet porci, ale `meal_events.portion_value`
# = ABSOLUTNI MNOZSTVI. MIDI vetev pocitala `avg_first_dose × portions`, tedy
# 4 U × 100 = ~400 U; guardrail G2 to NAHODOU srazil na 14.4 U a uzivatel
# nedostal ZADNOU informaci, ze jde o orez ze 400 U. Spravne ~1.3 U.
#
# Tato sekce pribiji VSECHNY TRI obranne vrstvy najednou:
#   1. nasobitel porce  = portion_value / meals.default_portion_value
#   2. G12              = sanity check proti historii TEHOZ jidla (fail-closed)
#   3. dose_limited     = cap uz nikdy neorezava potichu
# ═════════════════════════════════════════════════════════════════════════════

# ── H1. `_resolve_portion_multiplier` — cista funkce, jadro opravy ──────────

def test_countable_portion_with_unit_catalog_behaves_exactly_as_before():
    """REGRESNI KOTVA: bezny pripad "2 porce" se opravou NESMI zmenit.

    U pocitatelnych jednotek je `default_portion_value` typicky 1.0, takze
    nasobitel == portions. Kdyby se tohle rozjelo, oprava incidentu by
    rozbila 99 % beznych davek."""
    assert bcs._resolve_portion_multiplier(
        portions=2.0, portion_unit="porce",
        catalog_portion_unit="porce", catalog_portion_value=1.0,
    ) == (2.0, "catalog")


def test_grams_are_a_ratio_to_the_catalogue_portion_not_a_count():
    """JADRO INCIDENTU: 100 g z katalogove porce 300 g = 0.33x, ne 100x."""
    multiplier, basis = bcs._resolve_portion_multiplier(
        portions=100.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert basis == "catalog"
    assert multiplier == pytest.approx(1 / 3, abs=1e-9)
    # a hlavne: NENI to 100
    assert multiplier < 1.0


def test_exact_catalogue_portion_gives_multiplier_one():
    """Snedena presne katalogova porce → nasobitel 1.0.

    Klinicky nejdulezitejsi bod cele semantiky: historicky prumer davek se
    vztahuje prave k TOMUHLE stavu, takze 1.0 znamena "dej presne to, co
    ti u tohohle jidla vychazelo"."""
    assert bcs._resolve_portion_multiplier(
        portions=300.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    ) == (1.0, "catalog")


@pytest.mark.parametrize("value", [0.0, None, -5.0, float("nan")])
def test_zero_or_missing_catalogue_portion_never_divides_by_zero(value):
    """`default_portion_value` 0 / NULL / zaporne → NEDELIT, fail-closed.

    U merene jednotky nelze bez katalogu urcit nic → None. Zadna vetev
    nesmi skoncit ZeroDivisionError ani tichym nasobenim gramaz."""
    assert bcs._resolve_portion_multiplier(
        portions=100.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=value,
    ) == (None, "measured_unit_without_catalog")


def test_unit_mismatch_between_client_and_catalogue_is_fail_closed():
    """Pomer dvou RUZNYCH jednotek nema vyznam → zadna davka.

    Neshoda znamena rozjeta data mezi klientem a serverem; nasobit dal by
    znamenalo hadat."""
    assert bcs._resolve_portion_multiplier(
        portions=2.0, portion_unit="ks",
        catalog_portion_unit="g", catalog_portion_value=100.0,
    ) == (None, "unit_mismatch")


def test_missing_catalogue_keeps_legacy_behaviour_for_small_counts():
    """Bez katalogu (smazane jidlo / stary klient) plati PUVODNI chovani.

    "1 ks" / "2 porce" se dal chovaji jako pocet porci — jinak by oprava
    incidentu vypnula kalkulacku vsem, kdo maji jidlo mimo katalog."""
    assert bcs._resolve_portion_multiplier(
        portions=2.0, portion_unit=None,
        catalog_portion_unit=None, catalog_portion_value=None,
    ) == (2.0, "legacy_no_catalog")


def test_missing_catalogue_refuses_implausibly_large_counts():
    """Bez katalogu a "portions = 100" uz jde temer jiste o gramaz.

    100 porci jednoho jidla na jedno posezeni nikdo nesni — presne tenhle
    vstup 4. 7. vyrobil 400 U."""
    assert bcs._resolve_portion_multiplier(
        portions=100.0, portion_unit=None,
        catalog_portion_unit=None, catalog_portion_value=None,
    ) == (None, "unresolved_large_portions")


@pytest.mark.parametrize("portions", [0.0, -1.0, None, float("inf")])
def test_invalid_portions_never_produce_a_multiplier(portions):
    """Neplatna porce = zadny nasobitel (a tedy zadna MIDI davka)."""
    assert bcs._resolve_portion_multiplier(
        portions=portions, catalog_portion_value=1.0,
    ) == (None, "invalid_portions")


# ── H2. `_history_dose_limit` — prah G12 ────────────────────────────────────

def test_history_limit_is_none_below_the_minimum_sample_count():
    """Pod 3 vzorky se G12 NEAKTIVUJE — plati dosavadni capy.

    Z jedne dvou davek by se dal odvodit falesne tesny strop a legitimni
    vetsi porce by se blokovala. Odmitat spravne vstupy je take klinicka
    chyba: uzivatel si na hlasku zvykne a prestane ji cist."""
    assert bcs._history_dose_limit([4.0, 4.0]) is None
    assert bcs._history_dose_limit([]) is None
    assert bcs._history_dose_limit([4.0, 4.0, 4.0]) == pytest.approx(14.0)


def test_history_limit_uses_the_largest_dose_that_provably_worked():
    """Referenci je MAXIMUM z USPESNYCH protokolu, ne median.

    `first_doses` pochazeji vyhradne z protokolu se `success == True`, takze
    maximum je nejvetsi davka, ktera u tohoto jidla PROKAZATELNE dopadla
    dobre. Median by u jidla jedeneho v ruznych porcich blokoval i davku,
    kterou si pacient historicky bezpecne pichl."""
    # median 2.0, maximum 10.0 → prah se ridi maximem
    assert bcs._history_dose_limit([2.0, 2.0, 2.0, 10.0]) == pytest.approx(32.0)


def test_history_limit_absolute_margin_protects_small_doses():
    """U malych davek by samotny nasobek 3x byl v sumu pera.

    Historie 0.5 U → 3x = 1.5 U; pricteni 2 U (~korekce 4 mmol/L pri ISF 2)
    znamena, ze se neblokuje klinicky nevyznamny rozdil."""
    assert bcs._history_dose_limit([0.5, 0.5, 0.5]) == pytest.approx(3.5)


def test_history_limit_ignores_nonsense_values():
    """Nuly/zapory/None v protokolech nesmi prah rozhodit."""
    assert bcs._history_dose_limit([4.0, 0.0, None, 4.0, 4.0]) == pytest.approx(14.0)


def test_incident_portion_constants_are_pinned():
    """Prahy nove pojistky jsou soucast SPECIFIKACE (stejne jako sekce A)."""
    assert bcs.MEAL_DOSE_HISTORY_FACTOR == 3.0
    assert bcs.MEAL_DOSE_HISTORY_ABS_MARGIN_U == 2.0
    assert bcs.MEAL_DOSE_HISTORY_MIN_SAMPLES == 3
    assert bcs.MAX_UNRESOLVED_PORTIONS == 10.0


# ── H2b. `_normalize_first_doses` — nasobitel plati i pro HISTORII ─────────

def test_protocol_portion_is_read_from_the_meal_action():
    """`meal_protocols.actions` nese porci, pri ktere davka vznikla.

    Klic se jmenuje "portions", ale drzi `meal_events.portion_value` — tedy
    ABSOLUTNI mnozstvi, stejne jako `portions` na vstupu API. Prave ta shoda
    umoznuje historii a pozadavek vubec porovnat."""
    p = SimpleNamespace(actions=[
        {"type": "bolus", "amount": 4.0},
        {"type": "meal", "portions": 100.0, "meal_name": "Musli"},
    ])
    assert bcs._protocol_portion_value(p) == 100.0
    assert bcs._protocol_portion_value(SimpleNamespace(actions=[])) is None
    assert bcs._protocol_portion_value(SimpleNamespace(actions=None)) is None
    # nesmyslna hodnota se ignoruje (nedelime nulou ani zapornym cislem)
    assert bcs._protocol_portion_value(SimpleNamespace(
        actions=[{"type": "meal", "portions": 0}])) is None


def test_history_is_rescaled_to_the_catalogue_portion():
    """4 U snedenych pri 100 g == 12 U za katalogovou porci 300 g."""
    assert bcs._normalize_first_doses(
        [4.0, 4.0], [100.0, 100.0], 300.0) == [12.0, 12.0]


def test_protocol_without_recorded_portion_is_treated_as_one_portion():
    """Stary protokol bez zaznamu porce → PUVODNI predpoklad (1x porce).

    Bez tohohle fallbacku by oprava zneplatnila celou historii uzivatelu,
    kteri protokoly nasbirali pred zavedenim zaznamu porce."""
    assert bcs._normalize_first_doses([6.0], [None], 300.0) == [6.0]


def test_without_catalogue_normalisation_reproduces_the_original_numbers():
    """REGRESNI KOTVA: bez katalogu vychazi presne dosavadni cisla.

    Reference je 1.0, takze u protokolu bez porce je vysledek identita —
    "1 ks / 2 porce" se chova beze zmeny."""
    assert bcs._normalize_first_doses(
        [6.0, 5.0], [None, None], None) == [6.0, 5.0]
    # a kdyz porci znam, dostanu davku na JEDNU jednotku porce
    assert bcs._normalize_first_doses([8.0], [2.0], None) == [4.0]


def test_normalisation_survives_garbage_dose_values():
    """Nesmyslna castka nesmi shodit klinickou cestu na TypeError."""
    assert bcs._normalize_first_doses([None, "x"], [None, None], None) == [0.0, 0.0]


# ── H3. E2E REPRODUKCE INCIDENTU ZE 4. 7. 2026 ─────────────────────────────

def _proto_at(amount: float, portions: float):
    """Uspesny protokol, ktery NAVIC nese porci, pri ktere davka vznikla."""
    return SimpleNamespace(actions=[
        {"type": "bolus", "amount": amount, "linked_to": "this_meal"},
        {"type": "meal", "portions": portions, "meal_name": "Musli"},
    ])


def _incident_db():
    """FakeDb pro MIDI vetev bez sacharidu (stejne poradi jako sekce E)."""
    return FakeDb([
        FakeResult(scalar=0),                          # mixed insulin: zadny
        FakeResult(scalars_all=[_proto(4.0)] * 5),     # historie ~4 U
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10: zadne bolusy
        FakeResult(scalars_all=[]),                    # historie protokolu
    ])


async def test_incident_2026_07_04_musli_100g_no_longer_produces_400_units(
        monkeypatch):
    """REGRESE INCIDENTU — varianta se STARYMI protokoly (bez zaznamu porce).

    Musli 100 g, katalogova porce 300 g, historie 4 U.
    Pred opravou: meal_dose = 4.0 × 100 = ~400 U → G2 srazil na 14.4 U →
    pacient si pichl 11 U → ~3 h pod 4.0 mmol/L (minimum 2.9).
    Po oprave: protokoly porci nenesou → berou se jako 1× katalogova porce
    (puvodni predpoklad kalkulacky) → nasobitel 100/300 → 1.3 U.

    Realnou situaci, kdy protokoly porci NESOU (a spravna odpoved je 4 U),
    pokryva test_incident_with_real_history_returns_the_dose_that_actually_worked.
    Test explicitne vylucuje OBE historicka cisla (400 i 14.4), aby nesel
    "opravit" navratem k orezavani."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _incident_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,              # CGM == cil → korekce 0
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert r["breakdown"]["meal_dose"] == 1.3          # 4.0 × (100/300)
    assert r["suggested_dose"] == 1.3
    assert r["suggested_dose"] != 400.0                # puvodni vypocet
    assert r["suggested_dose"] != 14.4                 # orezana hodnota z incidentu
    assert r["portion_multiplier"] == pytest.approx(0.3333, abs=1e-4)
    assert r["portion_basis"] == "catalog"
    # zadny strop nezasahl — davka je legitimni, ne "zachranena capem"
    assert r["breakdown"]["guardrails_applied"] == []
    assert r["dose_limited"]["limited"] is False
    assert db.remaining == 0


async def test_incident_regression_g12_catches_the_bug_even_without_the_fix(
        monkeypatch):
    """DRUHA VRSTVA: kdyby rozliseni porce selhalo jinou cestou, chytne to G12.

    Simulace "porce se sice rozlisi, ale spatne": katalogova porce 1.0 pri
    zadanych 15 → nasobitel 15 → meal_dose 60 U. Historie tehoz jidla je
    4 U, prah G12 = 3 × 4 + 2 = 14 U. Navrh se NEVYDA (fail-closed) —
    NEVRATI se ani 60 U, ani orezana hodnota.

    INCIDENT-PORTION #5: puvodne test pouzival nasobitel 100. Ten dnes chytne
    UZ DRIV nova mez PORTION_MULTIPLIER_MAX (20×) — coz je spravne, ale G12 by
    se pak vubec nespustilo a tahle (nezavisla!) vrstva by zustala neotestovana.
    Nasobitel 15 lezi POD novou mezi, takze test dal meri prave G12."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(4.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),                          # matched IOB probe
        # G12 vraci JESTE PRED nactenim TDD → dalsi vysledky uz nejsou treba
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=15.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="ks",
        catalog_portion_unit="ks", catalog_portion_value=1.0,
    )
    assert r["suggested_dose"] is None                 # ZADNA davka
    assert "G12_meal_dose_vs_history" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0
    # ...a odmitnuti je EDUKATIVNI, ne holy kod chyby
    assert "NEDOPORUČUJI" in r["message"]
    assert "4,0 U" in r["message"] and "60,0 U" in r["message"]
    assert "porci" in r["message"] and "jednotku" in r["message"]
    assert "ICR" in r["message"] and "ISF" in r["message"] and "IOB" in r["message"]


async def test_incident_with_real_history_returns_the_dose_that_actually_worked(
        monkeypatch):
    """NEJDULEZITEJSI TEST SEKCE — realna produkcni situace ze 4. 7.

    Pacient si musli 100 g pichal ~4 U a fungovalo to; katalogova porce je
    300 g. Spravna odpoved je proto 4 U — NE 400 U (puvodni chyba), NE 14.4 U
    (nahodny orez capem) a ANI 1.3 U (co by vyslo, kdyby se nasobitel uplatnil
    jen na pozadavek a historie zustala neprepoctena → poddavkovani na tretinu).
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto_at(4.0, 100.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert r["suggested_dose"] == 4.0
    assert r["suggested_dose"] not in (400.0, 14.4, 1.3)
    assert r["breakdown"]["meal_dose"] == 4.0
    # midi_avg je nove "davka za KATALOGOVOU porci" (300 g), invariant
    # meal_dose == midi_avg × nasobitel plati
    assert r["midi_avg"] == 12.0
    assert r["breakdown"]["meal_dose"] == pytest.approx(
        r["midi_avg"] * r["portion_multiplier"], abs=0.05)
    assert r["breakdown"]["guardrails_applied"] == []
    assert db.remaining == 0


async def test_double_portion_of_the_same_meal_doubles_the_dose(monkeypatch):
    """Skalovani je linearni a vychazi ze SKUTECNE historie.

    Stejna historie (4 U pri 100 g), ale ted pacient sni 200 g → 8 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto_at(4.0, 100.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=200.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert r["suggested_dose"] == 8.0
    assert "G12_meal_dose_vs_history" not in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_g12_blocks_an_order_of_magnitude_jump_over_real_history(
        monkeypatch):
    """Stejna historie (4 U pri 100 g), ale zadano 1000 g → 40 U → BLOK.

    Desetinasobek obvykleho mnozstvi na jedno jidlo je s mnohem vetsi
    pravdepodobnosti preklep nez veceře. Prah 3 × 4 + 2 = 14 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto_at(4.0, 100.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1000.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert r["suggested_dose"] is None
    assert "G12_meal_dose_vs_history" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_g12_does_not_block_a_legitimately_large_meal(monkeypatch):
    """BEZPECNOSTNI POLOVINA G12: dvojita porce projde beze zmeny.

    Klinicky zasadni — pojistka, ktera blokuje legitimni vstupy, se v praxi
    obchazi. Dvojita porce (nasobitel 2, davka 8 U) je hluboko pod prahem
    3 × 4 + 2 = 14 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _incident_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=600.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert r["suggested_dose"] == 8.0                  # 4.0 × 2
    assert "G12_meal_dose_vs_history" not in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


async def test_g12_is_inactive_when_history_is_too_small(monkeypatch):
    """Pri < 3 vzorcich historie plati DOSAVADNI capy, ne G12.

    Uzivatel s novym jidlem nesmi narazit na hlasku, ke ktere neexistuje
    data — o bezpecnost se stara G1 (2x prumer) a G_abs (20 U)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(4.0)] * 3),     # 3 protokoly...
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    # ...ale jen 2 s pouzitelnou davkou (treti ma bolus 0 → nepocita se)
    db._results[1] = FakeResult(
        scalars_all=[_proto(4.0), _proto(4.0), _proto(0.0)])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1500.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert "G12_meal_dose_vs_history" not in r["breakdown"]["guardrails_applied"]
    # dosavadni pojistky ale platit MUSI: 2.7 × 5 = 13.3 U → G1 strop 26.7 nezabral,
    # zabral absolutni strop 20 U
    assert r["suggested_dose"] is not None
    assert r["suggested_dose"] <= bcs.ABSOLUTE_MAX_BOLUS_U
    assert db.remaining == 0


# ── H4. Fail-closed brana, kdyz porci NELZE urcit ──────────────────────────

async def test_measured_unit_without_catalogue_refuses_to_dose(monkeypatch):
    """Gramy bez katalogu → ZADNA davka + edukativni vysvetleni.

    Drive se `portions` proste vynasobilo. Ted se pri merene jednotce bez
    znamé katalogove porce nedava nic — fail-closed."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([FakeResult(scalar=0)])                # jen mixed-insulin guard
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
    )
    assert r["suggested_dose"] is None
    assert "G_portion_unresolved" in r["breakdown"]["guardrails_applied"]
    assert "Nedoporučuji dávku" in r["message"]
    # duvod je konkretni, ne obecne "chyba"
    assert "gramech/mililitrech" in r["message"]
    assert "ICR" in r["message"] and "IOB" in r["message"]
    assert db.remaining == 0


async def test_unresolved_portion_still_lets_the_icr_branch_rescue_the_request(
        monkeypatch):
    """Kdyz jsou k dispozici sacharidy, ICR vetev funguje dal.

    Gramaz sice neumime prevest na porce, ale sacharidy jsou nezavisly a
    plnohodnotny vstup — bylo by skodlive nedat nic, kdyz mame cim pocitat.
    Uzivatel se PRESTO dozvi, ze MIDI cast se nepouzila."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(4.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=10.0),                       # ICR 10 g/U
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=50.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
    )
    assert r["primary_source"] == "icr"
    assert r["suggested_dose"] == 5.0                  # 50 / 10
    assert r["midi_suggestion"] is None                # MIDI se NEPOUZILA
    assert "G_portion_unresolved" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


# ── H5. CAP UZ NEOREZAVA POTICHU ───────────────────────────────────────────

async def test_cap_reports_original_and_final_dose_to_the_user(monkeypatch):
    """INCIDENT #3: uzivatel musi videt, ZE a Z CEHO byla davka srazena.

    4. 7. videl jen "14.4 U". Ted odpoved nese `dose_limited` s puvodni i
    vyslednou hodnotou a hlasite varovani je PRVNI v `warnings` (ne schovane
    za disclaimerem)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row(isf_manual=0.5)),   # korekce +28 U
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=20.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 12.0                 # chovani BEZE ZMENY
    dl = r["dose_limited"]
    assert dl["limited"] is True
    assert dl["original_dose"] == 34.0                 # 6.0 + 28.0
    assert dl["final_dose"] == 12.0
    assert [e["guardrail"] for e in dl["events"]] == ["G1_max_dose_cap"]
    assert dl["events"][0]["kind"] == "cap"
    # hlasite varovani je PRVNI a nese OBE cisla + vyzvu ke kontrole porce
    assert r["warnings"][0] == dl["message"]
    assert "34,0 U" in dl["message"] and "12,0 U" in dl["message"]
    assert "porci" in dl["message"]
    assert db.remaining == 0


async def test_no_cap_means_no_scary_warning(monkeypatch):
    """PROTIPRIKLAD: kdyz zadny strop nezasahl, nic se nepridava.

    Varovani, ktere chodi pokazde, prestane byt varovanim."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _incident_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    # B2 (A1/A2 rozšíření — k potvrzení majitelem): payload ma nove pole
    # `warned` (upozorneni 40 % TDD); cisla beze zmeny.
    assert r["dose_limited"] == {
        "limited": False, "adjusted": False, "warned": False,
        "changed": False, "severity": "none",
        "original_dose": 4.0, "final_dose": 4.0,
        "events": [], "message": None,
    }
    assert r["warnings"][0] == _TR("bolus.disclaimer.v1")
    assert db.remaining == 0


async def test_low_cgm_reduction_reaches_the_user_end_to_end(monkeypatch):
    """INCIDENT-TICHA-UPRAVA: cela cesta az do odpovedi /suggest.

    Modelova situace: glykemie pod 4.5 → kalkulacka srazila davku o
    20 %, ale odpoved o tom NIC hlasiteho nerekla. Test hlida, ze odpoved nese
    PUVODNI i VYSLEDNOU davku a ze hlaska stoji PRVNI ve `warnings` (ne az za
    disclaimerem, kde ji nikdo neprecte)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _incident_db()                                # historie 4 U, ISF 2.0
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=4.2, current_iob=0.0,              # < 4.5 → G4, > 3.9 → ne hypo blok
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    # matematika BEZE ZMENY: 4.0 + (4.2−6.0)/2.0 = 3.1 → ×0.8 = 2.5
    assert r["suggested_dose"] == 2.5
    dl = r["dose_limited"]
    assert dl["severity"] == "notice"
    assert dl["limited"] is False and dl["adjusted"] is True
    assert dl["original_dose"] == 3.1                  # PRED zasahem
    assert dl["final_dose"] == 2.5                     # PO zasahu
    assert [e["guardrail"] for e in dl["events"]] == ["G4_low_glucose_warning"]
    assert dl["events"][0]["kind"] == "adjustment"
    assert dl["message"] is not None
    assert "3,1 U" in dl["message"] and "2,5 U" in dl["message"]
    # hlasita hlaska je PRVNI, kratky stitek G4 zustava mezi varovanimi
    assert r["warnings"][0] == dl["message"]
    assert _TR("bolus.low_cgm") in r["warnings"]
    assert "G4_low_glucose_warning" in r["breakdown"]["guardrails_applied"]
    assert db.remaining == 0


def test_dose_limited_is_present_in_every_response_shape():
    """Klient nesmi resit, jestli pole existuje — je vsude."""
    empty = bcs._build_response(
        None, 1, 10, suggested=None, confidence="insufficient",
        warnings=[], guardrails=[], message="x", midi_count=0,
    )
    assert empty["dose_limited"] == bcs._EMPTY_DOSE_LIMITED
    # a je to KOPIE, ne sdilena instance (jinak by mutace jedne odpovedi
    # prosakla do vsech dalsich)
    assert empty["dose_limited"] is not bcs._EMPTY_DOSE_LIMITED


def test_low_glucose_adjustment_is_visible_but_in_a_milder_tier():
    """INCIDENT-TICHA-UPRAVA (2026-07-31): G4 uz NENI tichy.

    Puvodne se hlasita hlaska skladala jen pro STROPY — G4 se zaznamenalo do
    `events`, ale uzivateli se nikde neukazalo. Pacient se o snizeni o 20 %
    dozvedel az zpetne z dat.

    Ted musi platit OBOJI:
      * uprava je VIDET (message nese obe cisla + duvod),
      * ale ma MIRNEJSI stupen nez cap (`severity == "notice"`, `limited`
        zustava False) — jinak by uzivatel videl poplasnou hlasku
        "zkontroluj porci" pri kazde nizsi glykemii a prestal by ji cist."""
    limits = []
    guardrails, warnings = [], []
    out = bcs._apply_shared_guardrails(
        10.0, relative_cap=None, cap_label="x", current_cgm=4.0,
        current_iob=0.0, tdd=None, guardrails=guardrails, warnings=warnings,
        locale="cs", limits=limits,
    )
    assert out == 8.0                                  # matematika BEZE ZMENY
    assert limits == [{
        "guardrail": "G4_low_glucose_warning", "kind": "adjustment",
        "from_u": 10.0, "to_u": 8.0,
    }]
    payload, warning = bcs._build_dose_limited(
        limits, original=10.0, final=8.0, locale="cs")
    assert payload["limited"] is False                 # NENI to strop
    assert payload["adjusted"] is True
    assert payload["changed"] is True
    assert payload["severity"] == "notice"
    assert warning is not None and warning == payload["message"]
    assert "10,0 U" in warning and "8,0 U" in warning  # obe cisla
    assert "2,0 U" in warning                          # o kolik se lisi
    assert "4,5" in warning                            # PROC (hranice)
    assert "20 %" in warning                           # edukace: pravidlo ×0.8
    # mirnejsi stupen: NEobsahuje poplasnou vyzvu ke kontrole vstupu
    assert "zkontroluj porci" not in warning.lower()


def test_min_floor_alone_is_recorded_but_silent():
    """🗄️ HISTORIE: stare zaznamy s G6_min_floor musi jit dal prelozit.

    ⚠️ G6 (podlaha 0.5 U) byl 16. 9. 2026 ODSTRANEN — ⛔ nove uz ho nikdo
    negeneruje (viz `test_tiny_positive_dose_is_shown_as_computed_no_floor`).
    ⭐ Tenhle test ale ZUSTAVA, protoze `dose_limited` z drivejsich davek ten
    klic porad nese a uzivatel se na svou historii muze podivat. Kdyby se
    popisek smazal spolu s podlahou, stara doporuceni by se rozpadla na
    prazdne misto — ⛔ a to je horsi nez neaktualni veta.
    ⭐⭐ PRAVIDLO: *Pojistka smi zmizet z kodu, ⛔ ale ne ze zaznamu, ktere
    uz vyrobila.*

    Puvodni duvod testu (plati dal pro historicke zaznamy): vysledne cislo
    uzivatel videl a zadna informace se neztratila, takze hlasita hlaska
    nevznikala — jinak by kazda mala davka hlasila "upravil jsem ti davku"
    a stupnovani by ztratilo smysl."""
    limits = []
    bcs._record_limit(limits, "G6_min_floor", kind="floor", before=0.3,
                      after=0.5)
    payload, warning = bcs._build_dose_limited(
        limits, original=0.3, final=0.5, locale="cs")
    assert payload["severity"] == "none"
    assert payload["changed"] is False
    assert warning is None
    assert payload["events"][0]["guardrail"] == "G6_min_floor"


def test_cap_and_adjustment_together_keep_both_messages_cap_first():
    """Kdyz zasahne strop I uprava, uzivatel musi videt OBOJI.

    Slouceni do jedne hlasky by jednu z pricin zamlcelo; poradi je dane
    zavaznosti (strop = podezrely vstup, jde prvni)."""
    limits = []
    # B2 (A1/A2 rozšíření — k potvrzení majitelem): strop 30 U ⇒ relativni
    # cap 35 (drive 30) a vysledek 30 U (drive 20 U), ať zasahnou obe
    # pojistky jako drive.
    out = bcs._apply_shared_guardrails(
        50.0, relative_cap=35.0, cap_label="x", current_cgm=4.0,
        current_iob=0.0, tdd=None, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    # G4 (×0.8 → 40) → G1 (35) → G_abs (30 U strop, B2)
    assert out == 30.0
    codes = [e["guardrail"] for e in limits]
    assert codes == [
        "G4_low_glucose_warning", "G1_max_dose_cap", "G_abs_cap",
    ]
    payload, warning = bcs._build_dose_limited(
        limits, original=50.0, final=out, locale="cs")
    assert payload["severity"] == "critical"           # strop ma prednost
    assert payload["limited"] is True and payload["adjusted"] is True
    cap_text = _TR(
        "bolus.dose_limited.v1", original=50.0, final=30.0,
        labels=(
            _TR("bolus.limit.G1_max_dose_cap") + ", "
            + _TR("bolus.limit.G_abs_cap")
        ),
    )
    assert warning.startswith(cap_text)                # strop PRVNI
    assert "40,0 U" in warning                         # cisla ze zasahu G4


def test_every_cap_is_recorded_with_its_own_before_and_after():
    """Retez capu (G1 → G2 → G_abs) musi byt v `events` kompletni.

    Auditni stopa: z jedne vysledne hodnoty nelze zpetne zjistit, ktera
    pojistka rozhodla — a prave to 4. 7. chybelo."""
    limits = []
    out = bcs._apply_shared_guardrails(
        50.0, relative_cap=30.0, cap_label="x", current_cgm=8.0,
        current_iob=5.0, tdd=40.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    codes = [e["guardrail"] for e in limits]
    assert codes == ["G1_max_dose_cap", "G2_kombiob_limit"]
    assert limits[0]["from_u"] == 50.0 and limits[0]["to_u"] == 30.0
    assert limits[1]["from_u"] == 30.0 and limits[1]["to_u"] == 11.0  # 16 − 5
    assert out == 11.0
    payload, warning = bcs._build_dose_limited(
        limits, original=50.0, final=out, locale="cs")
    assert payload["limited"] is True
    # 🟡 R8 (OPR-2, K1, 3. 10. 2026; jediná povolená změna golden — textová
    # aserce, schváleno majitelem): řetěz G1 + G2 ⇒ věta bez „z 50.0 U".
    assert "50,0 U" not in warning and "11,0 U" in warning


# ── H6. Sacharidy vs. katalog (stejna trida chyby v ICR vetvi) ─────────────

async def test_client_carbs_wildly_off_catalogue_are_flagged_not_silently_used(
        monkeypatch):
    """Klient posle 5300 g misto 53 g (chyba skalovani) → hlasite upozorneni.

    Dávku to ZAMERNE nemeni (katalog muze byt zastaraly a poddavkovani je
    take chyba) — ale uzivatel se to dozvi, misto aby dostal jen cislo."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),                    # zadna MIDI historie
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=10.0),                       # ICR 10
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=1000.0,                            # katalog by dal 53 g
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
        catalog_carbs_grams=159.0,
    )
    assert "G_carbs_catalog_mismatch" in r["breakdown"]["guardrails_applied"]
    assert any("Sacharidy z aplikace" in w for w in r["warnings"])
    assert db.remaining == 0


async def test_matching_carbs_do_not_trigger_the_mismatch_warning(monkeypatch):
    """PROTIPRIKLAD: spravne naskalovane sacharidy (53 g) mlci."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=10.0),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=53.0,                              # 159 × (100/300)
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
        catalog_carbs_grams=159.0,
    )
    assert "G_carbs_catalog_mismatch" not in r["breakdown"]["guardrails_applied"]
    assert r["suggested_dose"] == 5.3
    assert db.remaining == 0


# ── H7. SROZUMITELNE CHYBY MISTO HOLEHO 422 ────────────────────────────────

def test_carbs_over_user_limit_returns_a_code_and_a_human_sentence():
    """INCIDENT #4: "chyba serveru 422" uz nestaci.

    Odpoved musi nest STROJOVY kod (pro klienta) i CESKOU VETU, ktera rekne
    co je spatne, jakou konkretni hodnotu a limit a co ma uzivatel udelat."""
    with pytest.raises(HTTPException) as exc:
        _enforce_carbs_limit(600.0, None)
    detail = exc.value.detail
    assert exc.value.status_code == 422
    assert detail["error"] == "carbs_over_user_limit"
    assert detail["carbs_grams"] == 600.0
    assert detail["limit_g"] == CARBS_DEFAULT_MAX_G
    assert detail["field"] == "carbs_grams"
    message = detail["message"]
    assert "600 g" in message and "500 g" in message      # hodnota i limit
    assert "porci" in message and "jednotku" in message   # co ma udelat
    assert "ICR" in message                               # a PROC to vadi


def test_carbs_over_absolute_limit_message_is_czech_and_actionable():
    """Absolutni strop (2000 g) uz nevraci anglicke "Input should be...".

    Chovani (ValidationError → 422) se NEMENI, meni se jen citelnost."""
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(
            carbs_grams=CARBS_ABSOLUTE_MAX_G + 1))
    message = str(exc.value)
    assert "bezpečnostní strop" in message
    assert "2001 g" in message
    assert "Input should be" not in message


@pytest.mark.parametrize("carbs", [0.0, -1.0])
def test_non_positive_carbs_message_explains_what_to_do(carbs):
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(carbs_grams=carbs))
    assert "větší než 0" in str(exc.value)


def test_portion_unit_is_accepted_and_optional():
    """Nove volitelne pole; stary klient (bez nej) funguje beze zmeny."""
    assert SuggestRequest(**_valid_suggest_payload()).portion_unit is None
    assert SuggestRequest(
        **_valid_suggest_payload(portion_unit="g")).portion_unit == "g"


async def test_http_error_with_dict_detail_reaches_the_client_readable():
    """`main.http_exception_handler`: dict detail se rozbali, retezec ne.

    Bez toho by se cely dict schoval do pole `error` a mobil by zase ukazal
    jen "chyba serveru". Retezcove detaily (drtiva vetsina volani) MUSI
    zustat bajt po bajtu stejne."""
    try:
        import main as main_module
    except Exception as exc:                            # pragma: no cover
        # routers/report_html.py vyzaduje Python 3.12 (viz hlavicka modulu)
        pytest.skip(f"main nelze importovat v tomto interpretu: {exc}")
    import json

    resp = await main_module.http_exception_handler(
        None,
        HTTPException(status_code=422, detail={
            "error": "carbs_over_user_limit", "message": "Zkontroluj porci."}),
    )
    body = json.loads(resp.body)
    assert body["error"] == "carbs_over_user_limit"
    assert body["message"] == "Zkontroluj porci."
    assert body["status_code"] == 422

    legacy = await main_module.http_exception_handler(
        None, HTTPException(status_code=401, detail="invalid_api_key"))
    assert json.loads(legacy.body) == {
        "error": "invalid_api_key", "status_code": 401}


# ═════════════════════════════════════════════════════════════════════════════
# I. INCIDENT-PORTION #5 (2026-07-31) — GRAMAZ UZ NEKONCI NA HOLEM 422
#
# HLASENY PRIPAD:
#   katalog: "Chocolate", default_portion_unit='g', default_portion_value=300,
#            carbs_grams=159
#   mobil posle portions=300  →  Pydantic `le=100` to odmitne JESTE PRED
#   handlerem  →  uzivatel vidi "Chyba serveru (422)" a v logu NENI NIC.
#
# Tatáz zamena semantiky jako 4. 7. (tam propustila 400 U, tady blokuje jidlo).
# Reseni = DVE NEZAVISLE meze misto jedne:
#   A) schema, BEZ KONTEXTU  : 0.01 .. 2000 = PRESNE to, co jde ulozit jako
#                              meal_events.portion_value (zrcadli ulozište)
#   B) service, S KATALOGEM  : nasobitel <= PORTION_MULTIPLIER_MAX (20×)
# Teprve B dela A bezpecnym.
# ═════════════════════════════════════════════════════════════════════════════

def test_incident_portion5_limits_are_pinned():
    """Meze jsou soucast SPECIFIKACE — zmena musi byt vedoma, ne nahodna."""
    assert PORTIONS_MIN_VALUE == 0.01
    assert PORTIONS_ABSOLUTE_MAX == 2000.0    # 2 kg/2 l v jednom jidle
    assert bcs.PORTION_MULTIPLIER_MAX == 20.0
    # Absolutni mez schematu MUSI byt volnejsi nez nejvetsi realna gramaz
    # v katalogu (300 g), jinak by zase blokovala legitimni jidlo.
    assert PORTIONS_ABSOLUTE_MAX > 300.0


def test_portion_limits_mirror_the_meal_event_contract():
    """KORENOVA PRICINA: dve mista popisovala TUTEZ velicinu jinak.

    `portions` v kalkulacce JE `meal_events.portion_value`. Kdyz kalkulacka
    pousti mensi rozsah nez ulozište, existuje legalne ulozene jidlo, ktere
    nejde spocitat — presne pripad "Chocolate 300 g" (schema melo le=100).
    Test proto porovnava meze primo se schematem meal_events."""
    from schemas.meal_event import MealEventCreate

    bounds = {}
    for constraint in MealEventCreate.model_fields["portion_value"].metadata:
        for attribute in ("ge", "le"):
            value = getattr(constraint, attribute, None)
            if value is not None:
                bounds[attribute] = float(value)
    assert bounds == {"ge": 0.01, "le": 2000.0}    # kontrakt ulozište
    assert PORTIONS_MIN_VALUE == bounds["ge"]
    assert PORTIONS_ABSOLUTE_MAX == bounds["le"]


# ── I1. REPRODUKCE HLASENEHO PRIPADU ───────────────────────────────────────

def test_chocolate_300_g_is_accepted_by_the_schema():
    """JADRO HLASENI: 300 g cokolady uz NESMI skoncit 422 na schematu."""
    req = SuggestRequest(**_valid_suggest_payload(
        portions=300.0, portion_unit="g", carbs_grams=159.0))
    assert req.portions == 300.0
    assert req.portion_unit == "g"


@pytest.mark.parametrize("portions", [10.0, 100.0, 200.0, 300.0, 1000.0])
def test_schema_accepts_the_whole_gram_range_of_the_users_catalogue(portions):
    """Uzivateluv katalog ma gramove polozky 10–300 g; rezerva do 2000."""
    assert SuggestRequest(
        **_valid_suggest_payload(portions=portions)).portions == portions


async def test_router_returns_a_dose_for_300_g_of_chocolate_not_a_422(
        monkeypatch):
    """E2E pres ROUTER (tam, kde se to rozbilo): katalog 300 g / 159 g sacharidu.

    Overuje cely retez: schema → nacteni katalogu → nasobitel 1.0 → davka.
    Klinicky: 159 g sacharidu pri ICR 10 = 15.9 U; glykemie 6.0 == cil, takze
    korekce je 0 a zadny strop nezasahuje."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar_one_or_none=None),           # router: profil (chybi)
        FakeResult(fetchone=SimpleNamespace(           # router: katalog jidla
            default_portion_unit="g",
            default_portion_value=300.0,
            carbs_grams=159.0,
        )),
        FakeResult(scalar=0),                          # service: mixed insulin
        FakeResult(scalars_all=[]),                    # zadna MIDI historie
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolu
        FakeResult(scalar=10.0),                       # ICR 10
    ])
    result = await bc_router.suggest(
        body=SuggestRequest(
            meal_id=7, portions=300.0, portion_unit="g", carbs_grams=159.0,
            current_cgm=6.0, current_iob=0.0,
            current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        ),
        request=SimpleNamespace(headers={}),
        db=db,
        current_user=SimpleNamespace(id=1),
    )
    assert result["suggested_dose"] == 15.9            # 159 g ÷ ICR 10
    assert result["portion_multiplier"] == 1.0         # 300 g == katalogova porce
    assert result["portion_basis"] == "catalog"
    assert "G_portion_unresolved" not in result["breakdown"]["guardrails_applied"]
    assert "G_carbs_catalog_mismatch" not in result["breakdown"]["guardrails_applied"]
    assert result["dose_limited"]["limited"] is False
    assert db.remaining == 0


# ── I2. VRSTVA B: POMER KE KATALOGOVE PORCI (nova, kvuli volnejsimu schematu) ─

def test_amount_equal_to_many_catalogue_portions_is_still_allowed():
    """Dvojnasobek i desetinasobek bezne porce je legitimni jidlo."""
    assert bcs._resolve_portion_multiplier(
        portions=600.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    ) == (2.0, "catalog")
    assert bcs._resolve_portion_multiplier(
        portions=100.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=10.0,
    ) == (10.0, "catalog")


def test_multiplier_exactly_at_the_limit_passes():
    """Hranice je INKLUZIVNI — 20× projde, 20.001× uz ne."""
    multiplier, basis = bcs._resolve_portion_multiplier(
        portions=20.0 * 300.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert (multiplier, basis) == (bcs.PORTION_MULTIPLIER_MAX, "catalog")


def test_amount_far_above_the_catalogue_portion_is_fail_closed():
    """PODSTATA OPRAVY: volnejsi schema NEOTEVIRA cestu zpet ke 4. 7.

    300 "ks" pri katalogove porci 1 ks = 300× → zadny nasobitel → zadna MIDI
    davka. Presne tenhle tvar vstupu (absolutni mnozstvi cteno jako pocet
    porci) vyrobil 400 U."""
    assert bcs._resolve_portion_multiplier(
        portions=300.0, portion_unit="ks",
        catalog_portion_unit="ks", catalog_portion_value=1.0,
    ) == (None, "portion_over_catalog_multiple")
    # a stejne tak nejvetsi cislo, ktere schema pousti
    assert bcs._resolve_portion_multiplier(
        portions=PORTIONS_ABSOLUTE_MAX, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=10.0,
    ) == (None, "portion_over_catalog_multiple")


def test_portion_over_catalog_multiple_has_a_czech_explanation():
    """Fail-closed duvod musi byt prelozitelny — jinak uzivatel vidi kod."""
    reason = _TR("bolus.portion_unresolved.reason.portion_over_catalog_multiple")
    assert "porce" in reason and "jednotku" in reason
    # a cely blokujici text z nej slozi vetu, ktera rekne co delat
    message = _TR("bolus.portion_unresolved.v1", detail=reason)
    assert "Nedoporučuji dávku" in message and "katalogu" in message


async def test_absurd_multiplier_never_reaches_the_meal_dose(monkeypatch):
    """Cela cesta: 2000 "ks" pri porci 1 ks → NIC se nenasobi, zadna davka."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([FakeResult(scalar=0)])                # jen mixed-insulin probe
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=PORTIONS_ABSOLUTE_MAX,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="ks",
        catalog_portion_unit="ks", catalog_portion_value=1.0,
    )
    assert r["suggested_dose"] is None                 # fail-closed
    assert "G_portion_unresolved" in r["breakdown"]["guardrails_applied"]
    # duvod se dozvi UZIVATEL, ne jen log (jinak zase "chyba serveru")
    # 🟡 U6-9 (13. 10. 2026): vykání, souhlas majitele „ty texty prosím"
    assert "mnohonásobkem vaší běžné porce" in r["message"]
    assert db.remaining == 0


async def test_blocked_multiplier_still_lets_the_carb_branch_work(monkeypatch):
    """Fail-closed NESMI znamenat "zadna pomoc".

    Kdyz pacient posle i sacharidy, ICR vetev pocita z NICH (a ty maji vlastni
    strop 500/2000 g), takze uzivatel dostane spravnou davku — jen bez
    nasobeni historicke davky. Blokovat vsechno by ho vyhnalo k rucnimu
    odhadu, coz je klinicky horsi."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(4.0)] * 5),     # historie by dala 4 U/porci
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=10.0),                       # ICR 10
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=300.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=50.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="ks",
        catalog_portion_unit="ks", catalog_portion_value=1.0,
    )
    assert "G_portion_unresolved" in r["breakdown"]["guardrails_applied"]
    assert r["suggested_dose"] == 5.0                  # 50 g ÷ ICR 10, ne 4 × 300
    assert db.remaining == 0


# ── I3. VRSTVA A: absolutni strop schematu ma CESKOU, akcni hlasku ──────────

def test_absurd_amount_is_rejected_with_a_czech_actionable_message():
    """100000 musi porad spadnout — a rict PROC a CO S TIM."""
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(portions=100000))
    message = str(exc.value)
    assert "100000" in message                          # zadana hodnota
    assert "2000" in message                            # mez
    assert "porci" in message and "jednotku" in message  # co delat
    assert "Input should be" not in message              # zadna anglictina
    # strojove citelny kod chyby zustava
    assert exc.value.errors()[0]["type"] == "portions_over_absolute_limit"


@pytest.mark.parametrize("portions", [0.0, -3.0, 0.009])
def test_zero_or_negative_amount_message_is_czech(portions):
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(portions=portions))
    message = str(exc.value)
    assert "Množství porce musí být alespoň 0.01" in message
    assert exc.value.errors()[0]["type"] == "portions_not_positive"


@pytest.mark.parametrize("portions", [float("nan"), float("inf")])
def test_non_finite_amount_is_rejected_before_any_arithmetic(portions):
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(portions=portions))
    assert exc.value.errors()[0]["type"] == "portions_not_finite"


# ── I4. KAZDA validacni chyba cesky — i ta z `Field(...)` ──────────────────

def _described(**payload_overrides):
    """Popis prvni validacni chyby tak, jak ji dostane klient."""
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(**_valid_suggest_payload(**payload_overrides))
    return describe_validation_errors(exc.value.errors())


def test_field_limit_error_is_czech_and_carries_value_and_limit():
    """`Field(le=30)` na glykemii — drive "Input should be less than or equal".

    Presne tahle trida chyb obchazela vsechny ceske hlasky."""
    described = _described(current_cgm=99.0)
    assert described["field"] == "current_cgm"
    assert described["constraint"] == "less_than_equal"
    assert described["limit"] == 30.0
    assert described["value"] == 99.0
    message = described["message"]
    assert "Aktuální glykémie" in message
    assert "99" in message and "30" in message           # hodnota i mez
    assert "mmol/L" in message                           # co ma udelat
    assert "dávka inzulinu" in message                   # proc se to hlida
    assert "Input should" not in message


def test_field_lower_bound_error_is_czech():
    """Zaporny IOB — nejtvrdsi vstupni utok, hlaska musi byt srozumitelna."""
    described = _described(current_iob=-2.0)
    assert described["constraint"] == "greater_than_equal"
    assert described["limit"] == 0.0
    assert "-2" in described["message"] and "0" in described["message"]
    assert "IOB" in described["message"]
    assert "Input should" not in described["message"]


def test_missing_required_field_is_reported_in_czech():
    with pytest.raises(ValidationError) as exc:
        SuggestRequest(meal_id=1)                        # chybi current_cgm
    described = describe_validation_errors(exc.value.errors())
    assert described["field"] == "current_cgm"
    assert described["constraint"] == "missing"
    assert "chybí" in described["message"]
    assert "Field required" not in described["message"]
    # `input` je u teto chyby CELE telo requestu — zdravotni data se do
    # chybove odpovedi neposilaji zpatky
    assert described["value"] is None


def test_naive_timestamp_error_explains_the_time_zone_in_czech():
    described = _described(current_cgm_timestamp=datetime(2026, 7, 31, 12, 0))
    assert described["constraint"] == "timezone_aware"
    assert "časovou zónu" in described["message"]
    assert "ISO 8601" in described["message"]
    assert "Input should" not in described["message"]


def test_unparseable_number_is_reported_in_czech():
    described = _described(portions="hodne")
    assert described["constraint"] == "float_parsing"
    assert "není platné číslo" in described["message"]
    assert "Input should" not in described["message"]


def test_own_validator_message_wins_over_the_generic_translation():
    """Doménová hlaska (napsana pro klinicky pripad) ma prednost."""
    described = _described(carbs_grams=CARBS_ABSOLUTE_MAX_G + 1)
    assert "bezpečnostní strop" in described["message"]
    assert described["constraint"] == "value_error"
    described_portions = _described(portions=100000)
    assert described_portions["constraint"] == "portions_over_absolute_limit"
    assert described_portions["limit"] == PORTIONS_ABSOLUTE_MAX
    assert "2000" in described_portions["message"]


@pytest.mark.parametrize("payload", [
    {"current_cgm": 99.0},                    # Field(le)
    {"current_cgm": 0.5},                     # Field(ge)
    {"current_iob": -1.0},                    # Field(ge)
    {"current_iob": 999.0},                   # Field(le)
    {"meal_id": -1},                          # Field(ge)
    {"portions": 100000},                     # vlastni validator
    {"portions": 0.0},                        # vlastni validator
    {"portions": "hodne"},                    # spatny typ
    {"carbs_grams": 3000.0},                  # vlastni validator
    {"portion_unit": ""},                     # Field(min_length)
    {"portion_unit": "x" * 80},               # Field(max_length)
    {"client_dose_count_5h": -1},             # Field(ge)
    {"cgm_fresh": "mozna"},                   # spatny typ
    {"current_cgm_timestamp": datetime(2026, 7, 31, 12, 0)},  # naive
])
def test_no_english_pydantic_text_ever_reaches_the_user(payload):
    """KONTRAKT: ZADNA validacni chyba SuggestRequest nesmi byt anglicky.

    Mobil zobrazuje `message` — kdyz tam propadne "Input should be ...",
    uzivatel vidi "Chyba serveru (422)" a nema co opravit."""
    described = _described(**payload)
    message = described["message"]
    for english in ("Input should", "Field required", "Value error,",
                    "valid number", "String should"):
        assert english not in message, message
    assert described["constraint"]                       # strojovy kod je vzdy


async def test_validation_handler_returns_the_czech_message_and_a_machine_code():
    """`main.validation_error_handler` — konec cesty k uzivateli.

    Telo odpovedi musi nest cestinu I strojove citelne pole; `detail`
    (dosavadni kontrakt) zustava."""
    try:
        import main as main_module
    except Exception as exc:                            # pragma: no cover
        pytest.skip(f"main nelze importovat v tomto interpretu: {exc}")
    import json
    from fastapi.exceptions import RequestValidationError

    with pytest.raises(ValidationError) as raised:
        SuggestRequest(**_valid_suggest_payload(portions=100000))
    resp = await main_module.validation_error_handler(
        SimpleNamespace(url=SimpleNamespace(path="/api/v1/bolus-calculator/suggest")),
        RequestValidationError(raised.value.errors()),
    )
    body = json.loads(resp.body)
    assert resp.status_code == 422
    assert body["error"] == "validation_error"           # kontrakt beze zmeny
    assert body["field"] == "portions"
    assert body["constraint"] == "portions_over_absolute_limit"
    assert body["limit"] == PORTIONS_ABSOLUTE_MAX
    assert "2000" in body["message"] and "100000" in body["message"]
    assert "Input should" not in body["message"]
    assert isinstance(body["detail"], list) and body["detail"]

    # a tataz cesta u chyby z `Field(...)`, ne z validatoru
    with pytest.raises(ValidationError) as raised_field:
        SuggestRequest(**_valid_suggest_payload(current_cgm=99.0))
    resp_field = await main_module.validation_error_handler(
        SimpleNamespace(url=SimpleNamespace(path="/x")),
        RequestValidationError(raised_field.value.errors()),
    )
    body_field = json.loads(resp_field.body)
    assert body_field["constraint"] == "less_than_equal"
    assert body_field["limit"] == 30.0
    assert "Input should" not in body_field["message"]
    assert "Aktuální glykémie" in body_field["message"]

    # ...a odpoved zustane VALIDNI JSON i pro NaN/Infinity ve vstupu
    # (Python json.loads je z tela requestu bere; kdyby se vratily zpatky,
    # mobil spadne uz na parsovani odpovedi a uvidi "chyba serveru")
    with pytest.raises(ValidationError) as raised_nan:
        SuggestRequest(**_valid_suggest_payload(portions=float("nan")))
    resp_nan = await main_module.validation_error_handler(
        SimpleNamespace(url=SimpleNamespace(path="/x")),
        RequestValidationError(raised_nan.value.errors()),
    )
    raw = resp_nan.body.decode()
    assert "NaN" not in raw and "Infinity" not in raw
    assert json.loads(raw)["constraint"] == "portions_not_finite"


def test_non_finite_values_never_leak_into_the_json_body():
    """`jsonable` — pojistka pouzita v `main.validation_error_handler`."""
    from utils.validation_messages import jsonable

    assert jsonable(float("inf")) == "inf"
    assert jsonable(float("nan")) == "nan"
    assert jsonable(3.5) == 3.5
    assert jsonable(None) is None
    assert jsonable(datetime(2026, 7, 31, 12, 0)) == "2026-07-31 12:00:00"

# ---------------------------------------------------------------------------
# K-DST-1 (30. 10. 2026, STOP A3 run3 c. 2): fixture `_tdd_doses` musi dat
# presne `days` mistnich dnu i kolem zmeny casu, v kteroukoli hodinu.
# Dnes (krok 24 h v UTC) spadne pro 30. 10. 10:30 UTC (= 11:30 SEC) → po oprave
# (krok po mistnich hodinach) projde. Vypocet davky se NEMENI — jen testova data.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "okamzik, dnu",
    [
        (datetime(2026, 10, 26, 10, 30, tzinfo=timezone.utc), 5),
        (datetime(2026, 10, 30, 10, 30, tzinfo=timezone.utc), 7),
        (datetime(2026, 10, 30, 10, 30, tzinfo=timezone.utc), 14),
        (datetime(2026, 11, 7, 10, 30, tzinfo=timezone.utc), 14),
        (datetime(2027, 3, 29, 10, 30, tzinfo=timezone.utc), 14),
    ],
)
def test_tdd_doses_kazda_davka_jiny_mistni_den_i_pres_zmenu_casu_2026_10_30(
    monkeypatch, okamzik, dnu
):
    import sys

    from utils.insulin_types import avg_tdd_from_daily, daily_tdd_local

    class _Zmrazeny(datetime):
        @classmethod
        def now(cls, tz=None):
            return okamzik.astimezone(tz) if tz else okamzik.replace(tzinfo=None)

    monkeypatch.setattr(sys.modules[__name__], "datetime", _Zmrazeny)
    davky = _tdd_doses(40.0, dnu)
    denni = daily_tdd_local(davky)
    assert len(denni) == dnu, f"{okamzik}: {len(denni)} mistnich dnu misto {dnu}"
    assert avg_tdd_from_daily(denni) == 40.0
    # vsechny davky v UZAVRENYCH dnech okna _get_tdd_stats (K-Z133-1,
    # majitel 3. 11. 2026): vcera … dnes-14 mistniho casu, nic z dneska
    from utils.insulin_types import uzavrene_dny
    dnes = okamzik.astimezone(PRAGUE_TZ).date()
    assert uzavrene_dny(denni, dnes=dnes, pocet_dnu=14) == denni
    for d in davky:
        assert d.timestamp < okamzik
