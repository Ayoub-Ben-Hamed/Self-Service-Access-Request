"""The contract the rest of the backend depends on, plus the provisioning operation.

Callers never use httpx or the fake directly; they receive an `OktaGateway`. That keeps
Okta details in one layer and lets every test run against the in-memory fake.
"""

from typing import Protocol

from app.models import ResourceType
from app.okta.types import (
    OktaApp,
    OktaError,
    OktaGroup,
    OktaUser,
    ProvisionResult,
    ResourceRef,
)

# errorCode -> (explanation, retryable). Codes from the Okta error code reference.
KNOWN_ERRORS: dict[str, tuple[str, bool]] = {
    "E0000011": ("Okta rejected the API token (invalid, expired or revoked)", False),
    "E0000004": ("Okta authentication failed", False),
    "E0000006": ("The token's admin lacks permission for this app or group", False),
    "E0000117": ("The user is inactive, so apps cannot be assigned", False),
    "E0000007": ("The user, app or group was not found in Okta", False),
    "E0000001": ("Okta rejected the request as invalid", False),
    "E0000047": ("Okta rate limit still exceeded after retries", True),
    "E0000076": (
        "The app masters user profiles (it is an import source), so Okta refuses API "
        "assignments; use an app without profile mastering",
        False,
    ),
}

ALREADY_ASSIGNED = "E0000062"  # 409 "The specified user is already assigned to the application."


class OktaGateway(Protocol):
    async def get_user(self, user_id: str) -> OktaUser | None: ...
    async def find_user_by_email(self, email: str) -> OktaUser | None: ...
    async def get_app(self, app_id: str) -> OktaApp | None: ...
    async def get_group(self, group_id: str) -> OktaGroup | None: ...
    async def has_access(self, user_id: str, resource: ResourceRef) -> bool: ...
    async def assign_user_to_app(self, user_id: str, app_id: str) -> ProvisionResult: ...
    async def add_user_to_group(self, user_id: str, group_id: str) -> ProvisionResult: ...
    async def unassign_user_from_app(self, user_id: str, app_id: str) -> None: ...
    async def remove_user_from_group(self, user_id: str, group_id: str) -> None: ...


def failure_result(
    status_code: int | None,
    error_code: str | None,
    summary: str | None,
    *,
    retryable: bool = False,
    retry_after_seconds: float | None = None,
    failed_attempts: tuple = (),
    explanation: str | None = None,
) -> ProvisionResult:
    """Build the failed ProvisionResult for an Okta error. Shared by real and fake gateways
    so both describe failures the same way. `explanation` replaces the generated one, for
    failures that never got an HTTP answer for a known reason (bad id, not configured)."""
    known, known_retryable = KNOWN_ERRORS.get(error_code or "", (None, False))
    explanation = explanation or known
    if explanation is None:
        if status_code is None:
            explanation = "Okta did not respond (timeout or network error)"
        elif status_code >= 500:
            explanation = "Okta returned a server error"
        else:
            explanation = f"Okta returned HTTP {status_code}"
    head = f"{error_code}: {explanation}" if error_code else explanation
    detail = f"{head} ({summary})" if summary and summary != explanation else head
    return ProvisionResult(
        success=False,
        already_had_access=False,
        detail=detail,
        okta_error_code=error_code,
        http_status=status_code,
        retryable=retryable or known_retryable,
        retry_after_seconds=retry_after_seconds,
        failed_attempts=failed_attempts,
    )


async def provision_access(
    gateway: OktaGateway, user_id: str, resource: ResourceRef
) -> ProvisionResult:
    """Grant access idempotently. Never raises for Okta failures.

    1. If the user already has the access, report success without writing.
    2. Otherwise write (assign to app or add to group). "Already assigned" is success.
    """
    try:
        if await gateway.has_access(user_id, resource):
            return ProvisionResult(
                success=True, already_had_access=True, detail="User already had this access"
            )
    except OktaError as exc:
        if exc.status_code is None and not exc.retryable:
            # Stopped before or without an HTTP answer for a known reason (invalid id,
            # foreign pagination link): say that, not "Okta did not respond".
            return failure_result(None, exc.error_code, None, explanation=str(exc))
        return failure_result(exc.status_code, exc.error_code, str(exc), retryable=exc.retryable)

    if resource.type is ResourceType.APP:
        return await gateway.assign_user_to_app(user_id, resource.okta_id)
    return await gateway.add_user_to_group(user_id, resource.okta_id)
