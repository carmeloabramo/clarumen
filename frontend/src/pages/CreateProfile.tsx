import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

export default function CreateProfile() {
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('👤')
  const [apiKey, setApiKey] = useState('')
  const [pasteCv, setPasteCv] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const nav = useNavigate()

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const profile = await api.post<Profile>('/profiles', {
        name,
        avatar,
        api_key: apiKey,
      })
      await api.post('/profiles/select', { profile_id: profile.id })
      if (pasteCv.trim()) {
        try {
          await api.post(`/profiles/${profile.id}/seed-from-cv`, { raw_cv_text: pasteCv })
        } catch (e) {
          // Non-fatal: continue to strategy library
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
      <form onSubmit={submit} className="max-w-md w-full bg-white rounded-lg shadow-sm border border-neutral-200 p-6 space-y-4">
        <h1 className="text-2xl font-semibold">Create profile</h1>

        <div>
          <label className="block text-sm font-medium mb-1">Name</label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            className="w-full border border-neutral-300 rounded px-3 py-2"
          />
        </div>

        <div>
          <label className="block text-sm font-medium mb-1">Avatar (emoji or initials)</label>
          <input
            value={avatar}
            onChange={(e) => setAvatar(e.target.value)}
            maxLength={8}
            className="w-full border border-neutral-300 rounded px-3 py-2"
          />
        </div>

        <div>
          <label className="block text-sm font-medium mb-1">Anthropic API key</label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="sk-ant-..."
            className="w-full border border-neutral-300 rounded px-3 py-2"
          />
          <p className="text-xs text-neutral-500 mt-1">Encrypted at rest. Required for assessment, tailoring, interview prep.</p>
        </div>

        <div>
          <label className="block text-sm font-medium mb-1">Paste your current CV (optional)</label>
          <textarea
            value={pasteCv}
            onChange={(e) => setPasteCv(e.target.value)}
            rows={6}
            placeholder="Paste any-format CV text. We will derive up to 3 themed variants and you can rename or rewrite them anytime."
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm"
          />
        </div>

        {error && <div className="text-red-600 text-sm">{error}</div>}

        <div className="flex justify-between">
          <Link to="/" className="text-sm text-neutral-500 hover:text-neutral-900 self-center">Cancel</Link>
          <button
            type="submit"
            disabled={busy}
            className="bg-neutral-900 text-white rounded px-4 py-2 text-sm disabled:opacity-50"
          >
            {busy ? 'Creating…' : 'Create profile'}
          </button>
        </div>
      </form>
    </div>
  )
}
