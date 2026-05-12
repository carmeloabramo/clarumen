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
- **@tiptap/react** rich-text editor (Career Base)
- **@uiw/react-md-editor** markdown editor (Strategy library, Coach synthesis)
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
│   │   ├── ProfilePicker.tsx
│   │   ├── CreateProfile.tsx
│   │   ├── Onboarding.tsx       # Optimizer/Searcher classification
│   │   ├── Home.tsx             # Adaptive dashboard (next action + status grid + recent activity)
│   │   ├── KanbanBoard.tsx
│   │   ├── JobDetail.tsx
│   │   ├── CareerBase.tsx       # Tabs: Edit (TipTap) / Import / Enrich
│   │   ├── StrategyLibrary.tsx  # Tabs: Master CVs / Achievements / Positioning / LinkedIn
│   │   ├── CareerCoach.tsx      # 3-phase: ready / chat / synthesis
│   │   ├── PersonalityTests.tsx # Big5 / RIASEC / Schwartz / WLCS
│   │   ├── Settings.tsx
│   │   ├── Billing.tsx
│   │   └── admin/
│   │       ├── AdminLayout.tsx
│   │       ├── AdminUsage.tsx
│   │       ├── AdminPrompts.tsx
│   │       ├── AdminProfiles.tsx
│   │       ├── AdminHealth.tsx
│   │       └── AdminSettings.tsx
│   └── components/
│       ├── Layout.tsx              # Nav shell, theme toggle, user dropdown, Sonner Toaster
│       ├── ThemeProvider.tsx       # next-themes wrapper
│       ├── ThemeToggle.tsx         # Light/Dark/System dropdown
│       ├── PasswordGate.tsx        # Pre-launch access gate
│       ├── RequireAccount.tsx      # Route guard
│       ├── AddJobModal.tsx         # shadcn Dialog
│       ├── DeleteProfileModal.tsx  # shadcn Dialog
│       ├── MarkdownField.tsx       # @uiw/react-md-editor (theme-aware via next-themes)
│       ├── TipTapEditor.tsx        # rich text (theme-aware)
│       ├── AssessmentView.tsx
│       ├── TailoringView.tsx
│       ├── InterviewPrepView.tsx
│       └── ui/                     # shadcn primitives (do not edit lightly)
│           ├── accordion.tsx
│           ├── alert.tsx
│           ├── avatar.tsx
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
    /admin             AdminLayout (is_admin only, redirects otherwise)
      (index)          AdminUsage
      /prompts         AdminPrompts
      /profiles        AdminProfiles
      /settings        AdminSettings
      /health          AdminHealth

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
- **Admin stays English** — admin pages (`frontend/src/pages/admin/*`) intentionally use hardcoded strings. Translating admin tooling for ~10 internal users isn't worth the maintenance cost.
- **Don't write `"Loading…"`** as a translated string. Loading states use `<Skeleton>` from `@/components/ui/skeleton`.
- **Dynamic keys**: prefer an explicit `Record<Enum, TranslationKey>` map when the key path is built from an enum or union. Template literals (`` t(`foo.${id}`) ``) widen to `string` at the call site and bypass the `CustomTypeOptions` compile-time validation, even with `as const`. Example: `frontend/src/pages/KanbanBoard.tsx::STATUS_KEYS` uses `satisfies Record<JobStatus, string>` so adding a future `JobStatus` value without a matching locale key trips a TS error at definition time.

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

The `<Toaster />` is mounted once in `Layout.tsx`. Positioned bottom-right by default.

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
