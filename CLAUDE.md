# CLAUDE.md

## What this is

A self-service access request workflow on top of Okta. An employee requests an
Okta app or group with a justification, a designated approver approves or denies
it, and on approval the backend provisions the access through the Okta API. Every
step is written to an audit trail. It is a portfolio project for an IAM Engineer
role: correctness of IAM concepts and honest scoping matter more than features.

## Repo map

```
backend/    FastAPI app, SQLAlchemy models, Alembic migrations, pytest suite (module 1+)
frontend/   React 18 + Vite UI (module 4)
scripts/    Seed and helper scripts (module 1+)
docs/       All project documentation; start with docs/README.md
docs/modules/  One write-up per finished module
```

## Commands

Fill these in as they come to exist. Keep them current.

| Task | Command | Since |
|------|---------|-------|
| Backend setup | not yet | module 1 |
| Run backend | not yet | module 2 |
| Run tests | not yet | module 1 |
| Lint and format | not yet | module 1 |
| Migrations | not yet | module 1 |
| Run frontend | not yet | module 4 |
| Live Okta tests (opt-in) | not yet | module 3 |

## Working rules

- At the start of every session read CLAUDE.md, docs/PLAN.md and docs/PROGRESS.md.
- One module per session. Do not start the next module.
- Never commit secrets. Never log the Okta token or print it in any output,
  including test output, error messages and reports. Report presence, not values.
- Automated tests never call the real Okta org. Live tests are opt-in (`-m live`,
  module 3) and skip when the OKTA_TEST_* variables are missing.
- Do not change a contract defined in docs/PLAN.md (status names, table names,
  gateway interface, endpoint paths, headers) without updating PLAN.md and
  docs/DECISIONS.md in the same change.
- Any deviation from PLAN.md or a module prompt is allowed when justified; record
  it in docs/DECISIONS.md.
- Blocked on something only the user can provide (credentials, Okta console
  steps): add it to "Open questions for the user" in docs/PROGRESS.md and continue
  with unblocked work. Never ask for secrets in chat.
- Prefer verifying over assuming: run the tests, run the app, call the real thing
  when it is safe.
- Configuration comes only from environment variables (pydantic-settings).

## Style rules

- Code: type hints everywhere, ruff for lint and format, small focused modules,
  no Okta SDK (httpx only), no business logic in route handlers.
- Docs and prompts: plain, direct English. No emojis. No em dashes. No filler
  openings, no marketing tone, no repeated sentence patterns, no padding phrases.
  State what the thing does, why, and how to verify it.
- Diagrams in docs use Mermaid.
- Commits: small, imperative subject line, one tag per finished module (mN).

## Module closing protocol

1. The full test suite passes.
2. Write docs/modules/NN-name.md: what was built, why, how to run and verify it,
   and what the next module can rely on.
3. Update docs/PROGRESS.md, docs/ARCHITECTURE.md, docs/DECISIONS.md and the status
   column in docs/SCENARIOS.md.
4. Update the Commands section of this file.
5. Commit with a clear message and tag it mN.
6. Post a short report: what was built, how it was verified, deviations from the
   plan, open questions.

## Where to look

- docs/PLAN.md: architecture, domain model, lifecycle, API, Okta contract, module
  plan. Source of truth for contracts.
- docs/PROGRESS.md: module status, current state, open questions for the user.
- docs/DECISIONS.md: numbered decision log.
- docs/SCENARIOS.md: scenario catalog with status.
- docs/ARCHITECTURE.md and docs/OKTA_SETUP.md: grow module by module.
