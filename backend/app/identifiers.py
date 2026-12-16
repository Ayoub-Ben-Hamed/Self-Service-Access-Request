"""Formats of external identifiers: Okta object ids and the Okta org domain.

Kept free of other app imports, so both the settings and the Okta client can use it.

Okta object ids are 20 characters: a 3-character type prefix and 17 letters or digits
(for example `00u1a2b3c4d5e6f7g8h9`). The prefixes are stable across orgs: `00u` users,
`0oa` app instances, `00g` groups. Checking the format before calling Okta turns a
placeholder or a pasted typo into a clear reason instead of a 404 from Okta.
"""

import re
from typing import Literal

OktaKind = Literal["user", "app", "group"]

OKTA_ID_PREFIX: dict[OktaKind, str] = {"user": "00u", "app": "0oa", "group": "00g"}
_OKTA_ID = re.compile(r"[A-Za-z0-9]{20}")
_HOST_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def okta_id_problem(kind: OktaKind, value: str) -> str | None:
    """None if `value` looks like an Okta id of this kind, else a short explanation."""
    prefix = OKTA_ID_PREFIX[kind]
    if not _OKTA_ID.fullmatch(value) or not value.startswith(prefix):
        shown = value if len(value) <= 40 else value[:37] + "..."
        return (
            f"{shown!r} is not an Okta {kind} id (expected {prefix} followed by 17 letters "
            "or digits)"
        )
    return None


def normalize_domain(domain: str) -> str:
    """Accept "dev-1.okta.com", "https://dev-1.okta.com" or with a trailing slash.

    Raises ValueError for anything that is not a plain host name, and for the Admin
    Console host (`...-admin.okta.com`), which is a common copy-paste mistake.
    """
    value = domain.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
    labels = value.split(".")
    if (
        len(value) > 253
        or len(labels) < 2
        or not all(_HOST_LABEL.fullmatch(label) for label in labels)
    ):
        raise ValueError("OKTA_DOMAIN must be a host name such as dev-12345678.okta.com")
    if labels[0].endswith("-admin"):
        raise ValueError("OKTA_DOMAIN is the Admin Console host; use the org host without '-admin'")
    return value
