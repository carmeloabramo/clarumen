import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

export default function CreateProfile() {
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('👤')
  const [pasteCv, setPasteCv] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [hasOtherProfiles, setHasOtherProfiles] = useState(false)
  const nav = useNavigate()

  useEffect(() => {
    api.get<Profile[]>('/profiles')
      .then((list) => setHasOtherProfiles(list.length > 0))
      .catch(() => null)
  }, [])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const profile = await api.post<Profile>('/profiles', { name, avatar })
      await api.post('/profiles/select', { profile_id: profile.id })
      if (pasteCv.trim()) {
        try {
          await api.post(`/profiles/${profile.id}/seed-from-cv`, { raw_cv_text: pasteCv })
        } catch (e) {
          console.warn('Seed from CV failed:', (e as Error).message)
        }
      }
      nav('/onboarding')
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-md w-full">
        <div className="text-center mb-8">
          <Link to="/" className="text-2xl font-semibold text-brand-800 hover:text-brand-900">
            Clarumen
          </Link>
        </div>

        <h1 className="text-2xl font-semibold mb-2 text-center">
          {hasOtherProfiles ? 'Create another profile' : 'Welcome — let\'s set you up'}
        </h1>
        <p className="text-sm text-neutral-500 text-center mb-8">
          Profiles keep different career tracks separate. Most people only need one.
        </p>

        <form onSubmit={submit} className="bg-white rounded-lg border border-neutral-200 p-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-neutral-700 mb-1">Name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              autoFocus
              placeholder="Your name or a label like 'PM track'"
              className="w-full border border-neutral-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-neutral-700 mb-1">
              Avatar <span className="text-neutral-400 font-normal">(emoji or initials)</span>
            </label>
            <input
              value={avatar}
              onChange={(e) => setAvatar(e.target.value)}
              maxLength={8}
              className="w-full border border-neutral-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-neutral-700 mb-1">
              Paste your CV <span className="text-neutral-400 font-normal">(optional)</span>
            </label>
            <textarea
              value={pasteCv}
              onChange={(e) => setPasteCv(e.target.value)}
              rows={5}
              placeholder="Any format. We'll split it into themed master CVs you can rename or rewrite anytime."
              className="w-full border border-neutral-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent"
            />
          </div>

          {error && <div className="text-red-600 text-sm">{error}</div>}

          <div className="flex items-center justify-between pt-2">
            {hasOtherProfiles ? (
              <Link to="/select-profile" className="text-sm text-neutral-500 hover:text-neutral-800">
                Cancel
              </Link>
            ) : (
              <span />
            )}
            <button
              type="submit"
              disabled={busy || !name.trim()}
              className="bg-brand-700 text-white rounded px-5 py-2 text-sm disabled:opacity-40 hover:bg-brand-800 transition-colors"
            >
              {busy ? 'Creating…' : 'Continue'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
