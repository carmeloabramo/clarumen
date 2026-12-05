import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

/** Phase 1.7 Phase E slice 5: the inline JSONB achievements editor is gone.
 * Achievements linked to a role now live in the structured Achievement table
 * (Phase C); this modal renders a read-only summary of rows where
 * `role_id == this_role.id` and links out to the Achievements tab for edits. */
export type LinkedAchievement = {
  id: string
  title: string
  metric: string | null
}

export type RolePayload = {
  company: string
  title: string
  start_date: string
  end_date: string | null
  location: string | null
  employment_type: string | null
  summary: string
}

// `summary` is `string | null` on the read side because legacy rows in the
// DB pre-date the new mandatory rule. Write side (RolePayload) requires a
// non-empty string — the API enforces it via Pydantic min_length=1.
// `start_date` is nullable on the read side too (migration 0220): an imported
// role with no date is kept and the user fills it in here, where it is required.
export type Role = Omit<RolePayload, 'summary' | 'start_date'> & {
  id: string
  summary: string | null
  start_date: string | null
  summary_bullets: string[]
  // Only set on the create response — how many achievements the backend mined
  // from the pasted summary. Absent/0 on edits and list fetches.
  achievements_created?: number
}

type Props = {
  initial?: Role
  /** Pre-fetched list of achievements linked to this role (filtered by the
   * parent so opening the modal N times doesn't trigger N fetches — the
   * Phase C postmortem lesson). Empty array when adding a new role. */
  linkedAchievements?: LinkedAchievement[]
  onClose: () => void
  onSaved: (role: Role) => void
  /** Optional handoff to a contextual coach session for this role. When
   * provided, the bullet-preview footer renders a tertiary link that
   * closes the modal and invokes this callback. */
  onAskCoach?: (role: Role) => void
}

const EMPLOYMENT_TYPES = ['full-time', 'part-time', 'contract', 'freelance', 'internship'] as const

function emptyPayload(): RolePayload {
  return {
    company: '',
    title: '',
    start_date: '',
    end_date: null,
    location: null,
    employment_type: null,
    summary: '',
  }
}

export default function RoleEditModal({ initial, linkedAchievements = [], onClose, onSaved, onAskCoach }: Props) {
  const { t } = useTranslation()
  const [form, setForm] = useState<RolePayload>(() =>
    initial
      ? {
          company: initial.company,
          title: initial.title,
          start_date: initial.start_date ?? '',
          end_date: initial.end_date,
          location: initial.location,
          employment_type: initial.employment_type,
          summary: initial.summary ?? '',
        }
      : emptyPayload(),
  )
  const [currentRole, setCurrentRole] = useState(initial ? initial.end_date === null && initial.start_date !== null : false)
  const [busy, setBusy] = useState(false)
  const [regenerating, setRegenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [previewRole, setPreviewRole] = useState<Role | null>(null)

  const set = <K extends keyof RolePayload>(key: K, value: RolePayload[K]) =>
    setForm(prev => ({ ...prev, [key]: value }))

  const summaryUnchanged =
    !!initial && (initial.summary ?? '') === form.summary

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!form.company.trim() || !form.title.trim() || !form.start_date) {
      setError(t('careerBase.roleModal.errorRequired'))
      return
    }
    if (!form.summary.trim()) {
      setError(t('careerBase.roleModal.summaryRequired'))
      return
    }
    if (form.end_date && form.end_date < form.start_date) {
      setError(t('careerBase.roleModal.errorDateOrder'))
      return
    }
    setBusy(true)
    const payload: RolePayload = {
      ...form,
      end_date: currentRole ? null : form.end_date,
      location: form.location?.trim() || null,
      summary: form.summary.trim(),
    }
    try {
      const saved = initial
        ? await api.put<Role>(`/career-base/roles/${initial.id}`, payload)
        : await api.post<Role>('/career-base/roles', payload)
      // If the restructurer produced bullets, show the preview so the
      // user can sanity-check the LLM's interpretation before the bullets
      // become the canonical card display. If bullets are empty (LLM
      // unavailable, parse failure), skip the preview — there's nothing
      // to review and the card will fall back to the prose anyway.
      if (saved.summary_bullets.length > 0) {
        setPreviewRole(saved)
        setBusy(false)
      } else {
        onSaved(saved)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('careerBase.roleModal.errorSaveFailed'))
      setBusy(false)
    }
  }

  const regenerate = async () => {
    const id = previewRole?.id ?? initial?.id
    if (!id) return
    setError(null)
    setRegenerating(true)
    try {
      const updated = await api.post<Role>(
        `/career-base/roles/${id}/regenerate-bullets`,
        {},
      )
      setPreviewRole(updated)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('careerBase.roleModal.errorSaveFailed'))
    } finally {
      setRegenerating(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={open => !open && onClose()}>
      <ResponsiveDialogContent className="max-w-2xl max-h-[90dvh] overflow-y-auto">
        {previewRole ? (
          <>
            <ResponsiveDialogHeader>
              <ResponsiveDialogTitle>{t('careerBase.roleModal.bulletsPreviewTitle')}</ResponsiveDialogTitle>
            </ResponsiveDialogHeader>
            <div className="space-y-4">
              <p className="text-sm text-muted-foreground">
                {t('careerBase.roleModal.bulletsPreviewBody')}
              </p>
              <ul className="list-disc pl-5 space-y-1 text-sm text-foreground">
                {previewRole.summary_bullets.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
              {error && <p className="text-sm text-destructive">{error}</p>}
            </div>
            <ResponsiveDialogFooter className="gap-2 sm:justify-between">
              {onAskCoach ? (
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  className="h-auto p-0 text-xs"
                  onClick={() => onAskCoach(previewRole)}
                  disabled={regenerating}
                >
                  {t('careerBase.roleModal.askCoachDeeper')}
                </Button>
              ) : (
                <span />
              )}
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setPreviewRole(null)}
                  disabled={regenerating}
                >
                  {t('careerBase.roleModal.bulletsPreviewReedit')}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={regenerate}
                  disabled={regenerating}
                >
                  {regenerating
                    ? t('careerBase.roleModal.restructuring')
                    : t('careerBase.roleModal.regenerateBullets')}
                </Button>
                <Button
                  type="button"
                  onClick={() => onSaved(previewRole)}
                  disabled={regenerating}
                >
                  {t('careerBase.roleModal.bulletsPreviewLooksGood')}
                </Button>
              </div>
            </ResponsiveDialogFooter>
          </>
        ) : (
          <>
            <ResponsiveDialogHeader>
              <ResponsiveDialogTitle>
                {initial ? t('careerBase.roleModal.titleEdit') : t('careerBase.roleModal.titleAdd')}
              </ResponsiveDialogTitle>
            </ResponsiveDialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="company">{t('careerBase.roleModal.company')}</Label>
              <Input
                id="company"
                value={form.company}
                onChange={e => set('company', e.target.value)}
                required
                maxLength={200}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="title">{t('careerBase.roleModal.jobTitle')}</Label>
              <Input
                id="title"
                value={form.title}
                onChange={e => set('title', e.target.value)}
                required
                maxLength={200}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="start-date">{t('careerBase.roleModal.startDate')}</Label>
              <Input
                id="start-date"
                type="date"
                value={form.start_date}
                onChange={e => set('start_date', e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="end-date">{t('careerBase.roleModal.endDate')}</Label>
              <Input
                id="end-date"
                type="date"
                value={form.end_date ?? ''}
                onChange={e => set('end_date', e.target.value || null)}
                disabled={currentRole}
              />
              <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={currentRole}
                  onChange={e => {
                    setCurrentRole(e.target.checked)
                    if (e.target.checked) set('end_date', null)
                  }}
                  className="h-4 w-4 rounded border-border accent-primary"
                />
                {t('careerBase.roleModal.currentRole')}
              </label>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="location">{t('careerBase.roleModal.location')}</Label>
              <Input
                id="location"
                value={form.location ?? ''}
                onChange={e => set('location', e.target.value)}
                placeholder={t('careerBase.roleModal.locationPlaceholder')}
                maxLength={200}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="employment-type">{t('careerBase.roleModal.employmentType')}</Label>
              <Select
                value={form.employment_type ?? ''}
                onValueChange={v => set('employment_type', v || null)}
              >
                <SelectTrigger id="employment-type">
                  <SelectValue placeholder={t('careerBase.roleModal.employmentTypePlaceholder')} />
                </SelectTrigger>
                <SelectContent>
                  {EMPLOYMENT_TYPES.map(et => (
                    <SelectItem key={et} value={et}>
                      {et}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label htmlFor="summary">
                {t('careerBase.roleModal.summary')} <span className="text-destructive">*</span>
              </Label>
              {initial && summaryUnchanged && (
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  className="h-auto p-0 text-xs"
                  onClick={regenerate}
                  disabled={regenerating || busy}
                >
                  {regenerating
                    ? t('careerBase.roleModal.restructuring')
                    : t('careerBase.roleModal.regenerateBullets')}
                </Button>
              )}
            </div>
            <Textarea
              id="summary"
              value={form.summary}
              onChange={e => set('summary', e.target.value)}
              rows={4}
              maxLength={4000}
              required
              placeholder={t('careerBase.roleModal.summaryPlaceholder')}
            />
            <p className="text-xs text-muted-foreground">
              {t('careerBase.roleModal.summaryHelper')}
            </p>
          </div>

          {initial && initial.summary_bullets.length > 0 && (
            <div className="space-y-1.5">
              <Label>{t('careerBase.roleModal.currentBulletsLabel')}</Label>
              <ul className="list-disc pl-5 space-y-1 text-sm text-muted-foreground">
                {initial.summary_bullets.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            </div>
          )}

          {initial && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label>{t('careerBase.roleModal.linkedAchievementsLabel')}</Label>
                <Link
                  to="/strategy"
                  className="text-xs underline text-primary"
                  onClick={onClose}
                >
                  {t('careerBase.roleModal.manageInAchievementsTab')}
                </Link>
              </div>
              {linkedAchievements.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  {t('careerBase.roleModal.noLinkedAchievements')}
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {linkedAchievements.map(a => (
                    <li
                      key={a.id}
                      className="text-sm border border-hairline rounded-md px-3 py-2 bg-muted/30"
                    >
                      <div className="text-foreground">{a.title}</div>
                      {a.metric && (
                        <div className="text-xs text-muted-foreground italic">{a.metric}</div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {error && <p className="text-sm text-destructive">{error}</p>}

              <ResponsiveDialogFooter>
                <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
                  {t('careerBase.roleModal.cancel')}
                </Button>
                <Button type="submit" disabled={busy}>
                  {busy
                    ? t('careerBase.roleModal.restructuring')
                    : initial
                    ? t('careerBase.roleModal.saveChanges')
                    : t('careerBase.roleModal.addRoleButton')}
                </Button>
              </ResponsiveDialogFooter>
            </form>
          </>
        )}
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
