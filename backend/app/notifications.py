"""Tell the requester what happened. Real email is out of scope (D-042).

`Notifier` is the seam. The default `OutboxNotifier` appends one JSON line per message
to a local file (and logs a short line), which is easy to inspect in a demo. A
production notifier would send email or chat through a durable queue.
"""

import asyncio
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from app.models import AccessRequest, utcnow

log = logging.getLogger(__name__)

Kind = Literal["provisioned", "failed", "denied"]


@dataclass(frozen=True)
class Notification:
    kind: Kind
    request_id: int
    recipient: str
    subject: str
    body: str
    created_at: str = field(default_factory=lambda: utcnow().isoformat())


class Notifier(Protocol):
    async def notify(self, notification: Notification) -> None:
        """Deliver a message. Must not raise: a failed notification never undoes a change."""
        ...


def build_notification(kind: Kind, request: AccessRequest) -> Notification:
    """Needs requester and resource loaded on the request."""
    name = request.resource.name
    if kind == "provisioned":
        subject = f"Access granted: {name}"
        body = f"Your request #{request.id} for {name} was approved and is now active in Okta."
    elif kind == "failed":
        subject = f"Access request #{request.id} could not be completed"
        body = (
            f"Your request for {name} was approved, but Okta refused or did not answer. "
            f"Your approver can retry it. Reason: {request.failure_reason}"
        )
    else:
        subject = f"Access request #{request.id} was denied"
        body = f"Your request for {name} was denied. Approver's note: {request.decision_note}"
    return Notification(kind, request.id, request.requester.email, subject, body)


class LoggingNotifier:
    async def notify(self, notification: Notification) -> None:
        log.info("Notify request %s: %s", notification.request_id, notification.subject)


class OutboxNotifier:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = asyncio.Lock()

    async def notify(self, notification: Notification) -> None:
        try:
            async with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as outbox:
                    outbox.write(json.dumps(asdict(notification)) + "\n")
            log.info("Notify request %s: %s", notification.request_id, notification.subject)
        except OSError as exc:
            log.error("Could not write notification %s: %s", notification.request_id, exc)


class RecordingNotifier:
    """For tests: keeps every notification in memory."""

    def __init__(self) -> None:
        self.sent: list[Notification] = []

    async def notify(self, notification: Notification) -> None:
        self.sent.append(notification)


async def notify_safely(notifier: Notifier, notification: Notification) -> None:
    try:
        await notifier.notify(notification)
    except Exception:  # a notifier bug must never break provisioning or decisions
        log.exception("Notifier failed for request %s", notification.request_id)
