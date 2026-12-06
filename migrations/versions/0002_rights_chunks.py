"""rights chunks: clause-level corpus with a full-text column and an embedding"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "rights_chunks",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("doc_id", sa.Text, nullable=False),
        sa.Column("jurisdiction", sa.Text, nullable=False),
        sa.Column("document", sa.Text, nullable=False),
        sa.Column("revision", sa.Text, nullable=False),
        sa.Column("clause", sa.Text, nullable=False),
        sa.Column("section", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "tsv",
            sa.dialects.postgresql.TSVECTOR,
            sa.Computed(
                "to_tsvector('english', clause || ' ' || section || ' ' || text)", persisted=True
            ),
        ),
    )
    op.create_index("ix_rights_chunks_tsv", "rights_chunks", ["tsv"], postgresql_using="gin")
    op.create_index(
        "ix_rights_chunks_embedding",
        "rights_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index("ix_rights_chunks_jurisdiction", "rights_chunks", ["jurisdiction"])


def downgrade() -> None:
    op.drop_table("rights_chunks")
