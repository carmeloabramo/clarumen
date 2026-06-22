import { useTranslation } from 'react-i18next'
import { AlertCircle, CheckSquare, TrendingUp, TrendingDown, MessageCircle, Target } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export type RoleFitSynthesis = {
  kind: 'role_fit'
  recommendation: 'pursue' | 'stretch' | 'pass'
  headline: string
  rationale: string
  positioning_angle: string | null
  gaps_to_address: Array<{ gap: string; why_it_matters: string }>
  what_to_clarify: string[]
  tradeoffs: Array<{ gain: string; cost: string }>
}

// Error shapes the backend may emit instead of a full synthesis.
type SynthesisError =
  | { error: 'insufficient_depth' }
  | { error: 'distress_detected'; message: string }

type Props = {
  synthesis: RoleFitSynthesis | SynthesisError
}

function RecommendationBadge({ rec }: { rec: RoleFitSynthesis['recommendation'] }) {
  const { t } = useTranslation()
  const label = t(`roleFit.synthesis.recommendation.${rec}`)
  const classes = cn(
    'inline-flex items-center rounded-full px-3 py-1 text-sm font-medium',
    rec === 'pursue' && 'bg-primary/10 text-primary',
    rec === 'stretch' && 'bg-attention/10 text-attention',
    rec === 'pass' && 'bg-muted text-muted-foreground',
  )
  return <span className={classes}>{label}</span>
}

export default function RoleFitSynthesisView({ synthesis }: Props) {
  const { t } = useTranslation()

  // Error: not enough conversation depth
  if ('error' in synthesis && synthesis.error === 'insufficient_depth') {
    return (
      <Alert>
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>{t('roleFit.synthesis.error.insufficientDepthTitle')}</AlertTitle>
        <AlertDescription>{t('roleFit.synthesis.error.insufficientDepthBody')}</AlertDescription>
      </Alert>
    )
  }

  // Error: distress detected
  if ('error' in synthesis && synthesis.error === 'distress_detected') {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>{t('roleFit.synthesis.error.distressTitle')}</AlertTitle>
        <AlertDescription>{synthesis.message}</AlertDescription>
      </Alert>
    )
  }

  const s = synthesis as RoleFitSynthesis

  // Guard each list field: a truncated/partially-salvaged LLM payload may
  // return a non-array for these fields, which would crash .map(). Degrade
  // gracefully to an empty list rather than throwing.
  const gaps = Array.isArray(s.gaps_to_address) ? s.gaps_to_address : []
  const clarify = Array.isArray(s.what_to_clarify) ? s.what_to_clarify : []
  const tradeoffs = Array.isArray(s.tradeoffs) ? s.tradeoffs : []

  return (
    <div className="space-y-4">
      {/* Recommendation + headline — top anchor */}
      <Card className="border-primary/40 bg-accent/40">
        <CardContent className="p-5 space-y-3">
          <RecommendationBadge rec={s.recommendation} />
          <p className="text-lg font-medium text-foreground leading-snug">{s.headline}</p>
          <p className="text-sm text-foreground leading-relaxed">{s.rationale}</p>
        </CardContent>
      </Card>

      {/* Positioning angle — only when recommendation !== 'pass' */}
      {s.positioning_angle && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Target className="h-4 w-4 text-primary" />
              {t('roleFit.synthesis.positioningAngleTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-foreground leading-relaxed">{s.positioning_angle}</p>
          </CardContent>
        </Card>
      )}

      {/* Gaps to address */}
      {gaps.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{t('roleFit.synthesis.gapsTitle')}</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {gaps.map((g, i) => (
                <li key={i} className="space-y-0.5">
                  <p className="text-sm font-medium text-foreground">{g.gap}</p>
                  <p className="text-xs text-muted-foreground">{g.why_it_matters}</p>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* What to clarify */}
      {clarify.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckSquare className="h-4 w-4 text-primary" />
              {t('roleFit.synthesis.whatToClarifyTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1.5">
              {clarify.map((item, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-foreground">
                  <span className="text-muted-foreground select-none mt-0.5" aria-hidden>
                    ☐
                  </span>
                  {item}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* Tradeoffs */}
      {tradeoffs.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <MessageCircle className="h-4 w-4 text-primary" />
              {t('roleFit.synthesis.tradeoffsTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {tradeoffs.map((tr, i) => (
                <li key={i} className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div className="flex items-start gap-2">
                    <TrendingUp className="h-3.5 w-3.5 text-primary shrink-0 mt-0.5" aria-hidden />
                    <div>
                      <p className="text-[11px] uppercase tracking-wide text-muted-foreground font-medium mb-0.5">
                        {t('roleFit.synthesis.gain')}
                      </p>
                      <p className="text-sm text-foreground">{tr.gain}</p>
                    </div>
                  </div>
                  <div className="flex items-start gap-2">
                    <TrendingDown className="h-3.5 w-3.5 text-muted-foreground shrink-0 mt-0.5" aria-hidden />
                    <div>
                      <p className="text-[11px] uppercase tracking-wide text-muted-foreground font-medium mb-0.5">
                        {t('roleFit.synthesis.cost')}
                      </p>
                      <p className="text-sm text-foreground">{tr.cost}</p>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
