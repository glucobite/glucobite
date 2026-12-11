from typing import Optional

from pydantic import AwareDatetime, BaseModel, Field


class MealCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    icon: Optional[str] = Field(None, max_length=50)
    sort_order: int = Field(default=0, ge=0)


class MealCategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    color: Optional[str] = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    icon: Optional[str] = Field(None, max_length=50)
    sort_order: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None


class MealCategoryRead(BaseModel):
    id: int
    name: str
    name_normalized: str
    color: Optional[str]
    icon: Optional[str]
    sort_order: int
    is_active: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}
