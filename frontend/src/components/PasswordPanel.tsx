import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type PasswordStatus = { enabled: boolean; has_password: boolean }

/** Set or change the sign-in password. Shown only where password sign-in is
 * switched on (self-hosted installs). */
export default function PasswordPanel() {
  const { t } = useTranslation()
  const [status, setStatus] = useState<PasswordStatus | null>(null)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<PasswordStatus>('/auth/password').then(setStatus).catch(() => setStatus(null))
  }, [])

  if (!status?.enabled) return null

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    if (saving) return
    setSaving(true)
    setError('')
    try {
      await api.post('/auth/password', {
        new_password: next,
        ...(status.has_password ? { current_password: current } : {}),
      })
      setStatus({ ...status, has_password: true })
      setCurrent('')
      setNext('')
      toast.success(t('selfHostAuth.passwordSaved'))
    } catch (err) {
      const detail = err instanceof ApiError ? err.message : ''
      setError(
        detail === 'wrong_current_password'
          ? t('selfHostAuth.wrongCurrent')
          : detail === 'reauth_required'
            ? t('selfHostAuth.reauthRequired')
            : detail || t('common.error'),
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="space-y-3 mb-6 max-w-sm">
      <p className="text-sm font-medium text-foreground">
        {status.has_password ? t('selfHostAuth.changePassword') : t('selfHostAuth.setPassword')}
      </p>
      {status.has_password && (
        <div className="space-y-1.5">
          <Label htmlFor="current-password">{t('selfHostAuth.currentPassword')}</Label>
          <Input
            id="current-password"
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="new-password">{t('selfHostAuth.newPassword')}</Label>
        <Input
          id="new-password"
          type="password"
          autoComplete="new-password"
          minLength={12}
          value={next}
          onChange={(e) => setNext(e.target.value)}
        />
        <p className="text-xs text-muted-foreground">{t('selfHostAuth.passwordHint')}</p>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <Button type="submit" size="sm" disabled={saving || next.length < 12}>
        {t('selfHostAuth.savePassword')}
      </Button>
    </form>
  )
}
