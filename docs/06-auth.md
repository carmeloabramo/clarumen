# Auth

Passwordless email authentication using magic links. No passwords stored, no OAuth.

## Overview

Authentication is single-stage (one account = one user, per the Phase 1.8 collapse):

- **Account session** — proves who you are (email verified via magic link). Long-lived (30 days). Stored in `ja_session` cookie (HTTP-only, SameSite=Lax, `Secure` set dynamically when the request arrived over HTTPS).

Until 2026-05-14 the model had a second `ja_profile` cookie for switching between profiles inside one account. That layer is gone — the cookie isn't set, the picker UI is deleted, and the route guards collapsed accordingly. See `docs/13-decisions.md` (2026-05-14, Phase 1.8 ADR).

## Login flow

```
1. User enters email on /
   → POST /api/auth/request {email, interface_language?, cv_language?}

2. Backend:
   - Find or create Account by email (new accounts get the language prefs from the request)
   - On first creation, seed_account_defaults() inserts the strategy library
     (3 master CV slots + achievement/positioning/career-base/linkedin docs)
   - **Invalidate any unused magic_tokens for this account** (Bucket A A17 —
     UPDATE magic_tokens SET used_at=now() WHERE account_id=:aid AND used_at IS NULL).
     Without this, every resend stacked valid tokens for 15 min and widened the
     bypass window for a logged or intercepted token.
   - Generate 32-byte random token
   - Store SHA-256(token) in magic_tokens table (TTL: 15 min, single-use)
   - Emit `magic_link_requested` row in auth_events (Bucket A A5)
   - Send email via Resend: link points at the FRONTEND SPA route
     `{BASE_URL}/verify?token=<raw_token>` — NOT the backend endpoint
   - Return 200 {"ok": true} — always, regardless of whether email exists

3. User clicks link in email
   → browser loads FRONTEND `/verify?token=<raw_token>` (a static SPA route).
   The token is in the URL but only the SPA — not the backend — sees it at
   this stage. Corporate email scanners (Outlook Safe Links, Mimecast,
   Proofpoint) that do GET-only link previews never reach the backend.

4. Frontend JS runs and POSTs the token to the backend:
   → POST /api/auth/verify {"token": "<raw_token>"}

5. Backend (Bucket A A2 — verify is POST-only; a GET returns 405):
   - Hash the token, look up magic_tokens (must be unused and not expired)
   - Mark token as used
   - Set ja_session cookie (signed, contains account_id; 30-day max-age)
   - Emit signup_completed or login_completed analytics event
     (disambiguated by account age: <15 min = signup, else login)
   - Emit `verify_success` row in auth_events (or `verify_failure` if the
     token was invalid/expired/already-used)
   - Return {ok: true, account_id, is_new_account}

6. Frontend routes on `is_new_account` from the verify response:
   - `is_new_account=true` → `/onboarding` (Optimizer/Searcher classification)
   - `is_new_account=false` → `/home` directly
   Subsequent requests carry ja_session and the FastAPI deps resolve the
   account. We deliberately route on the freshness boolean rather than
   `accounts.intent_path` because existing accounts may carry an empty
   `intent_path` from before the onboarding flow existed — checking that
   field would force returning users through onboarding on every login.
```

## Logout

- `POST /api/auth/logout` — deletes the `ja_session` cookie + emits a `logout` row in `auth_events`. User must re-authenticate via email.

## Auth-event audit log (Bucket A A5)

Append-only `auth_events` table records authentication-related actions:

- `magic_link_requested` — every `/auth/request` call.
- `verify_success` / `verify_failure` — every `/auth/verify` outcome.
- `logout` — every `/auth/logout`.
- Future: `key_decrypt` (once `crypto.encrypt/decrypt` has callers), `admin_action`.

Each row carries `account_id` (nullable; SET NULL on account delete so the trail survives Art. 17 erasure in anonymised form), `event_type`, `ip` (INET), `ua`, `request_id` (correlates with structlog output — see `docs/07-deployment.md`), `meta` (JSONB free-form), `created_at`. Indexed on `(account_id, created_at)` and `(event_type, created_at)`.

Primary use: GDPR Art. 33 forensics. Secondary: anomaly alerts on per-account spend or repeated `verify_failure` from one IP.

Retention: 90 days post-launch. A scheduled cleanup task will null the `account_id` after the window so personal identifiers age out while the event-rate timeline remains for ops analysis. Not yet scheduled.

## Cascade verification (Bucket A A4)

`backend/tests/test_account_cascade.py` is a static-analysis pytest that walks every ORM model file and asserts:

1. Every `ForeignKey("accounts.id", ...)` call declares an explicit `ondelete=`.
2. Allowed values are `CASCADE`, `SET NULL`, `RESTRICT` (no other).
3. The set of files declaring such an FK matches a pinned expected list — a future refactor that silently removes one of them is caught.

These pass today (16 files, all CASCADE / SET NULL / RESTRICT). The check is static because the pytest harness uses SQLite (`conftest.py` sets `DB_URL=sqlite:///:memory:`) which does not enforce ON DELETE clauses; a Postgres runtime variant is queued for the pre-UAT restore drill (see `docs/07-deployment.md`).

## Route protection

**Backend** — `app/api/deps.py`:

```python
current_account_id(session) -> UUID
    # Reads and validates ja_session cookie
    # Raises 401 if missing or invalid

require_admin(aid, db) -> UUID
    # Checks accounts.is_admin == True. 403 otherwise.

require_admin_account(aid, db) -> Account
    # Same check, but returns the loaded Account row (avoids a second db.get).

require_active_subscription(aid, db) -> UUID
    # Checks accounts.subscription_status == "active". 402 otherwise.
```

**Frontend** — `src/components/RequireAccount.tsx`:

```
<RequireAccount>  → fetches /api/auth/me to confirm session
                     redirects to /login if missing or invalid
  <Layout>        → renders the authenticated app shell
```

## Database schema

```sql
-- Accounts table (migration 0014, expanded by 0033 to absorb the former Profile fields)
accounts (
  id                    UUID PRIMARY KEY,
  email                 VARCHAR(255) UNIQUE NOT NULL,
  name                  VARCHAR(120)  NOT NULL DEFAULT '',
  is_admin              BOOLEAN       NOT NULL DEFAULT false,
  subscription_status   VARCHAR(20)   NOT NULL DEFAULT 'active',
  intent_answer         TEXT          NOT NULL DEFAULT '',
  intent_path           VARCHAR(16)   NOT NULL DEFAULT '',
  interface_language    VARCHAR(5)    NOT NULL DEFAULT 'en',
  cv_language           VARCHAR(5)    NOT NULL DEFAULT 'en',
  created_at            TIMESTAMPTZ DEFAULT now()
)

-- Magic tokens (single-use, 15 min TTL)
magic_tokens (
  id          UUID PRIMARY KEY,
  account_id  UUID REFERENCES accounts(id) ON DELETE CASCADE,
  token_hash  VARCHAR(64) NOT NULL,   -- SHA-256 of raw token
  expires_at  TIMESTAMPTZ NOT NULL,
  used_at     TIMESTAMPTZ,
  created_at  TIMESTAMPTZ DEFAULT now()
)
-- Index on token_hash
```

The legacy `profiles` table was dropped in migration 0033. Every former `profile_id` FK across 14 tables now points at `accounts(id)` directly with `ON DELETE CASCADE`.

## Key files

| File | Role |
|------|------|
| `backend/app/api/auth.py` | `/api/auth` route handlers + first-signup seeding hook |
| `backend/app/api/accounts.py` | `/api/accounts/me/*` (profile, home-summary, intent, export, delete) |
| `backend/app/services/session.py` | Cookie read/write (itsdangerous URLSafeSerializer) |
| `backend/app/services/seed.py` | `seed_account_defaults()` — strategy library bootstrap |
| `backend/app/services/mailer.py` | Sends magic-link emails via Resend |
| `backend/app/api/deps.py` | `current_account_id`, `require_admin`, `require_active_subscription` |
| `backend/app/models/account.py` | `Account`, `MagicToken` ORM models |
| `frontend/src/pages/Login.tsx` | Email entry form |
| `frontend/src/pages/VerifyMagicLink.tsx` | Token verification landing page |
| `frontend/src/components/RequireAccount.tsx` | Frontend route guard |

## Environment variables

| Variable | Purpose |
|----------|---------|
| `APP_SECRET` | **Legacy** (pre-Bucket-A). Still read as fallback by both session cookie signing AND `crypto.encrypt/decrypt` key derivation. Set both `SESSION_SECRET` and `DATA_ENCRYPTION_KEY` to retire it. |
| `SESSION_SECRET` | Bucket A A3 — signs `ja_session` cookies. Falls back to `APP_SECRET` when unset. Rotating this invalidates all existing cookies (forced logout). |
| `DATA_ENCRYPTION_KEY` | Bucket A A3 — derives the AES-GCM key for `crypto.encrypt/decrypt` (data at rest). Falls back to `APP_SECRET` when unset, with a WARNING log every call. No data is encrypted today (the crypto module is infrastructure ahead of its first caller) so the fallback is harmless for now. |
| `RESEND_API_KEY` | Resend API key for sending magic-link emails |
| `BASE_URL` | Public base URL used in magic-link email hrefs |

### Bucket A A3 cutover runbook

The secret split is structural defence-in-depth, not a forced rotation. To roll it out without forcing a logout:

1. Add `SESSION_SECRET=<current APP_SECRET value>` to `.env`. Existing cookies keep verifying because the signing key is unchanged.
2. Add `DATA_ENCRYPTION_KEY=$(openssl rand -hex 32)` to `.env`. (Distinct from `SESSION_SECRET`. There is no data to re-encrypt today; the new key is just declared for the next caller.)
3. Restart the API container. Logs confirm `SESSION_SECRET` is in use; the `crypto:` WARNING about `APP_SECRET` fallback disappears.
4. After ≥1 day of successful operation, remove `APP_SECRET` from `.env`. Restart. If anything regresses, restore `APP_SECRET` (still required for the legacy fallback paths to engage).

A future migration will populate `accounts.anthropic_api_key_enc` (or equivalent) using `DATA_ENCRYPTION_KEY` directly. At that point, the WARNING fallback becomes a hard error and `APP_SECRET` can be deleted from the codebase entirely.
