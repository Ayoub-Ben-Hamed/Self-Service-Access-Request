"""The gateway used when Okta is not configured and simulation was not asked for (D-049).

The app still starts and every other feature works. Provisioning fails at once, with a
reason that says what to set, and the request can be retried once Okta is configured.
Nothing pretends to have granted access.
"""

from app.okta.gateway import failure_result
from app.okta.types import OktaApp, OktaError, OktaGroup, OktaUser, ProvisionResult, ResourceRef

NOT_CONFIGURED = (
    "Okta is not configured (OKTA_DOMAIN and OKTA_API_TOKEN are not set), so nothing was "
    "provisioned. Configure Okta, or set OKTA_SIMULATED=true for a demo, restart, then retry"
)


class UnconfiguredOktaGateway:
    def __repr__(self) -> str:
        return "UnconfiguredOktaGateway()"

    def _fail(self) -> ProvisionResult:
        return failure_result(None, None, None, explanation=NOT_CONFIGURED, retryable=True)

    async def get_user(self, user_id: str) -> OktaUser | None:
        raise OktaError(NOT_CONFIGURED)

    async def find_user_by_email(self, email: str) -> OktaUser | None:
        raise OktaError(NOT_CONFIGURED)

    async def get_app(self, app_id: str) -> OktaApp | None:
        raise OktaError(NOT_CONFIGURED)

    async def get_group(self, group_id: str) -> OktaGroup | None:
        raise OktaError(NOT_CONFIGURED)

    async def has_access(self, user_id: str, resource: ResourceRef) -> bool:
        # Unknown, not "no". Answering False lets the write below report the real reason.
        return False

    async def assign_user_to_app(self, user_id: str, app_id: str) -> ProvisionResult:
        return self._fail()

    async def add_user_to_group(self, user_id: str, group_id: str) -> ProvisionResult:
        return self._fail()

    async def unassign_user_from_app(self, user_id: str, app_id: str) -> None:
        raise OktaError(NOT_CONFIGURED)

    async def remove_user_from_group(self, user_id: str, group_id: str) -> None:
        raise OktaError(NOT_CONFIGURED)
