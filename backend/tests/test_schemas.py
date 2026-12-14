from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.models import AccessRequest, RequestStatus, Resource, ResourceType, User
from app.schemas import AccessRequestCreate, AccessRequestRead, DecisionCreate


def test_justification_is_stripped_and_length_checked():
    created = AccessRequestCreate(resource_id=1, justification="  Need it for audit  ")
    assert created.justification == "Need it for audit"
    with pytest.raises(ValidationError):
        AccessRequestCreate(resource_id=1, justification="   short   ")
    with pytest.raises(ValidationError):
        AccessRequestCreate(resource_id=1, justification="x" * 1001)


def test_create_rejects_unknown_fields():
    # A client must not be able to set fields like status or approver_id.
    with pytest.raises(ValidationError):
        AccessRequestCreate(resource_id=1, justification="Need it for audit", status="provisioned")


def test_deny_requires_a_note():
    with pytest.raises(ValidationError, match="note is required"):
        DecisionCreate(decision="deny")
    with pytest.raises(ValidationError):
        DecisionCreate(decision="deny", note="   ")
    assert DecisionCreate(decision="deny", note="Use the shared report").note == (
        "Use the shared report"
    )


def test_approve_note_is_optional_and_decision_is_restricted():
    assert DecisionCreate(decision="approve").note is None
    with pytest.raises(ValidationError):
        DecisionCreate(decision="maybe")


def test_request_read_builds_from_orm_object():
    now = datetime.now(UTC)
    request = AccessRequest(
        id=1,
        status=RequestStatus.PENDING,
        justification="Need it for audit",
        provisioning_attempts=0,
        requested_at=now,
        requester=User(id=1, email="alice@example.com", display_name="Alice"),
        resource=Resource(id=2, type=ResourceType.GROUP, name="Finance Readers"),
        approver=None,
    )
    read = AccessRequestRead.model_validate(request)
    assert read.status == "pending"
    assert read.resource.type == "group"
    assert read.approver is None
