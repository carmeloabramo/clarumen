import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Profile } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

export default function CreateProfile() {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('👤')
  const [pasteCv, setPasteCv] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [hasOtherProfiles, setHasOtherProfiles] = useState(false)
  const nav = useNavigate()

  useEffect(() => {
    api.get<Profile[]>('/profiles')
      .then((list) => setHasOtherProfiles(list.length > 0))
      .catch(() => null)
  }, [])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const profile = await api.post<Profile>('/profiles', { name, avatar })
      await api.post('/profiles/select', { profile_id: profile.id })
      if (pasteCv.trim()) {
        try {
          await api.post(`/profiles/${profile.id}/seed-from-cv`, { raw_cv_text: pasteCv })
        } catch (e) {
          console.warn('Seed from CV failed:', (e as Error).message)
        }
      }
      nav('/onboarding')
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8 bg-background">
      <div className="max-w-md w-full">
        <div className="text-center mb-8">
          <Link to="/" className="text-2xl font-semibold text-primary hover:opacity-80">
            Clarumen
          </Link>
        </div>

        <h1 className="text-2xl font-semibold mb-2 text-center text-foreground">
          {hasOtherProfiles ? t('auth.createProfile.titleAnother') : t('auth.createProfile.titleFirst')}
        </h1>
        <p className="text-sm text-muted-foreground text-center mb-8">
          {t('auth.createProfile.subtitle')}
        </p>

        <Card>
          <CardContent className="p-6">
            <form onSubmit={submit} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="name">{t('auth.createProfile.nameLabel')}</Label>
                <Input
                  id="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  autoFocus
                  placeholder={t('auth.createProfile.namePlaceholder')}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="avatar">
                  {t('auth.createProfile.avatarLabel')} <span className="text-muted-foreground font-normal">{t('auth.createProfile.avatarHint')}</span>
                </Label>
                <Input
                  id="avatar"
                  value={avatar}
                  onChange={(e) => setAvatar(e.target.value)}
                  maxLength={8}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="paste-cv">
                  {t('auth.createProfile.pasteCvLabel')} <span className="text-muted-foreground font-normal">{t('auth.createProfile.pasteCvOptional')}</span>
                </Label>
                <Textarea
                  id="paste-cv"
                  value={pasteCv}
                  onChange={(e) => setPasteCv(e.target.value)}
                  rows={5}
                  placeholder={t('auth.createProfile.pasteCvPlaceholder')}
                />
              </div>

              {error && <p className="text-destructive text-sm">{error}</p>}

              <div className="flex items-center justify-between pt-2">
                {hasOtherProfiles ? (
                  <Link to="/select-profile" className="text-sm text-muted-foreground hover:text-foreground">
                    {t('auth.createProfile.cancel')}
                  </Link>
                ) : (
                  <span />
                )}
                <Button type="submit" disabled={busy || !name.trim()}>
                  {busy ? t('auth.createProfile.submitting') : t('auth.createProfile.submit')}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
