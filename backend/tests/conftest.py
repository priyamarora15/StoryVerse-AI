import os
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.config import Settings
from app.database import Base, get_db
from app.llm.mock_provider import MockLLMProvider
from app.main import create_app
from app.seed import seed_default_stories
from app.services.turn_service import TurnService


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        llm_provider="mock",
        recent_message_window=6,
        summary_trigger_threshold=4,
        context_token_budget=3000,
    )


@pytest_asyncio.fixture
async def db_engine(tmp_path) -> AsyncGenerator[AsyncEngine, None]:
    test_url = os.environ.get("TEST_DATABASE_URL")
    if not test_url:
        db_file = tmp_path / "test_storyverse.db"
        test_url = f"sqlite+aiosqlite:///{db_file}"

    if test_url.startswith("sqlite"):
        engine = create_async_engine(test_url, echo=False, future=True)
    else:
        engine = create_async_engine(test_url, echo=False, future=True, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(
    db_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    factory = async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with factory() as db:
        await seed_default_stories(db)
    return factory


@pytest_asyncio.fixture
async def db(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session


@pytest.fixture
def mock_provider() -> MockLLMProvider:
    return MockLLMProvider(chunk_size=12, chunk_delay_s=0.0)


@pytest.fixture
def turn_service(
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
    mock_provider: MockLLMProvider,
) -> TurnService:
    return TurnService(
        session_factory=session_factory,
        settings=test_settings,
        provider=mock_provider,
    )


@pytest_asyncio.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
    turn_service: TurnService,
) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()
    app.state.session_factory = session_factory
    app.state.turn_service = turn_service

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
