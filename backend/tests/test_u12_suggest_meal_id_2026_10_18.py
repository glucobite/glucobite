"""U12 / K-U11-2 (R2 B, majitel 18. 10. 2026): `/suggest` s cizím nebo
neexistujícím `meal_id`.

Rozhodnutí majitele „R2 - B": jídlo, které pro přihlášený účet neexistuje
(smazané, nebo patří JINÉMU účtu), se k návrhu NEPŘIPOJÍ — návrh se spočítá
stejně jako dřív, uloží se s `meal_id = NULL` a odpověď nese varování (DK11)
a pole `meal_not_found: true`.

⛔ Matematika beze změny: `bolus_calculator_service.py` se nemění; čísla
návrhu se špatným `meal_id` jsou STEJNÁ jako bez jídla (`meal_id = 0`).

„Dnes padá" (HEAD 40c352e2, před U12):
  * neexistující id ⇒ 500 (`ForeignKeyViolation bolus_suggestions_meal_id_fkey`,
    zkušebna F1) ⇒ testy 1 a 4 spadnou;
  * cizí id ⇒ 200, ale řádek `bolus_suggestions.meal_id` = CIZÍ id a žádné
    varování (zkušebna F2) ⇒ test 2 spadne;
  * vlastní id ⇒ test 3 je pojistka (projde i dnes, chrání do budoucna).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from httpx import AsyncClient

from locales import cs
from models.bolus_suggestion import BolusSuggestion
from models.meal import Meal
from models.meal_category import MealCategory
from models.user import User
from models.user_profile import UserProfile
from utils.security import hash_password

SUGGEST = "/api/v1/bolus-calculator/suggest"
NEEXISTUJICI_ID = 99_999_999
_VAROVANI = cs.MESSAGES["bolus.meal_not_found.v1"]
_VOLATILE = {"suggestion_id", "generated_at", "expires_at", "id", "created_at"}


def _bez_volatilnich(x):
    if isinstance(x, dict):
        return {k: _bez_volatilnich(v) for k, v in x.items() if k not in _VOLATILE}
    if isinstance(x, list):
        return [_bez_volatilnich(v) for v in x]
    return x


def _telo(meal_id: int) -> dict:
    return {
        "meal_id": meal_id, "portions": 1.0, "carbs_grams": 40.0,
        "current_cgm": 7.0, "current_iob": 0.0, "current_trend": "stable",
        "cgm_fresh": True,
        "current_cgm_timestamp": datetime.now(timezone.utc).isoformat(),
    }


async def _profil(db, user_id: int) -> None:
    db.add(UserProfile(user_id=user_id, icr=10.0, isf_manual=2.0))
    await db.flush()


async def _jidlo(db, user_id: int, nazev: str) -> Meal:
    cat = MealCategory(
        user_id=user_id, name=f"Kat {nazev}", name_normalized=f"kat {nazev.lower()}",
        color="#c2410c", icon="🧪", sort_order=99, is_active=True,
    )
    db.add(cat)
    await db.flush()
    meal = Meal(
        user_id=user_id, category_id=cat.id, category_snapshot=cat.name,
        key=f"u12_{uuid.uuid4().hex[:8]}", name=nazev,
        name_normalized=nazev.lower(), default_portion_unit="porce",
        default_portion_value=1.0, carbs_grams=40.0,
        is_favorite=False, is_active=True,
    )
    db.add(meal)
    await db.flush()
    return meal


async def _cizi_uzivatel(db) -> User:
    u = User(
        email=f"cizi_{uuid.uuid4().hex[:6]}@glucobite.local",
        username=f"cizi_{uuid.uuid4().hex[:6]}",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _ulozene_meal_id(db, suggestion_id):
    assert suggestion_id, "návrh se měl uložit (ICR cesta se sacharidy)"
    r = await db.execute(
        sa.select(BolusSuggestion.meal_id).where(BolusSuggestion.id == suggestion_id)
    )
    return r.scalar_one()


async def test_suggest_neexistujici_jidlo_200_varovani_a_null_2026_10_18(
    client: AsyncClient, auth_headers, db, test_user,
):
    """F1: neexistující `meal_id` ⇒ 200 + varování + uložené `meal_id` NULL (dnes 500)."""
    await _profil(db, test_user.id)
    r = await client.post(SUGGEST, headers=auth_headers, json=_telo(NEEXISTUJICI_ID))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["meal_not_found"] is True
    assert _VAROVANI in j["warnings"]
    assert await _ulozene_meal_id(db, j["suggestion_id"]) is None


async def test_suggest_cizi_jidlo_200_varovani_a_null_2026_10_18(
    client: AsyncClient, auth_headers, db, test_user,
):
    """F2: `meal_id` jiného účtu ⇒ 200 + varování + NULL; nic z cizího jídla v odpovědi."""
    await _profil(db, test_user.id)
    cizi = await _cizi_uzivatel(db)
    cizi_jidlo = await _jidlo(db, cizi.id, "Cizí tajné jídlo")
    r = await client.post(SUGGEST, headers=auth_headers, json=_telo(cizi_jidlo.id))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["meal_not_found"] is True
    assert _VAROVANI in j["warnings"]
    assert "Cizí tajné jídlo" not in r.text
    assert await _ulozene_meal_id(db, j["suggestion_id"]) is None


async def test_suggest_vlastni_jidlo_beze_zmeny_2026_10_18(
    client: AsyncClient, auth_headers, db, test_user,
):
    """Vlastní jídlo: připojí se jako dřív, žádné nové varování (pojistka)."""
    await _profil(db, test_user.id)
    moje = await _jidlo(db, test_user.id, "Moje rýže")
    r = await client.post(SUGGEST, headers=auth_headers, json=_telo(moje.id))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["meal_not_found"] is False
    assert _VAROVANI not in j["warnings"]
    assert await _ulozene_meal_id(db, j["suggestion_id"]) == moje.id


async def test_suggest_cisla_stejna_se_spatnym_meal_id_i_bez_jidla_2026_10_18(
    client: AsyncClient, auth_headers, db, test_user,
):
    """⛔ Matematika: návrh se špatným `meal_id` = návrh bez jídla (`meal_id` 0).

    Liší se jen přidané varování na konci `warnings` a `meal_not_found`.
    """
    await _profil(db, test_user.id)
    cizi = await _cizi_uzivatel(db)
    cizi_jidlo = await _jidlo(db, cizi.id, "Cizí knedlík")

    r0 = await client.post(SUGGEST, headers=auth_headers, json=_telo(0))
    assert r0.status_code == 200, r0.text
    zaklad = r0.json()
    assert zaklad["meal_not_found"] is False
    assert zaklad["suggested_dose"] is not None

    for spatne_id in (NEEXISTUJICI_ID, cizi_jidlo.id):
        r = await client.post(SUGGEST, headers=auth_headers, json=_telo(spatne_id))
        assert r.status_code == 200, (spatne_id, r.text)
        j = r.json()
        assert j["warnings"][-1] == _VAROVANI
        j["warnings"] = j["warnings"][:-1]
        j["meal_not_found"] = False
        assert _bez_volatilnich(j) == _bez_volatilnich(zaklad), spatne_id
        # Čísla dávky výslovně (čitelnost při pádu):
        assert j["suggested_dose"] == zaklad["suggested_dose"]
        assert j["confidence"] == zaklad["confidence"]
