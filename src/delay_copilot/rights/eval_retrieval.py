"""Retrieval ablation: recall@k and MRR for dense, sparse, hybrid and hybrid+rerank.

Usage: python -m delay_copilot.rights.eval_retrieval
"""

import asyncio
import importlib.util
import json
import time
from typing import Any

from delay_copilot.config import PACKAGE_DIR, get_settings
from delay_copilot.db.session import make_engine, make_sessions
from delay_copilot.rights.chunker import corpus
from delay_copilot.rights.retriever import Embedder, Mode, Reranker, Retriever

QUERIES_PATH = PACKAGE_DIR.parents[1] / "tests" / "golden" / "retrieval_queries.py"
REPORT_PATH = PACKAGE_DIR / "rights" / "retrieval_report.json"
KS = (1, 3, 5, 10)
MODES: list[Mode] = ["dense", "sparse", "hybrid", "hybrid_rerank"]


def load_queries() -> list[dict[str, Any]]:
    spec = importlib.util.spec_from_file_location("retrieval_queries", QUERIES_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    queries: list[dict[str, Any]] = module.QUERIES
    return queries


async def main() -> None:
    settings = get_settings()
    queries = load_queries()
    index = corpus()
    missing = [g for q in queries for g in q["gold"] if g not in index]
    if missing:
        raise SystemExit(f"gold keys not in corpus: {missing}")
    engine = make_engine(settings.database_url)
    retriever = Retriever(
        make_sessions(engine), Embedder(settings.embed_model), Reranker(settings.rerank_model)
    )
    report: dict[str, Any] = {"queries": len(queries), "chunks": len(index), "modes": {}}
    for mode in MODES:
        await retriever.search("warm up", mode=mode, k=1)  # load models before timing
        hits_at = dict.fromkeys(KS, 0)
        reciprocal, misses, started = 0.0, [], time.perf_counter()
        for q in queries:
            results = await retriever.search(str(q["q"]), mode=mode, k=max(KS))
            keys = [h.chunk.key for h in results]
            ranks = [keys.index(g) + 1 for g in q["gold"] if g in keys]
            best = min(ranks) if ranks else None
            for k in KS:
                hits_at[k] += best is not None and best <= k
            reciprocal += 1 / best if best else 0
            if best is None or best > 5:
                misses.append({"q": q["q"], "gold": q["gold"], "top3": keys[:3]})
        n = len(queries)
        report["modes"][mode] = {
            **{f"recall@{k}": round(hits_at[k] / n, 3) for k in KS},
            "mrr": round(reciprocal / n, 3),
            "ms_per_query": round((time.perf_counter() - started) * 1000 / n),
            "missed_at_5": misses,
        }
        print(mode, {k: v for k, v in report["modes"][mode].items() if k != "missed_at_5"})
    await engine.dispose()
    REPORT_PATH.write_text(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
