"""🍽️ U8 (16. 10. 2026) — kontrakt mobil × backend pro jídlo „jedním tlačítkem".

Backend se v U8 ⛔ NEMĚNÍ (výpočet dávky, `/suggest`, schéma 0103). Mobil ale
nově SPOLÉHÁ na dvě věci, které server umí už dnes — a ty se nesmí potichu
rozejít (test čte OBĚ strany):

1. **Jídlo bez katalogu** (U8-0, AI s odškrtnutým katalogem): telefon zapíše
   `meal_events.meal_id = 0` a sync pošle ``meal_name_override`` (bez
   ``meal_id``). Server ``MealEventCreate`` to přijme jen s názvem
   **≥ 2 znaky** ⇒ telefon musí mít stejnou spodní mez názvu
   (`kNazevMin`) a výchozí název „Jídlo HH:MM“.
2. **Jídlo z AI do katalogu** (U8-1, R2): `POST /meals/import?source=ai`
   vrací u položky ``meal_id`` (``MealImportItemResult``) ⇒ telefon ho čte
   (`VysledekPolozky.mealId`) a záznam jídla na něj naváže (záporné id,
   FOOD05).

Dnes (na 1db8bf46) padá: mobil `meal_id` z výsledku importu nečte
(`VysledekPolozky` nemá `mealId`) a `ZapisRychlehoJidla` neexistuje.

    backend\\.venv\\Scripts\\python.exe -m pytest --noconftest tests/test_u8_kontrakt_jidla_jednim_tlacitkem_2026_10_16.py -q
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from schemas.meal_catalog import MealImportItemResult
from schemas.meal_event import MealEventCreate

_REPO = Path(__file__).resolve().parents[2]
_MOBIL = _REPO / "mobile" / "lib"
_FORMAT = _MOBIL / "core" / "nutrition" / "meal_catalog_format.dart"
_SYNC = _MOBIL / "data" / "remote" / "sync_service.dart"
_ZAPIS = _MOBIL / "core" / "services" / "zapis_rychleho_jidla.dart"


def _cti(p: Path) -> str:
    if not p.exists():
        pytest.fail(f"Chybí {p} — kontrakt nejde ověřit.")
    return p.read_text(encoding="utf-8")


def test_import_vraci_meal_id_a_mobil_ho_cte_2026_10_16():
    assert "meal_id" in MealImportItemResult.model_fields
    r = MealImportItemResult(index=0, status="created", meal_id=812)
    assert r.model_dump()["meal_id"] == 812
    mobil = _cti(_FORMAT)
    assert "m['meal_id']" in mobil, "mobil nečte meal_id z výsledku importu"
    assert "final int? mealId;" in mobil


def test_jidlo_bez_katalogu_meal_name_override_min_2_znaky_2026_10_16():
    pole = MealEventCreate.model_fields["meal_name_override"]
    min_len = next(
        (m.min_length for m in pole.metadata if getattr(m, "min_length", None) is not None),
        None,
    )
    assert min_len == 2
    mobil = _cti(_FORMAT)
    m = re.search(r"const int kNazevMin = (\d+);", mobil)
    assert m is not None, "mobil nemá kNazevMin"
    assert int(m.group(1)) >= min_len, "telefon by poslal kratší název, server ho odmítne"
    # Server přijme záznam bez meal_id jen s názvem …
    ted = datetime.now(timezone.utc)
    ok = MealEventCreate(
        meal_name_override="Jídlo 12:30",
        timestamp=ted,
        portion_value=1,
        portion_unit="porce",
        nutrition_carbs_g=45,
    )
    assert ok.meal_id is None and ok.nutrition_carbs_g == 45
    with pytest.raises(ValueError):
        MealEventCreate(meal_name_override="J", timestamp=ted, portion_value=1, portion_unit="porce")
    # … a telefon ho tak opravdu posílá (meal bez server_id ⇒ override).
    sync = _cti(_SYNC)
    assert "if (serverMealId == null) 'meal_name_override': event.mealNameSnapshot," in sync
    assert "if (event.mealId < 0)" in sync  # FOOD05 záporné serverové id


def test_zapis_jidla_bez_katalogu_meal_id_0_a_ai_zaporne_id_2026_10_16():
    zapis = _cti(_ZAPIS)
    assert "mealId: lokalni ?? 0" in zapis
    assert "mealId = -sid;" in zapis
    assert "kZdrojImportuAi" in zapis
    assert "nutritionCarbsG: Value(j.sacharidyG)" in zapis
