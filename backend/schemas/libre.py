"""Pydantic schémata pro LibreLinkUp (LLU) endpointy (mirror schemas/dexcom.py)."""
from typing import Optional

from pydantic import BaseModel, Field

# ⛔ SSRF 2026-08-28: `region` se používá jako HOST v URL, na kterou server volá,
# a navíc se ULOŽÍ do libre_connections → serverový poller by na ten host tloukl
# donekonečna (i s uživatelovými LLU přihlašovacími údaji v těle requestu).
# Bez patternu tam šlo poslat cokoliv (interní adresa, cloud metadata endpoint…).
#
# Allowlist tvarem: jen regionální hostitelé Abbottu `api-<region>.libreview.io`
# (+ holý `api.libreview.io`). Dexcom to má správně od začátku
# (schemas/dexcom.py: pattern="^(us|ous|jp)$") — tohle je ta samá pojistka.
# Enumerovat regiony napevno nejde: Abbott jich přidává (eu, eu2, de, fr, us,
# ap, au, jp, ca, la, ru…) a po loginu server posílá region redirect.
LLU_HOST_PATTERN = r"^api(-[a-z0-9]{1,8})?\.libreview\.io$"

# Abbott patientId je UUID; povolujeme obecně [A-Za-z0-9-] (jde do URL cesty).
LLU_PATIENT_ID_PATTERN = r"^[A-Za-z0-9-]{1,100}$"


class LibreConnectRequest(BaseModel):
    """Mobil (nebo seed skript) posílá po přihlášení k LibreLinkUp. Email+heslo =
    LibreView/LibreLinkUp účet. Region = LLU API host (default EU); po loginu se
    může změnit region redirectem — server si ho dorovná sám, klient nemusí řešit."""

    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=255)
    region: str = Field(
        default="api-eu.libreview.io",
        max_length=64,
        pattern=LLU_HOST_PATTERN,
        description="LLU API host — jen api[-<region>].libreview.io (anti-SSRF).",
    )
    # INT01 / Q16 B (25. 9. 2026): KOHO z LLU účtu sledovat. Nezadané + účet
    # sleduje víc lidí ⇒ 409 `LLU_MULTIPLE_PATIENTS` se seznamem, mobil se
    # zeptá a pošle connect znovu s tímhle polem. ⛔ Hodnota jde do URL cesty
    # (`/llu/connections/{patient_id}/graph`) ⇒ jen bezpečné znaky.
    patient_id: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=LLU_PATIENT_ID_PATTERN,
        description="LLU patientId zvoleného člověka (z 409 LLU_MULTIPLE_PATIENTS).",
    )


class LibrePatientOption(BaseModel):
    """Jedna položka seznamu lidí v 409/422 odpovědi (jen iniciály, ne jméno)."""

    patient_id: str
    initials: str


class LibreConnectResponse(BaseModel):
    connected: bool
    message: str


class LibreStatusResponse(BaseModel):
    connected: bool
    region: Optional[str] = None
    # "poslední tik" serverového polleru (ISO 8601, UTC) — kdy server naposledy
    # úspěšně synchronizoval z LLU.
    last_sync: Optional[str] = None
    # Sensor info (z DB, poller ho updatuje) — bez živého LLU volání.
    sensor_serial: Optional[str] = None
    sensor_activated_at: Optional[str] = None
    sensor_expires_at: Optional[str] = None
    # INT01 / Q16 B (25. 9. 2026) — ADITIVNÍ pole, starší APK je ignoruje.
    #   patient_id     = uložený sledovaný člověk (nikdy se nepřepíše jiným)
    #   patient_status = "ok" | "patient_missing" | "patient_selection_required"
    #                    | null (server to od restartu ještě neověřil, ~60 s)
    #   patients_count = kolik lidí LLU účet sleduje (null = nevím)
    patient_id: Optional[str] = None
    patient_status: Optional[str] = None
    patients_count: Optional[int] = None
