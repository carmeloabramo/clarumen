import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { LogOut, AlertTriangle, MessageSquare } from 'lucide-react'
import { api } from '../api'
import { Profile } from '../types'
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
  const ctx = useOutletContext<AccountCtx>() ?? {}
  const [profile, setProfile] = useState<Profile | null>(null)
  const [feedbackOpen, setFeedbackOpen] = useState(false)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
  }, [])

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  return (
    <div className="min-h-full flex flex-col bg-background text-foreground">
      {profile && profile.subscription_status !== 'active' && (
        <Alert className="rounded-none border-x-0 border-t-0 bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900 text-amber-900 dark:text-amber-200 px-6 py-2">
          <AlertTriangle className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between w-full ml-2">
            <span>Your subscription is inactive. LLM features are paused.</span>
            <Link to="/billing" className="underline hover:opacity-80 ml-4">
              Learn more
            </Link>
          </AlertDescription>
        </Alert>
      )}
      <header className="bg-background border-b border-border px-6 py-3 flex items-center gap-6">
        <Link to="/home" className="font-semibold text-lg text-primary">
          Clarumen
        </Link>
        <nav className="flex gap-1 text-sm">
          <NavTab to="/home">Home</NavTab>
          <NavTab to="/board">Board</NavTab>
          <NavTab to="/career-base">Career Base</NavTab>
          <NavTab to="/strategy">Strategy</NavTab>
          <NavTab to="/coach">Career Coach</NavTab>
          <NavTab to="/personality">Personality</NavTab>
          {profile?.is_admin && <NavTab to="/admin">Admin</NavTab>}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Account menu">
                <Avatar className="h-8 w-8">
                  <AvatarFallback className="text-xs">
                    {profile?.avatar || profile?.name?.slice(0, 2).toUpperCase() || '👤'}
                  </AvatarFallback>
                </Avatar>
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48">
              {profile && (
                <>
                  <DropdownMenuLabel>{profile.name}</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                </>
              )}
              <DropdownMenuItem asChild>
                <Link to="/settings">Settings</Link>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <Link to="/billing">Billing</Link>
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => setFeedbackOpen(true)}>
                <MessageSquare className="mr-2 h-4 w-4" />
                Send feedback
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={logout}>
                <LogOut className="mr-2 h-4 w-4" />
                Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>
      <main className="flex-1 overflow-auto">
        <Outlet context={ctx} />
      </main>

      <Button
        size="sm"
        variant="outline"
        onClick={() => setFeedbackOpen(true)}
        className="fixed bottom-4 right-4 shadow-md z-40 bg-background"
      >
        <MessageSquare className="h-4 w-4" />
        Feedback
      </Button>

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
