"""Okta Management API client on httpx (the real gateway).

Endpoints checked against the Okta API reference on 2026-12-14 (see docs/modules/03).
Authentication: "Authorization: SSWS <token>". The token is set once on the httpx client
and never copied into messages, results, logs or repr output.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Self
from urllib.parse import quote

import httpx

from app.config import Settings
from app.identifiers import OktaKind, normalize_domain, okta_id_problem
from app.models import ResourceType
from app.okta.gateway import ALREADY_ASSIGNED, failure_result
from app.okta.types import (
    AttemptFailure,
    OktaAmbiguousError,
    OktaApp,
    OktaAuthError,
    OktaError,
    OktaForbiddenError,
    OktaGroup,
    OktaInvalidIdError,
    OktaUnavailableError,
    OktaUser,
    ProvisionResult,
    ResourceRef,
)

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
PAGE_LIMIT = 200  # documented maximum for /users/{id}/groups
MAX_PAGES = 50  # safety stop for pagination

__all__ = ["HttpxOktaGateway", "normalize_domain"]


def _checked(kind: OktaKind, value: str) -> str:
    """Return the id URL-quoted, or raise before any call if it is not an Okta id."""
    problem = okta_id_problem(kind, value)
    if problem:
        raise OktaInvalidIdError(problem)
    return quote(value, safe="")


class _Outcome:
    """Final response of a call after retries, plus the retryable failures seen on the way."""

    def __init__(
        self,
        response: httpx.Response | None,
        failed_attempts: tuple[AttemptFailure, ...],
        transport_error: str | None = None,
    ) -> None:
        self.response = response
        self.failed_attempts = failed_attempts
        self.transport_error = transport_error

    @property
    def status(self) -> int | None:
        return self.response.status_code if self.response is not None else None

    def error_fields(self) -> tuple[str | None, str | None, str | None]:
        """(errorCode, errorSummary, X-Okta-Request-Id) from an Okta error response."""
        if self.response is None:
            return None, self.transport_error, None
        code = summary = None
        try:
            body = self.response.json()
            if isinstance(body, dict):
                code, summary = body.get("errorCode"), body.get("errorSummary")
        except ValueError:
            pass
        return code, summary, self.response.headers.get("X-Okta-Request-Id")


class HttpxOktaGateway:
    def __init__(
        self,
        domain: str,
        token: str,
        *,
        max_attempts: int = 3,
        max_backoff_seconds: float = 30.0,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.domain = normalize_domain(domain)
        self.max_attempts = max(1, max_attempts)
        self.max_backoff_seconds = max_backoff_seconds
        self._sleep = sleep
        self._clock = clock
        self._client = httpx.AsyncClient(
            base_url=f"https://{self.domain}/api/v1",
            headers={
                "Authorization": f"SSWS {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
            transport=transport,
            follow_redirects=False,
        )

    @classmethod
    def from_settings(cls, settings: Settings, **kwargs: Any) -> "HttpxOktaGateway":
        settings.require_okta()
        assert settings.okta_domain and settings.okta_api_token
        return cls(
            settings.okta_domain,
            settings.okta_api_token.get_secret_value(),
            max_attempts=settings.okta_max_attempts,
            max_backoff_seconds=settings.okta_max_backoff_seconds,
            **kwargs,
        )

    def __repr__(self) -> str:
        return f"HttpxOktaGateway(domain={self.domain!r})"

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    # --- Transport with bounded retry --------------------------------------------------

    def _wait_seconds(self, response: httpx.Response | None, attempt: int) -> float:
        """429: wait until X-Rate-Limit-Reset (UTC epoch seconds). Okta does not document
        Retry-After, so it is only a fallback. Otherwise: exponential backoff 1, 2, 4..."""
        wait = float(2 ** (attempt - 1))
        if response is not None and response.status_code == 429:
            reset = response.headers.get("X-Rate-Limit-Reset")
            retry_after = response.headers.get("Retry-After")
            if reset and reset.isdigit():
                wait = int(reset) - self._clock() + 1.0  # +1s: reset is second-granular
            elif retry_after and retry_after.isdigit():
                wait = float(retry_after)
        return min(max(wait, 0.0), self.max_backoff_seconds)

    async def _send(
        self, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None
    ) -> _Outcome:
        failed: list[AttemptFailure] = []
        for attempt in range(1, self.max_attempts + 1):
            response: httpx.Response | None = None
            transport_error: str | None = None
            try:
                response = await self._client.request(method, path, params=params, json=json)
            except httpx.TimeoutException:
                transport_error = "Request to Okta timed out"
            except httpx.TransportError as exc:
                transport_error = f"Network error talking to Okta: {type(exc).__name__}"

            if response is not None and response.status_code not in RETRYABLE_STATUS:
                return _Outcome(response, tuple(failed))

            outcome = _Outcome(response, tuple(failed), transport_error)
            if attempt == self.max_attempts:
                return outcome
            wait = self._wait_seconds(response, attempt)
            code = outcome.error_fields()[0]
            failed.append(AttemptFailure(outcome.status, code, wait))
            log.warning(
                "Okta %s %s attempt %d/%d failed (%s %s); retrying in %.1fs",
                method,
                path,
                attempt,
                self.max_attempts,
                outcome.status or "no response",
                code or transport_error or "",
                wait,
            )
            await self._sleep(wait)
        raise AssertionError("unreachable")

    def _raise(self, outcome: _Outcome, action: str) -> None:
        code, summary, request_id = outcome.error_fields()
        status = outcome.status
        message = f"{action} failed: HTTP {status or 'no response'}"
        if code:
            message += f" {code}"
        if summary:
            message += f" {summary}"
        kwargs = {"status_code": status, "error_code": code, "request_id": request_id}
        if status == 401:
            raise OktaAuthError(message, **kwargs)
        if status == 403:
            raise OktaForbiddenError(message, **kwargs)
        if status is None or status in RETRYABLE_STATUS:
            raise OktaUnavailableError(message, **kwargs)
        raise OktaError(message, **kwargs)

    async def _get_json(self, path: str, action: str, params: dict[str, Any] | None = None) -> Any:
        """GET returning parsed JSON, or None on 404/410 (not found / deleted)."""
        outcome = await self._send("GET", path, params=params)
        if outcome.status == 200:
            return outcome.response.json()  # type: ignore[union-attr]
        if outcome.status in (404, 410):
            return None
        self._raise(outcome, action)

    # --- Reads ---------------------------------------------------------------------------

    @staticmethod
    def _user(data: dict[str, Any]) -> OktaUser:
        profile = data.get("profile", {})
        name = " ".join(p for p in (profile.get("firstName"), profile.get("lastName")) if p)
        return OktaUser(
            id=data["id"],
            status=data.get("status", ""),
            login=profile.get("login", ""),
            email=profile.get("email", ""),
            display_name=name or profile.get("login", ""),
        )

    async def get_user(self, user_id: str) -> OktaUser | None:
        data = await self._get_json(f"/users/{_checked('user', user_id)}", "Get user")
        return self._user(data) if data else None

    async def get_current_admin(self) -> OktaUser:
        """The admin the API token belongs to (GET /users/me). Used as a token check."""
        data = await self._get_json("/users/me", "Token check")
        if data is None:
            raise OktaError("Token check failed: /users/me not found")
        return self._user(data)

    async def find_user_by_email(self, email: str) -> OktaUser | None:
        # filter (exact match) instead of search: search is eventually consistent.
        escaped = email.replace("\\", "\\\\").replace('"', '\\"')
        data = await self._get_json(
            "/users", "Find user", params={"filter": f'profile.email eq "{escaped}"', "limit": 2}
        )
        users = data or []
        if len(users) > 1:
            raise OktaAmbiguousError(f"More than one Okta user has the email {email}")
        return self._user(users[0]) if users else None

    async def get_app(self, app_id: str) -> OktaApp | None:
        data = await self._get_json(f"/apps/{_checked('app', app_id)}", "Get app")
        if not data:
            return None
        return OktaApp(
            id=data["id"],
            label=data.get("label", ""),
            status=data.get("status", ""),
            features=tuple(data.get("features") or ()),
        )

    async def get_group(self, group_id: str) -> OktaGroup | None:
        data = await self._get_json(f"/groups/{_checked('group', group_id)}", "Get group")
        if not data:
            return None
        name = data.get("profile", {}).get("name", "")
        return OktaGroup(id=data["id"], name=name, type=data.get("type", ""))

    async def has_access(self, user_id: str, resource: ResourceRef) -> bool:
        user = _checked("user", user_id)
        if resource.type is ResourceType.APP:
            app = _checked("app", resource.okta_id)
            outcome = await self._send("GET", f"/apps/{app}/users/{user}")
            if outcome.status == 200:
                return True
            if outcome.status == 404:
                return False
            self._raise(outcome, "App assignment check")

        _checked("group", resource.okta_id)
        # No direct membership endpoint: page through the user's groups (Link rel="next").
        url: str | None = f"/users/{user}/groups"
        params: dict[str, Any] | None = {"limit": PAGE_LIMIT}
        for _ in range(MAX_PAGES):
            outcome = await self._send("GET", url, params=params)
            if outcome.status != 200:
                self._raise(outcome, "Group membership check")
            assert outcome.response is not None
            if any(g.get("id") == resource.okta_id for g in outcome.response.json()):
                return True
            next_link = outcome.response.links.get("next", {}).get("url")
            if not next_link:
                return False
            if httpx.URL(next_link).host != self.domain:
                # Never send the token to a host other than the configured org.
                raise OktaError("Group membership check stopped: next link points elsewhere")
            url, params = next_link, None  # follow Okta's cursor URL as given
        raise OktaError("Group membership check stopped: too many pages")

    # --- Discovery (okta_check script) ----------------------------------------------------

    async def list_users(self, query: str | None = None, limit: int = 20) -> list[OktaUser]:
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["q"] = query
        return [self._user(u) for u in await self._get_json("/users", "List users", params) or []]

    async def list_apps(self, query: str | None = None, limit: int = 20) -> list[OktaApp]:
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["q"] = query
        data = await self._get_json("/apps", "List apps", params) or []
        return [
            OktaApp(id=a["id"], label=a.get("label", ""), status=a.get("status", "")) for a in data
        ]

    async def list_groups(self, query: str | None = None, limit: int = 20) -> list[OktaGroup]:
        params: dict[str, Any] = {"limit": limit}
        if query:
            params["q"] = query
        data = await self._get_json("/groups", "List groups", params) or []
        return [
            OktaGroup(id=g["id"], name=g.get("profile", {}).get("name", ""), type=g.get("type", ""))
            for g in data
        ]

    # --- Writes (never raise for Okta failures) ---------------------------------------------

    def _result(self, outcome: _Outcome, ok_status: int) -> ProvisionResult:
        if outcome.status == ok_status:
            return ProvisionResult(
                success=True,
                already_had_access=False,
                detail="Access granted",
                http_status=outcome.status,
                failed_attempts=outcome.failed_attempts,
            )
        code, summary, request_id = outcome.error_fields()
        if outcome.status == 409 and code == ALREADY_ASSIGNED:
            return ProvisionResult(
                success=True,
                already_had_access=True,
                detail="User was already assigned",
                okta_error_code=code,
                http_status=409,
                failed_attempts=outcome.failed_attempts,
            )
        retryable = outcome.status is None or outcome.status in RETRYABLE_STATUS
        retry_after = None
        if outcome.status == 429:
            retry_after = self._wait_seconds(outcome.response, self.max_attempts)
        if request_id:
            id_note = f"Okta request id {request_id}"
            summary = f"{summary}; {id_note}" if summary else id_note
        return failure_result(
            outcome.status,
            code,
            summary,
            retryable=retryable,
            retry_after_seconds=retry_after,
            failed_attempts=outcome.failed_attempts,
        )

    async def assign_user_to_app(self, user_id: str, app_id: str) -> ProvisionResult:
        try:
            app, _ = _checked("app", app_id), _checked("user", user_id)
        except OktaInvalidIdError as exc:
            return failure_result(None, None, None, explanation=str(exc))
        outcome = await self._send(
            "POST", f"/apps/{app}/users", json={"id": user_id, "scope": "USER"}
        )
        return self._result(outcome, 200)

    async def add_user_to_group(self, user_id: str, group_id: str) -> ProvisionResult:
        try:
            path = f"/groups/{_checked('group', group_id)}/users/{_checked('user', user_id)}"
        except OktaInvalidIdError as exc:
            return failure_result(None, None, None, explanation=str(exc))
        return self._result(await self._send("PUT", path), 204)

    # --- Cleanup (live tests, manual revocation) -----------------------------------------

    async def unassign_user_from_app(self, user_id: str, app_id: str) -> None:
        path = f"/apps/{_checked('app', app_id)}/users/{_checked('user', user_id)}"
        outcome = await self._send("DELETE", path, params={"sendEmail": "false"})
        if outcome.status not in (204, 404):
            self._raise(outcome, "Unassign from app")

    async def remove_user_from_group(self, user_id: str, group_id: str) -> None:
        path = f"/groups/{_checked('group', group_id)}/users/{_checked('user', user_id)}"
        outcome = await self._send("DELETE", path)
        if outcome.status not in (204, 404):
            self._raise(outcome, "Remove from group")
