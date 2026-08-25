#!/usr/bin/env bash
# Local mirror of the CI pipeline. Run before pushing to catch failures early.
#
# Exits non-zero on the first hard failure. Backend checks are skipped with a
# warning when Python 3.12 isn't available locally (CI still runs them).
# Works on Git Bash (Windows) and Linux.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ -t 1 ]; then
  CYAN='\033[36m'; GREEN='\033[32m'; YELLOW='\033[33m'; RED='\033[31m'; RESET='\033[0m'
else
  CYAN=''; GREEN=''; YELLOW=''; RED=''; RESET=''
fi

step() { printf "${CYAN}==> %s${RESET}\n" "$*"; }
ok()   { printf "${GREEN}OK %s${RESET}\n" "$*"; }
warn() { printf "${YELLOW}SKIP %s${RESET}\n" "$*"; }
fail() { printf "${RED}FAIL %s${RESET}\n" "$*"; exit 1; }

# Find a Python 3.12 interpreter the backend can actually use. The Dockerfile
# and CI both pin 3.12; running tests under 3.11 risks false positives.
# Rewritten 2026-08-25. The previous version hunted only for an exact 3.12 and,
# finding none, warned and skipped EVERY backend check — so on a box running
# 3.13/3.14 this script silently verified nothing but the frontend. A ruff
# failure reached CI that way. A mirror that quietly covers half of CI is worse
# than no mirror, because it is trusted.
#
# Order matters: the project venv first, because it is the interpreter that
# actually has ruff and pytest installed. `requires-python` is >=3.12, so any
# 3.12+ is a legitimate fallback rather than a false positive.
find_backend_python() {
  if [ -x "backend/.venv/bin/python" ]; then
    echo "$PWD/backend/.venv/bin/python"; return
  fi
  for cmd in python3.13 python3.12 python3 py; do
    if command -v "$cmd" >/dev/null 2>&1; then
      if [ "$cmd" = "py" ]; then
        py -3 --version >/dev/null 2>&1 && { echo "py -3"; return; }
      else
        local ver
        ver="$("$cmd" --version 2>&1 | awk '{print $2}')"
        case "$ver" in
          3.1[2-9].*|3.[2-9][0-9].*) echo "$cmd"; return ;;
        esac
      fi
    fi
  done
  return 1
}

# Workflow YAML sanity --------------------------------------------------------
# Cheap check that catches the "Invalid workflow file" failures locally — those
# don't surface as a build error in GH UI, only as "workflow run skipped".
step "workflows: YAML parse"
if python -c "import yaml" 2>/dev/null; then
  for f in .github/workflows/*.yml; do
    python -c "import sys, yaml; yaml.safe_load(open(sys.argv[1]))" "$f" \
      || fail "invalid YAML in $f"
  done
  ok "workflow YAML"
else
  warn "workflow YAML: PyYAML not installed — skipping. 'pip install pyyaml' to enable."
fi

# Backend ----------------------------------------------------------------------

if PYBE="$(find_backend_python)"; then
  # Scope matches ci.yml exactly. It used to be `tests` only, described as
  # "app/ has pre-existing debt to triage" — that debt was cleared 2026-06-06
  # and CI has linted all three since, so the narrower local scope was letting
  # app/ and alembic/ violations through to CI.
  step "backend: ruff lint (app + tests + alembic — matches ci.yml)"
  ( cd backend && $PYBE -m ruff check app tests alembic ) || fail "ruff lint failed"
  ok "ruff lint"

  step "backend: pytest (via $PYBE)"
  ( cd backend && $PYBE -m pytest -q ) || fail "pytest failed"
  ok "pytest"
else
  fail "backend: no Python >=3.12 found and no backend/.venv — cannot mirror CI."
fi

# Frontend ---------------------------------------------------------------------

step "frontend: eslint"
# Was missing until 2026-08-25 — ci.yml has gated on this since the c2981f2
# hotfix, so this script was NOT the "local mirror of the CI pipeline" its
# header claims. Added alongside the test step rather than left drifted.
( cd frontend && npm run lint ) || fail "frontend lint failed"
ok "frontend lint"

step "frontend: vitest"
( cd frontend && npm run test ) || fail "frontend tests failed"
ok "frontend tests"

step "frontend: typecheck + build"
( cd frontend && npm run build ) || fail "frontend build failed"
ok "frontend build"

printf "\n${GREEN}verify.sh complete.${RESET}\n"
