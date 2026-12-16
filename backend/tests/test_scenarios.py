"""End-to-end scenarios S1 to S18 (scenario list in README.md), one test per scenario.

Each test drives the whole application the way the UI does: HTTP calls with the demo
identity header, the services, the background provisioning runner and the app lifespan
(schema check and startup recovery). The database is a SQLite file, so every session has
its own connection, as in production. Okta is the in-memory fake, except in S17, which
uses the real httpx client against mocked HTTP (respx). Nothing reaches the network.

Earlier modules test the same rules closer to the code (test_api, test_pipeline,
test_okta_client); this file is the scenario-level evidence for module 6.
"""

import asyncio
import io
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import create_engine, create_session_factory
from app.logging_setup import build_handler
from app.main import create_app
from app.models import AccessRequest, Base, RequestStatus, Resource, ResourceType, User
from app.notifications import OutboxNotifier, RecordingNotifier
from app.okta.client import HttpxOktaGateway
from app.okta.fake import Failure, FakeOktaGateway
from app.services import access_requests as svc

pytestmark = pytest.mark.asyncio

REASON = "Need it for the quarterly expense reports"


def okta_id(prefix: str, name: str) -> str:
    """A well-formed Okta id: 3-character prefix plus 17 letters or digits."""
    return (prefix + name)[:20].ljust(20, "0")


ALICE, BOB, CAROL, DAVE = (okta_id("00u", n) for n in ("alice", "bob", "carol", "dave"))
EXPENSE, FINANCE, LEGACY = (
    okta_id("0oa", "expense"),
    okta_id("00g", "finance"),
    okta_id("0oa", "legacy"),
)


# --- The world: database, cast, app ------------------------------------------------------


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(f"sqlite+aiosqlite:///{(tmp_path / 'e2e.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = create_session_factory(engine)
    async with factory() as session:
        session.add_all(
            [
                User(okta_id=ALICE, email="alice@example.com", display_name="Alice"),
                User(okta_id=BOB, email="bob@example.com", display_name="Bob", is_approver=True),
                User(okta_id=CAROL, email="carol@example.com", display_name="Carol"),
                User(okta_id=DAVE, email="dave@example.com", display_name="Dave", is_approver=True),
                Resource(okta_id=EXPENSE, type=ResourceType.APP, name="Expense App"),
                Resource(okta_id=FINANCE, type=ResourceType.GROUP, name="Finance Readers"),
                Resource(okta_id=LEGACY, type=ResourceType.APP, name="Legacy CRM", active=False),
            ]
        )
        await session.commit()
    yield engine
    await engine.dispose()


def make_fake() -> FakeOktaGateway:
    fake = FakeOktaGateway(max_attempts=3)
    for user_id, email in [(ALICE, "alice"), (BOB, "bob"), (CAROL, "carol"), (DAVE, "dave")]:
        fake.add_user(user_id, f"{email}@example.com")
    fake.add_app(EXPENSE, "Expense App")
    fake.add_group(FINANCE, "Finance Readers")
    return fake


@dataclass
class World:
    api: AsyncClient
    app: object
    gateway: object
    notifier: object
    sessions: async_sessionmaker[AsyncSession]
    ids: dict[str, int] = field(default_factory=dict)

    @property
    def runner(self):
        return self.app.state.runner  # type: ignore[attr-defined]

    def who(self, name: str) -> dict[str, str]:
        return {"X-Demo-User-Id": str(self.ids[name])}

    async def create(self, name: str, resource: str, justification: str = REASON):
        return await self.api.post(
            "/api/v1/requests",
            json={"resource_id": self.ids[resource], "justification": justification},
            headers=self.who(name),
        )

    async def decide(self, name: str, request_id: int, decision: str, note: str | None = None):
        body = {"decision": decision} | ({"note": note} if note is not None else {})
        return await self.api.post(
            f"/api/v1/requests/{request_id}/decide", json=body, headers=self.who(name)
        )

    async def retry(self, name: str, request_id: int):
        return await self.api.post(f"/api/v1/requests/{request_id}/retry", headers=self.who(name))

    async def get(self, name: str, request_id: int) -> dict:
        response = await self.api.get(f"/api/v1/requests/{request_id}", headers=self.who(name))
        assert response.status_code == 200, response.text
        return response.json()

    async def audit(self, name: str, request_id: int) -> list[dict]:
        response = await self.api.get(
            f"/api/v1/requests/{request_id}/audit", headers=self.who(name)
        )
        assert response.status_code == 200, response.text
        return response.json()

    async def events(self, request_id: int) -> list[str]:
        return [e["event_type"] for e in await self.audit("bob", request_id)]

    async def approved(self, requester: str, resource: str) -> int:
        """Create a request and have bob approve it; wait for the background work."""
        created = await self.create(requester, resource)
        assert created.status_code == 201, created.text
        request_id = created.json()["id"]
        decided = await self.decide("bob", request_id, "approve")
        assert decided.status_code == 202, decided.text
        assert decided.json()["status"] == "provisioning"  # the response never waits for Okta
        await self.runner.drain()
        return request_id


async def open_world(engine: AsyncEngine, settings: Settings, gateway, notifier=None):
    notifier = notifier or RecordingNotifier()
    sessions = create_session_factory(engine)
    app = create_app(
        settings=settings, session_factory=sessions, gateway=gateway, notifier=notifier
    )
    api = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    world = World(api, app, gateway, notifier, sessions)
    async with sessions() as session:
        for user in await session.scalars(select(User)):
            world.ids[user.email.split("@")[0]] = user.id
        for resource in await session.scalars(select(Resource)):
            world.ids[resource.name] = resource.id
    return world


@pytest.fixture
async def world(db, settings) -> AsyncIterator[World]:
    world = await open_world(db, settings, make_fake())
    async with world.app.router.lifespan_context(world.app):  # startup: schema check, recovery
        yield world
        await world.runner.drain()
    await world.api.aclose()


# --- S1 to S18 -------------------------------------------------------------------------


async def test_s01_approved_app_request_is_assigned_in_okta(world):
    request_id = await world.approved("alice", "Expense App")

    request = await world.get("alice", request_id)
    assert request["status"] == "provisioned"
    assert request["provisioned_at"] is not None
    assert (EXPENSE, ALICE) in world.gateway.app_assignments
    assert await world.events(request_id) == [
        "request.created",
        "request.approved",
        "provisioning.succeeded",
    ]
    assert [(n.kind, n.recipient) for n in world.notifier.sent] == [
        ("provisioned", "alice@example.com")
    ]


async def test_s02_approved_group_request_adds_the_member(world):
    request_id = await world.approved("alice", "Finance Readers")
    assert (await world.get("alice", request_id))["status"] == "provisioned"
    assert (FINANCE, ALICE) in world.gateway.group_members
    assert world.gateway.calls_to("assign_user_to_app") == []


async def test_s03_deny_needs_a_note_and_never_calls_okta(world):
    request_id = (await world.create("alice", "Expense App")).json()["id"]

    without_note = await world.decide("bob", request_id, "deny")
    assert without_note.status_code == 422
    assert without_note.json()["error"]["code"] == "validation_error"
    assert (await world.get("alice", request_id))["status"] == "pending"

    denied = await world.decide("bob", request_id, "deny", "Use the shared report instead")
    assert denied.status_code == 200
    await world.runner.drain()
    request = await world.get("alice", request_id)  # alice sees the outcome and the note
    assert request["status"] == "denied"
    assert request["decision_note"] == "Use the shared report instead"
    assert world.gateway.calls == []
    assert [n.kind for n in world.notifier.sent] == ["denied"]


async def test_s04_okta_403_ends_failed_with_the_okta_code(world):
    world.gateway.fail_next("assign_user_to_app", Failure.FORBIDDEN)
    request_id = await world.approved("alice", "Expense App")

    request = await world.get("bob", request_id)
    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("E0000006")
    last = (await world.audit("bob", request_id))[-1]
    assert last["event_type"] == "provisioning.failed"
    assert last["detail"]["okta_error_code"] == "E0000006"
    assert last["detail"]["retryable"] is False
    assert world.notifier.sent[-1].kind == "failed"


async def test_s05_retry_after_failure_succeeds_and_clears_the_reason(world):
    world.gateway.fail_next("assign_user_to_app", Failure.FORBIDDEN)
    request_id = await world.approved("alice", "Expense App")
    assert (await world.get("bob", request_id))["status"] == "failed"

    retried = await world.retry("bob", request_id)
    assert retried.status_code == 202
    await world.runner.drain()

    request = await world.get("alice", request_id)
    assert request["status"] == "provisioned"
    assert request["failure_reason"] is None
    assert request["provisioning_attempts"] == 2
    assert await world.events(request_id) == [
        "request.created",
        "request.approved",
        "provisioning.failed",
        "request.retried",
        "provisioning.succeeded",
    ]


async def test_s06_second_decision_is_rejected_and_changes_nothing(world):
    request_id = await world.approved("alice", "Expense App")
    before = await world.events(request_id)

    second = await world.decide("bob", request_id, "deny", "Changed my mind")
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "invalid_transition"
    assert (await world.get("alice", request_id))["status"] == "provisioned"
    assert await world.events(request_id) == before


async def test_s07_approver_cannot_decide_their_own_request(world):
    created = await world.create("bob", "Finance Readers")
    assert created.status_code == 201
    request = created.json()
    assert request["approver"]["email"] == "dave@example.com"  # routed to someone else

    own = await world.decide("bob", request["id"], "approve")
    assert own.status_code == 403
    assert own.json()["error"]["code"] == "self_approval_forbidden"
    assert (await world.get("bob", request["id"]))["status"] == "pending"

    # With bob as the only approver, nobody could review it, so creation itself fails.
    async with world.sessions() as session:
        await session.execute(
            update(User).where(User.email == "dave@example.com").values(is_approver=False)
        )
        await session.commit()
    sole = await world.create("bob", "Expense App")
    assert sole.status_code == 409
    assert sole.json()["error"]["code"] == "no_approver_available"


async def test_s08_duplicate_open_request_is_rejected_even_when_concurrent(world, monkeypatch):
    first = await world.create("alice", "Expense App")
    assert first.status_code == 201
    again = await world.create("alice", "Expense App")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "duplicate_open_request"

    # Two creates that both pass the duplicate check before either inserts: the partial
    # unique index decides, and the loser still gets a clean 409, not a 500.
    barrier = asyncio.Barrier(2)
    original = svc.assign_approver

    async def assign_after_both_checked(*args, **kwargs):
        approver = await original(*args, **kwargs)
        await barrier.wait()
        return approver

    monkeypatch.setattr(svc, "assign_approver", assign_after_both_checked)
    results = await asyncio.gather(
        world.create("carol", "Finance Readers"), world.create("carol", "Finance Readers")
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert loser.json()["error"]["code"] == "duplicate_open_request"
    async with world.sessions() as session:
        rows = (
            await session.scalars(
                select(AccessRequest).where(AccessRequest.requester_id == world.ids["carol"])
            )
        ).all()
    assert len(rows) == 1


async def test_s09_existing_okta_access_counts_as_success(world):
    world.gateway.app_assignments.add((EXPENSE, ALICE))
    request_id = await world.approved("alice", "Expense App")

    assert (await world.get("alice", request_id))["status"] == "provisioned"
    assert world.gateway.calls_to("assign_user_to_app") == []
    last = (await world.audit("alice", request_id))[-1]
    assert last["event_type"] == "provisioning.succeeded"
    assert last["detail"]["already_had_access"] is True


async def test_s10_rate_limit_is_retried_within_the_budget_then_fails(world):
    world.gateway.fail_next("assign_user_to_app", Failure.RATE_LIMITED, times=2)
    ok = await world.approved("alice", "Expense App")
    assert (await world.get("bob", ok))["status"] == "provisioned"
    assert (await world.get("bob", ok))["provisioning_attempts"] == 3
    assert (await world.events(ok)).count("provisioning.attempt_failed") == 2

    world.gateway.fail_next("add_user_to_group", Failure.RATE_LIMITED, times=3)
    exhausted = await world.approved("alice", "Finance Readers")
    request = await world.get("bob", exhausted)
    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("E0000047")
    assert (await world.audit("bob", exhausted))[-1]["detail"]["retryable"] is True


class HangingGateway(FakeOktaGateway):
    """Okta never answers the access check: the process is stopped mid-call."""

    async def has_access(self, user_id, resource):
        self.calls.append(("has_access", (user_id, resource.okta_id)))
        await asyncio.Event().wait()


async def test_s11_restart_during_provisioning_is_recovered(db, settings):
    # First process: bob approves, Okta hangs, the server shuts down mid-call.
    first = await open_world(db, settings, HangingGateway())
    async with first.app.router.lifespan_context(first.app):
        request_id = (await first.create("alice", "Expense App")).json()["id"]
        assert (await first.decide("bob", request_id, "approve")).status_code == 202
        await asyncio.sleep(0.05)  # let the worker reach the hanging call
        assert first.gateway.calls_to("has_access")
    await first.api.aclose()
    async with first.sessions() as session:
        status = await session.scalar(
            select(AccessRequest.status).where(AccessRequest.id == request_id)
        )
    assert status is RequestStatus.PROVISIONING  # left behind by the "crash"

    # Second process: a working Okta. Startup finds the request and finishes it.
    second = await open_world(db, settings, make_fake())
    async with second.app.router.lifespan_context(second.app):
        await second.runner.drain()
        request = await second.get("alice", request_id)
        events = await second.events(request_id)
    await second.api.aclose()
    assert request["status"] == "provisioned"
    assert events[-2:] == ["provisioning.recovered", "provisioning.succeeded"]
    assert second.gateway.calls_to("assign_user_to_app") == [(ALICE, EXPENSE)]


async def test_s12_non_approver_cannot_decide_or_retry(world):
    request_id = (await world.create("alice", "Expense App")).json()["id"]
    for response in (
        await world.decide("carol", request_id, "approve"),
        await world.retry("carol", request_id),
    ):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_an_approver"
    assert (await world.get("alice", request_id))["status"] == "pending"


async def test_s13_inactive_resource_cannot_be_requested(world):
    response = await world.create("alice", "Legacy CRM")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "resource_inactive"


async def test_s14_retry_is_refused_unless_failed(world):
    pending = (await world.create("alice", "Expense App")).json()["id"]
    denied = (await world.create("carol", "Expense App")).json()["id"]
    await world.decide("bob", denied, "deny", "No")
    provisioned = await world.approved("alice", "Finance Readers")

    for request_id in (pending, denied, provisioned):
        response = await world.retry("bob", request_id)
        assert response.status_code == 409, request_id
        assert response.json()["error"]["code"] == "invalid_transition"


async def test_s15_okta_404_fails_after_one_attempt(world):
    world.gateway.fail_next("assign_user_to_app", Failure.NOT_FOUND)
    request_id = await world.approved("alice", "Expense App")

    request = await world.get("bob", request_id)
    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("E0000007")
    assert request["provisioning_attempts"] == 1
    assert len(world.gateway.calls_to("assign_user_to_app")) == 1
    assert "provisioning.attempt_failed" not in await world.events(request_id)


async def test_s16_only_the_requester_and_approvers_see_a_request(world):
    request_id = (await world.create("alice", "Expense App")).json()["id"]

    for path in (f"/api/v1/requests/{request_id}", f"/api/v1/requests/{request_id}/audit"):
        hidden = await world.api.get(path, headers=world.who("carol"))
        assert hidden.status_code == 404
        assert hidden.json()["error"]["code"] == "request_not_found"
        for name in ("alice", "bob"):
            assert (await world.api.get(path, headers=world.who(name))).status_code == 200
    listed = await world.api.get("/api/v1/requests", headers=world.who("carol"))
    assert listed.json() == []


TOKEN = "00S17-secret-token-value-do-not-leak-0123456789"


async def test_s17_invalid_token_fails_and_the_token_never_leaks(db, tmp_path, caplog):
    settings = Settings(
        _env_file=None,
        app_env="test",
        approver_email="bob@example.com",
        okta_domain="dev-s17.okta.com",
        okta_api_token=TOKEN,
        outbox_path=tmp_path / "outbox.jsonl",
    )
    captured = io.StringIO()
    handler = build_handler(settings, captured)  # the app's JSON log handler
    root = logging.getLogger()
    root.addHandler(handler)
    caplog.set_level(logging.DEBUG)

    async def no_sleep(_: float) -> None:
        return None

    gateway = HttpxOktaGateway("dev-s17.okta.com", TOKEN, sleep=no_sleep)
    rejected = {"errorCode": "E0000011", "errorSummary": "Invalid token provided"}
    texts: list[str] = []
    try:
        with respx.mock(base_url="https://dev-s17.okta.com/api/v1") as okta:
            okta.route().mock(return_value=httpx.Response(401, json=rejected))
            world = await open_world(db, settings, gateway, OutboxNotifier(settings.outbox_path))
            async with world.app.router.lifespan_context(world.app):
                request_id = await world.approved("alice", "Expense App")
                request = await world.get("alice", request_id)
                texts.append(json.dumps(request))
                texts.append(json.dumps(await world.audit("bob", request_id)))
                retried = await world.retry("bob", request_id)
                texts.append(retried.text)
                await world.runner.drain()
                texts.append(json.dumps(await world.audit("bob", request_id)))
            await world.api.aclose()
            sent_headers = [call.request.headers.get("Authorization") for call in okta.calls]
    finally:
        root.removeHandler(handler)
        await gateway.aclose()

    assert request["status"] == "failed"
    assert request["failure_reason"].startswith("E0000011")
    assert sent_headers and all(h == f"SSWS {TOKEN}" for h in sent_headers)  # it was used
    texts += [settings.outbox_path.read_text(), caplog.text, captured.getvalue(), repr(gateway)]
    assert [t for t in texts if TOKEN in t] == []


async def test_s18_simultaneous_decisions_exactly_one_wins(world, monkeypatch):
    barrier = asyncio.Barrier(2)
    original = svc._load_for_approver_action

    async def load_then_wait(*args, **kwargs):
        request = await original(*args, **kwargs)
        await barrier.wait()  # both callers read `pending` before either writes
        return request

    monkeypatch.setattr(svc, "_load_for_approver_action", load_then_wait)
    approved_rounds = 0
    for first, second in [("approve", "deny"), ("approve", "approve"), ("deny", "deny")]:
        request_id = (
            await world.create("alice", "Expense App", f"{REASON} ({first}/{second})")
        ).json()["id"]
        results = await asyncio.gather(
            world.decide("bob", request_id, first, "note"),
            world.decide("bob", request_id, second, "note"),
        )
        await world.runner.drain()

        codes = sorted(r.status_code for r in results)
        assert codes in ([200, 409], [202, 409]), [r.text for r in results]
        loser = next(r for r in results if r.status_code == 409)
        assert loser.json()["error"]["code"] == "invalid_transition"
        winner = next(r for r in results if r.status_code != 409).json()

        events = await world.events(request_id)
        decisions = [e for e in events if e in ("request.approved", "request.denied")]
        assert len(decisions) == 1
        final = await world.get("alice", request_id)
        assert final["status"] == (
            "provisioned" if winner["status"] == "provisioning" else "denied"
        )
        approved_rounds += winner["status"] == "provisioning"
    # Provisioning ran once per approved round, never for the losing decision. (Count the
    # access checks: after the first grant, later rounds find the access already there.)
    assert len(world.gateway.calls_to("has_access")) == approved_rounds


# --- Beyond the catalog: the token across every provisioning outcome --------------------


def okta_reply(status: int, code: str | None = None, **headers: str) -> httpx.Response:
    body = {"errorCode": code, "errorSummary": f"summary for {code}"} if code else None
    return httpx.Response(status, json=body, headers={"X-Okta-Request-Id": "req-1", **headers})


# (label, resource, access-check reply, write replies, expected status)
OUTCOMES = [
    ("app granted", "Expense App", okta_reply(404), [okta_reply(200)], "provisioned"),
    (
        "already assigned",
        "Expense App",
        okta_reply(404),
        [okta_reply(409, "E0000062")],
        "provisioned",
    ),
    (
        "group granted",
        "Finance Readers",
        httpx.Response(200, json=[]),
        [httpx.Response(204)],
        "provisioned",
    ),
    ("forbidden", "Expense App", okta_reply(404), [okta_reply(403, "E0000006")], "failed"),
    ("not found", "Expense App", okta_reply(404), [okta_reply(404, "E0000007")], "failed"),
    ("rate limited", "Expense App", okta_reply(404), [okta_reply(429, "E0000047")] * 3, "failed"),
    ("server error", "Expense App", okta_reply(404), [okta_reply(500, "E0000009")] * 3, "failed"),
    ("timeout", "Expense App", okta_reply(404), [httpx.ReadTimeout("slow")] * 3, "failed"),
    ("network", "Expense App", okta_reply(404), [httpx.ConnectError("refused")] * 3, "failed"),
    ("token rejected", "Expense App", okta_reply(401, "E0000011"), [], "failed"),
    ("garbage body", "Finance Readers", httpx.Response(200, text="<html>"), [], "failed"),
]


async def test_token_never_appears_in_logs_across_success_and_failure_paths(db, tmp_path, caplog):
    settings = Settings(
        _env_file=None,
        app_env="test",
        approver_email="bob@example.com",
        okta_domain="dev-logs.okta.com",
        okta_api_token=TOKEN,
        outbox_path=tmp_path / "outbox.jsonl",
    )
    captured = io.StringIO()
    handler = build_handler(settings, captured)
    root = logging.getLogger()
    root.addHandler(handler)
    for name in (None, "httpx", "httpcore"):  # as verbose as it gets
        caplog.set_level(logging.DEBUG, logger=name)

    async def no_sleep(_: float) -> None:
        return None

    gateway = HttpxOktaGateway("dev-logs.okta.com", TOKEN, sleep=no_sleep)
    seen: dict[str, str] = {}
    texts: list[str] = []
    try:
        with respx.mock(base_url="https://dev-logs.okta.com/api/v1") as okta:
            world = await open_world(db, settings, gateway, OutboxNotifier(settings.outbox_path))
            async with world.app.router.lifespan_context(world.app):
                for label, resource, check, writes, expected in OUTCOMES:
                    okta.routes.clear()
                    okta.get(f"/apps/{EXPENSE}/users/{ALICE}").mock(return_value=check)
                    okta.get(f"/users/{ALICE}/groups").mock(return_value=check)
                    okta.post(f"/apps/{EXPENSE}/users").mock(
                        side_effect=writes or [okta_reply(200)]
                    )
                    okta.put(f"/groups/{FINANCE}/users/{ALICE}").mock(
                        side_effect=writes or [httpx.Response(204)]
                    )
                    request_id = await world.approved("alice", resource)
                    request = await world.get("alice", request_id)
                    seen[label] = request["status"]
                    assert request["status"] == expected, (label, request["failure_reason"])
                    texts += [json.dumps(request), json.dumps(await world.audit("bob", request_id))]

                # The retry path: fail, then retry into success.
                okta.routes.clear()
                okta.get(f"/apps/{EXPENSE}/users/{ALICE}").mock(return_value=okta_reply(404))
                okta.post(f"/apps/{EXPENSE}/users").mock(
                    side_effect=[okta_reply(403, "E0000006"), okta_reply(200)]
                )
                request_id = await world.approved("alice", "Expense App")
                texts.append((await world.retry("bob", request_id)).text)
                await world.runner.drain()
                seen["retried"] = (await world.get("alice", request_id))["status"]
            await world.api.aclose()
    finally:
        root.removeHandler(handler)
        await gateway.aclose()

    assert seen["retried"] == "provisioned"
    assert "Internal error" in " ".join(texts)  # the unexpected-error path ran
    logs = caplog.text + captured.getvalue()
    texts += [logs, settings.outbox_path.read_text()]
    assert [t for t in texts if TOKEN in t] == [], "the Okta token leaked"
    assert "SSWS" not in logs
