"""⭐ B6 (medicínský audit 2026-10, M-014): „Na pero" — kolik jde opravdu píchnout.

PROČ
----
Kalkulačka počítá s přesností 0,1 U (např. 5,6 U), ale pero dá jen celé
kroky (NovoPen 6 po 1 U, NovoPen Echo Plus po 0,5 U) a nejméně jeden krok.
Uživatel si dnes zaokrouhluje sám a v hlavě. B6 mu řekne, co z toho na pero
vychází, a kdy je bezpečnější zaokrouhlit DOLŮ.

⛔ CO SE NEMĚNÍ (runbook B6 bod 6, NOC-OTAZKY A13)
----------------------------------------------------
* ``suggested_dose`` ani žádné číslo návrhu se tu NEMĚNÍ — funkce dostane
  hotové číslo a vrátí NOVÝ slovník vedle něj. Zaokrouhluje se JEN zobrazení.
* Mobil ⛔ nikdy nepředvyplní upravenou dávku (``editedDose``) touto
  hodnotou — předvyplněná zůstává přesná dávka ze serveru.
* Pravidlo 0.8: výpočet je JEN tady na serveru; mobil hodnotu jen zobrazí
  (žádná Dart kopie).

PRAVIDLO (runbook B6 bod 3–4, schváleno majitelem)
--------------------------------------------------
* celkem < 0,5 U ⇒ „0 U — další inzulin není potřeba";
* 0,5 U ≤ celkem < krok ⇒ „Méně než {step} U — pero dá nejméně {step} U.
  Rozhodni sám (klidně 0)." (číslo na pero se neukáže);
* jinak nejbližší násobek kroku (polovina nahoru), ale **dolů**, když
  CGM < 6,0, NEBO trend klesá (``falling`` / ``fallingFast`` /
  ``falling_fast`` nebo rychlost < −0,03 mmol/l/min), NEBO
  aktivní inzulin × ISF > 3 mmol/l. Důvod se napíše malým písmem.

Krok pera posílá mobil v ``/suggest`` (``pen_step_u``, NOC-OTAZKY B18);
chybí-li, platí 1,0 U. ``user_pen_configs`` server pro tohle ⛔ nečte
(je to jen záloha konfigurace, viz docstring modelu).
"""
from __future__ import annotations

import math
from typing import Any, Optional

from utils.i18n import translator

# ── Konstanty runbooku B6 ────────────────────────────────────────────────
VYCHOZI_KROK_U = 1.0          # pero bez kroku / starý klient
PRAH_NULY_U = 0.5             # pod tím „0 U" (navazuje na přesnou nulu)
CGM_DOLU_POD = 6.0            # mmol/l
RYCHLOST_DOLU_POD = -0.03     # mmol/l/min
IOB_X_ISF_DOLU_NAD = 3.0      # mmol/l (kolik aktivní inzulin ještě sníží)
TRENDY_KLESA = ("falling", "fallingFast", "falling_fast")

STAV_NULA = "nula"
STAV_MENE_NEZ_KROK = "mene_nez_krok"
STAV_DAVKA = "davka"

DUVOD_CGM = "cgm_pod_6"
DUVOD_KLESA = "klesa"
DUVOD_IOB = "aktivni_inzulin"

_EPS = 1e-9


def _konecne(x: Any) -> Optional[float]:
    """Číslo, nebo None (None / NaN / nekonečno / ne-číslo)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def platny_krok(krok: Any) -> float:
    """Krok pera: kladné konečné číslo, jinak výchozí 1,0 U."""
    k = _konecne(krok)
    return k if k is not None and k > 0 else VYCHOZI_KROK_U


def duvody_dolu(
    cgm: Any = None,
    trend: Optional[str] = None,
    iob: Any = None,
    isf: Any = None,
    rychlost: Any = None,
) -> list[str]:
    """Proč zaokrouhlit dolů (prázdný seznam = nejbližší násobek).

    Chybějící údaj podmínku nespouští (nevíme ⇒ neplatí) — výsledek je pak
    nejbližší násobek, tedy přesně to, co by si uživatel zaokrouhlil sám.
    """
    out: list[str] = []
    c = _konecne(cgm)
    if c is not None and c < CGM_DOLU_POD:
        out.append(DUVOD_CGM)
    r = _konecne(rychlost)
    if (trend in TRENDY_KLESA) or (r is not None and r < RYCHLOST_DOLU_POD):
        out.append(DUVOD_KLESA)
    i, s = _konecne(iob), _konecne(isf)
    if i is not None and s is not None and i * s > IOB_X_ISF_DOLU_NAD + _EPS:
        out.append(DUVOD_IOB)
    return out


def _cislo_txt(x: float, locale: Optional[str]) -> str:
    """5 · 5,5 (cs) / 5.5 (en) — bez zbytečné desetinné nuly."""
    if abs(x - round(x)) < _EPS:
        return str(int(round(x)))
    s = f"{x:.1f}"
    return s if (locale or "cs").lower().startswith("en") else s.replace(".", ",")


def na_pero(
    celkem: Any,
    krok: Any = VYCHOZI_KROK_U,
    cgm: Any = None,
    trend: Optional[str] = None,
    iob: Any = None,
    isf: Any = None,
    rychlost: Any = None,
    locale: Optional[str] = "cs",
) -> Optional[dict]:
    """Kolik dát na pero z přesné dávky ``celkem`` (U). ⛔ ``celkem`` nemění.

    Vrací ``None``, když dávka není (None / NaN / záporná) — mobil pak řádek
    „Na pero" neukáže (dávka sama má vlastní vysvětlení). Jinak slovník::

        {"celkem_u", "krok_u", "stav", "davka_u", "dolu", "duvody",
         "text", "poznamka"}

    ``davka_u`` je ``None`` ve stavu „méně než krok" (číslo na pero se
    vědomě neukazuje — rozhoduje člověk, DK11: ⛔ ne tichá nula).
    """
    c = _konecne(celkem)
    if c is None or c < 0:
        return None
    k = platny_krok(krok)
    tr = translator(locale)
    krok_txt = _cislo_txt(k, tr.locale)
    zaklad = {"celkem_u": round(c, 2), "krok_u": k}

    if c < PRAH_NULY_U - _EPS:
        return {**zaklad, "stav": STAV_NULA, "davka_u": 0.0, "dolu": False,
                "duvody": [], "text": tr("bolus.na_pero.nula"),
                "poznamka": None}
    if c < k - _EPS:
        return {**zaklad, "stav": STAV_MENE_NEZ_KROK, "davka_u": None,
                "dolu": False, "duvody": [],
                "text": tr("bolus.na_pero.mene_nez_krok", step=krok_txt),
                "poznamka": None}

    duvody = duvody_dolu(cgm=cgm, trend=trend, iob=iob, isf=isf,
                         rychlost=rychlost)
    nasobky = c / k
    if duvody:
        n = math.floor(nasobky + _EPS)
    else:
        n = math.floor(nasobky + 0.5 + _EPS)   # polovina nahoru (5,5 ⇒ 6)
    davka = round(n * k, 2)
    dolu = bool(duvody) and abs(davka - c) > _EPS
    poznamka = None
    if dolu:
        poznamka = tr(
            "bolus.na_pero.dolu",
            reason=", ".join(tr(f"bolus.na_pero.duvod.{d}") for d in duvody),
        )
    return {**zaklad, "stav": STAV_DAVKA, "davka_u": davka, "dolu": dolu,
            "duvody": duvody,
            "text": tr("bolus.na_pero.davka", dose=_cislo_txt(davka, tr.locale)),
            "poznamka": poznamka}


def na_pero_pro_navrh(
    navrh: dict,
    *,
    krok: Any,
    cgm: Any,
    trend: Optional[str],
    rychlost: Any,
    locale: Optional[str],
) -> Optional[dict]:
    """Pole ``na_pero`` pro odpověď ``/suggest`` — z HOTOVÉHO návrhu.

    ⛔ ``navrh`` se nemění (jen čte). Aktivní inzulin a ISF bere z rozpadu
    (``breakdown.iob_total`` = serverový IOB, ``breakdown.isf``), tedy
    totéž, s čím počítal návrh.

    ``None`` (řádek se neukáže) když:
      * návrh radí jíst místo inzulinu (hypo blok G3, „sněz sacharidy"),
      * server si není jistý aktivním inzulinem (GB-001 — číslo se neukazuje),
      * hlavní návrh je „0 U na stropu" aktivního inzulinu (O30 A).
    """
    if not isinstance(navrh, dict):
        return None
    if navrh.get("eat_carbs_instead") or navrh.get("iob_authority_uncertain"):
        return None
    b = navrh.get("breakdown") or {}
    spolecne = dict(krok=krok, cgm=cgm, trend=trend, iob=b.get("iob_total"),
                    isf=b.get("isf"), rychlost=rychlost, locale=locale)

    strop = navrh.get("iob_strop") or {}
    hlavni = None
    if not strop.get("na_strope"):
        hlavni = na_pero(navrh.get("suggested_dose"), **spolecne)

    def _zalozka(klic: str) -> Optional[dict]:
        z = navrh.get(klic)
        return na_pero(z.get("dose"), **spolecne) if isinstance(z, dict) else None

    return {
        "krok_u": platny_krok(krok),
        "krok_z_pozadavku": _konecne(krok) is not None and _konecne(krok) > 0,
        "navrh": hlavni,
        "z_historie": _zalozka("midi_suggestion"),
        "z_gramu": _zalozka("icr_suggestion"),
    }


def pen_dose_u_k_ulozeni(pole: Optional[dict]) -> Optional[float]:
    """Hodnota do ``bolus_suggestions.pen_dose_u`` (runbook B6 bod 5).

    = zobrazené „na pero" k HLAVNÍMU návrhu. ``None`` když se nic neukázalo
    nebo ve stavu „méně než krok" (číslo se vědomě neukazuje).
    """
    if not isinstance(pole, dict):
        return None
    hlavni = pole.get("navrh")
    if not isinstance(hlavni, dict):
        return None
    return hlavni.get("davka_u")


# EOF buffer for OneDrive integrity.
# ..............................................
