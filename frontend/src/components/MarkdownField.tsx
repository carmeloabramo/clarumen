import MDEditor from '@uiw/react-md-editor'
import { useEffect, useState } from 'react'
import { useTheme } from 'next-themes'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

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
  const { resolvedTheme } = useTheme()
  const { t } = useTranslation()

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
      toast.success(t('common.saved'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-2" data-color-mode={resolvedTheme === 'dark' ? 'dark' : 'light'}>
      <MDEditor value={draft} onChange={onChange} height={height} preview="edit" />
      <div className="flex justify-end gap-2 text-xs">
        {dirty && <span className="text-amber-600 dark:text-amber-400 self-center">{t('components.markdownField.unsavedChanges')}</span>}
        <button
          onClick={save}
          disabled={!dirty || saving}
          className="bg-primary text-primary-foreground rounded px-3 py-1 disabled:opacity-50 hover:bg-primary/90 transition-colors"
        >
          {saving ? t('components.markdownField.saving') : t('components.markdownField.save')}
        </button>
      </div>
    </div>
  )
}
