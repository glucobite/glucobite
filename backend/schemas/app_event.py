from typing import Optional

from pydantic import AwareDatetime, BaseModel, Field


class AppEventItem(BaseModel):
    """Single app event in a batch request (F4 catch-all logger)."""

    event_type: str = Field(min_length=1, max_length=60)
    event_ts: AwareDatetime
    payload: Optional[dict] = None
    idempotency_key: str = Field(min_length=1, max_length=64)


class AppEventsBatchCreate(BaseModel):
    """Batch of app events (max 500 per request) — stejný vzor jako glucose."""

    events: list[AppEventItem] = Field(min_length=1, max_length=500)


class RejectedItem(BaseModel):
    index: int
    reason: str


class AppEventsBatchResponse(BaseModel):
    accepted_count: int
    duplicate_count: int
    rejected_items: list[RejectedItem] = []


class AppEventRead(BaseModel):
    id: int
    event_type: str
    event_ts: AwareDatetime
    payload: Optional[dict] = None
    idempotency_key: str
    created_at: AwareDatetime

    model_config = {"from_attributes": True}


class AppEventsCursorResponse(BaseModel):
    """Cursor-based paginated response for app events (mirror glucose)."""

    items: list[AppEventRead]
    next_cursor: Optional[str] = None
    server_time: AwareDatetime
