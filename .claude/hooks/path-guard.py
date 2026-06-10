#!/usr/bin/env python3
"""PreToolUse hook for Write / Edit / NotebookEdit.

Blocks edits to a small set of files that should never change without an
explicit human-approved commit:

  - secrets and credential material (.env*, secrets/, *.pem, *.key)
  - already-shipped Alembic migrations (backend/alembic/versions/*;
    creating a new migration file is allowed)
  - CI workflows (.github/workflows/*)
  - the agentic-stack config itself (.claude/agents/, commands/, hooks/,
    settings.json) and the project-context file (CLAUDE.md)

The rule from CLAUDE.md "What I never do without asking" with enforcement, not
just convention. Soft-block (exit 2) — the user can rephrase or run the edit
outside the agent.

Fails open on parse errors to avoid bricking the agent on malformed input.
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys

# Filename-only patterns (matched against `os.path.basename(path)`).
# Catches .env at any depth, .env.local, .env.production, etc.
BASENAME_PATTERNS = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "CLAUDE.md",
]

# Prefix patterns (matched against the project-root-relative path).
# Anything under one of these prefixes is blocked.
PREFIX_PATTERNS = [
    "secrets/",
    "backend/alembic/versions/",
    ".github/workflows/",
    ".claude/agents/",
    ".claude/commands/",
    ".claude/hooks/",
]

# Exact-match files (relative to project root).
EXACT_PATTERNS = {
    ".claude/settings.json",
}

# Tools that take a file path in tool_input.
PATH_TOOLS = {
    "Write": "file_path",
    "Edit": "file_path",
    "MultiEdit": "file_path",
    "NotebookEdit": "notebook_path",
}


def _normalize(path: str, cwd: str) -> str | None:
    """Return a forward-slash, project-relative path. Falls back to the input
    if the path is outside cwd (e.g. agent editing a file in another worktree —
    we don't try to block that)."""
    p = path.replace("\\", "/")
    c = cwd.replace("\\", "/").rstrip("/")
    # Already relative? Done.
    if not os.path.isabs(p):
        # Strip an optional leading "./" only -- don't lstrip individual
        # characters or we'd eat the leading dot on hidden files (.env,
        # .github/, .claude/) and miss the blocklist.
        return p[2:] if p.startswith('./') else p
    # Inside the project root: make relative.
    if c and (p == c or p.startswith(c + "/")):
        return p[len(c) + 1 :] if p != c else ""
    # Outside the project root: don't try to interpret. Returning None signals
    # "skip the blocklist" so we don't accidentally match a same-named file
    # (e.g. a .env in some other worktree) by basename.
    return None


def _is_blocked(rel: str) -> str | None:
    """Return the matching rule label if the path is blocked, else None."""
    if not rel:
        return None

    if rel in EXACT_PATTERNS:
        return rel

    for prefix in PREFIX_PATTERNS:
        if rel.startswith(prefix):
            return prefix + "*"

    basename = os.path.basename(rel)
    for pat in BASENAME_PATTERNS:
        if fnmatch.fnmatch(basename, pat):
            return pat

    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0  # fail open

    tool = payload.get("tool_name")
    if tool not in PATH_TOOLS:
        return 0

    path_key = PATH_TOOLS[tool]
    raw_path = payload.get("tool_input", {}).get(path_key, "") or ""
    if not raw_path:
        return 0

    cwd = payload.get("cwd", "") or os.getcwd()
    rel = _normalize(raw_path, cwd)
    if rel is None:
        return 0  # outside project root; not our problem
    rule = _is_blocked(rel)
    if rule is None:
        return 0

    # New-file carve-out (2026-06-10, user-approved): the migrations rule
    # protects already-shipped files; creating a NEW NNNN_*.py under
    # alembic/versions is normal feature work. Edits to existing
    # migrations stay blocked.
    if rule == "backend/alembic/versions/*" and not os.path.exists(
        os.path.join(cwd, rel)
    ):
        return 0

    print(
        f"[path-guard] BLOCKED: {tool} on '{rel}' matches rule '{rule}'.\n"
        f"This path is on the never-edit-without-asking list (see CLAUDE.md).\n"
        f"If the change is intentional, run it outside the agent or have the\n"
        f"human commit it directly.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
