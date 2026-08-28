import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Pencil, Sparkles, User } from 'lucide-react'
import { api } from '../api'
import { invalidateAccount } from '../hooks/useAccount'
import type { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

/** Editable "Your details" card — the candidate's contact/identity, shown where
 * it's used (Career Base) rather than buried in Settings. Writes PATCH
 * /accounts/me. Email is the login identity: read-only here, changed via the
 * verified flow in Settings. */
export default function ProfileCard() {
  const { t } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [pulling, setPulling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [phone, setPhone] = useState('')
  const [location, setLocation] = useState('')
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [website, setWebsite] = useState('')

  const hydrate = (a: Account) => {
    setAccount(a)
    setFirstName(a.first_name ?? '')
    setLastName(a.last_name ?? '')
    setPhone(a.phone ?? '')
    setLocation(a.location ?? '')
    setLinkedinUrl(a.linkedin_url ?? '')
    setWebsite(a.website ?? '')
  }

  useEffect(() => {
    api.get<Account>('/accounts/me').then(hydrate).catch(() => setAccount(null))
  }, [])

  const save = async () => {
    setSaving(true)
    setError(null)
    try {
      const updated = await api.patch<Account>('/accounts/me', {
        first_name: firstName,
        last_name: lastName,
        phone,
        location,
        linkedin_url: linkedinUrl,
        website,
      })
      hydrate(updated)
      invalidateAccount({
        // coach_consent must be carried through: invalidateAccount REPLACES
        // the cached summary, so omitting it would drop a consented user's
        // flag and the route gate would lock them out of their own coach
        // until reload. TypeScript enforces this — see AccountSummary.
        coach_consent: updated.coach_consent,
        id: updated.id,
        email: updated.email,
        name: updated.name,
        interface_language: updated.interface_language,
        cv_language: updated.cv_language,
      })
      setEditing(false)
      toast.success(t('careerBase.profile.saved'))
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSaving(false)
    }
  }

  const pullFromCv = async () => {
    setPulling(true)
    try {
      const res = await api.post<{ contact_updated: number }>(
        '/background/extract-from-career-base',
        {},
      )
      if (res.contact_updated > 0) {
        const fresh = await api.get<Account>('/accounts/me')
        hydrate(fresh)
        toast.success(t('careerBase.profile.pulled'))
      } else {
        toast.info(t('careerBase.profile.pulledNone'))
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setPulling(false)
    }
  }

  if (!account) return <Skeleton className="h-28 w-full" />

  const hasMissingContactFields =
    !account.first_name?.trim() ||
    !account.last_name?.trim() ||
    !account.phone?.trim() ||
    !account.location?.trim() ||
    !account.linkedin_url?.trim() ||
    !account.website?.trim()

  const row = (label: string, value: string | null) => (
    <div className="min-w-0">
      <p className="eyebrow">{label}</p>
      <p className="truncate text-sm text-foreground">
        {value?.trim() ? value : <span className="text-muted-foreground">—</span>}
      </p>
    </div>
  )

  return (
    <section className="rounded-md border border-hairline p-4">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
          <User className="h-4 w-4 text-muted-foreground" />
          {t('careerBase.profile.title')}
        </h3>
        {!editing && (
          <div className="flex gap-2">
            {hasMissingContactFields && (
              <Button variant="outline" size="sm" onClick={pullFromCv} disabled={pulling}>
                <Sparkles className="h-3.5 w-3.5 text-primary" />
                {t('careerBase.profile.fillFromCv')}
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
              <Pencil className="h-3.5 w-3.5" />
              {t('common.edit')}
            </Button>
          </div>
        )}
      </div>

      {!editing ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {row(t('careerBase.profile.firstName'), account.first_name)}
          {row(t('careerBase.profile.surname'), account.last_name)}
          <div className="min-w-0">
            <p className="eyebrow">
              {t('careerBase.profile.email')}
            </p>
            <p className="truncate text-sm text-foreground">
              {account.email}{' '}
              <Link to="/settings" className="text-xs text-primary underline">
                {t('careerBase.profile.changeEmail')}
              </Link>
            </p>
          </div>
          {row(t('careerBase.profile.phone'), account.phone)}
          {row(t('careerBase.profile.location'), account.location)}
          {row(t('careerBase.profile.linkedin'), account.linkedin_url)}
          {row(t('careerBase.profile.website'), account.website)}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="pf-first">{t('careerBase.profile.firstName')}</Label>
              <Input id="pf-first" value={firstName} maxLength={60}
                onChange={(e) => setFirstName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pf-last">{t('careerBase.profile.surname')}</Label>
              <Input id="pf-last" value={lastName} maxLength={60}
                onChange={(e) => setLastName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pf-phone">{t('careerBase.profile.phone')}</Label>
              <Input id="pf-phone" value={phone} maxLength={40}
                onChange={(e) => setPhone(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pf-location">{t('careerBase.profile.location')}</Label>
              <Input id="pf-location" value={location} maxLength={200}
                onChange={(e) => setLocation(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pf-linkedin">{t('careerBase.profile.linkedin')}</Label>
              <Input id="pf-linkedin" value={linkedinUrl} maxLength={300}
                onChange={(e) => setLinkedinUrl(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pf-website">{t('careerBase.profile.website')}</Label>
              <Input id="pf-website" value={website} maxLength={300}
                onChange={(e) => setWebsite(e.target.value)} />
            </div>
          </div>
          <p className="text-xs text-muted-foreground">{t('careerBase.profile.hint')}</p>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex gap-2">
            <Button onClick={save} disabled={saving}>{t('common.save')}</Button>
            <Button variant="outline" onClick={() => { hydrate(account); setEditing(false) }}
              disabled={saving}>
              {t('common.cancel')}
            </Button>
          </div>
        </div>
      )}
    </section>
  )
}
