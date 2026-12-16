"""The demo seed: realistic, safe to run twice, Okta ids only from the environment."""

import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.identifiers import okta_id_problem
from app.lifecycle import allowed_actions
from app.models import AccessRequest, AuditEvent, RequestStatus, Resource, User
from app.okta.fake import FakeOktaGateway
from app.seed import CATALOG, PEOPLE, REQUESTS, SeedError, seed, validate_in_okta

pytestmark = pytest.mark.asyncio

REAL_USER, REAL_APP, REAL_GROUP = (
    "00u1realuser00000000",
    "0oa1realapp000000000",
    "00g1realgroup0000000",
)


def env(**values) -> Settings:
    return Settings(_env_file=None, **values)


async def counts(session) -> tuple[int, ...]:
    return tuple(
        [
            await session.scalar(select(func.count()).select_from(model))
            for model in (User, Resource, AccessRequest, AuditEvent)
        ]
    )


async def test_seed_is_idempotent(session):
    await seed(session)
    first = await counts(session)
    await seed(session)
    assert await counts(session) == first
    assert first[:3] == (len(PEOPLE), len(CATALOG), len(REQUESTS))


async def test_requests_cover_several_states_with_matching_history(session):
    await seed(session)
    requests = (await session.scalars(select(AccessRequest))).all()
    assert {r.status for r in requests} == {
        RequestStatus.PENDING,
        RequestStatus.DENIED,
        RequestStatus.PROVISIONED,
        RequestStatus.FAILED,
    }
    for request in requests:
        events = (
            await session.scalars(
                select(AuditEvent)
                .where(AuditEvent.request_id == request.id)
                .order_by(AuditEvent.id)
            )
        ).all()
        assert events[0].event_type == "request.created"
        assert all(e.detail["seeded"] for e in events)
        if events[-1].detail.get("to"):
            assert events[-1].detail["to"] == request.status.value
        assert request.approver_id != request.requester_id
    failed = next(r for r in requests if r.status is RequestStatus.FAILED)
    assert allowed_actions(failed.status)  # retry is possible: the demo uses it


async def test_without_environment_no_okta_id_is_used(session):
    await seed(session)
    ids = [
        *await session.scalars(select(User.okta_id)),
        *await session.scalars(select(Resource.okta_id)),
    ]
    assert all(i.startswith("sim-") for i in ids)
    # A placeholder can never be mistaken for a real Okta object.
    assert all(okta_id_problem("user", i) for i in ids)


async def test_okta_ids_come_from_the_environment(session):
    await seed(
        session,
        env(okta_test_user_id=REAL_USER, okta_test_app_id=REAL_APP, okta_test_group_id=REAL_GROUP),
    )
    alice = await session.scalar(select(User).where(User.email == "alice@example.com"))
    expense = await session.scalar(select(Resource).where(Resource.name == "Expense App"))
    finance = await session.scalar(select(Resource).where(Resource.name == "Finance Readers"))
    assert (alice.okta_id, expense.okta_id, finance.okta_id) == (REAL_USER, REAL_APP, REAL_GROUP)
    assert "Linked to the real Okta" in expense.description

    # Changing the environment and seeding again relinks in place, without duplicates.
    before = await counts(session)
    await seed(session)
    assert await counts(session) == before
    await session.refresh(alice)
    assert alice.okta_id == "sim-user-alice"


async def test_conflicting_older_data_gives_a_clear_error(session):
    session.add(User(okta_id=REAL_USER, email="okta-test@example.com", display_name="Old"))
    await session.commit()
    with pytest.raises(SeedError, match="older version"):
        await seed(session, env(okta_test_user_id=REAL_USER))


async def test_seed_flags_configured_and_backup_approver(session):
    await seed(session, env(approver_email="Carol@Example.com"))
    approvers = (await session.scalars(select(User.email).where(User.is_approver))).all()
    assert sorted(approvers) == ["carol@example.com", "dave@example.com"]


async def test_unknown_approver_email_falls_back_to_default(session):
    await seed(session, env(approver_email="someone@else.com"))
    approvers = (await session.scalars(select(User.email).where(User.is_approver))).all()
    assert sorted(approvers) == ["bob@example.com", "dave@example.com"]


async def test_seed_includes_an_inactive_resource(session):
    await seed(session)
    inactive = (await session.scalars(select(Resource.name).where(~Resource.active))).all()
    assert inactive == ["Legacy CRM"]


async def test_from_okta_validates_and_shows_real_names(session):
    settings = env(
        okta_test_user_id=REAL_USER, okta_test_app_id=REAL_APP, okta_test_group_id=REAL_GROUP
    )
    await seed(session, settings)
    fake = FakeOktaGateway()
    fake.add_user(REAL_USER, "access-test@example.com")
    fake.add_app(REAL_APP, "Bookmark App")
    fake.add_group(REAL_GROUP, "access-workflow-test")
    await validate_in_okta(session, fake, settings)
    alice = await session.scalar(select(User).where(User.okta_id == REAL_USER))
    assert alice.display_name == "Alice Martin (access-test@example.com in Okta)"

    fake.add_app(REAL_APP, "HR source", features=("PROFILE_MASTERING",))
    with pytest.raises(SeedError, match="profile master"):
        await validate_in_okta(session, fake, settings)
