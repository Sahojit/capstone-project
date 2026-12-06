from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).parent
DATA_DIR = PACKAGE_DIR / "backtest" / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Model identity is configuration only (design decision 10). No defaults on purpose.
    litellm_classify_model: str = ""
    litellm_draft_model: str = ""
    groq_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"

    flight_provider: Literal["aerodatabox", "bts"] = "aerodatabox"
    aerodatabox_api_key: str = ""
    aerodatabox_host: str = "aerodatabox.p.rapidapi.com"

    database_url: str = "postgresql+asyncpg://delay:delay@localhost:5432/delay_copilot"
    redis_url: str = "redis://localhost:6379/0"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "http://localhost:3000"

    llm_temperature: float = 0.0
    llm_seed: int = 42
    max_prev_leg_hops: int = 3
    groq_rpm_limit: int = 30
    groq_tpm_limit: int = 8000  # Groq free tier; raise it on a paid plan

    embed_model: str = "BAAI/bge-small-en-v1.5"
    rerank_model: str = "BAAI/bge-reranker-base"

    @property
    def psycopg_url(self) -> str:
        return self.database_url.replace("+asyncpg", "")


@lru_cache
def get_settings() -> Settings:
    return Settings()
