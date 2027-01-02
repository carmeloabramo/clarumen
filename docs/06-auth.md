# Auth

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only: see [32-self-hosting.md](32-self-hosting.md). Passages
> below that describe Render, Cloudflare, Bedrock, SES or a production service
> are kept as a record of how it ran, not as current instructions.

Self-hosted installs sign in with a password, and optionally with Google. Magic links by email
are the original method; they need an email provider, and `.env.example` turns them off. For
setup, see [32-self-hosting.md](32-self-hosting.md). The rest of this page describes the
magic-link flow and the session that all three share.

## Overview

Authentication is single-stage (one account = one user, per the Phase 1.8 collapse):

- **Account session** — proves who you are (email verified via magic link). Long-lived (30 days). Stored in `ja_session` cookie (HTTP-only, SameSite=Lax, `Secure` set dynamically when the request arrived over HTTPS).

Until 2026-05-14 the model had a second `ja_profile` cookie for switching between profiles inside one account. That layer is gone — the cookie isn't set, the picker UI is deleted, and the route guards collapsed accordingly. See `docs/13-decisions.md` (2026-05-14, Phase 1.8 ADR).

## Login flow

```
1. User enters email on /
   → POST /api/auth/request {email, interface_language?, cv_language?, invite_code?}

2. Backend:
   - Rate-limit per IP (10/hr) and per email (3/hr).
   - **Invite gate (migration 0174; reshaped by A4, migration 0208):** if
     `platform_config.invites_required` is TRUE and the address is new — or the account
     has never signed in and was never admitted by a code — and no coach has an open
     invitation for it, a usable `invite_code` is needed. It is only *checked* here
     (`invites.peek`) and remembered on the magic token (`magic_tokens.invite_code_id`);
     it is *redeemed* at verify (`invites.claim_by_id`, atomic), after mailbox proof, so
     links requested for made-up addresses cannot use up an invite. Without a usable code
     nothing is created, a `signup_refused` auth event is written, the address gets an
     email explaining that sign-ups need an invite (`mailer.send_invite_required`), and
     the response is the same `200 {"ok": true}` as every other case. The client-side
     `PasswordGate` (`VITE_SITE_PASSWORD`) was never an access control — it's baked into
     the JS bundle and only gated the SPA UI; this server-side invite gate is the real
     boundary and superseded it, so `PasswordGate` was unwired from `App.tsx` on
     2026-06-18 (kept in the tree for re-enable).
   - **Signup cap (migration 0209):** checked *before* the invite gate. When
     `platform_config.signup_cap` > 0 and that many verified, non-demo accounts exist, an
     address that has never signed in gets the same `200 {"ok": true}`, a `signup_refused`
     event (`reason: signup_cap_reached`) and a "the beta is full" email
     (`mailer.send_signups_closed`); no link is sent. `/auth/verify` re-checks under
     `pg_advisory_xact_lock` before stamping `first_verified_at` and answers
     `403 {"code": "signups_closed"}` if the last seat went meanwhile — before invite
     redemption, so the code is not spent. Codes minted with `grants_full_access` set the
     new account `billing_exempt` at redemption. Admin → Invites sets the cap.
   - Find or create Account by email. New accounts get the language prefs from the
     request; an existing account's prefs are never changed here (A4 — this endpoint is
     unauthenticated).
   - (Strategy-library seeding moved to the verify step, 2026-06-10 — the
     new-email-only seed gave this unauthenticated endpoint a measurable
     latency split, a registration oracle. Improvement report P1-5.)
   - **Invalidate any unused magic_tokens for this account** (Bucket A A17 —
     UPDATE magic_tokens SET used_at=now() WHERE account_id=:aid AND used_at IS NULL).
     Without this, every resend stacked valid tokens for 15 min and widened the
     bypass window for a logged or intercepted token.
   - Generate 32-byte random token
   - Store SHA-256(token) in magic_tokens table (TTL: 15 min, single-use)
   - **Login binding (A4):** set an HttpOnly `clarumen_login_binding` cookie (random,
     15 min) on this browser and store its SHA-256 on the token
     (`magic_tokens.browser_binding_hash`).
   - Emit `magic_link_requested` row in auth_events (Bucket A A5)
   - Send email via Resend: link points at the FRONTEND SPA route
     `{BASE_URL}/verify?token=<raw_token>` — NOT the backend endpoint
   - Return 200 {"ok": true} — always, for every address and invite state
     (anti-enumeration). The 403 `invite_required` / `invite_invalid` answers were
     removed in A4 (2026-11-14); the reason now goes to the mailbox. Only the rate
     limits (429) differ, and they are keyed on IP and email alike.

3. User clicks link in email
   → browser loads FRONTEND `/verify?token=<raw_token>` (a static SPA route).
   The token is in the URL but only the SPA — not the backend — sees it at
   this stage. Corporate email scanners (Outlook Safe Links, Mimecast,
   Proofpoint) that do GET-only link previews never reach the backend.

4. Frontend JS runs and POSTs the token to the backend:
   → POST /api/auth/verify {"token": "<raw_token>"}

5. Backend (Bucket A A2 — verify is POST-only; a GET returns 405):
   - Hash the token, look up magic_tokens (must be unused and not expired)
   - **Login binding (A4):** if the request's `clarumen_login_binding` cookie does not
     match the token's `browser_binding_hash` (another device, or a link someone else
     requested) and the body has no `confirm: true`, answer 409
     `{code: "confirm_sign_in", email_hint: "a***@x.com"}` without spending the token.
     The SPA shows "Continue as a***@x.com?"; "Continue" re-posts with `confirm: true`.
     Stops a link to the attacker's account from silently signing the victim in to it
     (login CSRF).
   - Mark token as used
   - Redeem the pending invite, if the token carries one and the account was not
     admitted yet; a code used up in between fails the sign-in with 400
     `{code: "invite_invalid"}`.
   - Revoke the session the browser's existing cookie points to, if any
     (`session_replaced` auth event), so a replaced session doesn't stay valid with
     nobody holding it. Clear the binding cookie.
   - **Insert an `auth_sessions` row** (Bucket B B4) capturing `account_id`,
     `ua`, and `ip`. The row's `id` is the new cookie payload.
   - Set ja_session cookie (signed, contains `session_id`; 30-day max-age;
     v2 salt `account-session-v2`)
   - Emit signup_completed or login_completed analytics event
     (disambiguated by account age: <15 min = signup, else login)
   - Emit `verify_success` + `session_created` rows in auth_events (or
     `verify_failure` if the token was invalid/expired/already-used)
   - Run seed_account_defaults() — inserts the strategy library (3 master
     CV slots + achievement/positioning/career-base/linkedin docs) on
     first verify. Runs on EVERY verify (the pre-check makes repeats one
     indexed SELECT); deliberately not gated on is_new_account so an
     account first verified after the fresh-signup window still seeds.
     Guarded by tests/api/test_seed_wiring.py.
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

- `POST /api/auth/logout` — sets `auth_sessions.revoked_at = now()` for the current session, clears the `ja_session` cookie, and emits a `logout` row in `auth_events`. Idempotent — a logout on an already-revoked / unknown session still clears the cookie and returns 200.

## Active sessions (Bucket B B4)

Server-side session records via the `auth_sessions` table replace the prior stateless-cookie model. The cookie payload is now a signed `session_id` (uuid) referencing a row; the row drives revocation, idle timeout, and the "logout everywhere" lever. Pairs with the `auth_events` audit table — session lifecycle (`session_created`, `session_revoked`, `session_revoked_all`) emits events keyed by `account_id`.

**Cutover invariant**: cookie salt bumped from `account-session` (v1) to `account-session-v2` at the same moment the `auth_sessions` table came into use. Every v1 cookie fails validation under the v2 salt, forcing a one-time re-authentication. This is what makes the new session-row check *mandatory* rather than optional — without the salt bump, a forged-but-valid v1 cookie could bypass the row lookup. The legacy `encode_account`/`decode_account` helpers in `services/session.py` remain for the cutover settle window and are scheduled for removal once no v1 cookies remain.

**Schema** (migration `0099_auth_sessions`):

```sql
auth_sessions (
  id            UUID PRIMARY KEY,
  account_id    UUID REFERENCES accounts(id) ON DELETE CASCADE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  revoked_at    TIMESTAMPTZ NULL,
  ua            TEXT NULL,
  ip            INET NULL,
  CHECK (revoked_at IS NULL OR revoked_at >= created_at)
)
-- (account_id, created_at DESC) index for the Settings "active sessions" list.
-- (last_seen_at) index for the future idle-expiry sweep job.
```

**Lookup flow** (`deps.current_account_id`): cookie → `session_id` → `auth_sessions` row → `account_id`. Reject with 401 if the row is missing, revoked, or idle past 14 days. Bump `last_seen_at = now()` on every resolve, debounced to once per 60 seconds per session so read endpoints don't churn the row.

**Active-session management endpoints** (current account only):

| Method | Path | Behaviour |
|---|---|---|
| `GET` | `/api/auth/sessions` | List non-revoked sessions, newest first. Each row carries `ua`, `ip`, `last_seen_at`, and an `is_current` boolean marking the requesting session. |
| `DELETE` | `/api/auth/sessions/{id}` | Set `revoked_at = now()`. 404 if the session belongs to a different account. Emits `session_revoked`. |
| `POST` | `/api/auth/sessions/revoke-all` | Revoke every session for the current account EXCEPT this one. Returns the revoked count. Emits `session_revoked_all`. |

The UI surface is `Settings → Active sessions` (`frontend/src/components/ActiveSessionsPanel.tsx`).

**Retention**: revoked sessions stay in the table for the same 90-day window as `auth_events`, then `services/retention.py::sweep` deletes them (`REVOKED_SESSION_RETENTION_DAYS`). It runs daily from the `clarumen-cron` Render job (`python -m app.cron`), alongside the rate-limit counter reap — see `07-deployment.md`. The claim that this was "not yet wired" was stale from the A7 cloud-migration work.

## Auth-event audit log (Bucket A A5)

Append-only `auth_events` table records authentication-related actions:

- `magic_link_requested` — every `/auth/request` call.
- `verify_success` / `verify_failure` — every `/auth/verify` outcome.
- `logout` — every `/auth/logout`.
- `signup_refused` (`meta.reason` `invite_required` | `invite_invalid`), `verify_confirmation_required`, `session_replaced` — A4 sign-in hardening.
- `is_admin_changed`, `is_practitioner_changed`, `plan_tier_changed`, `billing_exempt_changed`, `mcp_access_changed`; `mcp_token_created` / `mcp_token_revoked` (Settings -> Connected apps, `meta.token_id`) — admin edits, `meta.by_admin`. `admin_deleted_account` is written on the **admin's** account (`meta.target_account_id`), because a row on the deleted account would lose its `account_id` to the SET NULL.
- Future: `key_decrypt` (once `crypto.encrypt/decrypt` has callers), `admin_action`.

Each row carries `account_id` (nullable; SET NULL on account delete so the trail survives Art. 17 erasure in anonymised form), `event_type`, `ip` (INET), `ua`, `request_id` (correlates with structlog output — see `docs/07-deployment.md`), `meta` (JSONB free-form), `created_at`. Indexed on `(account_id, created_at)` and `(event_type, created_at)`.

Primary use: GDPR Art. 33 forensics. Secondary: anomaly alerts on per-account spend or repeated `verify_failure` from one IP.

Retention: two-stage. A scheduled cleanup task will null the `account_id` at 90 days so personal identifiers age out while the event-rate timeline remains for ops analysis, then purge the anonymised row entirely at 12 months (figure originally from `docs/11-cloud-architecture.md` — ⛔ that document is historical; `backend/app/models/auth_event.py` is the authoritative statement, as noted below). Neither stage is scheduled yet — see `backend/app/models/auth_event.py` for the authoritative policy statement.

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

require_recent_admin(session_row, db) -> Account
    # Step-up (improvement report P1-1, 2026-06-10): admin AND the session
    # was CREATED within the last hour (created_at, not last_seen_at — a
    # stolen cookie must not keep itself fresh by being used). 403
    # "reauth_required" otherwise; the admin re-runs the magic-link login.
    # Guards PUT /admin/prompts/{kind}, POST /admin/prompts/{kind}/revert/
    # {version}, DELETE /admin/accounts/{id}, PATCH /admin/accounts/{id}
    # (is_admin promotion), and PUT /admin/settings (platform budget caps).

require_good_standing(aid, db) -> UUID
    # Checks accounts.subscription_status == "active". 402 otherwise.
    # Renamed 2026-08-21 from require_active_subscription (alias kept).
    # It is a SUSPENSION check, not a paywall: subscription_status is
    # standing (abuse/fraud lever), orthogonal to plan_tier (entitlement).
    # Guards ~21 LLM-spending POST routes; no GET is gated, so a suspended
    # account can still read and export (Art. 15/20). See docs/14-pricing.md.

require_practitioner(account) -> Account
    # accounts.is_practitioner == True (a human career coach, set by an
    # admin) AND in good standing. 403 {"code": "practitioner_required"}
    # otherwise. Guards the whole /practice surface.

client_access(scope)(link_id, me, db) -> PractitionerLink
    # Dependency factory — THE gate for coach-side reads of client data
    # (added 2026-11-14). Resolves the link_id path parameter to an ACTIVE
    # link owned by the calling coach on which the client has switched
    # `scope` on ("profile" | "strategy" | "search"); the link's
    # client_account_id is the account to read. Not yours / not accepted /
    # revoked / scope off are all the same 404. This is the first place in
    # the product where one account reads another's data: coach endpoints
    # must take their client from here and never from an account id in the
    # request. Rules: services/practice.py; ADR 2026-11-14.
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
| `backend/app/api/auth.py` | `/api/auth` route handlers + first-signup seeding hook + `/auth/sessions` management |
| `backend/app/api/accounts.py` | `/api/accounts/me/*` (profile, home-summary, intent, export, delete) |
| `backend/app/services/session.py` | Cookie read/write (itsdangerous URLSafeSerializer) — v2 + legacy decoders |
| `backend/app/models/auth_session.py` | `AuthSession` ORM model (Bucket B B4) |
| `frontend/src/components/ActiveSessionsPanel.tsx` | Settings → Active sessions UI |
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
| `SESSION_SECRET` | Bucket A A3 — signs `ja_session` cookies. **Required** (`Settings` field; boot fails without it). Rotating this invalidates all existing cookies (forced logout). |
| `DATA_ENCRYPTION_KEY` | Bucket A A3 — derives the AES-GCM key for `crypto.encrypt/decrypt` (data at rest). **Required** (boot fails without it). No data is encrypted today — the crypto module is infrastructure ahead of its first caller. |

`APP_SECRET` no longer exists (retired 2026-06-10, improvement report
P0-3/P1-2): the on-disk value had leaked into committed compose files, and
its only consumers were the two fallback branches in `services/session.py`
and `services/crypto.py`. Both now read the dedicated secrets via required
`Settings` fields. A leftover `APP_SECRET` in an env file is ignored.
| `RESEND_API_KEY` | Resend API key for sending magic-link emails |
| `BASE_URL` | Public base URL used in magic-link email hrefs. Set it to the address you open Clarumen on: the link points at the **SPA**, not the API. |
| `COOKIE_DOMAIN` | Leave unset when the app and the API share one origin, as in Docker Compose: the cookie is then host-only. Needed only when they run on separate subdomains, as the former hosted service did. |
| `CORS_ORIGINS` | Same value as `BASE_URL` in a Docker Compose install. Must be an explicit origin — `*` is invalid alongside `Access-Control-Allow-Credentials: true`. |

### Bucket A A3 cutover — COMPLETED 2026-06-10 (as a forced rotation)

The original runbook planned a no-logout rollout (`SESSION_SECRET=<current
APP_SECRET>`). It was overtaken by events: the live `APP_SECRET` leaked into
committed compose files (improvement report P0-3), so the cutover shipped as
a **forced rotation** instead — fresh `SESSION_SECRET` + `DATA_ENCRYPTION_KEY`
generated into the host-only `truenas.env`, `APP_SECRET` deleted from
`Settings` and both fallback branches removed (commit `a554213`). One full
forced logout; no data re-encryption (the crypto module still has zero
callers).

Operational rules that remain in force:

1. Rotating `SESSION_SECRET` invalidates every active session — treat as a
   planned full-user re-auth event.
2. Both secrets are required at boot. A deployment missing either fails
   loudly rather than falling back — there is no fallback anymore.
3. The legacy v1 cookie decoder (`encode_account` / `decode_account` in
   `services/session.py`) is still scheduled for deletion (P2 cleanup
   batch); it signs with the same `SESSION_SECRET` but has no live caller.
4. When the first `crypto.encrypt` caller lands, `DATA_ENCRYPTION_KEY`
   rotation stops being free — it will require a re-encryption migration
   (or the planned KMS envelope wrap — described in the historical `docs/11-cloud-architecture.md`; live status and trigger are in `09-roadmap.md` §5).

## MCP personal access tokens (Phase 0, 2026-12-11)

Outside clients (Claude Desktop or Code, agents such as Hermes, scheduled routines) reach the MCP server with a bearer token, never the session cookie. Tokens are created in Settings -> Connected apps (`api/connected_apps.py`): `clm_` + 32 random bytes, shown once, only the SHA-256 stored in `mcp_tokens`. At most 10 live tokens per account; each carries scopes (`profile:read`, `profile:write`, `jobs:read`, `jobs:write`).

A token works only while `services/mcp_auth.may_use_mcp` holds: `platform_config.mcp_enabled` on, `accounts.mcp_access` ticked by an admin, account in good standing, not a demo account. Unticking the box or flipping the switch stops every token at once and keeps them, so access returns when it is switched back on. Revoked tokens are swept after 90 days. OAuth 2.1 for claude.ai and ChatGPT is Phase 1b.

The endpoint is `POST <API_BASE_URL>/mcp` (Streamable HTTP, stateless, JSON responses; `app/mcp_server.py`). It sits outside `/api`, outside CORS (it is for servers and desktop clients, not browsers) and never reads the session cookie. `MCPAuthApp` resolves the bearer token in a thread, answers 401 with `WWW-Authenticate: Bearer` on any failure and 429 past 60 requests a minute per token, then hands the request to the SDK. Each tool checks the token's scope, runs on its own DB session and writes an `mcp_tool_calls` row. Phase 0 tools: `get_my_profile` (no coach transcripts, mood or personality results), `list_jobs`, `get_job` (ad text returned only as `untrusted_job_text`), `add_job` (the normal `POST /jobs` path with job event source `mcp`, so the free-tier allowance, LLM rate limit, duplicate check and assessment queue all apply). Since Phase 1 (2026-12-11) `add_job` takes a link alone and fetches the ad with `services/url_fetch` (ATS public APIs first), returns the existing job instead of adding a duplicate, and tells the client to call `get_job` with `wait_seconds` (at most 25), which waits for a pending or running assessment. Phase 1a adds `save_note`, `add_test_result` (both need the `profile:write` scope, which existing all-scope tokens received in 0291) and `list_notes`, all through `services/capture.py`; `get_my_profile` also returns the latest 20 notes and outside test results. `add_job` stops at `platform_config.mcp_daily_job_cap` jobs per user per UTC day (default 15, Admin -> Settings); jobs added in the app are not counted. Phase 1b (PR 7) adds the remaining read tools: `get_career_base` (roles with bullets, career base and full positioning), `list_achievements`, `get_master_cv` (list, or one by variant), `get_career_brief` and `list_commitments` (coach next steps) on `profile:read`; `get_job_documents` (tailored CV, cover letter, interview prep) on `jobs:read`. `list_jobs` gains `added_since` and `assessment_status` filters. `add_jobs` takes up to 10 jobs through the same path as `add_job`, answers per item in order, and stops the rest of the batch at the daily cap, the allowance or the rate limit. There is one resource template, `clarumen://jobs/{job_id}` (it reads through `get_job`, so scope, ownership and audit are the same), and three client prompts: `interview_debrief`, `save_my_thoughts` and `weekly_review`. These only tell the user's own AI which tools to call; they are not `prompt_templates`. PR 14 (2026-12-13) adds profile and pipeline writes through `services/capture.py` and the app's own endpoints: `suggest_preference` (lands `suggested`, origin `mcp`, migration 0296; reaches no prompt until the user confirms it; a dismissed one is not re-added), `add_achievement`, `add_credential` and `add_career_role` (the `POST /career-base/roles` path, so bullets and achievement mining run under its rate limit) on `profile:write`; `update_job_status` and `record_job_outcome` (the `PATCH /jobs/{id}/status` path, so outcome rules and the `job_outcome` signal apply) on `jobs:write`. Each write dedups against what the account already has and answers where it landed. Nothing over MCP deletes data.

## MCP OAuth 2.1 (Phase 1b, PR 8, 2026-12-11)

Clarumen is its own authorization server for `/mcp` (`services/oauth.py`, `api/oauth.py`, migration 0293), so claude.ai and ChatGPT connect through a consent screen instead of a pasted token. Personal tokens stay for headless clients.

- Discovery: `/mcp` answers 401 with `WWW-Authenticate: Bearer ... resource_metadata="<API_BASE_URL>/.well-known/oauth-protected-resource/mcp"`; `/.well-known/oauth-authorization-server` lists the endpoints. Issuer = `API_BASE_URL`.
- `POST /oauth/register`: anonymous dynamic client registration (RFC 7591), 20 a hour per IP. Redirect URIs must be https, or http on a loopback host, with no fragment. Public clients (`none`) and confidential ones (only the secret's SHA-256 is kept). Client ID metadata documents are not supported yet.
- `GET /oauth/authorize`: validates the client, exact redirect URI, `response_type=code`, PKCE S256 (plain is refused), scopes and `resource`. A bad client or redirect URI is a 400 and never a redirect; the rest go back to the client with `error`. A valid request is forwarded to the app at `{BASE_URL}/oauth/authorize` with the same query.
- The consent screen (PR 9) calls `POST /api/oauth/authorize/preview` and `POST /api/oauth/authorize` with the session cookie. The app name it shows comes from the redirect host (`claude.ai`, `chatgpt.com`), never from the self-chosen `client_name`; any other app shows as unverified with its host. Approving needs `may_use_mcp` and writes `oauth_app_approved`.
- Redirect URIs must read the same to Python and to a browser: no backslash, whitespace, control characters, userinfo (`@`) or escaped authority, and the netloc must be exactly `host[:port]`. This is checked at registration and again at authorize (for clients stored before the check). The consent page also compares `new URL(target).hostname` with the host it showed before redirecting (`sameHost` in `lib/safeUrl.ts`). Security review 2026-12-11, finding H1.
- `/oauth/token` writes `oauth_token_issued`, `oauth_token_refreshed`, `oauth_code_replay` and `oauth_refresh_reuse` to `auth_events` (meta: `client_id`, `app`, `grant_id`). Registration has a global cap of 200 an hour on top of the per-IP cap, because the per-IP key trusts `X-Forwarded-For`.
- `/mcp.` (trailing dot, an easy paste from a sentence) is served as `/mcp`, and a `resource` ending in `.` is accepted.
- A connection lasts at most 90 days from the user's last approval (`GRANT_MAX_AGE`): refresh tokens never expire past it, and approving again restarts it, so "Connected on" shows the last approval. A refresh may ask for fewer scopes; the connection keeps the narrower set. The token request must repeat `redirect_uri` unless the client registered only one.
- Job-link fetches (`services/url_fetch.py`) connect to the address that passed the private-IP check (`_PinnedBackend`), so DNS rebinding cannot reach internal hosts; `get_job` waits are capped at 2 at a time per account. Security review 2026-12-11, M1 and L2 to L5.
- `POST /oauth/token`: a 5-minute single-use code (a failed or replayed attempt spends it; a replay revokes what it produced) for a 1-hour `clma_` access token and a 30-day `clmr_` refresh token. Refresh rotates on every use; presenting a rotated refresh token revokes the whole grant. One live grant per account and client.
- The consent page is `frontend/src/pages/OAuthConsent.tsx` at `/oauth/authorize` (PR 9), with the owner-approved wording in 4 languages (`oauthConsent.*`). Signed out, it stores its own path (`lib/oauthReturn.ts`, localStorage, 30 minutes, consent paths only) and sends the user to log in; `VerifyMagicLink` returns there after sign-in. The SPA's `frame-ancestors 'none'` and `X-Frame-Options: DENY` stop the page being framed. The preview also returns `daily_job_cap` for the jobs line.
- `POST /oauth/revoke` (RFC 7009). Settings lists grants under `oauth_apps` in `GET /api/connected-apps`; `DELETE /api/oauth/apps/{id}` disconnects (`oauth_app_disconnected`).
- Every call re-checks `may_use_mcp`, so the kill switch or unticking the box cuts OAuth apps at once; ticking again restores them. Audit rows carry `grant_id` instead of `token_id`. Retention sweeps dead codes and tokens after a day, revoked grants after 90 days, and clients nobody connected within 30 days.
- Launch condition (owner, 2026-12-11): nobody beyond the owner and a trusted tester connects through OAuth until a lawyer has read the consent screen's outside-the-EU disclosure.

