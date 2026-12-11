"""⭐ B9 (medicínský audit 2026-10): upozornění při korekci — N1, N2, N3.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
kap. B9. Zkušební data (dotazy 5 a 6): korekce do 3 h po jídle, při klesající
glykémii a s aktivním inzulinem ≥ 0,5 U končí hypem do 3 h výrazně častěji.

🔒 JEN UPOZORNĚNÍ. Nic se neblokuje, dávka, IOB ani žádný vstup výpočtu se
⛔ nemění — funkce jen ČTE hodnoty, které návrh už spočítal.

⭐ Pravidlo 0.8 (server i mobil počítají totéž): podmínky jsou JEDNA čistá
funkce :func:`upozorneni_korekce`. Mobilní dvojče je
``mobile/lib/core/utils/upozorneni_korekce.dart``; shodu hlídá společný
fixture ``backend/tests/fixtures/upozorneni_korekce_2026_10_02.json``
(``test_upozorneni_korekce_2026_10_02.py`` + Dart test).

Podmínky (vše jen když je CGM NAD korekčním cílem — korekce přichází v úvahu):

* **N2** rychlost CGM < −0,03 mmol/l/min,
* **N1** poslední (nesmazané) jídlo před 30 min až 3 h (obě meze včetně),
* **N3** aktivní inzulin ≥ 0,5 U.

Pořadí řádků v boxu: N2, N1, N3. Chybějící údaj (``None``) = podmínku nelze
posoudit ⇒ se neukáže (⛔ chybějící ≠ 0, DK11 — nic se nedopočítává).
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from utils.i18n import translator
from utils.time_utils import PRAGUE_TZ, safe_zoneinfo

# ── Prahy (runbook B9, schváleno majitelem kola 9–10) ─────────────────────
N1_OD_MIN = 30.0     # jídlo před ≥ 30 min …
N1_DO_MIN = 180.0    # … a ≤ 3 h
N2_RYCHLOST = -0.03  # mmol/l/min; ostře menší ⇒ „klesá"
N3_IOB_U = 0.5       # aktivní inzulin ≥ 0,5 U

KOD_N1 = "N1"
KOD_N2 = "N2"
KOD_N3 = "N3"


def _konecne(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def zaokrouhli_iob(iob: float) -> float:
    """IOB pro text na 0,1 U — „půl nahoru" (stejně v mobilu).

    ⚠️ Ne ``round()`` ani ``f"{x:.1f}"``: Python zaokrouhluje k sudé a Dart
    ``toStringAsFixed`` jinak ⇒ text by se mohl lišit o 0,1 U.
    """
    return math.floor(iob * 10 + 0.5) / 10


def upozorneni_korekce(
    *,
    cgm: Optional[float],
    korekcni_cil: Optional[float],
    rychlost: Optional[float],
    posledni_jidlo: Optional[datetime],
    iob: Optional[float],
    now: datetime,
) -> list[dict]:
    """Seznam upozornění ``[{"kod": "N2"}, {"kod": "N1", "jidlo_v": dt},
    {"kod": "N3", "iob_u": 1.2}]`` v pořadí N2, N1, N3; prázdný = nic.

    Čistá funkce — žádná DB, žádný čas „teď" uvnitř (``now`` je vstup).
    """
    if not _konecne(cgm) or not _konecne(korekcni_cil):
        return []
    if not cgm > korekcni_cil:
        # Pod / na korekčním cíli korekce nepřichází v úvahu ⇒ nic (ani při
        # poklesu — to hlídají alarmy, ne tohle upozornění).
        return []
    out: list[dict] = []
    if _konecne(rychlost) and rychlost < N2_RYCHLOST:
        out.append({"kod": KOD_N2})
    if posledni_jidlo is not None:
        vek_min = (now - posledni_jidlo).total_seconds() / 60.0
        if N1_OD_MIN <= vek_min <= N1_DO_MIN:
            out.append({"kod": KOD_N1, "jidlo_v": posledni_jidlo})
    if _konecne(iob) and iob >= N3_IOB_U:
        out.append({"kod": KOD_N3, "iob_u": zaokrouhli_iob(iob)})
    return out


def s_texty(
    upozorneni: list[dict], *, locale: Optional[str], tz: ZoneInfo,
) -> list[dict]:
    """Přidá ``text`` (lokalizovaný) a převede ``jidlo_v`` na ISO řetězec.

    Čas jídla v textu je v zóně pacienta (``user_profiles.timezone``).
    """
    tr = translator(locale)
    out: list[dict] = []
    for u in upozorneni:
        kod = u["kod"]
        polozka: dict = {"kod": kod}
        if kod == KOD_N1:
            jidlo_v: datetime = u["jidlo_v"]
            polozka["jidlo_v"] = jidlo_v.isoformat()
            polozka["text"] = tr(
                "korekce.upozorneni.N1",
                cas=jidlo_v.astimezone(tz).strftime("%H:%M"))
        elif kod == KOD_N3:
            polozka["iob_u"] = u["iob_u"]
            polozka["text"] = tr(
                "korekce.upozorneni.N3", iob=f"{u['iob_u']:.1f}")
        else:
            polozka["text"] = tr("korekce.upozorneni.N2")
        out.append(polozka)
    return out


async def posledni_jidlo(
    db, user_id: int, now: datetime, *, vyloucit_klic: Optional[str] = None,
) -> Optional[datetime]:
    """Čas posledního NESMAZANÉHO jídla (``meal_events``) do ``now``.

    B13 (NOC-OTAZKY): právě počítané jídlo, které už je zapsané (zpětně
    zapsané jídlo, karta po zápisu z karty potraviny), se VYLUČUJE podle
    ``idempotency_key`` (= ``local_uuid`` záznamu v telefonu).
    """
    from sqlalchemy import select

    from models.meal_event import MealEvent

    q = (
        select(MealEvent.timestamp)
        .where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp <= now,
        )
        .order_by(MealEvent.timestamp.desc())
        .limit(1)
    )
    if vyloucit_klic:
        q = q.where(MealEvent.idempotency_key != vyloucit_klic)
    r = await db.execute(q)
    return r.scalar_one_or_none()


async def upozorneni_pro_navrh(
    db,
    *,
    user_id: int,
    navrh: dict,
    cgm: float,
    rychlost: float,
    now: datetime,
    locale: Optional[str],
    timezone_name: Optional[str],
    vyloucit_klic: Optional[str] = None,
) -> list[dict]:
    """Pole ``upozorneni_korekce`` pro odpověď ``/suggest`` (B9).

    Čte jen to, co návrh UŽ spočítal: korekční cíl (``breakdown.target_cgm``
    z ``_vyber_korekce``) a aktivní inzulin (``breakdown.iob_total`` =
    serverový IOB). Rychlost = ``current_trend_rate`` z požadavku (⚠️ v mobilu
    ji dnes počítá kalkulačka svým ``_computeTrend`` — A12, rozdíl proti
    dashboardu zůstává do B14.3). Server pole vrací VŽDY (B11); jestli ho
    ukázat, rozhoduje karta (korekce > 0 a vypínač v mobilu).
    """
    breakdown = navrh.get("breakdown") or {}
    cil = breakdown.get("target_cgm")
    if cil is None:
        # Odpověď bez korekčního cíle (hypo blok, chybějící vstupy…) — korekce
        # tam do návrhu nevstoupila, karta by box stejně neukázala.
        return []
    jidlo = await posledni_jidlo(db, user_id, now, vyloucit_klic=vyloucit_klic)
    seznam = upozorneni_korekce(
        cgm=cgm,
        korekcni_cil=float(cil),
        rychlost=rychlost,
        posledni_jidlo=jidlo,
        iob=breakdown.get("iob_total"),
        now=now,
    )
    tz = safe_zoneinfo(timezone_name, default=PRAGUE_TZ)
    return s_texty(seznam, locale=locale, tz=tz)
