"""Pydantic schémata pro Dexcom Share endpointy."""
from typing import Optional

from pydantic import BaseModel, Field


class DexcomConnectRequest(BaseModel):
    """Mobil posílá po přihlášení k Dexcomu. Username = Dexcom účet (email/telefon
    /uživatelské jméno), heslo = heslo k Dexcom účtu. Region 'ous' = EU/mimo USA."""

    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=255)
    region: str = Field(default="ous", pattern="^(us|ous|jp)$")


class DexcomConnectResponse(BaseModel):
    connected: bool
    message: str


class DexcomStatusResponse(BaseModel):
    connected: bool
    region: Optional[str] = None
    last_sync: Optional[str] = None
