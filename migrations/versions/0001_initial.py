"""initial: tool cache and diagnoses"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "tool_cache",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("fetched_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "diagnoses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("flight_no", sa.String(12), nullable=False),
        sa.Column("flight_date", sa.String(10), nullable=False),
        sa.Column("passenger", JSONB, nullable=False),
        sa.Column("events", JSONB, nullable=False),
        sa.Column("snapshot", JSONB),
        sa.Column("result", JSONB),
        sa.Column("entitlement", JSONB),
        sa.Column("claim", JSONB),
        sa.Column("error", sa.Text),
        sa.Column(
            "created_utc", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_diagnoses_status", "diagnoses", ["status"])


def downgrade() -> None:
    op.drop_table("diagnoses")
    op.drop_table("tool_cache")
