# ADR-0001: Magic-link email authentication

## Context

The original version of the app had no authentication — the profile picker was convenience only. Anyone reaching the URL could access any profile. This was acceptable for LAN-only personal use but not for internet-accessible deployment.

Options considered:
- Password-based login
- OAuth (Google)
- Magic-link email
- Cloudflare Access (external auth layer)

## Decision

Magic-link email via Resend.

Users enter their email, receive a time-limited single-use link, click it, and are logged in. No passwords stored or managed. No OAuth setup required.

Resend was chosen as the email provider: simple REST API, generous free tier (3,000 emails/month), clean developer experience.

## Consequences

- No passwords to store, hash, or breach. Simpler security model.
- Requires a valid email provider and `RESEND_API_KEY` in the environment.
- Login requires email access — users who lose access to their email lose access to the app (acceptable at personal/small-team scale).
- Tokens are single-use and expire after 15 minutes — reduces risk of link interception.
- OAuth (Google, GitHub) can be added later on top of the same `accounts` table with minimal schema changes.
- Cloudflare Access remains an optional second layer — useful to block unauthenticated requests before they reach the app.
