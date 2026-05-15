import { Suspense, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  Activity,
  ArrowLeft,
  BarChart3,
  DollarSign,
  FileCode,
  Inbox,
  LineChart,
  LogOut,
  Settings as SettingsIcon,
  Users,
} from 'lucide-react'
import { api } from '../../api'
import { Account } from '../../types'
import { Skeleton } from '@/components/ui/skeleton'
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
      { to: '/admin/health', labelKey: 'admin.sidebar.health', icon: Activity },
      { to: '/admin/feedback', labelKey: 'admin.sidebar.feedback', icon: Inbox },
    ],
  },
  {
    labelKey: 'admin.sidebar.sections.configuration',
    items: [
      { to: '/admin/prompts', labelKey: 'admin.sidebar.prompts', icon: FileCode },
      { to: '/admin/settings', labelKey: 'admin.sidebar.settings', icon: SettingsIcon },
    ],
  },
  {
    labelKey: 'admin.sidebar.sections.peopleActivity',
    items: [
      { to: '/admin/accounts', labelKey: 'admin.sidebar.accounts', icon: Users },
      { to: '/admin/analytics', labelKey: 'admin.sidebar.analytics', icon: LineChart },
    ],
  },
] as const

const PAGE_TITLE_KEY = {
  '/admin': 'admin.sidebar.usage',
  '/admin/health': 'admin.sidebar.health',
  '/admin/feedback': 'admin.sidebar.feedback',
  '/admin/prompts': 'admin.sidebar.prompts',
  '/admin/settings': 'admin.sidebar.settings',
  '/admin/accounts': 'admin.sidebar.accounts',
  '/admin/analytics': 'admin.sidebar.analytics',
} as const

type AdminPath = keyof typeof PAGE_TITLE_KEY

export default function AdminShell() {
  const { t } = useTranslation()
  const location = useLocation()
  const [account, setAccount] = useState<Account | null | undefined>(undefined)

  useEffect(() => {
    api.get<Account>('/accounts/me').then(setAccount).catch(() => setAccount(null))
  }, [])

  useEffect(() => {
    const titleKey = PAGE_TITLE_KEY[location.pathname as AdminPath]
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
        <SidebarHeader>
          <Link to="/admin" className="flex items-center gap-2 px-2 py-1.5">
            <BarChart3 className="h-5 w-5 text-primary" />
            <span className="font-semibold text-foreground">Clarumen Admin</span>
          </Link>
        </SidebarHeader>
        <SidebarContent>
          {SECTIONS.map((section) => (
            <SidebarGroup key={section.labelKey}>
              <SidebarGroupLabel>{t(section.labelKey)}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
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
        <SidebarFooter>
          <SidebarMenu>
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
          <div className="px-2 py-1.5 flex items-center justify-between text-xs text-muted-foreground">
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
          <Suspense fallback={<AdminContentFallback />}>
            <Outlet />
          </Suspense>
        </main>
      </SidebarInset>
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
