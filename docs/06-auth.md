# Auth

Passwordless email authentication using magic links. No passwords stored, no OAuth.

## Overview

Authentication is two-stage:

1. **Account session** — proves who you are (email verified via magic link). Long-lived (30 days). Stored in `account_session` cookie.
2. **Profile session** — tracks which profile is active within the account. Short-lived (8 hours). Stored in `profile_session` cookie.

Both cookies are HTTP-only, SameSite=Lax. The `Secure` flag is set dynamically based on whether the incoming request arrived over HTTPS.

## Login flow

```
1. User enters email on /
   → POST /api/auth/request {email}

2. Backend:
   - Find or create Account by email
   - Generate 32-byte random token
   - Store SHA-256(token) in magic_tokens table (TTL: 15 min, single-use)
   - Send email via Resend: link is GET /api/auth/verify?token=<raw_token>
   - Return 200 {"ok": true} — always, regardless of whether email exists

3. User clicks link in email
   → GET /api/auth/verify?token=<raw_token>

4. Backend:
   - Hash the token, look up magic_tokens (must be unused and not expired)
   - Mark token as used
   - Set account_session cookie (signed, contains account_id)
   - Redirect to /select-profile (or /profiles/new if account has no profiles)

5. User selects a profile
   → POST /api/profiles/switch/{profile_id}

6. Backend:
   - Verify profile belongs to current account
   - Set profile_session cookie (contains profile_id)
   - Return ProfileOut

7. User is now fully authenticated. Subsequent requests carry both cookies.
```

## Logout

- **Profile logout** — `POST /api/profiles/logout` — deletes `profile_session` cookie only. User returns to profile picker.
- **Full logout** — `POST /api/auth/logout` — deletes both cookies. User must re-authenticate with email.

## Route protection

**Backend** — `app/api/deps.py`:

```python
current_account(request, db) -> Account
    # Reads and validates account_session cookie
    # Raises 401 if missing or invalid

current_profile(account, db) -> Profile
    # Reads profile_session cookie
    # Verifies profile.account_id == account.id
    # Raises 401 if missing, invalid, or mismatched
```

**Frontend** — `src/components/RequireAccount.tsx`:

```
<RequireAccount>  → checks for account_session presence
                     redirects to / if absent
  <Layout>        → checks for profile_session presence
                     redirects to /select-profile if absent
```

## Database schema

```sql
-- Accounts table (migration 0014)
accounts (
  id          UUID PRIMARY KEY,
  email       VARCHAR(255) UNIQUE NOT NULL,
  created_at  TIMESTAMPTZ DEFAULT now()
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

-- Profiles linked to accounts
profiles.account_id UUID REFERENCES accounts(id) ON DELETE CASCADE
```

## Key files

| File | Role |
|------|------|
| `backend/app/api/auth.py` | `/api/auth` route handlers |
| `backend/app/services/session.py` | Cookie read/write (itsdangerous TimestampSigner) |
| `backend/app/services/mailer.py` | Sends magic-link emails via Resend |
| `backend/app/api/deps.py` | `current_account`, `current_profile` dependencies |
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
