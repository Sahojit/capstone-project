"""Chunk the corpus, embed it and load it into rights_chunks (idempotent).

Usage: python -m delay_copilot.rights.ingest
"""

import asyncio

from sqlalchemy import text

from delay_copilot.config import get_settings
from delay_copilot.db.session import make_engine, make_sessions
from delay_copilot.rights.chunker import read_corpus
from delay_copilot.rights.retriever import Embedder, index_text


async def main() -> None:
    settings = get_settings()
    chunks = read_corpus()
    print(f"{len(chunks)} clause chunks; embedding with {settings.embed_model}")
    vectors = Embedder(settings.embed_model).embed_passages([index_text(c) for c in chunks])
    engine = make_engine(settings.database_url)
    sessions = make_sessions(engine)
    async with sessions.begin() as session:
        await session.execute(text("DELETE FROM rights_chunks"))
        for chunk, vector in zip(chunks, vectors, strict=True):
            await session.execute(
                text(
                    "INSERT INTO rights_chunks (key, doc_id, jurisdiction, document, revision, "
                    "clause, section, text, embedding) VALUES (:key, :doc_id, :jurisdiction, "
                    ":document, :revision, :clause, :section, :text, CAST(:embedding AS vector))"
                ),
                {
                    "key": chunk.key,
                    "doc_id": chunk.doc_id,
                    "jurisdiction": chunk.jurisdiction,
                    "document": chunk.document,
                    "revision": chunk.revision,
                    "clause": chunk.clause,
                    "section": chunk.section,
                    "text": chunk.text,
                    "embedding": "[" + ",".join(f"{x:.6f}" for x in vector) + "]",
                },
            )
    await engine.dispose()
    print("loaded", len(chunks))


if __name__ == "__main__":
    asyncio.run(main())
