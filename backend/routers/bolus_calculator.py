"""M261c: Bolus Calculator API — POST /suggest, GET /meal-history, POST /confirm.

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from pydantic_core import PydanticCustomError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from routers.auth import get_current_user, require_admin
from models.bolus_suggestion import BolusSuggestion  # B6: pen_dose_u
from models.meal import Meal  # INCIDENT-PORTION: katalogová porce pro násobitel
from models.user_profile import UserProfile
from services import bolus_calculator_service, cgm_source_priority, na_pero, upozorneni_korekce
from services import historie_nabidky  # ⭐ U2-1 C: jen čtení, po návrhu
from services.iob_parametry import EfektivniIobParametry, efektivni_iob_parametry
from utils.i18n import resolve_locale, translator
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/bolus-calculator", tags=["bolus-calculator"])


async def _iob_parametry_uzivatele(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> EfektivniIobParametry:
    """⭐ B7: parametry aktivního inzulinu uživatele — JEDEN dotaz na request
    (runbook B7.5). Dependency (ne dotaz v těle endpointu), aby přímé volání
    endpointu v testech nemuselo chystat výsledek navíc — tam zůstane výchozí
    hodnota a :func:`_jen_parametry` vrátí ``None`` (= hodnoty před B7)."""
    # ⭐ NOC-B7-08 (noc 3. 10. 2026): selhání načtení (např. bez migrace
    # 0101) ⇒ dřív 500 bez důvodu; teď 503 s kódem a větou (DK11 — říct
    # proč). ⛔ Žádný tichý návrat k hodnotám před B7 (NOC-B7-01).
    try:
        return await efektivni_iob_parametry(db, current_user.id)
    except Exception as exc:  # noqa: BLE001 — jakákoli chyba = „nevím"
        logger.exception("iob.parametry.nacteni_selhalo",
                         user_id=current_user.id, chyba=type(exc).__name__)
        raise HTTPException(status_code=503, detail={
            "kod": "iob_parametry_nedostupne",
            "zprava": ("Nastavení aktivního inzulinu se nepodařilo načíst — "
                       "návrh dávky teď nespočítám. Zkuste to prosím za chvíli."),
        })


def _jen_parametry(hodnota) -> Optional[EfektivniIobParametry]:
    """Dependency vrací ``EfektivniIobParametry``; při přímém volání funkce
    (testy) tu je značka ``Depends`` ⇒ ``None`` (výpočet před B7)."""
    return hodnota if isinstance(hodnota, EfektivniIobParametry) else None


# --------------------------------------------------------------------- AUD7-011
# Sjednocení stropu sacharidů mezi JÍDLY (services.meal_service) a BOLUS API.
# Profil dovolí user_profiles.carbs_max_g až 2000 (default 500) a meal service
# ho respektuje; bolus schema dřív tvrdě odmítalo carbs_grams > 500, takže
# legálně uložené jídlo 501–2000 g nešlo poslat do kalkulačky. Schema teď drží
# jen ABSOLUTNÍ strop, per-user limit se vynucuje v handleru (mirror meal).
CARBS_ABSOLUTE_MAX_G = 2000.0   # tvrdý strop schématu i pro chybějící profil
CARBS_DEFAULT_MAX_G = 500.0     # fallback, když profil / carbs_max_g chybí


# INCIDENT-PORTION #4 (2026-07-31): uživatel dostal na položku „Chocolate" jen
# „chyba serveru 422". Limity sacharidů proto vracejí STROJOVĚ ČITELNÝ kód
# (`error`) i LIDSKY SROZUMITELNOU českou větu (`message`), která říká
#   (a) co je špatně, (b) konkrétní hodnotu a limit, (c) co má uživatel udělat.
# Formát detailu je dict; `main.http_exception_handler` ho rozbalí do těla
# odpovědi (u řetězcových detailů se chování nemění).
CARBS_OVER_USER_LIMIT = "carbs_over_user_limit"
CARBS_OVER_ABSOLUTE_LIMIT = "carbs_over_absolute_limit"
CARBS_NOT_POSITIVE = "carbs_not_positive"


# --------------------------------------------------------- INCIDENT-PORTION #5
# `portions` NENÍ počet porcí — je to `meal_events.portion_value`, tedy
# ABSOLUTNÍ MNOŽSTVÍ v jednotce jídla ("g", "ml", "ks", "porce"…). Strop
# `le=100` tedy blokoval naprosto legitimní vstup: „Chocolate" s katalogovou
# porcí 300 g (159 g sacharidů) skončila na 422 JEŠTĚ PŘED handlerem, takže se
# to ani nezalogovalo a uživatel viděl jen „chyba serveru".
#
# Jeden limit tenhle problém vyřešit NEMŮŽE — schéma nezná jednotku ani
# katalogovou porci, takže neumí odlišit „300 g čokolády" (běžné) od
# „300 porcí" (100× předávkování). Proto DVĚ NEZÁVISLÉ meze:
#
#   A) SCHÉMA, bez kontextu (tady):
#        PORTIONS_MIN_VALUE <= portions <= PORTIONS_ABSOLUTE_MAX
#      Meze NEJSOU vymyšlené — ZRCADLÍ ÚLOŽIŠTĚ. `portions` JE
#      `meal_events.portion_value` a to smí být 0.01–2000 (schemas.meal_event,
#      schemas.meal.default_portion_value). Kalkulačka tedy přijímá přesně to,
#      co jde uložit jako jídlo — ani víc (číslo nad 2000 nemůže odpovídat
#      žádnému reálnému záznamu, je to překlep nebo útok), ani míň (jinak by
#      legálně uložené jídlo znovu končilo na 422, což je přesně tenhle bug).
#      Stejný princip jako AUD7-011 u sacharidů (bolus zrcadlí meal service).
#      Pro představu: 2000 g/ml je 2 kg jídla nebo 2 l pití na jedno jídlo,
#      tedy ~6,7× nad největší položkou v katalogu (300 g) — dost rezervy pro
#      realitu, řádově pod překlepem typu „30000".
#
#   B) SLUŽBA, S KONTEXTEM katalogu (`_resolve_portion_multiplier`,
#      `PORTION_MULTIPLIER_MAX`): rozhoduje POMĚR
#        násobitel = portions / meals.default_portion_value
#      Ten musí zůstat v lidských mezích (<= 20× běžná porce), jinak se MIDI
#      dávka NESPOČÍTÁ vůbec (fail-closed) — bez ohledu na to, jak velké číslo
#      schématem prošlo.
#
# Teprve B dělá A bezpečným: 300 g při katalogové porci 300 g = násobitel 1,
# ale 300 „ks" při katalogové porci 1 ks = 300× → fail-closed. Zvýšení stropu
# schématu tedy NEOTEVÍRÁ cestu zpět k incidentu 4. 7. — ten vznikl právě
# záměnou absolutního množství za násobitel, a tu hlídá vrstva B (a po ní
# ještě G12 proti historii jídla, G1/G2 a absolutní strop 20 U na bolus).
# Obě meze = kontrakt úložiště (schemas.meal_event.MealEventCreate.portion_value).
# Test `test_portion_limits_mirror_the_meal_event_contract` je hlídá, aby se
# nerozešly — rozjetí těchhle dvou míst JE tenhle incident.
PORTIONS_MIN_VALUE = 0.01         # dřív 0.1 → blokovalo i legálně uložené jídlo
PORTIONS_ABSOLUTE_MAX = 2000.0    # dřív 100 → blokovalo gramáž (300 g čokolády)

PORTIONS_NOT_POSITIVE = "portions_not_positive"
PORTIONS_OVER_ABSOLUTE_LIMIT = "portions_over_absolute_limit"
PORTIONS_NOT_FINITE = "portions_not_finite"


def _portions_hint(portions: float) -> str:
    """Edukační vysvětlení: porce vs. gramy a proč se množství hlídá."""
    return (
        f"Zadané množství ({portions:g}) překračuje bezpečnostní strop "
        f"{PORTIONS_ABSOLUTE_MAX:g} na jedno jídlo. Množství se zadává v jednotce "
        f"toho jídla: u „g\"/„ml\" je to ABSOLUTNÍ množství (300 g čokolády = 300), "
        f"u „ks\"/„porce\" POČET kusů. Zkontrolujte u jídla v katalogu jednotku a "
        f"velikost běžné porce. Kalkulačka z množství počítá POMĚR k vaší běžné "
        f"porci (např. 300 g při běžné porci 300 g = 1×), takže „100 g\" nikdy "
        f"neznamená 100 porcí — a hodnota nad {PORTIONS_ABSOLUTE_MAX:g} už není "
        f"jídlo, ale překlep."
    )


def _carbs_hint(carbs_grams: float, limit: float) -> str:
    """Edukační vysvětlení: PROČ strop existuje a co s tím."""
    return (
        f"Zadané sacharidy ({carbs_grams:g} g) překračují bezpečnostní strop "
        f"{limit:g} g na jedno jídlo. Nejčastější příčina není velké jídlo, ale "
        f"špatně zadaná porce nebo jednotka — např. „100 g\" u položky, jejíž "
        f"běžná porce je 300 g. Zkontrolujte u jídla zadanou porci a jednotku. "
        f"Kalkulačka ze sacharidů počítá dávku přes ICR (kolik gramů sacharidů "
        f"pokryje 1 jednotka inzulinu), takže chyba v gramech se rovnou promítne "
        f"do dávky. Pokud opravdu jíte tolik, zvyšte limit v pacientském profilu."
    )


def _enforce_carbs_limit(
    carbs_grams: Optional[float], profile: Optional[UserProfile]
) -> None:
    """AUD7-011: odmítni carbs nad per-user stropem (user_profiles.carbs_max_g).

    Zrcadlí services.meal_service._enforce_carbs_limit: chybějící profil nebo
    NULL carbs_max_g → 500 g (chování stávajícího uživatele BEZE ZMĚNY). Schema
    (SuggestRequest) už ošetřilo gt=0 i absolutní strop CARBS_ABSOLUTE_MAX_G,
    takže sem přijdou jen hodnoty 0 < x <= 2000.

    INCIDENT-PORTION #4: status i chování beze změny (422), mění se jen TVAR
    detailu — místo holého řetězce dict s kódem + srozumitelnou hláškou.
    """
    if carbs_grams is None:
        return
    carbs_max = (
        float(profile.carbs_max_g)
        if profile is not None and profile.carbs_max_g is not None
        else CARBS_DEFAULT_MAX_G
    )
    if carbs_grams > carbs_max:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": CARBS_OVER_USER_LIMIT,
                "message": _carbs_hint(carbs_grams, carbs_max),
                "carbs_grams": carbs_grams,
                "limit_g": carbs_max,
                "field": "carbs_grams",
            },
        )


class SuggestRequest(BaseModel):
    meal_id: int = Field(..., ge=0)
    # INCIDENT-PORTION #5: meze drží validátor, ne `Field(ge=…, le=…)` — jinak
    # by uživatel dostal anglické „Input should be less than or equal to …".
    # Rozsah viz PORTIONS_MIN_VALUE / PORTIONS_ABSOLUTE_MAX výše.
    portions: float = Field(default=1.0)
    # INCIDENT-PORTION: jednotka, ve které je `portions` zadané ("g", "ks", …).
    # Volitelná — dnešní mobil ji neposílá a katalog je pak jediný zdroj pravdy.
    # Když PŘIJDE a neshoduje se s katalogem, server dávku NEVYDÁ (fail-closed).
    portion_unit: Optional[str] = Field(None, min_length=1, max_length=50)
    # ⛔ NaN/Infinity 2026-08-28: `portions` a `carbs_grams` mají vlastní
    # finite-guard s ČESKOU hláškou a strojovým kódem (viz validátory níže) —
    # ten se NESMÍ přebít, mobil na `portions_not_finite` reaguje programově.
    # Zbylá čísla guard NEMĚLA (`ge/le` NaN nezachytí, každé porovnání s NaN
    # je False) → per-pole `allow_inf_nan=False`. Výpočet dávky se nemění,
    # jen se nefinitní vstup zastaví na hranici.
    current_cgm: float = Field(..., ge=1.0, le=30.0, allow_inf_nan=False)
    current_iob: float = Field(default=0.0, ge=0.0, le=50.0, allow_inf_nan=False)
    current_trend: str = Field(default="stable")
    current_trend_rate: float = Field(default=0.0, allow_inf_nan=False)
    # M280: optional. AUD7-011 (2026-07): schema drží jen ABSOLUTNÍ strop
    # (CARBS_ABSOLUTE_MAX_G); per-user limit (user_profiles.carbs_max_g,
    # default 500, až 2000) se vynucuje v handleru suggest() — SHODNĚ s
    # services.meal_service. Dřív le=500 tvrdě odmítal legálně uložené jídlo
    # 501–2000 g.
    # INCIDENT-PORTION #4: rozsah se NEMĚNÍ (0 < x <= 2000), ale kontroluje ho
    # validátor, aby hláška byla česká a akční — `Field(gt=0, le=...)` by
    # vygeneroval anglické „Input should be less than or equal to 2000".
    carbs_grams: Optional[float] = None
    # A1 (AUDIT-CODEX-2 2026-07): signály čerstvosti CGM. Mobil pošle timestamp
    # posledního REÁLNÉHO CGM čtení a/nebo příznak čerstvosti. Když chybí nebo
    # je čtení staré (>15 min), backend NEAPLIKUJE korekci závislou na CGM a
    # označí návrh nízkou spolehlivostí (cgm_stale). Fallback 6.0 z mobilu tak
    # už nemůže projít jako důvěryhodný klinický vstup.
    current_cgm_timestamp: Optional[AwareDatetime] = None
    cgm_fresh: Optional[bool] = None
    # GB-001 (2026-07): "ledger digest" klienta — IOB spočtený JEN z dosud
    # NEsynchronizovaných dávek (syncStatus != 'synced') v DIA okně, počet
    # dávek klienta za posledních 5 h a timestamp nejnovější dávky. Server
    # podle nich pozná, že mu možná chybí právě píchnutá (offline) dávka, a
    # návrh fail-closed degraduje (viz _reconcile_iob_authority v service).
    # Volitelné s default None → staří klienti fungují beze změny (fallback
    # max(0, client_iob - server_iob) se stejným prahem).
    client_unsynced_iob: Optional[float] = Field(
        None, ge=0.0, le=50.0, allow_inf_nan=False
    )
    client_dose_count_5h: Optional[int] = Field(None, ge=0, le=1000)
    client_max_dose_ts: Optional[AwareDatetime] = None
    # ⭐ B9 / B13 (2026-10-02): `local_uuid` záznamu jídla, ke kterému se dávka
    # počítá (= `meal_events.idempotency_key`), když už je zapsané. Jen pro
    # upozornění N1 — tohle jídlo se nebere jako „předchozí jídlo" — a pro
    # B+ nanečisto (OPR-1 bod 10: dávky k tomuto jídlu = IOB_korekce).
    # ⛔ Do výpočtu dávky nevstupuje. Volitelné — starý klient ho neposílá.
    meal_event_local_uuid: Optional[str] = Field(None, min_length=1, max_length=64)
    # ⭐ B6 (medicínský audit 2026-10, NOC-OTAZKY B18): krok výchozího pera
    # rychlého inzulinu (U) — 1,0 NovoPen 6, 0,5 Echo Plus. Jen pro řádek
    # „Na pero" (zaokrouhlení ZOBRAZENÍ). ⛔ Do výpočtu dávky nevstupuje.
    # Volitelné — starý klient ho neposílá ⇒ 1,0 U.
    pen_step_u: Optional[float] = Field(None, gt=0.0, le=5.0, allow_inf_nan=False)

    @field_validator("portions")
    @classmethod
    def validate_portions(cls, v: float) -> float:
        """INCIDENT-PORTION #5: absolutní meze množství + česká, akční hláška.

        `PydanticCustomError` (na rozdíl od holého `ValueError`) nese i STROJOVĚ
        ČITELNÝ kód v `type`, takže mobil může reagovat programově a zároveň
        ukázat větu, která říká, co s tím.
        """
        value = float(v)
        if value != value or value in (float("inf"), float("-inf")):  # NaN/inf
            raise PydanticCustomError(
                PORTIONS_NOT_FINITE,
                "Množství porce musí být konečné číslo. Zkontrolujte u jídla "
                "zadanou porci a jednotku.",
                {"field": "portions"},
            )
        if value < PORTIONS_MIN_VALUE:
            raise PydanticCustomError(
                PORTIONS_NOT_POSITIVE,
                f"Množství porce musí být alespoň {PORTIONS_MIN_VALUE:g} "
                f"(zadáno {value:g}). Nulové ani záporné množství nedává jídelní "
                f"dávku — když jste nic nesnědli, dávku nezadávejte.",
                {"field": "portions", "limit": PORTIONS_MIN_VALUE, "value": value},
            )
        if value > PORTIONS_ABSOLUTE_MAX:
            raise PydanticCustomError(
                PORTIONS_OVER_ABSOLUTE_LIMIT,
                _portions_hint(value),
                {
                    "field": "portions",
                    "limit": PORTIONS_ABSOLUTE_MAX,
                    "value": value,
                },
            )
        return value

    @field_validator("carbs_grams")
    @classmethod
    def validate_carbs(cls, v: Optional[float]) -> Optional[float]:
        """INCIDENT-PORTION #4: stejné meze, srozumitelná česká hláška.

        Pydantic vrací ValidationError → 422 (chování beze změny), ale `msg` je
        teď věta, kterou lze uživateli ukázat, ne „Input should be ...".
        """
        if v is None:
            return v
        if not (v == v) or v in (float("inf"), float("-inf")):  # NaN / inf
            raise ValueError(
                "Sacharidy musí být konečné číslo v gramech. Zkontrolujte zadanou "
                "porci u jídla."
            )
        if v <= 0:
            raise ValueError(
                f"Sacharidy musí být větší než 0 g (zadáno {v:g} g). Bez gramáže "
                "nelze spočítat jídelní dávku — doplňte ji u jídla, nebo dávku zadejte "
                "ručně."
            )
        if v > CARBS_ABSOLUTE_MAX_G:
            raise ValueError(_carbs_hint(v, CARBS_ABSOLUTE_MAX_G))
        return v


class ConfirmRequest(BaseModel):
    suggestion_id: int = Field(..., gt=0)
    # ⛔ NaN/Infinity 2026-08-28 — viz SuggestRequest (per-pole, ať se nepřebije
    # existující strojový kód chyby u porcí).
    actual_dose: float = Field(..., ge=0.0, le=100.0, allow_inf_nan=False)
    meal_event_id: Optional[int] = None
    current_cgm: Optional[float] = Field(None, ge=1.0, le=30.0, allow_inf_nan=False)
    current_cgm_timestamp: Optional[AwareDatetime] = None
    current_iob: Optional[float] = Field(None, ge=0.0, le=50.0, allow_inf_nan=False)


@router.post(
    "/suggest",
    summary="M261: Doporučit dávku inzulinu pro jídlo",
    description=(
        "Fáze 1 bolus kalkulátor: MIDI průměr z úspěšných protokolů "
        "+ CGM korekce + IOB odečet + trend adjustment. "
        "11 bezpečnostních guardrails (G1-G11). "
        "Orientační — konzultujte s lékařem."
    ),
)
async def suggest(
    body: SuggestRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    iob_parametry=Depends(_iob_parametry_uzivatele),  # ⭐ B7
) -> dict:
    # P-05: jazyk zprav/varovani kalkulacky. Priorita: profil
    # (user_profiles.locale) -> Accept-Language -> cestina
    # (utils.i18n.resolve_locale). Profil ctem jednim indexovanym dotazem
    # (user_id UNIQUE); kdyz radek chybi (profile=None), resolve_locale
    # preskoci na hlavicku. Default zustava cs -> beze zmeny.
    prof_r = await db.execute(
        select(UserProfile).where(UserProfile.user_id == current_user.id)
    )
    profile = prof_r.scalar_one_or_none()
    # AUD7-011: per-user strop sacharidů (stejný zdroj i default jako meal
    # service). Malé hodnoty se nemění; přes strop → 422. Legálně uložené velké
    # jídlo (501–2000 g dle carbs_max_g) teď projde i do bolus kalkulačky.
    _enforce_carbs_limit(body.carbs_grams, profile)
    locale = resolve_locale(profile=profile, request=request)

    # === INCIDENT-PORTION (2026-07-31) ===
    # `body.portions` je meal_events.portion_value = ABSOLUTNÍ MNOŽSTVÍ v
    # jednotce jídla (mobil posílá state.portionValue). Aby z něj service uměla
    # spočítat NÁSOBITEL katalogové porce, potřebuje `meals.default_portion_*`.
    # Načítáme je tady JEDNÍM tenant-scoped dotazem (service zůstává čistě
    # spočitatelná a testovatelná bez DB). Když jídlo neexistuje / patří jinému
    # uživateli, zůstane katalog None a service se zachová fail-closed.
    catalog_portion_unit = None
    catalog_portion_value = None
    catalog_carbs_grams = None
    # ⭐ U12 / K-U11-2 (R2 B, majitel 18. 10. 2026): `meal_id`, které pro
    # tohoto uživatele neexistuje (smazané jídlo, nebo jídlo JINÉHO účtu),
    # se do návrhu NEPŘIPOJÍ. Service dostane `meal_id = 0` — jeho vlastní
    # konvence „jídlo nemá serverové id" (⇒ `bolus_suggestions.meal_id`
    # NULL, `bolus_calculator_service.py` „Sprint 7 hotfix").
    # ⛔ Ne `None`: service filtruje `MealProtocol.meal_id == meal_id` a
    #    `== None` = SQL `IS NULL` ⇒ vzal by protokoly SMAZANÝCH jídel
    #    (FK `ON DELETE SET NULL`) a změnil by čísla dávky.
    # Dřív: neexistující id ⇒ FK výjimka ⇒ 500 (F1); cizí id ⇒ uložené
    # s cizím `meal_id` (F2). Čísla dávky jsou STEJNÁ jako dřív pro cizí id
    # (vlastní protokoly s cizím jídlem neexistují, katalog byl i dřív None);
    # ⛔ matematika beze změny. DK11: uživatel dostane varování proč.
    meal_id_pro_navrh = body.meal_id
    jidlo_nenalezeno = False
    if body.meal_id and body.meal_id > 0:
        meal_r = await db.execute(
            select(
                Meal.default_portion_unit,
                Meal.default_portion_value,
                Meal.carbs_grams,
            ).where(Meal.id == body.meal_id, Meal.user_id == current_user.id)
        )
        meal_row = meal_r.fetchone()
        if meal_row is not None:
            catalog_portion_unit = meal_row.default_portion_unit
            catalog_portion_value = meal_row.default_portion_value
            catalog_carbs_grams = meal_row.carbs_grams
        else:
            jidlo_nenalezeno = True
            meal_id_pro_navrh = 0
            logger.warning(
                "suggest.meal_not_found",
                user_id=current_user.id,
                meal_id=body.meal_id,
            )

    generated_at = datetime.now(timezone.utc)
    result = await bolus_calculator_service.suggest_dose(
        db=db,
        user_id=current_user.id,
        meal_id=meal_id_pro_navrh,
        portions=body.portions,
        current_cgm=body.current_cgm,
        current_iob=body.current_iob,
        current_trend=body.current_trend,
        current_trend_rate=body.current_trend_rate,
        carbs_grams=body.carbs_grams,
        current_cgm_timestamp=body.current_cgm_timestamp,  # A1
        cgm_fresh=body.cgm_fresh,  # A1
        client_unsynced_iob=body.client_unsynced_iob,  # GB-001
        client_dose_count_5h=body.client_dose_count_5h,  # GB-001
        client_max_dose_ts=body.client_max_dose_ts,  # GB-001
        locale=locale,  # P-05
        # INCIDENT-PORTION: sémantika porce
        portion_unit=body.portion_unit,
        catalog_portion_unit=catalog_portion_unit,
        catalog_portion_value=catalog_portion_value,
        catalog_carbs_grams=catalog_carbs_grams,
        iob_parametry=_jen_parametry(iob_parametry),  # ⭐ B7
        # ⭐ OPR-1 bod 10: jen pro B+ nanečisto (⛔ do dávky nevstupuje).
        meal_event_local_uuid=body.meal_event_local_uuid,
    )
    result["generated_at"] = generated_at.isoformat()
    result["expires_at"] = (
        generated_at + bolus_calculator_service.BOLUS_SUGGESTION_TTL
    ).isoformat()
    # ⭐ U12 / K-U11-2: DK11 — říct, proč jídlo k návrhu není připojené.
    # Jen PŘIDÁNÍ na konec `warnings` + nové pole (starší APK ho ignoruje);
    # čísla ani existující pole se ⛔ nemění.
    result["meal_not_found"] = jidlo_nenalezeno
    if jidlo_nenalezeno:
        _w = result.get("warnings")
        if not isinstance(_w, list):
            _w = []
            result["warnings"] = _w
        _w.append(translator(locale)("bolus.meal_not_found.v1"))
    # ⭐ B9 (medicínský audit 2026-10): upozornění při korekci (N1–N3).
    # Počítá se AŽ PO návrhu a jen z jeho hotových hodnot ⇒ dávku ⛔ nemění.
    # Selhání upozornění nesmí shodit návrh dávky ⇒ prázdný seznam + log.
    try:
        result["upozorneni_korekce"] = await upozorneni_korekce.upozorneni_pro_navrh(
            db,
            user_id=current_user.id,
            navrh=result,
            cgm=body.current_cgm,
            rychlost=body.current_trend_rate,
            now=generated_at,
            locale=locale,
            timezone_name=getattr(profile, "timezone", None),
            vyloucit_klic=body.meal_event_local_uuid,
        )
    except Exception:  # noqa: BLE001 — upozornění je informativní
        logger.warning("upozorneni_korekce_failed", exc_info=True)
        result["upozorneni_korekce"] = []
    # ⭐ B6 (medicínský audit 2026-10, M-014): „Na pero" — zaokrouhlení
    # ZOBRAZENÍ na krok pera. Počítá se AŽ PO návrhu z jeho hotových hodnot
    # ⇒ `suggested_dose` ani předvyplněná dávka se ⛔ nemění (A13).
    # Selhání nesmí shodit návrh ⇒ `na_pero = None` + log.
    try:
        result["na_pero"] = na_pero.na_pero_pro_navrh(
            result,
            krok=body.pen_step_u,
            cgm=body.current_cgm,
            trend=body.current_trend,
            rychlost=body.current_trend_rate,
            locale=locale,
        )
    except Exception:  # noqa: BLE001 — řádek „Na pero" je informativní
        logger.warning("na_pero_failed", exc_info=True)
        result["na_pero"] = None
    # Uložit zobrazenou hodnotu (runbook B6 bod 5) — jen pro rozbory.
    _pen = na_pero.pen_dose_u_k_ulozeni(result.get("na_pero"))
    if _pen is not None and result.get("suggestion_id"):
        try:
            await db.execute(
                update(BolusSuggestion)
                .where(
                    BolusSuggestion.id == result["suggestion_id"],
                    BolusSuggestion.user_id == current_user.id,
                )
                .values(pen_dose_u=_pen)
            )
            await db.commit()
        except Exception:  # noqa: BLE001 — uložení je jen pro rozbory
            logger.warning("pen_dose_u_save_failed", exc_info=True)
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    # ⭐ U2-1 C (7. 10. 2026): PROČ se „Z historie" nenabízí — počty protokolů
    # jídla podle stavu (DK11). Počítá se AŽ PO návrhu (ten je už uložený
    # a commitnutý), jen čtením, mimo `meal_protocol_service`; ⛔ dávku,
    # návrh ani žádné existující pole nemění. Selhání ⇒ `None` (appka řekne
    # „důvod teď nevíme") + log; návrh se vrátí beze změny.
    try:
        result["historie_nabidka"] = await historie_nabidky.historie_nabidka(
            db,
            user_id=current_user.id,
            meal_id=meal_id_pro_navrh,  # U12: nenalezené jídlo ⇒ 0
            navrh=result,
            min_podani=bolus_calculator_service.MIDI_PREDVYBER_MIN_PODANI,
        )
    except Exception:  # noqa: BLE001 — pole je informativní
        logger.warning("historie_nabidka_failed", exc_info=True)
        result["historie_nabidka"] = None
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
    return result


@router.get(
    "/meal-history/{meal_id}",
    summary="M261: Historie protokolu pro jidlo (pro UI kartu)",
)
async def meal_history(
    meal_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    return await bolus_calculator_service.get_meal_history(db, current_user.id, meal_id)


@router.post(
    "/confirm",
    summary="M261: Potvrdit doporuceni s aktualni davkou",
)
async def confirm(
    body: ConfirmRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    iob_parametry=Depends(_iob_parametry_uzivatele),  # ⭐ B7
) -> dict:
    # 2026-08-25: priorita CGM zdroje z PROFILU (ne z requestu — klient si ji
    # nesmí zvolit sám). Ovlivní jen to, se kterými řádky glykémie revalidace
    # porovnává; výpočet dávky se tím nemění.
    prefs_r = await db.execute(
        select(UserProfile.data_source_preferences).where(
            UserProfile.user_id == current_user.id
        )
    )
    cgm_preference = cgm_source_priority.parse_preference(prefs_r.scalar())

    result = await bolus_calculator_service.confirm_suggestion(
        db=db,
        user_id=current_user.id,
        suggestion_id=body.suggestion_id,
        actual_dose=body.actual_dose,
        meal_event_id=body.meal_event_id,
        current_cgm=body.current_cgm,
        current_cgm_timestamp=body.current_cgm_timestamp,
        current_iob=body.current_iob,
        preference=cgm_preference,
        iob_parametry=_jen_parametry(iob_parametry),  # ⭐ B7
    )
    if result["status"] in {
        "expired", "inputs_changed", "revalidation_required"
    }:
        raise HTTPException(status_code=409, detail=result["status"])
    return result


class KorekceRequest(BaseModel):
    """⭐ B10: kalkulačka korekce bez jídla — stejné vstupy CGM / IOB / trend
    jako ``SuggestRequest`` (bez jídla, porce a sacharidů)."""
    current_cgm: float = Field(..., ge=1.0, le=30.0, allow_inf_nan=False)
    current_iob: float = Field(default=0.0, ge=0.0, le=50.0, allow_inf_nan=False)
    current_trend: str = Field(default="stable", max_length=20)
    # B17 (NOC-OTAZKY): mobil počítá stejnou funkcí jako kalkulačka k jídlu
    # (`_computeTrend`) ⇒ shoda s korekční částí `/suggest`.
    current_trend_rate: float = Field(default=0.0, allow_inf_nan=False)
    current_cgm_timestamp: Optional[AwareDatetime] = None
    cgm_fresh: Optional[bool] = None
    client_unsynced_iob: Optional[float] = Field(
        None, ge=0.0, le=50.0, allow_inf_nan=False
    )
    client_dose_count_5h: Optional[int] = Field(None, ge=0, le=1000)
    client_max_dose_ts: Optional[AwareDatetime] = None
    # B6: krok pera jen pro řádek „Na pero" (⛔ do výpočtu nevstupuje).
    pen_step_u: Optional[float] = Field(None, gt=0.0, le=5.0, allow_inf_nan=False)


@router.post(
    "/korekce",
    summary="B10: Kalkulačka korekce bez jídla",
    description=(
        "Stejný vzorec a pojistky jako korekční část návrhu k jídlu "
        "(sdílená funkce korekcni_cast): korekce z CGM, ISF a korekčního "
        "cíle, G9, − celý aktivní inzulin, G3/G4/G2/G5/G10/G_abs 30 U, "
        "upozornění 40 % TDD. Stará CGM / nejistý IOB / chybějící ISF ⇒ "
        "„nevím“ bez čísla. Podaná korekce se potvrzuje přes /confirm. "
        "Orientační — konzultujte s lékařem."
    ),
)
async def korekce(
    body: KorekceRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    iob_parametry=Depends(_iob_parametry_uzivatele),  # ⭐ B7
) -> dict:
    prof_r = await db.execute(
        select(UserProfile).where(UserProfile.user_id == current_user.id)
    )
    profile = prof_r.scalar_one_or_none()
    locale = resolve_locale(profile=profile, request=request)

    generated_at = datetime.now(timezone.utc)
    result = await bolus_calculator_service.korekce_dose(
        db,
        current_user.id,
        current_cgm=body.current_cgm,
        current_iob=body.current_iob,
        current_trend=body.current_trend,
        current_trend_rate=body.current_trend_rate,
        current_cgm_timestamp=body.current_cgm_timestamp,
        cgm_fresh=body.cgm_fresh,
        client_unsynced_iob=body.client_unsynced_iob,
        client_dose_count_5h=body.client_dose_count_5h,
        client_max_dose_ts=body.client_max_dose_ts,
        locale=locale,
        iob_parametry=_jen_parametry(iob_parametry),  # ⭐ B7
    )
    result["generated_at"] = generated_at.isoformat()
    result["expires_at"] = (
        generated_at + bolus_calculator_service.BOLUS_SUGGESTION_TTL
    ).isoformat()
    # B9: upozornění při korekci — z hotové odpovědi (dávku ⛔ nemění).
    try:
        result["upozorneni_korekce"] = await upozorneni_korekce.upozorneni_pro_navrh(
            db,
            user_id=current_user.id,
            navrh=result,
            cgm=body.current_cgm,
            rychlost=body.current_trend_rate,
            now=generated_at,
            locale=locale,
            timezone_name=getattr(profile, "timezone", None),
        )
    except Exception:  # noqa: BLE001 — upozornění je informativní
        logger.warning("korekce.upozorneni_failed", exc_info=True)
        result["upozorneni_korekce"] = []
    # B6: „Na pero" — jen ZOBRAZENÍ (⛔ `suggested_dose` se nemění).
    try:
        result["na_pero"] = na_pero.na_pero_pro_navrh(
            result,
            krok=body.pen_step_u,
            cgm=body.current_cgm,
            trend=body.current_trend,
            rychlost=body.current_trend_rate,
            locale=locale,
        )
    except Exception:  # noqa: BLE001
        logger.warning("korekce.na_pero_failed", exc_info=True)
        result["na_pero"] = None
    _pen = na_pero.pen_dose_u_k_ulozeni(result.get("na_pero"))
    if _pen is not None and result.get("suggestion_id"):
        try:
            await db.execute(
                update(BolusSuggestion)
                .where(
                    BolusSuggestion.id == result["suggestion_id"],
                    BolusSuggestion.user_id == current_user.id,
                )
                .values(pen_dose_u=_pen)
            )
            await db.commit()
        except Exception:  # noqa: BLE001 — uložení je jen pro rozbory
            logger.warning("korekce.pen_dose_u_save_failed", exc_info=True)
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    return result


class StropOdkrytRequest(BaseModel):
    """⭐ B2.1: „Ukázat spočtenou dávku (bez stropu)" — jen ID návrhu."""
    suggestion_id: int = Field(..., gt=0)


@router.post(
    "/strop-odkryt",
    summary="B2.1: Uživatel si odkryl dávku bez stropu aktivního inzulinu",
    description=(
        "Zapíše čas PRVNÍHO klepnutí na „Ukázat spočtenou dávku (bez stropu)“ "
        "(bolus_suggestions.strop_odkryt_at). Jen pro rozbory — dávku, návrh "
        "ani potvrzení nemění. Další klepnutí nic nepřepíšou."
    ),
)
async def strop_odkryt(
    body: StropOdkrytRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    result = await bolus_calculator_service.zaznamenat_odkryti_stropu(
        db, current_user.id, body.suggestion_id,
    )
    if result["status"] == "not_found":
        raise HTTPException(status_code=404, detail="not_found")
    return result


@router.post(
    "/backfill",
    summary="M262b: Zpetne vytvorit meal_protocols z historickych dat",
    description=(
        "Přestaví protokoly jídel za posledních N dní (max 365) a znovu je "
        "vyhodnotí. Celou historii bez stropu přestaví datový skript "
        "scripts/prestavba_historie_jidel.py (V2b-A2)."
    ),
)
async def backfill(
    days: int = Query(default=90, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    # AUDIT-FIX 2026-06 v2: jednorazova admin operace po nasazeni M261 →
    # vyzaduje is_admin (drive stacil bezny login). Ne-admin dostane 403.
    current_user=Depends(require_admin),
) -> dict:
    # ⭐ NEW17 (V2b-A2, Q4 A 🔁): napojeno na jednotný modul přestavby — dřív
    # `backfill_protocols` nechal staré vyhodnocení (outcome_evaluated se
    # neresetoval) a nové vyhodnocoval jen po 20 kusech. Strop 365 dní zůstává
    # (pro celou historii je skript).
    from datetime import timedelta

    from services.meal_protocol_rebuild import prestav_okno

    v = await prestav_okno(
        db, current_user.id,
        datetime.now(timezone.utc) - timedelta(days=days), None,
    )
    return {
        "status": "completed",
        "protocols_created": v.prestaveno,  # zachovaný klíč odpovědi
        "outcomes_evaluated": v.vyhodnoceno,
        "errors": v.chyb,
    }


@router.post(
    "/reevaluate-protocols",
    summary="M313d: Re-run outcome evaluation for pending/zombie protocols",
    description=(
        "Znovu vyhodnotí protokoly jídel podle pravidel C03 (≥ 70 % okna "
        "s reálným CGM a díra ≤ 30 min, jinak „nelze posoudit“). "
        "reset_all=true: všechny protokoly starší než 4 h; reset_null=true "
        "(výchozí): jen „nelze posoudit“ — ⛔ nevrací je do fronty."
    ),
)
async def reevaluate_protocols(
    reset_null: bool = Query(default=True, description="Znovu posoudit „nelze posoudit“ (success NULL, evaluated=true) — přímo, bez vrácení do fronty"),
    reset_all: bool = Query(default=False, description="Znovu vyhodnotit VŠECHNY protokoly podle pravidel C03"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # ⭐ V2b-Z (2026-09-25): napojeno na jednotný modul přestavby
    # (services/meal_protocol_rebuild.prehodnot_protokoly → V2b-A1
    # meal_protocol_service.vyhodnot_protokol). Dřív:
    #  * reset_all přepočítal `success` z ULOŽENÝCH metrik ⛔ bez kontroly
    #    pokrytí CGM (C03) a „zombie" vracel do fronty,
    #  * reset_null vracel „nelze posoudit" (success NULL, vyhodnoceno) zpět
    #    do fronty ⇒ zbytečně, vyšlo znovu totéž.
    # Klíče odpovědi zůstávají (reset / recalculated / reevaluated / mode).
    from services.meal_protocol_rebuild import prehodnot_protokoly
    from services.meal_protocol_service import (
        NELZE_POSOUDIT, NEUSPECH, USPECH, evaluate_pending_outcomes,
    )

    uid = current_user.id  # 🪤 rollback uvnitř by expiroval current_user
    v = None
    if reset_all or reset_null:
        v = await prehodnot_protokoly(db, uid, vse=reset_all)

    # Čekající (nevyhodnocené) protokoly — stejná cesta jako hodinová úloha.
    count = await evaluate_pending_outcomes(db, uid)
    return {
        "reset": v.resetovano if v else 0,
        "recalculated": v.prehodnoceno if v else 0,
        "reevaluated": count + (v.pocet(USPECH, NEUSPECH) if v else 0),
        "nelze_posoudit": v.pocet(NELZE_POSOUDIT) if v else 0,
        "mode": "smart_all" if reset_all else "null_only" if reset_null else "pending_only",
    }


# ⛔⛔ `GET /predict-hypo` SMAZÁN 16. 9. 2026 (AUD-05, rozhodnutí majitele)
#
# ## Proč pryč, a ⛔ ne opraven
#
# Endpoint **neměl v celém repu jediného volajícího** — ⛔ ani v `mobile/lib`,
# ⛔ ani v `garmin-widget/`. (🪤 Falešná stopa: `recommended_carbs_g` v mobilu
# existuje, ⛔ ale bere se z odpovědi `POST /suggest`, ⛔ ne odtud.)
# ⇒ ⭐ Dopad na pacienta byl nulový.
#
# 🔴 Zato matematika za ním byla klinicky nebezpečná:
# `services/hypo_prediction_service.py` (⛔ už neexistuje, smazána 23. 9. 2026 —
# viz blok níž) bral 30minutové okno ⛔ bez kontroly
# stáří nejnovějšího bodu a ⛔ bez filtru `is_deleted` / `is_calibration`,
# výsledek ⛔ neořezával (predikce mohla vyjít **záporně**) a ⭐ počítal z něj
# **gramy sacharidů** (až 40 g) i příznak `urgent`.
#
# ⭐⭐ A tohle je ta podstatná část: byla to **neopravená kopie chyby, která
# už jednou opravená byla**. Mobilní `hypo_prediction_alert.dart` dostal po
# incidentu **7. 9. 2026** (14 g doporučených při 10,0 mmol/L) podlahu
# `minPlausibleMmol = 2.2`, potlačení gramáže a druhou bránu „vysoká
# glykémie". Server je ta samá chyba ve větvi, na kterou se nedostalo.
#
# ⇒ Dokud tu ta routa ležela, hrozilo, že ji někdo (nebo Model C) zapojí —
# a dostane čísla, kvůli kterým si člověk vezme sacharidy, které nepotřebuje.
# ⭐⭐ PRAVIDLO: *Mrtvý kód s klinickými čísly ⛔ není neškodný — je to
# nabitá zbraň, která čeká na volajícího.*
#
# 🔴 OPRAVA NEPRAVDIVÉHO TEXTU 17. 9. 2026
# ------------------------------------------------------------------
# Tady stálo: *„Služba `services/hypo_prediction_service.py` ZŮSTÁVÁ
# (volá ji `tasks/risk_monitor.py`)"*. ⛔ **To není pravda.**
# `tasks/risk_monitor.py` počítá **Hypo Risk Score** (M153) — ⛔ jiné číslo,
# jiný vzorec, ⛔ `predict_hypo` nevolá. Ověřeno grepem přes celý `backend/`:
# jediné výskyty `predict_hypo` jsou její vlastní definice, tenhle komentář
# a test, který hlídá, že routa zůstala smazaná.
#
# ⇒ ⭐ Ta služba **byla** od 16. 9. mrtvý kód — smazáním routy ztratila
#   posledního volajícího.
#
# 🪤 **Jak tahle nepravda vznikla a proč je poučná:** psal jsem ji já při
# mazání routy, abych uklidnil sám sebe, že „služba nemizí". Znělo to
# rozumně (risk monitor ~ hypo ~ predikce), ⛔ ale nikdo to neověřil proti
# kódu. Pak si toho textu 17. 9. všiml backlog a zopakoval ho dál.
# ⭐⭐ PRAVIDLO: *Věta „volá to X" je tvrzení o KÓDU ⇒ patří k ní grep,
# ⛔ ne dojem.* A nepravda v komentáři se šíří dál než nepravda v kódu —
# kód aspoň někdo spustí.
#
# ⛔⛔ SLUŽBA `services/hypo_prediction_service.py` SMAZÁNA 23. 9. 2026
# ------------------------------------------------------------------
# Časová osa, ať se to za rok nemusí skládat z útržků:
#
# * **16. 9. 2026** — smazán endpoint `GET /predict-hypo` (AUD-05,
#   rozhodnutí majitele). Tehdy se k tomu napsalo, že *služba zůstává,
#   protože ji volá `tasks/risk_monitor.py`*.
# * **17. 9. 2026** — ⛔ **to nebyla pravda.** Ověřeno grepem: risk monitor
#   počítá Hypo Risk Score (M153), `predict_hypo` nevolá. Služba tedy
#   od 16. 9. neměla **žádného** volajícího.
# * **23. 9. 2026** — rozhodnutí majitele: *„pokud se to na serveru
#   nepoužívá, tak bych to smazal!"* ⇒ soubor je pryč, a s ním i test
#   `backend/tests/test_trend_3_proti_3_2026_09_23.py`, který ho testoval.
#
# ⭐⭐ PRAVIDLO, kvůli kterému to nešlo nechat ležet:
# *Mrtvý kód s klinickými čísly ⛔ není neškodný — je to nabitá zbraň,
# která čeká na volajícího.* Ta služba pořád uměla vyrobit zápornou
# predikci glykémie a z ní **gramy sacharidů** a příznak `urgent`.
# Stačilo, aby ji někdo (nebo Model C) zapojil — a člověk si vezme cukr,
# který nepotřebuje. Nikdo ji nevolal ⇒ nikdo ji ani neopravoval.
#
# ⭐ Kdyby se rozhraní **i služba** někdy hodily zpět, obojí je v historii
# gitu — ⭐ ale ⛔ **NE zkopírovat a zapojit.** Napřed opravit podle
# mobilního vzoru (`mobile/lib/core/services/hypo_prediction_alert.dart`):
#   1. podlaha zobrazitelnosti `minPlausibleMmol = 2.2` (dolní mez senzorů),
#   2. potlačení gramáže, když predikce není věrohodná,
#   3. druhá brána „vysoká glykémie" (⛔ nedoporučovat cukr při 10 mmol/L),
#   4. ⚠️ kontrola čerstvosti **per zdroj** — alarmová cesta záměrně
#      ignoruje preferenci zdroje a bere nejhorší predikci per senzor;
#      jednotná kontrola by tuhle ochranu tiše zrušila.
#
# 🛡️ Hlídá `backend/tests/test_predict_hypo_zustava_smazany_2026_09_16.py`
#    — od 23. 9. hlídá **routu i službu**.
