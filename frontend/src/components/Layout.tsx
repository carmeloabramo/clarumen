import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { LogOut, AlertTriangle, MessageSquare } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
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
          {me?.is_admin && <NavTab to="/admin">{t('layout.nav.admin')}</NavTab>}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setFeedbackOpen(true)}
            aria-label={t('layout.sendFeedback')}
            title={t('layout.sendFeedback')}
          >
            <MessageSquare className="h-4 w-4" />
          </Button>
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={t('layout.accountMenu')}>
                <Avatar className="h-8 w-8">
                  <AvatarFallback className="text-xs">
                    {me?.avatar || me?.name?.slice(0, 2).toUpperCase() || '👤'}
                  </AvatarFallback>
                </Avatar>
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
                <Link to="/billing">{t('layout.billing')}</Link>
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => setFeedbackOpen(true)}>
                <MessageSquare className="mr-2 h-4 w-4" />
                {t('layout.sendFeedback')}
              </DropdownMenuItem>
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
        <Outlet context={ctx} />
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
