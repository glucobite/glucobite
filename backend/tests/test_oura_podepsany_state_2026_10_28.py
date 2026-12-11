"""Oura ``_pending_states`` (28. 10. 2026) — záložní OAuth `state` je PODEPSANÝ.

⭐ Dnes spadne (záloha = dict ``_pending_states`` v paměti procesu ⇒ po restartu
/ na jiném workeru se rozdělané přihlášení ztratí; ``_create_state_signed``
neexistuje) → po opravě projde.
Hlídá: platný state projde i po „restartu" (jiný proces = prázdná paměť),
podvržený / upravený / prošlý / opakovaný state se odmítne, ⛔ žádné nové
tajemství (klíč odvozený z ``jwt_secret_key``). Bez DB.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from config import settings
from routers import oura


@pytest.fixture(autouse=True)
def _cisto():
    oura._spotrebovane_podpisy.clear()
    yield
    oura._spotrebovane_podpisy.clear()


class _RozbitaDB:
    async def execute(self, *a, **kw):
        raise RuntimeError('relation "oauth_states" does not exist')

    async def commit(self):
        raise RuntimeError("no db")

    async def rollback(self):
        return None

    def add(self, *a, **kw):
        raise RuntimeError("no db")


def test_dict_v_pameti_uz_neni_2026_10_28():
    assert not hasattr(oura, "_pending_states")
    assert not hasattr(oura, "_create_state_in_memory")


def test_platny_state_projde_i_po_restartu_2026_10_28():
    state = oura._create_state_signed(42)
    assert state.startswith("s1.") and len(state.split(".")) == 5
    oura._spotrebovane_podpisy.clear()          # ← „restart" / jiný worker
    assert oura._pop_state_user_id_signed(state) == 42


def test_state_jde_pouzit_jen_jednou_2026_10_28():
    state = oura._create_state_signed(5)
    assert oura._pop_state_user_id_signed(state) == 5
    assert oura._pop_state_user_id_signed(state) is None


@pytest.mark.parametrize("uprava", ["user", "exp", "nonce", "podpis", "prefix"])
def test_podvrzeny_state_odmitnut_2026_10_28(uprava):
    pre, uid, exp, nonce, sig = oura._create_state_signed(7).split(".")
    if uprava == "user":
        uid = "8"
    elif uprava == "exp":
        exp = str(int(exp) - 60)
    elif uprava == "nonce":
        nonce = nonce[:-1] + ("A" if nonce[-1] != "A" else "B")
    elif uprava == "podpis":
        sig = ("0" if sig[0] != "0" else "1") + sig[1:]
    else:
        pre = "s2"
    assert oura._pop_state_user_id_signed(".".join([pre, uid, exp, nonce, sig])) is None


@pytest.mark.parametrize("nesmysl", [
    "", "z" * 64, "s1.a.b.c.d", "s1.1.2.3", "s1.1.x.n." + "0" * 64,
])
def test_nesmyslny_state_odmitnut_2026_10_28(nesmysl):
    assert oura._pop_state_user_id_signed(nesmysl) is None


def test_prosly_state_odmitnut_2026_10_28():
    stary = datetime.now(timezone.utc) - timedelta(minutes=11)
    assert oura._pop_state_user_id_signed(oura._create_state_signed(3, now=stary)) is None
    cerstvy = datetime.now(timezone.utc) - timedelta(minutes=9)
    assert oura._pop_state_user_id_signed(oura._create_state_signed(3, now=cerstvy)) == 3


def test_jine_jwt_tajemstvi_podpis_neuzna_2026_10_28(monkeypatch):
    state = oura._create_state_signed(11)
    monkeypatch.setattr(settings, "jwt_secret_key", settings.jwt_secret_key + "-jiny")
    assert oura._pop_state_user_id_signed(state) is None


async def test_zaloha_pri_rozbite_db_je_podepsana_2026_10_28():
    state = await oura._create_state(_RozbitaDB(), user_id=9)
    assert state.startswith("s1.")
    oura._spotrebovane_podpisy.clear()          # ← „restart"
    assert await oura._pop_state_user_id(_RozbitaDB(), state) == 9
    assert await oura._pop_state_user_id(_RozbitaDB(), state) is None
