# Plan

This file is the source of truth for the project's contracts: status names, table
names, the Okta gateway interface, endpoint paths and headers. Changing any of them
requires an update here and an entry in DECISIONS.md in the same change.

Defaults that differ from the original Module 0 brief are marked with the decision
that introduced them, for example (D-004).

## 1. Architecture and stack

```mermaid
flowchart LR
    UI[React UI<br/>demo identity switcher] -->|HTTP /api/v1<br/>X-Demo-User-Id| API[FastAPI]
    API --> SVC[Domain services<br/>rules + state machine]
    SVC --> DB[(SQLite<br/>SQLAlchemy async)]
    SVC --> PROV[Provisioning runner]
    PROV --> GW{{OktaGateway protocol}}
    GW --> REAL[HttpxOktaGateway] -->|SSWS token| OKTA[(Okta org)]
    GW --> FAKE[FakeOktaGateway<br/>tests only]
```

Backend:

- Python 3.11 or newer. FastAPI for the HTTP layer.
- SQLAlchemy 2.x in async mode with SQLite through aiosqlite. Alembic for
  migrations. SQLite keeps the demo zero-setup; the models avoid SQLite-only
  features except the partial unique index in section 2, which PostgreSQL also
  supports.
- Pydantic v2 for request and response schemas, pydantic-settings for configuration.
- httpx for Okta calls. No Okta SDK, so every HTTP request, header and error path
  is visible in the code and can be mocked with respx (D-002).
- pytest, pytest-asyncio and respx for tests. ruff for lint and format.

Frontend:

- React 18 with Vite. Plain CSS with CSS custom properties, no UI framework (D-008).
  The UI is small and the code should be easy to read for a reviewer.
- Vite dev server proxies `/api` to the backend, so there is no CORS setup in dev.

Okta access:

- The backend authenticates to Okta with an API token sent as
  `Authorization: SSWS <token>` (D-001).
- The production-grade alternative is an OAuth 2.0 service app (client credentials
  with `private_key_jwt`, optionally DPoP) that is granted only the scopes it needs,
  such as `okta.users.read`, `okta.apps.manage` and `okta.groups.manage`, plus an
  admin role scoped to the requestable resources. Tokens are short-lived and scopes
  are explicit, which an SSWS token does not offer: an SSWS token inherits all
  permissions of the admin who created it and lives until revoked or unused for 30
  days. It is used here because it needs one console step instead of a key pair
  and app registration, and because the gateway interface hides the auth method.
  Switching later only touches the gateway's auth header code.
- Mitigation while using SSWS: create the token as a dedicated service admin with
  the narrowest admin role that can assign the requestable apps and manage the
  requestable groups (documented in OKTA_SETUP.md in module 3).

User identity in the demo:

- There is no login. The UI has a dev-only identity switcher that lists local users
  and sends the chosen user's id in the `X-Demo-User-Id` header (D-009). The
  backend accepts this header only when `APP_ENV=dev`; otherwise every request is
  rejected with 401.
- This is a demo simplification. It means anyone who can reach the API can act as
  any user, including the approver. The production replacement is Okta OIDC: the
  UI signs in with Authorization Code + PKCE, the backend validates the access
  token (issuer, audience, signature against the org's JWKS, expiry) and maps the
  `sub` claim to `users.okta_id`. Approver status would come from an Okta group
  claim rather than a local flag. The dependency that resolves the current user is
  the single place that changes.

## 2. Domain model

All ids are integers assigned by the database except `okta_id`. Timestamps are
stored in UTC.

`users`

| Column | Type | Notes |
|--------|------|-------|
| id | int PK | |
| okta_id | str, unique, not null | Okta user id (00u...) used for provisioning |
| email | str, unique, not null | |
| display_name | str, not null | |
| is_approver | bool, default false | set for the user matching APPROVER_EMAIL |
| created_at | datetime | |

`resources`: the requestable catalog. Only resources listed here can be requested;
the catalog is curated by the seed step, not mirrored from all of Okta (D-010).

| Column | Type | Notes |
|--------|------|-------|
| id | int PK | |
| okta_id | str, not null | Okta app id (0oa...) or group id (00g...) |
| type | enum `app`, `group` | unique together with okta_id |
| name | str, not null | |
| description | str | shown to requesters |
| active | bool, default true | inactive resources cannot be requested |

`access_requests`

| Column | Type | Notes |
|--------|------|-------|
| id | int PK | |
| requester_id | FK users | |
| resource_id | FK resources | |
| approver_id | FK users, nullable | the user who decided; null until decided (D-004) |
| status | enum, see section 3 | |
| justification | text, not null | 10 to 1000 characters |
| decision_note | text, nullable | required on deny, optional on approve |
| failure_reason | text, nullable | last provisioning failure, cleared on success |
| provisioning_attempts | int, default 0 | total Okta write attempts (D-003) |
| provisioning_started_at | datetime, nullable | set each time the request enters provisioning (D-003) |
| requested_at | datetime | |
| decided_at | datetime, nullable | |
| provisioned_at | datetime, nullable | |

Constraint: a partial unique index on `(requester_id, resource_id)` where status is
`pending` or `provisioning`. The database enforces the one-open-request rule even
under concurrent requests (D-005).

`audit_events`: append-only. No update or delete code path exists.

| Column | Type | Notes |
|--------|------|-------|
| id | int PK | |
| request_id | FK access_requests | |
| actor_id | FK users, nullable | null for system actions (provisioning, recovery) |
| event_type | str | see section 3 |
| detail | JSON | status change, notes, Okta error code, attempt number |
| created_at | datetime | |

Audit events are written in the same database transaction as the state change they
describe, so a committed transition always has its event and vice versa (D-013).

## 3. Request lifecycle

Statuses: `pending`, `denied`, `provisioning`, `provisioned`, `failed`.

```mermaid
stateDiagram-v2
    [*] --> pending: request.created
    pending --> denied: request.denied
    pending --> provisioning: request.approved
    provisioning --> provisioned: provisioning.succeeded
    provisioning --> failed: provisioning.failed
    failed --> provisioning: request.retried
    denied --> [*]
    provisioned --> [*]
```

No other transitions exist. `denied` and `provisioned` are terminal. `failed` is
terminal unless an approver retries it.

Transitions are implemented as a conditional update
(`UPDATE ... SET status = :new WHERE id = :id AND status = :expected`). If no row
changes, another actor got there first and the caller receives a conflict. This is
what makes a second decision fail even when two decisions arrive at the same time
(D-005).

Audit event types:

| event_type | Written when | actor |
|------------|--------------|-------|
| request.created | request submitted | requester |
| request.denied | pending -> denied | approver |
| request.approved | pending -> provisioning | approver |
| request.retried | failed -> provisioning | approver |
| provisioning.attempt_failed | a retryable Okta error (429) before the attempt limit | system |
| provisioning.succeeded | provisioning -> provisioned, detail says whether access already existed | system |
| provisioning.failed | provisioning -> failed, detail has the Okta error code | system |
| provisioning.recovered | a stuck provisioning request was picked up again after restart | system |

Every status transition writes exactly one transition event. The
`attempt_failed` and `recovered` events are informational and carry no transition.

## 4. Business rules

| Rule | Enforcement | HTTP result |
|------|-------------|-------------|
| One open (pending or provisioning) request per user and resource | partial unique index plus service check | 409 `duplicate_open_request` |
| Only active catalog resources can be requested | service check | 422 `resource_inactive` |
| A user cannot decide their own request (separation of duties) | service check before the transition | 403 `self_approval_forbidden` |
| Only a user with `is_approver` can decide or retry | service check | 403 `not_an_approver` |
| A decision is possible only from `pending`; a second decision conflicts | conditional update | 409 `invalid_transition` |
| Retry is possible only from `failed` | conditional update | 409 `invalid_transition` |
| Deny requires a note | schema validation | 422 |
| Provisioning is idempotent: access that already exists counts as success | gateway checks before writing and maps "already assigned" responses to success | n/a |
| A request never stays in `provisioning` forever | bounded attempts, startup recovery and stale sweep (D-006) | n/a |

Separation of duties note: with a single designated approver, a request by the
approver themself cannot be approved by anyone. That is intentional. It surfaces as
a pending request that needs a second approver, which is listed as a known
limitation rather than solved with a bypass.

Recovery rule (D-006): provisioning runs as an in-process async task after the
approval commits. The database status, not the task, is the source of truth. On
startup the app selects every request in `provisioning` and runs provisioning again,
writing `provisioning.recovered` first. A periodic sweep does the same for requests
whose `provisioning_started_at` is older than `PROVISIONING_STALE_SECONDS`. Because
provisioning checks existing access first and treats "already assigned" as
success, running it twice is safe.

Retry policy (D-007): for HTTP 429 the gateway reports `retryable=True` and the
wait time from `Retry-After` or `X-Rate-Limit-Reset`. The runner waits (capped at
`OKTA_MAX_BACKOFF_SECONDS`) and tries again, up to `OKTA_MAX_ATTEMPTS` attempts in
total for one run. When the limit is reached the request moves to `failed` with the
reason. Non-retryable errors (403, 404, 400) fail immediately.

## 5. API outline

All paths are under `/api/v1`. The current user comes from `X-Demo-User-Id` (dev
only). Errors use one shape: `{"error": {"code": "<snake_case>", "message": "..."}}`.
Module 2 refines payloads and records changes here.

| Method and path | Who | Purpose |
|-----------------|-----|---------|
| GET /health | anyone | liveness plus database check |
| GET /users | anyone in dev | list users for the identity switcher |
| GET /users/me | authenticated | current user |
| GET /resources | authenticated | active requestable resources |
| POST /requests | authenticated | create a request: `resource_id`, `justification` |
| GET /requests | authenticated | list; requesters see their own, approvers see all; filters `status`, `requester_id`, `resource_id` |
| GET /requests/{id} | requester or approver | one request |
| POST /requests/{id}/decide | approver, not the requester | body `decision` (`approve` or `deny`), `note` |
| POST /requests/{id}/retry | approver | failed -> provisioning |
| GET /requests/{id}/audit | requester or approver | audit events in order |

Decide and retry return `202 Accepted` with the updated request when they start
provisioning, since the Okta call completes after the response.

## 6. Okta integration contract

The backend depends on a protocol, not on httpx directly. Signatures are the
target; module 3 may refine names and records the change.

```python
class OktaGateway(Protocol):
    async def get_user(self, user_id: str) -> OktaUser | None: ...
    async def find_user_by_email(self, email: str) -> OktaUser | None: ...
    async def app_exists(self, app_id: str) -> bool: ...
    async def group_exists(self, group_id: str) -> bool: ...
    async def has_access(self, user_id: str, resource: ResourceRef) -> bool: ...
    async def assign_user_to_app(self, user_id: str, app_id: str) -> ProvisionResult: ...
    async def add_user_to_group(self, user_id: str, group_id: str) -> ProvisionResult: ...

@dataclass(frozen=True)
class ProvisionResult:
    success: bool
    already_had_access: bool
    detail: str
    okta_error_code: str | None = None   # for example E0000007
    http_status: int | None = None
    retryable: bool = False
    retry_after_seconds: float | None = None
```

Rules:

- Write methods never raise for expected Okta outcomes (400, 401, 403, 404, 409,
  429). They return a `ProvisionResult`. Transport errors and 5xx responses are reported
  as `retryable=True` results as well.
- Read methods return `None` or `False` for 404. A 401 (bad or revoked token)
  raises `OktaAuthError`, since no request can succeed until an operator fixes it.
- The token is never included in exceptions, logs, `detail` strings or repr output.
- Implementations: `HttpxOktaGateway` (real) and `FakeOktaGateway` (in memory, with
  switches to simulate 403, 404, 429 and "already assigned"). All automated tests
  use the fake or respx. Live tests against a real org are marked `live`, are
  skipped unless `OKTA_TEST_*` variables are set, and run only with `-m live`.

Expected Okta endpoints, to be checked against the current API reference in
module 3:

| Operation | Endpoint |
|-----------|----------|
| token check | GET /api/v1/users/me |
| get user | GET /api/v1/users/{id} |
| find user by email | GET /api/v1/users?search=profile.email eq "..." |
| app exists | GET /api/v1/apps/{appId} |
| group exists | GET /api/v1/groups/{groupId} |
| app access check | GET /api/v1/apps/{appId}/users/{userId} |
| assign to app | POST /api/v1/apps/{appId}/users with body `{"id": userId}` |
| group access check | GET /api/v1/users/{userId}/groups |
| add to group | PUT /api/v1/groups/{groupId}/users/{userId} |

Only groups of type `OKTA_GROUP` are requestable. App-sourced groups (`APP_GROUP`)
cannot be changed through the groups API, so the seed step rejects them.

## 7. Repo layout

```
backend/
  app/
    main.py            app factory, lifespan (recovery sweep)
    config.py          pydantic-settings
    db.py              engine and session
    models.py          SQLAlchemy models
    schemas.py         Pydantic schemas
    api/               routers, dependencies (current user)
    services/          request service, state machine, audit, provisioning runner
    okta/              gateway protocol, httpx gateway, fake gateway, errors
  alembic/             migrations
  tests/               unit, api and (opt-in) live tests
  pyproject.toml
frontend/
  src/                 pages, components, api client
scripts/               seed and helper scripts
docs/                  documentation (see docs/README.md)
CLAUDE.md  .env.example  .gitignore  README.md (module 7)
```

## 8. Module plan

| # | Module | Goal | Depends on | Delivers | Next module can rely on |
|---|--------|------|------------|----------|-------------------------|
| 1 | Data layer and project skeleton | Backend package, config, models, first migration, seed | m0 docs | pyproject, settings, the four tables with constraints, Alembic baseline, seed script with fixture users and resources, test harness (in-memory SQLite) | `alembic upgrade head` builds the schema; seeded users and resources; working `pytest` and `ruff` commands |
| 2 | Backend API and domain logic (no Okta) | All endpoints and rules with provisioning stubbed | m1 | routers, request service, state machine with conditional updates, audit writer, demo identity dependency, error shape | Stable API from section 5; S3, S6, S7, S8, S12, S13, S14, S16 tested; a provisioning hook to plug the runner into |
| 3 | Okta integration | Real and fake gateway behind the protocol | m1 (m2 for wiring later) | `HttpxOktaGateway`, `FakeOktaGateway`, respx tests for each Okta outcome, opt-in live tests, Okta seed sync, OKTA_SETUP.md draft | A gateway that returns `ProvisionResult` for every Okta outcome; verified endpoint list |
| 4 | Frontend | Usable UI for requester and approver | m2 API | identity switcher, catalog and request form, my requests, approver queue with decide and retry, audit timeline | A UI to drive every scenario by hand |
| 5 | Approval to provisioning pipeline | Connect decide and retry to the gateway | m2, m3 | provisioning runner, 429 retry policy, startup recovery and stale sweep | S1, S2, S4, S5, S9, S10, S11, S15, S17 tested with the fake gateway |
| 6 | End-to-end verification and hardening | Prove it works against a real org and close gaps | m4, m5 | live run of the main scenarios, input limits, logging review (no token), concurrency tests for duplicate and double decide (S18) | Every scenario tested or explicitly deferred; known limitations listed |
| 7 | Documentation and final audit | Make the project readable for reviewers | m6 | root README, architecture with diagrams, security notes, limitations and production path, final review of all docs | A finished, tagged portfolio project |

Out of scope for all modules: revocation and time-bound access, multiple approvers
or approval chains, real login, notifications, deployment. They are listed as the
production path in module 7.

## 9. Conventions

- Type hints on all functions. ruff for lint and format, with the config in
  `backend/pyproject.toml`.
- pytest for all tests. Tests never reach the network unless marked `live`.
- Configuration only through environment variables, loaded once by pydantic-settings.
  No secrets in code, tests or fixtures.
- Small commits with imperative subjects. One git tag per finished module (`m0` to
  `m7`).
- Time is UTC everywhere; the UI formats it for display.
- Logging uses the standard library logger with request ids, never the token or
  full Okta response bodies.

Environment variables (see `.env.example`): `OKTA_DOMAIN`, `OKTA_API_TOKEN`,
`APPROVER_EMAIL`, `APP_ENV`, `DATABASE_URL`, `OKTA_MAX_ATTEMPTS`,
`OKTA_MAX_BACKOFF_SECONDS`, `PROVISIONING_STALE_SECONDS` (added in module 5), and
the optional `OKTA_TEST_USER_ID`, `OKTA_TEST_APP_ID`, `OKTA_TEST_GROUP_ID`.
