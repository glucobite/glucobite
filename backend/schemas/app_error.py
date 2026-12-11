"""Schémata diagnostické telemetrie chyb (``app_error_log``, migrace 0065).

⚠️ **KONTRAKT PROTI PHI.** Tvar požadavku je záměrně chudý a STRUKTURÁLNĚ
neumožňuje poslat klinická data:

  * žádné volné číselné pole (glykémie / dávka / sacharidy jsou čísla —
    jediná čísla, která schéma přijímá, jsou ``http_status`` a
    ``occurrence_count``, obě s tvrdým rozsahem),
  * ``detail`` je ``dict[str, str]`` s **allowlistem klíčů** (message / stack /
    response_excerpt / context) — cokoli jiného service vrstva zahodí,
  * všechna textová pole mají tvrdý ``max_length``.

Sanitizaci (redakci) a normalizaci dělá ``services/app_error_service`` —
schéma je jen první síto, ne poslední.
"""
from typing import Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from schemas.app_event import RejectedItem  # sdílený tvar odmítnuté položky


class AppErrorDeviceContext(BaseModel):
    """Kontext ZAŘÍZENÍ — jeden na celou dávku (ne na každou chybu).

    PROČ NA DÁVCE A NE U ZÁZNAMU: model telefonu, výrobce a verze systému jsou
    pro celé zařízení stejné; u záznamu by se jen opakovaly (a klient navíc
    opakování téže chyby slučuje do ``occurrence_count``, takže by to nafouklo
    payload bez jediné nové informace). Server hodnoty rozkopíruje do řádků,
    aby se podle nich dalo agregovat v SQL.

    ⛔ **ŽÁDNÝ IDENTIFIKÁTOR.** Povolené jsou jen KATEGORICKÉ údaje, které sdílí
    desetitisíce telefonů (``samsung SM-S911B``, ``Android 15 (SDK 35)``,
    ``1.0.0+1``). Sem NESMÍ přibýt ``android_id``, IMEI, sériové číslo,
    ``identifierForVendor`` ani hostname telefonu (na Androidu je to jméno
    zadané uživatelem, tedy identifikátor OSOBY).

    Pojistka je strukturální: model má **pevný seznam polí** a
    ``extra="ignore"`` — cokoli navíc se zahodí JEŠTĚ PŘED service vrstvou.
    (Vědomě ``ignore`` a ne ``forbid``: budoucí klient nesmí kvůli jednomu poli
    navíc dostat 422 a zacyklit se na dávce, kterou nikdy neodešle.)

    📜 SHODA S TEXTEM SOUHLASU: účel ``analytics_diagnostics`` slibuje „verze
    aplikace, verze systému, model telefonu". Tenhle výčet je přesně to — a
    rozšířit ho (locale, RAM, velikost displeje, zdroj instalace…) nejde bez
    NOVÉ revize textu souhlasu (``consent_texts.json`` → ``version`` + migrace),
    protože změna textu bez bumpu verze tiše rozbije ``text_hash`` u už
    udělených souhlasů. Hlídá to
    ``tests/test_consent_analytics_diagnostics_2026_08.py``.
    """

    model_config = ConfigDict(extra="ignore")

    # "1.0.0+1" — verze aplikace VČETNĚ build čísla.
    app_version: Optional[str] = Field(default=None, max_length=30)
    # "android" / "ios"
    platform: Optional[str] = Field(default=None, max_length=16)
    # "Android 15 (SDK 35)" — čitelná verze systému.
    os_version: Optional[str] = Field(default=None, max_length=60)
    # 35 — strojově porovnatelná verze Androidu („od Androidu 15" = sdk >= 35).
    os_sdk: Optional[int] = Field(default=None, ge=1, le=999)
    # "samsung" (malými písmeny — grupovací klíč).
    device_manufacturer: Optional[str] = Field(default=None, max_length=40)
    # "samsung SM-S911B" — výrobce + model, protože samotný kód modelu je
    # nečitelný a v dohledu by nikomu nic neřekl.
    device_model: Optional[str] = Field(default=None, max_length=60)


class AppErrorItem(BaseModel):
    """Jedna chyba v dávce."""

    occurred_at: AwareDatetime
    source: str = Field(min_length=1, max_length=24)
    severity: str = Field(default="error", max_length=10)
    error_kind: str = Field(min_length=1, max_length=200)
    error_code: Optional[str] = Field(default=None, max_length=60)

    http_status: Optional[int] = Field(default=None, ge=100, le=599)
    http_method: Optional[str] = Field(default=None, max_length=8)
    endpoint: Optional[str] = Field(default=None, max_length=300)

    screen: Optional[str] = Field(default=None, max_length=60)

    app_version: str = Field(default="unknown", max_length=30)
    platform: str = Field(default="unknown", max_length=16)
    os_version: Optional[str] = Field(default=None, max_length=60)
    device_model: Optional[str] = Field(default=None, max_length=60)

    occurrence_count: int = Field(default=1, ge=1, le=10000)

    # Volný text — allowlist klíčů + redakce v service vrstvě, pak Fernet.
    detail: Optional[dict[str, str]] = None

    idempotency_key: str = Field(min_length=1, max_length=64)


class AppErrorsBatchCreate(BaseModel):
    """Dávka chyb. Strop 200/req (menší než app-events: položky jsou tlustší
    o stack trace a chodí v návalech po výpadku sítě)."""

    errors: list[AppErrorItem] = Field(min_length=1, max_length=200)
    # Kontext zařízení pro celou dávku. Volitelný: starší klient ho neposílá
    # (a ten nový ho nepošle, když ho nezjistí) — pak zůstanou sloupce prázdné.
    device: Optional[AppErrorDeviceContext] = None


class AppErrorsBatchResponse(BaseModel):
    accepted_count: int
    duplicate_count: int
    rejected_items: list[RejectedItem] = []


class AppErrorGroup(BaseModel):
    """Jedna skupina v agregaci „co se nejčastěji rozbíjí"."""

    key: str
    count: int
    events: int
    first_seen: AwareDatetime
    last_seen: AwareDatetime
    sample_kind: Optional[str] = None
    sample_endpoint: Optional[str] = None
    sample_http_status: Optional[int] = None
    sample_screen: Optional[str] = None
    # „Na jakém telefonu / v jaké verzi to bylo vidět" — vzorek skupiny.
    sample_device_model: Optional[str] = None
    sample_app_version: Optional[str] = None
    # Kolika RŮZNÝCH modelů telefonu se skupina týká. 1 = „jen na jednom
    # zařízení" (typicky chyba konkrétního telefonu), víc = plošný problém.
    # Je to počet MODELŮ, ne lidí — žádná kohortní veličina.
    device_variants: int = 0


class AppErrorsSummaryResponse(BaseModel):
    days: int
    group_by: str
    total_events: int
    total_rows: int
    groups: list[AppErrorGroup]
    generated_at: AwareDatetime


class AppErrorRead(BaseModel):
    """Jeden řádek pro ruční čtení (detail dešifrovaný až v routeru)."""

    id: int
    occurred_at: AwareDatetime
    source: str
    severity: str
    error_kind: str
    error_code: Optional[str] = None
    http_status: Optional[int] = None
    http_method: Optional[str] = None
    endpoint: Optional[str] = None
    screen: Optional[str] = None
    app_version: str
    platform: str
    os_version: Optional[str] = None
    os_sdk: Optional[int] = None
    device_manufacturer: Optional[str] = None
    device_model: Optional[str] = None
    fingerprint: str
    occurrence_count: int
    detail: Optional[dict] = None
    created_at: AwareDatetime

    model_config = {"from_attributes": True}


class AppErrorsListResponse(BaseModel):
    items: list[AppErrorRead]
    server_time: AwareDatetime
