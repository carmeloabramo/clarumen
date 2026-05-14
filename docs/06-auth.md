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
   - Generate 32-byte random token
   - Store SHA-256(token) in magic_tokens table (TTL: 15 min, single-use)
   - Send email via Resend: link is GET /api/auth/verify?token=<raw_token>
   - Return 200 {"ok": true} — always, regardless of whether email exists

3. User clicks link in email
   → GET /api/auth/verify?token=<raw_token>

4. Backend:
   - Hash the token, look up magic_tokens (must be unused and not expired)
   - Mark token as used
   - Set ja_session cookie (signed, contains account_id; 30-day max-age)
   - Emit signup_completed or login_completed analytics event
     (disambiguated by account age: <15 min = signup, else login)
   - Return {ok: true, account_id, is_new_account}

5. Frontend routes on `is_new_account` from the verify response:
   - `is_new_account=true` → `/onboarding` (Optimizer/Searcher classification)
   - `is_new_account=false` → `/home` directly
   Subsequent requests carry ja_session and the FastAPI deps resolve the
   account. We deliberately route on the freshness boolean rather than
   `accounts.intent_path` because existing accounts may carry an empty
   `intent_path` from before the onboarding flow existed — checking that
   field would force returning users through onboarding on every login.
```

## Logout

- `POST /api/auth/logout` — deletes the `ja_session` cookie. User must re-authenticate via email.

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
  avatar                VARCHAR(8)    NOT NULL DEFAULT '',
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
| `APP_SECRET` | Signs session cookies (itsdangerous). Rotating this invalidates all sessions. |
| `RESEND_API_KEY` | Resend API key for sending magic-link emails |
| `BASE_URL` | Public base URL used in magic-link email hrefs |
