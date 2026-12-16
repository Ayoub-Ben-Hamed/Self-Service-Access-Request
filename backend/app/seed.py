"""Seed a realistic demo dataset. Safe to run any number of times (D-052).

    python -m app.seed               # people, catalog and requests in several states
    python -m app.seed --from-okta   # also validate the OKTA_TEST_* ids in the real org

People: Bob (approver, or whoever APPROVER_EMAIL names), Dave (backup approver, so an
approver's own request has a reviewer), and the employees Alice, Carol and Erin.
Catalog: Expense App (app), Finance Readers (group), Engineering Wiki (app) and Legacy
CRM (inactive). Requests: one pending, one denied, one provisioned and one failed, each
with an audit trail that matches the lifecycle. Alice starts with none, so the demo
script (README.md, Demo flow) begins with her first request.

Okta ids are never written in code. They come from the environment:
OKTA_TEST_USER_ID is Alice, OKTA_TEST_APP_ID is Expense App, OKTA_TEST_GROUP_ID is Finance
Readers. A record with no id in the environment gets a local placeholder `sim-...`, which
is not an Okta id: in simulated mode it works, and against a real org the client refuses
it before any call, with a reason that says so.

Rows are matched by a stable key (user email, resource name, request requester +
resource + justification) and updated in place, so a second run changes nothing.
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import SessionFactory, engine
from app.models import (
    OPEN_STATUSES,
    AccessRequest,
    AuditEvent,
    RequestStatus,
    Resource,
    ResourceType,
    User,
    utcnow,
)
from app.okta.client import HttpxOktaGateway
from app.okta.gateway import OktaGateway
from app.okta.validation import check_resource, check_user

log = logging.getLogger("seed")

DEFAULT_APPROVER_EMAIL = "bob@example.com"
# Always an approver, so an approver's own request can be routed to someone else (S7).
BACKUP_APPROVER_EMAIL = "dave@example.com"


@dataclass(frozen=True)
class Person:
    key: str
    email: str
    display_name: str


@dataclass(frozen=True)
class Item:
    key: str
    type: ResourceType
    name: str
    description: str
    active: bool = True


PEOPLE = [
    Person("alice", "alice@example.com", "Alice Martin"),
    Person("bob", "bob@example.com", "Bob Approver"),
    Person("carol", "carol@example.com", "Carol Diaz"),
    Person("dave", "dave@example.com", "Dave Backup"),
    Person("erin", "erin@example.com", "Erin Novak"),
]

CATALOG = [
    Item("expense", ResourceType.APP, "Expense App", "Submit and track expense reports."),
    Item("finance", ResourceType.GROUP, "Finance Readers", "Read-only finance dashboards."),
    Item("wiki", ResourceType.APP, "Engineering Wiki", "Design docs and runbooks."),
    Item("legacy", ResourceType.APP, "Legacy CRM", "Being retired. Not requestable.", False),
]


@dataclass(frozen=True)
class SeedRequest:
    requester: str
    resource: str
    justification: str
    status: RequestStatus
    days_ago: int
    note: str | None = None
    failure: str | None = None


REQUESTS = [
    SeedRequest(
        "erin",
        "expense",
        "I now approve travel costs for my team and need to file reports.",
        RequestStatus.PENDING,
        days_ago=0,
    ),
    SeedRequest(
        "carol",
        "expense",
        "Monthly client visits; I submit mileage and hotel expenses.",
        RequestStatus.PROVISIONED,
        days_ago=6,
        note="Approved for the client-facing role.",
    ),
    SeedRequest(
        "erin",
        "finance",
        "Curious about the quarterly numbers for my own planning.",
        RequestStatus.DENIED,
        days_ago=4,
        note="Dashboards are for the finance team. The monthly summary is on the intranet.",
    ),
    SeedRequest(
        "carol",
        "wiki",
        "Joining the platform on-call rotation next sprint; I need the runbooks.",
        RequestStatus.FAILED,
        days_ago=2,
        failure=(
            "E0000006: The token's admin lacks permission for this app or group "
            "(You do not have permission to perform the requested action)"
        ),
    ),
]


class SeedError(RuntimeError):
    """The database already holds data that conflicts with the seed."""


def okta_ids_from_env(settings: Settings) -> dict[str, str]:
    """Seed key -> Okta id, for records that the environment links to the real org."""
    linked = {
        "alice": settings.okta_test_user_id,
        "expense": settings.okta_test_app_id,
        "finance": settings.okta_test_group_id,
    }
    return {key: value for key, value in linked.items() if value}


def placeholder_id(kind: str, key: str) -> str:
    return f"sim-{kind}-{key}"


async def _upsert_users(
    session: AsyncSession, approver_email: str, okta_ids: dict[str, str]
) -> dict[str, User]:
    users: dict[str, User] = {}
    for person in PEOPLE:
        okta_id = okta_ids.get(person.key, placeholder_id("user", person.key))
        holder = await session.scalar(select(User).where(User.okta_id == okta_id))
        if holder is not None and holder.email != person.email:
            raise SeedError(
                f"Okta id {okta_id} already belongs to {holder.email}. The database was "
                "seeded by an older version; delete backend/access_workflow.db, run "
                "`alembic upgrade head`, then seed again."
            )
        user = await session.scalar(select(User).where(User.email == person.email))
        if user is None:
            user = User(email=person.email, okta_id=okta_id, display_name=person.display_name)
            session.add(user)
        user.okta_id = okta_id
        user.display_name = person.display_name
        user.is_approver = person.email in (approver_email, BACKUP_APPROVER_EMAIL)
        users[person.key] = user
    return users


async def _upsert_resources(session: AsyncSession, okta_ids: dict[str, str]) -> dict[str, Resource]:
    resources: dict[str, Resource] = {}
    for item in CATALOG:
        okta_id = okta_ids.get(item.key, placeholder_id(item.type.value, item.key))
        holder = await session.scalar(select(Resource).where(Resource.okta_id == okta_id))
        if holder is not None and holder.name != item.name:
            raise SeedError(
                f"Okta id {okta_id} already belongs to resource {holder.name!r}. Start from a "
                "fresh database (delete backend/access_workflow.db, `alembic upgrade head`)."
            )
        resource = await session.scalar(select(Resource).where(Resource.name == item.name))
        if resource is None:
            resource = Resource(name=item.name, okta_id=okta_id, type=item.type)
            session.add(resource)
        resource.okta_id = okta_id
        resource.type = item.type
        resource.description = item.description + (
            f" Linked to the real Okta {item.type.value} from OKTA_TEST_*."
            if item.key in okta_ids
            else ""
        )
        resource.active = item.active
        resources[item.key] = resource
    return resources


def _history(spec: SeedRequest, request: AccessRequest, approver: User) -> list[AuditEvent]:
    """Audit events matching the lifecycle, marked as seeded."""
    created = request.requested_at
    decided = created + timedelta(hours=3)
    events = [
        AuditEvent(
            request_id=request.id,
            actor_id=request.requester_id,
            event_type="request.created",
            detail={"resource_id": request.resource_id, "approver_id": approver.id},
            created_at=created,
        )
    ]
    if spec.status is RequestStatus.DENIED:
        events.append(
            AuditEvent(
                request_id=request.id,
                actor_id=approver.id,
                event_type="request.denied",
                detail={"from": "pending", "to": "denied", "note": spec.note},
                created_at=decided,
            )
        )
    elif spec.status in (RequestStatus.PROVISIONED, RequestStatus.FAILED):
        events.append(
            AuditEvent(
                request_id=request.id,
                actor_id=approver.id,
                event_type="request.approved",
                detail={"from": "pending", "to": "provisioning", "note": spec.note},
                created_at=decided,
            )
        )
        outcome = (
            {"event_type": "provisioning.succeeded", "detail": {"already_had_access": False}}
            if spec.status is RequestStatus.PROVISIONED
            else {
                "event_type": "provisioning.failed",
                "detail": {
                    "reason": spec.failure,
                    "okta_error_code": "E0000006",
                    "http_status": 403,
                    "retryable": False,
                },
            }
        )
        events.append(
            AuditEvent(
                request_id=request.id,
                actor_id=None,
                event_type=outcome["event_type"],
                detail={
                    "from": "provisioning",
                    "to": spec.status.value,
                    **outcome["detail"],
                    "attempts": 1,
                },
                created_at=decided + timedelta(seconds=2),
            )
        )
    for event in events:
        event.detail["seeded"] = True
    return events


async def _insert_requests(
    session: AsyncSession, users: dict[str, User], resources: dict[str, Resource]
) -> int:
    approver = next(u for u in users.values() if u.is_approver and u.email != BACKUP_APPROVER_EMAIL)
    added = 0
    now = utcnow()
    for spec in REQUESTS:
        requester, resource = users[spec.requester], resources[spec.resource]
        exists = await session.scalar(
            select(AccessRequest.id).where(
                AccessRequest.requester_id == requester.id,
                AccessRequest.resource_id == resource.id,
                AccessRequest.justification == spec.justification,
            )
        )
        open_conflict = spec.status in OPEN_STATUSES and await session.scalar(
            select(AccessRequest.id).where(
                AccessRequest.requester_id == requester.id,
                AccessRequest.resource_id == resource.id,
                AccessRequest.status.in_(OPEN_STATUSES),
            )
        )
        if exists or open_conflict:
            continue
        requested_at = now - timedelta(days=spec.days_ago, hours=2)
        decided = spec.status is not RequestStatus.PENDING
        request = AccessRequest(
            requester_id=requester.id,
            resource_id=resource.id,
            approver_id=approver.id,
            status=spec.status,
            justification=spec.justification,
            decision_note=spec.note,
            failure_reason=spec.failure,
            provisioning_attempts=1
            if spec.status in (RequestStatus.PROVISIONED, RequestStatus.FAILED)
            else 0,
            requested_at=requested_at,
            decided_at=requested_at + timedelta(hours=3) if decided else None,
            provisioning_started_at=(
                requested_at + timedelta(hours=3)
                if spec.status in (RequestStatus.PROVISIONED, RequestStatus.FAILED)
                else None
            ),
            provisioned_at=(
                requested_at + timedelta(hours=3, seconds=2)
                if spec.status is RequestStatus.PROVISIONED
                else None
            ),
        )
        session.add(request)
        await session.flush()
        session.add_all(_history(spec, request, approver))
        added += 1
    return added


async def seed(session: AsyncSession, settings: Settings | None = None) -> dict[str, int]:
    """Create or update the demo dataset. Returns counts for the log line."""
    settings = settings or Settings(_env_file=None)
    approver_email = (settings.approver_email or DEFAULT_APPROVER_EMAIL).lower()
    if approver_email not in {p.email for p in PEOPLE}:
        log.warning(
            "APPROVER_EMAIL is not one of the demo people; %s is the approver in the demo data",
            DEFAULT_APPROVER_EMAIL,
        )
        approver_email = DEFAULT_APPROVER_EMAIL

    okta_ids = okta_ids_from_env(settings)
    users = await _upsert_users(session, approver_email, okta_ids)
    resources = await _upsert_resources(session, okta_ids)
    await session.flush()
    added = await _insert_requests(session, users, resources)
    await session.commit()
    return {"users": len(users), "resources": len(resources), "new_requests": added}


async def validate_in_okta(session: AsyncSession, gateway: OktaGateway, settings: Settings) -> None:
    """`--from-okta`: check that the ids from the environment can be provisioned, and show
    the real Okta names next to the demo names (D-044, revised by D-052)."""
    if settings.okta_test_user_id:
        check = await check_user(gateway, settings.okta_test_user_id)
        if not check.ok:
            raise SeedError(f"OKTA_TEST_USER_ID cannot be used: {check.reason}")
        alice = await session.scalar(select(User).where(User.okta_id == settings.okta_test_user_id))
        if alice is not None:
            alice.display_name = f"Alice Martin ({check.name} in Okta)"
        log.info("Alice is linked to Okta user %s", check.name)
    for okta_id, kind in (
        (settings.okta_test_app_id, ResourceType.APP),
        (settings.okta_test_group_id, ResourceType.GROUP),
    ):
        if not okta_id:
            continue
        check = await check_resource(gateway, kind, okta_id)
        if not check.ok:
            raise SeedError(f"Okta test {kind.value} cannot be used: {check.reason}")
        resource = await session.scalar(select(Resource).where(Resource.okta_id == okta_id))
        if resource is not None:
            base = resource.description.split(" Linked to")[0]
            resource.description = f"{base} Linked to Okta {kind.value} {check.name!r}."
        log.info("Okta %s %s is usable", kind.value, check.name)
    await session.commit()


async def main(from_okta: bool) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    try:
        async with SessionFactory() as session:
            counts = await seed(session, settings)
            log.info(
                "Seeded %(users)d people, %(resources)d resources, %(new_requests)d new requests",
                counts,
            )
            if from_okta:
                async with HttpxOktaGateway.from_settings(settings) as gateway:
                    await validate_in_okta(session, gateway, settings)
    except SeedError as exc:
        raise SystemExit(f"Seed failed: {exc}") from None
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the demo dataset.")
    parser.add_argument(
        "--from-okta",
        action="store_true",
        help="also validate the OKTA_TEST_* user, app and group in the real org",
    )
    asyncio.run(main(parser.parse_args().from_okta))
