#!/usr/bin/env python3
"""PreToolUse safety hook: verify the frontend builds before allowing git push.

Mirrors what `/ship-check` does proactively. Acts as a net for the cases where
Claude forgot to run `npm run build` before pushing — a regression that would
otherwise land in CI and require a follow-up commit.

Runs `npm run build` in frontend/ when the user's Bash command is a `git push`.
On build failure: prints stderr and blocks (exit 2).
On build success: silently allows the push.
Fails open on any parse/IO error so we never block on hook bugs.
"""
import json
import os
import shlex
import subprocess
import sys


def _is_git_push(cmd: str) -> bool:
    """Return True if the command is a git push (any form)."""
    try:
        argv = shlex.split(cmd, posix=True)
    except ValueError:
        return False
    # Strip an optional `cd <dir> && ...` prefix — shlex won't see `&&` as separator,
    # but `cd ... && git push` becomes a single token list with `&&` literal.
    # Easier: just check if 'git' and 'push' appear adjacent anywhere in argv.
    for i in range(len(argv) - 1):
        if argv[i] == "git" and argv[i + 1] == "push":
            return True
        # `git -C <path> push` — `git` then `-C` then path then `push`
        if argv[i] == "git" and "push" in argv[i + 1: i + 5]:
            # Confirm push is a top-level subcommand (next non-flag arg)
            j = i + 1
            while j < len(argv) and argv[j].startswith("-"):
                # Skip flag and its value if applicable
                if argv[j] in ("-C", "-c"):
                    j += 2
                else:
                    j += 1
            if j < len(argv) and argv[j] == "push":
                return True
    return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0  # fail open

    if payload.get("tool_name") != "Bash":
        return 0

    cmd: str = payload.get("tool_input", {}).get("command", "") or ""
    if not cmd or not _is_git_push(cmd):
        return 0

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if not project_dir:
        # Without project dir we can't find the frontend reliably — fail open.
        return 0

    frontend_dir = os.path.join(project_dir, "frontend")
    if not os.path.isdir(frontend_dir):
        return 0  # not a project with a frontend; nothing to verify

    # Run the build silently; on failure surface the last lines of output.
    print("[build-check] git push detected — verifying frontend builds…", file=sys.stderr)
    try:
        result = subprocess.run(
            ["npm", "run", "build"],
            cwd=frontend_dir,
            capture_output=True,
            text=True,
            timeout=120,
            # Windows ONLY. On POSIX, shell=True with a LIST runs argv[0] alone
            # and drops the rest into $0/$1 — so this executed bare `npm`, which
            # prints help and exits non-zero, blocking every push with a build
            # failure that was not one. Latent since the dev box moved off
            # Windows; only surfaced once settings.json began invoking these
            # hooks with `python3` (they had been dying on a missing `python`).
            shell=(os.name == "nt"),
        )
    except FileNotFoundError:
        print("[build-check] npm not found on PATH; skipping build check.", file=sys.stderr)
        return 0
    except subprocess.TimeoutExpired:
        print("[build-check] BLOCKED: frontend build timed out (>120s).", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"[build-check] hook error ({exc}); failing open.", file=sys.stderr)
        return 0

    if result.returncode == 0:
        return 0

    # Failure: emit the tail of stdout+stderr so the user sees the actual error
    output = (result.stdout or "") + (result.stderr or "")
    tail = "\n".join(output.splitlines()[-30:])
    print(
        "[build-check] BLOCKED: frontend build failed. Fix and retry the push.\n"
        f"--- build output (last 30 lines) ---\n{tail}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
