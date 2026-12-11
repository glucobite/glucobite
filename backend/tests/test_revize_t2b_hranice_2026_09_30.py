"""Revize backendu (30. 9. 2026) — hraniční vstupy nových endpointů T2-B.

Obě díry vedly na 500 místo řádné odpovědi (docs/tester1/zaznamy/REVIZE-BACKEND.md):

1. ``POST /meals/import`` — JSON celé číslo mimo rozsah float (např. ``1e400``
   zapsané jako celé číslo) shodilo ``float()`` na ``OverflowError`` ⇒ 500 celého
   importu. Import má být „ne zbraň": položka se ODMÍTNE s důvodem (DK11),
   zbytek souboru projde.
2. ``GET /statistics/nutrition/day`` — datum na okraji kalendáře (``9999-12-31``,
   ``0001-01-01``) ⇒ ``OverflowError`` při převodu hranic dne ⇒ 500. Má být 422.

Testy jsou čisté (bez úloh na pozadí, bez DDL) — brána G5 (jeden proces) OK.
"""
import json

from httpx import AsyncClient

from schemas import meal_catalog as rules

IMPORT = "/api/v1/meals/import"
DAY = "/api/v1/statistics/nutrition/day"
OBRI = "1" + "0" * 400  # celé číslo, které se do float nevejde


def test_validate_item_obri_cele_cislo_je_odmitnuti_ne_vyjimka():
    for pole in ("portion", "kcal", "carbs_g", "portion_grams"):
        raw = json.loads(
            '{"name": "Obr", "portion": 100, "unit": "g", "%s": %s}' % (pole, OBRI)
        )
        item, err = rules.validate_item(raw)
        assert item is None, pole
        assert err is not None and err.code == "number_invalid" and err.field == pole


async def test_import_obri_cislo_odmitne_polozku_zbytek_projde(
    client: AsyncClient, auth_headers
):
    body = (
        '{"format": "%s", "version": 1, "items": ['
        '{"name": "Obr", "portion": 100, "unit": "g", "kcal": %s},'
        '{"name": "Normalni jidlo", "portion": 100, "unit": "g", "carbs_g": 20}'
        "]}" % (rules.FORMAT_ID, OBRI)
    )
    r = await client.post(
        IMPORT, content=body, params={"dry_run": "true"},
        headers={**auth_headers, "Content-Type": "application/json"},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["summary"]["rejected"] == 1 and d["summary"]["created"] == 1
    assert d["items"][0]["status"] == "rejected"
    assert d["items"][0]["reason_code"] == "number_invalid"
    assert d["items"][0]["field"] == "kcal"


async def test_denni_souhrn_okraj_kalendare_422(client: AsyncClient, auth_headers):
    for den in ("9999-12-31", "0001-01-01"):
        r = await client.get(DAY, headers=auth_headers, params={"date": den})
        assert r.status_code == 422, (den, r.status_code, r.text)
