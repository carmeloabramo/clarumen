#!/usr/bin/env python3
"""PreToolUse safety hook for Bash commands.

Reads the tool invocation JSON from stdin and blocks (exit 2) when the command:
  - Contains a literal secret pattern (Anthropic, Resend, AWS access key)
    *outside* a quoted string (so commit messages mentioning the pattern are
    fine — only secrets that would actually leak via env/argv get blocked)
  - Force-pushes to main or master (parsed via shlex, not regex against
    arbitrary text)

Soft-block: prints why on stderr; user can rephrase or run outside the agent.
Fails open on parse errors.
"""
import json
import re
import shlex
import sys


SECRET_PATTERNS = [
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("Resend API key", re.compile(r"\bre_[A-Za-z0-9]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]


def _strip_quoted_strings(cmd: str) -> str:
    """Remove text inside matched single/double quotes, so secrets in commit
    messages (which the user actively typed as documentation) don't trigger.
    Real leaked secrets in env vars or unquoted args still match."""
    cmd = re.sub(r"'[^']*'", "''", cmd)
    cmd = re.sub(r'"(?:[^"\\]|\\.)*"', '""', cmd)
    return cmd


def _is_force_push_to_main(cmd: str) -> bool:
    """Parse the command as a shell argv and check whether it's actually a
    `git push` with force flag targeting main/master. Robust to commit
    messages or descriptions that mention force-push as text."""
    try:
        argv = shlex.split(cmd, posix=True)
    except ValueError:
        return False
    if len(argv) < 2:
        return False
    if argv[0] != "git" or argv[1] != "push":
        return False
    has_force = any(a in ("--force", "-f", "--force-with-lease") for a in argv[2:])
    if not has_force:
        return False
    targets = {a for a in argv[2:] if a in ("main", "master")}
    return bool(targets)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0  # fail open

    if payload.get("tool_name") != "Bash":
        return 0

    cmd: str = payload.get("tool_input", {}).get("command", "") or ""
    if not cmd:
        return 0

    # Secret detection (ignore text inside quoted strings)
    unquoted = _strip_quoted_strings(cmd)
    for label, pat in SECRET_PATTERNS:
        if pat.search(unquoted):
            print(
                f"[safety-check] BLOCKED: command appears to contain a {label}\n"
                f"outside of a quoted string. If this is intentional, rephrase or\n"
                f"run the command outside the agent.",
                file=sys.stderr,
            )
            return 2

    if _is_force_push_to_main(cmd):
        print(
            "[safety-check] BLOCKED: force-push to main/master.\n"
            "If you really mean this, push to a different branch first or run it\n"
            "outside the agent.",
            file=sys.stderr,
        )
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
