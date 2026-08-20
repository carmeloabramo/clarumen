# ADR-0002: Two-cookie session model

> ⛔ **SUPERSEDED 2026-05-14 (migration `0033`, Phase 1.8).** Profiles were collapsed into accounts; the `ja_profile` cookie is gone and the surviving `ja_session` cookie carries an opaque session id resolved against the `auth_sessions` table, not an account id. Retained as a record of the original reasoning. Current model: `docs/06-auth.md`.


## Context

The app has two distinct auth states: which account is logged in, and which profile is currently active within that account. These have different lifetimes and different invalidation semantics.

Options:
- Single cookie encoding both account and profile
- Two separate cookies
- JWT tokens

## Decision

Two HTTP-only signed cookies:

1. `account_session` — encodes `account_id`. Long-lived (30 days). Set on magic-link verification. Cleared only on full logout.
2. `profile_session` — encodes `profile_id`. Short-lived (8 hours). Set when user selects a profile. Cleared on profile logout (not account logout).

Both signed with `itsdangerous.TimestampSigner` using `APP_SECRET`.

## Consequences

- Profile switching is clean: clear `profile_session` without affecting `account_session`. User goes back to the profile picker without having to re-authenticate with email.
- Full logout clears both cookies.
- Partial logout (profile only) keeps the account session alive — no re-authentication needed.
- The `Secure` cookie flag is set dynamically: HTTPS requests get `Secure=true`, HTTP requests (local dev) do not. This avoids needing a static `COOKIE_SECURE` env var that's easy to misconfigure.
- Two cookies means two separate validation steps in `deps.py` — the dependency chain is: `current_account` → `current_profile`. Any route can require either level.
