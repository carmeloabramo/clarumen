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
find_python312() {
  for cmd in python3.12 py; do
    if command -v "$cmd" >/dev/null 2>&1; then
      if [ "$cmd" = "py" ]; then
        py -3.12 --version >/dev/null 2>&1 && { echo "py -3.12"; return; }
      else
        local ver
        ver="$("$cmd" --version 2>&1 | awk '{print $2}')"
        case "$ver" in 3.12.*) echo "$cmd"; return ;; esac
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

if PY312="$(find_python312)"; then
  step "backend: ruff lint (tests only — app/ has pre-existing debt to triage)"
  ( cd backend && $PY312 -m ruff check tests ) || fail "ruff lint failed"
  ok "ruff lint"

  step "backend: pytest (via $PY312)"
  ( cd backend && $PY312 -m pytest -q ) || fail "pytest failed"
  ok "pytest"
else
  warn "backend: Python 3.12 not found on PATH — skipping backend ruff+pytest locally."
  warn "       CI runs them on every PR. To run locally, install Python 3.12 and"
  warn "       'cd backend && py -3.12 -m pip install -e \".[dev]\"'."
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
