"""Value objects and errors shared by every Okta gateway implementation."""

from dataclasses import dataclass, field

from app.models import ResourceType


@dataclass(frozen=True)
class OktaUser:
    id: str
    status: str  # ACTIVE, STAGED, PROVISIONED, SUSPENDED, DEPROVISIONED, ...
    login: str
    email: str
    display_name: str


@dataclass(frozen=True)
class OktaApp:
    id: str
    label: str
    status: str  # ACTIVE, INACTIVE, DELETED
    features: tuple[str, ...] = ()  # e.g. PROFILE_MASTERING, IMPORT_NEW_USERS


@dataclass(frozen=True)
class OktaGroup:
    id: str
    name: str
    type: str  # OKTA_GROUP, APP_GROUP, BUILT_IN


@dataclass(frozen=True)
class ResourceRef:
    type: ResourceType
    okta_id: str


@dataclass(frozen=True)
class AttemptFailure:
    """One attempt that failed with a retryable error before the final outcome."""

    status_code: int | None  # None for timeouts and network errors
    error_code: str | None
    wait_seconds: float


@dataclass(frozen=True)
class ProvisionResult:
    """Outcome of a write. Expected Okta failures are values, not exceptions."""

    success: bool
    already_had_access: bool
    detail: str
    okta_error_code: str | None = None
    http_status: int | None = None
    retryable: bool = False
    retry_after_seconds: float | None = None
    failed_attempts: tuple[AttemptFailure, ...] = field(default=())

    @property
    def attempts(self) -> int:
        """Total calls made, including the failed retryable ones."""
        return len(self.failed_attempts) + 1


class OktaError(Exception):
    """An Okta call failed. Messages carry status, errorCode, errorSummary and the Okta
    request id, never the token or request headers."""

    retryable = False

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.request_id = request_id


class OktaAuthError(OktaError):
    """401: the token is invalid, expired or revoked. Nothing works until an operator fixes it."""


class OktaForbiddenError(OktaError):
    """403: the token's admin lacks the permission for this call."""


class OktaUnavailableError(OktaError):
    """429, 5xx, timeout or network error, still failing after the bounded retries."""

    retryable = True


class OktaInvalidIdError(OktaError):
    """An id does not have the Okta id format, so no call was made (placeholder or typo)."""


class OktaAmbiguousError(OktaError):
    """A lookup that must match one object matched several."""
