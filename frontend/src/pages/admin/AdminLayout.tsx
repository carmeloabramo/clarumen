import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet } from 'react-router-dom'
import { api } from '../../api'
import { Profile } from '../../types'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

export default function AdminLayout() {
  const [profile, setProfile] = useState<Profile | null | undefined>(undefined)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => setProfile(null))
  }, [])

  if (profile === undefined) {
    return (
      <div className="p-6 max-w-5xl mx-auto space-y-4">
        <Skeleton className="h-8 w-32" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }
  if (!profile || !profile.is_admin) return <Navigate to="/board" replace />

  const tabs: [string, string][] = [
    ['/admin', 'Usage'],
    ['/admin/prompts', 'Prompts'],
    ['/admin/profiles', 'Profiles'],
    ['/admin/settings', 'Settings'],
    ['/admin/health', 'Health'],
    ['/admin/feedback', 'Feedback'],
    ['/admin/analytics', 'Analytics'],
  ]

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <h1 className="text-xl font-semibold mb-6 text-foreground">Admin</h1>
      <div className="flex gap-1 mb-6 border-b border-border">
        {tabs.map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/admin'}
            className={({ isActive }) =>
              cn(
                'px-3 py-2 text-sm border-b-2 -mb-px transition-colors',
                isActive
                  ? 'border-primary text-foreground'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              )
            }
          >
            {label}
          </NavLink>
        ))}
      </div>
      <Outlet />
    </div>
  )
}
