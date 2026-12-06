"""Rules compute the entitlement; retrieval supplies and cross-checks the clause text."""

from typing import Any

import structlog

from delay_copilot.graph.state import DiagnosisState
from delay_copilot.rights.entitlement_engine import decide
from delay_copilot.rights.facts import Facts
from delay_copilot.rights.retriever import Retriever
from delay_copilot.schemas.entitlement import Entitlement

log = structlog.get_logger()


def retrieval_query(facts: Facts, ent: Entitlement) -> str:
    if facts.event == "cancellation":
        return "flight cancelled passenger informed compensation refund or alternate flight"
    if facts.event == "denied_boarding":
        return "passenger denied boarding against their will compensation"
    if ent.kind == "cash":
        return "flight delay arrival three hours or more compensation amount"
    return "flight delay assistance meals refreshments hotel accommodation refund"


async def check_entitlement(state: DiagnosisState, retriever: Retriever | None) -> dict[str, Any]:
    facts = Facts.model_validate(state["facts"])
    _, ent = decide(facts)
    info: dict[str, Any] = {"used": False}
    if retriever is not None and ent.cited_clauses:
        try:
            if await retriever.count() > 0:
                query = retrieval_query(facts, ent)
                hits = await retriever.search(
                    query, mode="hybrid_rerank", k=8, jurisdiction=ent.jurisdiction
                )
                found = {(h.chunk.document, h.chunk.clause): h.chunk for h in hits}
                for ref in ent.cited_clauses:
                    chunk = found.get((ref.document, ref.clause))
                    if chunk:
                        ref.text = chunk.text  # the text that retrieval actually returned
                cited = [(r.document, r.clause) for r in ent.cited_clauses]
                info = {
                    "used": True,
                    "query": query,
                    "top": [h.chunk.key for h in hits],
                    "cited_in_top": sum(c in found for c in cited),
                    "cited_total": len(cited),
                }
        except Exception:
            log.exception("retrieval_failed_using_exact_lookup")
    return {"entitlement": ent.model_dump(mode="json"), "retrieval": info}
