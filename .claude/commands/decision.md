---
description: Append a new ADR-style decision entry to docs/13-decisions.md
---

Capture an architecture or product decision in the project's decision log.

Argument: `$ARGUMENTS` — a one-line summary of the decision (e.g. `"Use Bedrock eu-central-1 instead of Anthropic direct API for EU residency"`). If empty, ask the user for it.

## Steps

1. **Resolve the date** in `YYYY-MM-DD` from the conversation's current date context.
2. **Resolve the title** from `$ARGUMENTS` (the one-liner). If the user didn't supply one, ask.
3. **Ask the user 3 short questions** (one message, AskUserQuestion tool):
   - **Context** — what prompted this?
   - **Consequences** — what does this enable, what does it close off?
   - **Status** — Accepted / Proposed / Superseded?
   Default to Accepted if the user gives no answer for status.
4. **Read `docs/13-decisions.md`.** Append:
   ```
   ## YYYY-MM-DD — <title>

   **Status.** <Accepted | Proposed | Superseded>

   **Context.** <answer 1>

   **Decision.** <`$ARGUMENTS` cleaned up to a one-paragraph statement>

   **Consequences.** <answer 2>
   ```
5. **Confirm to the user** in chat: 1-line "ADR added: <title> — docs/13-decisions.md". Do NOT commit.

## Notes

- Decisions are append-only. Never modify or remove an existing entry — supersede with a new one and set the old to `Superseded`.
- Keep entries terse: a future Claude session should be able to scan the file and understand the project's evolution in 5 minutes.
