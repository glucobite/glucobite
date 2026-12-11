"""U6-9 (13. 10. 2026): zbylé tykající texty, které našel U6-6, VYKAJÍ.

Majitel 13. 10. 2026: „ty texty prosím" (po upozornění, že jeden text hlídá
golden test). JEN TEXT — klíče, placeholdery, prahy, plánování alertů ani
výpočet dávky se nemění.

  1. `bolus.portion_unresolved.reason.portion_over_catalog_multiple`
     „mnohonásobkem tvé běžné porce" → „vaší" (golden literál upraven 🟡).
  2. `food_lookup_service.USDA_CARBS_NOTE` „ověř na etiketě" → „ověřte"
     (stejné znění jako mobilní `kUsdaVlakninaText`).
  3. `alert.night_hypo_nudge.v1` / `alert.post_exercise_watch.v1` „zvaž" →
     „zvažte" (tělo jemné notifikace; titulek dává mobil).

„Dnes padá" (HEAD e932bc28): vykání ve všech 4 textech (tvé / ověř / zvaž /
Zvaž) a shoda USDA textu s mobilem. Placeholdery a nezměněná fakta jsou
pojistky (na HEAD projdou, po změně musí projít dál).
"""
from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from locales import cs, en
from services import food_lookup_service as fls
from services import proactive_alerts_service as pas

_KOREN = Path(__file__).resolve().parents[2]
_KARTA = _KOREN / "mobile" / "lib" / "presentation" / "widgets" / "meal_insight_card.dart"

_P = r"[^\W\d_]"  # písmeno (Unicode)
_TYKANI = [
    "jsi", "tě", "ti", "tebe", "tobě", "tebou", "tvůj", "tvoje", "tvá", "tvé",
    "tvého", "tvém", "tvou", "tvoji", "tvých", "tvým", "sis", "ses", "abys",
    "ověř", "zvaž", "zkontroluj", "změř", "sám", "sama",
]
_TYKANI_RE = re.compile(
    rf"(?<!{_P})(?:{'|'.join(_TYKANI)})(?!{_P})", re.IGNORECASE)

# Placeholdery přesně jako na HEAD e932bc28 (žádné — texty jsou bez `{…}`).
_PLACEHOLDERY_PRED_U6_9 = {
    "bolus.portion_unresolved.reason.portion_over_catalog_multiple": set(),
    "alert.night_hypo_nudge.v1": set(),
    "alert.post_exercise_watch.v1": set(),
}


def _placeholdery(text: str) -> set[str]:
    return {pole for _, pole, _, _ in string.Formatter().parse(text)
            if pole is not None}


def _texty() -> dict[str, str]:
    t = {k: cs.MESSAGES[k] for k in _PLACEHOLDERY_PRED_U6_9}
    t["USDA_CARBS_NOTE"] = fls.USDA_CARBS_NOTE
    return t


def test_zbyle_texty_vykaji_2026_10_13():
    nalezy = {k: _TYKANI_RE.findall(v) for k, v in _texty().items()
              if _TYKANI_RE.search(v)}
    assert nalezy == {}, f"tykání: {nalezy}"


def test_nove_zneni_2026_10_13():
    assert "mnohonásobkem vaší běžné porce" in cs.MESSAGES[
        "bolus.portion_unresolved.reason.portion_over_catalog_multiple"]
    assert "zvažte kontrolu glykémie" in cs.MESSAGES["alert.night_hypo_nudge.v1"]
    assert "Zvažte kontrolu glykémie" in cs.MESSAGES["alert.post_exercise_watch.v1"]
    # Notifikace bere text z konstant služby (počítají se při importu).
    assert pas.MSG_NIGHT_HYPO == cs.MESSAGES["alert.night_hypo_nudge.v1"]
    assert pas.MSG_POST_EXERCISE == cs.MESSAGES["alert.post_exercise_watch.v1"]


def test_usda_text_stejny_jako_v_mobilu_2026_10_13():
    zdroj = _KARTA.read_text(encoding="utf-8")
    m = re.search(r"const String kUsdaVlakninaText =\s*'([^']*)';", zdroj)
    assert m, "meal_insight_card.dart: kUsdaVlakninaText nenalezen"
    assert fls.USDA_CARBS_NOTE == m.group(1)


@pytest.mark.parametrize("klic", sorted(_PLACEHOLDERY_PRED_U6_9))
def test_placeholdery_beze_zmeny_2026_10_13(klic):
    assert _placeholdery(cs.MESSAGES[klic]) == _PLACEHOLDERY_PRED_U6_9[klic]
    assert _placeholdery(en.MESSAGES[klic]) == _PLACEHOLDERY_PRED_U6_9[klic]


def test_fakta_v_textech_beze_zmeny_2026_10_13():
    """Jen oslovení — obsah (20×, svačina, orientační signál) zůstává."""
    assert "(přes 20×)" in cs.MESSAGES[
        "bolus.portion_unresolved.reason.portion_over_catalog_multiple"]
    noc = cs.MESSAGES["alert.night_hypo_nudge.v1"]
    assert "malou svačinu" in noc and "ne lékařská rada" in noc
    assert "po cvičení" in cs.MESSAGES["alert.post_exercise_watch.v1"]
    assert fls.USDA_CARBS_NOTE.startswith("Sacharidy včetně vlákniny (USDA)")
