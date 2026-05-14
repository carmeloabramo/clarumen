import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../api'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
  summary: string | null
}

export type Role = RolePayload & { id: string }

type Props = {
  initial?: Role
  /** Pre-fetched list of achievements linked to this role (filtered by the
   * parent so opening the modal N times doesn't trigger N fetches — the
   * Phase C postmortem lesson). Empty array when adding a new role. */
  linkedAchievements?: LinkedAchievement[]
  onClose: () => void
  onSaved: (role: Role) => void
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
    summary: null,
  }
}

export default function RoleEditModal({ initial, linkedAchievements = [], onClose, onSaved }: Props) {
  const { t } = useTranslation()
  const [form, setForm] = useState<RolePayload>(() =>
    initial
      ? {
          company: initial.company,
          title: initial.title,
          start_date: initial.start_date,
          end_date: initial.end_date,
          location: initial.location,
          employment_type: initial.employment_type,
          summary: initial.summary,
        }
      : emptyPayload(),
  )
  const [currentRole, setCurrentRole] = useState(initial ? initial.end_date === null : false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const set = <K extends keyof RolePayload>(key: K, value: RolePayload[K]) =>
    setForm(prev => ({ ...prev, [key]: value }))

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!form.company.trim() || !form.title.trim() || !form.start_date) {
      setError(t('careerBase.roleModal.errorRequired'))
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
      summary: form.summary?.trim() || null,
    }
    try {
      const saved = initial
        ? await api.put<Role>(`/career-base/roles/${initial.id}`, payload)
        : await api.post<Role>('/career-base/roles', payload)
      onSaved(saved)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('careerBase.roleModal.errorSaveFailed'))
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>
            {initial ? t('careerBase.roleModal.titleEdit') : t('careerBase.roleModal.titleAdd')}
          </DialogTitle>
        </DialogHeader>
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
            <Label htmlFor="summary">{t('careerBase.roleModal.summary')}</Label>
            <Textarea
              id="summary"
              value={form.summary ?? ''}
              onChange={e => set('summary', e.target.value)}
              rows={4}
              maxLength={4000}
              placeholder={t('careerBase.roleModal.summaryPlaceholder')}
            />
          </div>

          {initial && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label>Linked achievements</Label>
                <Link
                  to="/strategy"
                  className="text-xs underline text-primary"
                  onClick={onClose}
                >
                  Manage in Achievements tab →
                </Link>
              </div>
              {linkedAchievements.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No achievements linked to this role yet. Open the Achievements tab to add one
                  and link it to this role.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {linkedAchievements.map(a => (
                    <li
                      key={a.id}
                      className="text-sm border border-border rounded-md px-3 py-2 bg-muted/30"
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

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
              {t('careerBase.roleModal.cancel')}
            </Button>
            <Button type="submit" disabled={busy}>
              {busy
                ? t('careerBase.roleModal.saving')
                : initial
                ? t('careerBase.roleModal.saveChanges')
                : t('careerBase.roleModal.addRoleButton')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
