"""API tests through an async HTTP client. Scenario ids refer to the scenario list."""

import pytest
from sqlalchemy import update

from app.models import AccessRequest, RequestStatus
from tests.conftest import as_user

pytestmark = pytest.mark.asyncio

REASON = "Need it for quarterly expense reports"


async def create(client, user, resource, justification=REASON):
    return await client.post(
        "/api/v1/requests",
        json={"resource_id": resource.id, "justification": justification},
        headers=as_user(user),
    )


async def decide(client, user, request_id, decision, note=None):
    body = {"decision": decision} if note is None else {"decision": decision, "note": note}
    return await client.post(
        f"/api/v1/requests/{request_id}/decide", json=body, headers=as_user(user)
    )


async def audit_types(client, user, request_id):
    response = await client.get(f"/api/v1/requests/{request_id}/audit", headers=as_user(user))
    assert response.status_code == 200
    return [event["event_type"] for event in response.json()]


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert body["error"]["message"]


# --- System and identity ---------------------------------------------------------------


async def test_health(client):
    response = await client.get("/api/v1/health")
    assert response.json() == {"status": "ok", "database": "ok", "okta": "injected"}


async def test_missing_identity_header(client, alice):
    assert_error(await client.get("/api/v1/users/me"), 401, "missing_identity")


@pytest.mark.parametrize(("value", "code"), [("abc", "invalid_identity"), ("999", "unknown_user")])
async def test_bad_identity_header(client, alice, value, code):
    response = await client.get("/api/v1/users/me", headers={"X-Demo-User-Id": value})
    assert_error(response, 401, code)


async def test_demo_identity_is_refused_in_production(client, settings, alice):
    settings.app_env = "production"
    response = await client.get("/api/v1/users/me", headers=as_user(alice))
    assert_error(response, 401, "authentication_not_configured")


async def test_users_and_me(client, alice, bob):
    users = (await client.get("/api/v1/users")).json()
    assert [u["email"] for u in users] == ["alice@example.com", "bob@example.com"]
    me = (await client.get("/api/v1/users/me", headers=as_user(bob))).json()
    assert me["is_approver"] is True


async def test_resources_lists_only_active(client, alice, expense_app, finance_group, legacy_app):
    response = await client.get("/api/v1/resources", headers=as_user(alice))
    assert [r["name"] for r in response.json()] == ["Expense App", "Finance Readers"]


async def test_unknown_route_uses_error_shape(client):
    assert_error(await client.get("/api/v1/nope"), 404, "not_found")


async def test_openapi_lists_every_endpoint(client):
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert set(paths) == {
        "/api/v1/health",
        "/api/v1/users",
        "/api/v1/users/me",
        "/api/v1/resources",
        "/api/v1/requests",
        "/api/v1/requests/{request_id}",
        "/api/v1/requests/{request_id}/decide",
        "/api/v1/requests/{request_id}/retry",
        "/api/v1/requests/{request_id}/audit",
    }


# --- Creating requests -----------------------------------------------------------------


async def test_create_request(client, alice, bob, expense_app):
    response = await create(client, alice, expense_app)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending"
    assert body["requester"]["id"] == alice.id
    assert body["approver"]["id"] == bob.id  # assigned at creation (APPROVER_EMAIL)
    assert body["resource"]["name"] == "Expense App"
    assert await audit_types(client, alice, body["id"]) == ["request.created"]


async def test_s8_duplicate_open_request_is_rejected(client, alice, bob, expense_app):
    first = (await create(client, alice, expense_app)).json()
    assert_error(await create(client, alice, expense_app), 409, "duplicate_open_request")

    # Once the first one is closed, a new request is accepted.
    await decide(client, bob, first["id"], "deny", "Not this quarter")
    assert (await create(client, alice, expense_app)).status_code == 201


async def test_s8_duplicate_while_provisioning(client, alice, bob, expense_app):
    first = (await create(client, alice, expense_app)).json()
    await decide(client, bob, first["id"], "approve")
    assert_error(await create(client, alice, expense_app), 409, "duplicate_open_request")


async def test_s13_inactive_resource_is_rejected(client, alice, bob, legacy_app):
    assert_error(await create(client, alice, legacy_app), 422, "resource_inactive")


async def test_unknown_resource_is_rejected(client, alice, bob):
    response = await client.post(
        "/api/v1/requests",
        json={"resource_id": 4242, "justification": REASON},
        headers=as_user(alice),
    )
    assert_error(response, 422, "unknown_resource")


async def test_short_justification_gives_field_details(client, alice, bob, expense_app):
    response = await create(client, alice, expense_app, justification="pls")
    assert_error(response, 422, "validation_error")
    assert response.json()["error"]["details"][0]["field"] == "body.justification"


async def test_no_approver_available(client, alice, expense_app):
    assert_error(await create(client, alice, expense_app), 409, "no_approver_available")


# --- Deciding --------------------------------------------------------------------------


async def test_s3_deny_with_note(client, alice, bob, expense_app, dispatcher):
    request_id = (await create(client, alice, expense_app)).json()["id"]

    response = await decide(client, bob, request_id, "deny", "Use the shared report instead")
    assert response.status_code == 200
    assert response.json()["status"] == "denied"

    seen_by_alice = (
        await client.get(f"/api/v1/requests/{request_id}", headers=as_user(alice))
    ).json()
    assert seen_by_alice["decision_note"] == "Use the shared report instead"
    assert seen_by_alice["decided_at"] is not None
    assert dispatcher.dispatched == []  # nothing goes to provisioning, so nothing to Okta
    assert await audit_types(client, alice, request_id) == ["request.created", "request.denied"]


async def test_s3_deny_without_note_is_rejected(client, alice, bob, expense_app):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    assert_error(await decide(client, bob, request_id, "deny"), 422, "validation_error")


async def test_approve_hands_off_to_provisioning(client, alice, bob, expense_app, dispatcher):
    request_id = (await create(client, alice, expense_app)).json()["id"]

    response = await decide(client, bob, request_id, "approve")
    assert response.status_code == 202
    assert response.json()["status"] == "provisioning"
    assert dispatcher.dispatched == [request_id]
    assert await audit_types(client, bob, request_id) == ["request.created", "request.approved"]


@pytest.mark.parametrize("second", ["approve", "deny"])
async def test_s6_second_decision_is_rejected(client, alice, bob, expense_app, dispatcher, second):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    await decide(client, bob, request_id, "approve")

    assert_error(await decide(client, bob, request_id, second, "again"), 409, "invalid_transition")
    assert dispatcher.dispatched == [request_id]
    assert await audit_types(client, bob, request_id) == ["request.created", "request.approved"]


async def test_s7_approver_cannot_approve_own_request(client, bob, dave, expense_app):
    created = (await create(client, bob, expense_app)).json()
    assert created["approver"]["id"] == dave.id  # routed to the other approver

    assert_error(
        await decide(client, bob, created["id"], "approve"), 403, "self_approval_forbidden"
    )
    current = (await client.get(f"/api/v1/requests/{created['id']}", headers=as_user(bob))).json()
    assert current["status"] == "pending"


async def test_s7_sole_approver_cannot_open_a_request_nobody_could_review(client, bob, expense_app):
    assert_error(await create(client, bob, expense_app), 409, "no_approver_available")


async def test_s12_non_approver_cannot_decide(client, alice, bob, carol, expense_app):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    assert_error(await decide(client, carol, request_id, "approve"), 403, "not_an_approver")
    assert_error(await decide(client, alice, request_id, "approve"), 403, "not_an_approver")


async def test_other_approver_cannot_decide(client, alice, bob, dave, expense_app):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    assert_error(await decide(client, dave, request_id, "approve"), 403, "not_assigned_approver")


async def test_decide_unknown_request(client, bob):
    assert_error(await decide(client, bob, 4242, "approve"), 404, "request_not_found")


# --- Retry -----------------------------------------------------------------------------


async def test_s14_retry_only_from_failed(client, session, alice, bob, expense_app, dispatcher):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    retry_url = f"/api/v1/requests/{request_id}/retry"
    assert_error(await client.post(retry_url, headers=as_user(bob)), 409, "invalid_transition")

    # Simulate a provisioning failure (module 5 will do this for real).
    await session.execute(
        update(AccessRequest)
        .where(AccessRequest.id == request_id)
        .values(status=RequestStatus.FAILED, failure_reason="E0000006 forbidden")
    )
    await session.commit()

    assert_error(await client.post(retry_url, headers=as_user(alice)), 403, "not_an_approver")
    response = await client.post(retry_url, headers=as_user(bob))
    assert response.status_code == 202
    assert response.json()["status"] == "provisioning"
    assert dispatcher.dispatched == [request_id]
    assert (await audit_types(client, bob, request_id))[-1] == "request.retried"


# --- Visibility (S16) ------------------------------------------------------------------


async def test_s16_only_requester_and_approvers_see_a_request(
    client, alice, bob, carol, expense_app
):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    for user in (alice, bob):
        assert (
            await client.get(f"/api/v1/requests/{request_id}", headers=as_user(user))
        ).is_success
    for path in (f"/api/v1/requests/{request_id}", f"/api/v1/requests/{request_id}/audit"):
        assert_error(await client.get(path, headers=as_user(carol)), 404, "request_not_found")


async def test_inbox_filter_by_approver(client, alice, bob, carol, dave, expense_app):
    await create(client, alice, expense_app)  # assigned to bob (APPROVER_EMAIL)
    own = (await create(client, bob, expense_app)).json()  # goes to dave (no self-review)
    inbox = await client.get(
        f"/api/v1/requests?approver_id={dave.id}&status=pending", headers=as_user(dave)
    )
    assert [r["id"] for r in inbox.json()] == [own["id"]]


async def test_audit_events_name_the_actor(client, alice, bob, expense_app):
    request_id = (await create(client, alice, expense_app)).json()["id"]
    await decide(client, bob, request_id, "deny", "No")
    events = (
        await client.get(f"/api/v1/requests/{request_id}/audit", headers=as_user(alice))
    ).json()
    assert [e["actor"]["display_name"] for e in events] == ["Alice", "Bob"]


async def test_list_is_scoped_and_filterable(client, alice, bob, carol, expense_app, finance_group):
    a1 = (await create(client, alice, expense_app)).json()["id"]
    await create(client, alice, finance_group)
    await create(client, carol, expense_app)
    await decide(client, bob, a1, "deny", "No")

    def ids(response):
        return sorted(r["requester"]["email"] for r in response.json())

    assert ids(await client.get("/api/v1/requests", headers=as_user(alice))) == [
        "alice@example.com",
        "alice@example.com",
    ]
    assert len((await client.get("/api/v1/requests", headers=as_user(bob))).json()) == 3
    pending = await client.get("/api/v1/requests?status=pending", headers=as_user(bob))
    assert ids(pending) == ["alice@example.com", "carol@example.com"]
    assert_error(
        await client.get("/api/v1/requests?status=approved", headers=as_user(bob)),
        422,
        "validation_error",
    )
