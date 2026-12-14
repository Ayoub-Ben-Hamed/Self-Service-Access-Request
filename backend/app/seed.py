"""Seed demo users and the requestable resource catalog.

Run with `python -m app.seed` after `alembic upgrade head`. Safe to run repeatedly: rows are
matched by Okta id and updated in place. The Okta ids are placeholders until module 3 adds
a sync with a real org.
"""

import argparse
import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import SessionFactory, engine
from app.models import Resource, ResourceType, User
from app.okta.client import HttpxOktaGateway
from app.okta.gateway import OktaGateway
from app.okta.validation import check_resource, check_user

log = logging.getLogger("seed")

DEMO_USERS = [
    {"okta_id": "00u-demo-alice", "email": "alice@example.com", "display_name": "Alice Martin"},
    {"okta_id": "00u-demo-bob", "email": "bob@example.com", "display_name": "Bob Approver"},
    {"okta_id": "00u-demo-carol", "email": "carol@example.com", "display_name": "Carol Diaz"},
    {"okta_id": "00u-demo-dave", "email": "dave@example.com", "display_name": "Dave Backup"},
]
DEFAULT_APPROVER_EMAIL = "bob@example.com"
# Always an approver, so an approver's own request can be routed to someone else (S7).
BACKUP_APPROVER_EMAIL = "dave@example.com"

DEMO_RESOURCES = [
    {
        "okta_id": "0oa-demo-expense",
        "type": ResourceType.APP,
        "name": "Expense App",
        "description": "Submit and track expense reports.",
        "active": True,
    },
    {
        "okta_id": "00g-demo-finance",
        "type": ResourceType.GROUP,
        "name": "Finance Readers",
        "description": "Read-only access to finance dashboards.",
        "active": True,
    },
    {
        "okta_id": "0oa-demo-legacy",
        "type": ResourceType.APP,
        "name": "Legacy CRM",
        "description": "Being retired. Not requestable.",
        "active": False,
    },
]


async def seed(session: AsyncSession, approver_email: str | None = None) -> None:
    approver_email = (approver_email or DEFAULT_APPROVER_EMAIL).lower()
    known_emails = {u["email"] for u in DEMO_USERS}
    if approver_email not in known_emails:
        log.warning(
            "APPROVER_EMAIL is not a demo user; falling back to %s until the Okta sync "
            "(module 3) can create real users",
            DEFAULT_APPROVER_EMAIL,
        )
        approver_email = DEFAULT_APPROVER_EMAIL

    for data in DEMO_USERS:
        user = await session.scalar(select(User).where(User.okta_id == data["okta_id"]))
        if user is None:
            user = User(**data)
            session.add(user)
        else:
            user.email, user.display_name = data["email"], data["display_name"]
        user.is_approver = data["email"] in (approver_email, BACKUP_APPROVER_EMAIL)

    for data in DEMO_RESOURCES:
        resource = await session.scalar(select(Resource).where(Resource.okta_id == data["okta_id"]))
        if resource is None:
            session.add(Resource(**data))
        else:
            for key, value in data.items():
                setattr(resource, key, value)

    await session.commit()


async def register_from_okta(
    session: AsyncSession, gateway: OktaGateway, settings: Settings
) -> None:
    """Add the real Okta test user, app and group (OKTA_TEST_*) so a request approved in the
    UI provisions real access. Each id is validated in Okta first (D-044)."""
    pairs = [
        (settings.okta_test_app_id, ResourceType.APP),
        (settings.okta_test_group_id, ResourceType.GROUP),
    ]
    if settings.okta_test_user_id:
        check = await check_user(gateway, settings.okta_test_user_id)
        okta_user = await gateway.get_user(settings.okta_test_user_id)
        if not check.ok or okta_user is None:
            raise SystemExit(f"OKTA_TEST_USER_ID cannot be used: {check.reason}")
        user = await session.scalar(select(User).where(User.okta_id == okta_user.id))
        if user is None:
            user = User(okta_id=okta_user.id, email=okta_user.email.lower(), display_name="")
            session.add(user)
        user.display_name = f"{okta_user.display_name} (Okta test user)"
        log.info("Registered Okta test user %s", okta_user.login)

    for okta_id, kind in pairs:
        if not okta_id:
            continue
        check = await check_resource(gateway, kind, okta_id)
        if not check.ok:
            raise SystemExit(f"Okta test {kind.value} cannot be used: {check.reason}")
        resource = await session.scalar(select(Resource).where(Resource.okta_id == okta_id))
        if resource is None:
            resource = Resource(okta_id=okta_id, type=kind, name="")
            session.add(resource)
        resource.name = check.name or okta_id
        resource.description = f"Real Okta {kind.value} from your org (OKTA_TEST_{kind.name}_ID)."
        resource.active = True
        log.info("Registered Okta %s %s", kind.value, resource.name)
    await session.commit()


async def main(from_okta: bool) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    async with SessionFactory() as session:
        await seed(session, settings.approver_email)
        log.info("Seeded %d users and %d resources", len(DEMO_USERS), len(DEMO_RESOURCES))
        if from_okta:
            async with HttpxOktaGateway.from_settings(settings) as gateway:
                await register_from_okta(session, gateway, settings)
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo users and the resource catalog.")
    parser.add_argument(
        "--from-okta",
        action="store_true",
        help="also register the OKTA_TEST_* user, app and group from the real org",
    )
    asyncio.run(main(parser.parse_args().from_okta))
