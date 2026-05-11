import { useEffect, useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

type AccountCtx = { account: { id: string; email: string } }

export default function ProfilePicker() {
  const { account } = useOutletContext<AccountCtx>()
  const [profiles, setProfiles] = useState<Profile[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  useEffect(() => {
    api.get<Profile[]>('/profiles')
      .then((list) => {
        if (list.length === 0) {
          nav('/profiles/new', { replace: true })
          return
        }
        setProfiles(list)
      })
      .catch((e) => setError(e.message))
  }, [nav])

  const select = async (id: string) => {
    try {
      await api.post('/profiles/select', { profile_id: id })
      nav('/home')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  if (profiles === null) {
    return <div className="p-6 text-neutral-400 text-sm">Loading…</div>
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-2xl w-full">
        <div className="text-center mb-10">
          <Link to="/" className="text-2xl font-semibold text-brand-800 hover:text-brand-900">
            Clarumen
          </Link>
        </div>

        <h1 className="text-xl font-semibold text-center mb-2">Welcome back</h1>
        <p className="text-sm text-neutral-500 text-center mb-8">
          Signed in as {account.email}.{' '}
          <button onClick={logout} className="underline hover:text-neutral-800">
            Sign out
          </button>
        </p>

        {error && <div className="text-red-600 text-sm text-center mb-4">{error}</div>}

        <div className="grid grid-cols-2 gap-4">
          {profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => select(p.id)}
              className="bg-white rounded-lg border border-neutral-200 p-6 text-left hover:border-brand-400 hover:shadow-sm transition"
            >
              <div className="text-3xl mb-2">{p.avatar || '👤'}</div>
              <div className="font-medium text-neutral-900">{p.name}</div>
            </button>
          ))}
          <Link
            to="/profiles/new"
            className="bg-white rounded-lg border-2 border-dashed border-neutral-300 p-6 flex items-center justify-center text-neutral-500 hover:border-brand-400 hover:text-brand-700 transition"
          >
            + Create new profile
          </Link>
        </div>
      </div>
    </div>
  )
}
