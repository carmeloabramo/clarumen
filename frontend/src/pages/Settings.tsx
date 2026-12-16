import { useEffect, useState } from 'react'
import { Download, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api, ApiError, BASE, billingApi } from '../api'
import { WithdrawalFunction } from '../components/WithdrawalFunction'
import { invalidateAccount } from '../hooks/useAccount'
import { MyCoachSection } from '../components/practice/MyCoachSection'
import ActiveSessionsPanel from '../components/ActiveSessionsPanel'
import PasswordPanel from '../components/PasswordPanel'
import ConnectedAppsPanel, { useConnectedApps } from '../components/ConnectedAppsPanel'
import { isDemoAccountError } from '@/lib/demo'
import DeleteAccountModal from '../components/DeleteAccountModal'
import { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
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
import { SectionCard } from '@/components/app/SectionCard'
import { cn } from '@/lib/utils'

type SectionId = 'profile' | 'language' | 'privacy' | 'sessions' | 'connected' | 'billing' | 'danger'

/** One settings card. The canvas draws each group as its own sheet; `danger`
 * tints the only one whose action cannot be undone. `id` feeds both the
 * anchor and the sticky jump list. */
function SettingsSection({
  id,
  title,
  danger = false,
  children,
}: {
  id: SectionId
  title: string
  danger?: boolean
  children: React.ReactNode
}) {
  return (
    <section id={`settings-${id}`} className="scroll-mt-20">
      <SectionCard
        padding="lg"
        className={cn(danger && 'border-destructive/30 bg-destructive-tint/40')}
      >
        <h2 className={cn('t-section mb-4', danger ? 'text-destructive' : 'text-foreground')}>{title}</h2>
        {children}
      </SectionCard>
    </section>
  )
}

export default function Settings() {
  const { t, i18n } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [interfaceLanguage, setInterfaceLanguage] = useState<SupportedLanguage>('en')
  const [cvLanguage, setCvLanguage] = useState<SupportedLanguage>('en')
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [savingLanguage, setSavingLanguage] = useState(false)
  const [deleteModal, setDeleteModal] = useState(false)
  const [emailModalOpen, setEmailModalOpen] = useState(false)
  const [newEmail, setNewEmail] = useState('')
  const [emailSubmitting, setEmailSubmitting] = useState(false)
  const [emailSent, setEmailSent] = useState(false)
  const [emailError, setEmailError] = useState<string | null>(null)
  const [revokingMoodConsent, setRevokingMoodConsent] = useState(false)
  const [grantingMoodConsent, setGrantingMoodConsent] = useState(false)
  const [revokingCoachConsent, setRevokingCoachConsent] = useState(false)
  const [savingProfileLearning, setSavingProfileLearning] = useState(false)
  const [portalPending, setPortalPending] = useState(false)
  const connectedApps = useConnectedApps()

  // Granting lived only inside the mood check-in card on Today, which hides
  // itself once you have logged or skipped for the day — so after a
  // withdrawal (or a skip) there was no way back until tomorrow. Art. 7(3)
  // wants withdrawal as easy as granting; this makes the pair symmetric,
  // in the place people look. The Today card stays as the in-context path.
  const grantMoodConsent = async () => {
    setGrantingMoodConsent(true)
    try {
      const fresh = await api.post<Account>('/accounts/me/mood-consent')
      setAccount(fresh)
      invalidateAccount(fresh)
      toast.success(t('settingsPrivacy.moodConsentGranted'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setGrantingMoodConsent(false)
    }
  }

  const revokeMoodConsent = async () => {
    setRevokingMoodConsent(true)
    try {
      await api.delete('/accounts/me/mood-consent')
      setAccount((prev) => (prev ? { ...prev, mood_tracking_consent: false } : prev))
      toast.success(t('settingsPrivacy.moodConsentRevoked'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setRevokingMoodConsent(false)
    }
  }

  const setProfileLearning = async (on: boolean) => {
    setSavingProfileLearning(true)
    try {
      const fresh = await api.patch<Account>('/accounts/me', { profile_learning: on })
      setAccount(fresh)
      toast.success(
        on ? t('settingsPrivacy.profileLearningOnToast') : t('settingsPrivacy.profileLearningOffToast'),
      )
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSavingProfileLearning(false)
    }
  }

  const revokeCoachConsent = async () => {
    setRevokingCoachConsent(true)
    try {
      await api.delete('/accounts/me/coach-consent')
      setAccount((prev) => (prev ? { ...prev, coach_consent: false } : prev))
      toast.success(t('settingsPrivacy.coachConsentRevoked'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setRevokingCoachConsent(false)
    }
  }

  const requestEmailChange = async () => {
    setEmailSubmitting(true)
    setEmailError(null)
    try {
      await api.post('/auth/email-change/request', { new_email: newEmail.trim() })
      setEmailSent(true)
    } catch (e) {
      if (isDemoAccountError(e)) {
        setEmailError(t('settings.demoUnavailable'))
      } else if (e instanceof ApiError && e.status === 403 && e.message === 'reauth_required') {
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
  }, [i18n])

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
        coach_consent: boolean
      }>('/auth/me', {
        interface_language: interfaceLanguage,
        cv_language: cvLanguage,
      })
      setAccount({ ...account, interface_language: updated.interface_language, cv_language: updated.cv_language })
      invalidateAccount({
        // Carried through deliberately: invalidateAccount REPLACES the cached
        // summary, so dropping coach_consent here would revoke a consented
        // user's coach access on a mere language change. /auth/me returns it
        // for exactly this reason (see AccountOut in api/auth.py).
        coach_consent: updated.coach_consent,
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
      const res = await fetch(`${BASE}/accounts/me/export`, { credentials: 'include' })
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
      <PageContainer size="md" className="space-y-5">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </PageContainer>
    )
  }

  const languageDirty =
    account != null &&
    (interfaceLanguage !== account.interface_language || cvLanguage !== account.cv_language)

  // Canvas order (2026-09-06): what you change often first, then privacy and
  // the data you own, then money, deletion last. Sessions were missing from
  // this list while the section existed on the page.

  // Full-page navigation — the portal is Stripe-hosted. Guarded against a
  // double-click, which would mint a second portal session for no reason.
  const openPortal = async () => {
    setPortalPending(true)
    try {
      const { url } = await billingApi.portal()
      window.location.href = url
    } catch (e) {
      setPortalPending(false)
      toast.error(e instanceof Error ? e.message : t('billing.checkoutFailed'))
    }
  }

  return (
    <PageContainer size="md">
      <PageHeader title={t('settings.title')} divider={false} />

      <div className="mt-6">
        <div className="space-y-6">
          {/* Profile */}
          <SettingsSection id="profile" title={t('settings.profileSection')}>
            <div className="space-y-5">
              <div className="space-y-1.5">
                <Label className="text-xs uppercase tracking-wide text-muted-foreground">
                  {t('settings.emailLabel')}
                </Label>
                <div className="flex items-center gap-3">
                  <div className="flex h-10 min-w-0 flex-1 items-center rounded-md border border-border bg-card px-3">
                    <span className="truncate text-sm text-foreground">{account?.email}</span>
                  </div>
                  <Button variant="outline" className="h-10 shrink-0"
                    disabled={account?.is_demo}
                    onClick={() => setEmailModalOpen(true)}>
                    {t('settings.changeEmail')}
                  </Button>
                </div>
                {account?.is_demo && (
                  <p className="text-xs text-muted-foreground">{t('settings.demoUnavailable')}</p>
                )}
              </div>
              {/* Name + contact details now live on Career Base (the "Your details"
                  card), where they're visible alongside the CV content they feed. */}
              <p className="text-xs text-muted-foreground">
                {t('settings.contactMovedHint')}
              </p>
            </div>
          </SettingsSection>

          {/* My coach — renders nothing unless a human coach has invited this
              account or is linked to it (PR B1). Carries its own #my-coach anchor. */}
          <MyCoachSection />

          {/* Language — the two selects sit side by side on wide screens, as on
              the canvas: one decision with two halves. */}
          <SettingsSection id="language" title={t('settings.languageSection')}>
            <div className="space-y-5">
              <div className="grid gap-5 md:grid-cols-2">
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
              </div>

              <Button onClick={saveLanguage} disabled={!languageDirty || savingLanguage}>
                {savingLanguage && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                {t('common.save')}
              </Button>
            </div>
          </SettingsSection>

          {/* Privacy — GDPR Art. 9(2)(a) consent management (migrations 0186 +
              0200, docs/18-dpia-draft.md risk 2). Withdrawal must be as easy as
              granting (Art. 7(3)) — a single button, no confirmation modal.
              Export lives here rather than under Danger (2026-09-06 canvas):
              taking your own data out is a right, not a hazard. */}
          <SettingsSection id="privacy" title={t('settingsPrivacy.heading')}>
            <div className="space-y-1.5">
              <Label>{t('settingsPrivacy.coachConsentLabel')}</Label>
              <p className="text-xs text-muted-foreground">{t('settingsPrivacy.coachConsentHint')}</p>
              <div className="flex items-center justify-between gap-3 pt-1">
                <span className={cn(
                  'inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium',
                  account?.coach_consent
                    ? 'bg-ok-tint text-ok'
                    : 'bg-secondary text-muted-foreground',
                )}>
                  {account?.coach_consent
                    ? t('settingsPrivacy.coachConsentOn')
                    : t('settingsPrivacy.coachConsentOff')}
                </span>
                {account?.coach_consent && (
                  <Button
                    variant="outline"
                    size="sm"
                    className="shrink-0"
                    onClick={revokeCoachConsent}
                    disabled={revokingCoachConsent}
                  >
                    {revokingCoachConsent && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t('settingsPrivacy.coachConsentRevokeCta')}
                  </Button>
                )}
              </div>
            </div>
            {/* Cross-tab learning switch (migration 0226). On by default;
                off stops new signals and deletes the ones not yet folded in. */}
            <div className="space-y-1.5 border-t border-hairline pt-6">
              <div className="flex items-center justify-between gap-3">
                <Label htmlFor="profile-learning">{t('settingsPrivacy.profileLearningLabel')}</Label>
                <Switch
                  id="profile-learning"
                  checked={account?.profile_learning ?? true}
                  onCheckedChange={setProfileLearning}
                  disabled={account === null || savingProfileLearning}
                />
              </div>
              <p className="text-xs text-muted-foreground">{t('settingsPrivacy.profileLearningHint')}</p>
            </div>
            <div className="space-y-1.5 border-t border-hairline pt-6">
              <Label>{t('settingsPrivacy.moodConsentLabel')}</Label>
              <p className="text-xs text-muted-foreground">{t('settingsPrivacy.moodConsentHint')}</p>
              <div className="flex items-center justify-between gap-3 pt-1">
                <span className={cn(
                  'inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium',
                  account?.mood_tracking_consent
                    ? 'bg-ok-tint text-ok'
                    : 'bg-secondary text-muted-foreground',
                )}>
                  {account?.mood_tracking_consent
                    ? t('settingsPrivacy.moodConsentOn')
                    : t('settingsPrivacy.moodConsentOff')}
                </span>
                {account?.mood_tracking_consent ? (
                  <Button
                    variant="outline"
                    size="sm"
                    className="shrink-0"
                    onClick={revokeMoodConsent}
                    disabled={revokingMoodConsent}
                  >
                    {revokingMoodConsent && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t('settingsPrivacy.moodConsentRevokeCta')}
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    className="shrink-0"
                    onClick={grantMoodConsent}
                    disabled={grantingMoodConsent || account === null}
                  >
                    {grantingMoodConsent && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t('settingsPrivacy.moodConsentGrantCta')}
                  </Button>
                )}
              </div>
            </div>


            <div className="mt-6 flex items-start justify-between gap-4 border-t border-hairline pt-6">
              <div>
                <p className="text-sm font-medium text-foreground">{t('settings.export')}</p>
                <p className="text-xs text-muted-foreground mt-1 max-w-prose">
                  {t('settings.exportHint')}
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={exportData} disabled={exporting} className="shrink-0">
                <Download className="mr-2 h-4 w-4" />
                {exporting ? t('settings.exporting') : t('settings.export')}
              </Button>
            </div>
          </SettingsSection>

          {/* Active sessions (Bucket B B4) */}
          <SettingsSection id="sessions" title={t('settingsSessions.heading')}>
            <PasswordPanel />
            <ActiveSessionsPanel />
          </SettingsSection>

          {/* Connected apps (MCP). Only for accounts an admin gave MCP access,
              or that still hold tokens from when they had it. */}
          {connectedApps.data && (connectedApps.data.available || connectedApps.data.tokens.length > 0 || connectedApps.data.oauth_apps.length > 0) && (
            <SettingsSection id="connected" title={t('settingsConnectedApps.heading')}>
              <ConnectedAppsPanel data={connectedApps.data} reload={connectedApps.reload} />
            </SettingsSection>
          )}

          {/* Billing. The portal link is not a convenience: Dutch consumer law
              (Wet van Dam) requires cancellation to be available in the same
              manner as sign-up, and sign-up here is online. Stripe's portal is
              also where the card and invoices live. */}
          <SettingsSection id="billing" title={t('billing.manageTitle')}>
            {account?.plan_tier && account.plan_tier !== 'free' ? (
              <div className="space-y-3">
                <p className="text-sm text-muted-foreground">{t('billing.manageBody')}</p>
                <Button variant="outline" onClick={openPortal} disabled={portalPending}>
                  {t('billing.manageCta')}
                </Button>
                {/* Separate from the portal on purpose. The portal cancels —
                    next renewal stops, access runs to the end of the paid
                    period. This withdraws — the contract unwinds, access ends
                    now, money comes back. art. 6:230oa BW requires the second
                    as its own clearly-labelled function, and collapsing the two
                    would defeat the point. Renders nothing outside the 14-day
                    window. */}
                <WithdrawalFunction />
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">{t('billing.manageNone')}</p>
            )}
          </SettingsSection>

          {/* Danger zone — tinted, per the canvas: the one card on this page
              whose action cannot be undone. */}
          <SettingsSection id="danger" title={t('settings.dangerSection')} danger>
            <div className="space-y-6">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-sm font-medium text-foreground">{t('settings.deleteAccount')}</p>
                  <p className="text-xs text-muted-foreground mt-1 max-w-prose">
                    {t('settings.deleteAccountHint')}
                  </p>
                  {account?.is_demo && (
                    <p className="text-xs text-muted-foreground mt-1">
                      {t('settings.demoUnavailable')}
                    </p>
                  )}
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setDeleteModal(true)}
                  disabled={account?.is_demo}
                  className="shrink-0 border-destructive/30 text-destructive hover:bg-destructive/10 hover:text-destructive"
                >
                  {t('common.delete')}…
                </Button>
              </div>
            </div>
          </SettingsSection>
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
