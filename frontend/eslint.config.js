// Minimal ESLint config — scoped intentionally narrow.
//
// Why this exists: hotfix postmortem (2026-05-17, commit c2981f2) for
// React error #310 on /home. The bug was a hook declared after a
// conditional early-return in Home.tsx — a Rules-of-Hooks violation
// that's silent in dev (Fast Refresh masks it) and fatal in production.
// `eslint-plugin-react-hooks/rules-of-hooks` would have caught it at
// editor save-time.
//
// Scope: ONLY the Rules-of-Hooks rules from `eslint-plugin-react-hooks`.
// We are NOT introducing a broad code-quality linter (would surface
// dozens of pre-existing issues to triage). If/when the project wants
// broader linting, that's a separate ship with its own cleanup pass.
//
// Flat-config form (eslint 9+). Don't migrate to legacy `.eslintrc`.
import reactHooks from 'eslint-plugin-react-hooks'
import tseslint from 'typescript-eslint'
import globals from 'globals'

export default [
  { ignores: ['dist/**', 'node_modules/**', 'coverage/**'] },
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      parser: tseslint.parser,
      parserOptions: {
        ecmaVersion: 'latest',
        sourceType: 'module',
        ecmaFeatures: { jsx: true },
      },
      globals: globals.browser,
    },
    plugins: {
      'react-hooks': reactHooks,
    },
    rules: {
      // Hard error: the bug class we just shipped a hotfix for.
      // Catches hooks called conditionally, after early-return,
      // inside loops, or outside a function component.
      'react-hooks/rules-of-hooks': 'error',
      // Warning only — fixing all exhaustive-deps misses across the
      // codebase is its own backlog item. Warning surfaces the issue
      // without blocking CI for legacy patterns.
      'react-hooks/exhaustive-deps': 'warn',
    },
  },
]
