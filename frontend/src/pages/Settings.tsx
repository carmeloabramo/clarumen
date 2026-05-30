import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { invalidateAccount } from '../hooks/useAccount'
import ActiveSessionsPanel from '../components/ActiveSessionsPanel'
import DeleteAccountModal from '../components/DeleteAccountModal'
import { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  SUPPORTED_UI_LANGUAGES,
  LANGUAGE_LABELS,
  type SupportedLanguage,
} from '../i18n/languages'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { cn } from '@/lib/utils'

type SectionId = 'profile' | 'language' | 'danger'

export default function Settings() {
  const { t, i18n } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [location, setLocation] = useState('')
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [website, setWebsite] = useState('')
  const [interfaceLanguage, setInterfaceLanguage] = useState<SupportedLanguage>('en')
  const [cvLanguage, setCvLanguage] = useState<SupportedLanguage>('en')
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [savingLanguage, setSavingLanguage] = useState(false)
  const [deleteModal, setDeleteModal] = useState(false)
  const [activeSection, setActiveSection] = useState<SectionId>('profile')
  const [emailModalOpen, setEmailModalOpen] = useState(false)
  const [newEmail, setNewEmail] = useState('')
  const [emailSubmitting, setEmailSubmitting] = useState(false)
  const [emailSent, setEmailSent] = useState(false)
  const [emailError, setEmailError] = useState<string | null>(null)

  const requestEmailChange = async () => {
    setEmailSubmitting(true)
    setEmailError(null)
    try {
      await api.post('/auth/email-change/request', { new_email: newEmail.trim() })
      setEmailSent(true)
    } catch (e) {
      if (e instanceof ApiError && e.status === 403 && e.message === 'reauth_required') {
        // Keep the modal open and show the message inline — do NOT close it
        // here, or the user loses the new address they typed.
        setEmailError(t('settings.reauthRequired'))
      } else {
        setEmailError(e instanceof Error ? e.message : t('common.error'))
      }
    } finally {
      setEmailSubmitting(false)
    }
  }

  const closeEmailModal = () => {
    setEmailModalOpen(false)
    setNewEmail('')
    setEmailSent(false)
    setEmailError(null)
  }

  useEffect(() => {
    api.get<Account>('/accounts/me').then((a) => {
      setAccount(a)
      setName(a.name)
      setPhone(a.phone ?? '')
      setLocation(a.location ?? '')
      setLinkedinUrl(a.linkedin_url ?? '')
      setWebsite(a.website ?? '')
      const iface = (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(a.interface_language)
        ? (a.interface_language as SupportedLanguage)
        : 'en'
      const cv = (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(a.cv_language)
        ? (a.cv_language as SupportedLanguage)
        : 'en'
      setInterfaceLanguage(iface)
      setCvLanguage(cv)
      if (i18n.language?.split('-')[0] !== iface) {
        void i18n.changeLanguage(iface)
      }
      setLoading(false)
    })
  }, [])

  const save = async () => {
    if (!account) return
    setError(null)
    try {
      const updated = await api.patch<Account>('/accounts/me', {
        name,
        phone,
        location,
        linkedin_url: linkedinUrl,
        website,
      })
      setAccount(updated)
      invalidateAccount({
        id: updated.id,
        email: updated.email,
        name: updated.name,
        interface_language: updated.interface_language,
        cv_language: updated.cv_language,
      })
      setSaved(true)
      setTimeout(() => setSaved(false), 2500)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('common.error'))
    }
  }

  const saveLanguage = async () => {
    if (!account) return
    setSavingLanguage(true)
    try {
      const updated = await api.patch<{
        id: string
        email: string
        name: string
        interface_language: string
        cv_language: string
      }>('/auth/me', {
        interface_language: interfaceLanguage,
        cv_language: cvLanguage,
      })
      setAccount({ ...account, interface_language: updated.interface_language, cv_language: updated.cv_language })
      invalidateAccount({
        id: updated.id,
        email: updated.email,
        name: updated.name,
        interface_language: updated.interface_language,
        cv_language: updated.cv_language,
      })
      if (updated.interface_language !== i18n.language?.split('-')[0]) {
        await i18n.changeLanguage(updated.interface_language)
      }
      toast.success(t('settings.languageSaved'))
    } catch (e: unknown) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSavingLanguage(false)
    }
  }

  const exportData = async () => {
    if (!account) return
    setExporting(true)
    try {
      const res = await fetch('/api/accounts/me/export', { credentials: 'same-origin' })
      if (!res.ok) throw new Error(`Export failed: HTTP ${res.status}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const cd = res.headers.get('content-disposition') ?? ''
      const match = cd.match(/filename="?([^"]+)"?/)
      a.download = match?.[1] ?? 'export.json'
      a.href = url
      a.click()
      URL.revokeObjectURL(url)
      toast.success('Downloaded')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setExporting(false)
    }
  }

  if (loading) {
    return (
      <PageContainer size="sm" className="space-y-5">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </PageContainer>
    )
  }

  const languageDirty =
    account != null &&
    (interfaceLanguage !== account.interface_language || cvLanguage !== account.cv_language)

  const sections: Array<{ id: SectionId; label: string }> = [
    { id: 'profile', label: t('settings.profileSection') },
    { id: 'language', label: t('settings.languageSection') },
    { id: 'danger', label: 'Danger zone' },
  ]

  const scrollToSection = (id: SectionId) => {
    setActiveSection(id)
    document.getElementById(`settings-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <PageContainer>
      <PageHeader title={t('settings.profileSection')} divider={false} />

      <div className="grid lg:grid-cols-12 gap-8 lg:gap-12">
        {/* Sticky section nav (lg+ only) */}
        <aside className="hidden lg:block lg:col-span-3">
          <nav className="sticky top-20 flex flex-col gap-0.5">
            {sections.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => scrollToSection(s.id)}
                className={cn(
                  'text-left px-3 py-2 rounded-md text-sm transition-colors',
                  activeSection === s.id
                    ? 'bg-accent text-foreground font-medium'
                    : 'text-muted-foreground hover:text-foreground hover:bg-accent/60'
                )}
              >
                {s.label}
              </button>
            ))}
          </nav>
        </aside>

        {/* Content column */}
        <div className="lg:col-span-9 space-y-12">
          {/* Profile */}
          <section id="settings-profile" className="scroll-mt-20">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-5">
              {t('settings.profileSection')}
            </h2>
            <div className="space-y-5">
              <div className="space-y-1.5">
                <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.emailLabel')}
                </Label>
                <div className="flex items-center justify-between gap-3">
                  <span className="text-sm text-foreground truncate">{account?.email}</span>
                  <Button variant="outline" size="sm" className="shrink-0"
                    onClick={() => setEmailModalOpen(true)}>
                    {t('settings.changeEmail')}
                  </Button>
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="name" className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('common.name')}
                </Label>
                <Input
                  id="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={120}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="phone" className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.phoneLabel')}
                </Label>
                <Input
                  id="phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  maxLength={40}
                  placeholder={t('settings.phonePlaceholder')}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="location" className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.locationLabel')}
                </Label>
                <Input
                  id="location"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  maxLength={200}
                  placeholder={t('settings.locationPlaceholder')}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="linkedin_url" className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.linkedinLabel')}
                </Label>
                <Input
                  id="linkedin_url"
                  value={linkedinUrl}
                  onChange={(e) => setLinkedinUrl(e.target.value)}
                  maxLength={300}
                  placeholder={t('settings.linkedinPlaceholder')}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="website" className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.websiteLabel')}
                </Label>
                <Input
                  id="website"
                  value={website}
                  onChange={(e) => setWebsite(e.target.value)}
                  maxLength={300}
                  placeholder={t('settings.websitePlaceholder')}
                />
                <p className="text-xs text-muted-foreground">{t('settings.contactHint')}</p>
              </div>
              {error && <p className="text-sm text-destructive">{error}</p>}
              <Button onClick={save}>
                {saved ? 'Saved' : t('common.save')}
              </Button>
            </div>
          </section>

          <div className="border-t border-hairline" />

          {/* Language */}
          <section id="settings-language" className="scroll-mt-20">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-5">
              {t('settings.languageSection')}
            </h2>
            <div className="space-y-5">
              <div className="space-y-1.5">
                <Label htmlFor="interface_language">{t('settings.interfaceLanguageLabel')}</Label>
                <Select
                  value={interfaceLanguage}
                  onValueChange={(v) => setInterfaceLanguage(v as SupportedLanguage)}
                >
                  <SelectTrigger id="interface_language">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SUPPORTED_UI_LANGUAGES.map((code) => (
                      <SelectItem key={code} value={code}>{LANGUAGE_LABELS[code]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">{t('settings.interfaceLanguageHint')}</p>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="cv_language">{t('settings.cvLanguageLabel')}</Label>
                <Select
                  value={cvLanguage}
                  onValueChange={(v) => setCvLanguage(v as SupportedLanguage)}
                >
                  <SelectTrigger id="cv_language">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SUPPORTED_UI_LANGUAGES.map((code) => (
                      <SelectItem key={code} value={code}>{LANGUAGE_LABELS[code]}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">{t('settings.cvLanguageHint')}</p>
              </div>

              <Button onClick={saveLanguage} disabled={!languageDirty || savingLanguage}>
                {savingLanguage ? '…' : t('common.save')}
              </Button>
            </div>
          </section>

          <div className="border-t border-hairline" />

          {/* Active sessions (Bucket B B4) */}
          <section id="settings-sessions" className="scroll-mt-20">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-5">
              {t('settingsSessions.heading')}
            </h2>
            <ActiveSessionsPanel />
          </section>

          <div className="border-t border-hairline" />

          {/* Danger zone */}
          <section id="settings-danger" className="scroll-mt-20">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground mb-5">
              Danger zone
            </h2>
            <div className="space-y-6">
              <div className="flex items-start justify-between gap-4 pb-6 border-b border-hairline">
                <div>
                  <p className="text-sm font-medium text-foreground">{t('settings.export')}</p>
                  <p className="text-xs text-muted-foreground mt-1 max-w-prose">
                    {t('settings.exportHint')}
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={exportData} disabled={exporting} className="shrink-0">
                  {exporting ? t('settings.exporting') : t('settings.export')}
                </Button>
              </div>

              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-sm font-medium text-foreground">Delete this account</p>
                  <p className="text-xs text-muted-foreground mt-1 max-w-prose">
                    Permanently removes all career data, CVs, jobs, and generated files. Cannot be undone.
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setDeleteModal(true)}
                  className="shrink-0 border-destructive/30 text-destructive hover:bg-destructive/10 hover:text-destructive"
                >
                  {t('common.delete')}…
                </Button>
              </div>
            </div>
          </section>
        </div>
      </div>

      {deleteModal && account && (
        <DeleteAccountModal
          account={account}
          onClose={() => setDeleteModal(false)}
          onExport={exportData}
        />
      )}

      <ResponsiveDialog open={emailModalOpen} onOpenChange={(o) => !o && closeEmailModal()}>
        <ResponsiveDialogContent className="sm:max-w-md">
          <ResponsiveDialogHeader>
            <ResponsiveDialogTitle>{t('settings.changeEmail')}</ResponsiveDialogTitle>
          </ResponsiveDialogHeader>
          {emailSent ? (
            <div className="space-y-2 px-1 py-2">
              <p className="text-sm text-foreground">{t('settings.changeEmailSentTitle')}</p>
              <p className="text-sm text-muted-foreground">
                {t('settings.changeEmailSentBody', { email: newEmail.trim() })}
              </p>
            </div>
          ) : (
            <div className="space-y-3 px-1">
              <p className="text-sm text-muted-foreground">{t('settings.changeEmailHint')}</p>
              <div className="space-y-1.5">
                <Label htmlFor="new-email">{t('settings.newEmailLabel')}</Label>
                <Input
                  id="new-email"
                  type="email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  maxLength={255}
                  placeholder="you@newdomain.com"
                />
              </div>
              {emailError && <p className="text-sm text-destructive">{emailError}</p>}
            </div>
          )}
          <ResponsiveDialogFooter>
            {emailSent ? (
              <Button onClick={closeEmailModal}>{t('common.done')}</Button>
            ) : (
              <>
                <Button variant="outline" onClick={closeEmailModal} disabled={emailSubmitting}>
                  {t('common.cancel')}
                </Button>
                <Button
                  onClick={requestEmailChange}
                  disabled={emailSubmitting || newEmail.trim().length < 3}
                >
                  {t('settings.sendVerification')}
                </Button>
              </>
            )}
          </ResponsiveDialogFooter>
        </ResponsiveDialogContent>
      </ResponsiveDialog>
    </PageContainer>
  )
}
