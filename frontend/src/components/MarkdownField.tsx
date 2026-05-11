import MDEditor from '@uiw/react-md-editor'
import { useEffect, useState } from 'react'
import { useToast } from './Toast'

type Props = {
  value: string
  onSave: (next: string) => Promise<void> | void
  height?: number
  placeholder?: string
}

export default function MarkdownField({ value, onSave, height = 300 }: Props) {
  const [draft, setDraft] = useState(value)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const { showToast } = useToast()

  useEffect(() => {
    setDraft(value)
    setDirty(false)
  }, [value])

  const onChange = (v?: string) => {
    setDraft(v ?? '')
    setDirty(true)
  }

  const save = async () => {
    if (!dirty) return
    setSaving(true)
    try {
      await onSave(draft)
      setDirty(false)
      showToast('Saved')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-2" data-color-mode="light">
      <MDEditor value={draft} onChange={onChange} height={height} preview="edit" />
      <div className="flex justify-end gap-2 text-xs">
        {dirty && <span className="text-amber-600 self-center">Unsaved changes</span>}
        <button
          onClick={save}
          disabled={!dirty || saving}
          className="bg-brand-700 text-white rounded px-3 py-1 disabled:opacity-50 hover:bg-brand-800 transition-colors"
        >
          {saving ? 'Saving…' : 'Save'}
        </button>
      </div>
    </div>
  )
}
