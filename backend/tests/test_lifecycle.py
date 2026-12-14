"""The state machine alone: every allowed move, and every other move is refused."""

import itertools

import pytest

from app.lifecycle import (
    TERMINAL,
    TRANSITIONS,
    Action,
    InvalidTransition,
    allowed_actions,
    next_status,
)
from app.models import RequestStatus as S

ALLOWED = [
    (S.PENDING, Action.APPROVE, S.PROVISIONING),
    (S.PENDING, Action.DENY, S.DENIED),
    (S.PROVISIONING, Action.PROVISION_SUCCEEDED, S.PROVISIONED),
    (S.PROVISIONING, Action.PROVISION_FAILED, S.FAILED),
    (S.FAILED, Action.RETRY, S.PROVISIONING),
]


@pytest.mark.parametrize(("current", "action", "expected"), ALLOWED)
def test_allowed_transitions(current, action, expected):
    assert next_status(current, action) is expected


def test_transition_table_is_exactly_the_plan():
    assert {(c, a): e for c, a, e in ALLOWED} == TRANSITIONS


FORBIDDEN = [
    (status, action)
    for status, action in itertools.product(S, Action)
    if (status, action) not in TRANSITIONS
]


@pytest.mark.parametrize(("current", "action"), FORBIDDEN)
def test_every_other_transition_is_refused(current, action):
    with pytest.raises(InvalidTransition):
        next_status(current, action)


def test_terminal_statuses_have_no_way_out():
    for status in TERMINAL:
        assert allowed_actions(status) == []


def test_a_decision_is_only_possible_while_pending():
    for status in S:
        can_decide = {Action.APPROVE, Action.DENY} <= set(allowed_actions(status))
        assert can_decide is (status is S.PENDING)


def test_error_message_names_the_status():
    with pytest.raises(InvalidTransition, match="Cannot approve a request that is denied"):
        next_status(S.DENIED, Action.APPROVE)
