import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { X } from 'lucide-react'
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

export type Achievement = {
  id: string
  title: string
  context: string | null
  metric: string | null
  skills: string[]
  role_id: string | null
  // Derived server-side (Achievement.needs_metric): true when metric is empty
  // and the gap has not been dismissed. Drives the "Add a number" nudge.
  needs_metric: boolean
}

export type RoleOption = { id: string; company: string; title: string }

type Props = {
  initial?: Achievement
  // Roles are owned by the parent (fetched once per page mount) so opening
  // the modal multiple times doesn't re-fetch /career-base/roles.
  roles: RoleOption[]
  onClose: () => void
  onSaved: (item: Achievement) => void
}

const NO_ROLE_VALUE = '__none__'

export default function AchievementEditModal({ initial, roles, onClose, onSaved }: Props) {
  const { t } = useTranslation()
  const [title, setTitle] = useState(initial?.title ?? '')
  const [context, setContext] = useState(initial?.context ?? '')
  const [metric, setMetric] = useState(initial?.metric ?? '')
  const [skillsInput, setSkillsInput] = useState((initial?.skills ?? []).join(', '))
  const [roleId, setRoleId] = useState<string>(initial?.role_id ?? NO_ROLE_VALUE)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!title.trim()) {
      setError(t('achievementEditModal.titleRequired'))
      return
    }
    setBusy(true)
    const payload = {
      title: title.trim(),
      context: context.trim() || null,
      metric: metric.trim() || null,
      skills: skillsInput
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 12),
      role_id: roleId === NO_ROLE_VALUE ? null : roleId,
    }
    try {
      const saved = initial
        ? await api.put<Achievement>(`/strategy/achievements/items/${initial.id}`, payload)
        : await api.post<Achievement>('/strategy/achievements/items', payload)
      onSaved(saved)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('achievementEditModal.saveFailed'))
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(open) => !open && onClose()}>
      <ResponsiveDialogContent className="max-w-2xl max-h-[90dvh] overflow-y-auto">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{initial ? t('achievementEditModal.titleEdit') : t('achievementEditModal.titleAdd')}</ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ach-title">{t('achievementEditModal.title')}</Label>
            <Input
              id="ach-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              maxLength={300}
              placeholder={t('achievementEditModal.titlePlaceholder')}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ach-context">{t('achievementEditModal.context')}</Label>
            <Textarea
              id="ach-context"
              value={context}
              onChange={(e) => setContext(e.target.value)}
              rows={3}
              maxLength={2000}
              placeholder={t('achievementEditModal.contextPlaceholder')}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ach-metric">{t('achievementEditModal.metric')}</Label>
            <Input
              id="ach-metric"
              value={metric}
              onChange={(e) => setMetric(e.target.value)}
              maxLength={600}
              placeholder={t('achievementEditModal.metricPlaceholder')}
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="ach-skills">{t('achievementEditModal.skills')}</Label>
              <Input
                id="ach-skills"
                value={skillsInput}
                onChange={(e) => setSkillsInput(e.target.value)}
                placeholder={t('achievementEditModal.skillsPlaceholder')}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ach-role">{t('achievementEditModal.role')}</Label>
              <Select value={roleId} onValueChange={setRoleId}>
                <SelectTrigger id="ach-role">
                  <SelectValue placeholder="—" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NO_ROLE_VALUE}>{t('achievementEditModal.noRole')}</SelectItem>
                  {roles.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {t('achievementEditModal.roleOption', { title: r.title, company: r.company })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {error && (
            <p className="text-sm text-destructive flex items-center gap-1">
              <X className="h-3.5 w-3.5" />
              {error}
            </p>
          )}

          <ResponsiveDialogFooter>
            <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? t('common.saving') : initial ? t('common.save') : t('achievementEditModal.titleAdd')}
            </Button>
          </ResponsiveDialogFooter>
        </form>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
