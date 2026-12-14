# Progress

## Module status

| # | Module | Status | Tag | Write-up |
|---|--------|--------|-----|----------|
| 0 | Foundation: environment checks, docs, plan | done | m0 | [00-foundation](modules/00-foundation.md) |
| 1 | Data layer and project skeleton | not started | | |
| 2 | Backend API and domain logic (no Okta) | not started | | |
| 3 | Okta integration | not started | | |
| 4 | Frontend | not started | | |
| 5 | Approval to provisioning pipeline | not started | | |
| 6 | End-to-end verification and hardening | not started | | |
| 7 | Documentation and final audit | not started | | |

## Current state

Documentation skeleton and plan only. No application code exists. Next step is
module 1 (data layer and project skeleton).

## Module 0 checks (2026-12-14)

| Check | Result |
|-------|--------|
| Python | 3.13.14 (meets 3.11+) |
| pip | 26.3 |
| venv | available (`import venv` succeeds) |
| Node | v24.18.0 (meets 20+) |
| npm | 11.16.0 |
| git | 2.55.0, user.name and user.email configured globally |
| Git repository | was not a repo; initialized with branch `main` |
| Working directory | empty before Module 0 (nothing to preserve) |
| Network to developer.okta.com | reachable, HTTP 200 for the API reference pages |
| .env file | absent |
| OKTA_DOMAIN, OKTA_API_TOKEN, APPROVER_EMAIL | not set (no .env) |
| OKTA_TEST_USER_ID, OKTA_TEST_APP_ID, OKTA_TEST_GROUP_ID | not set (optional) |
| Okta token check (GET /api/v1/users/me) | pending: credentials not provided |

## Open questions for the user

1. Create `.env` from `.env.example` with `OKTA_DOMAIN`, `OKTA_API_TOKEN` and
   `APPROVER_EMAIL`. Needed by module 3 at the latest; modules 1 and 2 work
   without it.
2. Which Okta org will be used? A free Okta Integrator (developer) org is
   recommended so live tests cannot affect real users.
3. In that org, create or pick: two or three test users (one is the approver), one
   app to request, and one Okta group (`OKTA_GROUP` type) to request. Put their ids
   in `OKTA_TEST_USER_ID`, `OKTA_TEST_APP_ID`, `OKTA_TEST_GROUP_ID` for opt-in live
   tests. Module 3 documents the exact console steps in OKTA_SETUP.md.
4. Confirm that the API token may be created by a dedicated service admin with a
   limited admin role rather than the super admin account (D-001).
