import { useEffect, useState } from 'react'
import { api } from '../api'
import DeleteProfileModal from '../components/DeleteProfileModal'
import { useToast } from '../components/Toast'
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
  const [exporting, setExporting] = useState(false)
  const [deleteModal, setDeleteModal] = useState(false)
  const { showToast } = useToast()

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

  const exportData = async () => {
    if (!profile) return
    setExporting(true)
    try {
      const res = await fetch(`/api/profiles/${profile.id}/export`, { credentials: 'same-origin' })
      if (!res.ok) throw new Error(`Export failed: HTTP ${res.status}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const cd = res.headers.get('content-disposition') ?? ''
      const match = cd.match(/filename="?([^"]+)"?/)
      a.download = match?.[1] ?? 'export.json'
      a.href = url
      a.click()
      URL.revokeObjectURL(url)
      showToast('Downloaded')
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setExporting(false)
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

      <hr className="border-neutral-200 mt-10 mb-8" />

      <div className="space-y-6">
        <h2 className="text-sm font-medium text-neutral-500 uppercase tracking-wide">Danger zone</h2>

        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-neutral-800">Export your data</p>
            <p className="text-xs text-neutral-500 mt-0.5">
              Download a full copy of your career base, CVs, jobs, and strategy as JSON.
            </p>
          </div>
          <button
            onClick={exportData}
            disabled={exporting}
            className="shrink-0 border border-neutral-300 rounded px-3 py-1.5 text-sm text-neutral-700 hover:bg-neutral-50 disabled:opacity-50 transition-colors"
          >
            {exporting ? 'Downloading…' : 'Download a copy'}
          </button>
        </div>

        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-neutral-800">Delete this profile</p>
            <p className="text-xs text-neutral-500 mt-0.5">
              Permanently removes all career data, CVs, jobs, and generated files. Cannot be undone.
            </p>
          </div>
          <button
            onClick={() => setDeleteModal(true)}
            className="shrink-0 border border-red-300 text-red-700 rounded px-3 py-1.5 text-sm hover:bg-red-50 transition-colors"
          >
            Delete profile…
          </button>
        </div>
      </div>

      {deleteModal && profile && (
        <DeleteProfileModal
          profile={profile}
          onClose={() => setDeleteModal(false)}
          onExport={exportData}
        />
      )}
    </div>
  )
}
