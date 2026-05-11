import { useEffect, useRef, useState } from 'react'
import { api } from '../api'

type Props = {
  onClose: () => void
  onCreated: () => void
}

export default function AddJobModal({ onClose, onCreated }: Props) {
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const formRef = useRef<HTMLFormElement>(null)

  useEffect(() => {
    formRef.current?.querySelector<HTMLElement>('input')?.focus()

    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { onClose(); return }
      if (e.key === 'Tab') {
        const el = formRef.current
        if (!el) return
        const focusable = el.querySelectorAll<HTMLElement>('input,textarea,button:not([disabled])')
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

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.post('/jobs', { source_url: url, raw_text: text })
      onCreated()
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <form
        ref={formRef}
        onClick={(e) => e.stopPropagation()}
        onSubmit={submit}
        className="bg-white rounded-lg shadow-lg max-w-2xl w-full p-6 space-y-4"
      >
        <h2 className="text-xl font-semibold">Add job</h2>
        <div>
          <label className="block text-sm font-medium mb-1">Source URL (optional)</label>
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://..."
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-sm font-medium mb-1">Job ad text</label>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            required
            rows={14}
            placeholder="Paste the full job ad here. The app will extract title, company, requirements, etc."
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm font-mono"
          />
        </div>
        {error && <div className="text-red-600 text-sm">{error}</div>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="text-sm px-3 py-2">Cancel</button>
          <button
            type="submit"
            disabled={busy || text.length < 10}
            className="bg-brand-700 text-white rounded px-4 py-2 text-sm disabled:opacity-50 hover:bg-brand-800 transition-colors"
          >
            {busy ? 'Importing…' : 'Add'}
          </button>
        </div>
      </form>
    </div>
  )
}
