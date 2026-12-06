import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import redis.asyncio as redis
import structlog
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from prometheus_fastapi_instrumentator import Instrumentator
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text

from delay_copilot.api import routes_backtest, routes_claims, routes_diagnose, routes_health
from delay_copilot.config import DATA_DIR, PACKAGE_DIR, Settings, get_settings
from delay_copilot.db.repo import SqlCache, SqlRepo
from delay_copilot.db.session import make_engine, make_sessions
from delay_copilot.graph.build import Services, build_graph
from delay_copilot.graph.runner import run_diagnosis
from delay_copilot.llm.client import LiteLlm
from delay_copilot.rights.retriever import Embedder, Reranker, Retriever
from delay_copilot.tools.airport_wx import AirportWeather
from delay_copilot.tools.bts_replay import BtsReplay
from delay_copilot.tools.cache import Cache
from delay_copilot.tools.flight_status import AeroDataBox
from delay_copilot.tools.prev_leg import FlightProvider

STATIC_DIR = PACKAGE_DIR.parents[1] / "static"


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    )


def make_provider(cfg: Settings, client: httpx.AsyncClient, cache: Cache) -> FlightProvider:
    if cfg.flight_provider == "bts":
        return BtsReplay(DATA_DIR / "bts")
    return AeroDataBox(client, cache, cfg.aerodatabox_api_key, cfg.aerodatabox_host)


def tracing_callbacks(cfg: Settings) -> list[Any]:
    if not (cfg.langfuse_public_key and cfg.langfuse_secret_key):
        return []
    from langfuse import Langfuse
    from langfuse.langchain import CallbackHandler

    Langfuse(
        public_key=cfg.langfuse_public_key,
        secret_key=cfg.langfuse_secret_key,
        host=cfg.langfuse_host,
    )
    return [CallbackHandler(public_key=cfg.langfuse_public_key)]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg = get_settings()
    engine = make_engine(cfg.database_url)
    sessions = make_sessions(engine)
    pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
        cfg.psycopg_url,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
        open=False,
    )
    await pool.open()
    redis_client = redis.from_url(cfg.redis_url, socket_connect_timeout=1)
    client = httpx.AsyncClient(timeout=30, headers={"User-Agent": "delay-copilot"})
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()

    cache = SqlCache(sessions)
    llm = LiteLlm(cfg)
    retriever = Retriever(sessions, Embedder(cfg.embed_model), Reranker(cfg.rerank_model))
    services = Services(
        cfg, make_provider(cfg, client, cache), AirportWeather(client, cache), llm, retriever
    )
    app.state.llm, app.state.settings = llm, cfg
    app.state.repo = SqlRepo(sessions)
    app.state.graph = build_graph(services, checkpointer)
    app.state.callbacks = tracing_callbacks(cfg)

    async def ping_db() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def ping_redis() -> None:
        await redis_client.execute_command("PING")

    app.state.health_checks = {"postgres": ping_db, "redis": ping_redis}

    # Anything interrupted by a restart continues from its last checkpoint.
    resumed = [
        asyncio.create_task(
            run_diagnosis(app.state.graph, app.state.repo, diagnosis_id, app.state.callbacks)
        )
        for diagnosis_id in await app.state.repo.unfinished()
    ]
    try:
        yield
    finally:
        for task in resumed:
            task.cancel()
        await client.aclose()
        await redis_client.aclose()
        await pool.close()
        await engine.dispose()


def create_app(use_lifespan: bool = True) -> FastAPI:
    configure_logging()
    app = FastAPI(title="Delay Copilot", lifespan=lifespan if use_lifespan else None)
    for module in (routes_diagnose, routes_claims, routes_backtest, routes_health):
        app.include_router(module.router)
    if STATIC_DIR.exists():
        app.mount("/demo", StaticFiles(directory=STATIC_DIR, html=True), name="demo")
    Instrumentator().instrument(app).expose(app, include_in_schema=False)
    return app
