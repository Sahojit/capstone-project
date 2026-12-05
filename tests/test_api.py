import json

from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver

from delay_copilot.db.repo import MemoryRepo
from delay_copilot.graph.build import build_graph
from delay_copilot.main import create_app
from tests.conftest import FakeLlm, answer
from tests.test_graph import services


async def test_diagnose_is_202_then_poll_and_stream() -> None:
    app = create_app(use_lifespan=False)
    app.state.repo = MemoryRepo()
    llm = FakeLlm(answer("LATE_AIRCRAFT"), answer("WEATHER"))
    app.state.graph = build_graph(services(llm), InMemorySaver())
    app.state.callbacks = []
    app.state.health_checks = {}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        accepted = await client.post(
            "/v1/diagnose", json={"flight_no": "AA 100", "date": "2024-01-12"}
        )
        assert accepted.status_code == 202
        url = accepted.json()["status_url"]
        body = (await client.get(url)).json()
        stream = (await client.get(f"{url}/stream")).text
        missing = await client.get("/v1/diagnose/nope")
        health = await client.get("/v1/healthz")
    assert body["status"] == "done", body
    assert body["result"]["root_cause"] == "WEATHER"
    events = [json.loads(x[6:]) for x in stream.splitlines() if x.startswith("data: ")]
    assert [e["node"] for e in events[:-1]][:2] == ["resolve_flight", "gather_evidence"]
    assert events[-1]["status"] == "done"
    assert missing.status_code == 404 and health.json()["status"] == "ok"
