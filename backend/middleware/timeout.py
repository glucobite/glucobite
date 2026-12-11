"""Timeout protection for public report endpoints (S-02).

The ASGI middleware is ready for application-wide registration, while
``public_report_timeout`` is also used directly by ``report_html``.  The direct
guard makes the public endpoint safe before the integration agent registers the
middleware in ``main.py`` (which is outside this task's file boundary).
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from starlette.responses import JSONResponse


def _timeout_seconds() -> float:
    # 2026-07-11: default 30 -> 240 s. 90denni report realne generuje >120 s
    # (viz backlog REP1); 30 s strop ho vzdy utnul na 504 "Report generation
    # timed out". 240 s < nginx proxy_read_timeout (300 s) i mobil receiveTimeout
    # (300 s), takze server vrati cistou hlasku drive nez ho utne proxy. Repeat
    # load je rychly (GB-024 cache). Env REPORT_REQUEST_TIMEOUT_SECONDS to prebije.
    raw = os.getenv("REPORT_REQUEST_TIMEOUT_SECONDS", "240")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = 240.0
    return min(max(value, 1.0), 300.0)


REPORT_REQUEST_TIMEOUT_SECONDS = _timeout_seconds()


def is_public_report_path(path: str) -> bool:
    """Match /report/{token} and its /pdf child, but not /api report APIs."""
    parts = path.strip("/").split("/")
    return len(parts) in (2, 3) and parts[0] == "report" and bool(parts[1]) and (
        len(parts) == 2 or parts[2] == "pdf"
    )


class ReportTimeoutError(TimeoutError):
    """Raised when the direct public-report timeout expires."""


@asynccontextmanager
async def public_report_timeout(seconds: float | None = None):
    """Cancel report work when the configured deadline is exceeded."""
    try:
        async with asyncio.timeout(
            REPORT_REQUEST_TIMEOUT_SECONDS if seconds is None else seconds
        ):
            yield
    except TimeoutError as exc:
        raise ReportTimeoutError from exc


class PublicReportTimeoutMiddleware:
    """Pure ASGI timeout middleware scoped to public report GET/HEAD requests."""

    def __init__(self, app, timeout_seconds: float | None = None):
        self.app = app
        self.timeout_seconds = (
            REPORT_REQUEST_TIMEOUT_SECONDS
            if timeout_seconds is None else float(timeout_seconds)
        )

    async def __call__(self, scope, receive, send):
        if (
            scope.get("type") != "http"
            or scope.get("method") not in {"GET", "HEAD"}
            or not is_public_report_path(scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracked_send(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await asyncio.wait_for(
                self.app(scope, receive, tracked_send),
                timeout=self.timeout_seconds,
            )
        except TimeoutError:
            # Report endpoints build the body before response start.  The guard
            # is defensive in case that changes: never attempt a second start.
            if response_started:
                return
            response = JSONResponse(
                {"detail": "Report generation timed out. Please try again."},
                status_code=504,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)


# Conventional aliases for the integration in main.py.
ReportTimeoutMiddleware = PublicReportTimeoutMiddleware
TimeoutMiddleware = PublicReportTimeoutMiddleware
