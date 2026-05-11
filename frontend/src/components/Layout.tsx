import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

export default function Layout() {
  const nav = useNavigate()
  const [profile, setProfile] = useState<Profile | null>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
  }, [])

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  return (
    <div className="min-h-full flex flex-col">
      {profile && profile.subscription_status !== 'active' && (
        <div className="bg-amber-50 border-b border-amber-200 px-6 py-2 text-sm text-amber-800 flex items-center justify-between">
          <span>Your subscription is inactive. LLM features are paused.</span>
          <Link to="/billing" className="underline text-amber-900 hover:text-amber-700 ml-4">Learn more</Link>
        </div>
      )}
      <header className="bg-white border-b border-neutral-200 px-6 py-3 flex items-center gap-6">
        <Link to="/board" className="font-semibold text-lg text-brand-800">Clarumen</Link>
        <nav className="flex gap-4 text-sm">
          <NavTab to="/board">Board</NavTab>
          <NavTab to="/career-base">Career Base</NavTab>
          <NavTab to="/strategy">Strategy</NavTab>
          <NavTab to="/coach">Career Coach</NavTab>
          <NavTab to="/personality">Personality</NavTab>
          <NavTab to="/settings">Settings</NavTab>
          {profile?.is_admin && <NavTab to="/admin">Admin</NavTab>}
        </nav>
        <button
          onClick={logout}
          className="ml-auto text-sm text-neutral-500 hover:text-neutral-900"
        >
          Sign out
        </button>
      </header>
      <main className="flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  )
}

function NavTab({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        `px-2 py-1 rounded ${isActive ? 'bg-brand-50 text-brand-800 font-medium' : 'text-neutral-500 hover:text-neutral-900'}`
      }
    >
      {children}
    </NavLink>
  )
}
