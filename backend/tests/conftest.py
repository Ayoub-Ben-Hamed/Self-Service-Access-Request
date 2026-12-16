import socket
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.db import create_engine, create_session_factory
from app.main import create_app
from app.models import Base, Resource, ResourceType, User

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "test"}
_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """Automated tests never reach Okta or any other host (CLAUDE.md). Name resolution for
    anything but localhost fails, so an unmocked HTTP call breaks the test loudly. Live
    tests (`-m live`) are exempt."""
    if request.node.get_closest_marker("live"):
        return

    def guarded(host, *args, **kwargs):
        if isinstance(host, bytes):
            host = host.decode()
        if host not in _LOCAL_HOSTS:
            raise OSError(f"Network access to {host!r} is blocked in tests")
        return _real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)


@pytest.fixture(autouse=True)
def isolated_env(request, monkeypatch):
    """Tests build their own Settings; variables exported by the shell or CI (placeholder
    Okta values, for example) must not change them. Live tests keep the real environment."""
    if request.node.get_closest_marker("live"):
        return
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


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
async def carol(session: AsyncSession) -> User:
    user = User(okta_id="00u-carol", email="carol@example.com", display_name="Carol")
    session.add(user)
    await session.commit()
    return user


@pytest.fixture
async def dave(session: AsyncSession) -> User:
    """A second approver, for separation-of-duties cases."""
    user = User(okta_id="00u-dave", email="dave@example.com", display_name="Dave", is_approver=True)
    session.add(user)
    await session.commit()
    return user


@pytest.fixture
async def expense_app(session: AsyncSession) -> Resource:
    resource = Resource(okta_id="0oa-expense", type=ResourceType.APP, name="Expense App")
    session.add(resource)
    await session.commit()
    return resource


@pytest.fixture
async def finance_group(session: AsyncSession) -> Resource:
    resource = Resource(okta_id="00g-finance", type=ResourceType.GROUP, name="Finance Readers")
    session.add(resource)
    await session.commit()
    return resource


@pytest.fixture
async def legacy_app(session: AsyncSession) -> Resource:
    resource = Resource(
        okta_id="0oa-legacy", type=ResourceType.APP, name="Legacy CRM", active=False
    )
    session.add(resource)
    await session.commit()
    return resource


class RecordingDispatcher:
    """Stands in for module 5: records which requests were handed to provisioning."""

    def __init__(self) -> None:
        self.dispatched: list[int] = []

    async def dispatch(self, request_id: int) -> None:
        self.dispatched.append(request_id)


@pytest.fixture
def dispatcher() -> RecordingDispatcher:
    return RecordingDispatcher()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        approver_email="bob@example.com",
        outbox_path=tmp_path / "outbox.jsonl",
    )


@pytest.fixture
async def client(
    engine: AsyncEngine, settings: Settings, dispatcher: RecordingDispatcher
) -> AsyncIterator[AsyncClient]:
    app = create_app(
        settings=settings, session_factory=create_session_factory(engine), dispatcher=dispatcher
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def as_user(user: User) -> dict[str, str]:
    return {"X-Demo-User-Id": str(user.id)}
