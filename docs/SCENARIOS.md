# Scenarios

Each scenario is a behavior the system must show. Modules move the status from
`planned` to `implemented` (code exists) to `tested` (an automated test covers it,
named in the Test column). Live-only verification is noted separately in module 6.

Cast used below: **alice** (requester), **bob** (the designated approver, `is_approver`),
**carol** (another employee, not an approver). Resources: **Expense App** (type
`app`) and **Finance Readers** (type `group`). Status names, error codes and event
types refer to docs/PLAN.md.

## Status

| ID | Title | Module | Status | Test |
|----|-------|--------|--------|------|
| S1 | Employee requests an app, approver approves, user is assigned in Okta | 5 | planned | |
| S2 | Employee requests a group, approver approves, user is added in Okta | 5 | planned | |
| S3 | Approver denies, nothing is called in Okta, requester sees the note | 2 | planned | |
| S4 | Approval succeeds but Okta returns an error, request ends in failed with a reason | 5 | planned | |
| S5 | Failed request is retried and succeeds | 5 | planned | |
| S6 | Two decisions on the same request, the second one is rejected | 2 | planned | |
| S7 | Approver tries to approve their own request, rejected | 2 | planned | |
| S8 | Duplicate open request for the same user and resource, rejected | 2 | planned | |
| S9 | User already has the access in Okta, provisioning treated as success | 5 | planned | |
| S10 | Okta rate limit (429), request is retried within a bounded number of attempts | 5 | planned | |
| S11 | Process restarts while a request is in provisioning, request is recovered | 5 | planned | |
| S12 | Non-approver tries to decide, rejected | 2 | planned | |
| S13 | Request for an inactive resource, rejected | 2 | planned | |
| S14 | Retry on a request that is not failed, rejected | 2 | planned | |
| S15 | Resource no longer exists in Okta (404), request fails without retries | 5 | planned | |
| S16 | Audit trail is visible to the requester and approver only | 2 | planned | |
| S17 | Okta token is invalid (401), request fails and the token never appears in output | 5 | planned | |
| S18 | Two approvals arrive at the same moment, exactly one wins | 6 | planned | |

## Details

### S1 Employee requests an app, approver approves, user is assigned in Okta

- Preconditions: alice exists locally and in Okta, Expense App is active, alice is
  not assigned to it in Okta, no open request for alice and Expense App.
- Steps: alice creates a request with a justification. bob approves it.
- Expected: the request goes `pending` -> `provisioning` -> `provisioned`. The
  gateway is called with `assign_user_to_app(alice.okta_id, app_id)`.
  `approver_id` is bob, `decided_at` and `provisioned_at` are set. Audit events in
  order: `request.created`, `request.approved`, `provisioning.succeeded`.

### S2 Employee requests a group, approver approves, user is added in Okta

- Preconditions: as S1, with Finance Readers (an `OKTA_GROUP`) instead of the app.
- Steps: alice requests Finance Readers. bob approves.
- Expected: same lifecycle as S1. The gateway is called with
  `add_user_to_group(alice.okta_id, group_id)`.

### S3 Approver denies, nothing is called in Okta, requester sees the note

- Preconditions: alice has a pending request.
- Steps: bob denies it with the note "Use the shared report instead".
- Expected: status `denied`, `decision_note` stored, `approver_id` is bob. The
  gateway records zero calls. alice sees the note on `GET /requests/{id}`. Audit:
  `request.created`, `request.denied` with the note in `detail`. Denying without a
  note returns 422.

### S4 Approval succeeds but Okta returns an error, request ends in failed

- Preconditions: the gateway is set to return 403 (`E0000006`) for the write.
- Steps: alice requests Expense App, bob approves.
- Expected: status `failed`, `failure_reason` names the Okta error code and summary,
  `provisioned_at` stays null. Audit ends with `provisioning.failed` including the
  error code. The approval itself (`request.approved`) remains in the trail.

### S5 Failed request is retried and succeeds

- Preconditions: a request in `failed` from S4. The gateway now succeeds.
- Steps: bob calls `POST /requests/{id}/retry`.
- Expected: `failed` -> `provisioning` -> `provisioned`. `failure_reason` is cleared,
  `provisioning_attempts` keeps counting across runs. Audit adds `request.retried`
  and `provisioning.succeeded`.

### S6 Two decisions on the same request, the second one is rejected

- Preconditions: alice has a pending request.
- Steps: bob approves. bob then denies (or approves again).
- Expected: the second call returns 409 `invalid_transition`. The request state and
  audit trail are unchanged by the second call.

### S7 Approver tries to approve their own request, rejected

- Preconditions: bob (approver) has a pending request of their own.
- Steps: bob approves it.
- Expected: 403 `self_approval_forbidden`. The request stays `pending`. No audit event
  for the attempt changes state. This request cannot be decided by anyone in a
  single-approver setup (documented limitation, see PLAN section 4).

### S8 Duplicate open request for the same user and resource, rejected

- Preconditions: alice has a `pending` (or `provisioning`) request for Expense App.
- Steps: alice requests Expense App again.
- Expected: 409 `duplicate_open_request`. Once the first request is `denied`,
  `provisioned` or `failed`, a new request is accepted.

### S9 User already has the access in Okta, provisioning treated as success

- Preconditions: the gateway reports alice as already assigned to Expense App
  (either `has_access` returns true, or the write returns "already assigned").
- Steps: alice requests, bob approves.
- Expected: status `provisioned`. The `provisioning.succeeded` event has
  `already_had_access: true` in `detail`.

### S10 Okta rate limit (429), request is retried within a bounded number of attempts

- Preconditions: the gateway returns 429 with `Retry-After` for the first N attempts.
- Steps: bob approves.
- Expected: when N < `OKTA_MAX_ATTEMPTS`, the request ends `provisioned` with one
  `provisioning.attempt_failed` event per 429. When N >= `OKTA_MAX_ATTEMPTS`, it ends
  `failed` with a rate-limit reason after exactly `OKTA_MAX_ATTEMPTS` attempts. Waits
  are capped by `OKTA_MAX_BACKOFF_SECONDS` (tests use a zero-wait clock).

### S11 Process restarts while a request is in provisioning, request is recovered

- Preconditions: a request is in `provisioning` in the database with no running task
  (simulates a crash after approval commit).
- Steps: start the application (run the lifespan startup).
- Expected: a `provisioning.recovered` event is written, provisioning runs again,
  and the request ends `provisioned` or `failed`. The same applies to the periodic
  stale sweep for requests older than `PROVISIONING_STALE_SECONDS`.

### S12 Non-approver tries to decide, rejected

- Preconditions: alice has a pending request.
- Steps: carol approves it.
- Expected: 403 `not_an_approver`. Request unchanged. The same applies to retry.

### S13 Request for an inactive resource, rejected

- Preconditions: a resource with `active = false`.
- Steps: alice requests it.
- Expected: 422 `resource_inactive`. No request row is created.

### S14 Retry on a request that is not failed, rejected

- Preconditions: requests in `pending`, `denied` and `provisioned`.
- Steps: bob calls retry on each.
- Expected: 409 `invalid_transition` for each. No state change.

### S15 Resource no longer exists in Okta (404), request fails without retries

- Preconditions: the gateway returns 404 (`E0000007`) for the app.
- Steps: bob approves.
- Expected: status `failed` after one attempt, reason names the missing resource.
  No `attempt_failed` events, since 404 is not retryable.

### S16 Audit trail is visible to the requester and approver only

- Preconditions: alice has a request with several events.
- Steps: alice, bob and carol each call `GET /requests/{id}/audit` and
  `GET /requests/{id}`.
- Expected: alice and bob get the events in chronological order. carol gets 404
  (the request's existence is not disclosed).

### S17 Okta token is invalid (401), request fails and the token never appears

- Preconditions: the gateway returns 401 (`E0000011`).
- Steps: bob approves.
- Expected: status `failed`, reason says the Okta credentials were rejected. The
  token value does not appear in the failure reason, audit detail, API response or
  captured logs (asserted in the test).

### S18 Two approvals arrive at the same moment, exactly one wins

- Preconditions: alice has a pending request.
- Steps: two concurrent decide calls (approve and deny) on the same request.
- Expected: one returns success, the other 409. Exactly one transition event exists.
  Provisioning runs at most once.
