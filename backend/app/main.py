"""App factory.

`uvicorn app.main:app` wires the real pipeline: a ProvisioningRunner with the Okta gateway
(real, or simulated when Okta is not configured) and the outbox notifier. At startup it
recovers requests left in `provisioning`; at shutdown it cancels running work, which the
next startup recovers. Tests inject their own database, gateway, notifier or dispatcher.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import router
from app.config import Settings, get_settings
from app.db import SessionFactory
from app.errors import install_error_handlers
from app.notifications import LoggingNotifier, Notifier, OutboxNotifier
from app.okta.factory import build_gateway
from app.okta.gateway import OktaGateway
from app.provisioning import ProvisioningDispatcher, ProvisioningRunner

DESCRIPTION = """
Self-service access requests on top of Okta.

**Demo identity:** there is no login. Send `X-Demo-User-Id: <user id>` to act as a user
(see `GET /api/v1/users`). Accepted only when `APP_ENV` is `dev` or `test`.

**Provisioning:** approving (or retrying) returns 202 at once; a background worker then
calls Okta and moves the request to `provisioned` or `failed`. `GET /health` shows whether
Okta is `real` or `simulated`.

**Errors** always look like `{"error": {"code": "...", "message": "...", "details": [...]}}`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    runner: ProvisioningRunner | None = app.state.runner
    if runner is not None:
        await runner.recover()
    yield
    if runner is not None:
        await runner.shutdown()
        close = getattr(runner.gateway, "aclose", None)
        if close is not None and app.state.owns_gateway:
            await close()


def create_app(
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    dispatcher: ProvisioningDispatcher | None = None,
    gateway: OktaGateway | None = None,
    notifier: Notifier | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    session_factory = session_factory or SessionFactory
    app = FastAPI(
        title="Access Workflow API", version="0.5.0", description=DESCRIPTION, lifespan=lifespan
    )
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.runner = None
    app.state.owns_gateway = False

    if dispatcher is not None:  # tests that only check the hand-off
        app.state.dispatcher = dispatcher
        app.state.okta_mode = "injected"
        app.state.notifier = notifier or LoggingNotifier()
    else:
        if gateway is None:
            gateway, mode = build_gateway(settings)
            app.state.owns_gateway = True
        else:
            mode = "injected"
        notifier = notifier or OutboxNotifier(settings.outbox_path)
        runner = ProvisioningRunner(session_factory, gateway, notifier)
        app.state.notifier = notifier
        app.state.runner = runner
        app.state.dispatcher = runner
        app.state.okta_mode = mode

    install_error_handlers(app)
    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = create_app()
