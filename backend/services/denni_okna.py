"""⭐ B20.2 (M-107, 3. 10. 2026): JEDNA definice noci a bloků dne pro celý server.

Rozhodnutí majitele (runbook B20, kolo 21, 8.2): „udělej to tak, jak je to
zvykem. Pokud má být noc rozdělená na dvě okna, klidně ať to tak je, ale ať je
to jasně ukázané."

Zvyklost: mezinárodní konsenzus bere **noc = 00:00–05:59** a den = 06:00–23:59
(Battelino 2023 [L4-03]; už konsenzus 2017 dělí den na spánek 00:00–06:00
a bdění [L4-02]). Hodiny 22:00–23:59 se ukazují ZVLÁŠŤ jako **pozdní večer** —
sem padají hypa po večeři a večerní dávce.

* :data:`NOC` = 00:00–05:59 (06:00 už je den),
* :data:`POZDNI_VECER` = 22:00–23:59,
* :data:`BLOKY_DNE` = jediná tabulka bloků dne; blok „noc" = :data:`NOC`,
  ostatní bloky mají časy beze změny (ráno 06–12, odpoledne 12–18, večer
  18–22); hodiny 22–24 jsou blok „pozdní večer" (dřív patřily do „noci 22–06").

⛔ Nic jiného se nesmí jmenovat „noc". Okna 22–06, 23–06 a 22–04 v reportu
jsou zrušená (nahrazená těmito dvěma). Okno 02:00–05:00 „ranní glykémie
nalačno" měří něco jiného (lačnou glykémii před úsvitem) a jmenuje se podle toho.

**Epizoda přes půlnoc** patří do okna, kde ZAČALA, s poznámkou „(přes
půlnoc)" — volba auditu kvůli jednoznačnosti (:func:`okno_epizody`).

Epizody se tu NEDEFINUJÍ — jediná definice je :mod:`services.cgm_epizody`.
Modul je čistý (bez DB), hodiny jsou LOKÁLNÍ hodiny pacienta (volající
převádí ``to_local``).

⚠️ Mobil (alarm B16.4 varianta C „v noci bez podmínky aktivního inzulinu")
má mít zrcadlovou konstantu vedle alarmových konstant — dělá se až s B16
(NOC-PRESKOCENO B20-3, alarmová cesta).
"""
from __future__ import annotations

from datetime import datetime

#: Noc podle mezinárodního konsenzu: [00:00, 06:00) lokálního času.
#: (od_hodiny, do_hodiny) — konec EXKLUZIVNĚ (06:00 už je den).
NOC: tuple[int, int] = (0, 6)
#: Pozdní večer: [22:00, 24:00) lokálního času.
POZDNI_VECER: tuple[int, int] = (22, 24)
#: Den pro kartu „Noc × den": [06:00, 22:00) — zbytek dne bez pozdního večera.
DEN_BEZ_POZDNIHO_VECERA: tuple[int, int] = (6, 22)

#: Klíče oken (stejné v datech reportu i v testech).
OKNO_NOC = "noc"
OKNO_POZDNI_VECER = "pozdni_vecer"

#: ⭐ Jediná tabulka bloků dne: (klíč, popisek, od_hodiny, do_hodiny).
#: Popisek je česky s diakritikou (⭐ 20. 11. 2026, backend 1.56.3: zpráva pro
#: lékaře s diakritikou; dřív ASCII), překlad obstarává ``locales``. Bloky pokrývají celých 24 h bez překryvu.
BLOKY_DNE: tuple[tuple[str, str, int, int], ...] = (
    (OKNO_NOC, "Noc", NOC[0], NOC[1]),
    ("rano", "Ráno", 6, 12),
    ("odpoledne", "Odpoledne", 12, 18),
    ("vecer", "Večer", 18, 22),
    (OKNO_POZDNI_VECER, "Pozdní večer", POZDNI_VECER[0], POZDNI_VECER[1]),
)


def v_okne(hodina: int, okno: tuple[int, int]) -> bool:
    """Patří lokální ``hodina`` (0–23) do okna ``(od, do)``? Konec exkluzivně;
    okno přes půlnoc (od > do) je podporované."""
    od, do = okno
    if od < do:
        return od <= hodina < do
    return hodina >= od or hodina < do


def je_noc(hodina: int) -> bool:
    """00:00–05:59 (mezinárodní definice)."""
    return v_okne(hodina, NOC)


def je_pozdni_vecer(hodina: int) -> bool:
    """22:00–23:59."""
    return v_okne(hodina, POZDNI_VECER)


def okno_hodiny(hodina: int) -> str | None:
    """Klíč nočního okna pro lokální hodinu: ``"noc"``, ``"pozdni_vecer"``
    nebo ``None`` (den 06:00–21:59)."""
    if je_noc(hodina):
        return OKNO_NOC
    if je_pozdni_vecer(hodina):
        return OKNO_POZDNI_VECER
    return None


def blok_dne(hodina: int) -> str:
    """Klíč bloku dne z :data:`BLOKY_DNE` pro lokální hodinu (vždy některý)."""
    for klic, _popisek, od, do in BLOKY_DNE:
        if v_okne(hodina, (od, do)):
            return klic
    raise ValueError(f"hodina mimo 0-23: {hodina}")  # pragma: no cover


def okno_epizody(zacatek_local: datetime, konec_local: datetime | None = None) -> dict:
    """Do kterého nočního okna epizoda patří — podle ZAČÁTKU (volba auditu).

    Vrací ``{"okno": "noc" | "pozdni_vecer" | None, "pres_pulnoc": bool}``.
    ``pres_pulnoc`` = epizoda začala před půlnocí a skončila po ní (jiné
    lokální datum konce). Model B20.2: hypo 23:50–00:30 ⇒ pozdní večer
    „(přes půlnoc)", do noci se NEpočítá.
    """
    pres = bool(konec_local is not None
                and konec_local.date() > zacatek_local.date())
    return {"okno": okno_hodiny(zacatek_local.hour), "pres_pulnoc": pres}
