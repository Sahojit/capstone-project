"""Print the frozen EvidenceSnapshot for one flight, building it twice to check the hash.

Usage: python -m delay_copilot.graph.snapshot_cli AA295 2024-01-07
"""

import asyncio
import sys

import httpx

from delay_copilot.config import get_settings
from delay_copilot.db.repo import SqlCache
from delay_copilot.db.session import make_engine, make_sessions
from delay_copilot.graph.nodes.freeze_snapshot import freeze_snapshot
from delay_copilot.graph.nodes.gather_evidence import gather_evidence
from delay_copilot.graph.nodes.resolve_flight import resolve_flight
from delay_copilot.graph.state import DiagnosisState
from delay_copilot.main import make_provider
from delay_copilot.schemas.evidence import EvidenceSnapshot
from delay_copilot.tools.airport_wx import AirportWeather


async def build(flight_no: str, day: str) -> EvidenceSnapshot:
    cfg = get_settings()
    async with httpx.AsyncClient(timeout=60, headers={"User-Agent": "delay-copilot"}) as client:
        engine = make_engine(cfg.database_url)
        cache = SqlCache(make_sessions(engine))
        provider = make_provider(cfg, client, cache)
        weather = AirportWeather(client, cache)
        state: DiagnosisState = {"flight_no": flight_no, "date": day}
        state.update(await resolve_flight(state, provider))  # type: ignore[typeddict-item]
        state.update(
            await gather_evidence(state, provider, weather, cfg.max_prev_leg_hops)  # type: ignore[typeddict-item]
        )
        frozen = await freeze_snapshot(state)
        await engine.dispose()
    return EvidenceSnapshot.model_validate(frozen["snapshot"])


async def main(flight_no: str, day: str) -> None:
    first = await build(flight_no, day)
    second = await build(flight_no, day)
    print(first.model_dump_json(indent=2))
    print(f"run 1 hash: {first.snapshot_hash}\nrun 2 hash: {second.snapshot_hash}")
    print("stable" if first.snapshot_hash == second.snapshot_hash else "UNSTABLE")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
