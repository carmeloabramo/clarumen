import { useTranslation } from 'react-i18next'
import { OUTCOME_REASON_KEYS } from '@/components/jobs/OutcomeChips'
import { safeHttpUrl } from '@/lib/safeUrl'

/**
 * Coach parity with MCP (coach_extractor v5): the five things a user can
 * tell the coach that land outside the strategy library. Each is shown on
 * the same accept/dismiss card as the other proposals; this file owns the
 * label, the accept button text and the card body for them.
 */
export type CaptureKind = 'job' | 'outcome' | 'credential' | 'testResult' | 'note' | 'jobNote'

const PLACEHOLDER = '00000000-0000-0000-0000-000000000000'

export function captureKind(p: {
  target_table: string
  field: string
  target_id: string
}): CaptureKind | null {
  if (p.target_table === 'jobs') return p.field === 'outcome' ? 'outcome' : 'job'
  if (p.target_table === 'credentials') return 'credential'
  if (p.target_table === 'external_test_results') return 'testResult'
  if (p.target_table === 'user_notes') return p.target_id === PLACEHOLDER ? 'note' : 'jobNote'
  return null
}

export const CAPTURE_LABEL_KEYS = {
  job: 'coachProposals.capture.label.job',
  outcome: 'coachProposals.capture.label.outcome',
  credential: 'coachProposals.capture.label.credential',
  testResult: 'coachProposals.capture.label.testResult',
  note: 'coachProposals.capture.label.note',
  jobNote: 'coachProposals.capture.label.jobNote',
} as const

export const CAPTURE_ACCEPT_KEYS = {
  job: 'coachProposals.capture.accept.job',
  outcome: 'coachProposals.capture.accept.outcome',
  credential: 'coachProposals.capture.accept.credential',
  testResult: 'coachProposals.capture.accept.testResult',
  note: 'coachProposals.capture.accept.note',
  jobNote: 'coachProposals.capture.accept.jobNote',
} as const

type Payload = Record<string, unknown>

function parse(raw: string | null): Payload {
  if (!raw) return {}
  try {
    const data = JSON.parse(raw)
    return data && typeof data === 'object' && !Array.isArray(data) ? (data as Payload) : {}
  } catch {
    return {}
  }
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

function jobLabel(title: unknown, company: unknown): string {
  return [str(title), str(company)].filter(Boolean).join(' · ')
}

export default function CoachCaptureBody({
  kind,
  proposedValue,
}: {
  kind: CaptureKind
  proposedValue: string | null
}) {
  const { t } = useTranslation()
  const v = parse(proposedValue)

  if (kind === 'job') {
    const url = safeHttpUrl(str(v.url))
    const text = str(v.text)
    return (
      <div className="mt-1 space-y-1">
        <p className="text-sm text-foreground font-medium">
          {jobLabel(v.title, v.company) || t('coachProposals.capture.untitledJob')}
        </p>
        {url && (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-primary underline break-all"
          >
            {url}
          </a>
        )}
        {text && <p className="text-xs text-muted-foreground line-clamp-3">{text}</p>}
        <p className="text-xs text-muted-foreground">{t('coachProposals.capture.jobHint')}</p>
      </div>
    )
  }

  if (kind === 'outcome') {
    const reason = str(v.outcome_reason)
    const reasonKey =
      reason in OUTCOME_REASON_KEYS
        ? OUTCOME_REASON_KEYS[reason as keyof typeof OUTCOME_REASON_KEYS]
        : null
    return (
      <div className="mt-1 space-y-1">
        <p className="text-sm text-foreground font-medium">{jobLabel(v.title, v.company)}</p>
        {reasonKey && <p className="text-sm text-foreground">{t(reasonKey)}</p>}
        {str(v.note) && <p className="text-xs text-muted-foreground italic">{str(v.note)}</p>}
      </div>
    )
  }

  if (kind === 'credential') {
    const meta = [str(v.issuer), str(v.issue_date)].filter(Boolean).join(' · ')
    return (
      <div className="mt-1">
        <p className="text-sm text-foreground font-medium">{str(v.name)}</p>
        {meta && <p className="text-xs text-muted-foreground">{meta}</p>}
      </div>
    )
  }

  if (kind === 'testResult') {
    const meta = [str(v.provider), str(v.taken_on)].filter(Boolean).join(' · ')
    return (
      <div className="mt-1 space-y-1">
        <p className="text-sm text-foreground font-medium">{str(v.test_name)}</p>
        {meta && <p className="text-xs text-muted-foreground">{meta}</p>}
        <p className="text-sm text-foreground whitespace-pre-wrap line-clamp-6">
          {str(v.summary)}
        </p>
      </div>
    )
  }

  // note / jobNote
  const onJob = kind === 'jobNote' ? jobLabel(v.job_title, v.job_company) : ''
  return (
    <div className="mt-1 space-y-1">
      {onJob && <p className="text-xs text-muted-foreground">{onJob}</p>}
      <p className="text-sm text-foreground whitespace-pre-wrap">{str(v.text)}</p>
    </div>
  )
}
