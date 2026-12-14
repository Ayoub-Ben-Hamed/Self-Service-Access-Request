"""Checks used when registering users and catalog resources (seed, okta_check script).

They answer "can this local record be provisioned through Okta?" and say why not.
"""

from dataclasses import dataclass

from app.models import ResourceType
from app.okta.gateway import OktaGateway


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    reason: str
    name: str | None = None  # Okta display name or label, when found


async def check_user(gateway: OktaGateway, user_id: str) -> CheckResult:
    user = await gateway.get_user(user_id)
    if user is None:
        return CheckResult(False, f"No Okta user with id {user_id}")
    if user.status != "ACTIVE":
        return CheckResult(False, f"Okta user is {user.status}, not ACTIVE", user.login)
    return CheckResult(True, "Active Okta user", user.login)


async def check_resource(gateway: OktaGateway, type: ResourceType, okta_id: str) -> CheckResult:
    if type is ResourceType.APP:
        app = await gateway.get_app(okta_id)
        if app is None:
            return CheckResult(False, f"No Okta app with id {okta_id}")
        if app.status != "ACTIVE":
            return CheckResult(False, f"Okta app is {app.status}, not ACTIVE", app.label)
        if "PROFILE_MASTERING" in app.features:
            # A source of identities (for example an HR system) cannot be a provisioning
            # target: Okta refuses API assignments with E0000076.
            return CheckResult(
                False, "App is a profile master (import source); it cannot be assigned", app.label
            )
        return CheckResult(True, "Active Okta app", app.label)

    group = await gateway.get_group(okta_id)
    if group is None:
        return CheckResult(False, f"No Okta group with id {okta_id}")
    if group.type != "OKTA_GROUP":
        # APP_GROUP members come from app imports; BUILT_IN groups cannot be changed.
        return CheckResult(
            False, f"Group type {group.type} cannot be changed through the API", group.name
        )
    return CheckResult(True, "Okta-managed group (OKTA_GROUP)", group.name)
