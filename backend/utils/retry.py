import asyncio
import functools
from collections.abc import Callable
from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)


def with_retry(max_attempts: int = 3, backoff: float = 1.0) -> Callable:
    """
    Async retry decorator with exponential backoff.

    Intended for best-effort outbound work. After max_attempts the last
    exception is re-raised so fire_and_forget can log it without crashing
    the request path.

    ⚠️ 2026-09-17: momentálně NIKDO nevolá. Jediní dva uživatelé byli odchozí
    integrace do Home Assistantu a InfluxDB — ty byly smazány (viz
    docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md).
    ⭐ Ponecháno vědomě: je to obecný pomocník bez slibu vůči uživateli, na
    rozdíl od mrtvých polí v Nastavení, která smazána byla.
    ⛔ Nemazat bez rozmyslu, ⛔ ale ani nepředpokládat, že je vyzkoušený provozem.

    Usage:
        @with_retry(max_attempts=3, backoff=1.0)
        async def push_somewhere(event) -> None: ...
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Exception | None = None
            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    if attempt < max_attempts - 1:
                        wait = backoff * (2**attempt)
                        logger.warning(
                            "retry.attempt",
                            func=func.__name__,
                            attempt=attempt + 1,
                            max_attempts=max_attempts,
                            wait_s=wait,
                            error=str(exc),
                        )
                        await asyncio.sleep(wait)
            logger.error(
                "retry.exhausted",
                func=func.__name__,
                max_attempts=max_attempts,
                error=str(last_exc),
            )
            raise last_exc  # type: ignore[misc]

        return wrapper

    return decorator
