import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Profile } from '../types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type Props = {
  profile: Profile
  onClose: () => void
  onExport: () => void
}

export default function DeleteProfileModal({ profile, onClose, onExport }: Props) {
  const { t } = useTranslation()
  const [confirmInput, setConfirmInput] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  const matches = confirmInput === profile.name

  const rawItems = t('components.deleteProfileModal.items', { returnObjects: true })
  const items: string[] = Array.isArray(rawItems) ? rawItems : []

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
      toast.success(t('components.deleteProfileModal.successToast'))
      nav('/', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('components.deleteProfileModal.deleteFailed'))
      setDeleting(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !deleting && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{t('components.deleteProfileModal.title')}</DialogTitle>
          <DialogDescription className="pt-2">
            {t('components.deleteProfileModal.descriptionPrefix')}
            <strong className="text-foreground">{profile.name}</strong>
            {t('components.deleteProfileModal.descriptionSuffix')}
          </DialogDescription>
        </DialogHeader>

        <ul className="text-sm text-muted-foreground list-disc list-inside space-y-0.5">
          {items.map((it) => (
            <li key={it}>{it}</li>
          ))}
        </ul>

        <p className="text-sm text-muted-foreground">
          {t('components.deleteProfileModal.cannotBeUndone')}
          <button onClick={onExport} className="underline text-foreground hover:opacity-80">
            {t('components.deleteProfileModal.downloadFirstLink')}
          </button>
          {t('components.deleteProfileModal.downloadFirstSuffix')}
        </p>

        <div className="space-y-1.5">
          <Label htmlFor="confirm-name" className="text-sm text-muted-foreground">
            {t('components.deleteProfileModal.confirmPrompt')}
            <strong className="text-foreground">{profile.name}</strong>
          </Label>
          <Input
            id="confirm-name"
            value={confirmInput}
            onChange={(e) => setConfirmInput(e.target.value)}
            placeholder={profile.name}
            autoFocus
          />
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={deleting}>
            {t('components.deleteProfileModal.cancel')}
          </Button>
          <Button
            variant="destructive"
            onClick={handleDelete}
            disabled={!matches || deleting}
          >
            {deleting ? t('components.deleteProfileModal.deleting') : t('components.deleteProfileModal.delete')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
