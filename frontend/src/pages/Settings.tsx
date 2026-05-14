import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { invalidateAccount } from '../hooks/useAccount'
import DeleteAccountModal from '../components/DeleteAccountModal'
import { Account } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import {
  SUPPORTED_UI_LANGUAGES,
  LANGUAGE_LABELS,
  type SupportedLanguage,
} from '../i18n/languages'


export default function Settings() {
  const { t, i18n } = useTranslation()
  const [account, setAccount] = useState<Account | null>(null)
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('')
  const [interfaceLanguage, setInterfaceLanguage] = useState<SupportedLanguage>('en')
  const [cvLanguage, setCvLanguage] = useState<SupportedLanguage>('en')
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [savingLanguage, setSavingLanguage] = useState(false)
  const [deleteModal, setDeleteModal] = useState(false)

  useEffect(() => {
    api.get<Account>('/accounts/me').then((a) => {
      setAccount(a)
      setName(a.name)
      setAvatar(a.avatar)
      const iface = (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(a.interface_language)
        ? (a.interface_language as SupportedLanguage)
        : 'en'
      const cv = (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(a.cv_language)
        ? (a.cv_language as SupportedLanguage)
        : 'en'
      setInterfaceLanguage(iface)
      setCvLanguage(cv)
      // Sync UI language to the account preference (if different from what
      // the detector picked on first paint).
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
      const updated = await api.patch<Account>('/accounts/me', { name, avatar })
      setAccount(updated)
      // Flush the module-scoped cache so Layout.tsx (avatar badge) and any
      // other reader of useAccount() picks up the new name/avatar without a
      // page reload. The useAccount cache only stores the language subset, so
      // we re-derive that here.
      invalidateAccount({
        id: updated.id,
        email: updated.email,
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
        interface_language: string
        cv_language: string
      }>('/auth/me', {
        interface_language: interfaceLanguage,
        cv_language: cvLanguage,
      })
      setAccount({ ...account, interface_language: updated.interface_language, cv_language: updated.cv_language })
      // Refresh the module-scoped cache so TailoringView / CoverLetterView see
      // the new cv_language without a full page reload.
      invalidateAccount({
        id: updated.id,
        email: updated.email,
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
      <div className="p-6 max-w-lg mx-auto space-y-5">
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    )
  }

  const languageDirty =
    account != null &&
    (interfaceLanguage !== account.interface_language || cvLanguage !== account.cv_language)

  return (
    <div className="p-6 max-w-lg mx-auto">
      <h1 className="text-xl font-semibold mb-6 text-foreground">{t('settings.profileSection')}</h1>

      <div className="space-y-5">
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
          <Label htmlFor="avatar" className="text-xs uppercase tracking-wide text-muted-foreground">
            Avatar
          </Label>
          <Input
            id="avatar"
            value={avatar}
            onChange={(e) => setAvatar(e.target.value)}
            maxLength={8}
            placeholder="emoji or initials"
            className="w-40"
          />
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <Button onClick={save}>
          {saved ? 'Saved' : t('common.save')}
        </Button>
      </div>

      <Separator className="my-10" />

      <h2 className="text-sm font-medium text-muted-foreground uppercase tracking-wide mb-4">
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
          <p className="text-xs text-muted-foreground">{t('auth.signup.interfaceLanguageHint')}</p>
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
          <p className="text-xs text-muted-foreground">{t('auth.signup.cvLanguageHint')}</p>
        </div>

        <Button onClick={saveLanguage} disabled={!languageDirty || savingLanguage}>
          {savingLanguage ? '…' : t('common.save')}
        </Button>
      </div>

      <Separator className="my-10" />

      <div className="space-y-6">
        <h2 className="text-sm font-medium text-muted-foreground uppercase tracking-wide">Danger zone</h2>

        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-foreground">{t('settings.export')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">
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
            <p className="text-xs text-muted-foreground mt-0.5">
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

      {deleteModal && account && (
        <DeleteAccountModal
          account={account}
          onClose={() => setDeleteModal(false)}
          onExport={exportData}
        />
      )}
    </div>
  )
}
