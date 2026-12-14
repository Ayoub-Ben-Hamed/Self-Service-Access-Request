"""From an approved request to access in Okta (D-040, D-041).

When a request enters `provisioning` (approve or retry), the service commits that change
and calls `dispatcher.dispatch(request_id)`, which only schedules work and returns, so the
HTTP response never waits for Okta. `ProvisioningRunner` then, in its own task and its own
database session:

1. loads the request; does nothing unless it is still `provisioning` (idempotent),
2. calls `provision_access` (check, then write; the gateway retries 429, 5xx and timeouts
   a bounded number of times with backoff),
3. writes one `provisioning.attempt_failed` audit event per retried failure, then moves the
   request to `provisioned` or `failed` with its audit event, all in one transaction,
4. notifies the requester.

Only this module moves a request to `provisioned` or `failed`; the HTTP layer cannot.
At startup `recover()` picks up requests left in `provisioning` by a crash (S11).
"""

import asyncio
import logging
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.errors import AppError
from app.lifecycle import Action
from app.models import AccessRequest, AuditEvent, RequestStatus, utcnow
from app.notifications import Notifier, build_notification, notify_safely
from app.okta import OktaGateway, ProvisionResult, ResourceRef, provision_access

log = logging.getLogger(__name__)


class ProvisioningDispatcher(Protocol):
    async def dispatch(self, request_id: int) -> None:
        """Start provisioning for a request already committed in `provisioning`.

        Must return quickly (schedule work, do not wait for Okta) and must not raise.
        """
        ...


class NoOpDispatcher:
    """Leaves requests in `provisioning`. Used by tests that only check the hand-off."""

    async def dispatch(self, request_id: int) -> None:
        log.info("No-op dispatcher: request %s stays in provisioning", request_id)


def short(okta_id: str) -> str:
    """Truncated external id for logs."""
    return okta_id[:6] + "..." if len(okta_id) > 6 else okta_id


class ProvisioningRunner:
    """In-process asyncio worker. One task per request, at most one per request id."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        gateway: OktaGateway,
        notifier: Notifier,
    ) -> None:
        self.session_factory = session_factory
        self.gateway = gateway
        self.notifier = notifier
        self._tasks: dict[int, asyncio.Task[None]] = {}

    # --- Dispatcher interface ---------------------------------------------------------------

    async def dispatch(self, request_id: int) -> None:
        if request_id in self._tasks:
            log.info("Request %s already being provisioned; duplicate dispatch ignored", request_id)
            return
        task = asyncio.create_task(self._run(request_id), name=f"provision-{request_id}")
        self._tasks[request_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(request_id, None))

    # --- Lifecycle --------------------------------------------------------------------------

    async def recover(self) -> list[int]:
        """Re-dispatch every request left in `provisioning` (after a crash or restart)."""
        async with self.session_factory() as session:
            ids = list(
                await session.scalars(
                    select(AccessRequest.id).where(
                        AccessRequest.status == RequestStatus.PROVISIONING
                    )
                )
            )
            for request_id in ids:
                session.add(
                    AuditEvent(
                        request_id=request_id,
                        actor_id=None,
                        event_type="provisioning.recovered",
                        detail={"reason": "found in provisioning at startup"},
                    )
                )
            await session.commit()
        for request_id in ids:
            await self.dispatch(request_id)
        if ids:
            log.warning("Recovered %d request(s) stuck in provisioning: %s", len(ids), ids)
        return ids

    async def drain(self) -> None:
        """Wait until every scheduled task is done (tests and graceful shutdown)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def shutdown(self) -> None:
        """Cancel running tasks. Their requests stay in `provisioning` and are recovered
        at the next start, which is safe because provisioning is idempotent."""
        for task in list(self._tasks.values()):
            task.cancel()
        await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    # --- The work -------------------------------------------------------------------------

    async def _run(self, request_id: int) -> None:
        try:
            await self._provision(request_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # last line of defense: never leave it in provisioning
            log.exception("Unexpected error provisioning request %s", request_id)
            await self._fail_unexpected(request_id, exc)

    async def _load(self, session: AsyncSession, request_id: int) -> AccessRequest | None:
        return await session.scalar(
            select(AccessRequest)
            .where(AccessRequest.id == request_id)
            .options(
                selectinload(AccessRequest.requester),
                selectinload(AccessRequest.resource),
                selectinload(AccessRequest.approver),
            )
            .execution_options(populate_existing=True)
        )

    async def _provision(self, request_id: int) -> None:
        # Imported here to avoid a cycle: services import this module for the protocol.
        from app.services.access_requests import apply_transition

        async with self.session_factory() as session:
            request = await self._load(session, request_id)
            if request is None or request.status is not RequestStatus.PROVISIONING:
                log.info("Request %s is not in provisioning; nothing to do", request_id)
                return
            await session.commit()  # end the read transaction; no lock is held during Okta calls

            ref = ResourceRef(request.resource.type, request.resource.okta_id)
            log.info(
                "Provisioning request %s: user %s -> %s %s",
                request_id,
                short(request.requester.okta_id),
                ref.type.value,
                short(ref.okta_id),
            )
            result = await provision_access(self.gateway, request.requester.okta_id, ref)
            self._add_attempt_events(session, request_id, result)
            attempts = AccessRequest.provisioning_attempts + result.attempts

            try:
                if result.success:
                    updated = await apply_transition(
                        session,
                        request,
                        Action.PROVISION_SUCCEEDED,
                        actor_id=None,
                        values={
                            "provisioned_at": utcnow(),
                            "failure_reason": None,
                            "provisioning_attempts": attempts,
                        },
                        detail={
                            "already_had_access": result.already_had_access,
                            "attempts": result.attempts,
                        },
                    )
                else:
                    updated = await apply_transition(
                        session,
                        request,
                        Action.PROVISION_FAILED,
                        actor_id=None,
                        values={"failure_reason": result.detail, "provisioning_attempts": attempts},
                        detail={
                            "reason": result.detail,
                            "okta_error_code": result.okta_error_code,
                            "http_status": result.http_status,
                            "retryable": result.retryable,
                            "attempts": result.attempts,
                        },
                    )
            except AppError as exc:
                # The status changed under us (another worker finished first). Nothing to do.
                log.warning("Request %s changed during provisioning: %s", request_id, exc.message)
                return

        log.info("Request %s is %s (%s)", request_id, updated.status.value, result.detail)
        kind = "provisioned" if result.success else "failed"
        await notify_safely(self.notifier, build_notification(kind, updated))

    @staticmethod
    def _add_attempt_events(
        session: AsyncSession, request_id: int, result: ProvisionResult
    ) -> None:
        for number, failure in enumerate(result.failed_attempts, start=1):
            session.add(
                AuditEvent(
                    request_id=request_id,
                    actor_id=None,
                    event_type="provisioning.attempt_failed",
                    detail={
                        "attempt": number,
                        "http_status": failure.status_code,
                        "okta_error_code": failure.error_code,
                        "wait_seconds": failure.wait_seconds,
                    },
                )
            )

    async def _fail_unexpected(self, request_id: int, exc: Exception) -> None:
        from app.services.access_requests import apply_transition

        reason = f"Internal error during provisioning ({type(exc).__name__}); an approver can retry"
        try:
            async with self.session_factory() as session:
                request = await self._load(session, request_id)
                if request is None or request.status is not RequestStatus.PROVISIONING:
                    return
                updated = await apply_transition(
                    session,
                    request,
                    Action.PROVISION_FAILED,
                    actor_id=None,
                    values={"failure_reason": reason},
                    detail={"reason": reason, "retryable": True},
                )
            await notify_safely(self.notifier, build_notification("failed", updated))
        except Exception:
            log.exception("Could not mark request %s failed; startup recovery retries", request_id)
