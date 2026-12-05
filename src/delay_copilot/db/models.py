from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ToolCache(Base):
    __tablename__ = "tool_cache"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    payload: Mapped[Any] = mapped_column(JSONB)
    fetched_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DiagnosisRecord(Base):
    __tablename__ = "diagnoses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    flight_no: Mapped[str] = mapped_column(String(12))
    flight_date: Mapped[str] = mapped_column(String(10))
    passenger: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    events: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    entitlement: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    claim: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
