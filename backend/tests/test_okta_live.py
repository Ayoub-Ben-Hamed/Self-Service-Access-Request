"""Opt-in tests against a real Okta org. Run with: python -m pytest -m live

They need OKTA_DOMAIN, OKTA_API_TOKEN, OKTA_TEST_USER_ID, OKTA_TEST_APP_ID and
OKTA_TEST_GROUP_ID (in .env). Each test records whether the test user already had the
access, and removes it afterwards only if the test granted it. Use a throwaway user.
"""

import pytest

from app.config import get_settings
from app.models import ResourceType
from app.okta import ResourceRef, provision_access
from app.okta.client import HttpxOktaGateway
from app.okta.validation import check_resource, check_user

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


@pytest.fixture
async def gateway():
    gw = HttpxOktaGateway.from_settings(settings)
    yield gw
    await gw.aclose()


async def test_token_and_test_ids_are_valid(gateway):
    admin = await gateway.get_current_admin()
    assert admin.status == "ACTIVE"
    assert (await check_user(gateway, settings.okta_test_user_id)).ok
    assert (await check_resource(gateway, ResourceType.APP, settings.okta_test_app_id)).ok
    assert (await check_resource(gateway, ResourceType.GROUP, settings.okta_test_group_id)).ok


async def test_unknown_ids_are_not_found(gateway):
    assert await gateway.get_user("00uDoesNotExist00000") is None
    assert await gateway.get_app("0oaDoesNotExist00000") is None
    assert await gateway.get_group("00gDoesNotExist00000") is None


@pytest.mark.parametrize("kind", [ResourceType.APP, ResourceType.GROUP])
async def test_provision_is_idempotent_and_cleaned_up(gateway, kind):
    user = settings.okta_test_user_id
    resource_id = (
        settings.okta_test_app_id if kind is ResourceType.APP else settings.okta_test_group_id
    )
    ref = ResourceRef(kind, resource_id)
    had_access_before = await gateway.has_access(user, ref)
    try:
        first = await provision_access(gateway, user, ref)
        assert first.success, first.detail
        assert first.already_had_access is had_access_before
        assert await gateway.has_access(user, ref)

        second = await provision_access(gateway, user, ref)
        assert second.success and second.already_had_access

        # The direct write path also treats a repeat as success. Only exercised on access the
        # test granted itself: a direct POST on a group-based app assignment would turn it
        # into a direct (USER) assignment, changing state the test does not own (D-045).
        if not had_access_before:
            if kind is ResourceType.APP:
                direct = await gateway.assign_user_to_app(user, resource_id)
            else:
                direct = await gateway.add_user_to_group(user, resource_id)
            assert direct.success, direct.detail
    finally:
        if not had_access_before:
            if kind is ResourceType.APP:
                await gateway.unassign_user_from_app(user, resource_id)
            else:
                await gateway.remove_user_from_group(user, resource_id)
    if not had_access_before:
        assert not await gateway.has_access(user, ref)
