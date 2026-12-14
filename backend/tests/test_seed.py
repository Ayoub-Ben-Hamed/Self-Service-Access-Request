import pytest
from sqlalchemy import func, select

from app.models import Resource, User
from app.seed import DEMO_RESOURCES, DEMO_USERS, seed

pytestmark = pytest.mark.asyncio


async def test_seed_is_idempotent(session):
    await seed(session)
    await seed(session)

    assert await session.scalar(select(func.count(User.id))) == len(DEMO_USERS)
    assert await session.scalar(select(func.count(Resource.id))) == len(DEMO_RESOURCES)


async def test_seed_flags_configured_and_backup_approver(session):
    await seed(session, approver_email="Carol@Example.com")
    approvers = (await session.scalars(select(User.email).where(User.is_approver))).all()
    assert sorted(approvers) == ["carol@example.com", "dave@example.com"]


async def test_unknown_approver_email_falls_back_to_default(session):
    await seed(session, approver_email="someone@else.com")
    approvers = (await session.scalars(select(User.email).where(User.is_approver))).all()
    assert sorted(approvers) == ["bob@example.com", "dave@example.com"]


async def test_seed_includes_an_inactive_resource(session):
    await seed(session)
    inactive = (await session.scalars(select(Resource.name).where(~Resource.active))).all()
    assert inactive == ["Legacy CRM"]
