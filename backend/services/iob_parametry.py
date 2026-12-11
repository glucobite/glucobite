"""⭐ B7 (medicínský audit 2026-10, K6 + K14 kolo 8): parametry aktivního
inzulinu (DIA / vrchol) — JEDEN zdroj pravdy pro server (pravidlo 0.8).

Rozhodnutí majitele:
* „Musí jít reálně nastavit pro každého uživatele jinak."
* „Mně nech, co je nastavené teď. Novým dej to, co používají jiné appky.
  Půjdeme konzervativní cestou." ⇒ migrace 0101 zapíše VŠEM stávajícím
  uživatelům jejich DNEŠNÍ hodnoty (:data:`PARAMETRY_PRED_B7`), noví dostanou
  šablonu v1 = Loop presety (:data:`SABLONA_V1`).

NOC-OTAZKY (1. 10. 2026, „vše podle doporučení"):
* **A5** — vrchol ≤ DIA/2 − 5 min (jinak vzorec oref0 dělí nulou: τ má ve
  jmenovateli ``1 − 2·peak/DIA``).
* **A6** — parametry se berou **podle času**: hodnota IOB v okamžiku *t* se
  počítá s parametry platnými v *t* (z historie ``user_iob_settings``). Plný
  přepočet ``iob_timeline``, kotva 72 h ani přestavba protokolů tak minulost
  novými hodnotami nepřepíšou. Nejstarší řádek subtypu platí i zpětně (u
  migrovaných uživatelů = dnešní hodnoty ⇒ historie beze změny).
* **A7** — uživatel bez řádku nastavení ⇒ nejnovější šablona (v1 = Loop)
  + varování do logu.

Konvence volání: čisté funkce ``iob_service`` (``calculate_iob_at_time``,
``insulin_acted_in_window``) berou ``iob_params=None`` = :data:`PARAMETRY_PRED_B7`
(chování před B7, bit po bitu). Kdo zná uživatele, načte
:func:`efektivni_iob_parametry` JEDNOU na request a předá je dál.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.iob_service import INSULIN_SUBTYPE_PARAMS
from utils.logging import get_logger

logger = get_logger(__name__)

Tabulka = Dict[str, Dict[str, int]]

# ── subtypy a meze (B7.4: „tvrdě, validuje server i mobil") ──────────────────
SUBTYPY: Tuple[str, ...] = ("fiasp", "novorapid", "humalog", "apidra", "lyumjev", "other")
RYCHLE_SUBTYPY = frozenset({"fiasp", "lyumjev"})

DIA_MIN = 240             # 4 h — níž ⛔ (migrované hodnoty začínají na 240)
DIA_MAX = 540             # 9 h = MAX_DIA v AndroidAPS
DIA_KROK = 15
DIA_VAROVANI_POD = 300    # pod 5 h ⇒ uloží se, ale se žlutým varováním
PEAK_KROK = 5
PEAK_RYCHLE = (35, 100)   # Fiasp, Lyumjev (rozsah vlastního peaku v oref0, L6-28)
PEAK_OSTATNI = (50, 120)  # ostatní rychlé analogy
PEAK_REZERVA_OD_POLOVINY_DIA = 5  # A5: peak ≤ DIA/2 − 5

# ── hodnoty ───────────────────────────────────────────────────────────────────
#: Dnešní (do B7 jediné) hodnoty = co dostali všichni stávající uživatelé
#: migrací 0101 (``source='migrace'``). Kopie, ať se tabulka v iob_service
#: nedá omylem změnit přes tento modul.
PARAMETRY_PRED_B7: Tabulka = {k: dict(v) for k, v in INSULIN_SUBTYPE_PARAMS.items()}

#: Šablona v1 pro nové uživatele (runbook B7.3) — Loop presety.
SABLONA_V1: Tabulka = {
    "fiasp": {"dia": 360, "peak": 55},
    "lyumjev": {"dia": 360, "peak": 55},
    "humalog": {"dia": 360, "peak": 75},
    "apidra": {"dia": 360, "peak": 75},
    "novorapid": {"dia": 360, "peak": 75},
    "other": {"dia": 360, "peak": 75},
}
SABLONA_V1_VERZE = 1
SABLONA_V1_ZDROJ = (
    "Loop (LoopKit ExponentialInsulinModelPreset), konzervativní volba "
    "majitele 29. 9. 2026"
)
# ⭐ Štítek IOB (29. 10. 2026, majitel „ten stitek IOB udelej klidne“): ⛔ jméno
# osoby v kódu (GlucoBite Open) ⇒ neutrální štítek. Jen TEXT — hodnoty šablony
# beze změny; konstanta se nikde neporovnává ani nezapisuje. `approved_by` v DB
# zapisuje migrace 0101 VLASTNÍ kopií textu — od K7-27 (Den D, 5. 11. 2026, majitel
# „Neutralizovat“) „autor projektu, kolo 8, 29. 9. 2026“; už aplikovaná migrace se
# znovu nespouští ⇒ produkční DB (`approved_by`) zůstává, jak je, nové instance
# dostanou text migrace. DD-20 (6. 11. 2026, majitel „DD-20 a DD-17 -> neni
# hotovo? udelej to prosim!“): tento komentář sjednocen s migrací 0101.
SABLONA_V1_SCHVALIL = "provozovatel instance, kolo 8, 29. 9. 2026"

#: Předvolba „Jako AndroidAPS / OpenAPS (5 h)" (AAPS pluginy, L6-29).
PREDVOLBA_AAPS: Tabulka = {
    "fiasp": {"dia": 300, "peak": 55},
    "lyumjev": {"dia": 300, "peak": 45},
    "humalog": {"dia": 300, "peak": 75},
    "apidra": {"dia": 300, "peak": 75},
    "novorapid": {"dia": 300, "peak": 75},
    "other": {"dia": 300, "peak": 75},
}

MIGRACE_POZNAMKA = "zachování dosavadního výpočtu (rozhodnutí majitele 29. 9. 2026)"

#: Nejdelší DIA, kterou může mít kdokoli (globální okna bez znalosti uživatele).
MAX_DIA_GLOBALNE = max(
    [DIA_MAX] + [p["dia"] for p in PARAMETRY_PRED_B7.values()]
)


# ═════════════════════════════════════════════════════════════════════════════
# Validace (server i mobil — kódy chyb jsou kontrakt, sdílený fixture)
# ═════════════════════════════════════════════════════════════════════════════

def meze_peak(subtyp: str) -> Tuple[int, int]:
    return PEAK_RYCHLE if subtyp in RYCHLE_SUBTYPY else PEAK_OSTATNI


def validuj(subtyp: str, dia_min: int, peak_min: int) -> Tuple[List[str], List[str]]:
    """Vrátí ``(chyby, varovani)`` jako seznamy kódů.

    Chyby: ``neznamy_subtyp``, ``dia_mimo_meze``, ``dia_krok``,
    ``peak_mimo_meze``, ``peak_krok``, ``peak_nad_polovinou_dia`` (A5).
    Varování: ``dia_pod_5h``.
    """
    chyby: List[str] = []
    varovani: List[str] = []
    if subtyp not in SUBTYPY:
        return ["neznamy_subtyp"], []
    if not (DIA_MIN <= dia_min <= DIA_MAX):
        chyby.append("dia_mimo_meze")
    if dia_min % DIA_KROK != 0:
        chyby.append("dia_krok")
    lo, hi = meze_peak(subtyp)
    if not (lo <= peak_min <= hi):
        chyby.append("peak_mimo_meze")
    if peak_min % PEAK_KROK != 0:
        chyby.append("peak_krok")
    # A5: τ = peak·(1 − peak/DIA)/(1 − 2·peak/DIA) ⇒ peak = DIA/2 dělí nulou.
    if peak_min * 2 > dia_min - 2 * PEAK_REZERVA_OD_POLOVINY_DIA:
        chyby.append("peak_nad_polovinou_dia")
    if not chyby and dia_min < DIA_VAROVANI_POD:
        varovani.append("dia_pod_5h")
    return chyby, varovani


_NAZVY = {
    "fiasp": "Fiasp", "novorapid": "NovoRapid", "humalog": "Humalog",
    "apidra": "Apidra", "lyumjev": "Lyumjev", "other": "Rychlý inzulin",
}
_NAZVY_EN = dict(_NAZVY, other="Rapid insulin")


def nazev_subtypu(subtyp: str, locale: Optional[str] = None) -> str:
    tab = _NAZVY if _je_cs(locale) else _NAZVY_EN
    return tab.get(subtyp, subtyp)


def _je_cs(locale: Optional[str]) -> bool:
    return not locale or locale.lower().startswith(("cs", "sk"))


def text_kodu(kod: str, subtyp: str, dia_min: int, peak_min: int,
              locale: Optional[str] = None) -> str:
    """Lidská hláška ke kódu chyby / varování (cs, en; sk dostane češtinu
    jako zbytek serverových textů)."""
    n = nazev_subtypu(subtyp, locale)
    lo, hi = meze_peak(subtyp) if subtyp in SUBTYPY else PEAK_OSTATNI
    if _je_cs(locale):
        texty = {
            "neznamy_subtyp": f"Neznámý typ inzulinu „{subtyp}“.",
            "duplicitni_subtyp": f"{n}: typ inzulinu je v jednom uložení dvakrát.",
            "dia_mimo_meze": (
                f"{n}: doba působení musí být {DIA_MIN}–{DIA_MAX} min "
                f"(4–9 h), zadáno {dia_min} min."
            ),
            "dia_krok": f"{n}: doba působení se nastavuje po {DIA_KROK} min.",
            "peak_mimo_meze": (
                f"{n}: vrchol účinku musí být {lo}–{hi} min, zadáno {peak_min} min."
            ),
            "peak_krok": f"{n}: vrchol účinku se nastavuje po {PEAK_KROK} min.",
            "peak_nad_polovinou_dia": (
                f"{n}: vrchol účinku musí být nejvýš polovina doby působení "
                f"minus {PEAK_REZERVA_OD_POLOVINY_DIA} min "
                f"(při {dia_min} min nejvýš {dia_min // 2 - PEAK_REZERVA_OD_POLOVINY_DIA} min)."
            ),
            "dia_pod_5h": (
                "⚠️ Kratší než 5 h. Běžné systémy (Loop, AndroidAPS) používají "
                "nejméně 5 h. Appka pak počítá méně aktivního inzulinu a po "
                "korekcích je vyšší riziko hypa."
            ),
        }
    else:
        texty = {
            "neznamy_subtyp": f"Unknown insulin type \"{subtyp}\".",
            "duplicitni_subtyp": f"{n}: the insulin type appears twice in one save.",
            "dia_mimo_meze": (
                f"{n}: duration of action must be {DIA_MIN}–{DIA_MAX} min "
                f"(4–9 h), got {dia_min} min."
            ),
            "dia_krok": f"{n}: duration of action is set in {DIA_KROK}-minute steps.",
            "peak_mimo_meze": (
                f"{n}: peak action must be {lo}–{hi} min, got {peak_min} min."
            ),
            "peak_krok": f"{n}: peak action is set in {PEAK_KROK}-minute steps.",
            "peak_nad_polovinou_dia": (
                f"{n}: peak action must be at most half of the duration minus "
                f"{PEAK_REZERVA_OD_POLOVINY_DIA} min (with {dia_min} min at most "
                f"{dia_min // 2 - PEAK_REZERVA_OD_POLOVINY_DIA} min)."
            ),
            "dia_pod_5h": (
                "⚠️ Shorter than 5 h. Common systems (Loop, AndroidAPS) use at "
                "least 5 h. The app then counts less active insulin and the risk "
                "of a hypo after corrections is higher."
            ),
        }
    return texty.get(kod, kod)


# ═════════════════════════════════════════════════════════════════════════════
# Efektivní parametry uživatele (s historií, A6)
# ═════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Radek:
    """Jeden řádek ``user_iob_settings`` (odpojený od ORM)."""

    id: Optional[int]
    insulin_subtype: str
    dia_min: int
    peak_min: int
    zdroj: str
    platne_od: Optional[datetime]
    odvolano: Optional[datetime]
    poznamka: Optional[str] = None


def _utc(t: Optional[datetime]) -> Optional[datetime]:
    if t is None:
        return None
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t


class EfektivniIobParametry:
    """Parametry IOB jednoho uživatele včetně historie změn.

    * :meth:`k_casu` — tabulka ``{subtyp: {"dia", "peak"}}`` platná v okamžiku
      *t* (A6); ``None`` = aktuálně platná.
    * :meth:`max_dia` — nejdelší DIA, kterou kdy uživatel měl (okno dávek).
    """

    def __init__(
        self,
        radky: Iterable[Radek] = (),
        *,
        nahradni: Optional[Tabulka] = None,
        bez_nastaveni: bool = False,
        verze: str = "",
        verze_sablony: int = SABLONA_V1_VERZE,
    ) -> None:
        self._nahradni: Tabulka = {
            k: dict(v) for k, v in (nahradni or SABLONA_V1).items()
        }
        self.bez_nastaveni = bez_nastaveni
        self.verze = verze
        self.verze_sablony = verze_sablony
        po: Dict[str, List[Radek]] = {}
        for r in radky:
            po.setdefault(r.insulin_subtype, []).append(
                Radek(
                    id=r.id, insulin_subtype=r.insulin_subtype,
                    dia_min=int(r.dia_min), peak_min=int(r.peak_min),
                    zdroj=r.zdroj, platne_od=_utc(r.platne_od),
                    odvolano=_utc(r.odvolano), poznamka=r.poznamka,
                )
            )
        for seznam in po.values():
            seznam.sort(key=lambda x: (
                x.platne_od or datetime.min.replace(tzinfo=timezone.utc),
                x.id or 0,
            ))
        self._radky = po
        # Rychlá cesta: žádná historie (≤ 1 řádek na subtyp, nic odvolaného)
        # ⇒ tabulka je v čase konstantní.
        self._konstantni: Optional[Tabulka] = None
        if all(len(s) <= 1 and s[0].odvolano is None for s in po.values() if s):
            self._konstantni = self._sestav(None)

    # -- konstrukce ------------------------------------------------------------
    @classmethod
    def z_tabulky(cls, tabulka: Tabulka, *, verze: str = "tabulka") -> "EfektivniIobParametry":
        """Konstantní parametry (testy, předvolby, živý příklad)."""
        radky = [
            Radek(id=None, insulin_subtype=k, dia_min=v["dia"], peak_min=v["peak"],
                  zdroj="tabulka", platne_od=None, odvolano=None)
            for k, v in tabulka.items()
        ]
        return cls(radky, nahradni=tabulka, verze=verze)

    # -- výběr -----------------------------------------------------------------
    def _pro_subtyp(self, subtyp: str, t: Optional[datetime]) -> Tuple[Dict[str, int], Optional[Radek]]:
        seznam = self._radky.get(subtyp) or []
        if not seznam:
            return dict(self._nahradni.get(subtyp, self._nahradni["novorapid"])), None
        if t is None:
            aktivni = [r for r in seznam if r.odvolano is None]
            if aktivni:
                r = aktivni[-1]
                return {"dia": r.dia_min, "peak": r.peak_min}, r
            return dict(self._nahradni.get(subtyp, self._nahradni["novorapid"])), None
        t = _utc(t)
        platne = [
            r for r in seznam
            if (r.platne_od is None or r.platne_od <= t)
            and (r.odvolano is None or r.odvolano > t)
        ]
        if platne:
            r = platne[-1]
            return {"dia": r.dia_min, "peak": r.peak_min}, r
        drivejsi = [r for r in seznam if r.platne_od is None or r.platne_od <= t]
        if not drivejsi:
            # A6: nejstarší řádek platí i zpětně (migrace = dnešní hodnoty).
            r = seznam[0]
            return {"dia": r.dia_min, "peak": r.peak_min}, r
        # Vše do t odvolané bez náhrady ⇒ šablona (jako uživatel bez řádku).
        return dict(self._nahradni.get(subtyp, self._nahradni["novorapid"])), None

    def _sestav(self, t: Optional[datetime]) -> Tabulka:
        return {s: self._pro_subtyp(s, t)[0] for s in SUBTYPY}

    def k_casu(self, t: Optional[datetime]) -> Tabulka:
        if self._konstantni is not None:
            return self._konstantni
        return self._sestav(t)

    def aktualni(self) -> Tabulka:
        return self.k_casu(None)

    def aktualni_radek(self, subtyp: str) -> Optional[Radek]:
        return self._pro_subtyp(subtyp, None)[1]

    def max_dia(self) -> int:
        hodnoty = [r.dia_min for s in self._radky.values() for r in s]
        hodnoty += [p["dia"] for p in self.aktualni().values()]
        return max(hodnoty) if hodnoty else max(p["dia"] for p in self._nahradni.values())

    def historie(self) -> List[Radek]:
        vse = [r for s in self._radky.values() for r in s]
        vse.sort(key=lambda x: (
            x.platne_od or datetime.min.replace(tzinfo=timezone.utc), x.id or 0,
        ), reverse=True)
        return vse


def parametry_pred_b7() -> EfektivniIobParametry:
    """Parametry migrovaného uživatele (= výpočet před B7)."""
    return EfektivniIobParametry.z_tabulky(PARAMETRY_PRED_B7, verze="pred-b7")


def predvolba_hodnot(subtyp: str, dia_min: int, peak_min: int, zdroj: str) -> str:
    """Jak hodnoty popsat v appce: ``prevzato`` (migrace), ``loop``, ``aaps``,
    ``vlastni``."""
    if zdroj == "migrace":
        return "prevzato"
    if SABLONA_V1.get(subtyp) == {"dia": dia_min, "peak": peak_min}:
        return "loop"
    if PREDVOLBA_AAPS.get(subtyp) == {"dia": dia_min, "peak": peak_min}:
        return "aaps"
    return "vlastni"


# ═════════════════════════════════════════════════════════════════════════════
# DB
# ═════════════════════════════════════════════════════════════════════════════

async def nejnovejsi_sablona(db: AsyncSession) -> Tuple[int, Tabulka]:
    """Nejnovější verze šablony z ``iob_parameter_sets``; prázdná tabulka
    (např. testovací DB bez migrace) ⇒ konstanta v1."""
    from models.iob_parametry import IobParameterSet

    max_verze = (await db.execute(
        select(func.max(IobParameterSet.version))
    )).scalar()
    if max_verze is None:
        return SABLONA_V1_VERZE, {k: dict(v) for k, v in SABLONA_V1.items()}
    radky = (await db.execute(
        select(IobParameterSet).where(IobParameterSet.version == max_verze)
    )).scalars().all()
    tab: Tabulka = {k: dict(v) for k, v in SABLONA_V1.items()}
    for r in radky:
        tab[r.insulin_subtype] = {"dia": int(r.dia_min), "peak": int(r.peak_min)}
    return int(max_verze), tab


async def efektivni_iob_parametry(db: AsyncSession, user_id: int) -> EfektivniIobParametry:
    """Načte parametry uživatele (JEDEN dotaz; šablona jen když něco chybí)."""
    from models.iob_parametry import UserIobSetting

    orm = (await db.execute(
        select(UserIobSetting)
        .where(UserIobSetting.user_id == user_id)
        .order_by(UserIobSetting.created_at.asc(), UserIobSetting.id.asc())
    )).scalars().all()
    radky = [
        Radek(
            id=r.id, insulin_subtype=r.insulin_subtype, dia_min=r.dia_min,
            peak_min=r.peak_min, zdroj=r.source, platne_od=r.created_at,
            odvolano=r.revoked_at, poznamka=r.note,
        )
        for r in orm
    ]
    chybi = [s for s in SUBTYPY if not any(r.insulin_subtype == s for r in radky)]
    nahradni: Tabulka = SABLONA_V1
    verze_sablony = SABLONA_V1_VERZE
    if chybi:
        verze_sablony, nahradni = await nejnovejsi_sablona(db)
    if not radky:
        # A7: uživatel bez řádku ⇒ šablona + varování do logu (nic potichu).
        logger.warning(
            "iob.parametry.bez_nastaveni",
            user_id=user_id, sablona_verze=verze_sablony,
        )
        return EfektivniIobParametry(
            (), nahradni=nahradni, bez_nastaveni=True,
            verze=f"sablona-v{verze_sablony}", verze_sablony=verze_sablony,
        )
    if chybi:
        logger.warning(
            "iob.parametry.chybi_subtyp", user_id=user_id, subtypy=chybi,
            sablona_verze=verze_sablony,
        )
    # Verze pro mobilní cache: mění se s každým novým i odvolaným řádkem.
    posledni_id = max((r.id or 0) for r in radky)
    odvolanych = sum(1 for r in radky if r.odvolano is not None)
    verze = f"{posledni_id}-{len(radky)}-{odvolanych}"
    return EfektivniIobParametry(
        radky, nahradni=nahradni, verze=verze, verze_sablony=verze_sablony,
    )


async def max_dia_uzivatele(db: AsyncSession, user_id: int) -> int:
    """Okno dávek pro IOB (= nejdelší DIA uživatele, A8)."""
    return (await efektivni_iob_parametry(db, user_id)).max_dia()


async def zkopiruj_sablonu(db: AsyncSession, user_id: int) -> int:
    """Registrace (B7.2 bod 3): kopie nejnovější šablony do ``user_iob_settings``
    (``source='vychozi_v{N}'``). Jen ``db.add`` — commit dělá volající v téže
    transakci jako vznik účtu. Vrací verzi šablony."""
    from models.iob_parametry import UserIobSetting

    verze, tab = await nejnovejsi_sablona(db)
    ted = datetime.now(timezone.utc)
    for subtyp in SUBTYPY:
        p = tab.get(subtyp, SABLONA_V1[subtyp])
        db.add(UserIobSetting(
            user_id=user_id, insulin_subtype=subtyp,
            dia_min=int(p["dia"]), peak_min=int(p["peak"]),
            source=f"vychozi_v{verze}", changed_by_user_id=None,
            note=None, created_at=ted, revoked_at=None,
        ))
    return verze


class NeplatneParametry(ValueError):
    """Hodnoty mimo meze — nese seznam ``(kod, subtyp, dia, peak)``."""

    def __init__(self, chyby: List[Tuple[str, str, int, int]]):
        super().__init__(", ".join(c[0] for c in chyby))
        self.chyby = chyby


async def uloz_nastaveni(
    db: AsyncSession,
    user_id: int,
    polozky: Sequence[Tuple[str, Optional[int], Optional[int]]],
    *,
    predvolba: str,
    zmenil_user_id: Optional[int],
    zdroj: str = "uzivatel",
    poznamka: Optional[str] = None,
    ted: Optional[datetime] = None,
) -> Tuple[List[Tuple[str, str, int, int]], List[dict]]:
    """Zapíše změnu nastavení (B7.4 „Uložení").

    ``predvolba == "vychozi"`` ⇒ hodnoty z nejnovější šablony (zdroj
    ``vychozi_v{N}``). Starý aktivní řádek dostane ``revoked_at = ted``, nový
    ``created_at = ted`` ⇒ výpočet k okamžiku (A6) před ``ted`` beze změny.
    Beze změny hodnot se nic nezapisuje. Commit dělá volající.

    Vrací ``(varovani, zmeny)``; neplatné hodnoty ⇒ :class:`NeplatneParametry`
    (nic se nezapíše).
    """
    from models.iob_parametry import UserIobSetting
    from repositories.audit_repo import AuditRepository

    ted = ted or datetime.now(timezone.utc)
    if predvolba == "vychozi":
        verze, tab = await nejnovejsi_sablona(db)
        zdroj = f"vychozi_v{verze}"
        cil = [
            (s, tab.get(s, SABLONA_V1.get(s, SABLONA_V1["novorapid"]))["dia"],
             tab.get(s, SABLONA_V1.get(s, SABLONA_V1["novorapid"]))["peak"])
            for s, _d, _p in polozky
        ]
    else:
        cil = [(s, d, p) for s, d, p in polozky]

    chyby: List[Tuple[str, str, int, int]] = []
    varovani: List[Tuple[str, str, int, int]] = []
    for s, d, p in cil:
        if s not in SUBTYPY:
            chyby.append(("neznamy_subtyp", s, int(d or 0), int(p or 0)))
            continue
        if d is None or p is None:
            chyby.append(("dia_mimo_meze" if d is None else "peak_mimo_meze", s, d or 0, p or 0))
            continue
        ch, va = validuj(s, int(d), int(p))
        chyby += [(k, s, int(d), int(p)) for k in ch]
        varovani += [(k, s, int(d), int(p)) for k in va]
    if chyby:
        raise NeplatneParametry(chyby)
    # ⭐ NOC-B7-05 (noc 3. 10. 2026): týž subtyp dvakrát v jednom uložení ⇒
    # dřív dva aktivní řádky; teď chyba a nic se nezapíše. Kontroluje se až
    # po mezích (nejdřív se hlásí neplatné hodnoty).
    _videne: set = set()
    for s, d, p in cil:
        if s in _videne:
            chyby.append(("duplicitni_subtyp", s, int(d or 0), int(p or 0)))
        _videne.add(s)
    if chyby:
        raise NeplatneParametry(chyby)

    stavajici = (await db.execute(
        select(UserIobSetting).where(
            UserIobSetting.user_id == user_id,
            UserIobSetting.revoked_at.is_(None),
        )
    )).scalars().all()
    aktivni: Dict[str, List] = {}
    for r in stavajici:
        aktivni.setdefault(r.insulin_subtype, []).append(r)

    zmeny: List[dict] = []
    for s, d, p in cil:
        stare = aktivni.get(s, [])
        posledni = max(stare, key=lambda r: (r.created_at, r.id)) if stare else None
        if posledni is not None and posledni.dia_min == d and posledni.peak_min == p:
            continue  # beze změny
        for r in stare:
            r.revoked_at = ted
        db.add(UserIobSetting(
            user_id=user_id, insulin_subtype=s, dia_min=int(d), peak_min=int(p),
            source=zdroj, changed_by_user_id=zmenil_user_id, note=poznamka,
            created_at=ted, revoked_at=None,
        ))
        zmeny.append({
            "insulin_subtype": s,
            "z": ({"dia_min": posledni.dia_min, "peak_min": posledni.peak_min,
                   "zdroj": posledni.source} if posledni is not None else None),
            "na": {"dia_min": int(d), "peak_min": int(p), "zdroj": zdroj},
        })
    if zmeny:
        # B7.1: každá změna ⇒ audit log (kdo, kdy, z → na).
        await AuditRepository(db).create(
            action="iob.nastaveni.zmena",
            user_id=zmenil_user_id if zmenil_user_id is not None else user_id,
            entity_type="user_iob_settings",
            entity_id=user_id,
            old_value={"zmeny": [{"insulin_subtype": z["insulin_subtype"], **(z["z"] or {})}
                                 for z in zmeny]},
            new_value={"zmeny": [{"insulin_subtype": z["insulin_subtype"], **z["na"]}
                                 for z in zmeny],
                       "predvolba": predvolba, "poznamka": poznamka},
        )
    return varovani, zmeny


# ═════════════════════════════════════════════════════════════════════════════
# Popis pro API / report
# ═════════════════════════════════════════════════════════════════════════════

def _iso(t: Optional[datetime]) -> Optional[str]:
    return _utc(t).isoformat() if t is not None else None


def _tab_api(tab: Tabulka) -> Dict[str, Dict[str, int]]:
    return {s: {"dia_min": int(tab[s]["dia"]), "peak_min": int(tab[s]["peak"])} for s in SUBTYPY}


def popis_nastaveni(par: EfektivniIobParametry) -> dict:
    """Odpověď ``GET /iob/nastaveni`` (kontrakt s mobilem)."""
    akt = par.aktualni()
    polozky = []
    for s in SUBTYPY:
        r = par.aktualni_radek(s)
        zdroj = r.zdroj if r is not None else "sablona"
        polozky.append({
            "insulin_subtype": s,
            "dia_min": int(akt[s]["dia"]),
            "peak_min": int(akt[s]["peak"]),
            "zdroj": zdroj,
            "predvolba": predvolba_hodnot(s, int(akt[s]["dia"]), int(akt[s]["peak"]), zdroj),
            "platne_od": _iso(r.platne_od) if r is not None else None,
            "poznamka": r.poznamka if r is not None else None,
        })
    return {
        "verze": par.verze,
        "bez_nastaveni": par.bez_nastaveni,
        "parametry": _tab_api(akt),
        "polozky": polozky,
        "max_dia_min": par.max_dia(),
        "predvolby": {"loop": _tab_api(SABLONA_V1), "aaps": _tab_api(PREDVOLBA_AAPS)},
        "vychozi_verze": par.verze_sablony,
        "meze": {
            "dia_min": DIA_MIN, "dia_max": DIA_MAX, "dia_krok": DIA_KROK,
            "dia_varovani_pod": DIA_VAROVANI_POD, "peak_krok": PEAK_KROK,
            "peak_rychle": list(PEAK_RYCHLE), "peak_ostatni": list(PEAK_OSTATNI),
            "rychle_subtypy": sorted(RYCHLE_SUBTYPY),
            "peak_rezerva_od_poloviny_dia": PEAK_REZERVA_OD_POLOVINY_DIA,
        },
        "historie": [
            {
                "insulin_subtype": r.insulin_subtype, "dia_min": r.dia_min,
                "peak_min": r.peak_min, "zdroj": r.zdroj,
                "platne_od": _iso(r.platne_od), "odvolano": _iso(r.odvolano),
                "poznamka": r.poznamka,
            }
            for r in par.historie()[:50]
        ],
    }


def radek_reportu(par: EfektivniIobParametry, subtyp: str, locale: Optional[str] = None) -> str:
    """B7.4 „Report pro lékaře": „Aktivní inzulin: Fiasp 6 h / vrchol 55 min
    (výchozí)" nebo „… (nastaveno uživatelem 12. 10. 2026)"."""
    s = subtyp if subtyp in SUBTYPY else "novorapid"
    p = par.aktualni()[s]
    r = par.aktualni_radek(s)
    hod = p["dia"] / 60
    hod_txt = (f"{hod:.0f}" if hod == int(hod) else f"{hod:.2f}".rstrip("0").replace(".", ","))
    cs = _je_cs(locale)
    zdroj = r.zdroj if r is not None else "sablona"
    if zdroj.startswith("vychozi") or zdroj == "sablona":
        pozn = "výchozí" if cs else "default"
    elif zdroj == "migrace":
        pozn = ("převzato z dřívější verze" if cs else "carried over from an earlier version")
    else:
        kdo = ("uživatelem" if zdroj == "uzivatel" else "správcem") if cs else (
            "by the user" if zdroj == "uzivatel" else "by an administrator")
        kdy = ""
        if r is not None and r.platne_od is not None:
            d = r.platne_od
            kdy = f"{d.day}. {d.month}. {d.year}" if cs else d.strftime("%Y-%m-%d")
        pozn = (f"nastaveno {kdo} {kdy}" if cs else f"set {kdo} {kdy}").strip()
    if cs:
        return (f"Aktivní inzulin: {nazev_subtypu(s, locale)} {hod_txt} h / "
                f"vrchol {p['peak']} min ({pozn})")
    return (f"Active insulin: {nazev_subtypu(s, locale)} {hod_txt} h / "
            f"peak {p['peak']} min ({pozn})")
