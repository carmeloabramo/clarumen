import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { Skeleton } from '@/components/ui/skeleton'
import { LogOut, AlertTriangle, MessageSquare, Shield, User } from 'lucide-react'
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
      <header className="bg-background border-b border-border px-6 py-3 flex items-center gap-6">
        <Link to="/home" className="font-semibold text-lg text-primary">
          Clarumen
        </Link>
        <nav className="flex gap-1 text-sm">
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
          >
            <MessageSquare className="mr-2 h-4 w-4" />
            {t('layout.feedback')}
          </Button>
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={t('layout.accountMenu')}>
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
