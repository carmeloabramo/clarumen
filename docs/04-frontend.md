# Frontend

> **Historical context.** Until January 2027 Clarumen also ran as a hosted
> service on Render and Cloudflare Pages, with AWS SES for mail and AWS Bedrock,
> later OpenRouter EU, for the LLM. That setup is retired. Clarumen is now
> self-hosted only: see [32-self-hosting.md](32-self-hosting.md). Passages
> below that describe Render, Cloudflare, Bedrock, SES or a production service
> are kept as a record of how it ran, not as current instructions.

> **Deployment:** the SPA is built and served by **Cloudflare Pages** (project `clarumen`,
> production branch `main`, root `frontend/`, `npm run build` → `dist`), *not* by the API
> service. It reaches the API cross-origin at `api.clarumen.com` via `VITE_API_BASE`, which
> is **baked in at build time** — changing it requires a rebuild, not a redeploy. Pages
> auto-detects the SPA (no `404.html` in the output) and routes unmatched paths to `/`,
> which is what makes `/verify?token=…` resolve. See [`07-deployment.md`](./07-deployment.md).


React 18 SPA. Built with Vite, typed with TypeScript, styled with Tailwind CSS + shadcn/ui. Entry: `frontend/src/main.tsx`.

## Stack

- **React 18** + **React Router v7**
- **Vite 6** build, **TypeScript 5.7** strict mode
- **Tailwind CSS 3.4** with HSL CSS variables for theming
- **shadcn/ui** component primitives (Radix UI under the hood) — copied into `src/components/ui/`, not npm-locked
- **framer-motion 12** for reveals, staggers, layout transitions (sliding nav underline, scroll progress, drawn-path underlines on the marketing landing)
- **Inter** is the sole typeface across product and marketing as of the May 2026 sage redesign (Phase 1.5.s). Fraunces was removed (no `<link>` in `index.html`, no Google Fonts request). The `.font-editorial` / `.editorial-*` / `.roman-numeral` utility classes survive as Inter fallbacks so pre-Round-1 pages (`Landing.tsx`, `marketing/DropCap`, `marketing/MarginalTimeline`) keep rendering until each is rebuilt in its round.
- **lucide-react** icons
- **sonner** for toast notifications
- **next-themes** for light/dark/system theme management
- **TipTap** rich-text editing (`TipTapField` — Strategy Library, Coach synthesis review; replaced @uiw/react-md-editor, docs drift fixed 2026-08-04)
- **react-markdown** read-only markdown renderer for LLM output (coach chat assistant turns, CV preview, strategy/synthesis displays). Wrapped by `MarkdownView` — see "Rendering LLM markdown" below.
- **@dnd-kit** drag-and-drop (Kanban board)
- (No chart library is installed — @tremor/react was documented but never in `package.json`; drift fixed 2026-08-04)

## Directory layout

```
frontend/
├── components.json        # shadcn/ui config (path aliases, baseColor=slate, css vars)
├── src/
│   ├── main.tsx           # React root + ThemeProvider mount
│   ├── App.tsx            # Router and route tree (PasswordGate unwired 2026-06-18 — public)
│   ├── api.ts             # All fetch calls to the backend
│   ├── types.ts           # Shared TypeScript types (Profile, Job, TestKind, etc.)
│   ├── index.css          # Tailwind directives + light/dark CSS variables
│   ├── vite-env.d.ts      # Vite env type declarations
│   ├── content/
│   │   └── marketing.ts   # FEATURES + FAQ used by Landing + Billing
│   ├── lib/
│   │   ├── utils.ts       # cn() helper (clsx + tailwind-merge)
│   │   ├── localFlags.ts  # localStorage helpers (B17 convention — never bare window.localStorage)
│   │   ├── coachErrors.ts # CoachError parsing for chat + synthesis surfaces
│   │   ├── coachStage.ts  # GROW stage helpers (lastAssistantStage)
│   │   ├── coachStream.ts # SSE consumers for coach message + synthesis streams
│   │   ├── cv.ts          # hasMarkdownHeadings + CV markdown helpers
│   │   └── sortJobs.ts    # kanban sort options + comparator (pure, null-sink, stable tiebreak)
│   ├── pages/
│   │   ├── Landing.tsx          # Public marketing page (/)
│   │   ├── Login.tsx            # Dual-mode (login | signup), magic-link request
│   │   ├── VerifyMagicLink.tsx
│   │   ├── Onboarding.tsx       # Optimizer/Searcher classification
│   │   ├── Home.tsx             # Coach-led landing (coach hero + progress strip + "This week" collapsible)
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
│   │       ├── AdminPrompts.tsx     # master-detail: kind list (left) + editor/versioning + "where this prompt is used" panel (registry meta + 30d stats)
│   │       ├── AdminAccounts.tsx   # was AdminProfiles (Phase 1.8 collapse)
│   │       ├── AdminHealth.tsx     # grouped ops metrics (connectivity / queue+worker / LLM 24h / spend / usage / safety), color tiers + budget bar, 15s auto-refresh
│   │       ├── AdminModeration.tsx # 4 flag sources as cards; per-card safe/unsafe verdict → moderation_labels (guardrail feedback); show-resolved toggle
│   │       ├── AdminFeedback.tsx
│   │       ├── AdminAnalytics.tsx
│   │       └── AdminSettings.tsx
│   └── components/
│       ├── Layout.tsx              # Nav shell, theme toggle, user dropdown, Sonner Toaster
│       ├── ThemeProvider.tsx       # next-themes wrapper
│       ├── ThemeToggle.tsx         # Light/Dark/System dropdown
│       ├── PasswordGate.tsx        # Pre-launch access gate (disabled 2026-06-18; kept for re-enable)
│       ├── RequireAccount.tsx      # Route guard
│       ├── AddJobModal.tsx         # shadcn Dialog
│       ├── DeleteAccountModal.tsx  # shadcn Dialog (was DeleteProfileModal)
│       ├── RoleEditModal.tsx       # CareerBase role add/edit (Phase 1.7 Phase A)
│       ├── FloatingCoach.tsx       # collapsible coach sheet on CareerBase
│       ├── CoachChat.tsx           # slim chat component used by FloatingCoach
│       ├── CoachMessageList.tsx    # shared chat bubbles (CareerCoach + CoachChat), compact prop
│       ├── CoachErrorBanner.tsx    # shared coach error banner (was duplicated in both)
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
├── nginx.conf          # LEGACY — the retired NAS `web` image. Production is
│                       # Cloudflare Pages, which serves dist/ directly.
├── index.html
├── vite.config.ts         # @ alias → ./src
├── tailwind.config.js     # darkMode: 'class', brand sage palette (50→950) + shadcn HSL tokens
├── tsconfig.json          # paths: @/* → src/*
└── Dockerfile          # LEGACY — NAS-era image; no longer built (build-images.yml removed 2026-12-07)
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
    /home              Home (coach-led landing — coach hero + single progress strip + "This week" collapsible)
    /board             KanbanBoard
    /jobs/:id          JobDetail
    /career-base       CareerBase
    /strategy          StrategyLibrary
    /coach             CareerCoach          (pre-session screen also hosts the four program cards)
    /programs          ProgramsView         (full index; reached from the Coach page, not the rail)
    /personality       → redirect to /career-base?tab=how (assessments are the Career Base
                       "How you work" tab since 2026-09-06; PersonalityTests body is embedded there)
    /personality/attributions  PersonalityAttributions (O*NET modifications notice)
    /settings          Settings
    /billing           Billing
    /decide-offer      OfferDecisionView   (situational: multi-offer banner on Board)
    /grow-here         PromotionCoachView  (situational: promotion nudge on Career Base)
    /negotiate-salary  NegotiationCoachView (situational: Negotiate button on offer-status JobDetail)
    /role-fit          RoleFitView         (situational: "Discuss with coach" on a job assessment)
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

CSS variables in `src/index.css` define both light and dark palettes (`:root` and `.dark`). Tailwind config maps semantic colour names (`background`, `foreground`, `primary`, `secondary`, `muted`, `accent`, `destructive`, `border`, `card`, `popover`, `ok`, `attention`, `faint`) to `hsl(var(--token))`. Brand sage lives at `--primary` (`150 26% 33%` light, `148 20% 63%` dark — deepened in light for AA at small sizes, lifted in dark for AA on the dark canvas).

`ThemeProvider` (wraps `<App />` in `main.tsx`) is a thin shell over `next-themes` with `attribute="class"`, `defaultTheme="system"`, `enableSystem`. The toggle is `<ThemeToggle />` mounted in the Layout header.

To use the theme in a component:
```tsx
import { useTheme } from 'next-themes'
const { resolvedTheme } = useTheme()  // 'light' | 'dark'
```

For non-shadcn third-party components that need explicit theme attributes (MDEditor's `data-color-mode`), read `resolvedTheme` and pass it through.

## Design system

**One register, calm system — with hierarchy (v2, Aug 2026).** The May 2026 sage redesign collapsed the two-register split into a single Inter-only system; the Aug 2026 revision (approved via the redesign mock, see the 2026-08-04 visual assessment) keeps every brand decision — sage, Inter, calm > exciting, reassuring > urgent, no countdown timers/streaks/shimmer/confetti — and switches structure back on. v1's failure mode: all depth mechanisms below the perceptual floor simultaneously (card 1.04:1 vs canvas, 1.16:1 hairlines, 4%-alpha shadows), zero bold, 67% of type at 12–14px, 62% of text muted. v2 principle: **calm quiets everything except the structure.** References unchanged: Linear (which itself raised text contrast and cut separators in its latest refresh), Things 3, Stripe Dashboard, Apple Health.

**Tokens (in `src/index.css`):**

- Light mode: warm stone canvas `--background: 45 16% 92%` (form fields use `bg-card` + `--input` 74% L so they read against the canvas) with cards at pure white — this one-step canvas/card separation is the depth mechanism; real paired shadows (`--shadow-xs` = contact + ambient, no longer 4% alpha); sage deepened to `--primary: 150 26% 33%` (≈ `#3f6b54`, AA at small text sizes); `--muted-foreground: 30 6% 34%` (~5.9:1); `--faint: 34 6% 51%` for captions/timestamps ONLY (the one sanctioned sub-AA tier — never for content someone must read); `--radius: 0.75rem`.
- Status vocabulary: `--ok` (+`-tint`), `--attention` (+`-tint`), `--destructive` (+`-tint`) — ok = progress/done, attention = needs a look, destructive = risk. Chips are DEFAULT-on-tint. Color means status; sage means action — never both jobs from one hue.
- Dark mode: canvas `26 8% 8%`, card `26 9% 12%`, borders visible (`38 11% 21%`); depth is **border-carried by design** — the elevation tokens become a 1px surface ring + soft ambient, because a black shadow on a dark card over a darker canvas is invisible (v1's exact failure). Sage lifts to `148 20% 63%`.
- Type scale: Tailwind `text-sm` = **15px** (body), `text-xs` = **13px** (metadata) — redefined in `tailwind.config.js` so all existing call sites ride the new scale. Heading tiers are the `.t-display` (42/700) / `.t-title` (30/600) / `.t-cardhead` (21/600) / `.t-section` (17/600) utilities. `.eyebrow` (11px uppercase) has exactly one job: meta/date lines — never section headings.
- Tailwind `brand.50→950` is the sage scale. Use `brand-*` only for one-off accents; primary actions go through `bg-primary` / `text-primary`.
- Surface helpers: `--hairline` for table rules and quiet inner dividers; `--border` for outlines and section dividers; `--border-strong` for strong separators. Never use raw HSL values in components.
- Text de-emphasis rule: `text-muted-foreground` is the only secondary text colour; `text-faint` the only caption colour. **Alpha modifiers on text colours are banned** (`text-muted-foreground/70` etc. composited to 1.7–3.4:1 in v1 — all removed 2026-08-04).

**Utilities (in `src/index.css`):**

- `.text-display` — display tracking + balance + Inter ss01/cv11 features.
- `.font-editorial`, `.editorial-headline`, `.editorial-display`, `.editorial-body`, `.editorial-italic`, `.roman-numeral` — kept as **Inter fallbacks** (no Fraunces, no variation-settings). Existing references in `Landing.tsx` + `marketing/DropCap` + `marketing/MarginalTimeline` render degraded but readable until the Landing rebuild round.
- `.paper`, `.paper-grain`, `.ornament` — Inter / no-grain no-ops, kept to avoid bare-class warnings until consumers are rewritten.
- `.hairline`, `.bg-grid-faint`.
- `@keyframes calm-pulse` — 2.2s opacity 1.0↔0.55 ease — used by `Skeleton` instead of the old shimmer gradient (design brief: no shimmer).
- Global `@media (prefers-reduced-motion: reduce)` strips animation/transition durations to 0.001ms.

**Primitive layout (under `src/components/`):**

- ~~`motion/index.tsx`~~ — **removed in the Landing rebuild** (docs drift fixed 2026-08-04). Stagger variants are currently declared inline where used (`Home.tsx`, `Help.tsx`, `PersonalityTests.tsx`) — re-extraction is fair game if a fourth consumer appears.
- `marketing/` — landing-only, current contents: `MarketingFooter`, `MarketingHeader`, `PlanCard`, `RequestAccessForm`, `SegmentPage`, `WaitlistForm`, plus `bold.ts` (the shared "Bold signature" vocabulary: container, eyebrow, display heading, the two pill calls). Since 2026-09-06 the three public pages (`/`, `/for-coaches`, `/for-companies`) share one dark header and footer and the marketing tokens `--marketing-dark` / `--marketing-dark-2` / `--marketing-cream` / `--marketing-mint` (Tailwind `bg-marketing-dark` etc.) — **marketing only; nothing in the app reads them**. `PlanCard` and `WaitlistForm` take a `tone="dark"` for the dark sheets; `PlanCard` also takes `ctaLabel` / `ctaTarget="#waitlist"` so the landing's cards read "Join the waitlist" while Billing keeps its checkout CTA. Per-route `<title>` / description / Open Graph come from `hooks/useDocumentMeta.ts` (no head-manager dependency; restores on unmount). The landing emits FAQPage JSON-LD from the FAQ items. (The previously-documented `<Section>/<Eyebrow>/<DisplayHeading>/…` family never survived the Landing rebuild — drift fixed 2026-08-04.)
- `app/` — product-only: `<PageContainer>`, `<PageHeader>`, `<SectionCard>`, `<EmptyState>`. New pages should start with `<PageContainer>` + `<PageHeader>` for consistent rhythm.

**Layout shell.** `src/components/Layout.tsx` is a left rail on desktop (a `Sheet` drawer behind a top bar on mobile), not the earlier top-tab header this paragraph used to describe. Since 2026-09-06 the rail is grouped as the loop the product walks: **Today · Your Career · Your direction · Applications** (`NAV`), then **Talk to Coach** as the one filled control (`CoachRailLink`, `bg-primary`, flips to the accent tint when any `/coach` route is active — the rail never shows two filled items), then the quiet bottom group (Help · Settings · Billing · Feedback · Admin for admins). Assessments and Programs left the rail: assessments are the Career Base "How you work" tab (`PersonalityTestsBody embedded`), programs are cards on the Coach page (`ProgramCardsSection`), and both old routes still resolve. Structure taken from the Claude Design "Clarumen Journey v3" canvas; **palette, type and the light rail are unchanged by decision** (see the 2026-09-06 ADR). Subscription alert bar is wrapped in `<AnimatePresence>` (height-collapse on dismiss). Route transitions are intentionally NOT wrapped in `<AnimatePresence>` — would remount streaming routes like `CareerCoach`.

**Text width.** Cap long-form copy at a readable measure with `max-w-prose` (~65ch) only in narrow or secondary contexts. Don't cap text that fills a **full-width content card** whose sibling cards span edge to edge — the empty right gutter reads as a layout bug, not as deliberate typography. (Fixed 2026-06-08: the assessment rationale `<p>` in `AssessmentView.tsx` carried `max-w-prose` while its matches/gaps siblings spanned the full row, so it looked truncated. The short tier line in the same view keeps `max-w-prose` — there the cap is invisible.)

**Auto-first config, power mode behind a disclosure (2026-06-17).** The two CV flows share one interaction model: the app picks sensible defaults, and per-item control hides behind a collapsed disclosure for power users. `TailoringView.tsx` (role placements default to "Auto") established it; `StrategyLibrary.tsx`'s Master CV tab now matches — roles + achievements auto-select by default, with the editor, target audience, and positioning override folded into a collapsed "Configuration" panel (chevron button + count/summary line). Two implementation rules learned here: (1) express the default as a *derived* value (`effectiveRoleSelection` / `effectiveAchievementIds`), not a `useEffect` that pre-fills state — pre-filling races sibling fetches and double-fires; an empty stored list renders as "all selected" and the first manual untick promotes it to an explicit list. (2) The "is this a fresh/auto slot" flag is derived from persisted fields that the save itself flips, so Save/Compose must re-sync the local draft from the server response or the panel reads "0 selected" until a remount.

**Bundle behaviour.** Framer Motion (~42 KB gz) is currently in the main chunk. Landing is the only heavy consumer; lazy-loading the Landing route would push FM into its own chunk and shrink the authenticated app bundle. Tracked in Phase 6 polish.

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

## Forms

**Month-precision dates.** CV-style dates (employment, education, credentials, volunteering,
patents) are month+year, not exact days. Use `<input type="month">` — **not** `type="date"`.
`type="date"` only yields a value once day-month-year are all filled, so a month+year entry
produces `null` and silently fails to save (the bug presents as "doesn't save" and survives a
backend round-trip review that only tests full dates). The pattern, established in
`BackgroundSections.tsx`:

- State holds `"YYYY-MM"`; init from the stored ISO via `isoToMonth(iso)` (guarded slice to 7 chars).
- On save, normalize to the 1st of the month with `monthToIso(m)` → `"YYYY-MM-01"` (the backend `Date` column stores it full; the day is never surfaced).
- Display via `fmtMonth(iso)` — builds the `Date` from **numeric parts** (`new Date(y, m-1, 1)`), never `new Date("YYYY-MM-01")`, which parses as UTC and shifts back a day in negative-offset timezones.

## Rendering LLM markdown

Anthropic-generated content (coach turns, synthesis output, CV body, strategy artefacts) reaches the frontend as Markdown. **Never** render it as `{value}` inside a plain div — React escapes the string and `**bold**`, lists, and headings show up as literal characters (the bug fixed in the 2026-06-01 coach-markdown ADR in `docs/13-decisions.md`).

Use the shared wrapper `MarkdownView` (`src/components/MarkdownView.tsx`) — a 15-LOC `react-markdown` + Tailwind `prose dark:prose-invert` shell. The `prose` plugin (`@tailwindcss/typography`) does the heavy lifting; the wrapper just centralises the class string so every LLM-output surface stays consistent across light/dark.

Patterns:

- **Default**: `<MarkdownView value={text} />` for full-width surfaces (CV preview, synthesis artefact, strategy block).
- **Compact (chat bubbles, side panels)**: pass `className="prose-sm [&>*:first-child]:mt-0 [&>*:last-child]:mb-0"`. The arbitrary variants trim the default prose paragraph margins that would otherwise leak past the bubble's `px-3 py-2` padding and double-pad the top/bottom.
- **Plain-text bubbles (user-typed input)**: keep `whitespace-pre-wrap` + raw `{value}`. Don't run user input through `MarkdownView` — the `prose` colour set is calibrated against `bg-background` and looks wrong on coloured pills like `bg-primary`, and users almost never intend the asterisks they type to render as bold.
- **Theme**: handled automatically by `dark:prose-invert` inside `MarkdownView`. No `useTheme()` plumbing needed.
- **Streaming**: `react-markdown` re-parses on every delta. A half-emitted `**` momentarily renders as two asterisks until the closing pair arrives — acceptable, matches Claude.ai / ChatGPT behaviour. Don't memoise prematurely.
- **XSS**: `react-markdown` v10 escapes raw HTML by default (no `rehype-raw`). Safe to feed it untrusted LLM output without additional sanitisation.
- **GFM extras**: no `remark-gfm` today (no tables/strikethrough/task-list in any current prompt). Add if a prompt rewrite needs it.
- **Reference implementations**: `CoachMessageList.tsx` (chat bubbles for BOTH coach surfaces since the 2026-06-06 consolidation — assistant turns through `MarkdownView`, user turns raw with `whitespace-pre-wrap`; the /coach page and the embedded `CoachChat` no longer have their own bubble code). Note that `CvPreview.tsx` does **not** use `MarkdownView` — it wraps `<ReactMarkdown>` directly inside a `.cv-preview`-scoped paper sheet (CSS in `src/index.css`, mirroring the PDF template) and intentionally stays light-mode-only because a CV is always rendered on white. If you ever need both `MarkdownView`'s prose theming and CV-style fidelity, look at `CvPreview.tsx`'s pattern for the bespoke escape hatch — don't try to bend `MarkdownView` into doing both.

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

**No app-wide `TooltipProvider`.** Radix tooltips need a `TooltipProvider` ancestor, but there isn't one at the app root — `sidebar.tsx` wraps its own. Any new tooltip must therefore bring its own provider: `AssessmentView` and the `JobDetail` overview each wrap the score-explanation tooltip in a local `<TooltipProvider delayDuration={150}>`. A missing provider throws at runtime, not build time, so it won't be caught by `tsc`.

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
| `VITE_SITE_PASSWORD` | Pre-launch password screen (`PasswordGate`). **Currently inactive** — `<PasswordGate>` was unwired from `App.tsx` on 2026-06-18 (invite codes gate signup now), so this var is ignored even if set. Re-enable by re-wrapping `<BrowserRouter>` in `<PasswordGate>`. |
