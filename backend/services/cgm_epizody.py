"""⭐ B20.1 (M-106, 2. 10. 2026): JEDINÁ funkce epizod hypo / hyper z CGM.

Jediný zdroj pravdy pro „epizodu" v celém serveru (report, frekvence, noc,
vzorce, zotavení, události pod 3,0 v B18.3, kvalita alarmů v B16.5).
⛔ Nikde jinde se epizoda nedefinuje vlastním pravidlem.

Definice podle Battelino 2023, tab. 4 [L4-03] (hodnoty v mmol/l):

=====================  =============================  ==============================
událost                začátek                        konec
=====================  =============================  ==============================
hypo (vč. úrovně 2)    ≥ 15 min souvisle < 3,9        ≥ 15 min souvisle ≥ 3,9
hypo úroveň 2          ≥ 15 min souvisle < 3,0        ≥ 15 min souvisle ≥ 3,0
prodloužené hypo       < 3,9 déle než 120 min         jako hypo
hyper úroveň 1         ≥ 15 min souvisle > 10,0       ≥ 15 min souvisle ≤ 10,0
hyper úroveň 2         ≥ 15 min souvisle > 13,9       ≥ 15 min souvisle ≤ 13,9
prodloužené hyper      > 13,9 aspoň 90 min (souhrnně) v okně 120 min
=====================  =============================  ==============================

⚖️ Rozpor ve zdroji: Battelino 2023 má u prodlouženého hyper v tab. 3
„≥ 120 min" a v tab. 4 „90 min z 120". Používá se tab. 4 (klasifikace událostí).

Pravidla:

* **Trvání z času, ne z počtu čtení** — váhy čtení z
  :func:`services.glucose_stats.vahy_casem` (B21.1: každé čtení zastupuje
  polovinu odstupu k sousedům, na každou stranu nejvýš 7,5 min). Tři čtení
  Dexcomu (0, 5, 10 min) uprostřed řady = 15 min; jedno čtení Libre historie
  po 15 min = 15 min.
* **Souvisle** = bez výpadku dat: odstup dvou po sobě jdoucích čtení
  > :data:`VYPADEK_MIN` (16 min) souvislost přeruší. ⭐ OPR-1 bod 3
  (NOC-REP-01, 2. 10. 2026): 16 min jako kontrakt v2 — historie Libre po
  15 min má přirozený rozptyl odstupů (p99 15,13 min,
  ``docs/M0-LIBRE-GAP-SENSITIVITY-v2.md``); s hranicí 15 min se jedno hypo
  z historie rozpadalo na několik epizod.
* **Konec** až po 15 min souvisle za hranicí — krátký návrat (šumové 3,9)
  epizodu nerozdělí.
* **Výpadek dat** > 16 min uvnitř epizody ⇒ epizoda končí, ``konec_pozorovan
  = False``; nespojuje se přes mezeru, délka = jen pozorovaná část (váha
  posledního čtení před mezerou sahá do mezery nejvýš 7,5 min — pravidlo B21.1).
  Totéž, když data skončí dřív, než je konec potvrzený.
* **Úroveň 2** = uvnitř epizody začíná epizoda úrovně 2 (≥ 15 min souvisle
  pod 3,0, resp. nad 13,9). Jedno čtení pod 3,0 úroveň nemění.
* ``zacatek`` / ``konec`` = čas PRVNÍHO / POSLEDNÍHO čtení za hranicí v epizodě
  (pozorovaná čtení); ``trvani_min`` = součet vah čtení od prvního do
  posledního čtení za hranicí (včetně krátkých návratů uvnitř).

Funkce jsou čisté (bez DB), vstup = objekty s ``.timestamp`` a ``.value``
(mmol/l), v libovolném pořadí.
"""
from __future__ import annotations

from services.glucose_stats import VYPADEK_MIN, vahy_casem

#: Minimální souvislá doba za hranicí pro začátek i konec epizody (min).
MIN_TRVANI_MIN = 15.0
#: Odstup dvou čtení, nad který jde o výpadek dat (min). OPR-1 bod 3:
#: 16 min = kontrakt v2 (p99 odstupů historie Libre 15,13 min); ≠ MIN_TRVANI_MIN.
#: ⭐ R5 (3. 10. 2026): konstanta žije v `services.glucose_stats.VYPADEK_MIN`
#: (váhy i epizody z jednoho místa) — sem se importuje (viz import nahoře).

HYPO_HRANICE = 3.9
HYPO_L2_HRANICE = 3.0
HYPER_HRANICE = 10.0
HYPER_L2_HRANICE = 13.9

#: Prodloužené hypo: pod 3,9 DÉLE než 120 min.
PRODLOUZENE_HYPO_MIN = 120.0
#: Prodloužené hyper: nad 13,9 aspoň 90 min (souhrnně) v okně 120 min (tab. 4).
PRODLOUZENE_HYPER_MIN = 90.0
PRODLOUZENE_HYPER_OKNO_MIN = 120.0


def _serad(readings) -> list:
    return sorted((r for r in readings
                   if getattr(r, "timestamp", None) is not None
                   and getattr(r, "value", None) is not None),
                  key=lambda r: r.timestamp)


def _behy(rows: list, vahy: list, za_hranici) -> list:
    """Jádro: najde epizody nad seřazenými čteními.

    ``za_hranici(v) -> bool`` = čtení je „v epizodě" (např. ``v < 3,9``).
    Vrací seznam dictů s indexy ``i_od`` / ``i_do`` (první / poslední čtení
    za hranicí), ``trvani_min`` a ``konec_pozorovan``.
    """
    out: list = []
    kandidat_od = None   # index prvního čtení rozběhnutého úseku za hranicí
    kandidat_w = 0.0
    v_epizode = False
    ep_od = ep_do = None
    navrat_w = 0.0

    def _uzavri(pozorovan: bool) -> None:
        # krátké návraty mezi ep_od a ep_do patří do epizody (nedělí ji)
        trvani = sum(vahy[ep_od:ep_do + 1])
        out.append({"i_od": ep_od, "i_do": ep_do,
                    "trvani_min": trvani, "konec_pozorovan": pozorovan})

    for k, r in enumerate(rows):
        if k > 0:
            mezera = (r.timestamp - rows[k - 1].timestamp).total_seconds() / 60.0
            if mezera > VYPADEK_MIN:
                if v_epizode:
                    _uzavri(False)
                    v_epizode = False
                kandidat_od, kandidat_w = None, 0.0
        if v_epizode:
            if za_hranici(r.value):
                ep_do = k
                navrat_w = 0.0
            else:
                navrat_w += vahy[k]
                if navrat_w >= MIN_TRVANI_MIN:
                    _uzavri(True)
                    v_epizode = False
                    kandidat_od, kandidat_w = None, 0.0
            continue
        if za_hranici(r.value):
            if kandidat_od is None:
                kandidat_od, kandidat_w = k, 0.0
            kandidat_w += vahy[k]
            if kandidat_w >= MIN_TRVANI_MIN:
                v_epizode = True
                ep_od, ep_do = kandidat_od, k
                navrat_w = 0.0
                kandidat_od, kandidat_w = None, 0.0
        else:
            kandidat_od, kandidat_w = None, 0.0
    if v_epizode:
        # Data skončila dřív, než byl konec potvrzený (15 min za hranicí).
        _uzavri(False)
        out[-1]["data_skoncila_v_epizode"] = navrat_w == 0.0
    return out


def _vystup(rows: list, beh: dict, typ: str, uroven: int,
            prodlouzena: bool) -> dict:
    cast = rows[beh["i_od"]:beh["i_do"] + 1]
    hodnoty = [r.value for r in cast]
    return {
        "typ": typ,
        "zacatek": rows[beh["i_od"]].timestamp,
        "konec": rows[beh["i_do"]].timestamp,
        "trvani_min": round(beh["trvani_min"], 1),
        "nejnizsi": min(hodnoty),
        "nejvyssi": max(hodnoty),
        "uroven": uroven,
        "konec_pozorovan": beh["konec_pozorovan"],
        "prodlouzena": prodlouzena,
        # True = poslední čtení řady bylo ještě za hranicí (délka = dolní mez).
        "data_skoncila_v_epizode": bool(beh.get("data_skoncila_v_epizode", False)),
        "i_od": beh["i_od"],
        "i_do": beh["i_do"],
    }


def _ma_uroven2(beh: dict, behy_l2: list) -> bool:
    return any(beh["i_od"] <= b2["i_od"] <= beh["i_do"] for b2 in behy_l2)


def epizody_hypo(readings, hranice: float = HYPO_HRANICE,
                 hranice_l2: float = HYPO_L2_HRANICE) -> list:
    """Hypo epizody (úroveň 1 i 2) podle tab. 4. Viz docstring modulu.

    Vrací seznam dictů (seřazeno podle začátku): ``typ="hypo"``, ``zacatek``,
    ``konec``, ``trvani_min``, ``nejnizsi``, ``nejvyssi``, ``uroven`` (1/2),
    ``konec_pozorovan``, ``prodlouzena`` (> 120 min), ``data_skoncila_v_epizode``,
    ``i_od`` / ``i_do`` (indexy do :func:`serazena_cteni`).
    """
    rows = _serad(readings)
    if not rows:
        return []
    vahy = vahy_casem([r.timestamp for r in rows])
    behy = _behy(rows, vahy, lambda v: v < hranice)
    behy_l2 = _behy(rows, vahy, lambda v: v < hranice_l2)
    return [_vystup(rows, b, "hypo", 2 if _ma_uroven2(b, behy_l2) else 1,
                    b["trvani_min"] > PRODLOUZENE_HYPO_MIN)
            for b in behy]


def epizody_hypo_uroven2(readings) -> list:
    """Samostatné epizody úrovně 2 (≥ 15 min souvisle pod 3,0, konec ≥ 15 min
    ≥ 3,0) — pro události v B18.3."""
    rows = _serad(readings)
    if not rows:
        return []
    vahy = vahy_casem([r.timestamp for r in rows])
    return [_vystup(rows, b, "hypo", 2, b["trvani_min"] > PRODLOUZENE_HYPO_MIN)
            for b in _behy(rows, vahy, lambda v: v < HYPO_L2_HRANICE)]


def _prodlouzene_hyper(rows: list, vahy: list, beh: dict) -> bool:
    """> 13,9 aspoň 90 min (souhrnně) v nějakém okně 120 min uvnitř epizody."""
    idx = [i for i in range(beh["i_od"], beh["i_do"] + 1)
           if rows[i].value > HYPER_L2_HRANICE]
    for a, i in enumerate(idx):
        soucet = 0.0
        for j in idx[a:]:
            if (rows[j].timestamp - rows[i].timestamp).total_seconds() / 60.0 \
                    >= PRODLOUZENE_HYPER_OKNO_MIN:
                break
            soucet += vahy[j]
        if soucet >= PRODLOUZENE_HYPER_MIN:
            return True
    return False


def epizody_hyper(readings, hranice: float = HYPER_HRANICE,
                  hranice_l2: float = HYPER_L2_HRANICE) -> list:
    """Hyper epizody (úroveň 1 > 10,0, úroveň 2 > 13,9) podle tab. 4.

    Stejný výstup jako :func:`epizody_hypo` (``typ="hyper"``);
    ``prodlouzena`` = > 13,9 aspoň 90 min v okně 120 min.
    ``hranice`` jiná než 10,0 = doplněk „nad tvým cílem" (B20.5) — stejné
    pravidlo 15 min.
    """
    rows = _serad(readings)
    if not rows:
        return []
    vahy = vahy_casem([r.timestamp for r in rows])
    behy = _behy(rows, vahy, lambda v: v > hranice)
    behy_l2 = _behy(rows, vahy, lambda v: v > hranice_l2)
    return [_vystup(rows, b, "hyper", 2 if _ma_uroven2(b, behy_l2) else 1,
                    _prodlouzene_hyper(rows, vahy, b))
            for b in behy]


def serazena_cteni(readings) -> list:
    """Čtení v pořadí, ke kterému se vztahují indexy ``i_od`` / ``i_do``."""
    return _serad(readings)
