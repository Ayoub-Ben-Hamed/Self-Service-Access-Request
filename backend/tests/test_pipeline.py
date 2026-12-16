"""Approval to provisioning, end to end through the API, with the in-memory Okta fake.

Scenario ids refer to the scenario list. `runner.drain()` waits for the background work
that the decide call scheduled (the HTTP response itself never waits for Okta).
"""

import asyncio
import logging

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.db import create_session_factory
from app.main import create_app
from app.models import AccessRequest, RequestStatus, User, utcnow
from app.notifications import RecordingNotifier
from app.okta.fake import Failure, FakeOktaGateway
from tests.conftest import as_user

pytestmark = pytest.mark.asyncio

REASON = "Need it for quarterly expense reports"


@pytest.fixture
def fake() -> FakeOktaGateway:
    gw = FakeOktaGateway(max_attempts=3)
    for okta_id, email in [
        ("00u-alice", "alice@example.com"),
        ("00u-bob", "bob@example.com"),
        ("00u-carol", "carol@example.com"),
    ]:
        gw.add_user(okta_id, email)
    gw.add_app("0oa-expense", "Expense App")
    gw.add_group("00g-finance", "Finance Readers")
    return gw


@pytest.fixture
def notifier() -> RecordingNotifier:
    return RecordingNotifier()


@pytest.fixture
def app(engine, settings, fake, notifier):
    return create_app(
        settings=settings,
        session_factory=create_session_factory(engine),
        gateway=fake,
        notifier=notifier,
    )


@pytest.fixture
def runner(app):
    return app.state.runner


@pytest.fixture
async def api(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def request_and_approve(api, runner, requester, approver, resource) -> int:
    created = await api.post(
        "/api/v1/requests",
        json={"resource_id": resource.id, "justification": REASON},
        headers=as_user(requester),
    )
    request_id = created.json()["id"]
    decided = await api.post(
        f"/api/v1/requests/{request_id}/decide",
        json={"decision": "approve"},
        headers=as_user(approver),
    )
    assert decided.status_code == 202
    assert decided.json()["status"] == "provisioning"  # the response did not wait for Okta
    await runner.drain()
    return request_id


async def get(api, user, request_id) -> dict:
    return (await api.get(f"/api/v1/requests/{request_id}", headers=as_user(user))).json()


async def events(api, user, request_id) -> list[str]:
    response = await api.get(f"/api/v1/requests/{request_id}/audit", headers=as_user(user))
    return [e["event_type"] for e in response.json()]


# --- Happy paths (S1, S2) ---


async def test_s1_approved_app_is_assigned(api, runner, fake, notifier, alice, bob, expense_app):
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)

    request = await get(api, alice, request_id)
    assert request["status"] == "provisioned"
    assert request["provisioned_at"] is not None
    assert request["provisioning_attempts"] == 1
    assert ("0oa-expense", "00u-alice") in fake.app_assignments
    assert await events(api, alice, request_id) == [
        "request.created",
        "request.approved",
        "provisioning.succeeded",
    ]
    assert [(n.kind, n.recipient) for n in notifier.sent] == [("provisioned", "alice@example.com")]


async def test_s2_approved_group_adds_member(api, runner, fake, alice, bob, finance_group):
    request_id = await request_and_approve(api, runner, alice, bob, finance_group)
    assert (await get(api, alice, request_id))["status"] == "provisioned"
    assert ("00g-finance", "00u-alice") in fake.group_members


async def test_s9_existing_access_counts_as_success(api, runner, fake, alice, bob, expense_app):
    fake.app_assignments.add(("0oa-expense", "00u-alice"))
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)

    assert (await get(api, alice, request_id))["status"] == "provisioned"
    assert fake.calls_to("assign_user_to_app") == []
    audit = (await api.get(f"/api/v1/requests/{request_id}/audit", headers=as_user(bob))).json()
    assert audit[-1]["detail"]["already_had_access"] is True


# --- Failures (S4, S15, timeout, unexpected) ---


@pytest.mark.parametrize(
    ("failure", "code", "retryable"),
    [
        (Failure.FORBIDDEN, "E0000006", False),
        (Failure.NOT_FOUND, "E0000007", False),
        (Failure.TIMEOUT, None, True),
    ],
)
async def test_s4_okta_failure_ends_in_failed(
    api, runner, fake, notifier, alice, bob, expense_app, failure, code, retryable
):
    fake.fail_next("assign_user_to_app", failure, times=3)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)

    request = await get(api, bob, request_id)
    assert request["status"] == "failed"
    assert request["provisioned_at"] is None
    assert request["failure_reason"]
    if code:
        assert request["failure_reason"].startswith(code)
    audit = (await api.get(f"/api/v1/requests/{request_id}/audit", headers=as_user(bob))).json()
    assert audit[-1]["event_type"] == "provisioning.failed"
    assert audit[-1]["detail"]["okta_error_code"] == code
    assert audit[-1]["detail"]["retryable"] is retryable
    assert notifier.sent[-1].kind == "failed"
    assert notifier.sent[-1].recipient == "alice@example.com"


async def test_s15_not_found_is_not_retried(api, runner, fake, alice, bob, expense_app):
    fake.fail_next("assign_user_to_app", Failure.NOT_FOUND)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    assert (await get(api, bob, request_id))["provisioning_attempts"] == 1
    assert "provisioning.attempt_failed" not in await events(api, bob, request_id)


async def test_unexpected_error_never_leaves_request_in_provisioning(
    api, runner, fake, alice, bob, expense_app, monkeypatch
):
    async def explode(*_args):
        raise RuntimeError("bug")

    monkeypatch.setattr(fake, "has_access", explode)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    request = await get(api, bob, request_id)
    assert request["status"] == "failed"
    assert "Internal error" in request["failure_reason"]


# --- Rate limits (S10) ---


async def test_s10_rate_limit_retried_within_budget(api, runner, fake, alice, bob, expense_app):
    fake.fail_next("assign_user_to_app", Failure.RATE_LIMITED, times=2)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)

    request = await get(api, bob, request_id)
    assert request["status"] == "provisioned"
    assert request["provisioning_attempts"] == 3
    assert await events(api, bob, request_id) == [
        "request.created",
        "request.approved",
        "provisioning.attempt_failed",
        "provisioning.attempt_failed",
        "provisioning.succeeded",
    ]


async def test_s10_rate_limit_beyond_budget_fails(api, runner, fake, alice, bob, expense_app):
    fake.fail_next("assign_user_to_app", Failure.RATE_LIMITED, times=3)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    request = await get(api, bob, request_id)
    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("E0000047")


# --- Retry after failure (S5) ---


async def test_s5_retry_after_failure_succeeds(
    api, runner, fake, notifier, alice, bob, expense_app
):
    fake.fail_next("assign_user_to_app", Failure.FORBIDDEN)
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    assert (await get(api, bob, request_id))["status"] == "failed"

    retried = await api.post(f"/api/v1/requests/{request_id}/retry", headers=as_user(bob))
    assert retried.status_code == 202
    assert retried.json()["status"] == "provisioning"
    await runner.drain()

    request = await get(api, alice, request_id)
    assert request["status"] == "provisioned"
    assert request["failure_reason"] is None
    assert request["provisioning_attempts"] == 2
    assert await events(api, alice, request_id) == [
        "request.created",
        "request.approved",
        "provisioning.failed",
        "request.retried",
        "provisioning.succeeded",
    ]
    assert [n.kind for n in notifier.sent] == ["failed", "provisioned"]


async def test_retry_is_only_for_failed(api, runner, alice, bob, expense_app):
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)  # provisioned
    response = await api.post(f"/api/v1/requests/{request_id}/retry", headers=as_user(bob))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"


# --- Recovery after restart (S11) ---


async def test_s11_startup_recovers_stuck_requests(
    app, runner, session, fake, alice, bob, expense_app
):
    # Simulate a crash: the approval was committed, the worker never ran.
    stuck = AccessRequest(
        requester_id=alice.id,
        resource_id=expense_app.id,
        approver_id=bob.id,
        justification=REASON,
        status=RequestStatus.PROVISIONING,
        decided_at=utcnow(),
        provisioning_started_at=utcnow(),
    )
    session.add(stuck)
    await session.commit()

    async with app.router.lifespan_context(app):  # application startup
        await runner.drain()

    status = await session.scalar(select(AccessRequest.status).where(AccessRequest.id == stuck.id))
    assert status is RequestStatus.PROVISIONED
    assert ("0oa-expense", "00u-alice") in fake.app_assignments
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        assert await events(api, alice, stuck.id) == [
            "provisioning.recovered",
            "provisioning.succeeded",
        ]


async def test_s11_recovery_is_idempotent_if_okta_already_has_it(
    app, runner, session, fake, alice, bob, expense_app
):
    # The crash happened after Okta was called: the access already exists.
    fake.app_assignments.add(("0oa-expense", "00u-alice"))
    session.add(
        AccessRequest(
            requester_id=alice.id,
            resource_id=expense_app.id,
            approver_id=bob.id,
            justification=REASON,
            status=RequestStatus.PROVISIONING,
        )
    )
    await session.commit()
    async with app.router.lifespan_context(app):
        await runner.drain()
    assert fake.calls_to("assign_user_to_app") == []
    status = await session.scalar(select(AccessRequest.status))
    assert status is RequestStatus.PROVISIONED


# --- Idempotency and the HTTP boundary ---


async def test_duplicate_dispatch_provisions_once(api, runner, fake, alice, bob, expense_app):
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    calls = len(fake.calls_to("assign_user_to_app"))
    await asyncio.gather(runner.dispatch(request_id), runner.dispatch(request_id))
    await runner.drain()
    assert len(fake.calls_to("assign_user_to_app")) == calls  # already provisioned: no-op


async def test_deny_notifies_and_never_calls_okta(
    api, runner, fake, notifier, alice, bob, expense_app
):
    created = await api.post(
        "/api/v1/requests",
        json={"resource_id": expense_app.id, "justification": REASON},
        headers=as_user(alice),
    )
    await api.post(
        f"/api/v1/requests/{created.json()['id']}/decide",
        json={"decision": "deny", "note": "Not this quarter"},
        headers=as_user(bob),
    )
    await runner.drain()
    assert fake.calls == []
    assert [(n.kind, n.recipient) for n in notifier.sent] == [("denied", "alice@example.com")]
    assert "Not this quarter" in notifier.sent[0].body


async def test_logs_hold_only_truncated_okta_ids(api, runner, alice, bob, expense_app, caplog):
    caplog.set_level(logging.INFO, logger="app.provisioning")
    await request_and_approve(api, runner, alice, bob, expense_app)
    assert "Provisioning request" in caplog.text
    assert "00u-alice" not in caplog.text
    assert "0oa-expense" not in caplog.text


async def test_health_reports_okta_mode(api):
    assert (await api.get("/api/v1/health")).json()["okta"] == "injected"


async def test_unconfigured_okta_fails_grants_with_a_clear_reason(
    engine, settings, session, alice, bob, expense_app
):
    # D-049: without Okta settings the app starts, but nothing is shown as granted.
    app = create_app(settings=settings, session_factory=create_session_factory(engine))
    assert app.state.okta_mode == "unconfigured"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        assert (await api.get("/api/v1/health")).json()["okta"] == "unconfigured"
        request_id = await request_and_approve(api, app.state.runner, alice, bob, expense_app)
        request = await get(api, alice, request_id)
    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("Okta is not configured")
    assert "OKTA_SIMULATED=true" in request["failure_reason"]


async def test_simulated_mode_provisions_demo_ids(
    engine, settings, session, alice, bob, expense_app
):
    settings = settings.model_copy(update={"okta_simulated": True})
    app = create_app(settings=settings, session_factory=create_session_factory(engine))
    assert app.state.okta_mode == "simulated"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        request_id = await request_and_approve(api, app.state.runner, alice, bob, expense_app)
        assert (await get(api, alice, request_id))["status"] == "provisioned"
    assert await session.scalar(select(User.id).where(User.id == alice.id))


# --- Module 6: races inside the runner ---------------------------------------------------


async def finish_elsewhere(engine, request_id: int, status: RequestStatus) -> None:
    """Another worker (say, a second process) closes the request while Okta is called."""
    async with create_session_factory(engine)() as other:
        await other.execute(
            update(AccessRequest).where(AccessRequest.id == request_id).values(status=status)
        )
        await other.commit()


async def test_request_closed_during_the_okta_call_is_left_alone(
    api, runner, engine, fake, notifier, alice, bob, expense_app, caplog
):
    original = fake.has_access

    async def has_access(user_id, resource):
        await finish_elsewhere(engine, 1, RequestStatus.PROVISIONED)
        return await original(user_id, resource)

    fake.has_access = has_access
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)

    assert request_id == 1
    assert (await get(api, bob, request_id))["status"] == "provisioned"
    assert await events(api, bob, request_id) == ["request.created", "request.approved"]
    assert notifier.sent == []  # the other worker owns the outcome and its notification
    assert "changed during provisioning" in caplog.text


async def test_unexpected_error_after_another_worker_finished_changes_nothing(
    api, runner, engine, fake, notifier, alice, bob, expense_app
):
    async def has_access(user_id, resource):
        await finish_elsewhere(engine, 1, RequestStatus.PROVISIONED)
        raise RuntimeError("bug after the other worker finished")

    fake.has_access = has_access
    request_id = await request_and_approve(api, runner, alice, bob, expense_app)
    request = await get(api, bob, request_id)
    assert request["status"] == "provisioned"
    assert request["failure_reason"] is None
    assert notifier.sent == []


async def test_recover_with_nothing_stuck_does_nothing(runner):
    assert await runner.recover() == []
