import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { api } from '../api'

export default function Layout() {
  const nav = useNavigate()
  const logout = async () => {
    await api.post('/profiles/logout')
    nav('/')
  }
  return (
    <div className="min-h-full flex flex-col">
      <header className="bg-white border-b border-neutral-200 px-6 py-3 flex items-center gap-6">
        <Link to="/board" className="font-semibold text-lg">Job Applier</Link>
        <nav className="flex gap-4 text-sm">
          <NavTab to="/board">Board</NavTab>
          <NavTab to="/career-base">Career Base</NavTab>
          <NavTab to="/strategy">Strategy</NavTab>
          <NavTab to="/coach">Career Coach</NavTab>
          <NavTab to="/personality">Personality</NavTab>
          <NavTab to="/settings">Settings</NavTab>
        </nav>
        <button
          onClick={logout}
          className="ml-auto text-sm text-neutral-500 hover:text-neutral-900"
        >
          Switch profile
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
        `px-2 py-1 rounded ${isActive ? 'bg-neutral-100 text-neutral-900' : 'text-neutral-500 hover:text-neutral-900'}`
      }
    >
      {children}
    </NavLink>
  )
}
