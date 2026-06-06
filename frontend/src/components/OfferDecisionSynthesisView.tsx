import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronRight, Sparkle } from 'lucide-react'
import { Job } from '../types'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import MarkdownView from './MarkdownView'

export type OfferDecisionSynthesis = {
  kind: 'offer_decision'
  value_fit_matrix: Array<{
    criterion: string
    // Battery v2 (migrations 0143/0144): the synthesis emits `work_value`
    // (O*NET WIP 6-value enum). Stored pre-v3 syntheses carry
    // `schwartz_value` — both stay readable forever, render prefers new.
    work_value?: string | null
    schwartz_value?: string | null
    offer_scores: Array<{ job_id: string; score: number; rationale: string }>
  }>
  per_offer_risks: Array<{
    job_id: string
    risks: Array<{ description: string; mitigation: string }>
  }>
  premortem_narratives: Array<{ job_id: string; narrative: string }>
  due_diligence_questions: Array<{ job_id: string; questions: string[] }>
  recommended_lean: { job_id: string | null; rationale_md: string }
}

type Props = {
  synthesis: OfferDecisionSynthesis
  offers: Job[]
}

export default function OfferDecisionSynthesisView({ synthesis, offers }: Props) {
  const { t } = useTranslation()

  const offerLabel = (jobId: string) => {
    const j = offers.find((o) => o.id === jobId)
    if (!j) return jobId.slice(0, 8)
    return `${j.title || '(untitled)'} @ ${j.company || '—'}`
  }

  return (
    <div className="space-y-4">
      {/* Recommended lean — top of the page so users see it first */}
      {synthesis.recommended_lean && (
        <Card className="border-primary/40 bg-accent/40">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkle className="h-4 w-4 text-primary" />
              {t('offerDecision.recommendedLeanTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {synthesis.recommended_lean.job_id && (
              <p className="text-sm font-medium text-foreground">
                {offerLabel(synthesis.recommended_lean.job_id)}
              </p>
            )}
            <div className="text-sm text-foreground">
              <MarkdownView value={synthesis.recommended_lean.rationale_md} />
            </div>
          </CardContent>
        </Card>
      )}

      {/* Value-fit matrix */}
      {synthesis.value_fit_matrix.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{t('offerDecision.valueFitTitle')}</CardTitle>
          </CardHeader>
          <CardContent>
            <ValueFitMatrix matrix={synthesis.value_fit_matrix} offers={offers} />
          </CardContent>
        </Card>
      )}

      {/* Per-offer risks */}
      {synthesis.per_offer_risks.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{t('offerDecision.risksTitle')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {synthesis.per_offer_risks.map((entry) => (
              <div key={entry.job_id}>
                <p className="text-sm font-medium text-foreground mb-1">
                  {offerLabel(entry.job_id)}
                </p>
                <ul className="space-y-1.5">
                  {entry.risks.map((r, i) => (
                    <li key={i} className="text-sm">
                      <p className="text-foreground">— {r.description}</p>
                      {r.mitigation && (
                        <p className="text-xs text-muted-foreground italic ml-3">
                          {t('offerDecision.mitigation')}: {r.mitigation}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Pre-mortem narratives */}
      {synthesis.premortem_narratives.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{t('offerDecision.premortemTitle')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {synthesis.premortem_narratives.map((entry) => (
              <PremortemCard
                key={entry.job_id}
                label={offerLabel(entry.job_id)}
                narrative={entry.narrative}
              />
            ))}
          </CardContent>
        </Card>
      )}

      {/* Due diligence questions */}
      {synthesis.due_diligence_questions.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{t('offerDecision.dueDiligenceTitle')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {synthesis.due_diligence_questions.map((entry) => (
              <div key={entry.job_id}>
                <p className="text-sm font-medium text-foreground mb-1">
                  {offerLabel(entry.job_id)}
                </p>
                <ul className="space-y-1 list-disc pl-5">
                  {entry.questions.map((q, i) => (
                    <li key={i} className="text-sm text-foreground">
                      {q}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function ValueFitMatrix({
  matrix,
  offers,
}: {
  matrix: OfferDecisionSynthesis['value_fit_matrix']
  offers: Job[]
}) {
  const { t } = useTranslation()
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th className="py-2 pr-3 font-medium">{t('offerDecision.criterionHeader')}</th>
            {offers.map((o) => (
              <th key={o.id} className="py-2 px-2 font-medium whitespace-nowrap">
                {o.company || '(unknown)'}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={i} className="border-t border-hairline">
              <td className="py-2 pr-3 align-top">
                <p className="text-foreground">{row.criterion}</p>
                {(row.work_value ?? row.schwartz_value) && (
                  <Badge variant="outline" className="mt-1 text-xs">
                    {(row.work_value ?? row.schwartz_value)!.replace(/_/g, ' ')}
                  </Badge>
                )}
              </td>
              {offers.map((o) => {
                const score = row.offer_scores.find((s) => s.job_id === o.id)
                return (
                  <td key={o.id} className="py-2 px-2 align-top">
                    {score ? (
                      <div>
                        <ScoreDots score={score.score} />
                        <p className="text-xs text-muted-foreground mt-1">{score.rationale}</p>
                      </div>
                    ) : (
                      <span className="text-xs text-muted-foreground">—</span>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ScoreDots({ score }: { score: number }) {
  return (
    <div className="flex gap-0.5">
      {[1, 2, 3, 4, 5].map((n) => (
        <span
          key={n}
          className={cn(
            'h-2 w-2 rounded-full',
            n <= score ? 'bg-primary' : 'bg-muted-foreground/20',
          )}
        />
      ))}
    </div>
  )
}

function PremortemCard({ label, narrative }: { label: string; narrative: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="border border-hairline rounded-md">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center gap-2 px-3 py-2 text-left text-sm font-medium text-foreground hover:bg-muted/40"
      >
        {open ? (
          <ChevronDown className="h-4 w-4" />
        ) : (
          <ChevronRight className="h-4 w-4" />
        )}
        {label}
      </button>
      {open && (
        <p className="px-3 pb-3 text-sm text-muted-foreground whitespace-pre-wrap">
          {narrative}
        </p>
      )}
    </div>
  )
}
