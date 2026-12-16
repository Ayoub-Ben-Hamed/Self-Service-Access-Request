# Self-service access requests on Okta

[![CI](https://github.com/Ayoub-Ben-Hamed/Self-Service-Access-Request/actions/workflows/ci.yml/badge.svg)](https://github.com/Ayoub-Ben-Hamed/Self-Service-Access-Request/actions/workflows/ci.yml)

An employee asks for an Okta app or group and says why. An approver assigned by the
server approves or denies it. On approval, the backend grants the access through the
Okta Management API. Every step lands in an audit trail.

It is a portfolio project for IAM engineering. It uses production-grade patterns
(separation of duties, idempotent provisioning, conditional state transitions,
bounded retries, crash recovery, an audit trail written in the same transaction) but
it is not production-ready: there is no real login, and it runs as one process on
SQLite. [Known limitations](#known-limitations) and
[next steps for production](#next-steps-for-production) are listed below.

## What it shows

| IAM concept | Where it lives |
|-------------|----------------|
| Request and approval with a justification | `POST /requests`, `POST /requests/{id}/decide` |
| Separation of duties | A requester can never decide or retry their own request (403), and the server picks an approver who is not the requester |
| Least privilege toward Okta | The API token belongs to a dedicated service admin with a custom role scoped to the requestable apps and groups |
| Idempotent provisioning | Check access first; "already has it" and Okta's "already assigned" both count as success, so a retry never grants twice |
| Failure handling | Okta 429, 5xx and timeouts are retried within a budget; 401, 403 and 404 fail at once with the Okta error code |
| Audit trail | One append-only event per change, written in the same database transaction as the change |
| Secret hygiene | The token is a `SecretStr`, never logged, masked by the log formatter, and tests fail if it appears anywhere |

## Demo flow

1. Alice opens the catalog, requests the group *Finance Readers* and writes why.
2. The request is `pending`, routed to Bob.
3. Bob approves. The API answers `202` at once and a background task calls Okta.
4. Within a second Alice sees `provisioned`, and the timeline shows who did what.
5. Bob denies another request with a note. Nothing is sent to Okta.
6. A failed request (Okta `E0000006`, missing permission) shows its reason; Bob
   retries it after the fix.
7. Bob requests access for himself: it goes to the backup approver, and Bob sees no
   buttons on it.

Steps 1 to 5 run automatically in a real browser with `npm run smoke`.

## Architecture

```mermaid
flowchart LR
    UI[React UI<br/>identity switcher] -->|/api/v1<br/>X-Demo-User-Id| MW[Middleware<br/>request id, logs,<br/>write limit]
    MW --> R[Routes]
    R --> SVC[Services<br/>business rules,<br/>audit events]
    SVC --> DB[(SQLite)]
    SVC -->|after commit| RUN[Provisioning runner<br/>asyncio task]
    RUN --> GW{{OktaGateway}}
    GW --> REAL[httpx client] --> OKTA[(Okta Management API)]
    GW --> SIM[In-memory fake<br/>tests and demo]
    GW --> NONE[Unconfigured<br/>grants fail clearly]
    RUN --> OUT[outbox.jsonl<br/>notifications]
    RUN --> DB
```

- Routes only parse input and shape output. Every rule lives in `app/services/`.
- Every status change goes through one function that updates the row only if its
  status is still the expected one (`WHERE status = :expected`) and writes the audit
  event in the same transaction. Two simultaneous approvals: one wins, the other
  gets 409.
- The runner opens its own session and holds no transaction while it waits for
  Okta. At startup, requests left in `provisioning` by a crash are run again, which
  is safe because provisioning is idempotent.
- Only `app/okta/client.py` knows Okta paths, headers and error codes. Swapping the
  API token for OAuth changes that file only.

## Request lifecycle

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

No other transitions exist. The HTTP layer can only move a request into
`provisioning`; only the runner moves it out.

## Tech stack

| Choice | Why |
|--------|-----|
| Python 3.11+, FastAPI | Typed request models and generated API docs at `/docs` |
| SQLAlchemy 2 async, SQLite, Alembic | Real migrations and constraints (a partial unique index blocks duplicate open requests) with zero setup |
| Pydantic v2, pydantic-settings | Every setting comes from the environment and is validated at startup |
| httpx, no Okta SDK | Every Okta call is visible, and tests mock it at the HTTP level with respx |
| pytest, respx, coverage, ruff | Tests never touch the network; one linter and formatter |
| React 18, Vite, TypeScript, plain CSS | Small UI with no framework beyond the router |
| Vitest, Playwright | Unit tests for UI logic, one browser smoke test of the main flow |
| GitHub Actions | Lint, backend tests, frontend build and tests, and the smoke test, in parallel |

## Quick start

### Prerequisites

- Python 3.11 or newer, Node 20 or newer, git.
- Optional: an Okta org (a free Integrator org from developer.okta.com). Without one,
  run in simulated mode.
- Commands below are PowerShell on Windows. On Linux or macOS use `.venv/bin/`
  instead of `.venv\Scripts\` and `cp` instead of `Copy-Item`.

### 1. Configure

```powershell
git clone https://github.com/Ayoub-Ben-Hamed/Self-Service-Access-Request.git
cd Self-Service-Access-Request
Copy-Item .env.example .env
```

Pick one mode in `.env`:

| Mode | Set in `.env` | What approvals do |
|------|---------------|-------------------|
| Simulated | `OKTA_SIMULATED=true` | Succeed in memory; nothing reaches Okta |
| Real org | `OKTA_DOMAIN`, `OKTA_API_TOKEN`, `OKTA_TEST_USER_ID`, `OKTA_TEST_APP_ID`, `OKTA_TEST_GROUP_ID` | Grant real access in the org (see [Okta prerequisites](#okta-prerequisites)) |
| Neither | nothing | Fail with "Okta is not configured", on purpose |

### 2. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.seed
.venv\Scripts\uvicorn app.main:app --reload
```

The API runs on http://127.0.0.1:8000, with interactive docs at
http://127.0.0.1:8000/docs. The seed is safe to rerun. It creates Alice, Carol and
Erin (employees), Bob (approver) and Dave (backup approver), four catalog entries
and four requests in different states.

### 3. Frontend

In a second terminal, from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173, choose Alice, and follow the [demo flow](#demo-flow).
Vite forwards `/api` to the backend on port 8000.

### Okta prerequisites

Only for the real-org mode. All of it happens in the Okta Admin Console.

1. Create a dedicated service admin user, for example `svc-access-workflow`.
2. Give it a custom admin role with `okta.users.read`, `okta.apps.read`,
   `okta.apps.assignment.manage`, `okta.groups.read` and
   `okta.groups.members.manage`, limited by a resource set to the requestable app
   and group plus all users. Without custom roles, use Application Administrator
   and Group Membership Administrator, each limited to the test objects. Never a
   super admin.
3. Sign in as that admin and create the API token (Security > API > Tokens). The
   token acts as whoever created it, so a token made by another admin ignores this
   role.
4. Create a test user, a test app and a test group (type `OKTA_GROUP`). Use a target
   app such as a Bookmark App: an app that masters profiles (an HR source) refuses
   API assignments with `E0000076`.
5. Put the domain, the token and the three ids in `.env`, then check them:

```powershell
backend\.venv\Scripts\python scripts\okta_check.py --users --apps --groups
```

It prints whether a token is set (never its value), which admin it acts as, and
whether each test id is usable. `python -m app.seed --from-okta` links the ids to
Alice, Expense App and Finance Readers after the same check.

## Configuration

Every value comes from environment variables or the root `.env` file and is
validated at startup. A bad value stops the app with a message that names the
variable and never prints its value. `.env.example` lists them all with comments.

| Variable | Default | Meaning |
|----------|---------|---------|
| `OKTA_DOMAIN` | empty | Org host, for example `dev-12345678.okta.com` (not the `-admin` host) |
| `OKTA_API_TOKEN` | empty | API token without the `SSWS ` prefix; set together with the domain |
| `OKTA_SIMULATED` | `false` | Provision against an in-memory fake; refused with real Okta settings or in production |
| `APPROVER_EMAIL` | `bob@example.com` in the seed | Designated approver |
| `APP_ENV` | `dev` | `dev` or `test` enable the demo identity header; `production` refuses it |
| `DATABASE_URL` | `backend/access_workflow.db` | SQLAlchemy async URL |
| `OUTBOX_PATH` | `backend/outbox.jsonl` | Where notifications are appended |
| `OKTA_MAX_ATTEMPTS` | `3` | Attempts for Okta 429, 5xx and timeouts (1 to 10) |
| `OKTA_MAX_BACKOFF_SECONDS` | `30` | Longest wait between attempts (0 to 300) |
| `LOG_FORMAT`, `LOG_LEVEL` | `json`, `INFO` | `text` is easier to read in a console |
| `RATE_LIMIT_WRITES_PER_MINUTE` | `30` | Writes per client per minute; `0` turns it off |
| `OKTA_TEST_USER_ID`, `OKTA_TEST_APP_ID`, `OKTA_TEST_GROUP_ID` | empty | Real Okta ids for the seed and the live tests |
| `ENV_FILE` | root `.env` | Another dotenv file; empty means none (CI and the smoke test use that) |

## API

All endpoints are under `/api/v1`. Callers identify themselves with the header
`X-Demo-User-Id: <user id>`. The full, typed reference is generated at `/docs`.

| Endpoint | Does |
|----------|------|
| `GET /health` | Liveness, database check, and the Okta mode: `real`, `simulated` or `unconfigured` |
| `GET /users`, `GET /users/me` | Users for the switcher, the current user |
| `GET /resources` | The active catalog |
| `POST /requests` | Create a request: `resource_id`, `justification` (10 to 1000 characters) |
| `GET /requests` | Own requests, or all for approvers; filters `status`, `requester_id`, `resource_id`, `approver_id` |
| `GET /requests/{id}` | One request, visible to its requester and approvers only (else 404) |
| `POST /requests/{id}/decide` | `approve` (202, provisioning starts) or `deny` with a note (200) |
| `POST /requests/{id}/retry` | Run a failed request again (202) |
| `GET /requests/{id}/audit` | The audit trail in order |

Every error has the same shape, `{"error": {"code": "...", "message": "..."}}`, and
every response carries `X-Request-Id`, which also appears on the server's log lines.

| Status | Codes |
|--------|-------|
| 401 | `missing_identity`, `invalid_identity`, `unknown_user`, `authentication_not_configured` |
| 403 | `not_an_approver`, `self_approval_forbidden`, `not_assigned_approver` |
| 404 | `request_not_found`, `not_found` |
| 405 | `method_not_allowed` |
| 409 | `invalid_transition`, `duplicate_open_request`, `no_approver_available` |
| 413 | `payload_too_large` |
| 422 | `validation_error`, `resource_inactive`, `unknown_resource` |
| 429 | `rate_limited` |
| 500 | `internal_error` |

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest
.venv\Scripts\python -m coverage run -m pytest ; .venv\Scripts\python -m coverage report
.venv\Scripts\ruff check . ; .venv\Scripts\ruff format --check .
```

282 backend tests, no network. `tests/test_scenarios.py` holds one end-to-end test
per scenario (S1 to S18: approval, denial, Okta 403, 404, 401 and 429, retry, crash
recovery, separation of duties, visibility, simultaneous decisions, duplicate
requests). Coverage is about 94%.

Live tests call the real org and are opt-in. They need the real-org `.env` and skip
without the `OKTA_TEST_*` ids. They assign and remove the test user, so use a
developer org.

```powershell
.venv\Scripts\python -m pytest -m live -v
```

Frontend, from `frontend/`:

```powershell
npm run build
npm test
```

```powershell
$env:PLAYWRIGHT_CHANNEL="msedge" ; npm run smoke
```

The smoke test starts its own backend on port 8765 with a temporary database and
simulated Okta, ignores `.env`, and drives the request, approve and deny flow in a
real browser. Use `chrome` as the channel, or run `npx playwright install chromium`
once and leave the variable unset.

## Project structure

```
backend/
  app/
    main.py             app factory, startup recovery
    config.py           settings, validated at startup
    api/                routes, dependencies (current user), middleware
    services/           business rules and audit events
    lifecycle.py        allowed status transitions
    provisioning.py     background runner, retries, recovery
    okta/               gateway interface, httpx client, fake, unconfigured
    notifications.py    outbox writer
    seed.py             idempotent demo data
  alembic/              migrations
  tests/                unit, API, pipeline, scenario and live tests
frontend/
  src/api/              the only HTTP client
  src/auth/             the only place that knows the current user
  src/pages/, components/
  e2e/                  Playwright smoke test
scripts/okta_check.py   token check and id discovery
.github/workflows/ci.yml
```

## Security notes

- **No real login.** The UI sends `X-Demo-User-Id` and the backend trusts it, only
  when `APP_ENV` is `dev` or `test`. Anyone who reaches the API can act as anyone.
  Separation of duties is enforced and tested, but the identity under it is not
  authenticated. The API binds to localhost.
- **API token.** An SSWS token carries the full permissions of the admin who created
  it and expires only after 30 days unused. The setup limits it with a dedicated
  admin and a scoped custom role. It is read from the environment only, sent only to
  the configured org host (foreign pagination links are refused, redirects are not
  followed), and never logged or returned.
- **Input.** Ids are bounded, text has length limits, unknown fields and filters are
  refused, bodies are capped at 64 KB, and ids that are not Okta ids are refused
  before any Okta call.
- **Logs.** JSON lines with a request id. No bodies, headers, query strings,
  justifications or notes. The formatter masks the token and anything shaped like
  `SSWS ...` or `Bearer ...`.
- **Audit.** Append-only by code, not by database permission, and without tamper
  evidence.
- **Dependencies** are pinned exactly; `npm audit` reports no vulnerabilities. CI runs
  with read-only permissions and placeholder Okta values on a `.invalid` domain.

## Known limitations

- Demo identity header instead of authentication.
- One approval step and one designated approver; an approver can approve any
  catalog item for anyone.
- No revocation, expiry or access review. Granted access stays until removed in Okta.
- Provisioning runs as an in-process asyncio task. A crash delays a grant until the
  next start; it does not lose or double it. It does not scale past one process.
- SQLite, and an in-memory write limit that resets on restart.
- Notifications are lines in a file, not email.
- The live app-assignment path was blocked in the test org by a profile-master app
  (`E0000076`); the live group path passes.

## Next steps for production

1. **OIDC login.** Authorization Code with PKCE in the UI; the backend validates the
   access token and maps `sub` to the local user. Only `app/api/deps.py` and
   `frontend/src/auth/identity.ts` change.
2. **OAuth 2.0 service app** with `private_key_jwt` and only the scopes it needs
   (`okta.users.read`, `okta.apps.manage`, `okta.groups.manage`) instead of an API
   token; key in a secret manager, short-lived tokens.
3. **Durable job queue** for provisioning, with several workers and a sweep for stuck
   jobs.
4. **PostgreSQL**, migrations run by the deploy, database roles that cannot update
   or delete audit rows, audit export to a SIEM.
5. **Real notifications** by email or chat through the queue.
6. **Multi-step approvals**: resource owner, then manager, with policies per
   resource.
7. **Access expiry and recertification**: time-bound grants, periodic reviews, and
   automatic revocation.
8. TLS, CORS limited to the UI origin, security headers, rate limiting at the edge.
