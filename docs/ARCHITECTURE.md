# Architecture

This document describes the system as built. It grows module by module. The
intended design is in [PLAN.md](PLAN.md); this file records what exists.

## Status after module 0

No application code exists yet. The target structure is:

```mermaid
flowchart LR
    UI[React UI] --> API[FastAPI /api/v1]
    API --> SVC[Domain services]
    SVC --> DB[(SQLite)]
    SVC --> PROV[Provisioning runner]
    PROV --> GW{{OktaGateway}}
    GW --> OKTA[(Okta)]
```

## Components

To be filled in as modules land:

- Data layer (module 1)
- API and domain services (module 2)
- Okta gateway (module 3)
- Frontend (module 4)
- Provisioning runner and recovery (module 5)
