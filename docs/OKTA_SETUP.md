# Okta setup

Stub. The first real draft is written in module 3, after the endpoints in PLAN.md
section 6 are checked against the current Okta API reference.

Planned contents:

- Getting an Okta Integrator (developer) org.
- Creating a dedicated service admin and assigning the narrowest admin role that can
  assign the requestable apps and manage the requestable groups.
- Creating the API token as that admin, storing it only in `.env`, and the token's
  lifetime rules.
- Creating test users, one test app and one `OKTA_GROUP` group, and finding their ids.
- Filling `.env` and running the token check and the opt-in live tests.
- The production alternative: an OAuth 2.0 service app with scoped access tokens.
