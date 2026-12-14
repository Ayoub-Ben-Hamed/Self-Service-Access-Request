"""The request lifecycle as data: which action moves which status where.

Pure code with no database access, so every allowed and forbidden transition can be unit
tested. The service layer asks this module before changing a status.
"""

from enum import StrEnum

from app.models import RequestStatus as S


class Action(StrEnum):
    APPROVE = "approve"
    DENY = "deny"
    RETRY = "retry"
    PROVISION_SUCCEEDED = "provision_succeeded"
    PROVISION_FAILED = "provision_failed"


# (current status, action) -> new status. Anything not listed is forbidden.
TRANSITIONS: dict[tuple[S, Action], S] = {
    (S.PENDING, Action.APPROVE): S.PROVISIONING,
    (S.PENDING, Action.DENY): S.DENIED,
    (S.PROVISIONING, Action.PROVISION_SUCCEEDED): S.PROVISIONED,
    (S.PROVISIONING, Action.PROVISION_FAILED): S.FAILED,
    (S.FAILED, Action.RETRY): S.PROVISIONING,
}

# Audit event written for each action (see PLAN.md section 3).
AUDIT_EVENT: dict[Action, str] = {
    Action.APPROVE: "request.approved",
    Action.DENY: "request.denied",
    Action.RETRY: "request.retried",
    Action.PROVISION_SUCCEEDED: "provisioning.succeeded",
    Action.PROVISION_FAILED: "provisioning.failed",
}

TERMINAL: frozenset[S] = frozenset({S.DENIED, S.PROVISIONED})


class InvalidTransition(Exception):
    def __init__(self, current: S, action: Action) -> None:
        super().__init__(f"Cannot {action.value.replace('_', ' ')} a request that is {current}")
        self.current = current
        self.action = action


def next_status(current: S, action: Action) -> S:
    try:
        return TRANSITIONS[(current, action)]
    except KeyError:
        raise InvalidTransition(current, action) from None


def allowed_actions(current: S) -> list[Action]:
    return [action for (status, action) in TRANSITIONS if status == current]
