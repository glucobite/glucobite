from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets
import threading

from app.api_client import BackendCredentials


@dataclass
class SessionRecord:
    credentials: BackendCredentials
    csrf_token: str
    created_at: datetime
    touched_at: datetime
    validated_at: datetime


class InMemorySessionStore:
    """Server-side store; only its random key crosses the browser boundary."""

    def __init__(self, idle_seconds: int, absolute_seconds: int) -> None:
        self._idle = timedelta(seconds=idle_seconds)
        self._absolute = timedelta(seconds=absolute_seconds)
        self._records: dict[str, SessionRecord] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def create(self, credentials: BackendCredentials) -> tuple[str, SessionRecord]:
        now = self._now()
        session_id = secrets.token_urlsafe(32)
        record = SessionRecord(
            credentials=credentials,
            csrf_token=secrets.token_urlsafe(32),
            created_at=now,
            touched_at=now,
            validated_at=now,
        )
        with self._lock:
            self._records[session_id] = record
        return session_id, record

    def get(self, session_id: str | None) -> SessionRecord | None:
        if not session_id:
            return None
        now = self._now()
        with self._lock:
            record = self._records.get(session_id)
            if record is None:
                return None
            if now - record.created_at > self._absolute or now - record.touched_at > self._idle:
                self._records.pop(session_id, None)
                return None
            record.touched_at = now
            return record

    def rotate_access_token(
        self, session_id: str | None, access_token: str
    ) -> SessionRecord | None:
        """AUD8-016: nahrad access token v ulozene session novym (po refreshi).

        Refresh cookie zustava (backend ji nerotuje). `validated_at` se posune,
        takze dalsi obnova prijde zase az za access_refresh_after_seconds.
        Vraci None, kdyz session mezitim zanikla → volajici musi vyzvat
        k reloginu, ne pokracovat.
        """
        if not session_id or not access_token:
            return None
        with self._lock:
            record = self._records.get(session_id)
            if record is None:
                return None
            record.credentials = BackendCredentials(
                access_token=access_token,
                refresh_cookie=record.credentials.refresh_cookie,
            )
            record.validated_at = self._now()
            return record

    def destroy(self, session_id: str | None) -> None:
        if not session_id:
            return
        with self._lock:
            record = self._records.pop(session_id, None)
        if record is not None:
            # Drop references promptly. Never serialize SessionRecord.
            record.credentials = BackendCredentials("", None)


def constant_time_equal(left: str, right: str) -> bool:
    return secrets.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
