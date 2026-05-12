import { useEffect, useState } from 'react'
import MDEditor from '@uiw/react-md-editor'
import { useTheme } from 'next-themes'
import { api } from '../api'
import { CV_SLOTS, CVSlot, JobDetail, MasterCV } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

type Props = { job: JobDetail; onChange: () => void }

export default function CoverLetterView({ job, onChange }: Props) {
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [variant, setVariant] = useState<CVSlot>(
    (job.cv_variant_used as CVSlot) ||
      ((job.assessment_json?.overall.recommended_cv_slot as CVSlot) ?? 'slot_1')
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { resolvedTheme } = useTheme()

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const availableSlots = CV_SLOTS.filter(
    (s) => cvs.find((c) => c.variant === s)?.content_md?.trim()
  )

  const run = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/jobs/${job.id}/cover-letter`, { variant })
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <Select value={variant} onValueChange={(v) => setVariant(v as CVSlot)}>
          <SelectTrigger className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {(availableSlots.length ? availableSlots : CV_SLOTS).map((s) => {
              const cv = cvs.find((c) => c.variant === s)
              const label = cv?.title?.trim() || s.replace('_', ' ')
              return <SelectItem key={s} value={s}>{label}</SelectItem>
            })}
          </SelectContent>
        </Select>
        <Button onClick={run} disabled={busy} size="sm">
          {busy ? 'Generating…' : job.cover_letter_md ? 'Regenerate' : 'Generate'}
        </Button>
        <p className="text-xs text-muted-foreground ml-2">
          ≤350-word cover letter body. You add the salutation and sign-off.
        </p>
      </div>
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}
      {job.cover_letter_md ? (
        <Card>
          <CardContent
            className="p-4"
            data-color-mode={resolvedTheme === 'dark' ? 'dark' : 'light'}
          >
            <MDEditor.Markdown
              source={job.cover_letter_md}
              style={{ background: 'transparent' }}
            />
          </CardContent>
        </Card>
      ) : (
        <p className="text-muted-foreground text-sm">Nothing yet.</p>
      )}
    </div>
  )
}
