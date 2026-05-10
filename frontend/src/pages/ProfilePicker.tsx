import { useEffect, useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

type AccountCtx = { account: { id: string; email: string } }

export default function ProfilePicker() {
  const { account } = useOutletContext<AccountCtx>()
  const [profiles, setProfiles] = useState<Profile[]>([])
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  useEffect(() => {
    api.get<Profile[]>('/profiles').then(setProfiles).catch((e) => setError(e.message))
  }, [])

  const select = async (id: string) => {
    try {
      await api.post('/profiles/select', { profile_id: id })
      nav('/board')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-2xl w-full">
        <div className="flex items-center justify-between mb-6">
          <h1 className="text-2xl font-semibold">Select profile</h1>
          <div className="flex items-center gap-4 text-sm text-neutral-500">
            <span>{account.email}</span>
            <button onClick={logout} className="hover:text-neutral-900 underline">
              Sign out
            </button>
          </div>
        </div>

        {error && <div className="text-red-600 text-sm mb-4">{error}</div>}

        <div className="grid grid-cols-2 gap-4">
          {profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => select(p.id)}
              className="bg-white rounded-lg shadow-sm border border-neutral-200 p-6 text-left hover:border-neutral-400 transition"
            >
              <div className="text-3xl mb-2">{p.avatar || '👤'}</div>
              <div className="font-medium">{p.name}</div>
            </button>
          ))}
          <Link
            to="/profiles/new"
            className="bg-white rounded-lg border-2 border-dashed border-neutral-300 p-6 flex items-center justify-center text-neutral-500 hover:border-neutral-500 hover:text-neutral-900 transition"
          >
            + Create new profile
          </Link>
        </div>
      </div>
    </div>
  )
}
