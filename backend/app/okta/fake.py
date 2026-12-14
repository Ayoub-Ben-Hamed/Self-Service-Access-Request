"""In-memory Okta gateway for tests (modules 3, 5 and 6). No network.

It keeps users, apps, groups, assignments and memberships in dicts and sets, records every
call, and can be told to fail the next N calls of an operation:

    fake.fail_next("assign_user_to_app", Failure.RATE_LIMITED, times=2)

Retryable failures (rate limit, timeout, server error) go through the same bounded retry
as the real client, so outcomes match: two 429s then success with max_attempts=3 gives a
successful result with two failed attempts.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from enum import Enum

from app.models import ResourceType
from app.okta.gateway import ALREADY_ASSIGNED, failure_result
from app.okta.types import (
    AttemptFailure,
    OktaApp,
    OktaAuthError,
    OktaError,
    OktaForbiddenError,
    OktaGroup,
    OktaUnavailableError,
    OktaUser,
    ProvisionResult,
    ResourceRef,
)


@dataclass(frozen=True)
class _Spec:
    status: int | None
    error_code: str | None
    summary: str
    retryable: bool


class Failure(Enum):
    NOT_FOUND = _Spec(404, "E0000007", "Not found: Resource not found", False)
    FORBIDDEN = _Spec(403, "E0000006", "You do not have permission", False)
    UNAUTHORIZED = _Spec(401, "E0000011", "Invalid token provided", False)
    INACTIVE_USER = _Spec(403, "E0000117", "Cannot assign apps to an inactive user", False)
    RATE_LIMITED = _Spec(429, "E0000047", "API call exceeded rate limit", True)
    SERVER_ERROR = _Spec(500, "E0000009", "Internal Server Error", True)
    TIMEOUT = _Spec(None, None, "Request to Okta timed out", True)


class FakeOktaGateway:
    def __init__(
        self, *, max_attempts: int = 3, rate_limit_wait: float = 1.0, permissive: bool = False
    ) -> None:
        """`permissive=True` treats every unknown id as an existing active object. Used
        for the simulated mode when no Okta org is configured (D-043)."""
        self.max_attempts = max_attempts
        self.rate_limit_wait = rate_limit_wait
        self.permissive = permissive
        self.users: dict[str, OktaUser] = {}
        self.apps: dict[str, OktaApp] = {}
        self.groups: dict[str, OktaGroup] = {}
        self.app_assignments: set[tuple[str, str]] = set()  # (app_id, user_id)
        self.group_members: set[tuple[str, str]] = set()  # (group_id, user_id)
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self._failures: dict[str, deque[Failure]] = defaultdict(deque)

    # --- Test setup ----------------------------------------------------------------------

    def add_user(self, user_id: str, email: str, status: str = "ACTIVE") -> OktaUser:
        user = OktaUser(user_id, status, email, email, email.split("@")[0])
        self.users[user_id] = user
        return user

    def add_app(
        self, app_id: str, label: str = "App", status: str = "ACTIVE", features: tuple = ()
    ) -> OktaApp:
        self.apps[app_id] = OktaApp(app_id, label, status, tuple(features))
        return self.apps[app_id]

    def add_group(self, group_id: str, name: str = "Group", type: str = "OKTA_GROUP") -> OktaGroup:
        self.groups[group_id] = OktaGroup(group_id, name, type)
        return self.groups[group_id]

    def fail_next(self, operation: str, failure: Failure, times: int = 1) -> None:
        self._failures[operation].extend([failure] * times)

    def calls_to(self, operation: str) -> list[tuple[str, ...]]:
        return [args for name, args in self.calls if name == operation]

    # --- Failure plumbing ------------------------------------------------------------------

    def _next_failure(self, operation: str) -> Failure | None:
        queue = self._failures[operation]
        return queue.popleft() if queue else None

    def _raise_for(self, failure: Failure, action: str) -> None:
        spec = failure.value
        message = f"{action} failed: HTTP {spec.status or 'no response'} {spec.error_code or ''}"
        kwargs = {"status_code": spec.status, "error_code": spec.error_code}
        if spec.status == 401:
            raise OktaAuthError(message, **kwargs)
        if spec.status == 403:
            raise OktaForbiddenError(message, **kwargs)
        if spec.retryable:
            raise OktaUnavailableError(message, **kwargs)
        raise OktaError(message, **kwargs)

    def _read(self, operation: str, *args: str) -> None:
        """Record a read and apply injected failures with the same retry budget."""
        self.calls.append((operation, args))
        for attempt in range(1, self.max_attempts + 1):
            failure = self._next_failure(operation)
            if failure is None:
                return
            if failure.value.retryable and attempt < self.max_attempts:
                continue
            if failure is Failure.NOT_FOUND:
                raise LookupError  # translated to None by the caller
            self._raise_for(failure, operation)

    def _write(
        self, operation: str, *args: str
    ) -> tuple[ProvisionResult | None, tuple[AttemptFailure, ...]]:
        """Record a write. Returns (failed result or None if the write may proceed, the
        retryable failures seen before that)."""
        self.calls.append((operation, args))
        failed: list[AttemptFailure] = []
        for attempt in range(1, self.max_attempts + 1):
            failure = self._next_failure(operation)
            if failure is None:
                return None, tuple(failed)
            spec = failure.value
            if spec.retryable and attempt < self.max_attempts:
                wait = self.rate_limit_wait if spec.status == 429 else float(2 ** (attempt - 1))
                failed.append(AttemptFailure(spec.status, spec.error_code, wait))
                continue
            result = failure_result(
                spec.status,
                spec.error_code,
                spec.summary,
                retryable=spec.retryable,
                retry_after_seconds=self.rate_limit_wait if spec.status == 429 else None,
                failed_attempts=tuple(failed),
            )
            return result, tuple(failed)
        return None, tuple(failed)

    def _ok(self, already: bool, failed: tuple[AttemptFailure, ...] = ()) -> ProvisionResult:
        return ProvisionResult(
            success=True,
            already_had_access=already,
            detail="User was already assigned" if already else "Access granted",
            okta_error_code=ALREADY_ASSIGNED if already else None,
            failed_attempts=failed,
        )

    # --- Gateway protocol ------------------------------------------------------------------

    async def get_user(self, user_id: str) -> OktaUser | None:
        try:
            self._read("get_user", user_id)
        except LookupError:
            return None
        return self.users.get(user_id)

    async def find_user_by_email(self, email: str) -> OktaUser | None:
        try:
            self._read("find_user_by_email", email)
        except LookupError:
            return None
        return next((u for u in self.users.values() if u.email.lower() == email.lower()), None)

    async def get_app(self, app_id: str) -> OktaApp | None:
        try:
            self._read("get_app", app_id)
        except LookupError:
            return None
        return self.apps.get(app_id)

    async def get_group(self, group_id: str) -> OktaGroup | None:
        try:
            self._read("get_group", group_id)
        except LookupError:
            return None
        return self.groups.get(group_id)

    async def has_access(self, user_id: str, resource: ResourceRef) -> bool:
        try:
            self._read("has_access", user_id, resource.okta_id)
        except LookupError:
            return False
        if resource.type is ResourceType.APP:
            return (resource.okta_id, user_id) in self.app_assignments
        return (resource.okta_id, user_id) in self.group_members

    def _ensure(self, user_id: str, app_id: str | None = None, group_id: str | None = None) -> None:
        if not self.permissive:
            return
        if user_id not in self.users:
            self.add_user(user_id, f"{user_id}@simulated.invalid")
        if app_id and app_id not in self.apps:
            self.add_app(app_id, "Simulated app")
        if group_id and group_id not in self.groups:
            self.add_group(group_id, "Simulated group")

    async def assign_user_to_app(self, user_id: str, app_id: str) -> ProvisionResult:
        failed, history = self._write("assign_user_to_app", user_id, app_id)
        if failed:
            return failed
        self._ensure(user_id, app_id=app_id)
        if app_id not in self.apps or user_id not in self.users:
            return failure_result(404, "E0000007", "Not found", failed_attempts=history)
        if self.users[user_id].status != "ACTIVE":
            return failure_result(403, "E0000117", "Inactive user", failed_attempts=history)
        if "PROFILE_MASTERING" in self.apps[app_id].features:
            return failure_result(
                405, "E0000076", "Cannot modify the app user", failed_attempts=history
            )
        already = (app_id, user_id) in self.app_assignments
        self.app_assignments.add((app_id, user_id))
        return self._ok(already, history)

    async def add_user_to_group(self, user_id: str, group_id: str) -> ProvisionResult:
        failed, history = self._write("add_user_to_group", user_id, group_id)
        if failed:
            return failed
        self._ensure(user_id, group_id=group_id)
        if group_id not in self.groups or user_id not in self.users:
            return failure_result(404, "E0000007", "Not found", failed_attempts=history)
        if self.groups[group_id].type != "OKTA_GROUP":
            return failure_result(
                400, "E0000001", "Only OKTA_GROUP memberships can change", failed_attempts=history
            )
        self.group_members.add((group_id, user_id))
        return self._ok(False, history)  # PUT is idempotent: Okta returns 204 either way

    async def unassign_user_from_app(self, user_id: str, app_id: str) -> None:
        self.calls.append(("unassign_user_from_app", (user_id, app_id)))
        self.app_assignments.discard((app_id, user_id))

    async def remove_user_from_group(self, user_id: str, group_id: str) -> None:
        self.calls.append(("remove_user_from_group", (user_id, group_id)))
        self.group_members.discard((group_id, user_id))
