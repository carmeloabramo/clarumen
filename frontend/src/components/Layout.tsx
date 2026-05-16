import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { Skeleton } from '@/components/ui/skeleton'
import { LogOut, AlertTriangle, MessageSquare, Shield, User, Menu } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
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
import { Toaster } from '@/components/ui/sonner'
import FeedbackDialog from './FeedbackDialog'
import { ThemeToggle } from './ThemeToggle'
import { cn } from '@/lib/utils'

type AccountCtx = { account?: { id: string; email: string } }

export default function Layout() {
  const nav = useNavigate()
  const { t } = useTranslation()
  const ctx = useOutletContext<AccountCtx>() ?? {}
  const [me, setMe] = useState<Account | null>(null)
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setMe).catch(() => null)
  }, [])

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  return (
    <div className="min-h-full flex flex-col bg-background text-foreground">
      {me && me.subscription_status !== 'active' && (
        <Alert className="rounded-none border-x-0 border-t-0 bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900 text-amber-900 dark:text-amber-200 px-6 py-2">
          <AlertTriangle className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between w-full ml-2">
            <span>{t('layout.subscriptionInactive')}</span>
            <Link to="/billing" className="underline hover:opacity-80 ml-4">
              {t('common.learnMore')}
            </Link>
          </AlertDescription>
        </Alert>
      )}
      <header className="bg-background border-b border-border px-3 sm:px-6 py-3 flex items-center gap-3 sm:gap-6">
        <Link to="/home" className="font-semibold text-lg text-primary">
          Clarumen
        </Link>
        <nav className="hidden md:flex gap-1 text-sm">
          <NavTab to="/home">{t('layout.nav.home')}</NavTab>
          <NavTab to="/board">{t('layout.nav.board')}</NavTab>
          <NavTab to="/career-base">{t('layout.nav.careerBase')}</NavTab>
          <NavTab to="/strategy">{t('layout.nav.strategy')}</NavTab>
          <NavTab to="/coach">{t('layout.nav.coach')}</NavTab>
          <NavTab to="/personality">{t('layout.nav.personality')}</NavTab>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setFeedbackOpen(true)}
            aria-label={t('layout.sendFeedback')}
            className="hidden md:inline-flex"
          >
            <MessageSquare className="mr-2 h-4 w-4" />
            {t('layout.feedback')}
          </Button>
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('layout.accountMenu')}
                className="hidden md:inline-flex"
              >
                <User className="h-4 w-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48">
              {me && (
                <>
                  <DropdownMenuLabel>{me.name}</DropdownMenuLabel>
                  <DropdownMenuSeparator />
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
                  <DropdownMenuSeparator />
                  <DropdownMenuItem asChild>
                    <Link to="/admin">
                      <Shield className="mr-2 h-4 w-4" />
                      {t('layout.adminMenu')}
                    </Link>
                  </DropdownMenuItem>
                </>
              )}
              <DropdownMenuSeparator />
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
                className="md:hidden"
              >
                <Menu className="h-5 w-5" />
              </Button>
            </SheetTrigger>
            <SheetContent side="right" className="w-72 flex flex-col gap-0 p-0">
              <SheetHeader className="px-4 py-4 border-b border-border text-left">
                <SheetTitle>{me?.name ?? 'Clarumen'}</SheetTitle>
              </SheetHeader>
              <nav className="flex flex-col px-2 py-3 gap-0.5 text-sm">
                <MobileNavLink to="/home" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.home')}
                </MobileNavLink>
                <MobileNavLink to="/board" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.board')}
                </MobileNavLink>
                <MobileNavLink to="/career-base" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.careerBase')}
                </MobileNavLink>
                <MobileNavLink to="/strategy" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.strategy')}
                </MobileNavLink>
                <MobileNavLink to="/coach" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.coach')}
                </MobileNavLink>
                <MobileNavLink to="/personality" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.nav.personality')}
                </MobileNavLink>
              </nav>
              <div className="mt-auto border-t border-border px-2 py-3 flex flex-col gap-0.5 text-sm">
                <MobileNavLink to="/settings" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.settings')}
                </MobileNavLink>
                <MobileNavLink to="/help" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.help')}
                </MobileNavLink>
                <MobileNavLink to="/billing" onNavigate={() => setMobileNavOpen(false)}>
                  {t('layout.billing')}
                </MobileNavLink>
                <SheetClose asChild>
                  <button
                    type="button"
                    onClick={() => {
                      setMobileNavOpen(false)
                      setFeedbackOpen(true)
                    }}
                    className="flex items-center gap-2 px-3 py-2 rounded-md text-left text-muted-foreground hover:text-foreground hover:bg-accent"
                  >
                    <MessageSquare className="h-4 w-4" />
                    {t('layout.sendFeedback')}
                  </button>
                </SheetClose>
                {me?.is_admin && (
                  <MobileNavLink to="/admin" onNavigate={() => setMobileNavOpen(false)}>
                    <Shield className="mr-2 h-4 w-4 inline" />
                    {t('layout.adminMenu')}
                  </MobileNavLink>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setMobileNavOpen(false)
                    void logout()
                  }}
                  className="flex items-center gap-2 px-3 py-2 rounded-md text-left text-muted-foreground hover:text-foreground hover:bg-accent"
                >
                  <LogOut className="h-4 w-4" />
                  {t('layout.signOut')}
                </button>
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </header>
      <main className="flex-1 overflow-auto">
        <Suspense fallback={<LayoutContentFallback />}>
          <Outlet context={ctx} />
        </Suspense>
      </main>

      <FeedbackDialog
        open={feedbackOpen}
        onOpenChange={setFeedbackOpen}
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
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'px-3 py-1.5 rounded-md transition-colors',
          isActive
            ? 'bg-secondary text-secondary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground hover:bg-accent'
        )
      }
    >
      {children}
    </NavLink>
  )
}

function MobileNavLink({
  to,
  children,
  onNavigate,
}: {
  to: string
  children: React.ReactNode
  onNavigate: () => void
}) {
  return (
    <NavLink
      to={to}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'px-3 py-2 rounded-md transition-colors',
          isActive
            ? 'bg-secondary text-secondary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground hover:bg-accent'
        )
      }
    >
      {children}
    </NavLink>
  )
}
