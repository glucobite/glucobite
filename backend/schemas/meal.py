from typing import Literal, Optional

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
# T2-B / T1-34: přísná pravidla importu (sdílí je i POST /meals/import).
from schemas import meal_catalog as catalog_rules

#: T2-B (migrace 0095): povolený původ položky katalogu. NULL = neznámý.
MealSource = Literal["manual", "import", "barcode", "food_db"]


class MealCreate(FiniteFloatModel):
    name: str = Field(min_length=2, max_length=255)
    key: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9_]+$")
    category_id: Optional[int] = Field(None, gt=0)
    default_portion_unit: str = Field(default="porce", min_length=1, max_length=50)
    default_portion_value: float = Field(default=1.0, ge=0.01, le=2000)
    notes: Optional[str] = Field(None, max_length=1000)
    aliases: list[str] = Field(default_factory=list)
    # D2 (2026-07): tvrdý strop je jen absolutní sanity limit (2000 g) — skutečný
    # per-user strop (default 500 g) vynucuje MealService dle user_profiles.carbs_max_g.
    # FOOD02 (V4-F1, audit 2026-09-23): `ge=0` — 0 g (káva bez cukru, voda) je
    # ZNÁMÁ hodnota, ⛔ ne chyba. Dřív `gt=0` ⇒ 422 ⇒ položka se na server
    # nikdy nedostala a mobil ji posílal pořád dokola. None = „nevím" (DK11).
    # NaN/Inf odmítá FiniteFloatModel. Výpočet dávky: katalogových 0 g bere
    # suggest stejně jako None (`_is_finite_positive`, jen informativní kontrola).
    carbs_grams: Optional[float] = Field(None, ge=0, le=2000)  # M281: volitelne
    # ── T2-B (2026-09-29, migrace 0095, O4a A) — ADITIVNÍ, volitelné ────────
    # Hodnoty NA VÝCHOZÍ PORCI jako carbs_grams. Vynechané / null = „nevím"
    # (DK11), ⛔ nikdy 0. Staré APK je neposílá ⇒ chování beze změny.
    # ⛔ Do výpočtu dávky nevstupují.
    kcal: Optional[float] = Field(None, ge=0, le=catalog_rules.KCAL_MAX)
    protein_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    fat_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    fiber_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    #: Kolik gramů váží výchozí porce (u ks/porce). None = nevím.
    portion_grams: Optional[float] = Field(
        None, gt=0, le=catalog_rules.PORTION_GRAMS_MAX
    )
    #: Původ položky; None = neuvedeno (staré APK).
    source: Optional[MealSource] = None

    @field_validator("name", "default_portion_unit", mode="before")
    @classmethod
    def no_whitespace_only(cls, v: str) -> str:
        if v and not v.strip():
            raise ValueError("Hodnota nesmí obsahovat pouze mezery")
        return v.strip() if v else v

    @model_validator(mode="after")
    def import_rules(self) -> "MealCreate":
        """T1-34: položka označená ``source='import'`` musí projít TÝMIŽ
        přísnými pravidly jako ``POST /meals/import`` (validace i na běžné
        cestě zakládání jídel — telefon může importovat lokálně a poslat
        položky přes sync). Ostatní zdroje se chovají jako dřív."""
        if self.source != "import":
            return self
        _name, err = catalog_rules.clean_name(self.name)
        if err is None:
            err = catalog_rules.check_values(
                portion=self.default_portion_value,
                unit=self.default_portion_unit.strip().lower(),
                portion_grams=self.portion_grams,
                carbs_g=self.carbs_grams,
                kcal=self.kcal,
                protein_g=self.protein_g,
                fat_g=self.fat_g,
                fiber_g=self.fiber_g,
            )
        if err is not None:
            raise ValueError(f"{err.message} [{err.code}]")
        return self


class MealUpdate(FiniteFloatModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    category_id: Optional[int] = Field(None, gt=0)
    default_portion_unit: Optional[str] = Field(None, min_length=1, max_length=50)
    default_portion_value: Optional[float] = Field(None, ge=0.01, le=2000)
    notes: Optional[str] = Field(None, max_length=1000)
    is_favorite: Optional[bool] = None
    is_active: Optional[bool] = None
    # D2: viz MealCreate — per-user strop řeší MealService, tady jen sanity limit.
    # FOOD02 (V4-F1): `ge=0` jako v MealCreate.
    # V2b-7 / O67 (V5-Z2): vynechané pole = beze změny, VÝSLOVNÉ null = „nevím"
    # (rozlišuje `MealService.update` přes `model_fields_set`).
    carbs_grams: Optional[float] = Field(None, ge=0, le=2000)  # M281
    # T2-B (migrace 0095): stejná sémantika jako carbs_grams — vynechané pole
    # = beze změny, VÝSLOVNÉ null = „nevím" (MealService.update přes
    # model_fields_set). Staré APK pole nezná ⇒ makra nikdy nesmaže.
    kcal: Optional[float] = Field(None, ge=0, le=catalog_rules.KCAL_MAX)
    protein_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    fat_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    fiber_g: Optional[float] = Field(None, ge=0, le=catalog_rules.MACRO_MAX)
    portion_grams: Optional[float] = Field(
        None, gt=0, le=catalog_rules.PORTION_GRAMS_MAX
    )
    #: U5-1 (12. 10. 2026, rozhodnutí majitele 2): VÝSLOVNÉ potvrzení člověkem.
    #: Telefon pošle ``"manual"``, když uživatel makroživiny položky navržené AI
    #: vědomě potvrdil nebo upravil ⇒ ``source`` ``ai`` → ``manual`` (štítek AI
    #: zmizí na všech zařízeních přes pull). U jiného původu (import, barcode…)
    #: se ⛔ nic nemění. Vynechané = beze změny ⇒ oblíbená, fotka, název ani
    #: staré APK štítek ⛔ neshodí. Jiná hodnota (i ``ai``) = 422.
    source: Optional[Literal["manual"]] = None


#: U5-1: hodnoty ``meals.source`` (sloupec String(20) bez CHECK, migrace 0095).
#: ``ai`` vzniká JEN přes ``POST /meals/import?source=ai`` (přísná validace
#: importu) — ``MealSource`` (POST /meals) ho schválně nepovoluje.
MEAL_SOURCE_AI = "ai"
MEAL_SOURCE_MANUAL = "manual"


class SecondRiseDeclarationUpdate(BaseModel):
    """Ruční zadání pizza efektu u jídla (2026-08-07).

    ⛔ Schválně tu NENÍ pole pro počet jednotek druhé dávky. Jednotky smí
    pocházet jen z naměřených protokolů — kalkulačka je klinické
    jádro projektu a ručně zadaný příznak nesmí měnit výši dávky.
    Rozbor: ``services/delayed_absorption.py``.
    """

    #: ``None`` = „beru zpět, ať rozhoduje měření"; ``False`` = „tohle jídlo
    #: druhý vzestup NEMÁ" (vědomé popření, ne prázdno).
    has_second_rise: Optional[bool] = None
    #: Za jak dlouho po jídle. Meze = services/delayed_absorption.DECLARED_DELAY_*.
    delay_min: Optional[int] = Field(None, ge=20, le=300)
    #: ``True`` = „viděl jsem, co appka naměřila, a zůstávám u svého".
    #: Umlčí opakované hlášení rozporu, dokud se MĚŘENÍ nezmění.
    acknowledge_measurement: bool = False


class MealRead(BaseModel):
    id: int
    key: str
    name: str
    name_normalized: str
    category_id: Optional[int]
    category_snapshot: Optional[str]
    default_portion_unit: str
    default_portion_value: float
    notes: Optional[str]
    carbs_grams: Optional[float]  # M281
    # T2-B (migrace 0095): ADITIVNÍ — staré APK neznámé klíče ignoruje.
    # None = nevím (DK11), ⛔ ne 0.
    kcal: Optional[float] = None
    protein_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    portion_grams: Optional[float] = None
    source: Optional[str] = None
    # 2026-09-23: fotka položky katalogu (migrace 0087), stejně jako u
    # MealEventRead. Jen PŘÍZNAK „má fotku" — obsah se stahuje přes
    # GET /api/v1/meals/{id}/photo (user-scoped). None = bez fotky.
    photo_path: Optional[str] = None
    is_favorite: bool
    is_active: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}
