from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db import create_engine, create_session_factory
from app.models import Base, Resource, ResourceType, User


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    """Fresh in-memory SQLite database per test, schema built from the models."""
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with create_session_factory(engine)() as session:
        yield session


@pytest.fixture
async def alice(session: AsyncSession) -> User:
    user = User(okta_id="00u-alice", email="alice@example.com", display_name="Alice")
    session.add(user)
    await session.commit()
    return user


@pytest.fixture
async def bob(session: AsyncSession) -> User:
    user = User(okta_id="00u-bob", email="bob@example.com", display_name="Bob", is_approver=True)
    session.add(user)
    await session.commit()
    return user


@pytest.fixture
async def expense_app(session: AsyncSession) -> Resource:
    resource = Resource(okta_id="0oa-expense", type=ResourceType.APP, name="Expense App")
    session.add(resource)
    await session.commit()
    return resource
