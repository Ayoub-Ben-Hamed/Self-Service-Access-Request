# Decisions

Numbered log. Each entry has context, decision and consequences. Entries are not
edited after the fact; a later decision supersedes an earlier one by number.

## D-001 Okta API token (SSWS) instead of an OAuth 2.0 service app

- Context: the backend needs to read users, apps and groups and write app
  assignments and group memberships. Okta offers SSWS API tokens and OAuth 2.0
  service apps with scoped access tokens.
- Decision: use an SSWS token for this demo, created by a dedicated service admin
  with the narrowest admin role that covers the requestable resources.
- Consequences: one console step to set up. The token carries its creator's full
  admin permissions and does not expire on a short schedule, so it is the weaker
  option for production. PLAN.md section 1 documents the OAuth 2.0 service app
  (`private_key_jwt`, explicit scopes) as the production path. The gateway hides
  the auth method so the switch is contained.

## D-002 httpx instead of the Okta Python SDK

- Context: the brief asks for visible, testable HTTP interaction.
- Decision: call the Okta Management API with httpx and mock it with respx.
- Consequences: more code for pagination and error parsing, but every request,
  header and error path is explicit and reviewable. Rate-limit headers are handled
  directly.

## D-003 Two extra columns on access_requests

- Context: the brief requires bounded retries and that no request stays in
  `provisioning` forever, including after a restart.
- Decision: add `provisioning_attempts` (int) and `provisioning_started_at`
  (datetime) to `access_requests`.
- Consequences: the runner can enforce the attempt limit and the stale sweep can
  find stuck requests with a simple query, without parsing audit events.

## D-004 approver_id records who decided

- Context: with a single designated approver, `approver_id` could mean either "the
  approver assigned at creation" or "the user who decided".
- Decision: `approver_id` is null until a decision and then holds the deciding user.
  The designated approver is the user flagged `is_approver` (seeded from
  `APPROVER_EMAIL`).
- Consequences: the field is accurate audit data and keeps working if more
  approvers are added later. Assignment to a specific approver is out of scope.

## D-005 Database-enforced invariants for duplicates and double decisions

- Context: "one open request per user and resource" and "a second decision returns
  a conflict" must hold under concurrent requests, not only in sequential tests.
- Decision: a partial unique index on `(requester_id, resource_id)` for status in
  (`pending`, `provisioning`), and every transition as a conditional update on the
  expected current status.
- Consequences: the service still checks first to return a clean error, but the
  database is the final guard. Both features exist in SQLite and PostgreSQL.

## D-006 In-process provisioning with database status as source of truth

- Context: provisioning must not block the approval response and must survive
  restarts. A message queue would add infrastructure for a demo.
- Decision: run provisioning as an in-process async task after the approval commits.
  On startup, re-run every request found in `provisioning`. A periodic sweep re-runs
  requests whose `provisioning_started_at` is older than
  `PROVISIONING_STALE_SECONDS`. Idempotent provisioning makes repeats safe.
- Consequences: no extra services. Running several backend processes would need a
  lease (for example `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL); this is a
  documented limitation.

## D-007 Bounded retry policy for Okta 429

- Context: Okta rate limits per endpoint and returns `Retry-After` or
  `X-Rate-Limit-Reset`.
- Decision: the gateway reports 429 as `retryable` with the wait time. The runner
  retries up to `OKTA_MAX_ATTEMPTS` (default 3) per run, waiting at most
  `OKTA_MAX_BACKOFF_SECONDS` (default 30). 5xx and transport errors use the same
  path. 4xx other than 429 fail at once.
- Consequences: a request reaches a terminal state in bounded time. An approver can
  still retry a failed request manually.

## D-008 Frontend styling: plain CSS

- Context: the brief leaves styling open.
- Decision: plain CSS with custom properties, no Tailwind or component library.
- Consequences: no extra build tooling. The UI is small, so the cost in CSS volume
  is low and the markup stays readable.

## D-009 Demo identity through the X-Demo-User-Id header

- Context: the brief asks for a dev-only identity switcher with no real login.
- Decision: the UI sends the selected user's local id in `X-Demo-User-Id`. The
  backend reads it in one dependency, only when `APP_ENV=dev`.
- Consequences: any caller can impersonate any user in dev. Docs state this plainly
  and describe the OIDC replacement (PLAN.md section 1).

## D-010 Curated resource catalog

- Context: least privilege suggests employees should only be able to request
  resources that someone decided are requestable, not every app or group in Okta.
- Decision: the `resources` table is the catalog, filled by the seed step (and an
  Okta sync helper in module 3) that verifies each id exists in Okta. Only
  `OKTA_GROUP` groups are allowed.
- Consequences: admin-only apps and app-sourced groups are never exposed. Adding a
  resource is an explicit operator action.

## D-011 Retry is restricted to approvers

- Context: the brief allows `failed -> provisioning` as a manual retry without
  saying who triggers it.
- Decision: only users flagged `is_approver` may retry. The self-approval rule also
  applies to retries.
- Consequences: a requester cannot re-trigger Okta writes on their own, which keeps
  every write tied to an approver decision in the audit trail.

## D-012 Development runs on Python 3.13

- Context: the brief requires Python 3.11 or newer. The machine has 3.13.14.
- Decision: target `requires-python = ">=3.11"` and avoid 3.12+ only syntax; develop
  and test on 3.13.
- Consequences: no CI matrix in scope. 3.11 compatibility is a goal, not verified.

## D-013 Audit events share the transaction of the state change

- Context: an audit trail with gaps or with events for changes that rolled back is
  not trustworthy.
- Decision: the service writes the status change and its audit event in one
  transaction. The audit table is append-only in code.
- Consequences: no update or delete repository methods for audit events. Database
  level immutability (triggers) is listed as a production improvement.

## D-014 Scenario catalog extended with S13 to S18

- Context: the brief lists S1 to S12 and invites additions.
- Decision: add S13 (inactive resource), S14 (retry from the wrong status), S15
  (Okta 404, no retry), S16 (audit visibility), S17 (invalid token, no leakage) and
  S18 (concurrent decisions).
- Consequences: covers access control on reads, non-retryable Okta errors and the
  concurrency claim in D-005.
