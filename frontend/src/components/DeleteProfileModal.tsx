import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Profile } from '../types'
import { useToast } from './Toast'

type Props = {
  profile: Profile
  onClose: () => void
  onExport: () => void
}

export default function DeleteProfileModal({ profile, onClose, onExport }: Props) {
  const [confirmInput, setConfirmInput] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const nav = useNavigate()
  const { showToast } = useToast()

  useEffect(() => {
    inputRef.current?.focus()

    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { onClose(); return }
      if (e.key === 'Tab') {
        const el = panelRef.current
        if (!el) return
        const focusable = el.querySelectorAll<HTMLElement>('input,button:not([disabled]),a')
        const first = focusable[0]
        const last = focusable[focusable.length - 1]
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault(); last.focus()
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault(); first.focus()
        }
      }
    }
    document.addEventListener('keydown', handleKey)
    return () => document.removeEventListener('keydown', handleKey)
  }, [onClose])

  const matches = confirmInput === profile.name

  const handleDelete = async () => {
    if (!matches || deleting) return
    setDeleting(true)
    setError(null)
    try {
      const res = await fetch(`/api/profiles/${profile.id}`, {
        method: 'DELETE',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm_name: confirmInput }),
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body?.detail ?? `HTTP ${res.status}`)
      }
      showToast('Profile deleted')
      nav('/', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Delete failed')
      setDeleting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4"
      onClick={onClose}
    >
      <div
        ref={panelRef}
        onClick={(e) => e.stopPropagation()}
        className="bg-white rounded-lg shadow-lg max-w-md w-full p-6 space-y-5"
      >
        <h2 className="text-lg font-semibold text-neutral-900">Delete this profile?</h2>

        <p className="text-sm text-neutral-600">
          This permanently removes everything associated with <strong>{profile.name}</strong>:
        </p>
        <ul className="text-sm text-neutral-600 list-disc list-inside space-y-0.5">
          <li>Career Base and full career history</li>
          <li>Master CVs and tailored CV drafts</li>
          <li>Jobs, assessments, and interview prep</li>
          <li>Achievements, positioning, and LinkedIn doc</li>
          <li>Personality results and custom prompts</li>
          <li>All generated PDFs</li>
        </ul>
        <p className="text-sm text-neutral-600">
          This cannot be undone.{' '}
          <button
            onClick={onExport}
            className="underline text-neutral-700 hover:text-neutral-900"
          >
            Download a copy first
          </button>
          {' '}if you want to keep your data.
        </p>

        <div>
          <label className="block text-sm text-neutral-600 mb-1">
            To confirm, type your profile name: <strong>{profile.name}</strong>
          </label>
          <input
            ref={inputRef}
            value={confirmInput}
            onChange={(e) => setConfirmInput(e.target.value)}
            placeholder={profile.name}
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm"
          />
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}

        <div className="flex justify-end gap-2 pt-1">
          <button
            onClick={onClose}
            disabled={deleting}
            className="text-sm px-3 py-2 text-neutral-600 hover:text-neutral-900"
          >
            Cancel
          </button>
          <button
            onClick={handleDelete}
            disabled={!matches || deleting}
            className="bg-red-600 text-white rounded px-4 py-2 text-sm disabled:opacity-40 hover:bg-red-700 transition-colors"
          >
            {deleting ? 'Deleting…' : 'Delete profile'}
          </button>
        </div>
      </div>
    </div>
  )
}
