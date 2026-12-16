"""Check the Okta connection and look up ids. Prints no secret.

Run with the backend virtualenv, from the repository root:

    backend\\.venv\\Scripts\\python scripts\\okta_check.py
    backend\\.venv\\Scripts\\python scripts\\okta_check.py --users al --apps exp --groups fin

Without arguments it checks the token (GET /users/me) and validates OKTA_TEST_USER_ID,
OKTA_TEST_APP_ID and OKTA_TEST_GROUP_ID when they are set.
"""

import argparse
import asyncio
import sys

from app.config import MissingConfigError, get_settings
from app.models import ResourceType
from app.okta.client import HttpxOktaGateway
from app.okta.types import OktaError
from app.okta.validation import check_resource, check_user


def row(*cells: str) -> None:
    print("  " + "  ".join(f"{c:<28}" for c in cells).rstrip())


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    print(f"OKTA_DOMAIN:    {settings.okta_domain or '(not set)'}")
    print(f"OKTA_API_TOKEN: {'set' if settings.okta_api_token else '(not set)'}")
    try:
        gateway = HttpxOktaGateway.from_settings(settings, timeout_seconds=15.0)
    except (MissingConfigError, ValueError) as exc:
        print(f"\nCannot connect: {exc}")
        return 2

    async with gateway:
        try:
            admin = await gateway.get_current_admin()
        except OktaError as exc:
            print(f"\nToken check FAILED: {exc}")
            return 1
        print(f"\nToken check OK. The token acts as {admin.login} ({admin.status}).")
        print("It has every permission of that admin (see README.md, Okta prerequisites).")

        test_ids = [
            ("OKTA_TEST_USER_ID", settings.okta_test_user_id, None),
            ("OKTA_TEST_APP_ID", settings.okta_test_app_id, ResourceType.APP),
            ("OKTA_TEST_GROUP_ID", settings.okta_test_group_id, ResourceType.GROUP),
        ]
        print("\nTest ids:")
        for name, value, kind in test_ids:
            if not value:
                row(name, "(not set)")
                continue
            result = await (
                check_user(gateway, value) if kind is None else check_resource(gateway, kind, value)
            )
            status = "OK" if result.ok else "PROBLEM"
            row(name, value, status, f"{result.name or ''} {result.reason}")

        if args.users is not None:
            print(f"\nUsers matching {args.users!r}:")
            for u in await gateway.list_users(args.users or None):
                row(u.id, u.login, u.status)
        if args.apps is not None:
            print(f"\nApps matching {args.apps!r}:")
            for a in await gateway.list_apps(args.apps or None):
                row(a.id, a.label, a.status)
        if args.groups is not None:
            print(f"\nGroups matching {args.groups!r}:")
            for g in await gateway.list_groups(args.groups or None):
                row(g.id, g.name, g.type)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--users", nargs="?", const="", help="list users (optional prefix)")
    parser.add_argument("--apps", nargs="?", const="", help="list apps (optional prefix)")
    parser.add_argument("--groups", nargs="?", const="", help="list groups (optional prefix)")
    sys.exit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
