import { useEffect, useState } from 'react'
import { api } from '../api'
import { MODEL_LABELS, Profile, PROVIDERS } from '../types'

export default function Settings() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('')
  const [provider, setProvider] = useState('anthropic')
  const [model, setModel] = useState('claude-opus-4-7')
  const [apiKey, setApiKey] = useState('')
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then((p) => {
      setProfile(p)
      setName(p.name)
      setAvatar(p.avatar)
      setProvider(p.llm_provider)
      setModel(p.llm_model)
      setLoading(false)
    })
  }, [])

  const handleProviderChange = (p: string) => {
    setProvider(p)
    setModel(PROVIDERS[p]?.models[0] ?? '')
  }

  const save = async () => {
    if (!profile) return
    setError(null)
    try {
      const body: Record<string, string> = { name, avatar, llm_provider: provider, llm_model: model }
      if (apiKey) body.api_key = apiKey
      await api.patch<Profile>(`/profiles/${profile.id}`, body)
      setSaved(true)
      setApiKey('')
      setTimeout(() => setSaved(false), 2500)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Save failed')
    }
  }

  if (loading) return <div className="p-6 text-neutral-500">Loading…</div>

  const availableModels = PROVIDERS[provider]?.models ?? []

  return (
    <div className="p-6 max-w-lg mx-auto">
      <h1 className="text-xl font-semibold mb-6">Profile settings</h1>

      <div className="space-y-5">
        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Name</label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Avatar</label>
          <input
            value={avatar}
            onChange={(e) => setAvatar(e.target.value)}
            maxLength={8}
            placeholder="emoji or initials"
            className="w-40 border border-neutral-300 rounded px-3 py-2 text-sm"
          />
        </div>

        <hr className="border-neutral-200" />

        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Provider</label>
          <select
            value={provider}
            onChange={(e) => handleProviderChange(e.target.value)}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm bg-white"
          >
            {Object.entries(PROVIDERS).map(([key, { label }]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">Model</label>
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm bg-white"
          >
            {availableModels.map((m) => (
              <option key={m} value={m}>{MODEL_LABELS[m] ?? m}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs uppercase tracking-wide text-neutral-500 mb-1">
            API key {profile?.has_api_key ? '(leave blank to keep current)' : '(not set)'}
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder={profile?.has_api_key ? '••••••••••••••••' : 'sk-ant-… or sk-…'}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm font-mono"
          />
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}

        <button
          onClick={save}
          className="bg-neutral-900 text-white rounded px-4 py-2 text-sm hover:bg-neutral-700"
        >
          {saved ? 'Saved' : 'Save changes'}
        </button>
      </div>
    </div>
  )
}
