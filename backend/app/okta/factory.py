"""Pick the gateway the app uses (D-043).

- OKTA_DOMAIN and OKTA_API_TOKEN set: the real httpx gateway ("real").
- Not set: a permissive in-memory fake ("simulated"), with a loud warning, so the demo
  still works end to end without an Okta org. `GET /health` reports which one is active.
"""

import logging
from typing import Literal

from app.config import Settings
from app.okta.client import HttpxOktaGateway
from app.okta.fake import FakeOktaGateway
from app.okta.gateway import OktaGateway

log = logging.getLogger(__name__)

OktaMode = Literal["real", "simulated", "injected"]


def build_gateway(settings: Settings) -> tuple[OktaGateway, OktaMode]:
    if settings.okta_domain and settings.okta_api_token:
        return HttpxOktaGateway.from_settings(settings), "real"
    log.warning(
        "OKTA_DOMAIN / OKTA_API_TOKEN not set: provisioning is SIMULATED in memory. "
        "Nothing is written to Okta."
    )
    return FakeOktaGateway(max_attempts=settings.okta_max_attempts, permissive=True), "simulated"
