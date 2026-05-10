# Auth Implementation Plan

## Context

Current state: profile picker with no authentication. Any visitor to the URL can see
all profiles and pick any one. Acceptable for LAN-only beta; not acceptable once the
app is shared with friends over the internet.

Goal: replace the profile picker with email-based magic-link authentication. Each
account (email) owns one or more profiles. No passwords to manage.

Chosen approach: **magic link (email)**
- Simpler than OAuth for an early beta
- No passwords to store or hash
- Resend (resend.com) as the email provider — simple API, generous free tier (3k emails/month)
- Reuses existing itsdangerous cookie infrastructure
- Session cookie encodes `account_id`; profile selection is a second step inside the session

OAuth (Google) can be added later on top of the same account model with minimal changes.

---

## Database changes (migration 0014)

### New table: `accounts`
```
id          UUID PK
email       VARCHAR(255) UNIQUE NOT NULL
created_at  TIMESTAMPTZ DEFAULT now()
```

### New table: `magic_tokens`
```
id          UUID PK
account_id  UUID FK accounts(id) ON DELETE CASCADE
token_hash  VARCHAR(64) NOT NULL  -- SHA-256 of the raw token, never store raw
expires_at  TIMESTAMPTZ NOT NULL
used_at     TIMESTAMPTZ NULL
created_at  TIMESTAMPTZ DEFAULT now()
```
Index on `token_hash`. Tokens expire after 15 minutes, single-use.

### Modified table: `profiles`
```
account_id  UUID FK accounts(id) ON DELETE CASCADE  -- nullable initially
```
Index on `account_id`. Migration backfills: create one account per existing profile
using `name@placeholder.local` email (or prompt admin to assign real emails post-migration).

---

## Backend changes

### New model files
- `backend/app/models/account.py` — `Account`, `MagicToken`

### New service: `backend/app/services/mailer.py`
- Sends magic-link emails via Resend HTTP API (no SDK needed, plain `httpx`)
- `send_magic_link(email: str, token: str, base_url: str) -> None`
- Template: plain-text + HTML, link valid 15 min, one-time use
- Env var: `RESEND_API_KEY`

### New router: `backend/app/api/auth.py`
Mounted at `/api/auth`.

```
POST /auth/request          body: {email}
  - Find or create Account by email
  - Generate 32-byte random token; store SHA-256 hash in magic_tokens (15 min TTL)
  - Send magic link via Resend: GET /auth/verify?token=<raw_token>
  - Always return 200 {"ok": true} — never reveal whether email exists

GET  /auth/verify?token=xxx
  - Hash the token; look up magic_tokens where token_hash matches, not used, not expired
  - Mark as used; set account session cookie (httponly, secure, samesite=lax)
  - Redirect to /select-profile (if account has profiles) or /profiles/new

POST /auth/logout
  - Delete session cookie
```

### Modified: `backend/app/services/session.py`
- Cookie now encodes `account_id` (UUID), not `profile_id`
- Add separate short-lived `profile_session` cookie (or query param) for active profile

### Modified: `backend/app/api/deps.py`
```python
def current_account_id(...) -> UUID:
    # decodes account session cookie

def current_profile_id(
    profile_id: UUID,   # from URL path or X-Profile-ID header
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> UUID:
    # verifies profile belongs to account — replaces require_self everywhere
```

### Modified: all routers
- Replace `Depends(current_profile_id)` cookie-only pattern with the new two-step dep
- `GET /profiles` returns only profiles owned by `current_account_id`
- `POST /profiles` creates profile owned by `current_account_id`

### New route: `backend/app/api/profiles.py`
```
POST /profiles/switch/{profile_id}
  - Verifies profile belongs to account
  - Sets active profile cookie (short-lived, 8h)
  - Returns ProfileOut
```

---

## Frontend changes

### New pages
- `frontend/src/pages/Login.tsx`
  - Email input → POST /auth/request → "Check your email" confirmation
  - No password field, no OAuth button for now
- `frontend/src/pages/VerifyMagicLink.tsx`
  - Reads `?token=` from URL, calls GET /auth/verify (backend redirects), handles errors
  - Or: the backend redirect lands on `/select-profile` directly after cookie is set

### Modified pages
- `ProfilePicker.tsx` — now shows only profiles for the current account; "Create new profile" button
- `CreateProfile.tsx` — no change to form; profile is automatically owned by current account
- `Layout.tsx` — logout button in nav/settings; show account email somewhere

### Route changes in `App.tsx`
```
/ → Login (unauthenticated landing)
/verify → VerifyMagicLink
/select-profile → ProfilePicker (requires account session)
/profiles/new → CreateProfile (requires account session)
/board, /coach, etc. → unchanged (require profile session)
```

### Auth guard
New `RequireAccount` wrapper component — redirects to `/` (Login) if no account cookie.
New `RequireProfile` wrapper — redirects to `/select-profile` if no active profile cookie.

---

## New env vars

```yaml
RESEND_API_KEY: re_...
APP_URL: https://app.yourdomain.com   # used in magic-link emails
```

---

## Migration strategy for existing profiles

Since there are currently a small number of profiles with no accounts:
1. Migration creates a synthetic account per profile (`<profile_name>@local.placeholder`)
2. On first login, account is matched by email — so Carmelo logs in with their real email,
   which creates a new account, then admin reassigns the existing profile via
   `UPDATE profiles SET account_id = <new_account_id> WHERE name = 'Carmelo'`
3. Placeholder accounts can be deleted once all real accounts are linked

---

## Cloudflare Access (deferred — optional)

**Note:** With proper magic-link auth in place, Cloudflare Access is no longer strictly
required for beta security — the app gates itself. It remains useful as a second layer
(prevents unauthenticated requests from even reaching the server, reduces attack surface
and LLM abuse before auth middleware runs).

**When to add it:** Before opening a public waitlist or when the user base grows beyond
trusted friends. Setup: Zero Trust → Access → Applications → Self-hosted → add subdomain
→ allow policy by email list. Free for up to 50 users.

**HTTPS is still required** regardless of Cloudflare Access. Set up nginx + Cloudflare
Origin Certificate before sharing any public URL (see Phase 0 item 0.5 in the roadmap).

---

## Effort estimate

| Item | Effort |
|------|--------|
| Migration + models | S |
| Mailer service (Resend) | S |
| Auth router (request + verify + logout) | S |
| Session/deps refactor | M |
| Router updates (all profiles of account) | M |
| Frontend (Login, VerifyMagicLink, guards) | M |
| ProfilePicker + Layout changes | S |
| Migration backfill + manual reassignment | S |

**Total: ~3–4 days solo + AI.**

---

## Order of implementation

1. Migration + models
2. Mailer + auth router (backend testable independently)
3. Session/deps refactor + router updates
4. Frontend Login + VerifyMagicLink pages
5. Auth guards + ProfilePicker update
6. Manual profile-to-account reassignment for existing data
7. Flip `COOKIE_SECURE=true`, deploy with HTTPS

**Do not deploy this to production until HTTPS is confirmed working.**
