"""F9 Darování dat — API kontrakt pro mobil (spec §7).

⭐ Sdílený kontrakt s agentem C (mobil): změna jen přes koordinátora.
⭐ DK11: pole, které server nezná, je ``None`` (⛔ nikdy 0 / prázdný řetězec
místo „nevíme"); kde je to podstatné, jde vedle ``reason_code``.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

#: Povolené intervaly (dny) — denně / týdně / měsíčně.
POVOLENE_INTERVALY: tuple[int, ...] = (1, 7, 30)


class ConsentStateOut(BaseModel):
    granted: bool
    version: Optional[int] = None


class IdentityOut(BaseModel):
    exists: bool
    donor_id_short: Optional[str] = None
    revocation_code_shown: bool = False


class DonationSettingsOut(BaseModel):
    enabled: bool = False
    categories: dict[str, bool] = Field(default_factory=dict)
    interval_days: int = 1
    next_due_at: Optional[datetime] = None
    last_package_at: Optional[datetime] = None
    last_reason_code: Optional[str] = None
    adult_confirmed_at: Optional[datetime] = None
    #: F9-S (aditivní): dobrovolný kontakt (jen při opt-in) a sdílení rodiny.
    contact_email: Optional[str] = None
    contact_opt_in: bool = False
    share_household: bool = False


class RecipientOut(BaseModel):
    label: str
    fingerprint_short: str


class CategoryCatalogItem(BaseModel):
    key: str
    default: bool
    risk: Literal["low", "medium", "high"]
    #: ❔ ``None`` = nevíme (např. chyba dotazu) — ⛔ ne „žádná data".
    has_data: Optional[bool] = None
    #: ⭐ Jádro = povinné (majitel 23. 10. 2026) — v UI zamčený přepínač.
    required: bool = False


class PackageOut(BaseModel):
    id: int
    donation_id: str
    kind: Literal["data", "revocation"]
    status: str
    reason_code: Optional[str] = None
    trigger: Optional[str] = None
    created_at: Optional[datetime] = None
    ready_at: Optional[datetime] = None
    #: Období POSUNUTÉ (jak ho uvidí příjemce) — ⛔ skutečné datum do appky nejde.
    period_shifted: Optional[dict[str, Optional[str]]] = None
    counts: Optional[dict[str, int]] = None
    size_bytes: Optional[int] = None
    sha256_short: Optional[str] = None
    downloaded_at: Optional[datetime] = None
    #: F9-S (aditivní): kdy balíček přijala schránka; poslední chyba odeslání (kód).
    sent_at: Optional[datetime] = None
    send_error: Optional[str] = None


class DonationStatus(BaseModel):
    available: bool
    reason_code: str
    enabled: bool = False
    consent: ConsentStateOut
    identity: IdentityOut
    settings: DonationSettingsOut
    last_package: Optional[PackageOut] = None
    next_due_at: Optional[datetime] = None
    recipients: list[RecipientOut] = Field(default_factory=list)
    recipients_overridden_by_env: bool = False
    format_version: str
    categories_catalog: list[CategoryCatalogItem] = Field(default_factory=list)
    #: F9-S (aditivní, 1.47.0): je nastavená přijímací schránka
    #: (``DONATION_DROPBOX_URL``)? ``False`` ⇒ tlačítko „Odeslat“ se neukáže.
    dropbox_configured: bool = False
    #: Kdy schránka naposledy přijala datový balíček (``None`` = nikdy / nevíme).
    last_sent_at: Optional[datetime] = None
    #: Kdy nejdřív proběhne další automatické odeslání (``None`` = neproběhne:
    #: vypnuto, bez souhlasu nebo bez schránky — důvod je v ``reason_code``).
    next_send_after: Optional[datetime] = None


def _over_interval(v: Optional[int]) -> Optional[int]:
    if v is not None and v not in POVOLENE_INTERVALY:
        raise ValueError(f"interval_days musí být jedno z {POVOLENE_INTERVALY}")
    return v


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _over_email(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return ""  # prázdné = smazat
    if len(v) > 254 or not _EMAIL.match(v):
        raise ValueError("contact_email není platný e-mail (max 254 znaků)")
    return v


class DonationSettingsIn(BaseModel):
    categories: dict[str, bool]
    #: ⭐ F9-S (25. 10.): výchozí 1 den — server posílá 1× denně.
    interval_days: int = 1
    #: F9-S (aditivní, ⭐ ``None`` = beze změny — starší APK pole neposílá):
    #: dobrovolný e-mail do balíčku (jen při ``contact_opt_in=true``;
    #: ``contact_opt_in=false`` e-mail smaže) a sdílení ``household_id``.
    contact_email: Optional[str] = Field(default=None, max_length=320)
    contact_opt_in: Optional[bool] = None
    share_household: Optional[bool] = None

    _iv = field_validator("interval_days")(_over_interval)
    _em = field_validator("contact_email")(_over_email)


class DonationPreviewIn(BaseModel):
    categories: Optional[dict[str, bool]] = None
    interval_days: Optional[int] = None

    _iv = field_validator("interval_days")(_over_interval)


class DonationPreviewOut(BaseModel):
    counts: dict[str, int]
    period: dict[str, Optional[str]]
    removed: list[str]
    preview_text: str
    sample_window_days: int = 1


class DonationEnableIn(BaseModel):
    categories: dict[str, bool]
    interval_days: int = 1
    adult_and_own_data: bool
    consent_version: str

    _iv = field_validator("interval_days")(_over_interval)


class DonationEnableOut(BaseModel):
    enabled: bool
    donor_id: str
    #: ⭐ Ukáže se JEN 1× (při prvním zapnutí identity); jinak ``None``.
    revocation_code: Optional[str] = None
    revocation_code_already_shown: bool
    next_due_at: Optional[datetime] = None


class DonationRevokeIn(BaseModel):
    confirm: bool


class DonationRevokeOut(BaseModel):
    revoked: bool
    deleted_packages: int
    revocation_package: Optional[PackageOut] = None
    #: DK11: proč odvolací balíček nevznikl (např. ``no_recipients``).
    reason_code_if_null: Optional[str] = None
    donor_id: Optional[str] = None
    revocation_code: Optional[str] = None


# ───────────────────────────────────────── F9-S přijímací schránka (1.47.0) ──

class DonationSendOut(BaseModel):
    status: Literal["sent", "already_sent"]
    sent_at: Optional[datetime] = None


class RevocationSentOut(BaseModel):
    status: Literal["sent", "already_sent"]
    sent_at: Optional[datetime] = None


class DonationRevocationSendOut(BaseModel):
    #: ``None`` = odvolací zpráva nejde vyrobit (důvod v ``reason_code_if_null``).
    revocation: Optional[RevocationSentOut] = None
    reason_code_if_null: Optional[str] = None
    #: Odeslané datové balíčky, které schránka smazala (ještě nevyzvednuté).
    drops_deleted: int = 0
    #: Schránka je nezná (už vyzvednuté výzkumem, nebo smazané dřív) — DK11:
    #: ty se smažou jen u výzkumu podle odvolací zprávy.
    drops_not_found: int = 0
    #: Smazání se nepovedlo (síť / chyba schránky) — zkusí se při dalším volání.
    drops_failed: int = 0


class DonationDocumentOut(BaseModel):
    id: str
    title: str
    body_markdown: str


class DonationDocumentsOut(BaseModel):
    #: ``approved`` = schválené (od 1. 12. 2026); ``draft`` = NÁVRH; ``unavailable`` = soubor chybí.
    status: Literal["draft", "approved", "unavailable"]
    version: Optional[str] = None
    lang: str
    documents: list[DonationDocumentOut] = Field(default_factory=list)
    reason_code: Optional[str] = None
