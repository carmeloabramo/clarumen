# Conventions

## Python (backend)

- Python 3.13 (prod image, CI, and `requires-python` floor `>=3.12`). Type hints on all functions.
- 4-space indentation.
- `ruff` for linting and formatting (`ruff check`, `ruff format`). CI gates `ruff check app tests` (debt cleared 2026-06-06). Two files carry a per-file E501 exemption in `pyproject.toml` — `app/services/seed.py` and `app/agents/role_summary_restructurer.py` — because their prompt constants are byte-frozen and long lines inside them cannot be wrapped.
- Async only where genuinely needed — most route handlers are sync. LLM calls use the async Anthropic client.
- Pydantic v2 for schemas. Use `model_validate` not `parse_obj`.
- SQLAlchemy 2.0 style: `select(Model).where(...)` not the legacy query API.
- Deferred imports for `app.services.analytics.track`: `from app.services.analytics import track` inside the function body, at the point of use. Deliberate file-wide pattern in the API routers — analytics must never contribute to route-module import cost or import-cycle risk, and a broken analytics module must not take routes down with it. Don't "fix" these by hoisting them to the top of the file. (Captured 2026-06-05 after a review flagged the pattern as undocumented.)

## TypeScript (frontend)

- Strict mode on (`tsconfig.json`).
- `eslint` + `prettier` for linting and formatting.
- Prefer `const` over `let`. Never `var`.
- Type everything — avoid `any`. Use `unknown` when the type is genuinely unknown.
- Co-locate component state with the component. No global state management library.

## Naming

| Thing | Convention | Example |
|-------|-----------|---------|
| Python files | `snake_case` | `career_base.py` |
| Python functions/variables | `snake_case` | `current_account` |
| Python classes | `PascalCase` | `MagicToken` |
| React components | `PascalCase` | `RequireAccount` |
| React files | `PascalCase.tsx` | `JobDetail.tsx` |
| API routes | `kebab-case` | `/api/career-base` |
| DB tables | `snake_case` | `magic_tokens` |
| DB columns | `snake_case` | `account_id` |
| Env vars | `SCREAMING_SNAKE` | `RESEND_API_KEY` |

## Git

Conventional commits: `type(scope): description`

| Type | When |
|------|------|
| `feat` | New user-visible feature |
| `fix` | Bug fix |
| `refactor` | Code change with no behaviour change |
| `chore` | Tooling, config, deps, CI |
| `docs` | Documentation only |
| `test` | Tests only |

Examples:
```
feat(auth): add magic-link email authentication
fix(session): auto-detect HTTPS for cookie Secure flag
chore(config): update BASE_URL to production domain
docs(agents): document prompt caching pattern
```

Scope is the subsystem: `auth`, `jobs`, `profiles`, `coach`, `agents`, `frontend`, `deploy`, `config`.

**Small, focused commits.** One logical change per commit. Don't batch unrelated changes.

## Branching

- `main` is always deployable. CI builds and pushes images on every merge.
- Feature branches: `feat/description` or `fix/description`
- Open a PR for review before merging anything non-trivial.

## API design

- RESTful. Resources are nouns, HTTP verbs are the actions.
- Return 200 for success, 201 for created resources, 401 for auth failures, 422 for validation errors.
- Never return 200 with an error in the body.
- Always use response schemas (Pydantic). Don't return raw ORM objects.
- Never expose internal IDs or encrypted fields in responses.
