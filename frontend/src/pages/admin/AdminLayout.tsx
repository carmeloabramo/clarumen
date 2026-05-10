import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet } from 'react-router-dom'
import { api } from '../../api'
import { Profile } from '../../types'

export default function AdminLayout() {
  const [profile, setProfile] = useState<Profile | null | undefined>(undefined)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => setProfile(null))
  }, [])

  if (profile === undefined) return <div className="p-6 text-neutral-500">Loading…</div>
  if (!profile || !profile.is_admin) return <Navigate to="/board" replace />

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="flex items-center gap-2 mb-6">
        <h1 className="text-xl font-semibold">Admin</h1>
      </div>
      <div className="flex gap-1 mb-6 border-b border-neutral-200">
        {([
          ['/admin', 'Usage'],
          ['/admin/prompts', 'Prompts'],
          ['/admin/profiles', 'Profiles'],
          ['/admin/settings', 'Settings'],
          ['/admin/health', 'Health'],
        ] as [string, string][]).map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/admin'}
            className={({ isActive }) =>
              `px-3 py-2 text-sm border-b-2 -mb-px ${
                isActive ? 'border-neutral-900 text-neutral-900' : 'border-transparent text-neutral-500'
              }`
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
