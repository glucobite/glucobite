"""REFACTOR 2026-06: Sdílený modul čistých klinických výpočtů CGM statistik.

Jediný zdroj pravdy pro metriky, které se dříve počítaly duplicitně (a místy
nekonzistentně) v routers/export_report.py, routers/report_html.py a
routers/statistics.py. Funkce jsou ČISTÉ (vstup = data, výstup = čísla),
bez DB/HTTP závislostí → snadno testovatelné (viz tests/test_glucose_stats.py).

Přenáší OPRAVENÉ chování z AUDIT-FIX 2026-06 (zejm. LBGI/HBGI dělené celkovým N).

Reference:
  - GMI: Bergenstal RM et al. Diabetes Care 2018
  - TIR/TBR/TAR pásma: Battelino T et al. (ATTD/ADA konsenzus) Diabetes Care 2019
  - GRI: Klonoff DC et al. J Diabetes Sci Technol 2022
  - LBGI/HBGI: riziková funkce (symetrizace BG škály) Kovatchev BP et al.
    Diabetes Care 1997;20(11):1655; validace LBGI Kovatchev et al. 1998
    (AUDIT-FIX 2026-07 kap. 5: citační rok opraven z 1998 na 1997/1998)
  - ADRR: Kovatchev BP et al. Diabetes Care 2006;29(11):2433
  - CONGA: McDonnell CM et al. Diabetes Technol Ther 2005
"""
from __future__ import annotations

import bisect
import math
import statistics as pystats
from datetime import timedelta, timezone

from utils.time_utils import PRAGUE_TZ  # AUDIT-FIX 2026-07 (ADRR po pražských dnech)

# ⭐ JEDINÝ konverzní faktor mmol/L ↔ mg/dL v celém backendu (glukóza).
# 🗣️ Majitel 27. 10. 2026: *„ok sjednot to na jednu konstantu"* + volba
# **18,0** (jako appka Dexcom, AndroidAPS a Nightscout; 72 mg/dL = přesně
# 4,0 mmol/L, takže alarm sedí s displejem). Dřív tu bylo 18.0182, Dexcom
# přes knihovnu 0.0555 a Garmin 18.0 — ⛔ další vlastní osmnáctky nezavádět,
# importovat odsud (hlídá `test_jedna_konstanta_prevodu_glukozy_2026_10_27.py`).
MGDL_PER_MMOL = 18.0


# ═════════════════════════════════════════════════════════════════════════════
# Konverze jednotek
# ═════════════════════════════════════════════════════════════════════════════

def mmol_to_mgdl(mmol: float) -> float:
    return mmol * MGDL_PER_MMOL


def mgdl_to_mmol(mgdl: float) -> float:
    return mgdl / MGDL_PER_MMOL


# ═════════════════════════════════════════════════════════════════════════════
# GMI (Bergenstal 2018): GMI(%) = 3.31 + 0.02392 × mean(mg/dL)
# ═════════════════════════════════════════════════════════════════════════════

def gmi_percent(mean_mmol: float) -> float:
    """GMI v procentech z průměrné glykémie v mmol/L."""
    return 3.31 + 0.02392 * mmol_to_mgdl(mean_mmol)


def gmi_percent_to_mmolmol(gmi_pct: float) -> float:
    """IFCC konverze GMI(%) → mmol/mol: (GMI% − 2.15) × 10.929."""
    return (gmi_pct - 2.15) * 10.929


# ═════════════════════════════════════════════════════════════════════════════
# ⭐ B19.1 (2. 10. 2026, M-113, M-136): GMI až od dostatku dat — JEDNA funkce
# pro report i appku (`/statistics/cgm-stats`).
#   ≥ 14 dní s ≥ 70 % dat ⇒ "ok"; 10–13 ⇒ "orientacni"; < 10 ⇒ "malo_dat"
#   (číslo se neukazuje, „—" s vysvětlením — DK11, ⛔ ne tichá nula).
# GMI koreluje s HbA1c tím líp, čím delší záznam [L4-04, L4-03]; 14 dní
# s ≥ 70 % dat je mezinárodní minimum pro CGM metriky [L4-01].
# mmol/mol se počítá VŽDY ze ZAOKROUHLENÉHO GMI % (stejně v appce i reportu).
# ═════════════════════════════════════════════════════════════════════════════

GMI_DNY_PLNE = 14
GMI_DNY_MIN = 10


def gmi_stav(dny_s_daty) -> str:
    """⭐ B19.1: "ok" / "orientacni" / "malo_dat" podle dní s ≥ 70 % dat.

    ``None`` (počet dní neznámý — data z doby před B21.2) ⇒ "ok" (beze změny
    proti dřívějšku, stejně jako AGP v B21.4).
    """
    if dny_s_daty is None or dny_s_daty >= GMI_DNY_PLNE:
        return "ok"
    if dny_s_daty >= GMI_DNY_MIN:
        return "orientacni"
    return "malo_dat"


def gmi_zaokrouhlene(mean_mmol: float) -> tuple:
    """⭐ B19.1: ``(GMI % na 1 desetinné místo, mmol/mol z TOHO zaokrouhleného %)``.

    Dřív appka počítala mmol/mol z nezaokrouhleného % ⇒ u hranice mohla
    ukázat o 1 mmol/mol jiné číslo než report (6,84 % → 51 vs. 6,8 % → 50).
    """
    pct = round(gmi_percent(mean_mmol), 1)
    return (pct, round(gmi_percent_to_mmolmol(pct), 0))


def dny_s_daty_okna(casy, od, do, min_pokryti_pct: float = 70.0) -> int:
    """⭐ B19.1: kolik 24h úseků posuvného okna ``[od, do)`` pokrývá CGM aspoň
    z ``min_pokryti_pct`` (70 %) času — pro appku (okno „posledních N dní od
    teď"). Úseky se řežou OD KONCE (``do``) po 24 h; neúplný nejstarší úsek
    se počítá vůči své délce. Pokrytí = :func:`pokryti_casem` (±7,5 min).
    Report (kalendářní dny) má vlastní ``export_report._dny_s_daty``.
    """
    if od is None or do is None or do <= od:
        return 0
    ts = sorted(t for t in casy if t is not None)
    n = 0
    konec = do
    while konec > od:
        zacatek = max(od, konec - timedelta(days=1))
        delka_min = (konec - zacatek).total_seconds() / 60.0
        v_useku = ts[bisect.bisect_left(ts, zacatek):bisect.bisect_left(ts, konec)]
        pokryto, _r = pokryti_casem(v_useku, okno=(zacatek, konec))
        if delka_min > 0 and pokryto / delka_min * 100.0 >= min_pokryti_pct:
            n += 1
        konec = zacatek
    return n


# ═════════════════════════════════════════════════════════════════════════════
# TIR / TBR / TAR pásma (ATTD 2019)
#   Fixní klinické prahy: TBR2 <3.0, TBR1 <3.9 (kumulativně vč. TBR2),
#   TAR2 >13.9, TITR 3.9–7.8.  TIR a TAR1 respektují pacientské meze
#   (tir_low/tir_high); TAR1 = > tir_high (kumulativně vč. TAR2).
#
# ⛔⛔ DVĚ RŮZNÉ TROJICE — NIKDY JE NEMÍCHAT V JEDNOM OBRÁZKU (2026-08-27)
# ---------------------------------------------------------------------------
# 1) KLINICKÁ pásma s FIXNÍMI prahy: `tbr2` (<3,0), `tbr1` (<3,9), `tar2`
#    (>13,9), `titr` (3,9–7,8). Prahy jsou konsenzus (ATTD/Battelino 2019),
#    ne osobní preference — hypoglykémie nezačíná tam, kde si ji kdo nastaví.
# 2) ROZDĚLENÍ CELKU podle prahů PACIENTA: `below_target` (< tir_low),
#    `tir` (tir_low..tir_high), `tar1` (> tir_high). Tahle trojice je
#    ROZKLAD — sečte se PŘESNĚ na 100 %, ať má pacient jakékoli rozmezí.
#
# ⛔ `tbr1 + tir + tar1` NENÍ rozklad a NESMÍ se zobrazit jako rozdělení celku
#    (tři čísla vedle sebe, sloupce, stohovaný pruh, „nízko / v cíli / vysoko"):
#      * tir_low < 3,9  → pásma se PŘEKRÝVAJÍ a součet vyjde nad 100 %
#        (reálný nález 2026-08-27: hodinky ukázaly 17 + 88 + 0 = 105 %,
#        pacient měl cíl začínající pod 3,9),
#      * tir_low > 3,9  → mezi 3,9 a tir_low vznikne DÍRA a součet je pod 100 %.
#    Pro rozdělení celku je od 2026-08 určený `below_target`; klinické `tbr1`
#    se vedle něj uvádí jako SAMOSTATNÝ, jinak popsaný údaj („z toho pod 3,9").
# ═════════════════════════════════════════════════════════════════════════════

#: B18.1: mezinárodní prahy „nad cílem" (Battelino 2019) — ⛔ ne cíl pacienta.
TAR_STD_THRESHOLD = 10.0
TAR2_THRESHOLD = 13.9


# ═════════════════════════════════════════════════════════════════════════════
# ⭐ B21.1 (2. 10. 2026, M-105): VÁŽENÍ ČASEM — jedna funkce pro celou appku
# ---------------------------------------------------------------------------
# Cíle TIR / TBR / TAR jsou v ČASE (Battelino 2019 [L4-01]), ne v počtu čtení.
# Dřív měl každý bod váhu 1 ⇒ úsek s minutovým Libre vážil 5× víc než stejně
# dlouhý úsek s Dexcomem a 15× víc než noc jen z 15min historie. Ve zkušebních
# datech (90 dní) se podíl pod 3,9 počtem a časem výrazně lišil.
#
# Pravidlo: čtení zastupuje POLOVINU intervalu k předchozímu a POLOVINU
# k následujícímu čtení, na každou stranu nejvýš 7,5 min (celkem nejvýš
# 15 min). Delší mezera = chybějící data (nepočítá se do jmenovatele).
# ⭐ Je to totéž pravidlo jako pokrytí okna jídla
# (`meal_protocol_service.VYHODNOCENI_POLOMER_BODU_MIN = 7.5`) ⇒ jedno pravidlo
# v celé appce. Dvě čtení se stejným časem ⇒ počítá se jedno (druhé má váhu 0).
# ⛔ Váhy se počítají AŽ PO výběru jednoho senzoru na úsek (segmenty vlastnictví,
# `CGM_SENSOR_ONLY`) — dva senzory se nikdy nesčítají.
# ⭐ Při stálém intervalu (Dexcom po 5 min) mají všechna vnitřní čtení stejnou
# váhu ⇒ procenta, průměr i SD jsou shodné s váhou 1 (test
# `test_vahy_casem_stejny_interval_da_dnesni_cisla_2026_10_02`).
# ═════════════════════════════════════════════════════════════════════════════

#: Kolik minut zastupuje čtení na každou stranu (= meal_protocol_service).
VAHA_POLOMER_MIN = 7.5

#: ⭐ R5 (OPR-2, 3. 10. 2026): odstup dvou čtení, nad který jde o VÝPADEK dat
#: (min). 16 min = kontrakt v2 (p99 odstupů historie Libre 15,13 min) —
#: jedna konstanta pro váhy i epizody (`services.cgm_epizody.VYPADEK_MIN`).
VYPADEK_MIN = 16.0


def _typicky_pulodstup(unik: list) -> float:
    """⭐ R5: ½ typického odstupu = medián odstupů ≤ :data:`VYPADEK_MIN`
    ve vstupu; žádný ⇒ :data:`VAHA_POLOMER_MIN`. Vždy nejvýš 7,5 min."""
    male = sorted(
        g for g in (
            (unik[k + 1][0] - unik[k][0]).total_seconds() / 60.0
            for k in range(len(unik) - 1)
        )
        if 0 < g <= VYPADEK_MIN
    )
    if not male:
        return VAHA_POLOMER_MIN
    return min(VAHA_POLOMER_MIN, pystats.median(male) / 2.0)


def vahy_casem(casy, okno=None) -> list:
    """⭐ B21.1: váha (v minutách) každého čtení — ve STEJNÉM pořadí jako vstup.

    ``casy`` = časy čtení (datetime; ``None`` ⇒ váha 0). Na každou stranu
    polovina odstupu k sousednímu čtení, nejvýš ``VAHA_POLOMER_MIN`` (7,5 min).
    První a poslední čtení mají na volné straně 7,5 min. ``okno = (od, do)``
    (volitelné) ořízne váhy krajních čtení na hranice okna (čtení v 23:58
    nezastupuje čas po půlnoci) ⇒ ``sum(vahy) ≤ délka okna``.
    Čtení se stejným časem: váhu dostane první, ostatní 0.

    ⭐ R5 (OPR-2, NOC-REP-04 + NOC-TEST-02, 3. 10. 2026): strana DO VÝPADKU
    (soused dál než :data:`VYPADEK_MIN`) ⛔ nedostane automaticky 7,5 min —
    dostane ½ odstupu k sousedovi na DRUHÉ straně, pokud ten výpadkem není;
    jinak ½ typického odstupu (:func:`_typicky_pulodstup`). Vždy nejvýš
    7,5 min. Osamocené čtení Dexcomu mezi dvěma výpadky tak zastupuje 5 min,
    ⛔ ne 15. Volná hrana řady a ořez oknem beze změny; pravidelná řada
    (i historie Libre po 15 min) beze změny.
    """
    casy = list(casy)
    vahy = [0.0] * len(casy)
    poradi = sorted((i for i, t in enumerate(casy) if t is not None),
                    key=lambda i: casy[i])
    unik: list = []  # [(čas, index)] bez duplicit
    for i in poradi:
        if unik and casy[i] == unik[-1][0]:
            continue  # duplicitní čas ⇒ váha 0
        unik.append((casy[i], i))
    r = VAHA_POLOMER_MIN
    typicky: float | None = None  # spočítá se až u prvního výpadku
    for k, (t, i) in enumerate(unik):
        gap_l = (t - unik[k - 1][0]).total_seconds() / 60.0 if k > 0 else None
        gap_r = ((unik[k + 1][0] - t).total_seconds() / 60.0
                 if k < len(unik) - 1 else None)
        strany = []
        for gap, druha in ((gap_l, gap_r), (gap_r, gap_l)):
            if gap is None:
                strany.append(r)  # volná hrana řady
            elif gap <= VYPADEK_MIN:
                strany.append(min(r, gap / 2.0))
            elif druha is not None and druha <= VYPADEK_MIN:
                strany.append(min(r, druha / 2.0))  # R5: podle druhé strany
            else:
                if typicky is None:
                    typicky = _typicky_pulodstup(unik)
                strany.append(typicky)  # R5: ½ typického odstupu
        vlevo, vpravo = strany
        if okno is not None:
            od, do = okno
            if od is not None:
                vlevo = max(0.0, min(vlevo, (t - od).total_seconds() / 60.0))
            if do is not None:
                vpravo = max(0.0, min(vpravo, (do - t).total_seconds() / 60.0))
        vahy[i] = vlevo + vpravo
    return vahy


#: ⭐ B21.2 (M-117): „řídká data" = čtení po 10 a více minutách (univerzálně
#: podle naměřeného odstupu, ⛔ ne podle jména zdroje) — např. noc jen
#: z 15min historie Libre.
RIDKA_DATA_OD_MIN = 10.0


def pokryti_casem(casy, okno=None) -> tuple:
    """⭐ B21.2 (2. 10. 2026, M-117): (pokryto_min, z_toho_ridke_min).

    ``pokryto_min`` = součet vah :func:`vahy_casem` (čas, který čtení
    zastupují; = sjednocení ±7,5 min kolem bodů, oříznuté na ``okno``).
    ``z_toho_ridke_min`` = část z toho, kterou zastupují čtení s odstupem
    ≥ ``RIDKA_DATA_OD_MIN`` (10 min) k sousedovi na té straně. Volná hrana
    (první / poslední čtení) se řídí odstupem na druhé straně; osamocené
    čtení je řídké. Duplicitní časy se počítají jednou.
    """
    unik = sorted({t for t in casy if t is not None})
    r = VAHA_POLOMER_MIN
    pokryto = 0.0
    ridke = 0.0
    for k, t in enumerate(unik):
        gap_l = (t - unik[k - 1]).total_seconds() / 60.0 if k > 0 else None
        gap_r = (unik[k + 1] - t).total_seconds() / 60.0 if k < len(unik) - 1 else None
        vlevo = r if gap_l is None else min(r, gap_l / 2.0)
        vpravo = r if gap_r is None else min(r, gap_r / 2.0)
        if okno is not None:
            od, do = okno
            if od is not None:
                vlevo = max(0.0, min(vlevo, (t - od).total_seconds() / 60.0))
            if do is not None:
                vpravo = max(0.0, min(vpravo, (do - t).total_seconds() / 60.0))
        # Řídkost strany: odstup na té straně; volná hrana podle druhé strany.
        ref_l = gap_l if gap_l is not None else gap_r
        ref_r = gap_r if gap_r is not None else gap_l
        ridka_l = ref_l is None or ref_l >= RIDKA_DATA_OD_MIN
        ridka_r = ref_r is None or ref_r >= RIDKA_DATA_OD_MIN
        pokryto += vlevo + vpravo
        ridke += (vlevo if ridka_l else 0.0) + (vpravo if ridka_r else 0.0)
    return (pokryto, ridke)


# ═════════════════════════════════════════════════════════════════════════════
# ⭐ B21.5 (2. 10. 2026, M-111): nejistota procent času podle počtu DNÍ
# ---------------------------------------------------------------------------
# Hodnoty senzoru nejsou nezávislé vzorky ⇒ přesnost odhadu TIR roste s počtem
# DNÍ, ne čtení [LX3-04 Camerlingo 2021, LX3-05]. Tabulka JEN z hodnot, které
# zdroj uvádí (TIR kolem 70 %); mezi řádky se bere HORŠÍ (vyšší) hodnota.
# ═════════════════════════════════════════════════════════════════════════════

#: (od kolika dní s daty, ± procentních bodů) — od nejdelšího období.
NEJISTOTA_TIR_TABULKA = ((90, 2.0), (60, 2.5), (30, 3.5), (14, 5.1), (7, 7.2))
#: Pro čas pod 3,9 (kolem 5 %) zdroj uvádí za 14 dní ± 2 body.
NEJISTOTA_TBR_14_DNI = 2.0


def nejistota_tir_body(dny_s_daty) -> float | None:
    """⭐ B21.5: ± procentních bodů TIR (kolem 70 %) podle počtu dní s daty.

    7–13 ⇒ 7,2; 14–29 ⇒ 5,1; 30–59 ⇒ 3,5; 60–89 ⇒ 2,5; ≥ 90 ⇒ 2,0.
    Pod 7 dní zdroj hodnotu neuvádí ⇒ ``None`` (report napíše, že je odhad
    ještě nejistější než ± 7,2). ⛔ Nikdy z počtu čtení.
    """
    if dny_s_daty is None:
        return None
    for od, body in NEJISTOTA_TIR_TABULKA:
        if dny_s_daty >= od:
            return body
    return None


def _pary_s_vahou(values, vahy):
    """(hodnota, váha) bez ``None`` hodnot; ``vahy=None`` ⇒ každé čtení 1."""
    if vahy is None:
        return [(v, 1.0) for v in values if v is not None]
    vals = list(values)
    vahy = list(vahy)
    if len(vahy) != len(vals):
        raise ValueError("vahy musí mít stejnou délku jako values")
    return [(v, float(w)) for v, w in zip(vals, vahy) if v is not None]


def glucose_band_percentages(
    values, tir_low: float = 3.9, tir_high: float = 10.0, vahy=None,
) -> dict:
    """Procenta času v glykemických pásmech. Vstup: iterable hodnot v mmol/L.

    Vrací dict: tbr2, tbr1, below_target, tir, tar1, tar2, titr,
    tar_std, tar_std_l1 (v %).

    ⭐ ``below_target + tir + tar1 == 100`` (až na plovoucí aritmetiku) —
    tohle je jediná trojice, kterou lze ukázat jako rozdělení celku.
    ⛔ ``tbr1`` (fixní práh 3,9) do rozdělení celku NEPATŘÍ; při ``tir_low``
    pod 3,9 se s ``tir`` překrývá, nad 3,9 mezi nimi zůstane díra.
    Při ``tir_low == 3.9`` jsou ``below_target`` a ``tbr1`` shodné.

    ⭐ B18.1 (2. 10. 2026, M-102): navíc MEZINÁRODNÍ „nad cílem" s fixními
    prahy (Battelino 2019), nezávisle na horní mezi pacienta:
      * ``tar_std``    = > 10,0 kumulativně (vč. > 13,9) — cíl < 25 %,
      * ``tar_std_l1`` = 10,1–13,9 (> 10,0 a ≤ 13,9) — rozpad, bez cíle.
    ``tar_std == tar_std_l1 + tar2``. Při ``tir_high == 10.0`` je ``tar_std``
    shodné s ``tar1`` (proto report u standardního pásma ukáže jen jednu sadu).

    ⭐ B21.1 (2. 10. 2026, M-105): ``vahy`` (z :func:`vahy_casem`, stejná délka
    jako ``values``) ⇒ procenta ČASU místo procent čtení. ``None`` ⇒ každé
    čtení váhu 1 (dřívější chování). Součet vah 0 ⇒ záložně váha 1.
    """
    pary = _pary_s_vahou(values, vahy)
    if pary and sum(w for _v, w in pary) <= 0:
        pary = [(v, 1.0) for v, _w in pary]
    n = sum(w for _v, w in pary)
    if not pary or n <= 0:
        return {"tbr2": 0.0, "tbr1": 0.0, "below_target": 0.0, "tir": 0.0,
                "tar1": 0.0, "tar2": 0.0, "titr": 0.0,
                "tar_std": 0.0, "tar_std_l1": 0.0}

    tbr2 = sum(w for v, w in pary if v < 3.0)
    tbr1 = sum(w for v, w in pary if v < 3.9)            # kumulativní (vč. TBR2)
    below = sum(w for v, w in pary if v < tir_low)        # rozklad dle prahu pacienta
    tir = sum(w for v, w in pary if tir_low <= v <= tir_high)
    tar1 = sum(w for v, w in pary if v > tir_high)        # kumulativní (vč. TAR2)
    tar2 = sum(w for v, w in pary if v > TAR2_THRESHOLD)
    titr = sum(w for v, w in pary if 3.9 <= v <= 7.8)
    # B18.1: mezinárodní prahy (fixní, ⛔ ne horní mez pacienta).
    tar_std = sum(w for v, w in pary if v > TAR_STD_THRESHOLD)
    tar_std_l1 = sum(w for v, w in pary if TAR_STD_THRESHOLD < v <= TAR2_THRESHOLD)

    return {
        "tbr2": tbr2 / n * 100.0,
        "tbr1": tbr1 / n * 100.0,
        "below_target": below / n * 100.0,
        "tir": tir / n * 100.0,
        "tar1": tar1 / n * 100.0,
        "tar2": tar2 / n * 100.0,
        "titr": titr / n * 100.0,
        "tar_std": tar_std / n * 100.0,
        "tar_std_l1": tar_std_l1 / n * 100.0,
    }


# ═════════════════════════════════════════════════════════════════════════════
# mean / SD (výběrová, n−1) / CV
# ═════════════════════════════════════════════════════════════════════════════

def mean_sd_cv(values, vahy=None) -> tuple:
    """Vrací (mean, SD, CV%). SD je VÝBĚROVÁ (n−1, statistics.stdev) — shodně
    s hlavním reportem i /statistics/cgm-stats. Prázdné → (0,0,0);
    jediná hodnota → (v, 0, 0).

    ⭐ B21.1 (2. 10. 2026, M-105): ``vahy`` (z :func:`vahy_casem`) ⇒ průměr
    a SD vážené časem: μ = Σw·x / Σw, SD² = Σw(x−μ)² / (Σw − Σw²/Σw)
    (korekce pro „spolehlivostní" váhy) ⇒ při stejných vahách PŘESNĚ dnešní
    výběrová SD (n − 1). ``None`` ⇒ dřívější výpočet beze změny.
    """
    if vahy is not None:
        pary = [(v, w) for v, w in _pary_s_vahou(values, vahy) if w > 0]
        if not pary:
            # Žádná kladná váha (např. chybí časy) ⇒ záložně bez vah.
            return mean_sd_cv([v for v, _w in _pary_s_vahou(values, vahy)])
        sw = sum(w for _v, w in pary)
        mean = sum(v * w for v, w in pary) / sw
        if len(pary) == 1:
            return (mean, 0.0, 0.0)
        sw2 = sum(w * w for _v, w in pary)
        jmen = sw - sw2 / sw
        if jmen <= 0:
            return (mean, 0.0, 0.0)
        sd = math.sqrt(max(0.0, sum(w * (v - mean) ** 2 for v, w in pary) / jmen))
        cv = (sd / mean * 100.0) if mean else 0.0
        return (mean, sd, cv)
    vals = [v for v in values if v is not None]
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    if n == 1:
        return (vals[0], 0.0, 0.0)
    mean = sum(vals) / n
    sd = pystats.stdev(vals)
    cv = (sd / mean * 100.0) if mean else 0.0
    return (mean, sd, cv)


# ═════════════════════════════════════════════════════════════════════════════
# GRI (Klonoff 2022): 3.0×VLow + 2.4×Low + 1.6×VHigh + 0.8×High, cap 100
# ═════════════════════════════════════════════════════════════════════════════

def glycemia_risk_index(
    tbr1_pct: float, tbr2_pct: float, tar1_pct: float, tar2_pct: float
) -> float:
    """GRI z kumulativních pásem (tbr1 vč. tbr2, tar1 vč. tar2)."""
    vlow = tbr2_pct
    low = tbr1_pct - tbr2_pct
    vhigh = tar2_pct
    high = tar1_pct - tar2_pct
    gri = 3.0 * vlow + 2.4 * low + 1.6 * vhigh + 0.8 * high
    return min(gri, 100.0)


def gri_zone(gri: float) -> str:
    """Zóna GRI: green ≤20, yellow ≤40, orange ≤60, red ≤80, dark_red >80."""
    if gri <= 20.0:
        return "green"
    if gri <= 40.0:
        return "yellow"
    if gri <= 60.0:
        return "orange"
    if gri <= 80.0:
        return "red"
    return "dark_red"


# ═════════════════════════════════════════════════════════════════════════════
# LBGI / HBGI (riziková funkce Kovatchev 1997; validace LBGI 1998)
# — jmenovatel = CELKOVÉ N (AUDIT-FIX 2026-06 2.3)
# ═════════════════════════════════════════════════════════════════════════════

def calculate_lbgi_hbgi(values) -> tuple:
    """Vrací (LBGI, HBGI), zaokrouhlené na 2 desetinná místa.

    Riziková funkce (symetrizace BG škály): Kovatchev BP et al., Diabetes Care
    1997;20(11):1655; validace LBGI: Kovatchev et al. 1998.
    Pro každé čtení: f = 1.509 × (ln(BG_mg)^1.084 − 5.381); r = 10 × f².
    f < 0 → riziko hypo (LBGI), f > 0 → riziko hyper (HBGI).
    KRITICKÉ: oba indexy se dělí CELKOVÝM počtem validních čtení (N),
    NE počtem nízkých/vysokých (to byl bug před 2.3, nadhodnocení ~8–10×).
    Nevalidní čtení (BG_mg ≤ 0) se přeskakují.

    AUDIT-FIX 2026-07 (kap. 3): ADRR z návratu ODSTRANĚNO — `LBGI + HBGI`
    NENÍ ADRR (jiná veličina, nesrovnatelná s prahy 0–19/20–40/≥40).
    Skutečné ADRR (Kovatchev 2006) počítá funkce `adrr()` níže.
    """
    rl_sum = 0.0
    rh_sum = 0.0
    n_valid = 0
    for v in values:
        if v is None:
            continue
        bg_mg = v * MGDL_PER_MMOL
        if bg_mg <= 0:
            continue
        n_valid += 1
        f = 1.509 * (math.log(bg_mg) ** 1.084 - 5.381)
        r = 10.0 * f * f
        if f < 0:
            rl_sum += r
        elif f > 0:
            rh_sum += r
    if n_valid == 0:
        return (0.0, 0.0)
    lbgi = round(rl_sum / n_valid, 2)
    hbgi = round(rh_sum / n_valid, 2)
    return (lbgi, hbgi)


# ═════════════════════════════════════════════════════════════════════════════
# ADRR (Kovatchev 2006, Diabetes Care 29(11):2433) — Average Daily Risk Range
# ═════════════════════════════════════════════════════════════════════════════

def adrr(rows, min_readings_per_day: int = 3, tz=None) -> dict:
    """ADRR dle Kovatchev 2006 (AUDIT-FIX 2026-07 kap. 3 — dřív chybně LBGI+HBGI).

    Algoritmus (shodný s referenční implementací iglu::adrr()):
      1. čtení seskupit po kalendářních dnech PACIENTA (viz `tz` níže),
      2. pro každé čtení riziková hodnota r = 10 × f² se STEJNOU transformací
         f = 1.509 × (ln(BG_mg)^1.084 − 5.381) jako LBGI/HBGI,
      3. levá rizika (f < 0, hypo) vs. pravá (f > 0, hyper),
      4. LR_den = max levých, HR_den = max pravých toho dne (0, když chybí),
      5. ADRR = průměr (LR_den + HR_den) přes dny s ≥ min_readings_per_day
         validními čteními.

    `rows`: iterable objektů/Row s .timestamp (datetime, aware UTC; naivní se
    bere jako UTC) a .value (mmol/L). Kategorie rizika dle publikovaných
    prahů: nízké < 20, střední 20–40, vysoké ≥ 40.

    TZ-PACIENT (2026-09-22): `tz` = zóna PACIENTA (ZoneInfo). ADRR je metrika
    definovaná PŘES DNY — hranice dne tedy přímo určuje, které maximum rizika
    padne do kterého dne, a tím i výsledek. Dřív tu byla natvrdo Europe/Prague,
    takže pacientovi v jiné zóně se den řezal o několik hodin vedle.
    ⛔ Nový zdroj zóny se nezakládá: volající předá `_report_tz()` (report)
    nebo `resolve_user_timezone()` (ostatní) — obojí čte user_profiles.timezone.
    Fail-safe: `tz=None` → Europe/Prague, tedy chování BEZE ZMĚNY pro všechny
    dosavadní volající i pro profil bez vyplněné zóny.

    Vrací {"adrr": float | None, "n_days": int, "category": str | None}.
    Pozn.: Kovatchev 2006 validoval na ≥14 dnech SMBG — při n_days < 14
    zobrazovat s poznámkou (řeší report, ne tato čistá funkce).
    """
    _tz = tz if tz is not None else PRAGUE_TZ
    daily: dict = {}
    for r in rows:
        ts = getattr(r, "timestamp", None)
        v = getattr(r, "value", None)
        if ts is None or v is None:
            continue
        bg_mg = v * MGDL_PER_MMOL
        if bg_mg <= 0:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        day = ts.astimezone(_tz).date()
        f = 1.509 * (math.log(bg_mg) ** 1.084 - 5.381)
        r_val = 10.0 * f * f
        rec = daily.setdefault(day, {"lr": 0.0, "hr": 0.0, "n": 0})
        rec["n"] += 1
        if f < 0:
            rec["lr"] = max(rec["lr"], r_val)
        elif f > 0:
            rec["hr"] = max(rec["hr"], r_val)
    day_sums = [rec["lr"] + rec["hr"] for rec in daily.values()
                if rec["n"] >= min_readings_per_day]
    n_days = len(day_sums)
    if n_days == 0:
        return {"adrr": None, "n_days": 0, "category": None}
    val = round(sum(day_sums) / n_days, 2)
    category = "nizke" if val < 20 else "stredni" if val < 40 else "vysoke"
    return {"adrr": val, "n_days": n_days, "category": category}


# ═════════════════════════════════════════════════════════════════════════════
# CONGA(n) (McDonnell 2005) — výběrová SD párových diferencí G(t)−G(t−n h)
# ═════════════════════════════════════════════════════════════════════════════

def conga(rows, n_hours: int, tolerance_minutes: float = 7.5,
          min_pairs: int = 10) -> dict:
    """CONGA(n). `rows`: objekty s .timestamp (datetime) a .value.

    Pro každé čtení hledá čtení o n_hours dříve (±tolerance_minutes);
    z rozdílů spočítá výběrovou SD. < min_pairs párů → conga_value None.
    Vrací {"conga_value": float|None, "n_pairs": int}.
    """
    pts = sorted(
        ((r.timestamp, r.value) for r in rows
         if r.timestamp is not None and r.value is not None),
        key=lambda x: x[0],
    )
    delta = timedelta(hours=n_hours)
    tol = tolerance_minutes * 60.0
    diffs = []
    for ts, val in pts:
        target = ts - delta
        best_val = None
        best_d = None
        for o_ts, o_val in pts:
            d = abs((o_ts - target).total_seconds())
            if d <= tol and (best_d is None or d < best_d):
                best_d = d
                best_val = o_val
        if best_val is not None:
            diffs.append(val - best_val)
    n_pairs = len(diffs)
    if n_pairs < min_pairs:
        return {"conga_value": None, "n_pairs": n_pairs}
    return {"conga_value": round(pystats.stdev(diffs), 3), "n_pairs": n_pairs}


# ═════════════════════════════════════════════════════════════════════════════
# Percentily (lineární interpolace) + AGP profil
# ═════════════════════════════════════════════════════════════════════════════

def percentile_linear(values, p: float):
    """Lineární interpolace na indexu idx = p/100 × (n−1). Prázdné → None."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    if n == 1:
        return s[0]
    idx = (p / 100.0) * (n - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return s[int(lo)]
    frac = idx - lo
    return s[int(lo)] + (s[int(hi)] - s[int(lo)]) * frac


def percentile_vazeny(values, vahy, p: float):
    """⭐ B21.4 (2. 10. 2026, M-116): percentil VÁŽENÝ ČASEM (váhy z
    :func:`vahy_casem`).

    Lineární interpolace mezi seřazenými hodnotami; i-tá hodnota leží na pozici
    ``(S_i − w_i/2 − w_1/2) / (W − w_1/2 − w_n/2)`` (S_i = kumulativní váha,
    W = celková). ⭐ Při STEJNÝCH vahách je to přesně ``(i − 1)/(n − 1)``,
    tedy totéž jako :func:`percentile_linear` (test). Hodnoty s váhou 0
    (duplicitní časy) se nepočítají. Prázdné / nulové váhy → ``None``.
    """
    pary = sorted((v, float(w)) for v, w in zip(values, vahy)
                  if v is not None and w is not None and w > 0)
    if not pary:
        return None
    if len(pary) == 1:
        return pary[0][0]
    w1 = pary[0][1]
    wn = pary[-1][1]
    celk = sum(w for _v, w in pary)
    jmen = celk - w1 / 2.0 - wn / 2.0
    if jmen <= 0:
        return pary[0][0]
    pozice = []
    kum = 0.0
    for _v, w in pary:
        kum += w
        pozice.append((kum - w / 2.0 - w1 / 2.0) / jmen)
    q = p / 100.0
    if q <= pozice[0]:
        return pary[0][0]
    if q >= pozice[-1]:
        return pary[-1][0]
    for k in range(1, len(pary)):
        if q <= pozice[k]:
            a, b = pozice[k - 1], pozice[k]
            va, vb = pary[k - 1][0], pary[k][0]
            if b <= a:
                return vb
            return va + (vb - va) * (q - a) / (b - a)
    return pary[-1][0]


def agp_percentiles(rows, percentiles=(5, 25, 50, 75, 95),
                    block_minutes: int = 5, min_per_block: int = 2) -> list:
    """AGP profil: percentily glykémie po `block_minutes` slotech přes 24 h.

    `rows`: objekty s .timestamp a .value. Sloty s < min_per_block čteními
    se vynechávají. Vrací list dictů {"hour_minute": float, "p{X}": ...}
    seřazený dle času. hour_minute = (index_slotu × block_minutes) / 60.
    Pozn.: slot se počítá z hodiny/minuty timestampu tak, jak je (volající
    určuje pásmo časem, který předá).
    """
    blocks: dict[int, list] = {}
    for r in rows:
        ts = r.timestamp
        if ts is None or r.value is None:
            continue
        block = (ts.hour * 60 + ts.minute) // block_minutes
        blocks.setdefault(block, []).append(r.value)

    out = []
    for block in sorted(blocks):
        vals = blocks[block]
        if len(vals) < min_per_block:
            continue
        entry = {"hour_minute": (block * block_minutes) / 60.0}
        for p in percentiles:
            entry[f"p{p}"] = percentile_linear(vals, p)
        out.append(entry)
    return out
