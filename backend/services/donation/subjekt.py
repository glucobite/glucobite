"""F9-M (25. 10. 2026): základní údaje o dárci — ``subject.json`` (kontrakt 1.1.0).

🗣️ Majitel 25. 10. 2026: *„chtelo by to aby v ramci toho balicku byl i vek pacienta
aspon -> pripadne dalsi zakladni data cloveka jako vyska a vaha“*. Podklad:
``docs/open-source-master-public-2026-10-16/priprava/F9-METADATA-DARCE-PRUZKUM-2026-10-25.md``.

⭐ Věk a délka diabetu jdou JEN jako pásmo k prvnímu skutečnému dni dat a pásmo
se ZMRAZÍ jednou pro identitu dárce (pasti M1 — posunutý kalendář by dal špatný
věk z roku narození; M2 — přeskok pásma mezi balíčky prozradí narozeniny).
⛔ Datum / rok narození, rok diagnózy, přesná výška a váha do balíčku nikdy.
⭐ DK11: chybí-li údaj ⇒ pole vynechat + důvod v ``gb_missing`` (⛔ hádat, ⛔ 0).
⛔ Výpočet dávky / IOB / alarmy se nečte ani nemění — jen čtení profilu.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

POHLAVI: tuple[str, ...] = ("female", "male", "other", "undisclosed")
TEHOTENSTVI: tuple[str, ...] = ("pregnant", "not_pregnant", "undisclosed")

PASMA_VEKU: tuple[str, ...] = ("<18", "18-24", "25-29", "30-34", "35-39", "40-44", "45-49",
                               "50-54", "55-59", "60-64", "65-69", "70+")
PASMA_DELKY: tuple[str, ...] = ("<1", "1-4", "5-9", "10-19", "20-29", "30+")

#: DK11 důvody (⭐ jediný seznam, mobil / importér je mapuje).
R_NAROZENI_NEVYPLNENO = "datum_narozeni_nevyplneno"
R_NAROZENI_PO_ZACATKU = "datum_narozeni_po_zacatku_dat"
R_DIAGNOZA_NEVYPLNENA = "datum_diagnozy_nevyplneno"
R_DIAGNOZA_PO_ZACATKU = "diagnoza_po_zacatku_dat"
R_POHLAVI_NEVYPLNENO = "nevyplneno_uzivatelem"
R_BODY_VYPNUTA = "kategorie_body_vypnuta"
R_CYCLE_VYPNUTA = "kategorie_cycle_vypnuta"
R_VYSKA_NEVYPLNENA = "nevyplneno_uzivatelem"
R_TEHOTENSTVI_NEVYPLNENO = "nevyplneno_uzivatelem"
#: ⭐ Menstruační data backend NEDOSTÁVÁ (Health Connect sync posílá jen kroky,
#: spánek, tep…) ⇒ kategorie ``cycle`` zatím nese jen ``pregnancy_status``.
R_CYCLE_DATA_NOT_COLLECTED = "cycle_data_not_collected"
R_PROFIL_NEVYPLNEN = "profil_nevyplnen"
#: ⚖️ Kategorie ``cycle`` zapnutá, ale chybí zvláštní souhlas ``data_donation_cycle``.
R_CYCLE_CONSENT_MISSING = "cycle_consent_missing"


def _cele_roky(od: date, do: date) -> int:
    return do.year - od.year - ((do.month, do.day) < (od.month, od.day))


def pasmo_veku(narozeni: Optional[date], k_datu: date) -> tuple[Optional[str], Optional[str]]:
    """→ (pásmo, důvod). Pásma po 5 letech (18–24, 25–29 … 65–69, 70+).

    ❔ Pod 18 let ⇒ jen ``<18`` (⛔ přesný věk). Darovat smí jen dospělý
    (``adult_and_own_data``), ale data mohou začínat dřív, než mu bylo 18."""
    if narozeni is None:
        return None, R_NAROZENI_NEVYPLNENO
    if narozeni > k_datu:
        return None, R_NAROZENI_PO_ZACATKU
    vek = _cele_roky(narozeni, k_datu)
    if vek < 18:
        return "<18", None
    if vek >= 70:
        return "70+", None
    if vek < 25:
        return "18-24", None
    od = 25 + ((vek - 25) // 5) * 5
    return f"{od}-{od + 4}", None


def pasmo_delky(diagnoza: Optional[date], k_datu: date) -> tuple[Optional[str], Optional[str]]:
    """→ (pásmo, důvod). ``<1``, ``1-4``, ``5-9``, ``10-19``, ``20-29``, ``30+``."""
    if diagnoza is None:
        return None, R_DIAGNOZA_NEVYPLNENA
    if diagnoza > k_datu:
        return None, R_DIAGNOZA_PO_ZACATKU
    roky = _cele_roky(diagnoza, k_datu)
    if roky < 1:
        return "<1", None
    if roky < 5:
        return "1-4", None
    if roky < 10:
        return "5-9", None
    if roky < 20:
        return "10-19", None
    if roky < 30:
        return "20-29", None
    return "30+", None


def vyska_po_5_cm(vyska: Optional[float]) -> Optional[int]:
    """Výška zaokrouhlená na 5 cm (past M4). ``None`` = nevyplněno."""
    if vyska is None:
        return None
    try:
        v = float(vyska)
    except (TypeError, ValueError):
        return None
    if v != v or v <= 0:  # NaN / nesmysl
        return None
    return int(5 * round(v / 5))


def spocti_pasma(narozeni: Optional[date], diagnoza: Optional[date],
                 zacatek_dat: date) -> dict:
    """ČISTÁ: → ``{"age_band_at_start", "diabetes_duration_band_at_start", "bands_missing"}``."""
    vek, d1 = pasmo_veku(narozeni, zacatek_dat)
    delka, d2 = pasmo_delky(diagnoza, zacatek_dat)
    chybi = {}
    if d1:
        chybi["age_band_at_start"] = d1
    if d2:
        chybi["diabetes_duration_band_at_start"] = d2
    return {"age_band_at_start": vek, "diabetes_duration_band_at_start": delka,
            "bands_missing": chybi}


async def _zacatek_dat(db, user_id: int) -> date:
    """První skutečný den dat (nejstarší CGM); nic ⇒ dnes (UTC)."""
    from sqlalchemy import func, select

    from models.glucose_reading import GlucoseReading

    t = (await db.execute(select(func.min(GlucoseReading.timestamp)).where(
        GlucoseReading.user_id == user_id, GlucoseReading.is_deleted.is_(False)))).scalar()
    if t is None:
        return datetime.now(timezone.utc).date()
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).date()


async def pasma_z_db(db, user_id: int) -> dict:
    """Spočítá pásma z profilu (⛔ ukládá). Chybí profil ⇒ obě ``None`` + důvod."""
    from sqlalchemy import select

    from models.user_profile import UserProfile

    r = (await db.execute(select(UserProfile.birth_date, UserProfile.diabetes_onset_date)
                          .where(UserProfile.user_id == user_id))).first()
    zacatek = await _zacatek_dat(db, user_id)
    if r is None:
        return {"age_band_at_start": None, "diabetes_duration_band_at_start": None,
                "bands_missing": {"age_band_at_start": R_PROFIL_NEVYPLNEN,
                                  "diabetes_duration_band_at_start": R_PROFIL_NEVYPLNEN}}
    return spocti_pasma(r[0], r[1], zacatek)


async def zmraz_pasma(db, user_id: int, ident) -> dict:
    """⭐ Jednou pro identitu (⛔ commit — dělá volající). Už zmrazené ⇒ beze změny."""
    if ident.bands_frozen_at is not None:
        return pasma_identity(ident)
    p = await pasma_z_db(db, user_id)
    ident.age_band_at_start = p["age_band_at_start"]
    ident.diabetes_duration_band_at_start = p["diabetes_duration_band_at_start"]
    ident.bands_missing = p["bands_missing"]
    ident.bands_frozen_at = datetime.now(timezone.utc)
    return p


def pasma_identity(ident) -> dict:
    return {"age_band_at_start": ident.age_band_at_start,
            "diabetes_duration_band_at_start": ident.diabetes_duration_band_at_start,
            "bands_missing": dict(ident.bands_missing or {})}


def postav_subjekt(*, pasma: dict, sex: Optional[str], insulins: list[dict],
                   sensor_types: list[str], cgm_sources: list[str],
                   kategorie: dict[str, bool], height_cm: Optional[float],
                   pregnancy_status: Optional[str], profil_existuje: bool,
                   cyklus_bez_souhlasu: bool = False) -> dict:
    """ČISTÁ: → obsah ``subject.json`` (⛔ data, ⛔ identifikátory)."""
    chybi: dict[str, str] = dict(pasma.get("bands_missing") or {})
    out: dict = {"format": "gb_subject_v1", "frozen_at_enrollment": True,
                 "age_band_reference": "first_donation_data_start"}
    for k in ("age_band_at_start", "diabetes_duration_band_at_start"):
        if pasma.get(k) is not None:
            out[k] = pasma[k]
        else:
            chybi.setdefault(k, R_PROFIL_NEVYPLNEN)
    if sex in POHLAVI:
        out["sex"] = sex
    else:
        chybi["sex"] = R_POHLAVI_NEVYPLNENO if profil_existuje else R_PROFIL_NEVYPLNEN
    # ⭐ GlucoBite zná jen pera (MDI); pumpa / AID appka nepodporuje — napsáno
    # výslovně, ⛔ domyšleno (DK11).
    out["therapy"] = "mdi"
    out["therapy_basis"] = "glucobite_supports_pens_only"
    out["insulins_used"] = insulins
    out["sensor_types_used"] = sensor_types
    out["cgm_sources_used"] = cgm_sources
    if kategorie.get("body"):
        v5 = vyska_po_5_cm(height_cm)
        if v5 is not None:
            out["height_cm_5"] = v5
        else:
            chybi["height_cm_5"] = R_VYSKA_NEVYPLNENA
    else:
        chybi["height_cm_5"] = R_BODY_VYPNUTA
    if kategorie.get("cycle"):
        if pregnancy_status in TEHOTENSTVI:
            out["pregnancy_status"] = pregnancy_status
        else:
            chybi["pregnancy_status"] = R_TEHOTENSTVI_NEVYPLNENO
        chybi["menstruation"] = R_CYCLE_DATA_NOT_COLLECTED
    elif cyklus_bez_souhlasu:
        chybi["pregnancy_status"] = R_CYCLE_CONSENT_MISSING
    else:
        chybi["pregnancy_status"] = R_CYCLE_VYPNUTA
    out["gb_missing"] = dict(sorted(chybi.items()))
    return out
