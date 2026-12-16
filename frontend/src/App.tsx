import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import Landing from './pages/Landing'
import ForCoaches from './pages/ForCoaches'
import ForCompanies from './pages/ForCompanies'
import Login from './pages/Login'
import Privacy from './pages/Privacy'
import Terms from './pages/Terms'
import Contact from './pages/Contact'
import VerifyMagicLink from './pages/VerifyMagicLink'
import SsoDone from './pages/SsoDone'
import OAuthConsent from './pages/OAuthConsent'
import VerifyEmailChange from './pages/VerifyEmailChange'
import CoachInvite from './pages/CoachInvite'
import Home from './pages/Home'
import KanbanBoard from './pages/KanbanBoard'
import JobDetail from './pages/JobDetail'
import OfferDecisionView from './pages/OfferDecisionView'
import PromotionCoachView from './pages/PromotionCoachView'
import NegotiationCoachView from './pages/NegotiationCoachView'
import RoleFitView from './pages/RoleFitView'
import CareerBase from './pages/CareerBase'
import StrategyLibrary from './pages/StrategyLibrary'
import CareerCoach from './pages/CareerCoach'
import CoachConsentGate from './components/CoachConsentGate'
import Settings from './pages/Settings'
import ProfileKnowledge from './pages/ProfileKnowledge'
import Layout from './components/Layout'
import RequireAccount from './components/RequireAccount'
import RedirectIfAuthenticated from './components/RedirectIfAuthenticated'
import { Skeleton } from '@/components/ui/skeleton'

// Eager imports above are pages every authenticated user hits on the main
// paths — lazy-loading those just shifts cost to first navigation without
// saving anything for the typical visit. Public auth pages (Landing, Login,
// VerifyMagicLink) stay eager so the unauthenticated shell renders without
// a loader flash. Layout/RequireAccount are framework chrome.
//
// Lazy below: rarely visited routes (admin tools, onboarding-once, billing,
// help, personality assessments). Splits ~250-300 kB out of the initial
// bundle. The Suspense boundary inside Layout (see Layout.tsx) renders the
// fallback within the chrome so first navigation to /admin, /billing,
// /help shows the nav header rather than a layoutless skeleton flash.
// Onboarding lives outside Layout, so it gets its own boundary below.
const Onboarding = lazy(() => import('./pages/Onboarding'))
const PersonalityAttributions = lazy(() => import('./pages/PersonalityAttributions'))
// P1 session history detail — rarely visited relative to the live coach,
// and it pulls in all four program synthesis renderers; lazy keeps them
// out of the initial bundle for users who never open history.
const CoachSessionView = lazy(() => import('./pages/CoachSessionView'))
// P2 — standing index of the four situational programs.
const ProgramsView = lazy(() => import('./pages/ProgramsView'))
// Coach-side Clients page — only practitioners ever open it.
const Practice = lazy(() => import('./pages/Practice'))
const PracticeClient = lazy(() => import('./pages/PracticeClient'))
const Billing = lazy(() => import('./pages/Billing'))
const Help = lazy(() => import('./pages/Help'))
const AdminShell = lazy(() => import('./pages/admin/AdminShell'))
const AdminUsage = lazy(() => import('./pages/admin/AdminUsage'))
const AdminFunnel = lazy(() => import('./pages/admin/AdminFunnel'))
const AdminPrompts = lazy(() => import('./pages/admin/AdminPrompts'))
const AdminAccounts = lazy(() => import('./pages/admin/AdminAccounts'))
const AdminHealth = lazy(() => import('./pages/admin/AdminHealth'))
const AdminSettings = lazy(() => import('./pages/admin/AdminSettings'))
const AdminInvites = lazy(() => import('./pages/admin/AdminInvites'))
const AdminModelLab = lazy(() => import('./pages/admin/AdminModelLab'))
const AdminLeads = lazy(() => import('./pages/admin/AdminLeads'))
const AdminFeedback = lazy(() => import('./pages/admin/AdminFeedback'))
const AdminModeration = lazy(() => import('./pages/admin/AdminModeration'))
const AdminAnalytics = lazy(() => import('./pages/admin/AdminAnalytics'))
const AdminDemo = lazy(() => import('./pages/admin/AdminDemo'))

function RouteFallback() {
  return (
    <div className="p-6 max-w-5xl mx-auto space-y-4">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-4 w-96" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

export default function App() {
  return (
    // Site-wide password gate disabled 2026-06-18 — invite codes now gate
    // signup (see /admin/invites + the invites_required flag), so the landing
    // page is public. To re-enable: wrap <BrowserRouter> below in <PasswordGate>
    // (kept at components/PasswordGate.tsx) and set VITE_SITE_PASSWORD at build.
    <BrowserRouter>
      <Routes>
        {/* Public, but bounce an already-authenticated user into the app
            instead of showing the marketing / login page (the bare domain
            otherwise reads as "logged out" — see RedirectIfAuthenticated). */}
        <Route element={<RedirectIfAuthenticated />}>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login mode="login" />} />
          <Route path="/signup" element={<Login mode="signup" />} />
        </Route>

        {/* Public, always accessible (marketing, legal, and the magic-link
            handlers — a logged-in user clicking a verify link must still hit
            the token handler, not get redirected away). */}
        <Route path="/for-coaches" element={<ForCoaches />} />
        <Route path="/for-companies" element={<ForCompanies />} />
        <Route path="/verify" element={<VerifyMagicLink />} />
        <Route path="/auth/done" element={<SsoDone />} />
        {/* Connect screen for apps using OAuth (MCP). Handles sign-in itself. */}
        <Route path="/oauth/authorize" element={<OAuthConsent />} />
        <Route path="/verify-email-change" element={<VerifyEmailChange />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/terms" element={<Terms />} />
        <Route path="/contact" element={<Contact />} />
        {/* Landing for the coach-invitation email; redirects signed-in visitors
            to Settings itself, so it sits outside RedirectIfAuthenticated. */}
        <Route path="/coach-invite" element={<CoachInvite />} />

        {/* Requires account session */}
        <Route element={<RequireAccount />}>
          <Route
            path="/onboarding"
            element={
              <Suspense fallback={<RouteFallback />}>
                <Onboarding />
              </Suspense>
            }
          />

          <Route element={<Layout />}>
            <Route path="/home" element={<Home />} />
            <Route path="/board" element={<KanbanBoard />} />
            <Route path="/jobs/:id" element={<JobDetail />} />
            <Route path="/role-fit" element={<RoleFitView />} />
            <Route path="/career-base" element={<CareerBase />} />
            <Route path="/strategy" element={<StrategyLibrary />} />
            {/* GDPR Art. 9(2)(a) — every coach surface sits behind the consent
                gate (migration 0200). Adding a coach route OUTSIDE this wrapper
                is the mistake it exists to prevent; the backend gate in
                api/coach.py is the backstop if one slips through. */}
            <Route element={<CoachConsentGate />}>
              <Route path="/decide-offer" element={<OfferDecisionView />} />
              <Route path="/grow-here" element={<PromotionCoachView />} />
              <Route path="/negotiate-salary" element={<NegotiationCoachView />} />
              <Route path="/coach" element={<CareerCoach />} />
              <Route path="/coach/sessions/:id" element={<CoachSessionView />} />
            </Route>
            <Route path="/programs" element={<ProgramsView />} />
            {/* Assessments live on the Career Base "How you work" tab since
                2026-09-06; the old route stays so bookmarks keep working. */}
            <Route path="/personality" element={<Navigate to="/career-base?tab=how" replace />} />
            {/* Required by the O*NET Tools Developer License: a description of
                our modifications, readily accessible to the end user. */}
            <Route path="/personality/attributions" element={<PersonalityAttributions />} />
            <Route path="/practice" element={<Practice />} />
            <Route path="/practice/clients/:id" element={<PracticeClient />} />
            <Route path="/profile" element={<ProfileKnowledge />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/billing" element={<Billing />} />
            <Route path="/help" element={<Help />} />
          </Route>

          {/* Admin lives outside the user Layout — its own AdminShell sidebar
              renders the chrome. Same auth (RequireAccount), same session,
              but the user navbar is hidden so admin reads as a control plane
              rather than a tab inside the regular app. */}
          <Route path="/admin" element={<AdminShell />}>
            <Route index element={<AdminUsage />} />
            <Route path="funnel" element={<AdminFunnel />} />
            <Route path="prompts" element={<AdminPrompts />} />
            <Route path="accounts" element={<AdminAccounts />} />
            <Route path="invites" element={<AdminInvites />} />
            <Route path="model-lab" element={<AdminModelLab />} />
            <Route path="leads" element={<AdminLeads />} />
            <Route path="settings" element={<AdminSettings />} />
            <Route path="health" element={<AdminHealth />} />
            <Route path="feedback" element={<AdminFeedback />} />
            <Route path="moderation" element={<AdminModeration />} />
            <Route path="analytics" element={<AdminAnalytics />} />
            <Route path="demo" element={<AdminDemo />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
