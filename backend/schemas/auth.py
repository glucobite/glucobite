from pydantic import BaseModel, Field, field_validator
import re

class LoginRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@]+@[^@]+\.[^@]+$", v):
            raise ValueError("Invalid email address")
        return v

class RegisterRequest(BaseModel):
    email: str = Field(min_length=3)
    # Sílu hesla vynucuje utils.password_policy v AuthService.register (min 8 +
    # blocklist); tady jen horní strop kvůli bcrypt/DoS.
    password: str = Field(min_length=1, max_length=128)
    # Z OS klienta pro default profil (fallback Europe/Prague / cs downstream).
    locale: str | None = Field(default=None, max_length=10)
    timezone: str | None = Field(default=None, max_length=64)
    # Studijní režim (invite-only): jednorázový zvací kód od admina. Ve veřejném
    # režimu se ignoruje; ve `study_mode` je povinný (jinak 403).
    invite_code: str | None = Field(default=None, max_length=64)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@]+@[^@]+\.[^@]+$", v):
            raise ValueError("Invalid email address")
        return v


class StudyInviteCreateRequest(BaseModel):
    """Admin vytvoří zvací kód pro studijního účastníka."""
    note: str | None = Field(default=None, max_length=120)
    ttl_days: int | None = Field(default=None, ge=1, le=365)


class StudyInviteCreateResponse(BaseModel):
    """Plaintext kód se vrací JEDNOU (admin ho bezpečně předá účastníkovi)."""
    code: str
    note: str | None = None
    expires_at: str | None = None


class StudyInviteItem(BaseModel):
    id: int
    note: str | None = None
    used: bool
    used_at: str | None = None
    expires_at: str | None = None
    created_at: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # ⭐ U9 (16. 10. 2026): do kdy platí refresh token (ISO 8601 UTC). ADITIVNÍ
    # pole — starší mobil ho ignoruje; nový podle něj předem varuje
    # („přihlášení vyprší za X dní"). `None` = server to neví (nevymýšlet).
    refresh_expires_at: str | None = None

class UserRead(BaseModel):
    id: int
    email: str
    username: str
    is_active: bool
    is_admin: bool
    # ⭐ R2-2 (29. 10. 2026, aditivní, DK11): je adresa ověřená? (⛔ nic neblokuje)
    email_verified: bool = False
    model_config = {"from_attributes": True}
