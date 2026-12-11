"""AUDIT-FIX 2026-06: cílené regresní testy pro kritické opravy.

Testy NEVYŽADUJÍ PostgreSQL — DB vrstva je mockovaná (FakeDb/FakeResult)
a session-scoped PG fixture `setup_schema` z conftest.py je pro tento
modul přepsána no-op verzí.

Pokrývá:
  (a) FIX #1   — reset hesla mění `hashed_password` (ne neexistující
                 `password_hash`) + revokuje všechny refresh tokeny
  (b) FIX #2/C1 — "eat carbs" větev (suggested < 0) vrátí dict a NESPADNE
                 na UnboundLocalError (n/confidence)
  (c) C3       — G3 hard block při CGM < 3.9 (dose=0, G3_hypo_block)
  (d) C6       — absolutní strop ABSOLUTE_MAX_BOLUS_U (G_abs_cap)
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from routers.password_reset import ResetPasswordRequest, reset_password
from services import bolus_calculator_service as bcs
# V2c-B (25. 9. 2026, K5-2): vypočtený ISF (isf_service.odhad_isf) mimo FakeDb — autouse.
from tests.test_bolus_golden import bez_vypocteneho_isf  # noqa: E402,F401
from utils.security import verify_password


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


# ── fake DB vrstva ────────────────────────────────────────────────────────────
class FakeResult:
    def __init__(self, *, scalars_all=None, scalar=None, fetchone=None,
                 scalar_one_or_none=None, fetchall=None):
        self._scalars_all = scalars_all if scalars_all is not None else []
        self._scalar = scalar
        self._fetchone = fetchone
        self._soon = scalar_one_or_none
        self._fetchall = fetchall if fetchall is not None else []

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._scalars_all))

    def scalar(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._soon

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return list(self._fetchall)


class FakeDb:
    """Vrací připravené FakeResult v pořadí volání db.execute()."""

    def __init__(self, results):
        self._results = list(results)
        self.added = []
        self.committed = False
        self.flushed = False

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepřipravil dost FakeResult pro db.execute()"
        return self._results.pop(0)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def flush(self):
        self.flushed = True

    async def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = 999


def _protocol(amount: float):
    """Úspěšný MealProtocol s jedním bolusem propojeným na toto jídlo."""
    return SimpleNamespace(
        actions=[{"type": "bolus", "amount": amount, "linked_to": "this_meal"}],
    )


def _profile_row(isf_manual=2.0, target_postmeal=6.0):
    return SimpleNamespace(
        target_low=4.0, target_high=8.0,
        target_postmeal=target_postmeal, isf_manual=isf_manual,
    )


async def _fake_pizza(db, user_id, meal_id, **kwargs):
    # `**kwargs` od 2026-09-02 — viz `_no_pizza` v tests/test_bolus_golden.py.
    return {"detected": False}


def _fake_server_iob(value: float):
    """A2 (AUDIT-CODEX-2 2026-07): suggest_dose nově počítá IOB SERVEROVĚ
    (_compute_server_iob → 2 dotazy + iob_service). Tyto mock-DB testy izolují
    tu logiku stejně jako detect_delayed_absorption — vrátí řízenou hodnotu,
    aby pořadí FakeResult zůstalo o výpočtu dávky, ne o IOB dotazech."""
    async def _inner(db, user_id):
        return value
    return _inner


# ── (c) C3 — hard block při hypoglykémii ─────────────────────────────────────
async def test_g3_hard_block_below_39():
    """CGM < 3.9 → dose=0, guardrail G3_hypo_block, NESMÍ spadnout."""
    db = FakeDb([])  # hard block se vrací PŘED jakýmkoli db.execute()
    result = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert isinstance(result, dict)
    assert result["suggested_dose"] == 0
    assert result["eat_carbs_instead"] is True
    assert "G3_hypo_block" in result["breakdown"]["guardrails_applied"]
    # 🟡 V-1 U6 (13. 10. 2026): U6-6 dal textu `bolus.hypo_block.v1` diakritiku
    # — dřív „Aktivni hypoglykemie", teď „Aktivní hypoglykémie".
    assert any("hypoglykémie" in w.lower() for w in result["warnings"])
    # suggestion se uloží s dose=0
    assert db.committed
    assert len(db.added) == 1
    assert db.added[0].suggested_dose == 0
    assert "G3_hypo_block" in db.added[0].guardrails_triggered


async def test_g3_hard_block_boundary_39_not_blocked(monkeypatch):
    """CGM == 3.9 NENÍ hypo blok (hranice je ostrá < 3.9) — G7 insufficient."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _fake_server_iob(0.0))  # A2
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),   # protocols (same bucket) — prázdné
        FakeResult(scalars_all=[]),   # fallback all buckets — prázdné
        FakeResult(scalar=0),         # G7 total count
    ])
    result = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.9, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert result["suggested_dose"] is None
    assert "G7_insufficient_data" in result["breakdown"]["guardrails_applied"]


# ── (b) FIX #2 / C1 — "eat carbs" větev nesmí spadnout ───────────────────────
async def test_eat_carbs_branch_returns_dict_no_unbound_local(monkeypatch):
    """Vysoké IOB → suggested < 0 → M279 eat-carbs response (dříve 500)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _fake_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _fake_server_iob(12.0))  # A2
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_protocol(6.0)] * 3),   # protocols (>=3)
        FakeResult(fetchone=_profile_row()),            # profil (manual ISF)
        FakeResult(scalar=0),                           # matched IOB probe
        FakeResult(scalar=None),                        # TDD (None)
        FakeResult(scalar=0),                           # G10 recent boluses
    ])
    # meal_dose 6.0 + correction (5.5-6.0)/2 + iob_adj -12.0 → suggested < 0
    # A1: cgm_fresh=True → korekce se aplikuje (netestujeme zde stale větev).
    # A2: server IOB je 12.0 (monkeypatch) → iob_adj = -12.0 (jako dřív klient).
    result = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=5.5, current_iob=12.0,
        current_trend="stable", current_trend_rate=0.0,
        cgm_fresh=True,
    )
    assert isinstance(result, dict)
    assert result["suggested_dose"] == 0
    assert result["eat_carbs_instead"] is True
    assert result["recommended_carbs_g"] >= 5
    assert "M279_eat_carbs" in result["breakdown"]["guardrails_applied"]
    # C1: n/confidence definované — dříve UnboundLocalError
    assert result["midi_count"] == 3
    assert result["confidence"] == "medium"
    # C2: odečítá se celé current_iob
    assert result["breakdown"]["iob_adjustment"] == -12.0
    assert db.committed
    assert db.added[0].suggested_dose == 0


# ── (d) C6 — absolutní strop dávky ───────────────────────────────────────────
async def test_absolute_cap_applied_without_tdd(monkeypatch):
    """Obří MIDI průměr + TDD=None → dávka capnutá na ABSOLUTE_MAX_BOLUS_U.

    B2 (majitel 1. 10. 2026, A2): strop je 30 U ⇒ historie 40 U (dřív 30 U,
    která pod stropem 20 U stačila)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _fake_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _fake_server_iob(0.0))  # A2
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_protocol(40.0)] * 5),  # protocols (n=5); B2: 40 > 30 U
        FakeResult(fetchone=_profile_row()),            # profil (manual ISF)
        FakeResult(scalar=0),                           # matched IOB probe
        FakeResult(scalars_all=[]),                     # TDD (canonical) → prázdné → None → G2 skip
        FakeResult(scalar=0),                           # G10 recent boluses
        FakeResult(scalars_all=[]),                     # history all_protos
    ])
    # A1: cgm_fresh=True → netestujeme stale větev (chceme normální dávku + cap).
    result = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        cgm_fresh=True,
    )
    assert result["suggested_dose"] == bcs.ABSOLUTE_MAX_BOLUS_U
    assert "G_abs_cap" in result["breakdown"]["guardrails_applied"]
    assert db.added[0].suggested_dose == bcs.ABSOLUTE_MAX_BOLUS_U


async def test_mixed_insulin_blocks_bolus_recommendation():
    db = FakeDb([FakeResult(scalar=1)])
    result = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=7.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        cgm_fresh=True,
    )
    assert result["suggested_dose"] is None
    assert result["confidence"] == "low"
    assert "G_mixed_insulin_unsupported" in result["breakdown"]["guardrails_applied"]
    assert "směsného inzulínu" in result["message"]
    assert not db.added


def test_future_cgm_timestamp_is_never_fresh():
    now = datetime(2026, 7, 11, 12, tzinfo=timezone.utc)
    assert bcs._is_cgm_stale(
        True, now + timedelta(microseconds=1), now
    ) is True


async def test_expired_bolus_suggestion_cannot_be_accepted():
    suggestion = SimpleNamespace(
        created_at=datetime.now(timezone.utc) - timedelta(minutes=6),
        actual_dose=None,
    )
    db = FakeDb([FakeResult(scalar=suggestion)])
    result = await bcs.confirm_suggestion(
        db=db,
        user_id=1,
        suggestion_id=10,
        actual_dose=2.0,
        current_cgm=6.0,
        current_cgm_timestamp=datetime.now(timezone.utc),
        current_iob=0.0,
    )
    assert result == {"status": "expired"}
    assert suggestion.actual_dose is None


async def test_bolus_acceptance_requires_current_inputs():
    suggestion = SimpleNamespace(
        created_at=datetime.now(timezone.utc),
        actual_dose=None,
    )
    db = FakeDb([FakeResult(scalar=suggestion)])
    result = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=10, actual_dose=2.0,
    )
    assert result == {"status": "revalidation_required"}
    assert suggestion.actual_dose is None


def test_shared_guardrails_absolute_cap_unit():
    """_apply_shared_guardrails: strop = ABS (30 U) vždy; 40 % TDD jen upozornění.

    B2 (majitel 1. 10. 2026, A2 — přepsaný zamčený test): dřív strop
    min(ABS 20, 0.4×TDD) a TDD 30 + 18 U ⇒ 12 U. Nově G2 jen při aktivním
    inzulinu > 0 (A1) a 40 % TDD jen upozornění ⇒ 18 U zůstane."""
    g, w = [], []
    # TDD None → ABSOLUTE_MAX_BOLUS_U (30 U)
    dose = bcs._apply_shared_guardrails(
        50.0, relative_cap=None, cap_label="test",
        current_cgm=6.0, current_iob=0.0, tdd=None, guardrails=g, warnings=w)
    assert dose == bcs.ABSOLUTE_MAX_BOLUS_U == 30.0
    assert "G_abs_cap" in g
    # TDD=30, IOB 0 → 18 U zůstane (40 % = 12 U je jen upozornění)
    g2, w2 = [], []
    limits2 = []
    dose2 = bcs._apply_shared_guardrails(
        18.0, relative_cap=None, cap_label="test",
        current_cgm=6.0, current_iob=0.0, tdd=30.0, guardrails=g2, warnings=w2,
        limits=limits2)
    assert dose2 == 18.0
    assert "G2_kombiob_limit" not in g2 and "G_abs_cap" not in g2
    assert limits2 == [{
        "guardrail": "G_tdd40_warning", "kind": "warning",
        "from_u": 18.0, "to_u": 18.0, "limit_u": 12.0,
    }]


def test_shared_guardrails_icr_no_floor_when_need_negative():
    """C4: při čistě záporné potřebě guardraily NEPODLAŽUJÍ na 0.5 U."""
    g, w = [], []
    # IOB 10 U, TDD 20 → max kombIOB 8.0 → dávka 5 U se stáhne na -2.0
    dose = bcs._apply_shared_guardrails(
        5.0, relative_cap=10.0, cap_label="test",
        current_cgm=6.0, current_iob=10.0, tdd=20.0, guardrails=g, warnings=w)
    assert dose <= 0
    assert "G2_kombiob_limit" in g


# ── (a) FIX #1 — reset hesla skutečně mění hashed_password ───────────────────
async def test_reset_password_updates_hashed_password_and_revokes_tokens():
    user = SimpleNamespace(id=7, hashed_password="$old$hash")
    token = SimpleNamespace(
        user_id=7, used=False,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    rt1 = SimpleNamespace(is_revoked=False)
    rt2 = SimpleNamespace(is_revoked=False)
    db = FakeDb([
        FakeResult(scalar_one_or_none=token),       # token lookup
        FakeResult(scalar_one_or_none=user),        # user lookup
        FakeResult(scalars_all=[rt1, rt2]),         # revoke_all_for_user select
    ])
    body = ResetPasswordRequest(token="tok123", new_password="NoveHeslo123!")
    resp = await reset_password(body, db=db)

    assert "success" in resp.message.lower()
    # správný sloupec: hashed_password (ne password_hash!)
    assert user.hashed_password != "$old$hash"
    assert verify_password("NoveHeslo123!", user.hashed_password)
    assert getattr(user, "password_hash", None) is None, \
        "Nesmí se zapisovat na neexistující atribut password_hash"
    assert token.used is True
    # revokace všech refresh tokenů
    assert rt1.is_revoked is True
    assert rt2.is_revoked is True
    assert db.committed
