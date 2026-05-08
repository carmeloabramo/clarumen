import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

export default function ProfilePicker() {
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

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-2xl w-full">
        <h1 className="text-3xl font-semibold mb-6 text-center">Job Applier</h1>
        <p className="text-neutral-500 text-center mb-8">Select a profile to continue</p>

        {error && <div className="text-red-600 text-sm mb-4 text-center">{error}</div>}

        <div className="grid grid-cols-2 gap-4 mb-6">
          {profiles.map((p) => (
            <button
              key={p.id}
              onClick={() => select(p.id)}
              className="bg-white rounded-lg shadow-sm border border-neutral-200 p-6 text-left hover:border-neutral-400 transition"
            >
              <div className="text-3xl mb-2">{p.avatar || '👤'}</div>
              <div className="font-medium">{p.name}</div>
              {!p.has_api_key && (
                <div className="text-xs text-amber-600 mt-1">No API key set</div>
              )}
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
