"""The real httpx gateway against mocked Okta responses (respx). No network.

Scenario ids (S1, S2, S4, S9, S10) refer to the scenario list; these are the integration
parts. The full flows through the API come with module 5.
"""

import json
import logging

import httpx
import pytest
import respx

from app.config import Settings
from app.models import ResourceType
from app.okta import (
    OktaAuthError,
    OktaError,
    OktaForbiddenError,
    OktaInvalidIdError,
    OktaUnavailableError,
    ResourceRef,
    provision_access,
)
from app.okta.client import HttpxOktaGateway, normalize_domain

DOMAIN = "dev-test.okta.com"
BASE = f"https://{DOMAIN}/api/v1"
TOKEN = "00TEST-super-secret-token-value"
USER = "00u1alice00000000000"  # real Okta ids: 3-char prefix + 17 letters or digits
APP = "0oa1expense000000000"
GROUP = "00g1finance000000000"
NOW = 1_000_000.0


def okta_error(status: int, code: str, summary: str, **headers: str) -> httpx.Response:
    body = {"errorCode": code, "errorSummary": summary, "errorLink": code, "errorId": "oae1"}
    return httpx.Response(status, json=body, headers={"X-Okta-Request-Id": "req-123", **headers})


def rate_limited(reset_in: int = 5) -> httpx.Response:
    return okta_error(
        429,
        "E0000047",
        "API call exceeded rate limit due to too many requests.",
        **{"X-Rate-Limit-Reset": str(int(NOW) + reset_in), "X-Rate-Limit-Remaining": "0"},
    )


USER_JSON = {
    "id": USER,
    "status": "ACTIVE",
    "profile": {"login": "alice@example.com", "email": "alice@example.com", "firstName": "Alice"},
}


class Sleeper:
    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


@pytest.fixture
def sleeper() -> Sleeper:
    return Sleeper()


@pytest.fixture
async def gateway(sleeper):
    gw = HttpxOktaGateway(
        DOMAIN, TOKEN, max_attempts=3, max_backoff_seconds=30, sleep=sleeper, clock=lambda: NOW
    )
    yield gw
    await gw.aclose()


@pytest.fixture
def okta():
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        yield router


# --- Setup ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw", ["dev-test.okta.com", "https://dev-test.okta.com", "https://dev-test.okta.com/"]
)
def test_domain_is_normalized(raw):
    assert normalize_domain(raw) == DOMAIN


@pytest.mark.parametrize("raw", ["", "dev-test.okta.com/api/v1", "two words"])
def test_bad_domain_is_rejected(raw):
    with pytest.raises(ValueError, match="OKTA_DOMAIN"):
        normalize_domain(raw)


async def test_requests_use_ssws_header(gateway, okta):
    route = okta.get(f"/users/{USER}").respond(200, json=USER_JSON)
    await gateway.get_user(USER)
    request = route.calls.last.request
    assert request.headers["Authorization"] == f"SSWS {TOKEN}"
    assert request.headers["Accept"] == "application/json"


# --- Reads ------------------------------------------------------------------------------


async def test_get_user(gateway, okta):
    okta.get(f"/users/{USER}").respond(200, json=USER_JSON)
    user = await gateway.get_user(USER)
    assert (user.id, user.email, user.status, user.display_name) == (
        USER,
        "alice@example.com",
        "ACTIVE",
        "Alice",
    )


@pytest.mark.parametrize(("status", "code"), [(404, "E0000007"), (410, "E0000156")])
async def test_missing_user_is_none(gateway, okta, status, code):
    okta.get("/users/00u404missing0000000").mock(return_value=okta_error(status, code, "Not found"))
    assert await gateway.get_user("00u404missing0000000") is None


async def test_bad_token_raises_auth_error(gateway, okta):
    okta.get(f"/users/{USER}").mock(
        return_value=okta_error(401, "E0000011", "Invalid token provided")
    )
    with pytest.raises(OktaAuthError) as exc:
        await gateway.get_user(USER)
    assert exc.value.error_code == "E0000011"
    assert exc.value.request_id == "req-123"


async def test_missing_permission_raises_forbidden(gateway, okta):
    okta.get(f"/apps/{APP}").mock(return_value=okta_error(403, "E0000006", "No permission"))
    with pytest.raises(OktaForbiddenError):
        await gateway.get_app(APP)


async def test_find_user_by_email_uses_exact_filter(gateway, okta):
    route = okta.get("/users").respond(200, json=[USER_JSON])
    user = await gateway.find_user_by_email("alice@example.com")
    assert user.id == USER
    assert route.calls.last.request.url.params["filter"] == 'profile.email eq "alice@example.com"'


async def test_find_user_by_email_none_and_ambiguous(gateway, okta):
    okta.get("/users").mock(
        side_effect=[httpx.Response(200, json=[]), httpx.Response(200, json=[USER_JSON, USER_JSON])]
    )
    assert await gateway.find_user_by_email("nobody@example.com") is None
    with pytest.raises(OktaError, match="More than one"):
        await gateway.find_user_by_email("alice@example.com")


async def test_get_app_and_group(gateway, okta):
    okta.get(f"/apps/{APP}").respond(200, json={"id": APP, "label": "Expense", "status": "ACTIVE"})
    okta.get(f"/groups/{GROUP}").respond(
        200, json={"id": GROUP, "type": "OKTA_GROUP", "profile": {"name": "Finance Readers"}}
    )
    assert (await gateway.get_app(APP)).label == "Expense"
    group = await gateway.get_group(GROUP)
    assert (group.name, group.type) == ("Finance Readers", "OKTA_GROUP")


# --- has_access -------------------------------------------------------------------------


async def test_app_access_check(gateway, okta):
    okta.get(f"/apps/{APP}/users/{USER}").mock(
        side_effect=[
            httpx.Response(200, json={"id": USER}),
            okta_error(404, "E0000007", "Not found"),
        ]
    )
    ref = ResourceRef(ResourceType.APP, APP)
    assert await gateway.has_access(USER, ref) is True
    assert await gateway.has_access(USER, ref) is False


async def test_group_membership_follows_pagination(gateway, okta):
    next_url = f"{BASE}/users/{USER}/groups?after=cursor1&limit=200"
    okta.get(f"/users/{USER}/groups", params={"after": "cursor1"}).respond(
        200, json=[{"id": GROUP}]
    )
    okta.get(f"/users/{USER}/groups", params={"limit": "200"}).respond(
        200, json=[{"id": "00gOther"}], headers={"Link": f'<{next_url}>; rel="next"'}
    )
    assert await gateway.has_access(USER, ResourceRef(ResourceType.GROUP, GROUP)) is True


async def test_group_membership_false_without_next_page(gateway, okta):
    okta.get(f"/users/{USER}/groups").respond(200, json=[{"id": "00gOther"}])
    assert await gateway.has_access(USER, ResourceRef(ResourceType.GROUP, GROUP)) is False


async def test_pagination_never_follows_another_host(gateway, okta):
    okta.get(f"/users/{USER}/groups").respond(
        200, json=[], headers={"Link": '<https://evil.example.com/next>; rel="next"'}
    )
    with pytest.raises(OktaError, match="points elsewhere"):
        await gateway.has_access(USER, ResourceRef(ResourceType.GROUP, GROUP))


# --- Writes: success paths (S1, S2, S9) ---------------------------------------------------


async def test_s1_assign_user_to_app(gateway, okta):
    route = okta.post(f"/apps/{APP}/users").respond(200, json={"id": USER, "scope": "USER"})
    result = await gateway.assign_user_to_app(USER, APP)
    assert result.success and not result.already_had_access
    assert json.loads(route.calls.last.request.content) == {"id": USER, "scope": "USER"}


async def test_s2_add_user_to_group(gateway, okta):
    route = okta.put(f"/groups/{GROUP}/users/{USER}").respond(204)
    result = await gateway.add_user_to_group(USER, GROUP)
    assert result.success
    assert route.called


async def test_s9_already_assigned_is_success(gateway, okta):
    okta.post(f"/apps/{APP}/users").mock(
        return_value=okta_error(
            409, "E0000062", "The specified user is already assigned to the application."
        )
    )
    result = await gateway.assign_user_to_app(USER, APP)
    assert result.success and result.already_had_access


async def test_s9_provision_skips_write_when_access_exists(gateway, okta):
    okta.get(f"/apps/{APP}/users/{USER}").respond(200, json={"id": USER})
    write = okta.post(f"/apps/{APP}/users").respond(200, json={})
    result = await provision_access(gateway, USER, ResourceRef(ResourceType.APP, APP))
    assert result.success and result.already_had_access
    assert not write.called


async def test_s1_provision_writes_when_access_missing(gateway, okta):
    okta.get(f"/apps/{APP}/users/{USER}").mock(
        return_value=okta_error(404, "E0000007", "Not found")
    )
    write = okta.post(f"/apps/{APP}/users").respond(200, json={"id": USER})
    result = await provision_access(gateway, USER, ResourceRef(ResourceType.APP, APP))
    assert result.success and not result.already_had_access
    assert write.called


# --- Writes: failure mapping (S4) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (403, "E0000006", "lacks permission"),
        (403, "E0000117", "inactive"),
        (404, "E0000007", "not found"),
        (400, "E0000001", "invalid"),
        (401, "E0000011", "API token"),
        (405, "E0000076", "masters user profiles"),
    ],
)
async def test_s4_okta_errors_become_failed_results(gateway, okta, sleeper, status, code, expected):
    okta.post(f"/apps/{APP}/users").mock(return_value=okta_error(status, code, "summary text"))
    result = await gateway.assign_user_to_app(USER, APP)
    assert not result.success
    assert not result.retryable
    assert (result.http_status, result.okta_error_code) == (status, code)
    assert result.detail.startswith(code)
    assert expected in result.detail
    assert "req-123" in result.detail  # Okta request id helps support cases
    assert sleeper.waits == []  # non-retryable: one attempt only


async def test_provision_reports_check_failure_without_raising(gateway, okta):
    okta.get(f"/users/{USER}/groups").mock(return_value=okta_error(403, "E0000006", "No"))
    result = await provision_access(gateway, USER, ResourceRef(ResourceType.GROUP, GROUP))
    assert not result.success and result.okta_error_code == "E0000006"


# --- Retry policy (S10) -----------------------------------------------------------------------


async def test_s10_rate_limit_then_success(gateway, okta, sleeper):
    okta.post(f"/apps/{APP}/users").mock(
        side_effect=[rate_limited(5), rate_limited(5), httpx.Response(200, json={"id": USER})]
    )
    result = await gateway.assign_user_to_app(USER, APP)
    assert result.success
    assert result.attempts == 3
    assert [f.error_code for f in result.failed_attempts] == ["E0000047", "E0000047"]
    assert sleeper.waits == [6.0, 6.0]  # until X-Rate-Limit-Reset, plus 1 second


async def test_s10_rate_limit_exhausted(gateway, okta, sleeper):
    route = okta.put(f"/groups/{GROUP}/users/{USER}").mock(return_value=rate_limited(3600))
    result = await gateway.add_user_to_group(USER, GROUP)
    assert not result.success
    assert result.retryable
    assert result.okta_error_code == "E0000047"
    assert route.call_count == 3  # bounded: OKTA_MAX_ATTEMPTS
    assert sleeper.waits == [30, 30]  # capped by OKTA_MAX_BACKOFF_SECONDS
    assert result.retry_after_seconds == 30


async def test_rate_limit_falls_back_to_retry_after(gateway, okta, sleeper):
    okta.put(f"/groups/{GROUP}/users/{USER}").mock(
        side_effect=[
            httpx.Response(429, json={"errorCode": "E0000047"}, headers={"Retry-After": "2"}),
            httpx.Response(204),
        ]
    )
    assert (await gateway.add_user_to_group(USER, GROUP)).success
    assert sleeper.waits == [2.0]


async def test_server_error_uses_exponential_backoff(gateway, okta, sleeper):
    okta.put(f"/groups/{GROUP}/users/{USER}").mock(
        side_effect=[httpx.Response(503), httpx.Response(502), httpx.Response(204)]
    )
    assert (await gateway.add_user_to_group(USER, GROUP)).success
    assert sleeper.waits == [1.0, 2.0]


async def test_timeouts_end_in_retryable_failure(gateway, okta, sleeper):
    okta.post(f"/apps/{APP}/users").mock(side_effect=httpx.ConnectTimeout("timed out"))
    result = await gateway.assign_user_to_app(USER, APP)
    assert not result.success and result.retryable
    assert result.http_status is None
    assert "did not respond" in result.detail
    assert len(sleeper.waits) == 2


async def test_read_rate_limit_exhausted_raises_unavailable(gateway, okta):
    okta.get(f"/users/{USER}").mock(return_value=rate_limited())
    with pytest.raises(OktaUnavailableError) as exc:
        await gateway.get_user(USER)
    assert exc.value.retryable


# --- Cleanup --------------------------------------------------------------------------------


async def test_cleanup_calls(gateway, okta):
    unassign = okta.delete(f"/apps/{APP}/users/{USER}").respond(204)
    remove = okta.delete(f"/groups/{GROUP}/users/{USER}").respond(
        404, json={"errorCode": "E0000007"}
    )
    await gateway.unassign_user_from_app(USER, APP)
    await gateway.remove_user_from_group(USER, GROUP)  # already gone is fine
    assert unassign.calls.last.request.url.params["sendEmail"] == "false"
    assert remove.called


async def test_cleanup_failure_raises(gateway, okta):
    okta.delete(f"/apps/{APP}/users/{USER}").mock(return_value=okta_error(403, "E0000006", "No"))
    with pytest.raises(OktaForbiddenError):
        await gateway.unassign_user_from_app(USER, APP)


# --- The token never leaks ------------------------------------------------------------------


ERROR_RESPONSES = [
    okta_error(401, "E0000011", "Invalid token provided"),
    okta_error(403, "E0000006", "You do not have permission"),
    okta_error(404, "E0000007", "Not found"),
    okta_error(400, "E0000001", "API validation failed"),
    rate_limited(),
    httpx.Response(500, text="Internal error"),
]


async def test_token_never_appears_in_errors_results_or_logs(gateway, okta, caplog):
    caplog.set_level(logging.DEBUG)
    texts: list[str] = [repr(gateway)]

    for response in [*ERROR_RESPONSES, httpx.ReadTimeout("slow")]:
        okta.routes.clear()
        mock = (
            {"side_effect": response}
            if isinstance(response, Exception)
            else {"return_value": response}
        )
        okta.get(f"/users/{USER}").mock(**mock)
        okta.post(f"/apps/{APP}/users").mock(**mock)
        okta.get(f"/users/{USER}/groups").mock(**mock)

        try:
            await gateway.get_user(USER)
        except OktaError as exc:
            texts += [str(exc), repr(exc)]
        result = await gateway.assign_user_to_app(USER, APP)
        texts += [result.detail, repr(result)]
        result = await provision_access(gateway, USER, ResourceRef(ResourceType.GROUP, GROUP))
        texts += [result.detail, repr(result)]

    texts.append(caplog.text)
    leaks = [t for t in texts if TOKEN in t]
    assert leaks == []
    assert "E0000011" in " ".join(texts)  # sanity: the error paths really ran


def test_settings_and_gateway_repr_hide_token():
    settings = Settings(_env_file=None, okta_domain=DOMAIN, okta_api_token=TOKEN)
    gateway = HttpxOktaGateway.from_settings(settings)
    assert TOKEN not in repr(settings)
    assert TOKEN not in repr(gateway)


# --- Module 6: id formats and the remaining error branches ---------------------------------


@pytest.mark.parametrize("bad_user", ["00u-demo-alice", "sim-user-alice", "0oa1expense000000000"])
async def test_invalid_ids_fail_clearly_without_calling_okta(gateway, okta, bad_user):
    route = okta.route().respond(200)

    result = await gateway.assign_user_to_app(bad_user, APP)
    assert not result.success and not result.retryable
    assert result.detail.startswith(f"{bad_user!r} is not an Okta user id")
    result = await provision_access(gateway, bad_user, ResourceRef(ResourceType.GROUP, GROUP))
    assert "is not an Okta user id" in result.detail
    assert "did not respond" not in result.detail
    with pytest.raises(OktaInvalidIdError):
        await gateway.get_user(bad_user)
    assert not route.called


async def test_invalid_resource_ids_are_refused_for_every_call(gateway, okta):
    route = okta.route().respond(200)
    assert not (await gateway.add_user_to_group(USER, "00g-demo")).success
    for call in (
        gateway.get_app("0oa-demo"),
        gateway.get_group(APP),
        gateway.has_access(USER, ResourceRef(ResourceType.APP, GROUP)),
        gateway.unassign_user_from_app(USER, "x"),
        gateway.remove_user_from_group(USER, "x"),
    ):
        with pytest.raises(OktaInvalidIdError):
            await call
    assert not route.called


async def test_foreign_pagination_link_gives_an_accurate_reason(gateway, okta):
    # Before module 6 this read "Okta did not respond (timeout or network error)".
    okta.get(f"/users/{USER}/groups").respond(
        200, json=[], headers={"Link": '<https://evil.example.com/next>; rel="next"'}
    )
    result = await provision_access(gateway, USER, ResourceRef(ResourceType.GROUP, GROUP))
    assert not result.success and not result.retryable
    assert result.detail.startswith("Group membership check stopped: next link points elsewhere")


async def test_pagination_stops_after_max_pages(gateway, okta):
    next_url = f"{BASE}/users/{USER}/groups?after=again"
    okta.get(f"/users/{USER}/groups").respond(
        200, json=[{"id": "00gOther"}], headers={"Link": f'<{next_url}>; rel="next"'}
    )
    with pytest.raises(OktaError, match="too many pages"):
        await gateway.has_access(USER, ResourceRef(ResourceType.GROUP, GROUP))


async def test_network_errors_are_retried_then_fail_retryable(gateway, okta, sleeper):
    okta.post(f"/apps/{APP}/users").mock(side_effect=httpx.ConnectError("refused"))
    result = await gateway.assign_user_to_app(USER, APP)
    assert not result.success and result.retryable
    assert result.detail.startswith("Okta did not respond")
    assert "ConnectError" in result.detail
    assert sleeper.waits == [1.0, 2.0]


async def test_app_access_check_error_becomes_a_failed_result(gateway, okta):
    okta.get(f"/apps/{APP}/users/{USER}").mock(
        return_value=okta_error(403, "E0000006", "You do not have permission")
    )
    result = await provision_access(gateway, USER, ResourceRef(ResourceType.APP, APP))
    assert not result.success
    assert result.okta_error_code == "E0000006"


async def test_error_without_okta_body_is_described_by_status(gateway, okta):
    okta.post(f"/apps/{APP}/users").respond(400, html="<html>Bad Request</html>")
    result = await gateway.assign_user_to_app(USER, APP)
    assert result.detail == "Okta returned HTTP 400"
    okta.post(f"/apps/{APP}/users").respond(400, json=["not", "an", "object"])
    assert (await gateway.assign_user_to_app(USER, APP)).okta_error_code is None


async def test_token_check_and_missing_objects(gateway, okta):
    okta.get("/users/me").respond(200, json=USER_JSON)
    assert (await gateway.get_current_admin()).login == "alice@example.com"
    okta.get(f"/apps/{APP}").respond(404, json={"errorCode": "E0000007"})
    okta.get(f"/groups/{GROUP}").respond(404, json={"errorCode": "E0000007"})
    assert await gateway.get_app(APP) is None
    assert await gateway.get_group(GROUP) is None
    okta.get("/users/me").respond(404)
    with pytest.raises(OktaError, match="Token check failed"):
        await gateway.get_current_admin()
