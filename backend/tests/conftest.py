import os
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncEngine
from sqlalchemy import text
from sqlalchemy.engine import make_url
from app.db.session import Base
from app.api.deps import get_db
from app.main import app
from app.core.config import postgres_url, settings
from app.core.request_guard import ip_limiter


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"

@pytest.fixture(autouse=True)
def fresh_rate_limits():
    ip_limiter.storage.reset()


async def _init_engine() -> AsyncEngine:
    """Connects to PostgreSQL test DB. Fails loudly if Postgres is unavailable."""
    url = make_url(os.getenv("TEST_DATABASE_URL") or postgres_url(test=True))
    if (not url.database or not url.database.endswith("_test")
            or url.database == make_url(settings.DATABASE_URL).database):
        raise RuntimeError("Tests require a separate disposable *_test database")
    return create_async_engine(url, echo=False)


@pytest_asyncio.fixture(scope="function")
async def test_db(tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.routers.snapshots.STORAGE_DIR", str(tmp_path))
    engine = await _init_engine()
    async_session = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with async_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    yield async_session

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
