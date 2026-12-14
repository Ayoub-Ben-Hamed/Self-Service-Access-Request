"""App factory. Tests build their own app with an in-memory database and a recording
dispatcher; `uvicorn app.main:app` uses the configured database and the no-op dispatcher."""

import logging

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import router
from app.config import Settings, get_settings
from app.db import SessionFactory
from app.errors import install_error_handlers
from app.provisioning import NoOpDispatcher, ProvisioningDispatcher

DESCRIPTION = """
Self-service access requests on top of Okta.

**Demo identity:** there is no login. Send `X-Demo-User-Id: <user id>` to act as a user
(see `GET /api/v1/users`). Accepted only when `APP_ENV` is `dev` or `test`.

**Errors** always look like `{"error": {"code": "...", "message": "...", "details": [...]}}`.
"""


def create_app(
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    dispatcher: ProvisioningDispatcher | None = None,
) -> FastAPI:
    app = FastAPI(title="Access Workflow API", version="0.2.0", description=DESCRIPTION)
    app.state.settings = settings or get_settings()
    app.state.session_factory = session_factory or SessionFactory
    app.state.dispatcher = dispatcher or NoOpDispatcher()
    install_error_handlers(app)
    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
app = create_app()
