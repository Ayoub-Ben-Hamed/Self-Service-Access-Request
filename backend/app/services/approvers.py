"""Which approver a new request is assigned to (D-024).

1. The user whose email is APPROVER_EMAIL, if that user is flagged is_approver and is not
   the requester.
2. Otherwise the approver with the lowest id who is not the requester.
3. Otherwise there is nobody who may review the request: creation is refused with
   409 `no_approver_available`, so no request sits in a queue nobody can act on.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError
from app.models import User

log = logging.getLogger(__name__)


async def assign_approver(
    session: AsyncSession, requester: User, approver_email: str | None
) -> User:
    if approver_email:
        configured = await session.scalar(select(User).where(User.email == approver_email.lower()))
        if configured is None or not configured.is_approver:
            log.warning("APPROVER_EMAIL does not match a user flagged as approver; using fallback")
        elif configured.id != requester.id:
            return configured

    fallback = await session.scalar(
        select(User).where(User.is_approver, User.id != requester.id).order_by(User.id).limit(1)
    )
    if fallback is None:
        raise AppError(
            409,
            "no_approver_available",
            "No approver other than the requester is configured, so this request cannot be "
            "reviewed. Configure APPROVER_EMAIL or flag another user as approver.",
        )
    return fallback
