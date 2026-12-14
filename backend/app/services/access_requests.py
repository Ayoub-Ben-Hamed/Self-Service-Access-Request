"""Business rules for access requests. Routers call these functions and nothing else.

Every status change goes through `apply_transition`, which asks the lifecycle module if
the move is allowed, updates the row only if its status is still the expected one, and
writes the audit event in the same transaction.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.errors import AppError, not_found
from app.lifecycle import AUDIT_EVENT, Action, InvalidTransition, next_status
from app.models import (
    OPEN_STATUSES,
    AccessRequest,
    AuditEvent,
    Resource,
    User,
    utcnow,
)
from app.notifications import Notifier, build_notification, notify_safely
from app.provisioning import ProvisioningDispatcher
from app.schemas import AccessRequestCreate, AccessRequestFilters, DecisionCreate
from app.services.approvers import assign_approver

_LOAD_RELATED = (
    selectinload(AccessRequest.requester),
    selectinload(AccessRequest.resource),
    selectinload(AccessRequest.approver),
)


def _invalid_transition(message: str) -> AppError:
    return AppError(409, "invalid_transition", message)


def _duplicate() -> AppError:
    return AppError(
        409,
        "duplicate_open_request",
        "You already have an open request for this resource",
    )


def can_view(viewer: User, request: AccessRequest) -> bool:
    return viewer.is_approver or request.requester_id == viewer.id


async def _load(session: AsyncSession, request_id: int) -> AccessRequest | None:
    return await session.scalar(
        select(AccessRequest)
        .where(AccessRequest.id == request_id)
        .options(*_LOAD_RELATED)
        .execution_options(populate_existing=True)
    )


async def apply_transition(
    session: AsyncSession,
    request: AccessRequest,
    action: Action,
    *,
    actor_id: int | None,
    values: dict[str, Any] | None = None,
    detail: dict[str, Any] | None = None,
) -> AccessRequest:
    """Move a request to its next status, with its audit event, in one transaction.

    Raises 409 `invalid_transition` if the lifecycle forbids the action or if another
    caller changed the status first. Module 5 reuses this for provisioning outcomes.
    """
    current = request.status
    try:
        new = next_status(current, action)
    except InvalidTransition as exc:
        raise _invalid_transition(str(exc)) from None

    result = await session.execute(
        update(AccessRequest)
        .where(AccessRequest.id == request.id, AccessRequest.status == current)
        .values(status=new, **(values or {}))
    )
    if result.rowcount != 1:
        await session.rollback()
        raise _invalid_transition("The request was changed by someone else; reload and retry")

    session.add(
        AuditEvent(
            request_id=request.id,
            actor_id=actor_id,
            event_type=AUDIT_EVENT[action],
            detail={"from": current.value, "to": new.value, **(detail or {})},
        )
    )
    await session.commit()
    reloaded = await _load(session, request.id)
    assert reloaded is not None
    return reloaded


# --- Queries ---------------------------------------------------------------------------


async def get_visible_request(
    session: AsyncSession, viewer: User, request_id: int
) -> AccessRequest:
    """404 both when the request does not exist and when the viewer may not see it, so the
    API does not reveal which requests exist."""
    request = await _load(session, request_id)
    if request is None or not can_view(viewer, request):
        raise not_found("request")
    return request


async def list_requests(
    session: AsyncSession, viewer: User, filters: AccessRequestFilters
) -> Sequence[AccessRequest]:
    query = select(AccessRequest).options(*_LOAD_RELATED)
    if not viewer.is_approver:
        query = query.where(AccessRequest.requester_id == viewer.id)
    if filters.status is not None:
        query = query.where(AccessRequest.status == filters.status)
    if filters.requester_id is not None:
        query = query.where(AccessRequest.requester_id == filters.requester_id)
    if filters.resource_id is not None:
        query = query.where(AccessRequest.resource_id == filters.resource_id)
    if filters.approver_id is not None:
        query = query.where(AccessRequest.approver_id == filters.approver_id)
    query = query.order_by(AccessRequest.requested_at.desc(), AccessRequest.id.desc())
    return (await session.scalars(query)).all()


async def list_audit_events(
    session: AsyncSession, viewer: User, request_id: int
) -> Sequence[AuditEvent]:
    await get_visible_request(session, viewer, request_id)
    query = (
        select(AuditEvent)
        .where(AuditEvent.request_id == request_id)
        .options(selectinload(AuditEvent.actor))
        .order_by(AuditEvent.id)
    )
    return (await session.scalars(query)).all()


# --- Commands --------------------------------------------------------------------------


async def create_request(
    session: AsyncSession,
    requester: User,
    data: AccessRequestCreate,
    approver_email: str | None,
) -> AccessRequest:
    resource = await session.get(Resource, data.resource_id)
    if resource is None:
        raise AppError(422, "unknown_resource", "This resource does not exist")
    if not resource.active:
        raise AppError(422, "resource_inactive", "This resource can no longer be requested")

    open_request = await session.scalar(
        select(AccessRequest.id).where(
            AccessRequest.requester_id == requester.id,
            AccessRequest.resource_id == resource.id,
            AccessRequest.status.in_(OPEN_STATUSES),
        )
    )
    if open_request is not None:
        raise _duplicate()

    approver = await assign_approver(session, requester, approver_email)
    request = AccessRequest(
        requester_id=requester.id,
        resource_id=resource.id,
        approver_id=approver.id,
        justification=data.justification,
    )
    session.add(request)
    try:
        await session.flush()
        session.add(
            AuditEvent(
                request_id=request.id,
                actor_id=requester.id,
                event_type="request.created",
                detail={"resource_id": resource.id, "approver_id": approver.id},
            )
        )
        await session.commit()
    except IntegrityError as exc:
        # Another request for the same user and resource committed between our check and
        # our insert: the partial unique index (D-017) caught it.
        await session.rollback()
        if "requester_id" in str(exc.orig):
            raise _duplicate() from None
        raise

    loaded = await _load(session, request.id)
    assert loaded is not None
    return loaded


async def _load_for_approver_action(
    session: AsyncSession, actor: User, request_id: int
) -> AccessRequest:
    """Shared authorization for decide and retry. Order matters: the role check needs no
    lookup, so a non-approver learns nothing about which requests exist."""
    if not actor.is_approver:
        raise AppError(403, "not_an_approver", "Only approvers can decide on requests")
    request = await _load(session, request_id)
    if request is None:
        raise not_found("request")
    if request.requester_id == actor.id:
        raise AppError(403, "self_approval_forbidden", "You cannot decide on your own request")
    if request.approver_id != actor.id:
        raise AppError(403, "not_assigned_approver", "This request is assigned to another approver")
    return request


async def decide(
    session: AsyncSession,
    actor: User,
    request_id: int,
    decision: DecisionCreate,
    dispatcher: ProvisioningDispatcher,
    notifier: Notifier,
) -> AccessRequest:
    request = await _load_for_approver_action(session, actor, request_id)
    now = utcnow()
    if decision.decision == "deny":
        denied = await apply_transition(
            session,
            request,
            Action.DENY,
            actor_id=actor.id,
            values={"decided_at": now, "decision_note": decision.note},
            detail={"note": decision.note},
        )
        await notify_safely(notifier, build_notification("denied", denied))
        return denied

    request = await apply_transition(
        session,
        request,
        Action.APPROVE,
        actor_id=actor.id,
        values={
            "decided_at": now,
            "decision_note": decision.note,
            "provisioning_started_at": now,
        },
        detail={"note": decision.note},
    )
    await dispatcher.dispatch(request.id)
    return request


async def retry(
    session: AsyncSession, actor: User, request_id: int, dispatcher: ProvisioningDispatcher
) -> AccessRequest:
    request = await _load_for_approver_action(session, actor, request_id)
    request = await apply_transition(
        session,
        request,
        Action.RETRY,
        actor_id=actor.id,
        values={"provisioning_started_at": utcnow()},
        detail={"previous_failure": request.failure_reason},
    )
    await dispatcher.dispatch(request.id)
    return request
