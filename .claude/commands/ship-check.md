---
description: Pre-push checklist — build frontend, summarise outgoing commits, remind to update roadmap and docs
---

Run a fast pre-push check before publishing changes. Read-only assessment + a build verification.

## Steps

1. **Lint the backend tests** to catch Ruff issues CI will flag:
   ```
   cd backend && ruff check tests
   ```
   Run this via the Bash tool. If it fails, auto-fix with `ruff check tests --fix` and re-stage, or stop here and report the violations. CI runs Ruff on `tests/` only — `app/` has pre-existing debt being triaged separately, so don't widen the scan.

2. **Lint the frontend** to catch Rules-of-Hooks violations CI will flag:
   ```
   cd frontend && npm run lint
   ```
   Run this via the Bash tool. The lint config is intentionally narrow (only `react-hooks/rules-of-hooks` as error + `react-hooks/exhaustive-deps` as warning) — added after the c2981f2 hotfix for a Rules-of-Hooks violation that shipped silently for 24h. Errors block; warnings don't. If errors, fix them — don't disable the rule.

3. **Build the frontend** to catch TS/Vite errors:
   ```
   cd frontend && npm run build
   ```
   Run this via the Bash tool. If it fails, stop here and report the error — do not continue.

4. **Check whether any outgoing commit touches a migration.** Run:
   ```
   git diff @{push}..HEAD --name-only | grep '^backend/alembic/versions/' || true
   ```
   If any files come back, **stop and prompt the user to round-trip test the migration locally before push**: `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` against a representative dev DB. Added after the 4d89f53 hotfix for migration 0061, which shipped a CHECK-constraint ordering bug that only manifested in production. A local round-trip would have caught the CheckViolation in seconds.

5. **Show what's about to ship.** Run in parallel:
   - `git status` (working tree state)
   - `git log @{push}..HEAD --oneline` (commits ahead of remote, if branch tracks one — fall back to `git log -5 --oneline` if not)
   - `git diff @{push}..HEAD --stat` (file-level summary of changes)

6. **Cross-check the roadmap.** Read `docs/09-roadmap.md` and identify any item that the outgoing commits would arguably complete or update. Report it as a question, not a directive: "These commits look related to Phase 1.6 item N — should it be marked complete?"

7. **Cross-check `docs/13-decisions.md`.** If any of the outgoing commits introduced an architectural choice not yet captured there, suggest running `/decision`.

8. **Backward-looking session debt check** (catches missed postmortems / roadmap stanzas from earlier ships in the session). Added 2026-05-27 after a session shipped 5 items but forgot to append roadmap stanzas + postmortems until a manual catch-up; `/ship-check` had only ever looked forward at outgoing commits.
   - List recent merge commits on `main`: `git log --merges --since="36 hours ago" --oneline main` (Bash).
   - For each merge commit's short-hash: grep `docs/13-decisions.md` for the hash. If absent and the merge looks like a feature/fix (not a docs-only catch-up), flag as **"Missing postmortem: `<hash>` <subject>"**.
   - For each feature-shaped merge: also grep `docs/09-roadmap.md` for the branch name or feature keyword (e.g. `B17`, `bucket-b-b10`). If absent, flag as **"Missing roadmap stanza: `<hash>` <subject>"**.
   - Report findings as a punch list. Do not auto-fix — surface to the user so they can decide whether to run `/postmortem <range>` and/or append a roadmap stanza before the next ship.

9. **Report a one-screen summary**:
   - ✅ / ❌ Ruff status
   - ✅ / ❌ Frontend lint status
   - ✅ / ❌ Build status
   - ⚠ Migration touched — round-trip test reminder (only when triggered by step 4)
   - N commits to push, M files touched
   - Roadmap items that look related
   - Outstanding doc updates (decisions or roadmap)
   - **Session debt punch list** from step 8 (missing postmortems / roadmap stanzas, if any)
   - Suggested commit/push command if everything looks clean

## Notes

- This is read-only + one build + two lints. Do not push, do not commit, do not edit files. Just report.
- If `git diff @{push}..HEAD` errors because no upstream is set, just use `git log -10 --oneline` instead.
