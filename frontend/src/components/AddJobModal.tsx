import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

type Props = {
  onClose: () => void
  onCreated: () => void
}

export default function AddJobModal({ onClose, onCreated }: Props) {
  const { t } = useTranslation()
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
    <ResponsiveDialog open onOpenChange={(open) => !open && onClose()}>
      <ResponsiveDialogContent className="max-w-2xl">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{t('components.addJobModal.title')}</ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="source-url">{t('components.addJobModal.sourceUrlLabel')}</Label>
            <Input
              id="source-url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder={t('components.addJobModal.sourceUrlPlaceholder')}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="job-text">{t('components.addJobModal.jobTextLabel')}</Label>
            <Textarea
              id="job-text"
              value={text}
              onChange={(e) => setText(e.target.value)}
              required
              rows={14}
              placeholder={t('components.addJobModal.jobTextPlaceholder')}
              className="font-mono"
            />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <ResponsiveDialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              {t('components.addJobModal.cancel')}
            </Button>
            <Button type="submit" disabled={busy || text.length < 10}>
              {busy ? t('components.addJobModal.importing') : t('components.addJobModal.add')}
            </Button>
          </ResponsiveDialogFooter>
        </form>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
