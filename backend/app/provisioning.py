"""The seam between approval and provisioning.

When a request enters `provisioning` (approve or retry), the service commits the change
and then calls `dispatcher.dispatch(request_id)`. Module 5 plugs in a dispatcher that runs
the Okta gateway. Until then the no-op dispatcher leaves the request in `provisioning`.
"""

import logging
from typing import Protocol

log = logging.getLogger(__name__)


class ProvisioningDispatcher(Protocol):
    async def dispatch(self, request_id: int) -> None:
        """Start provisioning for a request already committed in `provisioning`.

        Must return quickly (schedule work, do not wait for Okta) and must not raise.
        """
        ...


class NoOpDispatcher:
    async def dispatch(self, request_id: int) -> None:
        log.info(
            "Provisioning not wired yet (module 5); request %s stays in provisioning", request_id
        )
