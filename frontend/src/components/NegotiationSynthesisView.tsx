import { useTranslation } from 'react-i18next'
import { Coins, Shield, Zap, MessageSquare, FileText } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import MarkdownView from './MarkdownView'

export type NegotiationSynthesis = {
  kind: 'negotiation'
  target_range: {
    currency: string
    floor: string
    anchor: string
    stretch: string
    rationale_md: string
  }
  batna: {
    summary: string
    strength: 'strong' | 'moderate' | 'weak'
    walk_away: string
  }
  levers: Array<{
    lever: string
    category: 'base' | 'equity' | 'bonus' | 'benefits' | 'title' | 'scope' | 'start_date' | 'other'
    ask: string
    justification: string
  }>
  anticipated_pushback: Array<{ objection: string; response: string }>
  script_md: string
}

type Props = {
  synthesis: NegotiationSynthesis
}

export default function NegotiationSynthesisView({ synthesis }: Props) {
  const { t } = useTranslation()
  const { target_range, batna, levers, anticipated_pushback, script_md } = synthesis
  const ccy = target_range.currency ? `${target_range.currency} ` : ''

  return (
    <div className="space-y-4">
      {/* Target range */}
      <Card className="border-primary/40 bg-accent/40">
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Coins className="h-4 w-4 text-primary" />
            {t('negotiation.targetRangeTitle')}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-3 gap-2 text-center">
            <div>
              <p className="text-xs text-muted-foreground font-medium">
                {t('negotiation.floorLabel')}
              </p>
              <p className="text-sm text-foreground mt-0.5">{ccy}{target_range.floor || '—'}</p>
            </div>
            <div className="rounded-md bg-primary/10 py-1">
              <p className="text-xs text-primary font-medium">
                {t('negotiation.anchorLabel')}
              </p>
              <p className="text-base font-semibold text-foreground mt-0.5">
                {ccy}{target_range.anchor || '—'}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground font-medium">
                {t('negotiation.stretchLabel')}
              </p>
              <p className="text-sm text-foreground mt-0.5">
                {target_range.stretch ? `${ccy}${target_range.stretch}` : '—'}
              </p>
            </div>
          </div>
          {target_range.rationale_md && (
            <div className="text-xs border-t border-hairline pt-2">
              <MarkdownView value={target_range.rationale_md} />
            </div>
          )}
        </CardContent>
      </Card>

      {/* BATNA */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Shield className="h-4 w-4" />
            {t('negotiation.batnaTitle')}
            <Badge
              variant="outline"
              className={cn(
                'text-xs ml-1',
                batna.strength === 'strong' && 'border-primary text-primary',
                batna.strength === 'moderate' && 'border-attention text-attention',
                batna.strength === 'weak' && 'border-destructive text-destructive',
              )}
            >
              {t(`negotiation.strength.${batna.strength}` as const)}
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-sm text-foreground">{batna.summary}</p>
          {batna.walk_away && (
            <p className="text-xs text-foreground">
              <span className="text-muted-foreground font-medium">
                {t('negotiation.batnaWalkAway')}:
              </span>{' '}
              {batna.walk_away}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Levers */}
      {levers.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Zap className="h-4 w-4" />
              {t('negotiation.leversTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {levers.map((l) => (
              <div key={l.lever} className="border border-hairline rounded-md p-3">
                <div className="flex items-start justify-between gap-2 mb-1">
                  <p className="text-sm font-medium text-foreground">{l.lever}</p>
                  <Badge variant="outline" className="text-xs">
                    {t(`negotiation.category.${l.category}` as const)}
                  </Badge>
                </div>
                <p className="text-sm text-foreground">
                  <span className="text-muted-foreground font-medium">
                    {t('negotiation.leverAsk')}:
                  </span>{' '}
                  {l.ask}
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  <span className="font-medium">{t('negotiation.leverWhy')}:</span> {l.justification}
                </p>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Anticipated pushback */}
      {anticipated_pushback.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <MessageSquare className="h-4 w-4" />
              {t('negotiation.pushbackTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {anticipated_pushback.map((p) => (
              <div key={p.objection} className="border border-hairline rounded-md p-3">
                <p className="text-xs text-muted-foreground font-medium">
                  {t('negotiation.pushbackObjection')}
                </p>
                <p className="text-sm text-foreground mb-1.5">{p.objection}</p>
                <p className="text-xs text-muted-foreground font-medium">
                  {t('negotiation.pushbackResponse')}
                </p>
                <p className="text-sm text-foreground">{p.response}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Script markdown — copy-friendly */}
      {script_md && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <FileText className="h-4 w-4" />
              {t('negotiation.scriptTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm">
            <MarkdownView value={script_md} />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
