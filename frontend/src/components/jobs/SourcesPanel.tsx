import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronRight, Loader2 } from 'lucide-react'
import type { CvProvenance, ProvenanceBullet } from '../../types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/**
 * Sources panel (plan Step 3, 2026-09-06): the claim-provenance verifier's
 * read of the tailored CV, next to the role-placements panel. Collapsed
 * with a one-line summary; a clean CV shows a quiet positive line, not a
 * warning. Unsourced (high/medium confidence) and overreaching bullets are
 * listed with the verifier's note; a bullet whose text no longer appears
 * in the editor reads "edited by you". Low-confidence unsourced lines are
 * listed as "unsure" and never count toward the export interstitial.
 */
type Props = {
  provenance: CvProvenance | null
  stale: boolean
  md: string
  busy: boolean
  hasCv: boolean
  open: boolean
  onOpenChange: (open: boolean) => void
  onCheck: () => void
}

function normalise(s: string): string {
  return s.replace(/[*_`]/g, '').replace(/\s+/g, ' ').trim()
}

export function confidentUnsourced(p: CvProvenance | null): number {
  if (!p) return 0
  return p.bullets.filter((b) => !b.source_id && b.confidence === 'high').length + p.summary.overreach
}

export default function SourcesPanel({ provenance, stale, md, busy, hasCv, open, onOpenChange, onCheck }: Props) {
  const { t } = useTranslation()
  if (!hasCv) return null
  const p = provenance
  const editorText = normalise(md)
  const edited = (b: ProvenanceBullet) => !editorText.includes(normalise(b.text))
  const overreach = p ? p.bullets.filter((b) => b.overreach) : []
  const unsourced = p ? p.bullets.filter((b) => !b.source_id && !b.overreach && b.confidence !== 'low') : []
  const unsure = p ? p.bullets.filter((b) => !b.source_id && !b.overreach && b.confidence === 'low') : []
  const sourced = p ? p.bullets.filter((b) => b.source_id && !b.overreach) : []
  const clean = p !== null && p.summary.bullets > 0 && overreach.length === 0 && unsourced.length === 0
  const findings = overreach.length + unsourced.length

  const summaryLine = () => {
    if (busy) return t('jobs.tailoring.sources.checking')
    if (!p) return null
    if (p.summary.unchecked) return t('jobs.tailoring.sources.unchecked')
    if (p.summary.bullets === 0) return t('jobs.tailoring.sources.none')
    if (clean) return t('jobs.tailoring.sources.clean', { count: p.summary.bullets })
    return t('jobs.tailoring.sources.summary', { sourced: p.summary.sourced, count: p.summary.bullets })
  }

  const row = (b: ProvenanceBullet, i: number) => (
    <li key={i} className="px-3 py-2 text-sm">
      <p className={cn('text-foreground', edited(b) && 'line-through decoration-muted-foreground/50 text-muted-foreground')}>{b.text}</p>
      <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        {b.role_heading && <span className="text-faint">{b.role_heading}</span>}
        {b.note && <span>{b.note}</span>}
        <span className="text-faint">{t(`jobs.tailoring.sources.confidence.${b.confidence}` as 'jobs.tailoring.sources.confidence.high')}</span>
        {edited(b) && <span className="text-primary">{t('jobs.tailoring.sources.editedByYou')}</span>}
      </p>
    </li>
  )

  return (
    <div className="rounded-md border border-hairline bg-card mb-3">
      <div className="flex items-center gap-2 px-3 py-2">
        <button
          type="button"
          onClick={() => onOpenChange(!open)}
          className="flex flex-1 min-w-0 items-center gap-2 text-left text-sm text-muted-foreground hover:text-foreground transition-colors"
          aria-expanded={open}
        >
          {open ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />}
          <span className="shrink-0">{t('jobs.tailoring.sources.title')}</span>
          {summaryLine() && (
            <span className={cn('truncate', clean ? 'text-ok' : findings > 0 || p?.summary.unchecked ? 'text-foreground' : '')}>{summaryLine()}</span>
          )}
          {p && !busy && findings > 0 && !stale && (
            <Badge variant="secondary" className="ml-1 text-xs shrink-0 bg-attention-tint text-attention">{findings}</Badge>
          )}
        </button>
        <Button variant="outline" size="sm" className="h-7 text-xs shrink-0" onClick={onCheck} disabled={busy}>
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
          {t('jobs.tailoring.sources.check')}
        </Button>
      </div>
      {open && (
        <div className="border-t border-hairline">
          {stale && p && (
            <p className="px-3 py-2 text-xs text-attention bg-attention-tint">{t('jobs.tailoring.sources.stale')}</p>
          )}
          {!p && !busy && (
            <p className="px-3 py-3 text-sm text-muted-foreground">{t('jobs.tailoring.sources.none')}</p>
          )}
          {overreach.length > 0 && (
            <section>
              <p className="eyebrow px-3 pt-3 pb-1 text-attention">{t('jobs.tailoring.sources.overreachHeading')} · {overreach.length}</p>
              <ul className="divide-y divide-hairline">{overreach.map(row)}</ul>
            </section>
          )}
          {unsourced.length > 0 && (
            <section>
              <p className="eyebrow px-3 pt-3 pb-1 text-attention">{t('jobs.tailoring.sources.unsourcedHeading')} · {unsourced.length}</p>
              <ul className="divide-y divide-hairline">{unsourced.map(row)}</ul>
            </section>
          )}
          {unsure.length > 0 && (
            <section>
              <p className="eyebrow px-3 pt-3 pb-1">{t('jobs.tailoring.sources.confidence.low')} · {unsure.length}</p>
              <ul className="divide-y divide-hairline">{unsure.map(row)}</ul>
            </section>
          )}
          {sourced.length > 0 && (
            <details className="border-t border-hairline">
              <summary className="cursor-pointer px-3 py-2 text-xs text-muted-foreground hover:text-foreground">
                {t('jobs.tailoring.sources.showAll', { count: sourced.length })} — {t('jobs.tailoring.sources.sourced')}
              </summary>
              <ul className="divide-y divide-hairline">{sourced.map(row)}</ul>
            </details>
          )}
        </div>
      )}
    </div>
  )
}
