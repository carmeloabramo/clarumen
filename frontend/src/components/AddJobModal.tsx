import { useState } from 'react'
import UpgradePrompt from './UpgradePrompt'
import { parseQuotaError, type QuotaError } from '../lib/quotaErrors'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { useNavigate } from 'react-router-dom'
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
import { Textarea } from '@/components/ui/textarea'

type Props = {
  onClose: () => void
  onCreated: () => void
}

// Mirror of the backend ExtractUrlResponse (app/api/jobs.py). `ok=false` carries
// a machine-readable `reason` we map to a hint; the server never returns an
// error status for a fetch outcome, so this rides on a normal 200.
type ExtractUrlResponse = {
  ok: boolean
  text: string
  title: string | null
  company: string | null
  method: string | null
  reason: string | null
  truncated: boolean
}

// Sources whose ToS forbid automated access — mirror of the backend deny-list
// (config.url_extract_deny_domains). Frontend copy is a convenience so we can
// warn the user *before* they click Fetch; the server is still the real gate.
const UNSUPPORTED_HOSTS = ['linkedin.com', 'indeed.com', 'glassdoor.com']

// Pull the hostname from a possibly scheme-less paste ("linkedin.com/jobs/1").
function parseHost(raw: string): string | null {
  const tryParse = (s: string): string | null => {
    try {
      return new URL(s).hostname.toLowerCase().replace(/\.$/, '')
    } catch {
      return null
    }
  }
  const trimmed = raw.trim()
  return tryParse(trimmed) ?? tryParse(`https://${trimmed}`)
}

function isUnsupportedUrl(raw: string): boolean {
  const host = parseHost(raw)
  if (!host) return false
  return UNSUPPORTED_HOSTS.some((d) => host === d || host.endsWith(`.${d}`))
}

// 409 from POST /jobs when the job is already in the list
// (backend services/job_dedup.py). Nothing was added or charged.
type DuplicateJob = {
  code: 'duplicate_job'
  job_id: string
  title: string
  company: string
  created_at: string
}

function parseDuplicate(e: unknown): DuplicateJob | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null
  const d = e.detail as Partial<DuplicateJob> | undefined
  return d && d.code === 'duplicate_job' && typeof d.job_id === 'string' ? (d as DuplicateJob) : null
}

export default function AddJobModal({ onClose, onCreated }: Props) {
  const { t } = useTranslation()
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [fetching, setFetching] = useState(false)
  const [fetchNote, setFetchNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [quota, setQuota] = useState<QuotaError | null>(null)
  const [duplicate, setDuplicate] = useState<DuplicateJob | null>(null)
  const navigate = useNavigate()

  // Known-unsupported source (LinkedIn/Indeed/Glassdoor): warn up front and
  // block Fetch so the user goes straight to pasting the text instead of
  // burning a round-trip we'd reject anyway.
  const unsupported = isUnsupportedUrl(url)

  // Pull the job ad off a pasted URL and prefill the textarea for review. The
  // user still submits via the normal create path below — this only fills the
  // box, it never creates the job. A failed/unsupported fetch leaves manual
  // paste fully working.
  const fetchFromUrl = async () => {
    if (!url.trim() || unsupported) return
    setFetching(true)
    setFetchNote(null)
    setError(null)
    try {
      const res = await api.post<ExtractUrlResponse>('/jobs/extract-url', { url })
      if (res.ok) {
        setText(res.text)
        if (res.truncated) toast.info(t('components.addJobModal.fetchTruncated'))
      } else {
        setFetchNote(
          res.reason === 'unsupported_source'
            ? t('components.addJobModal.fetchUnsupported')
            : t('components.addJobModal.fetchFailed'),
        )
      }
    } catch {
      setFetchNote(t('components.addJobModal.fetchFailed'))
    } finally {
      setFetching(false)
    }
  }

  const create = async (allowDuplicate: boolean) => {
    setBusy(true)
    setError(null)
    setDuplicate(null)
    try {
      await api.post('/jobs', { source_url: url, raw_text: text, allow_duplicate: allowDuplicate })
      onCreated()
    } catch (e) {
      const dup = parseDuplicate(e)
      const q = dup ? null : parseQuotaError(e)
      if (dup) setDuplicate(dup)
      else if (q) setQuota(q)
      else setError((e as Error).message)
      setBusy(false)
    }
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    void create(false)
  }

  const openExisting = (id: string) => {
    onClose()
    navigate(`/jobs/${id}`)
  }

  return (
    <ResponsiveDialog open onOpenChange={(open) => !open && onClose()}>
      <ResponsiveDialogContent className="max-w-2xl">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{t('components.addJobModal.title')}</ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="source-url">{t('components.addJobModal.sourceUrlLabel')}</Label>
            <div className="flex gap-2">
              <Input
                id="source-url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder={t('components.addJobModal.sourceUrlPlaceholder')}
                className="flex-1"
              />
              <Button
                type="button"
                variant="secondary"
                onClick={fetchFromUrl}
                disabled={fetching || !url.trim() || unsupported}
              >
                {fetching
                  ? t('components.addJobModal.fetching')
                  : t('components.addJobModal.fetchButton')}
              </Button>
            </div>
            {unsupported ? (
              <p className="text-sm text-muted-foreground">
                {t('components.addJobModal.fetchUnsupported')}
              </p>
            ) : (
              fetchNote && <p className="text-sm text-muted-foreground">{fetchNote}</p>
            )}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="job-text">{t('components.addJobModal.jobTextLabel')}</Label>
            <Textarea
              id="job-text"
              value={text}
              onChange={(e) => setText(e.target.value)}
              required
              rows={14}
              placeholder={t('components.addJobModal.jobTextPlaceholder')}
              className="font-mono"
            />
          </div>
          {duplicate && (
            <div
              role="status"
              className="space-y-2 rounded-md border border-border bg-muted/50 p-3 text-sm"
            >
              <p className="font-medium">{t('components.addJobModal.duplicateTitle')}</p>
              <p className="text-muted-foreground">
                {t('components.addJobModal.duplicateBody', {
                  job: [duplicate.title, duplicate.company].filter(Boolean).join(', ') || '—',
                  date: new Date(duplicate.created_at).toLocaleDateString(),
                })}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button type="button" size="sm" onClick={() => openExisting(duplicate.job_id)}>
                  {t('components.addJobModal.duplicateOpen')}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => void create(true)}
                >
                  {t('components.addJobModal.duplicateAddAnyway')}
                </Button>
              </div>
            </div>
          )}
          {quota && <UpgradePrompt error={quota} className="mb-1" />}
          {error && <p className="text-sm text-destructive">{error}</p>}
          <ResponsiveDialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              {t('components.addJobModal.cancel')}
            </Button>
            <Button type="submit" disabled={busy || text.length < 10}>
              {busy ? t('components.addJobModal.importing') : t('components.addJobModal.add')}
            </Button>
          </ResponsiveDialogFooter>
        </form>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
