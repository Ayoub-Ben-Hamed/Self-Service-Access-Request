# Module 0: Foundation

## What was built

No application code. This module checked the development environment, created the
git repository and wrote the documentation that later modules depend on:

- `CLAUDE.md`: session instructions, working and style rules, module closing protocol.
- `.gitignore` and `.env.example`.
- `docs/PLAN.md`: stack, domain model, lifecycle, business rules, API outline,
  Okta gateway contract, module plan.
- `docs/SCENARIOS.md`: scenarios S1 to S18, all `planned`.
- `docs/DECISIONS.md`: D-001 to D-014.
- `docs/PROGRESS.md`: environment check results and open questions.
- Stubs: `docs/ARCHITECTURE.md`, `docs/OKTA_SETUP.md`, `docs/README.md`.

## Why

Modules 1 to 7 run in separate sessions. Fixing the contracts (table names, status
names, error codes, gateway interface, endpoint paths) up front lets each module
build on the previous one without renegotiating them.

## How to verify

```powershell
git tag --list m0
git show --stat m0
```

The tag exists and the commit contains only the files listed above. Every scenario
in SCENARIOS.md maps to a module in PLAN.md section 8.

## What the next module can rely on

- The schema in PLAN.md section 2, including the partial unique index (D-005) and
  the two provisioning columns (D-003).
- The environment variable names in `.env.example`.
- Python 3.13 and Node 24 are installed locally.
- The Okta org and token are not yet available (see PROGRESS.md open questions);
  module 1 does not need them.
