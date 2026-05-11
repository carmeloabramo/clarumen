# Frontend

React 18 SPA. Built with Vite, typed with TypeScript, styled with Tailwind CSS. Entry: `frontend/src/main.tsx`.

## Directory layout

```
frontend/
├── src/
│   ├── main.tsx         # React root mount
│   ├── App.tsx          # Router and route tree
│   ├── api.ts           # All fetch calls to the backend (single file)
│   ├── types.ts         # Shared TypeScript types
│   ├── index.css        # Tailwind base imports
│   ├── pages/           # One file per route
│   │   ├── Login.tsx
│   │   ├── VerifyMagicLink.tsx
│   │   ├── ProfilePicker.tsx
│   │   ├── CreateProfile.tsx
│   │   ├── Onboarding.tsx
│   │   ├── KanbanBoard.tsx
│   │   ├── JobDetail.tsx
│   │   ├── CareerBase.tsx
│   │   ├── StrategyLibrary.tsx
│   │   ├── CareerCoach.tsx
│   │   ├── PersonalityTests.tsx
│   │   ├── Settings.tsx
│   │   ├── Billing.tsx
│   │   └── admin/
│   │       ├── AdminLayout.tsx
│   │       ├── AdminUsage.tsx
│   │       ├── AdminPrompts.tsx
│   │       ├── AdminProfiles.tsx
│   │       ├── AdminHealth.tsx
│   │       └── AdminSettings.tsx
│   └── components/      # Shared components used across pages
│       ├── Layout.tsx       # Main nav shell (wraps all authenticated pages)
│       ├── RequireAccount.tsx  # Route guard: redirects to / if no account session
│       ├── Toast.tsx           # Toast notification context + hook
│       ├── AddJobModal.tsx
│       ├── DeleteProfileModal.tsx
│       ├── MarkdownField.tsx
│       ├── TipTapEditor.tsx
│       ├── AssessmentView.tsx
│       ├── TailoringView.tsx
│       └── InterviewPrepView.tsx
├── nginx.conf           # Production nginx config (serves SPA + proxies /api)
├── index.html
├── vite.config.ts
├── tailwind.config.js
├── tsconfig.json
└── Dockerfile
```

## Route tree

```
/                     Login (public)
/verify               VerifyMagicLink (public)

<RequireAccount>       ← redirects to / if no account_session cookie
  /select-profile      ProfilePicker
  /profiles/new        CreateProfile
  /onboarding          Onboarding

  <Layout>             ← nav shell; checks for active profile_session cookie
    /board             KanbanBoard
    /jobs/:id          JobDetail
    /career-base       CareerBase
    /strategy          StrategyLibrary
    /coach             CareerCoach
    /personality       PersonalityTests
    /settings          Settings
    /billing           Billing
    /admin             AdminLayout
      (index)          AdminUsage
      /prompts         AdminPrompts
      /profiles        AdminProfiles
      /settings        AdminSettings
      /health          AdminHealth

* → redirect to /
```

## API calls

All backend calls go through `src/api.ts`. Add new calls there — don't use `fetch` directly in components. This keeps base URL, credentials, and error handling consistent.

```typescript
// Example pattern in api.ts
export async function assessJob(jobId: string): Promise<Job> {
  const res = await fetch(`/api/jobs/${jobId}/assess`, {
    method: 'POST',
    credentials: 'include',
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}
```

## Toast notifications

Use the `useToast` hook from `components/Toast.tsx` to show feedback to users:

```typescript
const { showToast } = useToast()
showToast('Assessment complete', 'success')
showToast('Something went wrong', 'error')
```

## Adding a page

1. Create `src/pages/MyPage.tsx`
2. Add a route in `App.tsx` inside the appropriate auth wrapper (`<RequireAccount>` or `<Layout>`)
3. Add a nav link in `components/Layout.tsx` if it belongs in the main nav
4. Add any API calls to `src/api.ts` and types to `src/types.ts`

## Running locally (without Docker)

```bash
cd frontend
npm install
npm run dev   # Vite dev server on http://localhost:5173
```

The Vite dev server proxies `/api/*` to `http://localhost:8000` (configured in `vite.config.ts`). Run the backend separately on port 8000.
