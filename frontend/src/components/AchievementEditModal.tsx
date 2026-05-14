import { useEffect, useState } from 'react'
import { X } from 'lucide-react'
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

export type Achievement = {
  id: string
  title: string
  context: string | null
  metric: string | null
  skills: string[]
  role_id: string | null
}

type RoleOption = { id: string; company: string; title: string }

type Props = {
  initial?: Achievement
  onClose: () => void
  onSaved: (item: Achievement) => void
}

const NO_ROLE_VALUE = '__none__'

export default function AchievementEditModal({ initial, onClose, onSaved }: Props) {
  const [title, setTitle] = useState(initial?.title ?? '')
  const [context, setContext] = useState(initial?.context ?? '')
  const [metric, setMetric] = useState(initial?.metric ?? '')
  const [skillsInput, setSkillsInput] = useState((initial?.skills ?? []).join(', '))
  const [roleId, setRoleId] = useState<string>(initial?.role_id ?? NO_ROLE_VALUE)
  const [roles, setRoles] = useState<RoleOption[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .get<Array<{ id: string; company: string; title: string }>>('/career-base/roles')
      .then((rs) => setRoles(rs.map((r) => ({ id: r.id, company: r.company, title: r.title }))))
      .catch(() => setRoles([]))
  }, [])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!title.trim()) {
      setError('Title is required.')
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
      setError(err instanceof ApiError ? err.message : 'Failed to save achievement')
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{initial ? 'Edit achievement' : 'Add achievement'}</DialogTitle>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ach-title">Title</Label>
            <Input
              id="ach-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              maxLength={300}
              placeholder="Led migration of 40-service monolith to microservices"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ach-context">Context (optional)</Label>
            <Textarea
              id="ach-context"
              value={context}
              onChange={(e) => setContext(e.target.value)}
              rows={3}
              maxLength={2000}
              placeholder="What was the situation? Scope, team, constraints."
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="ach-metric">Impact / metric (optional)</Label>
            <Input
              id="ach-metric"
              value={metric}
              onChange={(e) => setMetric(e.target.value)}
              maxLength={600}
              placeholder="Cut p95 latency 60%, saved $180k/yr"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="ach-skills">Skills (comma-separated)</Label>
              <Input
                id="ach-skills"
                value={skillsInput}
                onChange={(e) => setSkillsInput(e.target.value)}
                placeholder="systems design, leadership"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ach-role">Role (optional)</Label>
              <Select value={roleId} onValueChange={setRoleId}>
                <SelectTrigger id="ach-role">
                  <SelectValue placeholder="—" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NO_ROLE_VALUE}>(not tied to a role)</SelectItem>
                  {roles.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {r.title} at {r.company}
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

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? 'Saving…' : initial ? 'Save changes' : 'Add achievement'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
