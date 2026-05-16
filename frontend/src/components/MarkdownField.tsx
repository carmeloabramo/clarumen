import MDEditor from '@uiw/react-md-editor'
import { useEffect, useState } from 'react'
import { useTheme } from 'next-themes'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'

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
      <div className="flex justify-end gap-2 items-center">
        {dirty && (
          <span className="text-xs text-amber-600 dark:text-amber-400">
            {t('components.markdownField.unsavedChanges')}
          </span>
        )}
        <Button size="sm" onClick={save} disabled={!dirty || saving}>
          {saving ? t('components.markdownField.saving') : t('components.markdownField.save')}
        </Button>
      </div>
    </div>
  )
}
