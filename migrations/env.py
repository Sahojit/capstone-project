import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from delay_copilot.config import get_settings
from delay_copilot.db.models import Base
from delay_copilot.db.session import make_engine


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    engine = make_engine(get_settings().database_url)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


asyncio.run(main())
