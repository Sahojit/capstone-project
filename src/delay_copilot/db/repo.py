"""Persistence behind a small interface so tests run without Postgres."""

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from delay_copilot.db.models import DiagnosisRecord, ToolCache
from delay_copilot.tools.cache import Cached


class Repo(Protocol):
    async def create(self, record: DiagnosisRecord) -> None: ...
    async def get(self, diagnosis_id: str) -> DiagnosisRecord | None: ...
    async def update(self, diagnosis_id: str, **fields: Any) -> None: ...
    async def add_event(self, diagnosis_id: str, event: dict[str, Any]) -> None: ...
    async def unfinished(self) -> list[str]: ...


class MemoryRepo:
    def __init__(self) -> None:
        self.records: dict[str, DiagnosisRecord] = {}

    async def create(self, record: DiagnosisRecord) -> None:
        self.records[record.id] = record

    async def get(self, diagnosis_id: str) -> DiagnosisRecord | None:
        return self.records.get(diagnosis_id)

    async def update(self, diagnosis_id: str, **fields: Any) -> None:
        for key, value in fields.items():
            setattr(self.records[diagnosis_id], key, value)

    async def add_event(self, diagnosis_id: str, event: dict[str, Any]) -> None:
        record = self.records[diagnosis_id]
        record.events = [*(record.events or []), event]

    async def unfinished(self) -> list[str]:
        return [r.id for r in self.records.values() if r.status in ("pending", "running")]


class SqlRepo:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def create(self, record: DiagnosisRecord) -> None:
        async with self.sessions.begin() as session:
            session.add(record)

    async def get(self, diagnosis_id: str) -> DiagnosisRecord | None:
        async with self.sessions() as session:
            return await session.get(DiagnosisRecord, diagnosis_id)

    async def update(self, diagnosis_id: str, **fields: Any) -> None:
        async with self.sessions.begin() as session:
            record = await session.get_one(DiagnosisRecord, diagnosis_id)
            for key, value in fields.items():
                setattr(record, key, value)

    async def add_event(self, diagnosis_id: str, event: dict[str, Any]) -> None:
        async with self.sessions.begin() as session:
            record = await session.get_one(DiagnosisRecord, diagnosis_id)
            record.events = [*record.events, event]

    async def unfinished(self) -> list[str]:
        async with self.sessions() as session:
            query = select(DiagnosisRecord.id).where(
                DiagnosisRecord.status.in_(["pending", "running"])
            )
            return list(await session.scalars(query))


class SqlCache:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def get(self, key: str) -> Cached | None:
        async with self.sessions() as session:
            row = await session.get(ToolCache, key)
        if row is None or row.expires_utc <= datetime.now(UTC):
            return None
        return Cached(row.payload["v"], row.fetched_utc.astimezone(UTC))

    async def put(self, key: str, value: Cached, ttl: timedelta) -> None:
        values = {
            "payload": {"v": value.payload},
            "fetched_utc": value.fetched_utc,
            "expires_utc": datetime.now(UTC) + ttl,
        }
        statement = insert(ToolCache).values(key=key, **values)
        async with self.sessions.begin() as session:
            await session.execute(
                statement.on_conflict_do_update(index_elements=["key"], set_=values)
            )
