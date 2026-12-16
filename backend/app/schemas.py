"""Pydantic read and write shapes used by the API (module 2).

Validation here covers input shape only (lengths, allowed values). Rules that need the
database or the current user, such as "no self approval", belong in the service layer.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import RequestStatus, ResourceType

Justification = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)
]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]

# Database ids are positive 32-bit integers. A larger number would overflow SQLite's
# INTEGER binding and surface as a 500, so it is rejected as invalid input instead.
MAX_DB_ID = 2**31 - 1
DbId = Annotated[int, Field(ge=1, le=MAX_DB_ID)]


class ReadModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Users and resources -------------------------------------------------------------


class UserSummary(ReadModel):
    id: int
    email: str
    display_name: str


class UserRead(UserSummary):
    okta_id: str
    is_approver: bool
    created_at: datetime


class ResourceSummary(ReadModel):
    id: int
    type: ResourceType
    name: str


class ResourceRead(ResourceSummary):
    okta_id: str
    description: str
    active: bool


# --- Access requests -----------------------------------------------------------------


class AccessRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: DbId
    justification: Justification


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "deny"]
    note: Note | None = None

    @model_validator(mode="after")
    def deny_requires_note(self) -> "DecisionCreate":
        if self.decision == "deny" and self.note is None:
            raise ValueError("A note is required when denying a request")
        return self


class AccessRequestFilters(BaseModel):
    # A misspelled filter (?statu=pending) is an error, not a silently unfiltered list.
    model_config = ConfigDict(extra="forbid")

    status: RequestStatus | None = None
    requester_id: DbId | None = None
    resource_id: DbId | None = None
    approver_id: DbId | None = None  # the approver's inbox: requests assigned to them


class AccessRequestRead(ReadModel):
    """Needs requester, resource and approver loaded (selectinload) on the ORM object."""

    id: int
    status: RequestStatus
    justification: str
    decision_note: str | None
    failure_reason: str | None
    provisioning_attempts: int
    requested_at: datetime
    decided_at: datetime | None
    provisioned_at: datetime | None
    requester: UserSummary
    resource: ResourceSummary
    approver: UserSummary | None


# --- Audit and errors ----------------------------------------------------------------


class AuditEventRead(ReadModel):
    id: int
    request_id: int
    actor_id: int | None
    actor: UserSummary | None = Field(description="Who acted; null for system actions")
    event_type: str
    detail: dict[str, Any]
    created_at: datetime


class HealthRead(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]
    okta: Literal["real", "simulated", "unconfigured", "injected"] = Field(
        description=(
            "real: Okta API; simulated: in-memory, nothing reaches Okta; unconfigured: "
            "approvals fail with a clear reason until Okta is configured"
        )
    )


class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorBody(BaseModel):
    code: str = Field(description="Machine-readable, snake_case, stable")
    message: str = Field(description="Human-readable explanation")
    details: list[ErrorDetail] | None = Field(
        default=None, description="Per-field problems, only for validation_error"
    )


class ErrorResponse(BaseModel):
    error: ErrorBody
