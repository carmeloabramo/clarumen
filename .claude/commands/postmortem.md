---
description: Review the last commit with the code-reviewer subagent and capture lessons in docs/13-decisions.md
---

Run a code review on the most recent commit (or the range specified in `$ARGUMENTS` — e.g. `HEAD~3..HEAD`, defaults to `HEAD~1..HEAD`) and append a postmortem entry to `docs/13-decisions.md`.

## Steps

1. **Determine the range.** If `$ARGUMENTS` is empty, use `HEAD~1..HEAD`. Otherwise treat `$ARGUMENTS` as a commit range.

2. **Run the `code-reviewer` subagent** via the Agent tool with `subagent_type=code-reviewer`. Prompt:
   > Review the diff for `<RANGE>`. Use the project's CLAUDE.md and docs/13-decisions.md as ground truth. Produce the standard review output (verdict + what's good + blockers + suggestions + postmortem lesson).

3. **Read the subagent's output.** Extract the "postmortem lesson" line if present.

4. **Read `docs/13-decisions.md`.** Append a new entry at the bottom:
   ```
   ## YYYY-MM-DD — <commit subject as title>

   **Context.** <one-line context from the commits>

   **What shipped.** <bullets from the diff>

   **What surprised us.** <subagent's "what's good" highlights + any blockers raised>

   **Lesson.** <the postmortem lesson, or "—" if none>

   **Refs.** Commits <short-hashes>.
   ```

5. **Report back** in chat: a 5-line summary of the review verdict + the lesson captured. Note the docs file was updated, but DO NOT commit it — let the user decide whether to commit alongside the next ship.

## Notes

- This is read-mostly. The only mutation is appending to `docs/13-decisions.md`. Do not modify any other file.
- If the diff is trivial (typo fix, doc tweak), say so — don't fabricate a postmortem lesson where there is none. A `—` is correct.
- Prefer Sonnet for this overall flow; the subagent itself picks its own model.
