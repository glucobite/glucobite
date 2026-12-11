"""Odmítání PO POLOŽKÁCH v dávkových příjmech z mobilu (PA-P1, 27. 9. 2026).

ROZHODNUTÍ
----------
* **O48** ⚖️ (V2a-M2 O-M2-3): ``POST /insulin/doses/`` odmítá vadnou dávku
  **po položkách** (``rejected_items``), ne 422 na celý request.
* **O138 → B** (majitel „dle doporučení"): totéž u glykémií — hodnota mimo
  rozsah, čas z budoucnosti i jinak rozbitá položka (``POST /glucose/readings/``).
* Zásada **DK11** (jako O2 c / V5-Z2 u neznámého zdroje): jedna vadná položka
  nesmí potichu zablokovat ostatní data z telefonu. Dřív 422 na celou dávku ⇒
  fronta v telefonu se zasekla (u hodnoty 50 mmol/l napořád) a na server
  nedorazily ani platné dávky inzulinu ⇒ podhodnocený IOB ⇒ větší návrh.

CO SE ⛔ NEMĚNÍ
---------------
Meze položky (rozsah hodnoty/množství, GB-002 čas z budoucnosti, NaN/Infinity,
povolené typy inzulinu, délky řetězců) platí **přesně jako dřív** — vadná
položka se ⛔ NEULOŽÍ. Mění se jen to, že se odmítne SAMA a ostatní projdou.
Tvar požadavku (chybí pole ``readings``/``doses``, prázdná nebo příliš velká
dávka) je rozbitý klient ⇒ dál **422**.

KONTRAKT PRO MOBIL (aditivní — stará APK 1.16.0 čte jen ``index`` + ``reason``)
------------------------------------------------------------------------------
``rejected_items[]``: ``{"index", "reason", "code", "permanent"}``

* ``code`` — ``out_of_range`` | ``future_timestamp`` | ``invalid_item``
  (+ ``unknown_source`` z V5-Z2 u glykémií),
* ``permanent`` — ``true`` = opakované odeslání nepomůže ⇒ mobil položku
  přestane posílat a UKÁŽE ji (⛔ nezahodí). ``false`` = přechodné (čas
  z budoucnosti do :data:`TRVALE_V_BUDOUCNOSTI_PO` — hodiny telefonu napřed;
  za pár minut „zestárne" a projde) ⇒ mobil ji nechá čekat ve frontě.
* ``accepted + duplicate + len(rejected_items) == odeslané`` platí dál.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional, TypeVar

from pydantic import BaseModel, ValidationError

from utils.logging import get_logger

logger = get_logger(__name__)

#: Kódy odmítnutí v ``RejectedItem.code`` — kontrakt pro mobil.
REJECT_CODE_OUT_OF_RANGE = "out_of_range"
REJECT_CODE_FUTURE_TIMESTAMP = "future_timestamp"
REJECT_CODE_INVALID_ITEM = "invalid_item"

#: Kódy odmítnutí VALIDACÍ položky (počítadlo ``rejected_invalid_count``).
VALIDACNI_KODY: frozenset[str] = frozenset({
    REJECT_CODE_OUT_OF_RANGE, REJECT_CODE_FUTURE_TIMESTAMP, REJECT_CODE_INVALID_ITEM,
})

#: ⚖️ Čas z budoucnosti dál než tohle = rozbité hodiny (rok 2099), čekáním se
#: nespraví ⇒ ``permanent=true`` (mobil ji ukáže). Blíž = hodiny telefonu
#: o pár minut napřed ⇒ ``permanent=false`` (za chvíli projde — přesně jako
#: dřív po „zestárnutí"). ⛔ Na mez GB-002 (2 min dávka / 15 min glykémie)
#: to vliv NEMÁ — rozhoduje jen o tom, jestli to mobil zkusí znovu.
TRVALE_V_BUDOUCNOSTI_PO = timedelta(hours=24)

_ROZSAH_TYPY = frozenset({"greater_than_equal", "less_than_equal", "greater_than", "less_than"})

_REASON_MAX = 300


class CasZBudoucnostiError(ValueError):
    """Razítko z budoucnosti (GB-002 / glykémie 2026-08-28).

    Podtřída ``ValueError`` ⇒ 422 u PATCH i text hlášky beze změny; nese čas,
    aby šlo po položkách rozhodnout, jestli je odmítnutí trvalé.
    """

    def __init__(self, zprava: str, timestamp: datetime) -> None:
        super().__init__(zprava)
        self.timestamp = timestamp

    def je_trvale(self, ted: Optional[datetime] = None) -> bool:
        ted = ted or datetime.now(timezone.utc)
        return self.timestamp - ted > TRVALE_V_BUDOUCNOSTI_PO


class RejectedItem(BaseModel):
    index: int
    reason: str
    # ⭐ V5-Z2 — ADITIVNÍ pole (stará APK čte jen ``index`` + ``reason``):
    #  * ``code`` — strojový důvod (viz kódy výš + ``unknown_source``); None =
    #    obecná chyba uložení (přechodná),
    #  * ``permanent`` — True = opakované odeslání nepomůže; mobil položku
    #    ⛔ nezahodí potichu, jen ji přestane cyklit a ukáže (DK11).
    code: Optional[str] = None
    permanent: bool = False


def odmitnuti_z_validace(index: int, exc: ValidationError) -> RejectedItem:
    """ValidationError jedné položky ⇒ :class:`RejectedItem` s kódem.

    Více chyb v jedné položce: stačí jedna trvalá vada ⇒ ``permanent=true``;
    kód = první chyba, která NENÍ čas z budoucnosti, jinak ``future_timestamp``.
    """
    chyby = exc.errors()
    kody: list[str] = []
    trvale = False
    for e in chyby:
        ctx_err = (e.get("ctx") or {}).get("error")
        if isinstance(ctx_err, CasZBudoucnostiError):
            kody.append(REJECT_CODE_FUTURE_TIMESTAMP)
            trvale = trvale or ctx_err.je_trvale()
        elif e.get("type") in _ROZSAH_TYPY:
            kody.append(REJECT_CODE_OUT_OF_RANGE)
            trvale = True
        else:
            kody.append(REJECT_CODE_INVALID_ITEM)
            trvale = True
    jine = [k for k in kody if k != REJECT_CODE_FUTURE_TIMESTAMP]
    kod = jine[0] if jine else REJECT_CODE_FUTURE_TIMESTAMP
    # ⛔ Důvod bez vstupní hodnoty (pydantic `msg` ji nenese) — jen pole + hláška.
    duvod = "; ".join(
        f"{'.'.join(str(p) for p in e.get('loc', ())) or 'item'}: {e.get('msg', '')}"
        for e in chyby
    )[:_REASON_MAX] or kod
    return RejectedItem(index=index, reason=duvod, code=kod, permanent=trvale)


def _pole(exc: ValidationError) -> str:
    """Jména vadných polí (⛔ bez hodnot) pro log — ``amount,timestamp``."""
    jmena = []
    for e in exc.errors():
        loc = e.get("loc") or ()
        jmeno = str(loc[0]) if loc else "item"
        if jmeno not in jmena:
            jmena.append(jmeno)
    return ",".join(jmena)[:120]


M = TypeVar("M", bound=BaseModel)


def rozdel_polozky(
    polozky: list[Any], model: type[M], *, udalost: str
) -> tuple[list[tuple[int, M]], list[RejectedItem]]:
    """Zvaliduje každou položku zvlášť.

    Vrací ``(platné, odmítnuté)``: platné jako ``(původní index, model)``,
    odmítnuté s ``index`` do ODESLANÉHO pole. Každé odmítnutí = WARNING
    ``udalost`` (DK11) s indexem, kódem a jmény polí — ⛔ bez hodnot (PHI)
    a ⚠️ záměrně bez markeru ``error=`` (jako V5-Z2): stará APK posílá
    odmítnutou položku při každém syncu znovu a zaplavila by telemetrii chyb.
    """
    platne: list[tuple[int, M]] = []
    odmitnute: list[RejectedItem] = []
    for idx, raw in enumerate(polozky):
        try:
            platne.append((idx, model.model_validate(raw)))
        except ValidationError as exc:
            rej = odmitnuti_z_validace(idx, exc)
            logger.warning(
                udalost,
                index=idx,
                error_code=rej.code,
                fields=_pole(exc),
                transient=not rej.permanent,
            )
            odmitnute.append(rej)
    return platne, odmitnute
