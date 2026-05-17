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

2. **Build the frontend** to catch TS/Vite errors:
   ```
   cd frontend && npm run build
   ```
   Run this via the Bash tool. If it fails, stop here and report the error — do not continue.

3. **Show what's about to ship.** Run in parallel:
   - `git status` (working tree state)
   - `git log @{push}..HEAD --oneline` (commits ahead of remote, if branch tracks one — fall back to `git log -5 --oneline` if not)
   - `git diff @{push}..HEAD --stat` (file-level summary of changes)

4. **Cross-check the roadmap.** Read `docs/09-roadmap.md` and identify any item that the outgoing commits would arguably complete or update. Report it as a question, not a directive: "These commits look related to Phase 1.6 item N — should it be marked complete?"

5. **Cross-check `docs/13-decisions.md`.** If any of the outgoing commits introduced an architectural choice not yet captured there, suggest running `/decision`.

6. **Report a one-screen summary**:
   - ✅ / ❌ Ruff status
   - ✅ / ❌ Build status
   - N commits to push, M files touched
   - Roadmap items that look related
   - Outstanding doc updates (decisions or roadmap)
   - Suggested commit/push command if everything looks clean

## Notes

- This is read-only + one build + one lint. Do not push, do not commit, do not edit files. Just report.
- If `git diff @{push}..HEAD` errors because no upstream is set, just use `git log -10 --oneline` instead.
