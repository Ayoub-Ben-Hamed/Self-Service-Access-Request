"""Service-level rules that are hard to reach through the API."""

import pytest
from sqlalchemy import func, select, update

from app.errors import AppError
from app.lifecycle import Action
from app.models import AccessRequest, AuditEvent, RequestStatus
from app.services.access_requests import apply_transition
from app.services.approvers import assign_approver

pytestmark = pytest.mark.asyncio


# --- Approver assignment --------------------------------------------------------------


async def test_configured_approver_is_assigned(session, alice, bob, dave):
    assert (await assign_approver(session, alice, "dave@example.com")).id == dave.id


async def test_configured_email_is_case_insensitive(session, alice, bob):
    assert (await assign_approver(session, alice, "BOB@example.com")).id == bob.id


async def test_requester_is_never_assigned_to_themself(session, bob, dave):
    assert (await assign_approver(session, bob, "bob@example.com")).id == dave.id


async def test_configured_user_who_is_not_an_approver_falls_back(session, alice, bob, carol):
    assert (await assign_approver(session, alice, "carol@example.com")).id == bob.id


async def test_no_configured_email_uses_first_approver(session, alice, bob, dave):
    assert (await assign_approver(session, alice, None)).id == bob.id


async def test_only_approver_cannot_be_assigned_their_own_request(session, bob):
    with pytest.raises(AppError) as exc:
        await assign_approver(session, bob, "bob@example.com")
    assert (exc.value.status_code, exc.value.code) == (409, "no_approver_available")


async def test_no_approver_at_all_is_refused(session, alice, carol):
    with pytest.raises(AppError) as exc:
        await assign_approver(session, alice, "bob@example.com")
    assert exc.value.code == "no_approver_available"


# --- Transitions ----------------------------------------------------------------------


async def _pending(session, alice, bob, expense_app) -> AccessRequest:
    request = AccessRequest(
        requester_id=alice.id,
        resource_id=expense_app.id,
        approver_id=bob.id,
        justification="Need it for quarterly expense reports",
    )
    session.add(request)
    await session.commit()
    return request


async def test_transition_writes_status_and_audit_together(session, alice, bob, expense_app):
    request = await _pending(session, alice, bob, expense_app)
    updated = await apply_transition(session, request, Action.DENY, actor_id=bob.id)

    assert updated.status is RequestStatus.DENIED
    event = await session.scalar(select(AuditEvent))
    assert event.event_type == "request.denied"
    assert event.actor_id == bob.id
    assert event.detail == {"from": "pending", "to": "denied"}


async def test_stale_status_is_rejected_without_audit(session, alice, bob, expense_app):
    """Two approvers load the same pending request; the first one wins (S6 under a race)."""
    request = await _pending(session, alice, bob, expense_app)
    # Someone else denies it behind our back; our in-memory copy still says pending.
    await session.execute(
        update(AccessRequest)
        .where(AccessRequest.id == request.id)
        .values(status=RequestStatus.DENIED)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    assert request.status is RequestStatus.PENDING

    with pytest.raises(AppError) as exc:
        await apply_transition(session, request, Action.APPROVE, actor_id=bob.id)
    assert exc.value.code == "invalid_transition"
    assert await session.scalar(select(func.count(AuditEvent.id))) == 0


async def test_forbidden_transition_maps_to_409(session, alice, bob, expense_app):
    request = await _pending(session, alice, bob, expense_app)
    with pytest.raises(AppError) as exc:
        await apply_transition(session, request, Action.RETRY, actor_id=bob.id)
    assert (exc.value.status_code, exc.value.code) == (409, "invalid_transition")
