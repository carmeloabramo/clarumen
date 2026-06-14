import { useTranslation } from 'react-i18next'
import { Sparkles } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

type Props = {
  onSynthesise: () => void
  onDismiss: () => void
  loading: boolean
}

/**
 * Inline "ready to synthesise" offer, rendered as the latest item in the coach
 * message stream so it reads like a coach turn.
 *
 * The standalone Synthesise button beside the input is structurally missable
 * (NN/G: controls beside the chat input get used far less than affordances in
 * the stream, and a static button can't signal *when* it's worth pressing), so
 * the coach offers the payoff inline once the session is deep enough.
 * CareerCoach fires it on a layered trigger (GROW 'will' stage OR a turn-count
 * fallback) and keeps the side button as a quiet backstop. Purely presentational.
 */
export default function CoachSynthesisOffer({ onSynthesise, onDismiss, loading }: Props) {
  const { t } = useTranslation()
  return (
    <Card className="border-primary/30 bg-primary/5" role="status" aria-live="polite">
      <CardContent className="p-4 flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="flex-1 flex items-start gap-2.5 min-w-0">
          <Sparkles className="h-4 w-4 mt-0.5 shrink-0 text-primary" aria-hidden />
          <p className="text-sm text-foreground/90 leading-relaxed">
            {t('careerCoach.synthesisOffer.body')}
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Button size="sm" onClick={onSynthesise} disabled={loading}>
            {t('careerCoach.synthesisOffer.cta')}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={onDismiss}
            disabled={loading}
            className="text-muted-foreground hover:text-foreground"
          >
            {t('careerCoach.synthesisOffer.dismiss')}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
