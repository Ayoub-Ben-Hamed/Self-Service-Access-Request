"""The in-memory fake behaves like the real gateway, and the validation helpers work."""

import pytest

from app.models import ResourceType
from app.okta import OktaAuthError, OktaUnavailableError, ResourceRef, provision_access
from app.okta.fake import Failure, FakeOktaGateway
from app.okta.validation import check_resource, check_user

pytestmark = pytest.mark.asyncio

APP = ResourceRef(ResourceType.APP, "0oa1")
GROUP = ResourceRef(ResourceType.GROUP, "00g1")


@pytest.fixture
def fake() -> FakeOktaGateway:
    gw = FakeOktaGateway(max_attempts=3)
    gw.add_user("00u1", "alice@example.com")
    gw.add_app("0oa1", "Expense App")
    gw.add_group("00g1", "Finance Readers")
    return gw


async def test_s1_app_assignment(fake):
    result = await provision_access(fake, "00u1", APP)
    assert result.success and not result.already_had_access
    assert ("0oa1", "00u1") in fake.app_assignments


async def test_s2_group_membership(fake):
    assert (await provision_access(fake, "00u1", GROUP)).success
    assert ("00g1", "00u1") in fake.group_members


async def test_s9_existing_access_skips_the_write(fake):
    fake.app_assignments.add(("0oa1", "00u1"))
    result = await provision_access(fake, "00u1", APP)
    assert result.success and result.already_had_access
    assert fake.calls_to("assign_user_to_app") == []


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (Failure.FORBIDDEN, "E0000006"),
        (Failure.NOT_FOUND, "E0000007"),
        (Failure.UNAUTHORIZED, "E0000011"),
    ],
)
async def test_s4_injected_errors(fake, failure, code):
    fake.fail_next("assign_user_to_app", failure)
    result = await provision_access(fake, "00u1", APP)
    assert not result.success and not result.retryable
    assert result.okta_error_code == code
    assert fake.app_assignments == set()


async def test_s10_rate_limit_within_budget_succeeds(fake):
    fake.fail_next("add_user_to_group", Failure.RATE_LIMITED, times=2)
    result = await provision_access(fake, "00u1", GROUP)
    assert result.success
    assert result.attempts == 3


async def test_s10_rate_limit_beyond_budget_fails(fake):
    fake.fail_next("add_user_to_group", Failure.RATE_LIMITED, times=3)
    result = await provision_access(fake, "00u1", GROUP)
    assert not result.success and result.retryable
    assert result.okta_error_code == "E0000047"
    assert len(result.failed_attempts) == 2


async def test_timeout_is_retryable(fake):
    fake.fail_next("assign_user_to_app", Failure.TIMEOUT, times=3)
    result = await provision_access(fake, "00u1", APP)
    assert not result.success and result.retryable and result.http_status is None


async def test_unknown_app_fails_with_not_found(fake):
    result = await provision_access(fake, "00u1", ResourceRef(ResourceType.APP, "0oaGone"))
    assert result.okta_error_code == "E0000007"


async def test_inactive_user_cannot_be_assigned(fake):
    fake.add_user("00u2", "bob@example.com", status="SUSPENDED")
    assert (await provision_access(fake, "00u2", APP)).okta_error_code == "E0000117"


async def test_read_failures_raise_like_the_real_client(fake):
    fake.fail_next("get_user", Failure.UNAUTHORIZED)
    with pytest.raises(OktaAuthError):
        await fake.get_user("00u1")
    fake.fail_next("get_user", Failure.RATE_LIMITED, times=3)
    with pytest.raises(OktaUnavailableError):
        await fake.get_user("00u1")
    fake.fail_next("get_user", Failure.NOT_FOUND)
    assert await fake.get_user("00u1") is None
    assert (await fake.get_user("00u1")).email == "alice@example.com"


# --- Validation helpers -------------------------------------------------------------------


async def test_check_user(fake):
    assert (await check_user(fake, "00u1")).ok
    assert not (await check_user(fake, "00uMissing")).ok
    fake.add_user("00u3", "carol@example.com", status="STAGED")
    result = await check_user(fake, "00u3")
    assert not result.ok and "STAGED" in result.reason


async def test_check_resource(fake):
    assert (await check_resource(fake, ResourceType.APP, "0oa1")).ok
    assert (await check_resource(fake, ResourceType.GROUP, "00g1")).ok
    fake.add_app("0oa2", status="INACTIVE")
    fake.add_group("00g2", type="APP_GROUP")
    fake.add_group("00g3", type="BUILT_IN")
    assert not (await check_resource(fake, ResourceType.APP, "0oa2")).ok
    assert not (await check_resource(fake, ResourceType.APP, "0oaMissing")).ok
    for group_id in ("00g2", "00g3"):
        result = await check_resource(fake, ResourceType.GROUP, group_id)
        assert not result.ok and "cannot be changed" in result.reason


async def test_profile_master_app_is_rejected(fake):
    fake.add_app("0oaHR", "HR source", features=("PROFILE_MASTERING", "IMPORT_NEW_USERS"))
    check = await check_resource(fake, ResourceType.APP, "0oaHR")
    assert not check.ok and "profile master" in check.reason
    result = await provision_access(fake, "00u1", ResourceRef(ResourceType.APP, "0oaHR"))
    assert result.okta_error_code == "E0000076"
    assert not result.retryable
    assert "profile" in result.detail
