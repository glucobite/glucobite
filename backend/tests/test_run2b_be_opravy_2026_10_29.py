"""⭐ run2b (29. 10. 2026) — BE-1 až BE-4 (nálezy auditu, jen opravy chyb / formátu).

Každý test „dnes spadne → po opravě projde":
  • BE-1  ``docker/run-k2-gate.sh`` volá smazaný ``tests/test_entitlements.py`` ⇒ brána K2
          spadne na „file not found"; náhrada ``test_d11_safety_gates_2026_10_28.py``.
  • BE-2  Oura callback s ne-ASCII ``state`` ⇒ ``hmac.compare_digest`` TypeError ⇒ 500;
          teď odmítnuto jako podvržený (``None`` ⇒ 400).
  • BE-3  (a) ``state`` z query se v access logu rediguje; (b) spotřebovaný podepsaný
          ``state`` se zapíše do ``oauth_states`` ⇒ jednorázový i po restartu / na jiném workeru.
  • BE-4  český report: ``_fmt_*`` s desetinnými místy přes ``_cislo_cz_d73`` (čárka v cs,
          tečka v en) — jen FORMÁT, čísla beze změny.

Bez PostgreSQL (``--noconftest``); BE-3 (b) jede nad SQLite v paměti (jako
``test_oauth_state_persistence_2026_08.py``).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost:5432/test")
os.environ.setdefault("JWT_SECRET_KEY", "run2b-testovaci-klic-jen-pro-pytest-0123456789abcdef")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


@pytest.fixture(scope="session")
def setup_schema():
    """No-op přepis DB fixtury z conftest.py — modul DB nepotřebuje."""
    yield


# ── BE-1: brána K2 volá jen existující soubory ──────────────────────────────

def test_k2_brana_vola_jen_existujici_testy_2026_10_29():
    sh = (REPO / "docker" / "run-k2-gate.sh").read_text(encoding="utf-8")
    soubory = re.findall(r"\btests/(test_[A-Za-z0-9_]+\.py)\b", sh)
    assert soubory, "brána K2 nevolá žádný test?"
    chybi = [f for f in soubory if not (BACKEND / "tests" / f).is_file()]
    assert not chybi, f"run-k2-gate.sh volá neexistující testy: {chybi}"


def test_k2_brana_dal_hlida_pojistku_bezpecnostnich_funkci_2026_10_29():
    """Smysl zachován: nástupce ``test_entitlements.py`` (SAFETY_NEVER_GATED)."""
    sh = (REPO / "docker" / "run-k2-gate.sh").read_text(encoding="utf-8")
    assert "tests/test_entitlements.py" not in sh
    assert "tests/test_d11_safety_gates_2026_10_28.py" in sh


# ── BE-2: ne-ASCII `state` ⇒ odmítnout, ⛔ 500 ───────────────────────────────

@pytest.fixture
def oura():
    from routers import oura as _oura

    _oura._spotrebovane_podpisy.clear()
    yield _oura
    _oura._spotrebovane_podpisy.clear()


def _podvrhni_podpis(oura, znak: str) -> str:
    pre, uid, exp, nonce, sig = oura._create_state_signed(7).split(".")
    return ".".join([pre, uid, exp, nonce, znak + sig[1:]])


@pytest.mark.parametrize("znak", ["é", "Ž", "١", "\U0001F600"])
def test_ne_ascii_podpis_neni_typeerror_2026_10_29(oura, znak):
    assert oura._pop_state_user_id_signed(_podvrhni_podpis(oura, znak)) is None


@pytest.mark.parametrize("state", [
    "s1.٤٢.1.n." + "0" * 64,      # ne-ASCII číslice (int() je bere)
    "s1.7.1.ňonce." + "0" * 64,              # ne-ASCII nonce
    "s1.7.1.n." + "0" * 64 + "\n",           # koncový znak nového řádku
    "s1.7.1.n." + "0" * 63 + "G",            # ne-hex podpis
])
def test_spatny_tvar_state_odmitnut_2026_10_29(oura, state):
    assert oura._pop_state_user_id_signed(state) is None


async def test_callback_ne_ascii_state_vrati_400_ne_500_2026_10_29(oura, monkeypatch):
    class _RozbitaDB:
        async def execute(self, *a, **kw):
            raise RuntimeError('relation "oauth_states" does not exist')

        async def commit(self):
            raise RuntimeError("no db")

        async def rollback(self):
            return None

        def add(self, *a, **kw):
            raise RuntimeError("no db")

    monkeypatch.setattr(oura.oura_auth_service, "je_nakonfigurovana", lambda: True)
    r = await oura.oura_callback(code="x", state=_podvrhni_podpis(oura, "é"), db=_RozbitaDB())
    assert r.status_code == 400


# ── BE-3 (a): `state` se v access logu rediguje ─────────────────────────────

def test_access_log_rediguje_state_i_code_2026_10_29():
    from utils.access_log import REDACTED, redact_url_path

    out = redact_url_path("/api/v1/oura/callback?code=TAJNY-KOD&state=s1.7.123.abc.deadbeef")
    assert "TAJNY-KOD" not in out and "deadbeef" not in out
    assert out == f"/api/v1/oura/callback?code={REDACTED}&state={REDACTED}"


# ── BE-3 (b): jednorázovost podepsaného `state` napříč procesy ──────────────

@pytest.fixture
async def sqlite_db():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from models.base import Base
    from models.oauth_state import OAuthState

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[OAuthState.__table__])
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def test_podepsany_state_nejde_znovu_ani_po_restartu_2026_10_29(oura, sqlite_db):
    state = oura._create_state_signed(42)
    assert await oura._pop_state_user_id(sqlite_db, state) == 42
    oura._spotrebovane_podpisy.clear()          # ← restart / jiný worker
    assert await oura._pop_state_user_id(sqlite_db, state) is None


async def test_zaznam_spotreby_neni_platny_state_a_v_db_jen_hash_2026_10_29(oura, sqlite_db):
    from sqlalchemy import select

    from models.oauth_state import OAuthState

    state = oura._create_state_signed(5)
    assert await oura._pop_state_user_id(sqlite_db, state) == 5
    radky = (await sqlite_db.execute(select(OAuthState))).scalars().all()
    assert len(radky) == 1
    assert radky[0].provider == "oura_signed_used"            # ⛔ ne "oura"
    assert state.split(".")[-1] not in radky[0].state_hash    # jen otisk
    from services import oauth_state_service as svc
    assert await svc.consume_state(sqlite_db, state, "oura") is None


# ── BE-4: český report bez tečky v předformátovaných číslech ────────────────

def _report_src() -> str:
    return (BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")


def test_predformatovana_desetinna_cisla_jdou_pres_cislo_cz_2026_10_29():
    surove = re.findall(r'^\s+(_fmt_\w+) = f"\{[^}]*:\.[1-9]f\}"', _report_src(), re.M)
    assert surove == [], f"s natvrdo tečkou (cs report „6.0 %“): {surove}"


def test_pruh_a_dlazdice_tir_pres_cislo_cz_2026_10_29():
    src = _report_src()
    for promenna, vyraz in (("_fmt_tir_1f", "tir"), ("_fmt_below_1f", "below_t"),
                            ("_fmt_tar1_1f", "tar1"), ("_fmt_tbr1_1f", "tbr1")):
        assert f"{promenna} = _cislo_cz_d73({vyraz})" in src, promenna
    assert "{late_tir:.1f}" not in src and "{late_tbr1:.1f}" not in src
    assert 'f"Mezinar. TIR {_tir_eval:.1f}%' not in src


def test_cislo_cz_cs_carka_en_tecka_hodnota_stejna_2026_10_29():
    import routers.report_html as rh

    assert rh._cislo_cz_d73(6.04) == "6,0"
    assert rh._cislo_cz_d73(1.205, 2) == f"{1.205:.2f}".replace(".", ",")
    token = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._cislo_cz_d73(6.04) == "6.0"  # anglický report: tečka
    finally:
        rh._DESETINNA_CARKA_D89.reset(token)
