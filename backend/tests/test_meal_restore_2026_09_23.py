"""
Obnova dříve smazaného jídla (23. 9. 2026).

Kontext: klient při POST /meals/ na klíč, který už na serveru existuje jako
soft-smazaný, dostane 409 + `is_active: false` a ZEPTÁ SE uživatele. Volba
„Obnovit" = PUT /meals/{id} s `{"is_active": true}`. Do dneška to nešlo:
`MealService.update` hledal přes `get_or_404`, který smazané jídlo nevidí
→ 404 a obnova byla mrtvá cesta.

Hlídá se:
  A. 409 na smazaný klíč nese `id` + `is_active: false` (klient na tom staví).
  B. PUT `{"is_active": true}` smazané jídlo OBNOVÍ (200, poté GET 200).
  C. Běžný PUT (bez `is_active: true`) na smazané jídlo dál vrací 404 —
     obnova je výslovná, ⛔ ne vedlejší efekt jakékoli úpravy.
  D. Obnova cizího jídla = 404 (izolace uživatelů se nemění).
"""
import pytest
from httpx import AsyncClient

from models.meal import Meal


def _rozbal_409(telo: dict) -> dict:
    """\U0001f6a4\U0001f6a4 T\u011blo 409 M\u00c1 JIN\u00dd TVAR, NE\u017d `{"detail": ...}`.

    `main.py:609` m\u00e1 vlastn\u00ed handler na `HTTPException`. Kdy\u017e detail nen\u00ed
    dict s kl\u00ed\u010dem ``error``, zabal\u00ed ho: ``{"error": <detail>, "status_code": N}``.
    `MealService.create` pos\u00edl\u00e1 detail s kl\u00ed\u010dem ``message`` \u21d2 po dr\u00e1t\u011b
    p\u0159ijde ``{"error": {"message": ..., "id": N, "is_active": false}}``.

    \u2b50\u2b50 *Tvar odpov\u011bdi je smlouva. Kdo si ji jen pamatuje, ji\u017e ji nezn\u00e1.*
    Klient (`sync_service.dart`) m\u011bl v koment\u00e1\u0159i napsan\u00fd tvar, kter\u00fd
    \u26d4 nikdy nechodil \u2014 a cel\u00e1 v\u011btev \u201ectu d\u0159\u00edv\u011bj\u0161\u00ed smaz\u00e1n\u00ed\u201c se proto
    \u26d4 nikdy nespustila. Na\u0161el to a\u017e tenhle test 23. 9. 2026.

    \u2b50 Bere v\u0161echny t\u0159i tvary \u2014 stejn\u011b jako klient po oprav\u011b.
    """
    for klic in ("error", "detail"):
        vnitrek = telo.get(klic)
        if isinstance(vnitrek, dict) and "id" in vnitrek:
            return vnitrek
    if "id" in telo:
        return telo
    raise AssertionError(
        f"\u26d4 V t\u011ble 409 nen\u00ed `id` ani pod `error`, ani pod `detail`, "
        f"ani naplocho. Cel\u00e9 t\u011blo: {telo!r}"
    )


async def _smaz(client: AsyncClient, auth_headers: dict, meal_id: int) -> None:
    resp = await client.delete(f"/api/v1/meals/{meal_id}", headers=auth_headers)
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_409_na_smazany_klic_nese_is_active_false(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    await _smaz(client, auth_headers, test_meal.id)

    resp = await client.post(
        "/api/v1/meals/",
        headers=auth_headers,
        json={
            "key": test_meal.key,
            "name": test_meal.name,
            "default_portion_unit": "porce",
            "default_portion_value": 1.0,
        },
    )
    assert resp.status_code == 409
    telo = resp.json()
    detail = _rozbal_409(telo)
    assert detail["id"] == test_meal.id, (
        f"\u26d4 409 nenese `id` existuj\u00edc\u00edho j\u00eddla. Cel\u00e9 t\u011blo: {telo!r}"
    )
    assert detail["is_active"] is False, (
        f"\u26d4 409 nenese `is_active: false`. Klient na tom stav\u00ed "
        f"rozhodnut\u00ed \u201eobnovit / nechat smazan\u00e9\u201c. Cel\u00e9 t\u011blo: {telo!r}"
    )


@pytest.mark.asyncio
async def test_put_is_active_true_obnovi_smazane_jidlo(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    await _smaz(client, auth_headers, test_meal.id)
    assert (
        await client.get(f"/api/v1/meals/{test_meal.id}", headers=auth_headers)
    ).status_code == 404

    resp = await client.put(
        f"/api/v1/meals/{test_meal.id}",
        headers=auth_headers,
        json={"is_active": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_active"] is True

    get_resp = await client.get(
        f"/api/v1/meals/{test_meal.id}", headers=auth_headers
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == test_meal.id


@pytest.mark.asyncio
async def test_bezny_put_na_smazane_jidlo_je_dal_404(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """Obnova je jen přes výslovné `is_active: true` — přejmenování smazaného
    jídla ho NESMÍ tiše vzkřísit."""
    await _smaz(client, auth_headers, test_meal.id)

    resp = await client.put(
        f"/api/v1/meals/{test_meal.id}",
        headers=auth_headers,
        json={"name": "Přejmenované"},
    )
    assert resp.status_code == 404

    # ani `is_active: false` (no-op na smazaném) není obnova
    resp = await client.put(
        f"/api/v1/meals/{test_meal.id}",
        headers=auth_headers,
        json={"is_active": False},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_obnova_neexistujiciho_jidla_je_404(
    client: AsyncClient, auth_headers: dict
):
    resp = await client.put(
        "/api/v1/meals/999999",
        headers=auth_headers,
        json={"is_active": True},
    )
    assert resp.status_code == 404
