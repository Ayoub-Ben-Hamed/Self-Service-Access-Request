"""FastAPI dependencies: settings, database session, dispatcher and the current user.

`get_current_user` is the only place that decides who the caller is. Today it trusts the
X-Demo-User-Id header (demo simplification, D-009). In production it would validate an
Okta OIDC access token and map its `sub` claim to users.okta_id; nothing else changes.
"""

import re
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.errors import AppError
from app.models import User
from app.notifications import Notifier
from app.provisioning import ProvisioningDispatcher

DEMO_USER_HEADER = "X-Demo-User-Id"
_USER_ID = re.compile(r"[1-9][0-9]{0,8}")  # ASCII digits only, fits a database id


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


def get_dispatcher(request: Request) -> ProvisioningDispatcher:
    return request.app.state.dispatcher


def get_notifier(request: Request) -> Notifier:
    return request.app.state.notifier


SettingsDep = Annotated[Settings, Depends(get_settings)]
NotifierDep = Annotated[Notifier, Depends(get_notifier)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
DispatcherDep = Annotated[ProvisioningDispatcher, Depends(get_dispatcher)]


async def get_current_user(
    settings: SettingsDep,
    session: SessionDep,
    x_demo_user_id: Annotated[
        str | None,
        Header(
            alias=DEMO_USER_HEADER,
            description="Demo only: id of the local user to act as. Ignored in production.",
        ),
    ] = None,
) -> User:
    if not settings.demo_identity_enabled:
        raise AppError(
            401, "authentication_not_configured", "Demo identity is disabled outside dev"
        )
    if x_demo_user_id is None:
        raise AppError(401, "missing_identity", f"Send the {DEMO_USER_HEADER} header")
    if not _USER_ID.fullmatch(x_demo_user_id):
        raise AppError(401, "invalid_identity", f"{DEMO_USER_HEADER} must be a user id")
    user = await session.get(User, int(x_demo_user_id))
    if user is None:
        raise AppError(401, "unknown_user", "No user with this id")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
