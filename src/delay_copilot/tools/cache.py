"""Tool-response cache and the one HTTP path every tool goes through."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception, stop_after_attempt


@dataclass(frozen=True)
class Cached:
    payload: Any
    fetched_utc: datetime


class Cache(Protocol):
    async def get(self, key: str) -> Cached | None: ...
    async def put(self, key: str, value: Cached, ttl: timedelta) -> None: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[Cached, datetime]] = {}

    async def get(self, key: str) -> Cached | None:
        hit = self._data.get(key)
        return hit[0] if hit and hit[1] > datetime.now(UTC) else None

    async def put(self, key: str, value: Cached, ttl: timedelta) -> None:
        self._data[key] = (value, datetime.now(UTC) + ttl)


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code == 429 or exc.response.status_code >= 500
    return isinstance(exc, httpx.TransportError)


def retry_after_seconds(exc: BaseException | None, attempt: int) -> float:
    if isinstance(exc, httpx.HTTPStatusError):
        header = exc.response.headers.get("retry-after")
        if header:
            try:
                return max(0.0, float(header))
            except ValueError:
                when = parsedate_to_datetime(header)
                return max(0.0, (when - datetime.now(UTC)).total_seconds())
    return float(min(2**attempt, 30))


def _wait(state: RetryCallState) -> float:
    exc = state.outcome.exception() if state.outcome else None
    return retry_after_seconds(exc, state.attempt_number)


async def cached_get(
    client: httpx.AsyncClient,
    cache: Cache,
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    ttl: timedelta,
    decode: Callable[[httpx.Response], Any] = lambda r: r.json(),
    sleep: Callable[[float], Any] = asyncio.sleep,
) -> Cached:
    request_url = str(httpx.URL(url, params=params))
    if hit := await cache.get(request_url):
        return hit
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(4),
        retry=retry_if_exception(_retryable),
        wait=_wait,
        sleep=sleep,
        reraise=True,
    ):
        with attempt:
            response = await client.get(request_url, headers=headers)
            if response.status_code == 204:
                payload: Any = []
            else:
                response.raise_for_status()
                payload = decode(response)
    value = Cached(payload, datetime.now(UTC).replace(microsecond=0))
    await cache.put(request_url, value, ttl)
    return value
