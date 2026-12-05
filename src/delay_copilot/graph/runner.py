"""Drive one diagnosis through the graph, resuming from its checkpoint if one exists."""

import time
from typing import Any

import structlog

from delay_copilot.db.repo import Repo

log = structlog.get_logger()


async def run_diagnosis(
    graph: Any, repo: Repo, diagnosis_id: str, callbacks: list[Any] | None = None
) -> None:
    record = await repo.get(diagnosis_id)
    if record is None or record.status in ("done", "failed"):
        return
    config: dict[str, Any] = {
        "configurable": {"thread_id": diagnosis_id},
        "callbacks": callbacks or [],
        "run_name": f"diagnose {record.flight_no}",
    }
    try:
        await repo.update(diagnosis_id, status="running")
        saved = await graph.aget_state(config)
        resume = bool(saved.values)
        initial = (
            None
            if resume
            else {
                "diagnosis_id": diagnosis_id,
                "flight_no": record.flight_no,
                "date": record.flight_date,
                "passenger": record.passenger,
            }
        )
        if resume:
            log.info("resuming_from_checkpoint", diagnosis_id=diagnosis_id, next=saved.next)
        started = time.perf_counter()
        async for update in graph.astream(
            initial, config, stream_mode="updates", durability="sync"
        ):
            for node in update:
                elapsed = round((time.perf_counter() - started) * 1000)
                started = time.perf_counter()
                log.info("node_completed", diagnosis_id=diagnosis_id, node=node, ms=elapsed)
                await repo.add_event(diagnosis_id, {"node": node, "duration_ms": elapsed})
        final = (await graph.aget_state(config)).values
        await repo.update(
            diagnosis_id,
            status="done",
            result=final.get("diagnosis"),
            entitlement=final.get("entitlement"),
            claim=final.get("claim"),
            snapshot=final.get("snapshot"),
        )
    except Exception as exc:
        log.exception("diagnosis_failed", diagnosis_id=diagnosis_id)
        await repo.update(diagnosis_id, status="failed", error=f"{type(exc).__name__}: {exc}")
