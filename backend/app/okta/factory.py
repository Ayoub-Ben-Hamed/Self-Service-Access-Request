"""Pick the gateway the app uses (D-043, revised by D-049).

- OKTA_DOMAIN and OKTA_API_TOKEN set: the real httpx gateway ("real").
- OKTA_SIMULATED=true (dev and test only): a permissive in-memory fake ("simulated"), so a
  demo works end to end without an org. Nothing is written to Okta.
- Neither: a gateway that fails every grant with a clear reason ("unconfigured"). The app
  starts; no request is ever shown as granted when nothing was granted.

`GET /health` reports which one is active, and the UI shows it.
"""

import logging
from typing import Literal

from app.config import Settings
from app.okta.client import HttpxOktaGateway
from app.okta.fake import FakeOktaGateway
from app.okta.gateway import OktaGateway
from app.okta.unconfigured import UnconfiguredOktaGateway

log = logging.getLogger(__name__)

OktaMode = Literal["real", "simulated", "unconfigured", "injected"]


def build_gateway(settings: Settings) -> tuple[OktaGateway, OktaMode]:
    if settings.okta_configured:
        return HttpxOktaGateway.from_settings(settings), "real"
    if settings.okta_simulated:
        log.warning(
            "OKTA_SIMULATED=true: provisioning is simulated in memory; nothing reaches Okta"
        )
        return FakeOktaGateway(
            max_attempts=settings.okta_max_attempts, permissive=True
        ), "simulated"
    log.warning(
        "Okta is not configured (OKTA_DOMAIN, OKTA_API_TOKEN): approvals will end in 'failed' "
        "with a clear reason. Set both, or OKTA_SIMULATED=true for a demo."
    )
    return UnconfiguredOktaGateway(), "unconfigured"
