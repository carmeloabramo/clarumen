import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Account } from '../types'
import { invalidateAccount } from '@/hooks/useAccount'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

/** True when the account has no name at all: neither the first-name part nor
 *  the derived full name. Demo accounts are seeded with a name, so they never
 *  match. */
export function needsName(a: Account | null): boolean {
  if (!a || a.is_demo) return false
  return !a.first_name?.trim() && !a.name?.trim()
}

type Props = {
  account: Account
  onSaved: (a: Account) => void
}

/**
 * Asks a nameless account for its name before anything else.
 *
 * Signup is email-only (magic link), so a new account has no name until the
 * person types one. Before this gate the only ways in were Settings / Career
 * Base or a CV import that happened to seed it, and many beta signups did
 * neither. The name heads every CV and cover letter, so the dialog can't be
 * dismissed: it closes once a first name is saved. It covers new signups and
 * the existing nameless accounts alike, on whatever page they land.
 */
export default function NameGate({ account, onSaved }: Props) {
  const { t } = useTranslation()
  const [first, setFirst] = useState(account.first_name ?? '')
  const [last, setLast] = useState(account.last_name ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const canSave = first.trim().length > 0 && !saving

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canSave) return
    setSaving(true)
    setError(null)
    try {
      const updated = await api.patch<Account>('/accounts/me', {
        first_name: first.trim(),
        last_name: last.trim(),
      })
      // The module-level account cache still holds the nameless summary.
      invalidateAccount()
      onSaved(updated)
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.error'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={() => undefined}>
      <DialogContent
        hideClose
        className="max-w-md"
        onEscapeKeyDown={(e) => e.preventDefault()}
        onPointerDownOutside={(e) => e.preventDefault()}
        onInteractOutside={(e) => e.preventDefault()}
      >
        <form onSubmit={save} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{t('nameGate.title')}</DialogTitle>
            <DialogDescription>{t('nameGate.body')}</DialogDescription>
          </DialogHeader>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1.5">
              <Label htmlFor="name-gate-first">{t('nameGate.firstName')}</Label>
              <Input
                id="name-gate-first"
                value={first}
                onChange={(e) => setFirst(e.target.value)}
                maxLength={60}
                autoComplete="given-name"
                autoFocus
                required
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="name-gate-last">{t('nameGate.lastName')}</Label>
              <Input
                id="name-gate-last"
                value={last}
                onChange={(e) => setLast(e.target.value)}
                maxLength={60}
                autoComplete="family-name"
              />
            </div>
          </div>
          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          <DialogFooter>
            <Button type="submit" disabled={!canSave}>
              {saving ? t('nameGate.saving') : t('nameGate.save')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
