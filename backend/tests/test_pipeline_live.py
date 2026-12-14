"""Opt-in: the whole pipeline through the API against the real Okta org.

Run with: python -m pytest -m live -k pipeline
Uses its own in-memory database. The requester is the OKTA_TEST_USER_ID user; the
resources are OKTA_TEST_APP_ID and OKTA_TEST_GROUP_ID. Access granted by the test is
removed afterwards; access the user already had is left alone.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.db import create_session_factory
from app.main import create_app
from app.models import Resource, ResourceType, User
from app.notifications import RecordingNotifier
from app.okta import ResourceRef
from app.okta.client import HttpxOktaGateway
from tests.conftest import as_user

settings = get_settings()
REQUIRED = {
    "OKTA_DOMAIN": settings.okta_domain,
    "OKTA_API_TOKEN": settings.okta_api_token,
    "OKTA_TEST_USER_ID": settings.okta_test_user_id,
    "OKTA_TEST_APP_ID": settings.okta_test_app_id,
    "OKTA_TEST_GROUP_ID": settings.okta_test_group_id,
}
MISSING = [name for name, value in REQUIRED.items() if not value]

pytestmark = [
    pytest.mark.live,
    pytest.mark.asyncio,
    pytest.mark.skipif(bool(MISSING), reason=f"live Okta variables not set: {', '.join(MISSING)}"),
]


@pytest.mark.parametrize("kind", [ResourceType.APP, ResourceType.GROUP])
async def test_live_approval_provisions_in_okta(engine, session, kind):
    okta_id = settings.okta_test_app_id if kind is ResourceType.APP else settings.okta_test_group_id
    requester = User(
        okta_id=settings.okta_test_user_id,
        email="live.requester@test.invalid",
        display_name="Live requester",
    )
    approver = User(
        okta_id="00u-live-approver",
        email="live.approver@test.invalid",
        display_name="Live approver",
        is_approver=True,
    )
    resource = Resource(okta_id=okta_id, type=kind, name=f"Live {kind.value}")
    session.add_all([requester, approver, resource])
    await session.commit()

    gateway = HttpxOktaGateway.from_settings(settings)
    notifier = RecordingNotifier()
    app_settings = settings.model_copy(update={"app_env": "test", "approver_email": None})
    app = create_app(
        settings=app_settings,
        session_factory=create_session_factory(engine),
        gateway=gateway,
        notifier=notifier,
    )
    ref = ResourceRef(kind, okta_id)
    had_access_before = await gateway.has_access(requester.okta_id, ref)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
            created = await api.post(
                "/api/v1/requests",
                json={"resource_id": resource.id, "justification": "Live pipeline test run"},
                headers=as_user(requester),
            )
            request_id = created.json()["id"]
            decided = await api.post(
                f"/api/v1/requests/{request_id}/decide",
                json={"decision": "approve"},
                headers=as_user(approver),
            )
            assert decided.status_code == 202
            await app.state.runner.drain()

            final = (
                await api.get(f"/api/v1/requests/{request_id}", headers=as_user(approver))
            ).json()
            assert final["status"] == "provisioned", final["failure_reason"]
            assert await gateway.has_access(requester.okta_id, ref)
            assert [n.kind for n in notifier.sent] == ["provisioned"]
    finally:
        if not had_access_before:
            if kind is ResourceType.APP:
                await gateway.unassign_user_from_app(requester.okta_id, okta_id)
            else:
                await gateway.remove_user_from_group(requester.okta_id, okta_id)
        await gateway.aclose()
    if not had_access_before:
        async with HttpxOktaGateway.from_settings(settings) as check:
            assert not await check.has_access(requester.okta_id, ref)
