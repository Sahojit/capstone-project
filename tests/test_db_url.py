from delay_copilot.config import Settings
from delay_copilot.db.session import asyncpg_url

HOSTED = "postgresql://u:p@db.example.test/app?sslmode=require&channel_binding=require"


def test_hosted_connection_string_works_for_both_drivers() -> None:
    assert asyncpg_url(HOSTED) == "postgresql+asyncpg://u:p@db.example.test/app?ssl=require"
    settings = Settings(_env_file=None, database_url=HOSTED)  # type: ignore[call-arg]
    assert settings.psycopg_url == HOSTED
