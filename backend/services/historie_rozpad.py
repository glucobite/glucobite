"""⭐ B3 + B30.1 fáze 1 (medicínský audit 2026-10; implementace 2. 10. 2026).

Čisté funkce (bez DB) pro dva výpočty NANEČISTO:

* **B3 — rozpad dávky k jídlu** (M-003 + M-004): první dávka jídla se rozloží
  na části ``jídlo`` / ``korekce`` / ``IOB`` / ``trend``. Z části „jídlo"
  se počítá **nový základ „Z historie"** (medián, `novy_zaklad_nanecisto`),
  který se jen ukládá a ukazuje vedle dnešního průměru celých prvních dávek.
* **B30.1 fáze 1 — B+** (O3, DK12, M-015): aktivní inzulin z dávek
  jednoznačně k jídlu smí zmenšit jen korekci (`bplus_iob_adj`). Počítá se
  jen vedle dnešní dávky a ukládá do ``bolus_suggestions.davka_bplus``.

⛔⛔ **DO NÁVRHU DÁVKY NEVSTUPUJE NIC Z TOHOTO MODULU.** ``suggested_dose``,
``iob_adj`` i průměr ``midi_avg`` se počítají jako dřív
(`bolus_calculator_service.suggest_dose`). Zapnutí nového základu = B4
(🟡 po 2–4 týdnech dat a souhlasu majitele), zapnutí B+ = fáze 4 B30.1
(⛔ O15, nový výslovný souhlas majitele). Runbook:
``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md`` (B3, B30.1).
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Iterable

#: B3: hodnoty ``meal_protocols.split_source``.
ZDROJ_NAVRH = "navrh"                    # dávka přes kalkulačku (snímek návrhu)
ZDROJ_DOPOCET = "dopocet"                # ruční dávka / sken pera, dopočet z CGM
ZDROJ_DOPOCET_BEZ_CGM = "dopocet_bez_cgm"  # bez glykémie při jídle ⇒ korekce 0
ZDROJ_DOPOCET_BEZ_ISF = "dopocet_bez_isf"  # glykémie je, ISF/cíl ne ⇒ korekce 0

#: B3: „jídlo > 3× medián" ⇒ do nového základu se nepoužije (NOC-OTAZKY B3:
#: medián části „jídlo" STEJNÉHO jídla po přepočtu na katalogovou porci).
VYRAZENI_NASOBEK_MEDIANU = 3.0

#: Trend jako kalkulačka (`suggest_dose`, krok „5. Trend adjustment").
TREND_PRAH_RYCHLOSTI = 0.05
TREND_UPRAVA_U = 0.5


def _cislo(x: Any) -> float | None:
    """float, nebo None (None / nečíslo / NaN / ±inf)."""
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _pole(obj: Any, klic: str) -> Any:
    """Pole ze snímku — ORM objekt, SimpleNamespace i dict."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(klic)
    return getattr(obj, klic, None)


def trend_jako_kalkulacka(trend: str | None, rychlost: float | None) -> float:
    """−0,5 / +0,5 / 0 podle STEJNÉHO pravidla jako kalkulačka:
    ``falling`` a rychlost < −0,05 ⇒ −0,5; ``rising`` a > 0,05 ⇒ +0,5."""
    r = _cislo(rychlost)
    if r is None:
        return 0.0
    if trend == "falling" and r < -TREND_PRAH_RYCHLOSTI:
        return -TREND_UPRAVA_U
    if trend == "rising" and r > TREND_PRAH_RYCHLOSTI:
        return TREND_UPRAVA_U
    return 0.0


def rozpad_davky(
    *,
    davka: float,
    snimek: Any = None,
    cgm_before: float | None = None,
    iob_before: float | None = None,
    cgm_trend: str | None = None,
    cgm_trend_rate: float | None = None,
    isf: float | None = None,
    cil: float | None = None,
) -> dict:
    """⭐ B3: rozpad PRVNÍ dávky jídla na jídlo / korekci / IOB / trend.

    A) ``snimek`` (navázaný ``BolusSuggestion``) ⇒ ``split_source='navrh'``:
       korekce = ``correction_dose``, trend = ``trend_adjustment``,
       IOB = −``iob_adjustment`` (ukládá se kladně = o kolik byla dávka
       snížená); jídlo = skutečná dávka − korekce − trend + IOB. Rozdíl
       návrh × skutečnost (zaokrouhlení pera 5,2 → 5 U) jde celý do „jídla".
    B) bez snímku ⇒ dopočet: korekce = (CGM − cíl) ÷ ISF (jen když je CGM
       i ISF a cíl; jinak 0 a zdroj ``dopocet_bez_cgm`` / ``dopocet_bez_isf``),
       trend jako kalkulačka, IOB = ``iob_before`` (chybí ⇒ 0).

    Vrací slovník se sloupci ``meal_protocols`` (``meal_part_u`` …
    ``split_target``), čísla na 2 desetinná místa. ⛔ Nic nevyřazuje —
    vyřazení ze ZÁKLADU dělá `novy_zaklad_nanecisto`."""
    d = _cislo(davka)
    if d is None:
        raise ValueError("rozpad_davky: dávka chybí")
    # ⭐ OPR-1 bod 12 (NOC-B30-04): dávka po NULOVÉM návrhu (výzva k jídlu,
    # korekce 0 U) = „bez návrhu" ⇒ dopočet B), ne rozpad ze snímku.
    if snimek is not None and snimek_bez_davky(snimek):
        snimek = None
    if snimek is not None:
        korekce = _cislo(_pole(snimek, "correction_dose")) or 0.0
        trend = _cislo(_pole(snimek, "trend_adjustment")) or 0.0
        iob = -(_cislo(_pole(snimek, "iob_adjustment")) or 0.0)
        zdroj = ZDROJ_NAVRH
        split_isf = _cislo(_pole(snimek, "isf_used"))
        split_cil = _cislo(_pole(snimek, "target_used"))
    else:
        cgm = _cislo(cgm_before)
        isf_v = _cislo(isf)
        cil_v = _cislo(cil)
        split_isf, split_cil = isf_v, cil_v
        if cgm is None:
            korekce, zdroj = 0.0, ZDROJ_DOPOCET_BEZ_CGM
        elif isf_v is None or isf_v <= 0 or cil_v is None:
            korekce, zdroj = 0.0, ZDROJ_DOPOCET_BEZ_ISF
        else:
            korekce, zdroj = (cgm - cil_v) / isf_v, ZDROJ_DOPOCET
        trend = trend_jako_kalkulacka(cgm_trend, cgm_trend_rate)
        iob = _cislo(iob_before) or 0.0
    jidlo = d - korekce - trend + iob
    return {
        "meal_part_u": round(jidlo, 2),
        "correction_part_u": round(korekce, 2),
        "iob_part_u": round(iob, 2),
        "trend_part_u": round(trend, 2),
        "split_source": zdroj,
        "split_isf": round(split_isf, 3) if split_isf is not None else None,
        "split_target": round(split_cil, 2) if split_cil is not None else None,
    }


def _porce_protokolu(protokol: Any) -> float | None:
    """Porce, při které dávka vznikla (akce ``type == "meal"``) — stejně jako
    `bolus_calculator_service._protocol_portion_value`."""
    for a in (getattr(protokol, "actions", None) or []):
        if isinstance(a, dict) and a.get("type") == "meal":
            v = _cislo(a.get("portions"))
            return v if v is not None and v > 0 else None
    return None


def novy_zaklad_nanecisto(
    protokoly: Iterable[Any], catalog_portion_value: float | None,
) -> dict | None:
    """⭐ B3 „Nový základ nanečisto": medián části „jídlo" nad STEJNÝMI
    protokoly jako dnešní průměr (volající předává už vybrané ``protocols``
    z `suggest_dose` — úspěch, vlastní dávka, nejnovější protokol, skupina
    IOB, max. 30), přepočtené na katalogovou porci stejně jako
    `_normalize_first_doses` (dávka × katalog ÷ porce; bez porce 1×).

    Vyřazení ze základu (ne z uložení): jídlo ≤ 0 nebo > 3× medián části
    „jídlo" téhož jídla. Protokol bez rozpadu (``meal_part_u`` NULL —
    přestavba ještě neběžela) se počítá do ``bez_rozpadu``.

    Vrací ``{"zaklad_u", "pocet", "vyrazeno", "bez_rozpadu"}`` nebo ``None``,
    když není z čeho počítat. ⛔ Do dávky nevstupuje.
    """
    ref = _cislo(catalog_portion_value)
    ref = ref if ref is not None and ref > 0 else 1.0
    casti: list[float] = []
    bez_rozpadu = 0
    for p in protokoly:
        cast = _cislo(getattr(p, "meal_part_u", None))
        if cast is None:
            bez_rozpadu += 1
            continue
        porce = _porce_protokolu(p)
        casti.append(cast * ref / porce if porce else cast)
    if not casti:
        return None
    median_vse = statistics.median(casti)
    pouzite = [
        c for c in casti
        if c > 0 and c <= VYRAZENI_NASOBEK_MEDIANU * median_vse
    ]
    vyrazeno = len(casti) - len(pouzite)
    if not pouzite:
        return {"zaklad_u": None, "pocet": 0, "vyrazeno": vyrazeno,
                "bez_rozpadu": bez_rozpadu}
    return {
        "zaklad_u": round(statistics.median(pouzite), 2),
        "pocet": len(pouzite),
        "vyrazeno": vyrazeno,
        "bez_rozpadu": bez_rozpadu,
    }


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ B30.1 fáze 1 — B+ nanečisto
# ═══════════════════════════════════════════════════════════════════════════

def snimek_bez_davky(snimek: Any) -> bool:
    """⭐ OPR-1 bod 12 (NOC-B30-04): snímek návrhu s **0 U** (výzva k jídlu,
    korekce 0 U, přesná nula). Dávka podaná po takovém návrhu se bere jako
    „bez návrhu" (fail-safe §4.1): pro B+ podíl jídla 0 (celá do
    ``IOB_korekce``), pro rozpad B3 dopočet. Chybějící ``suggested_dose``
    ⇒ False (rozhoduje volající jako dřív)."""
    navrh = _cislo(_pole(snimek, "suggested_dose"))
    return navrh is not None and navrh <= 0


def podil_jidla_ze_snimku(snimek: Any) -> float:
    """A9 (NOC-OTAZKY): podíl „jídlo ÷ (jídlo + kladná korekce)" dávky k jídlu
    ze snímku jejího návrhu (`BolusSuggestion`), ⛔ ne z ``meal_protocols``.
    jídlo = suggested − korekce − trend − iob_adjustment (iob_adjustment je
    záporné). Neznámé / nesmyslné ⇒ 0 (= celá dávka jako korekce, fail-safe
    §4.1 návrhu majitele). ⭐ OPR-1 bod 12: návrh 0 U ⇒ 0 (dřív až 1,0:
    u výzvy k jídlu vyšlo „jídlo" = −korekce − iob_adjustment > 0)."""
    navrh = _cislo(_pole(snimek, "suggested_dose"))
    if navrh is None or snimek_bez_davky(snimek):
        return 0.0
    korekce = _cislo(_pole(snimek, "correction_dose")) or 0.0
    trend = _cislo(_pole(snimek, "trend_adjustment")) or 0.0
    iob_adj = _cislo(_pole(snimek, "iob_adjustment")) or 0.0
    jidlo = max(0.0, navrh - korekce - trend - iob_adj)
    jmenovatel = jidlo + max(0.0, korekce)
    if jmenovatel <= 0:
        return 0.0
    return min(1.0, jidlo / jmenovatel)


def iob_jidlo_z_davek(davky: Iterable[dict], snimky: dict) -> float:
    """``IOB_jidlo`` = Σ zbytek dávky × podíl jídla — jen dávky s
    ``meal_event_id`` (volající předává jen takové) **a** návrhem
    (``bolus_suggestion_id`` se snímkem v ``snimky``). Ruční dávka bez návrhu,
    druhá pizza dávka (``pizza_label == "ano"``) ⇒ 0 (= korekce, fail-safe)."""
    celkem = 0.0
    for d in davky:
        sid = d.get("bolus_suggestion_id")
        if sid is None or d.get("pizza_label") == "ano":
            continue
        snimek = snimky.get(sid)
        if snimek is None:
            continue
        zbytek = _cislo(d.get("zbytek_u")) or 0.0
        if zbytek <= 0:
            continue
        celkem += zbytek * podil_jidla_ze_snimku(snimek)
    return celkem


def bplus_iob_adj(current_iob: float, iob_jidlo: float, korekce: float) -> float:
    """⭐ B30.1 pravidlo B+ (nahrazuje JEN krok ``iob_adj``, nanečisto):

        iob_adj_bplus = −( IOB_korekce + min(IOB_jidlo, max(0, korekce − IOB_korekce)) )

    Korekční inzulin se odečte celý; inzulin z jídla smí zmenšit jen zbylou
    kladnou korekci, nikdy dávku na nové jídlo. Bez ``IOB_jidlo`` vyjde
    PŘESNĚ dnešní ``−round(current_iob, 1)``. ``korekce`` = korekce PO
    škálování G9 (A10).

    ⭐ OPR-1 bod 11 (NOC-B30-03): vlastnost „B+ nikdy nedá méně než dnes" —
    výsledek nikdy neodečte víc než dnešní ``−round(current_iob, 1)``
    (plovoucí čárka: ``iob_k + iob_j`` mohlo po zaokrouhlení vyjít o 0,1
    nad ``round(current_iob, 1)``)."""
    iob = float(current_iob)
    iob_j = max(0.0, min(float(iob_jidlo), iob))
    iob_k = iob - iob_j
    bplus = -round(iob_k + min(iob_j, max(0.0, float(korekce) - iob_k)), 1)
    return max(bplus, -round(iob, 1))
