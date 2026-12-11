from pydantic import AwareDatetime, BaseModel


class AppSettingsUpdate(BaseModel):
    """PUT /app-settings body — celý lokální cluster nastavení (JSON objekt).

    Mobil pushne kompletní settings blob; server ho upsertne pod current usera.
    """

    settings: dict


class AppSettingsRead(BaseModel):
    """GET /app-settings — aktuální uložený cluster + kdy naposledy zapsán."""

    settings: dict
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}
