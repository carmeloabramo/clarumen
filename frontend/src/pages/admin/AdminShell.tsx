import { Suspense, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  Activity,
  ArrowLeft,
  BarChart3,
  DollarSign,
  FileCode,
  Filter,
  FlaskConical,
  FlaskRound,
  Inbox,
  LineChart,
  LogOut,
  Mail,
  Settings as SettingsIcon,
  ShieldAlert,
  Ticket,
  Users,
} from 'lucide-react'
import { api } from '../../api'
import { Account } from '../../types'
import { Skeleton } from '@/components/ui/skeleton'
import { Toaster } from '@/components/ui/sonner'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
} from '@/components/ui/sidebar'
import { ThemeToggle } from '../../components/ThemeToggle'

const SECTIONS = [
  {
    labelKey: 'admin.sidebar.sections.operations',
    items: [
      { to: '/admin', labelKey: 'admin.sidebar.usage', icon: DollarSign, end: true },
      { to: '/admin/funnel', labelKey: 'admin.sidebar.funnel', icon: Filter },
      { to: '/admin/health', labelKey: 'admin.sidebar.health', icon: Activity },
      { to: '/admin/feedback', labelKey: 'admin.sidebar.feedback', icon: Inbox },
      { to: '/admin/moderation', labelKey: 'admin.sidebar.moderation', icon: ShieldAlert },
    ],
  },
  {
    labelKey: 'admin.sidebar.sections.configuration',
    items: [
      { to: '/admin/prompts', labelKey: 'admin.sidebar.prompts', icon: FileCode },
      { to: '/admin/model-lab', labelKey: 'admin.sidebar.modelLab', icon: FlaskRound },
      { to: '/admin/invites', labelKey: 'admin.sidebar.invites', icon: Ticket },
      { to: '/admin/settings', labelKey: 'admin.sidebar.settings', icon: SettingsIcon },
    ],
  },
  {
    labelKey: 'admin.sidebar.sections.peopleActivity',
    items: [
      { to: '/admin/accounts', labelKey: 'admin.sidebar.accounts', icon: Users },
      { to: '/admin/leads', labelKey: 'admin.sidebar.leads', icon: Mail },
      { to: '/admin/analytics', labelKey: 'admin.sidebar.analytics', icon: LineChart },
      { to: '/admin/demo', labelKey: 'admin.sidebar.demo', icon: FlaskConical },
    ],
  },
] as const

// Path → translation key for the per-page title in the admin top bar.
// Uses `as const satisfies Record<...>` per the codebase convention
// (docs/04-frontend.md, KanbanBoard.tsx::STATUS_KEYS) — `as const` keeps
// literal types for the i18next strict-typing path; `satisfies` ensures
// every entry's value is a string at definition time and lets us derive
// AdminPath from the keys without losing the literal-string narrowing.
const PAGE_TITLE_KEY = {
  '/admin': 'admin.sidebar.usage',
  '/admin/funnel': 'admin.sidebar.funnel',
  '/admin/health': 'admin.sidebar.health',
  '/admin/feedback': 'admin.sidebar.feedback',
  '/admin/moderation': 'admin.sidebar.moderation',
  '/admin/prompts': 'admin.sidebar.prompts',
  '/admin/model-lab': 'admin.sidebar.modelLab',
  '/admin/invites': 'admin.sidebar.invites',
  '/admin/settings': 'admin.sidebar.settings',
  '/admin/accounts': 'admin.sidebar.accounts',
  '/admin/leads': 'admin.sidebar.leads',
  '/admin/analytics': 'admin.sidebar.analytics',
  '/admin/demo': 'admin.sidebar.demo',
} as const satisfies Record<string, string>

type AdminPath = keyof typeof PAGE_TITLE_KEY

// Admin pages that use the whole main area instead of the centred column.
const FULL_WIDTH_PATHS = new Set(['/admin/prompts', '/admin/settings', '/admin/accounts'])

export default function AdminShell() {
  const { t } = useTranslation()
  const location = useLocation()
  const [account, setAccount] = useState<Account | null | undefined>(undefined)

  // AdminShell is a sibling of <Layout>, not a child — there is no shared
  // OutletContext to read me from. Fetching independently is structurally
  // correct, not a duplication to consolidate.
  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => setAccount(null))
  }, [])

  // Restore the pre-admin title when leaving admin, so user pages don't
  // inherit "[Admin] Clarumen — …".
  useEffect(() => {
    const prevTitle = document.title
    return () => {
      document.title = prevTitle
    }
  }, [])

  useEffect(() => {
    const titleKey = PAGE_TITLE_KEY[location.pathname as AdminPath]
    if (!titleKey && import.meta.env.DEV) {
      console.warn(
        `[AdminShell] No PAGE_TITLE_KEY entry for ${location.pathname} — add one alongside the new admin route.`,
      )
    }
    document.title = titleKey
      ? `[Admin] Clarumen — ${t(titleKey)}`
      : '[Admin] Clarumen'
  }, [location.pathname, t])

  const logout = async () => {
    await api.post('/auth/logout')
    window.location.href = '/'
  }

  if (account === undefined) {
    return (
      <div className="p-6 space-y-4">
        <Skeleton className="h-8 w-32" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }
  if (!account || !account.is_admin) return <Navigate to="/board" replace />

  return (
    <SidebarProvider>
      <Sidebar>
        <SidebarHeader className="p-1">
          <Link to="/admin" className="flex items-center gap-2 px-2 py-1">
            <BarChart3 className="h-5 w-5 text-primary" />
            <span className="font-semibold text-foreground">Clarumen Admin</span>
          </Link>
        </SidebarHeader>
        <SidebarContent className="gap-0">
          {SECTIONS.map((section) => (
            <SidebarGroup key={section.labelKey} className="px-2 py-1">
              <SidebarGroupLabel className="h-6">{t(section.labelKey)}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu className="gap-0">
                  {section.items.map((item) => (
                    <SidebarMenuItem key={item.to}>
                      <NavLink to={item.to} end={'end' in item ? item.end : false}>
                        {({ isActive }) => (
                          <SidebarMenuButton isActive={isActive} tooltip={t(item.labelKey)}>
                            <item.icon className="h-4 w-4" />
                            <span>{t(item.labelKey)}</span>
                          </SidebarMenuButton>
                        )}
                      </NavLink>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))}
        </SidebarContent>
        <SidebarFooter className="gap-1 p-1">
          <SidebarMenu className="gap-0">
            <SidebarMenuItem>
              <NavLink to="/home">
                <SidebarMenuButton tooltip={t('admin.sidebar.backToApp')}>
                  <ArrowLeft className="h-4 w-4" />
                  <span>{t('admin.sidebar.backToApp')}</span>
                </SidebarMenuButton>
              </NavLink>
            </SidebarMenuItem>
            <SidebarMenuItem>
              <SidebarMenuButton onClick={logout} tooltip={t('layout.signOut')}>
                <LogOut className="h-4 w-4" />
                <span>{t('layout.signOut')}</span>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
          <div className="px-2 py-0.5 flex items-center justify-between text-xs text-muted-foreground">
            <span className="truncate">{account.email}</span>
            <ThemeToggle />
          </div>
        </SidebarFooter>
      </Sidebar>
      <SidebarInset>
        <header className="flex h-12 items-center gap-2 border-b border-border px-4">
          <SidebarTrigger />
          <span className="text-sm font-medium text-foreground">
            {t(PAGE_TITLE_KEY[location.pathname as AdminPath] ?? 'admin.sidebar.usage')}
          </span>
        </header>
        <main className="flex-1 overflow-auto p-6">
          {/* One readable max-width for most admin pages. Prompts (a
              master-detail editor), Settings (label column + field grid) and
              Accounts (a 14-column table) lay themselves out and use the full
              width; the table scrolls only when the viewport is too narrow. */}
          <div className={FULL_WIDTH_PATHS.has(location.pathname) ? undefined : 'mx-auto w-full max-w-6xl'}>
            <Suspense fallback={<AdminContentFallback />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </SidebarInset>
      {/* Mounted here, not in Layout — AdminShell is a sibling of <Layout>,
          so Layout's <Toaster> is unmounted on /admin/* routes. Without
          this, sonner toast() calls in AdminPrompts/Accounts/Settings/
          Feedback fire silently. */}
      <Toaster />
    </SidebarProvider>
  )
}

function AdminContentFallback() {
  return (
    <div className="p-6 space-y-4">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-4 w-96" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}
