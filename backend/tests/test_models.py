"""Models and database constraints, on an in-memory SQLite database."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AccessRequest, AuditEvent, RequestStatus, Resource, ResourceType, User

pytestmark = pytest.mark.asyncio


def make_request(requester: User, resource: Resource, **kwargs) -> AccessRequest:
    return AccessRequest(
        requester_id=requester.id,
        resource_id=resource.id,
        justification="Need it for quarterly expense reports",
        **kwargs,
    )


async def expect_integrity_error(session: AsyncSession, *objects) -> None:
    session.add_all(objects)
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


# --- Defaults and relationships ------------------------------------------------------


async def test_new_request_defaults_to_pending(session, alice, expense_app):
    request = make_request(alice, expense_app)
    session.add(request)
    await session.commit()

    assert request.status is RequestStatus.PENDING
    assert request.provisioning_attempts == 0
    assert request.approver_id is None
    assert request.requested_at.tzinfo is not None


async def test_relationships_resolve(session, alice, bob, expense_app):
    request = make_request(alice, expense_app, approver_id=bob.id)
    session.add(request)
    await session.flush()
    session.add_all(
        [
            AuditEvent(request_id=request.id, actor_id=alice.id, event_type="request.created"),
            AuditEvent(request_id=request.id, actor_id=None, event_type="provisioning.succeeded"),
        ]
    )
    await session.commit()
    session.expunge_all()

    loaded = await session.scalar(
        select(AccessRequest)
        .where(AccessRequest.id == request.id)
        .options(
            selectinload(AccessRequest.requester),
            selectinload(AccessRequest.approver),
            selectinload(AccessRequest.resource),
            selectinload(AccessRequest.audit_events),
        )
    )
    assert loaded.requester.email == "alice@example.com"
    assert loaded.approver.email == "bob@example.com"
    assert loaded.resource.type is ResourceType.APP
    assert [e.event_type for e in loaded.audit_events] == [
        "request.created",
        "provisioning.succeeded",
    ]
    assert loaded.audit_events[1].actor_id is None  # system action


async def test_unloaded_relationship_raises_instead_of_lazy_loading(session, alice, expense_app):
    session.add(make_request(alice, expense_app))
    await session.commit()
    session.expunge_all()

    loaded = await session.scalar(select(AccessRequest))
    with pytest.raises(Exception, match="lazy='raise'"):
        _ = loaded.requester


async def test_audit_detail_round_trips_json(session, alice, expense_app):
    request = make_request(alice, expense_app)
    session.add(request)
    await session.flush()
    detail = {"from": "provisioning", "to": "failed", "okta_error_code": "E0000006"}
    session.add(AuditEvent(request_id=request.id, event_type="provisioning.failed", detail=detail))
    await session.commit()
    session.expunge_all()

    event = await session.scalar(select(AuditEvent))
    assert event.detail == detail


# --- Uniqueness and not-null ---------------------------------------------------------


async def test_user_okta_id_is_unique(session, alice):
    await expect_integrity_error(
        session, User(okta_id=alice.okta_id, email="other@example.com", display_name="Other")
    )


async def test_user_email_is_unique(session, alice):
    await expect_integrity_error(
        session, User(okta_id="00u-other", email=alice.email, display_name="Other")
    )


async def test_resource_okta_id_is_unique(session, expense_app):
    await expect_integrity_error(
        session, Resource(okta_id=expense_app.okta_id, type=ResourceType.GROUP, name="Copy")
    )


async def test_justification_is_required(session, alice, expense_app):
    await expect_integrity_error(
        session,
        AccessRequest(requester_id=alice.id, resource_id=expense_app.id, justification=None),
    )


# --- Check constraints and foreign keys ----------------------------------------------


async def test_unknown_status_value_is_rejected(session, alice, expense_app):
    with pytest.raises(IntegrityError):
        await session.execute(
            text(
                "INSERT INTO access_requests (requester_id, resource_id, status, justification, "
                "provisioning_attempts, requested_at) "
                "VALUES (:u, :r, 'approved', 'some reason', 0, CURRENT_TIMESTAMP)"
            ),
            {"u": alice.id, "r": expense_app.id},
        )


async def test_unknown_resource_type_is_rejected(session):
    with pytest.raises(IntegrityError):
        await session.execute(
            text(
                "INSERT INTO resources (okta_id, type, name, description, active) "
                "VALUES ('0oa-x', 'role', 'X', '', 1)"
            )
        )


async def test_negative_attempts_are_rejected(session, alice, expense_app):
    await expect_integrity_error(
        session, make_request(alice, expense_app, provisioning_attempts=-1)
    )


async def test_request_needs_existing_user(session, expense_app):
    await expect_integrity_error(
        session,
        AccessRequest(requester_id=999, resource_id=expense_app.id, justification="x" * 20),
    )


async def test_user_with_requests_cannot_be_deleted(session, alice, expense_app):
    session.add(make_request(alice, expense_app))
    await session.commit()
    with pytest.raises(IntegrityError):
        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": alice.id})


# --- One open request per user and resource (partial unique index) --------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (RequestStatus.PENDING, RequestStatus.PENDING),
        (RequestStatus.PENDING, RequestStatus.PROVISIONING),
        (RequestStatus.PROVISIONING, RequestStatus.PENDING),
    ],
)
async def test_second_open_request_is_rejected(session, alice, expense_app, first, second):
    session.add(make_request(alice, expense_app, status=first))
    await session.commit()
    await expect_integrity_error(session, make_request(alice, expense_app, status=second))


@pytest.mark.parametrize(
    "closed", [RequestStatus.DENIED, RequestStatus.PROVISIONED, RequestStatus.FAILED]
)
async def test_closed_requests_do_not_block_a_new_one(session, alice, expense_app, closed):
    session.add_all([make_request(alice, expense_app, status=closed) for _ in range(2)])
    session.add(make_request(alice, expense_app))  # a new pending one
    await session.commit()

    count = await session.scalar(text("SELECT COUNT(*) FROM access_requests"))
    assert count == 3


async def test_other_user_can_request_same_resource(session, alice, bob, expense_app):
    session.add_all([make_request(alice, expense_app), make_request(bob, expense_app)])
    await session.commit()


# --- Timestamps ----------------------------------------------------------------------


async def test_timestamps_are_stored_and_returned_as_utc(session, alice, expense_app):
    paris = timezone(timedelta(hours=1))
    decided = datetime(2026, 12, 14, 10, 0, tzinfo=paris)
    session.add(make_request(alice, expense_app, decided_at=decided))
    await session.commit()
    session.expunge_all()

    loaded = await session.scalar(select(AccessRequest))
    assert loaded.decided_at == decided
    assert loaded.decided_at.tzinfo == UTC
    assert loaded.decided_at.hour == 9


async def test_naive_timestamps_are_rejected(session, alice, expense_app):
    session.add(make_request(alice, expense_app, decided_at=datetime(2026, 12, 14, 10, 0)))
    with pytest.raises(StatementError, match="Naive datetime"):
        await session.commit()
