import asyncio
import time
from collections.abc import Awaitable, Callable


class TokenBucket:
    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if per_minute <= 0:
            raise ValueError("per_minute must be positive")
        self.capacity = float(per_minute)
        self.rate = per_minute / 60
        self.tokens = self.capacity
        self.clock, self.sleep = clock, sleep
        self.updated = clock()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = self.clock()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await self.sleep((1 - self.tokens) / self.rate)


class TokenWindow:
    """Keeps a rolling 60 s token total under a tokens-per-minute limit (Groq free tier: 8000)."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if per_minute <= 0:
            raise ValueError("per_minute must be positive")
        self.limit, self.clock, self.sleep = per_minute, clock, sleep
        self.events: list[tuple[float, int]] = []
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: int) -> None:
        tokens = min(tokens, self.limit)  # a single oversized request still goes through alone
        async with self._lock:
            while True:
                now = self.clock()
                self.events = [(t, n) for t, n in self.events if now - t < 60]
                used = sum(n for _, n in self.events)
                if used + tokens <= self.limit:
                    self.events.append((now, tokens))
                    return
                oldest = self.events[0][0]
                await self.sleep(max(0.5, 60 - (now - oldest)))
