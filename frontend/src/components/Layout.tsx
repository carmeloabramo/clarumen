import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { Skeleton } from '@/components/ui/skeleton'
import { LogOut, AlertTriangle, MessageSquare, Shield, User, Menu, CircleHelp } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import CrescentA from '@/components/CrescentA'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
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
import PreviewBanner from './PreviewBanner'
import { ThemeToggle } from './ThemeToggle'
import { cn } from '@/lib/utils'
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion'

type AccountCtx = { account?: { id: string; email: string } }

export default function Layout() {
  const nav = useNavigate()
  const { t } = useTranslation()
  const ctx = useOutletContext<AccountCtx>() ?? {}
  const [me, setMe] = useState<Account | null>(null)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [feedbackKind, setFeedbackKind] = useState<'bug' | undefined>()
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setMe).catch(() => null)
  }, [])

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  const showAlert = !!me && me.subscription_status !== 'active'

  return (
    <div className="min-h-full flex flex-col bg-background text-foreground">
      <PreviewBanner
        onReportBug={() => {
          setFeedbackKind('bug')
          setFeedbackOpen(true)
        }}
      />
      <AnimatePresence initial={false}>
        {showAlert && (
          <motion.div
            key="sub-alert"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className="overflow-hidden border-b border-attention/40 bg-attention/10"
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

      <header className="sticky top-0 z-30 border-b border-hairline bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/60">
        <div className="mx-auto max-w-6xl px-3 sm:px-6 h-14 flex items-center gap-3 sm:gap-6">
          <Link
            to="/home"
            className="inline-flex items-center gap-2 text-[15px] font-medium tracking-tight text-foreground"
          >
            <CrescentA size={20} />
            Clarumen
          </Link>
          {/* Coach-first order: the coaching surface is the product's
              differentiator, so it leads. Today (home) → Coach → the material
              the coach works from (Your Career, Strategy) → execution
              (Applications, Assessments). */}
          <nav className="hidden md:flex items-center gap-0 text-sm">
            <NavTab to="/home">{t('layout.nav.home')}</NavTab>
            <NavTab to="/coach">{t('layout.nav.coach')}</NavTab>
            <NavTab to="/career-base">{t('layout.nav.careerBase')}</NavTab>
            <NavTab to="/strategy">{t('layout.nav.strategy')}</NavTab>
            <NavTab to="/board">{t('layout.nav.board')}</NavTab>
            <NavTab to="/personality">{t('layout.nav.personality')}</NavTab>
          </nav>
          <div className="ml-auto flex items-center gap-1.5">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setFeedbackOpen(true)}
              aria-label={t('layout.sendFeedback')}
              className="hidden md:inline-flex text-muted-foreground hover:text-foreground"
            >
              <MessageSquare className="mr-2 h-4 w-4" />
              {t('layout.feedback')}
            </Button>
            {/* Help gets a persistent header affordance with a visible text label
                so first-time users can find orientation without hunting icons. */}
            <Button
              asChild
              variant="ghost"
              size="sm"
              className="hidden md:inline-flex text-muted-foreground hover:text-foreground"
            >
              <Link to="/help">
                <CircleHelp className="mr-2 h-4 w-4" />
                {t('layout.help')}
              </Link>
            </Button>
            <ThemeToggle />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('layout.accountMenu')}
                  className="hidden md:inline-flex text-muted-foreground hover:text-foreground"
                >
                  <User className="h-4 w-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56 border-hairline shadow-md">
                {me && (
                  <>
                    <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
                      {me.name}
                    </DropdownMenuLabel>
                    <DropdownMenuSeparator className="bg-hairline" />
                  </>
                )}
                <DropdownMenuItem asChild>
                  <Link to="/settings">{t('layout.settings')}</Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/help">{t('layout.help')}</Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/billing">{t('layout.billing')}</Link>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setFeedbackOpen(true)}>
                  <MessageSquare className="mr-2 h-4 w-4" />
                  {t('layout.sendFeedback')}
                </DropdownMenuItem>
                {me?.is_admin && (
                  <>
                    <DropdownMenuSeparator className="bg-hairline" />
                    <DropdownMenuItem asChild>
                      <Link to="/admin">
                        <Shield className="mr-2 h-4 w-4" />
                        {t('layout.adminMenu')}
                      </Link>
                    </DropdownMenuItem>
                  </>
                )}
                <DropdownMenuSeparator className="bg-hairline" />
                <DropdownMenuItem onClick={logout}>
                  <LogOut className="mr-2 h-4 w-4" />
                  {t('layout.signOut')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
              <SheetTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('layout.openMenu')}
                  className="md:hidden text-muted-foreground hover:text-foreground"
                >
                  <Menu className="h-5 w-5" />
                </Button>
              </SheetTrigger>
              <SheetContent side="right" className="w-72 flex flex-col gap-0 p-0 border-l-hairline">
                <SheetHeader className="px-5 py-5 border-b border-hairline text-left">
                  <SheetTitle className="text-sm font-medium tracking-tight">
                    {me?.name ?? 'Clarumen'}
                  </SheetTitle>
                </SheetHeader>
                <nav className="flex flex-col px-3 py-4 gap-0.5 text-[15px]">
                  <MobileNavLink to="/home">{t('layout.nav.home')}</MobileNavLink>
                  <MobileNavLink to="/coach">{t('layout.nav.coach')}</MobileNavLink>
                  <MobileNavLink to="/career-base">{t('layout.nav.careerBase')}</MobileNavLink>
                  <MobileNavLink to="/strategy">{t('layout.nav.strategy')}</MobileNavLink>
                  <MobileNavLink to="/board">{t('layout.nav.board')}</MobileNavLink>
                  <MobileNavLink to="/personality">{t('layout.nav.personality')}</MobileNavLink>
                </nav>
                <Separator className="bg-hairline" />
                <div className="mt-auto px-3 py-4 flex flex-col gap-0.5 text-sm">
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
        </div>
      </header>
      <main className="flex-1 overflow-auto">
        <Suspense fallback={<LayoutContentFallback />}>
          <Outlet context={ctx} />
        </Suspense>
      </main>

      <FeedbackDialog
        open={feedbackOpen}
        onOpenChange={(open) => {
          setFeedbackOpen(open)
          if (!open) setFeedbackKind(undefined)
        }}
        initialKind={feedbackKind}
        defaultEmail={ctx.account?.email}
      />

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

function NavTab({ to, children }: { to: string; children: React.ReactNode }) {
  const reduce = useReducedMotion()
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'relative px-3 py-4 -my-px transition-colors',
          isActive
            ? 'text-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground'
        )
      }
    >
      {({ isActive }) => (
        <>
          <span className="relative z-10">{children}</span>
          {isActive &&
            (reduce ? (
              <span className="absolute left-2 right-2 -bottom-px h-[2px] bg-primary" />
            ) : (
              <motion.span
                layoutId="nav-underline"
                className="absolute left-2 right-2 -bottom-px h-[2px] bg-primary"
                transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
              />
            ))}
        </>
      )}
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
