# Frontend

React 18 SPA. Built with Vite, typed with TypeScript, styled with Tailwind CSS + shadcn/ui. Entry: `frontend/src/main.tsx`.

## Stack

- **React 18** + **React Router v7**
- **Vite 6** build, **TypeScript 5.7** strict mode
- **Tailwind CSS 3.4** with HSL CSS variables for theming
- **shadcn/ui** component primitives (Radix UI under the hood) — copied into `src/components/ui/`, not npm-locked
- **lucide-react** icons
- **sonner** for toast notifications
- **next-themes** for light/dark/system theme management
- **@uiw/react-md-editor** markdown editor (Strategy library, Coach synthesis, Cover letter, Interview prep, Offer decision recommended-lean, Promotion development plan)
- **@dnd-kit** drag-and-drop (Kanban board)
- **@tremor/react** charts (installed, not yet adopted broadly)

## Directory layout

```
frontend/
├── components.json        # shadcn/ui config (path aliases, baseColor=slate, css vars)
├── src/
│   ├── main.tsx           # React root + ThemeProvider mount
│   ├── App.tsx            # Router and route tree (wrapped in PasswordGate)
│   ├── api.ts             # All fetch calls to the backend
│   ├── types.ts           # Shared TypeScript types (Profile, Job, TestKind, etc.)
│   ├── index.css          # Tailwind directives + light/dark CSS variables
│   ├── vite-env.d.ts      # Vite env type declarations
│   ├── content/
│   │   └── marketing.ts   # FEATURES + FAQ used by Landing + Billing
│   ├── lib/
│   │   └── utils.ts       # cn() helper (clsx + tailwind-merge)
│   ├── pages/
│   │   ├── Landing.tsx          # Public marketing page (/)
│   │   ├── Login.tsx            # Dual-mode (login | signup), magic-link request
│   │   ├── VerifyMagicLink.tsx
│   │   ├── Onboarding.tsx       # Optimizer/Searcher classification
│   │   ├── Home.tsx             # Adaptive dashboard (next action + status grid + recent activity)
│   │   ├── KanbanBoard.tsx
│   │   ├── JobDetail.tsx
│   │   ├── CareerBase.tsx       # Tabs: Edit (timeline) / Import / Enrich + floating coach
│   │   ├── StrategyLibrary.tsx  # Tabs: Master CVs / Achievements / Positioning / LinkedIn
│   │   ├── CareerCoach.tsx      # 3-phase: ready / chat / synthesis
│   │   ├── PersonalityTests.tsx # Big5 / RIASEC / Schwartz / WLCS
│   │   ├── Settings.tsx
│   │   ├── Billing.tsx
│   │   └── admin/
│   │       ├── AdminShell.tsx       # was AdminLayout — sidebar control-plane shell, no user navbar
│   │       ├── AdminUsage.tsx
│   │       ├── AdminPrompts.tsx
│   │       ├── AdminAccounts.tsx   # was AdminProfiles (Phase 1.8 collapse)
│   │       ├── AdminHealth.tsx
│   │       ├── AdminFeedback.tsx
│   │       ├── AdminAnalytics.tsx
│   │       └── AdminSettings.tsx
│   └── components/
│       ├── Layout.tsx              # Nav shell, theme toggle, user dropdown, Sonner Toaster
│       ├── ThemeProvider.tsx       # next-themes wrapper
│       ├── ThemeToggle.tsx         # Light/Dark/System dropdown
│       ├── PasswordGate.tsx        # Pre-launch access gate
│       ├── RequireAccount.tsx      # Route guard
│       ├── AddJobModal.tsx         # shadcn Dialog
│       ├── DeleteAccountModal.tsx  # shadcn Dialog (was DeleteProfileModal)
│       ├── RoleEditModal.tsx       # CareerBase role add/edit (Phase 1.7 Phase A)
│       ├── FloatingCoach.tsx       # collapsible coach sheet on CareerBase
│       ├── CoachChat.tsx           # slim chat component used by FloatingCoach
│       ├── FeedbackDialog.tsx
│       ├── MarkdownField.tsx       # @uiw/react-md-editor (theme-aware via next-themes)
│       ├── AssessmentView.tsx
│       ├── TailoringView.tsx
│       ├── InterviewPrepView.tsx
│       └── ui/                     # shadcn primitives (do not edit lightly)
│           ├── accordion.tsx
│           ├── alert.tsx
│           ├── badge.tsx
│           ├── button.tsx
│           ├── card.tsx
│           ├── dialog.tsx
│           ├── dropdown-menu.tsx
│           ├── input.tsx
│           ├── label.tsx
│           ├── select.tsx
│           ├── separator.tsx
│           ├── sheet.tsx
│           ├── skeleton.tsx
│           ├── sonner.tsx
│           ├── table.tsx
│           ├── tabs.tsx
│           ├── textarea.tsx
│           └── tooltip.tsx
├── nginx.conf
├── index.html
├── vite.config.ts         # @ alias → ./src
├── tailwind.config.js     # darkMode: 'class', brand teal palette + shadcn HSL tokens
├── tsconfig.json          # paths: @/* → src/*
└── Dockerfile
```

## Route tree

```
/                     Landing (public)
/login                Login mode=login (public)
/signup               Login mode=signup (public)
/verify               VerifyMagicLink (public)

<RequireAccount>       ← redirects to /login if no account_session cookie
  /select-profile      ProfilePicker
  /profiles/new        CreateProfile
  /onboarding          Onboarding

  <Layout>             ← nav shell; checks for active profile_session cookie
    /home              Home (adaptive dashboard, post-auth landing)
    /board             KanbanBoard
    /jobs/:id          JobDetail
    /career-base       CareerBase
    /strategy          StrategyLibrary
    /coach             CareerCoach
    /personality       PersonalityTests
    /settings          Settings
    /billing           Billing
    /admin             AdminShell — sibling of Layout, NOT nested under it
                       (is_admin only, redirects to /board otherwise)
                       Own sidebar chrome via shadcn Sidebar primitive
      (index)          AdminUsage
      /prompts         AdminPrompts
      /accounts        AdminAccounts   # was /profiles AdminProfiles (Phase 1.8 collapse)
      /settings        AdminSettings
      /health          AdminHealth
      /feedback        AdminFeedback
      /analytics       AdminAnalytics

* → redirect to /
```

## Theming

CSS variables in `src/index.css` define both light and dark palettes (`:root` and `.dark`). Tailwind config maps semantic colour names (`background`, `foreground`, `primary`, `secondary`, `muted`, `accent`, `destructive`, `border`, `card`, `popover`) to `hsl(var(--token))`. Brand teal lives at `--primary` and is the only colour that doesn't change between modes.

`ThemeProvider` (wraps `<App />` in `main.tsx`) is a thin shell over `next-themes` with `attribute="class"`, `defaultTheme="system"`, `enableSystem`. The toggle is `<ThemeToggle />` mounted in the Layout header.

To use the theme in a component:
```tsx
import { useTheme } from 'next-themes'
const { resolvedTheme } = useTheme()  // 'light' | 'dark'
```

For non-shadcn third-party components that need explicit theme attributes (MDEditor's `data-color-mode`), read `resolvedTheme` and pass it through.

## Internationalisation (i18n)

Phase 1.5 introduced 4-language UI support (EN / IT / ES / FR) via `react-i18next`.

- **Bootstrap**: `frontend/src/i18n/index.ts` — initialises i18next with `LanguageDetector`, eager-imports all four locale JSONs, fallback `'en'`. Imported by `main.tsx` before `<App />` renders.
- **Locales live in** `frontend/src/i18n/locales/{en,it,es,fr}.json`. Single namespace (`translation`), organised by dotted keys: `common.*`, `layout.*`, `auth.signup.*`, `settings.*`, `home.*`, `jobs.*`, `feedback.*`, etc.
- **Key validation**: `frontend/src/i18n/i18next.d.ts` augments i18next's types so `t('foo.bar')` is compile-time validated against `en.json`. Add the key to `en.json` first, then translate to the other locales.
- **Adding a key**: edit `en.json` (canonical), then mirror in `it.json` / `es.json` / `fr.json`. Missing keys fall back to EN silently — visible only if EN is also missing.
- **Account language sync**: `useAccount` hook (`frontend/src/hooks/useAccount.ts`) fetches `/auth/me` once per session (module-scoped cache). Settings page calls `i18n.changeLanguage` after a PATCH so the UI flips live.
- **Per-job CV language override**: `LanguageConfirmDialog` triggers from `TailoringView` and `CoverLetterView` when `job.detected_language` differs from `account.cv_language`. The user picks; the chosen language is passed to the API as `target_language`. Master CV is never auto-translated.
- **Admin: shell translated, page contents stay English.** The AdminShell sidebar (section labels, page labels, "Back to app") and the dropdown entry from the user menu are translated into all four locales — that's the part a non-EN admin would land in first. The admin page bodies themselves (table headers, button labels, helper text inside `AdminUsage` / `AdminPrompts` / `AdminAccounts` / etc.) intentionally use hardcoded English; translating admin internals for ~10 internal users isn't worth the maintenance cost. New admin shell keys live under `admin.sidebar.*`.
- **Don't write `"Loading…"`** as a translated string. Loading states use `<Skeleton>` from `@/components/ui/skeleton`.
- **Dynamic keys**: prefer an explicit `Record<Enum, TranslationKey>` map when the key path is built from an enum or union. Template literals (`` t(`foo.${id}`) ``) widen to `string` at the call site and bypass the `CustomTypeOptions` compile-time validation, even with `as const`. Example: `frontend/src/pages/KanbanBoard.tsx::STATUS_KEYS` uses `satisfies Record<JobStatus, string>` so adding a future `JobStatus` value without a matching locale key trips a TS error at definition time.
- **`returnObjects: true` consumers need a runtime `Array.isArray` guard.** The `i18next.d.ts` augmentation validates that the *key path* exists; it does NOT validate that non-English locales return the same *shape*. A future locale shipping the key as a string instead of an array crashes `.map()` at render with no TS warning. Pattern:
  ```ts
  const raw = t('landing.features', { returnObjects: true })
  const features: string[] = Array.isArray(raw) ? raw : []
  ```
  Examples: `Landing.tsx` (features + faq.items), `Billing.tsx` (reuses the same keys), `DeleteProfileModal.tsx` (items).
- **`useTranslation()` outside React render scope.** Hooks can't be called from utility functions (e.g. error-message parsers, `relativeTime` helpers). Those should import the `i18n` module directly and call `i18n.t(...)`. Safe in this app specifically because `i18n.init()` resolves synchronously with bundled resources (no init-before-call race window). Example: `CareerCoach.tsx::parseCoachError` and `relativeTime` use module-level `i18n` with an explanatory comment so future authors don't "fix" it into a hook.
- **Cross-namespace reuse vs. duplication.** When the same string appears on multiple surfaces with the same intent, route both consumers through the same key — don't duplicate into per-namespace copies that will silently diverge. Example: `Billing.tsx` reads `landing.features` and `landing.faq.items` because that copy is genuinely shared marketing content. Counter-example: don't reach across into another page's namespace just because the literal text matches today — if the two strings could plausibly drift apart in the future, give each its own key. The deleted `src/content/marketing.ts` was the canonical split-brain anti-pattern this rule prevents.
- **Generic busy-state strings live in `common.*`.** `common.generating`, `common.regenerate`, `common.rendering`, `common.saved`. Page-specific labels (e.g. `careerCoach.synthesise`, `jobs.tailoring.tailor`) stay in their namespace. Spinner strings like `Rendering…` are not domain concepts and should not be duplicated across `jobs.tailoring.rendering`, `jobs.coverLetter.rendering`, etc.
- **Psychometric instruments stay English.** `PersonalityTests.tsx` translates only UI chrome (page title, navigation, results metadata). Test items, Likert scales, and dimension labels stay in their original IPIP/Schwartz/Spector/RIASEC English to preserve scoring validity. If validated translations are sourced in the future, they should go in dedicated `personalityInstruments.*` keys, not the generic `personalityTests.*` namespace.
- **Postmortem-flagged deletions must be honoured in the next locale-file commit.** If `docs/13-decisions.md` flags a seed key for removal (e.g. `common.saving` flagged in the B.1a postmortem), the next commit touching that locale file is the moment to delete it — otherwise the flag silently closes and the violation re-enters the codebase. Grep `docs/13-decisions.md` for "delete" or the key path before adding a `common.*` key.

## API calls

All backend calls go through `src/api.ts`. Add new calls there — don't use `fetch` directly in components.

## Toast notifications

Use `toast` from `sonner` for all feedback:

```typescript
import { toast } from 'sonner'

toast.success('Saved')
toast.error('Something went wrong')
toast('Plain message')
```

The `<Toaster />` is mounted in `Layout.tsx` (covers all user routes) AND in `AdminShell.tsx` (covers `/admin/*`). Two mounts are required because the two route trees are siblings — Layout unmounts entirely on admin navigation, so its Toaster goes with it. Sonner is mount-idempotent and the trees are mutually exclusive, so dual mount is safe. Positioned bottom-right by default.

## Adding a page

1. Create `src/pages/MyPage.tsx`
2. Use shadcn primitives from `@/components/ui/*` for buttons, inputs, dialogs, etc. Brand colours come from `text-primary`, `bg-primary` — don't hardcode `bg-brand-700`.
3. For loading states use `<Skeleton>` from `@/components/ui/skeleton`. Don't write `"Loading…"`.
4. Add a route in `App.tsx` inside the appropriate auth wrapper (`<RequireAccount>` or `<Layout>`)
5. Add a nav link in `components/Layout.tsx` if it belongs in the main nav
6. Add any API calls to `src/api.ts` and types to `src/types.ts`

## Adding a shadcn primitive

```bash
cd frontend
npx shadcn@latest add <component>
```

The CLI reads `components.json`, fetches the latest version, and places it in `src/components/ui/`. Files there are owned by you — edit them like any other component.

## Running locally (without Docker)

```bash
cd frontend
npm install
npm run dev   # Vite dev server on http://localhost:5173
```

The Vite dev server proxies `/api/*` to `http://localhost:8000` (configured in `vite.config.ts`). Run the backend separately on port 8000.

## Build-time environment variables

Vite env vars must be prefixed `VITE_` to be exposed to the bundle. They're baked at build time, not read at runtime. Declared in `vite-env.d.ts` for type-safety.

| Variable | Purpose |
|---|---|
| `VITE_SITE_PASSWORD` | If set, gates the entire app behind a password screen (`PasswordGate`). Used during pre-launch private testing. Removed via GitHub Actions secret deletion when going public. |
