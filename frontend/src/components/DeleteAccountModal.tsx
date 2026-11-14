import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Account } from '../types'
import { BASE } from '../api'
import { Button } from '@/components/ui/button'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogDescription,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type Props = {
  account: Account
  onClose: () => void
  onExport: () => void
}

export default function DeleteAccountModal({ account, onClose, onExport }: Props) {
  const { t } = useTranslation()
  const [confirmInput, setConfirmInput] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  const matches = confirmInput.trim().toLowerCase() === account.email.toLowerCase()

  const rawItems = t('components.deleteProfileModal.items', { returnObjects: true })
  const items: string[] = Array.isArray(rawItems) ? rawItems : []

  const handleDelete = async () => {
    if (!matches || deleting) return
    setDeleting(true)
    setError(null)
    try {
      const res = await fetch(`${BASE}/accounts/me`, {
        method: 'DELETE',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm_email: confirmInput.trim() }),
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        if (res.status === 403 && body?.detail?.code === 'demo_account') {
          throw new Error(t('settings.demoUnavailable'))
        }
        throw new Error(typeof body?.detail === 'string' ? body.detail : `HTTP ${res.status}`)
      }
      toast.success(t('components.deleteProfileModal.successToast'))
      nav('/', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('components.deleteProfileModal.deleteFailed'))
      setDeleting(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(open) => !open && !deleting && onClose()}>
      <ResponsiveDialogContent className="max-w-md">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>Delete account</ResponsiveDialogTitle>
          <ResponsiveDialogDescription className="pt-2">
            This will permanently delete <strong className="text-foreground">{account.email}</strong> and everything associated with it.
          </ResponsiveDialogDescription>
        </ResponsiveDialogHeader>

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
          <Label htmlFor="confirm-email" className="text-sm text-muted-foreground">
            Type your email to confirm: <strong className="text-foreground">{account.email}</strong>
          </Label>
          <Input
            id="confirm-email"
            value={confirmInput}
            onChange={(e) => setConfirmInput(e.target.value)}
            placeholder={account.email}
            autoFocus
          />
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <ResponsiveDialogFooter>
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
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
