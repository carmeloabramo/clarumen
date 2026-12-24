import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import { Skeleton } from '@/components/ui/skeleton'
import {
  LogOut,
  AlertTriangle,
  MessageSquare,
  Shield,
  Menu,
  CircleHelp,
  Home,
  MessageCircle,
  Briefcase,
  KanbanSquare,
  Compass,
  Settings as SettingsIcon,
  UserRound,
  CreditCard,
  Users,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import CrescentA from '@/components/CrescentA'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
  SheetClose,
} from '@/components/ui/sheet'
import { Separator } from '@/components/ui/separator'
import { Toaster } from '@/components/ui/sonner'
import FeedbackDialog from './FeedbackDialog'
import DemoBanner from './DemoBanner'
import NameGate, { needsName } from './NameGate'
import { ThemeToggle } from './ThemeToggle'
import { cn } from '@/lib/utils'
import { motion, AnimatePresence } from 'framer-motion'
import type { LucideIcon } from 'lucide-react'

type AccountCtx = { account?: { id: string; email: string } }

/** The four rooms, in loop order (2026-09-06 restructure, plan Step 0):
 * Today → Your Career → Your direction → Applications. The coach is not a
 * room but the companion — it renders as a filled control at the foot of
 * this group (`CoachRailLink`). Assessments moved into Your Career as the
 * "How you work" tab; Programs moved onto the Coach page as cards. Routes
 * are unchanged, so old bookmarks keep working. Icons match Help.tsx's
 * per-surface choices so the vocabulary stays consistent. */
const NAV: Array<{ to: string; labelKey: 'layout.nav.home' | 'layout.nav.careerBase' | 'layout.nav.strategy' | 'layout.nav.board'; Icon: LucideIcon }> = [
  { to: '/home', labelKey: 'layout.nav.home', Icon: Home },
  { to: '/career-base', labelKey: 'layout.nav.careerBase', Icon: Briefcase },
  { to: '/strategy', labelKey: 'layout.nav.strategy', Icon: Compass },
  { to: '/board', labelKey: 'layout.nav.board', Icon: KanbanSquare },
]

/**
 * App shell (Aug 2026 redesign, slice B): md+ renders a 240px sidebar rail
 * with the content column beside it — the contained-work-surface layout the
 * marketing product preview always promised. Below md a slim top bar keeps
 * the existing Sheet drawer unchanged.
 *
 * `--topbar-h` is the one layout contract pages may depend on: 57px below
 * md (slim bar + hairline), 0 at md+ (no top bar). CareerCoach's chat
 * height math consumes it.
 */
const TITLE_KEYS: Array<[string, 'layout.nav.home' | 'layout.nav.board' | 'layout.nav.careerBase' | 'layout.nav.strategy' | 'layout.nav.coach' | 'layout.nav.practice' | 'layout.settings' | 'layout.billing' | 'layout.help' | 'layout.profile']> = [
  ['/home', 'layout.nav.home'],
  ['/board', 'layout.nav.board'],
  ['/jobs', 'layout.nav.board'],
  ['/career-base', 'layout.nav.careerBase'],
  ['/strategy', 'layout.nav.strategy'],
  ['/coach', 'layout.nav.coach'],
  ['/practice', 'layout.nav.practice'],
  ['/profile', 'layout.profile'],
  ['/settings', 'layout.settings'],
  ['/billing', 'layout.billing'],
  ['/help', 'layout.help'],
]

export default function Layout() {
  const nav = useNavigate()
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const titleKey = TITLE_KEYS.find(([p]) => pathname === p || pathname.startsWith(`${p}/`))?.[1]
  const pageTitle = titleKey ? `${t(titleKey)} — Clarumen` : 'Clarumen'
  useEffect(() => {
    document.title = pageTitle
  }, [pageTitle])
  const ctx = useOutletContext<AccountCtx>() ?? {}
  const [me, setMe] = useState<Account | null>(null)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [feedbackKind, setFeedbackKind] = useState<'bug' | undefined>()
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setMe).catch(() => null)
  }, [])

  const logout = async () => {
    // Leave even if the request fails: the server clears the cookie when it
    // can, and staying on a page that looks signed in is worse.
    try {
      await api.post('/auth/logout')
    } catch {
      /* ignore */
    }
    nav('/login', { replace: true })
  }

  const showAlert = !!me && me.subscription_status !== 'active'

  return (
    <div
      className={cn(
        'min-h-full flex flex-col bg-background text-foreground',
        // --demo-h is the sticky demo banner (2.5rem); it shifts every sticky
        // surface below it and is added to --topbar-h for height-math pages.
        me?.is_demo
          ? '[--demo-h:2.5rem] [--topbar-h:97px] md:[--topbar-h:40px]'
          : '[--demo-h:0px] [--topbar-h:57px] md:[--topbar-h:0px]',
      )}
    >
      {me?.is_demo && <DemoBanner />}
      <AnimatePresence initial={false}>
        {showAlert && (
          <motion.div
            key="sub-alert"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className="overflow-hidden border-b border-attention/40 bg-attention-tint"
          >
            <div className="mx-auto max-w-6xl px-4 md:px-6 h-9 flex items-center justify-between gap-3 text-xs md:text-sm text-foreground/85">
              <div className="flex items-center gap-2 min-w-0">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{t('layout.subscriptionInactive')}</span>
              </div>
              <Link
                to="/billing"
                className="shrink-0 underline underline-offset-2 hover:opacity-80"
              >
                {t('common.learnMore')}
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Mobile top bar (<md): logo + hamburger; the Sheet is unchanged ── */}
      <header className="md:hidden sticky top-[var(--demo-h)] z-30 border-b border-border bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
        <div className="px-3 h-14 flex items-center justify-between">
          <Link
            to="/home"
            className="inline-flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground"
          >
            <CrescentA size={20} />
            Clarumen
          </Link>
          <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('layout.openMenu')}
                className="text-muted-foreground hover:text-foreground"
              >
                <Menu className="h-5 w-5" />
              </Button>
            </SheetTrigger>
            <SheetContent side="right" className="w-72 flex flex-col gap-0 p-0 border-l-border">
              <SheetHeader className="px-5 py-5 border-b border-border text-left">
                <SheetTitle className="text-sm font-medium tracking-tight">
                  {me?.name ?? 'Clarumen'}
                </SheetTitle>
              </SheetHeader>
              <nav className="flex flex-col px-3 py-4 gap-0.5 text-[15px]">
                {NAV.map(({ to, labelKey }) => (
                  <MobileNavLink key={to} to={to}>{t(labelKey)}</MobileNavLink>
                ))}
                {me?.is_practitioner && (
                  <MobileNavLink to="/practice">{t('layout.nav.practice')}</MobileNavLink>
                )}
                <SheetClose asChild>
                  <CoachRailLink label={t('layout.nav.coach')} className="mt-2" />
                </SheetClose>
              </nav>
              <Separator className="bg-border" />
              <div className="mt-auto px-3 py-4 flex flex-col gap-0.5 text-sm">
                <MobileNavLink to="/profile">{t('layout.profile')}</MobileNavLink>
                <MobileNavLink to="/settings">{t('layout.settings')}</MobileNavLink>
                <MobileNavLink to="/help">{t('layout.help')}</MobileNavLink>
                <MobileNavLink to="/billing">{t('layout.billing')}</MobileNavLink>
                <SheetClose asChild>
                  <button
                    type="button"
                    onClick={() => setFeedbackOpen(true)}
                    className="flex items-center gap-2 px-3 py-2.5 rounded-md text-left text-muted-foreground hover:text-foreground hover:bg-accent"
                  >
                    <MessageSquare className="h-4 w-4" />
                    {t('layout.sendFeedback')}
                  </button>
                </SheetClose>
                {me?.is_admin && (
                  <MobileNavLink to="/admin">
                    <Shield className="mr-2 h-4 w-4 inline" />
                    {t('layout.adminMenu')}
                  </MobileNavLink>
                )}
                <SheetClose asChild>
                  <button
                    type="button"
                    onClick={() => void logout()}
                    className="flex items-center gap-2 px-3 py-2.5 rounded-md text-left text-muted-foreground hover:text-foreground hover:bg-accent"
                  >
                    <LogOut className="h-4 w-4" />
                    {t('layout.signOut')}
                  </button>
                </SheetClose>
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </header>

      {/* ── md+: sidebar rail + content column ─────────────────────────── */}
      <div className="flex-1 flex min-h-0">
        <aside className="hidden md:flex w-60 shrink-0 flex-col gap-0.5 px-4 py-6 border-r border-border sticky top-[var(--demo-h)] h-[calc(100dvh-var(--demo-h))] overflow-y-auto">
          <Link
            to="/home"
            className="inline-flex items-center gap-2.5 px-2.5 pb-6 text-[15px] font-semibold tracking-tight text-foreground"
          >
            <CrescentA size={22} />
            Clarumen
          </Link>
          {NAV.map(({ to, labelKey, Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-sm transition-colors',
                  isActive
                    ? 'bg-accent text-accent-foreground font-semibold'
                    : 'text-muted-foreground font-medium hover:text-foreground hover:bg-secondary',
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              {t(labelKey)}
            </NavLink>
          ))}
          {/* Coach-side workspace: only for accounts an admin flagged as
              practitioners. Deliberately NOT called "Coach" — that is the AI. */}
          {me?.is_practitioner && (
            <NavLink
              to="/practice"
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-sm transition-colors',
                  isActive
                    ? 'bg-accent text-accent-foreground font-semibold'
                    : 'text-muted-foreground font-medium hover:text-foreground hover:bg-secondary',
                )
              }
            >
              <Users className="h-4 w-4 shrink-0" aria-hidden />
              {t('layout.nav.practice')}
            </NavLink>
          )}
          <CoachRailLink label={t('layout.nav.coach')} className="mt-3" />

          <div className="flex-1" />

          {/* Quiet bottom group — secondary destinations + session controls */}
          <nav className="flex flex-col gap-0.5 text-sm">
            <RailLink to="/help" Icon={CircleHelp}>{t('layout.help')}</RailLink>
            <RailLink to="/profile" Icon={UserRound}>{t('layout.profile')}</RailLink>
            <RailLink to="/settings" Icon={SettingsIcon}>{t('layout.settings')}</RailLink>
            <RailLink to="/billing" Icon={CreditCard}>{t('layout.billing')}</RailLink>
            {me?.is_admin && (
              <RailLink to="/admin" Icon={Shield}>{t('layout.adminMenu')}</RailLink>
            )}
            <button
              type="button"
              onClick={() => setFeedbackOpen(true)}
              className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-left text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors"
            >
              <MessageSquare className="h-4 w-4 shrink-0" aria-hidden />
              {t('layout.feedback')}
            </button>
          </nav>

          <Separator className="my-3 bg-border" />
          <div className="flex items-center justify-between gap-2 px-1">
            <div className="min-w-0">
              <p className="text-xs font-medium text-foreground truncate">{me?.name}</p>
              <button
                type="button"
                onClick={() => void logout()}
                className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1"
              >
                <LogOut className="h-3 w-3" aria-hidden />
                {t('layout.signOut')}
              </button>
            </div>
            <ThemeToggle />
          </div>
        </aside>

        <main className="flex-1 min-w-0 overflow-auto">
          <Suspense fallback={<LayoutContentFallback />}>
            <Outlet context={ctx} />
          </Suspense>
        </main>
      </div>

      <FeedbackDialog
        open={feedbackOpen}
        onOpenChange={(open) => {
          setFeedbackOpen(open)
          if (!open) setFeedbackKind(undefined)
        }}
        initialKind={feedbackKind}
        defaultEmail={ctx.account?.email}
      />

      {me && needsName(me) && <NameGate account={me} onSaved={setMe} />}

      <Toaster />
    </div>
  )
}

function LayoutContentFallback() {
  return (
    <div className="p-6 max-w-5xl mx-auto space-y-4">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-4 w-96" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

/** The coach companion: a tinted, outlined sage link so it stays findable
 * without competing with the FloatingCoach pill (Your Career) or the active
 * nav tint. Filled only while on a /coach route. */
function CoachRailLink({ label, className }: { label: string; className?: string }) {
  return (
    <NavLink
      to="/coach"
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2.5 px-3 min-h-11 rounded-lg text-sm font-semibold transition-colors',
          isActive
            ? 'bg-primary text-primary-foreground'
            : 'border border-primary/40 text-primary bg-primary/5 hover:bg-primary/10',
          className,
        )
      }
    >
      <MessageCircle className="h-4 w-4 shrink-0" aria-hidden />
      {label}
    </NavLink>
  )
}

function RailLink({
  to,
  Icon,
  children,
}: {
  to: string
  Icon: LucideIcon
  children: React.ReactNode
}) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg transition-colors',
          isActive
            ? 'bg-accent text-accent-foreground font-semibold'
            : 'text-muted-foreground hover:text-foreground hover:bg-secondary',
        )
      }
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden />
      {children}
    </NavLink>
  )
}

function MobileNavLink({
  to,
  children,
}: {
  to: string
  children: React.ReactNode
}) {
  return (
    <SheetClose asChild>
      <NavLink
        to={to}
        className={({ isActive }) =>
          cn(
            'px-3 py-2.5 rounded-md transition-colors',
            isActive
              ? 'bg-accent text-foreground font-medium'
              : 'text-muted-foreground hover:text-foreground hover:bg-accent'
          )
        }
      >
        {children}
      </NavLink>
    </SheetClose>
  )
}
