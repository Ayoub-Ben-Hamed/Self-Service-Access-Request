"""Module 6 hardening: startup configuration, input validation, the error shape, request
ids, structured logging with redaction, and the write limit."""

import io
import json
import logging

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.middleware import MAX_BODY_BYTES, SlidingWindowLimiter
from app.config import ConfigError, Settings, load_settings
from app.db import create_engine, create_session_factory
from app.logging_setup import REDACTED, Redactor, build_handler, configure_logging
from app.main import create_app
from app.services import access_requests as svc
from tests.conftest import as_user

TOKEN = "00HARDENING-secret-token-value-0123456789"
REASON = "Need it for the quarterly expense reports"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("OKTA_DOMAIN", "OKTA_API_TOKEN", "OKTA_SIMULATED", "APP_ENV", "OKTA_TEST_USER_ID"):
        monkeypatch.delenv(name, raising=False)


def load(**values) -> Settings:
    return load_settings(_env_file=None, **values)


# --- Configuration at startup --------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"okta_domain": "dev-1.okta.com/api/v1", "okta_api_token": TOKEN}, "OKTA_DOMAIN"),
        ({"okta_domain": "dev-1-admin.okta.com", "okta_api_token": TOKEN}, "without '-admin'"),
        ({"okta_domain": "dev-1.okta.com", "okta_api_token": f"SSWS {TOKEN}"}, "'SSWS ' prefix"),
        ({"okta_domain": "dev-1.okta.com"}, "OKTA_API_TOKEN is missing"),
        ({"okta_api_token": TOKEN}, "OKTA_DOMAIN is missing"),
        ({"okta_max_attempts": 0}, "OKTA_MAX_ATTEMPTS"),
        ({"okta_max_backoff_seconds": -1}, "OKTA_MAX_BACKOFF_SECONDS"),
        ({"rate_limit_writes_per_minute": -5}, "RATE_LIMIT_WRITES_PER_MINUTE"),
        ({"app_env": "staging"}, "APP_ENV"),
        ({"approver_email": "not-an-email"}, "APPROVER_EMAIL"),
        ({"okta_test_user_id": "0oa1expense000000000"}, "not an Okta user id"),
        ({"okta_test_group_id": "00g-demo"}, "not an Okta group id"),
        (
            {"okta_simulated": True, "okta_domain": "dev-1.okta.com", "okta_api_token": TOKEN},
            "cannot be combined",
        ),
        ({"okta_simulated": True, "app_env": "production"}, "not allowed when APP_ENV=production"),
    ],
)
def test_invalid_configuration_stops_startup_with_a_clear_message(values, message):
    with pytest.raises(ConfigError, match="Invalid configuration") as raised:
        load(**values)
    assert message in str(raised.value)
    assert TOKEN not in str(raised.value)  # values are never echoed
    assert raised.value.__cause__ is None  # no chained pydantic error carrying the input


def test_okta_settings_are_normalized():
    settings = load(okta_domain="https://Dev-1.Okta.com/", okta_api_token=f"  {TOKEN} ")
    assert settings.okta_domain == "dev-1.okta.com"
    assert settings.okta_api_token.get_secret_value() == TOKEN


def test_settings_summary_reports_presence_not_secrets():
    summary = load(okta_domain="dev-1.okta.com", okta_api_token=TOKEN).summary()
    assert "okta=real (dev-1.okta.com, token set)" in summary
    assert TOKEN not in summary
    assert "okta=not configured" in load().summary()
    assert "okta=simulated" in load(okta_simulated=True).summary()


async def test_missing_schema_stops_startup_with_a_clear_message(tmp_path, settings):
    engine = create_engine(f"sqlite+aiosqlite:///{(tmp_path / 'empty.db').as_posix()}")
    app = create_app(settings=settings, session_factory=create_session_factory(engine))
    with pytest.raises(ConfigError, match="alembic upgrade head"):
        async with app.router.lifespan_context(app):
            pass
    await engine.dispose()


# --- Input validation and the error shape ---------------------------------------------------

TOO_BIG = "9" * 30


@pytest.mark.parametrize("value", [TOO_BIG, "0", "007", "1 ", b"\xb2", "-1", ""])
async def test_bad_identity_header_is_401_not_500(client, alice, value):
    response = await client.get("/api/v1/users/me", headers={"X-Demo-User-Id": value})
    assert response.status_code == 401
    assert response.json()["error"]["code"] in ("invalid_identity", "missing_identity")


@pytest.mark.parametrize(
    "path",
    [
        f"/api/v1/requests/{TOO_BIG}",
        "/api/v1/requests/0",
        f"/api/v1/requests/{TOO_BIG}/audit",
        f"/api/v1/requests?requester_id={TOO_BIG}",
        "/api/v1/requests?approver_id=-1",
        "/api/v1/requests?statu=pending",  # misspelled filter
        "/api/v1/requests?status=approved",  # not a status name
    ],
)
async def test_out_of_range_ids_and_unknown_filters_are_422(client, bob, path):
    response = await client.get(path, headers=as_user(bob))
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"] and all(set(d) == {"field", "message"} for d in body["details"])


@pytest.mark.parametrize(
    "body",
    [
        {"resource_id": 10**30, "justification": REASON},
        {"resource_id": 0, "justification": REASON},
        {"resource_id": "one", "justification": REASON},
        {"resource_id": 1, "justification": "x" * 1001},
        {"resource_id": 1, "justification": "         short     "},
        {"resource_id": 1, "justification": REASON, "priority": "high"},
        {"justification": REASON},
    ],
)
async def test_bad_request_bodies_are_422(client, alice, bob, expense_app, body):
    response = await client.post("/api/v1/requests", json=body, headers=as_user(alice))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_decision_note_length_is_limited(client, alice, bob, expense_app):
    created = await client.post(
        "/api/v1/requests",
        json={"resource_id": expense_app.id, "justification": REASON},
        headers=as_user(alice),
    )
    response = await client.post(
        f"/api/v1/requests/{created.json()['id']}/decide",
        json={"decision": "deny", "note": "n" * 1001},
        headers=as_user(bob),
    )
    assert response.status_code == 422


async def test_malformed_json_uses_the_error_shape(client, alice):
    response = await client.post(
        "/api/v1/requests",
        content=b"{not json",
        headers={**as_user(alice), "content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_wrong_method_uses_the_error_shape(client):
    response = await client.delete("/api/v1/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


async def test_unhandled_error_is_a_500_in_the_error_shape_with_a_request_id(
    client, alice, monkeypatch, caplog
):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("database fell over")

    monkeypatch.setattr(svc, "list_requests", broken)
    response = await client.get("/api/v1/requests", headers=as_user(alice))

    assert response.status_code == 500
    request_id = response.headers["X-Request-Id"]
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": f"Unexpected server error. Quote request id {request_id} when reporting it.",
        }
    }
    assert "database fell over" not in response.text  # internals stay in the log
    assert "database fell over" in caplog.text


# --- Request ids and access logs -------------------------------------------------------------


async def test_every_response_has_a_request_id(client):
    first = await client.get("/api/v1/health")
    second = await client.get("/api/v1/health")
    assert len(first.headers["X-Request-Id"]) == 32
    assert first.headers["X-Request-Id"] != second.headers["X-Request-Id"]


@pytest.mark.parametrize(
    ("inbound", "kept"),
    [("trace-abc.123", True), ("bad id\nwith newline", False), ("x" * 65, False)],
)
async def test_inbound_request_id_is_kept_only_if_safe(client, inbound, kept):
    response = await client.get("/api/v1/health", headers={"X-Request-Id": inbound})
    assert (response.headers["X-Request-Id"] == inbound) is kept


async def test_access_log_has_no_bodies_headers_or_query(client, alice, bob, expense_app, caplog):
    caplog.set_level(logging.INFO, logger="app.access")
    secret_reason = "A unique justification that must not be logged"
    await client.post(
        "/api/v1/requests",
        json={"resource_id": expense_app.id, "justification": secret_reason},
        headers=as_user(alice),
    )
    await client.get("/api/v1/requests?status=pending", headers=as_user(alice))

    access = [r for r in caplog.records if r.name == "app.access"]
    assert [(r.method, r.path, r.status) for r in access] == [
        ("POST", "/api/v1/requests", 201),
        ("GET", "/api/v1/requests", 200),
    ]
    assert secret_reason not in caplog.text
    assert "status=pending" not in caplog.text
    assert "X-Demo-User-Id" not in caplog.text


def test_json_log_lines_carry_the_request_id_and_extra_fields():
    stream = io.StringIO()
    handler = build_handler(Settings(_env_file=None), stream)
    logger = logging.getLogger("test.json")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    from app.logging_setup import request_id_var

    token = request_id_var.set("req-42")
    try:
        logger.info("hello %s", "world", extra={"status": 201})
    finally:
        request_id_var.reset(token)
        logger.removeHandler(handler)
    entry = json.loads(stream.getvalue())
    assert entry["msg"] == "hello world"
    assert entry["request_id"] == "req-42"
    assert entry["status"] == 201
    assert entry["level"] == "INFO"


def test_configure_logging_is_idempotent():
    settings = Settings(_env_file=None)
    root = logging.getLogger()
    before = len(root.handlers)
    configure_logging(settings)
    configure_logging(settings)
    assert len(root.handlers) <= before + 1


# --- Secret redaction (the safety net) -------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        f"token is {TOKEN}",
        f"Authorization: SSWS {TOKEN}",
        "header Bearer eyJhbGciOiJSUzI1NiJ9.payload.sig",
        '{"okta_api_token": "abcdef123456"}',
        "password=hunter22hunter22",
    ],
)
def test_redactor_masks_tokens_and_auth_values(line):
    masked = Redactor([TOKEN])(line)
    assert REDACTED in masked
    for secret in (TOKEN, "eyJhbGciOiJSUzI1NiJ9", "abcdef123456", "hunter22hunter22"):
        assert secret not in masked


def test_handler_masks_a_token_even_if_code_logs_it_by_mistake():
    settings = Settings(_env_file=None, okta_domain="dev-1.okta.com", okta_api_token=TOKEN)
    for log_format in ("json", "text"):
        stream = io.StringIO()
        handler = build_handler(settings.model_copy(update={"log_format": log_format}), stream)
        logger = logging.getLogger(f"test.leak.{log_format}")
        logger.addHandler(handler)
        try:
            logger.warning("oops %s", TOKEN)
            try:
                raise ValueError(f"boom with {TOKEN}")
            except ValueError:
                logger.exception("failure")
        finally:
            logger.removeHandler(handler)
        output = stream.getvalue()
        assert TOKEN not in output
        assert output.count(REDACTED) >= 2


# --- Write limit and body size ----------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_writes_are_limited_per_client(engine, settings, dispatcher, alice, carol, bob):
    settings = settings.model_copy(update={"rate_limit_writes_per_minute": 3})
    app = create_app(
        settings=settings, session_factory=create_session_factory(engine), dispatcher=dispatcher
    )
    clock = FakeClock()
    app.state.write_limiter.clock = clock
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:

        async def write(user):
            return await api.post("/api/v1/requests", json={}, headers=as_user(user))

        assert [(await write(alice)).status_code for _ in range(3)] == [422, 422, 422]
        limited = await write(alice)
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert limited.headers["Retry-After"] == "60"
        assert "X-Request-Id" in limited.headers

        assert (await write(carol)).status_code == 422  # other clients are not affected
        assert (await api.get("/api/v1/requests", headers=as_user(alice))).status_code == 200

        clock.now += 61  # the window slides
        assert (await write(alice)).status_code == 422


async def test_write_limit_can_be_switched_off(engine, settings, dispatcher, alice):
    settings = settings.model_copy(update={"rate_limit_writes_per_minute": 0})
    app = create_app(
        settings=settings, session_factory=create_session_factory(engine), dispatcher=dispatcher
    )
    assert app.state.write_limiter is None
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api:
        codes = {
            (await api.post("/api/v1/requests", json={}, headers=as_user(alice))).status_code
            for _ in range(40)
        }
    assert codes == {422}


def test_limiter_memory_stays_bounded(monkeypatch):
    monkeypatch.setattr("app.api.middleware.MAX_TRACKED_CLIENTS", 5)
    clock = FakeClock()
    limiter = SlidingWindowLimiter(2, clock=clock)
    for n in range(20):
        limiter.hit(f"client-{n}")
    assert len(limiter._hits) <= 5


async def test_oversized_body_is_413(client, alice):
    response = await client.post(
        "/api/v1/requests",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={**as_user(alice), "content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


# --- Tests never reach the network ------------------------------------------------------------


async def test_unmocked_http_calls_fail_in_tests():
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.ConnectError, match="blocked in tests"):
            await http.get("https://example.okta.com/api/v1/users/me")


# --- Okta not configured ----------------------------------------------------------------------


async def test_unconfigured_gateway_refuses_every_okta_operation():
    from app.models import ResourceType
    from app.okta import OktaError, ResourceRef, provision_access
    from app.okta.unconfigured import NOT_CONFIGURED, UnconfiguredOktaGateway

    gateway = UnconfiguredOktaGateway()
    result = await provision_access(gateway, "00u1", ResourceRef(ResourceType.APP, "0oa1"))
    assert not result.success and result.retryable
    assert result.detail == NOT_CONFIGURED
    assert not (await gateway.add_user_to_group("00u1", "00g1")).success
    for call in (
        gateway.get_user("00u1"),
        gateway.find_user_by_email("a@example.com"),
        gateway.get_app("0oa1"),
        gateway.get_group("00g1"),
        gateway.unassign_user_from_app("00u1", "0oa1"),
        gateway.remove_user_from_group("00u1", "00g1"),
    ):
        with pytest.raises(OktaError, match="not configured"):
            await call
