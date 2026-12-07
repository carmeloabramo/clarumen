import { useTranslation } from 'react-i18next'
import { Compass } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export type PlaybackDirection = {
  slot: string
  title: string
  rationale: string
  target_audience?: string
}

type Props = {
  directions: PlaybackDirection[]
  /** Opens the full review screen (achievement library, positioning, save). */
  onOpenFull: () => void
}

/**
 * Playback mode: the directions the coach reflected back, rendered in the
 * conversation right under the coach turn that introduced them, the way a
 * human coach plays back what they heard. The conversation continues below;
 * the coach's next turn asks which direction resonates. Saving happens on the
 * full review screen, reached from here. Purely presentational.
 */
export default function CoachDirectionsMessage({ directions, onOpenFull }: Props) {
  const { t } = useTranslation()
  if (directions.length === 0) return null
  return (
    <div className="flex justify-start">
      <div className="max-w-[75%] w-full space-y-2" role="group" aria-label={t('careerCoach.playback.label')}>
        {directions.map((d, i) => (
          <Card key={d.slot} className="border-primary/30 bg-primary/5">
            <CardContent className="p-4 space-y-1.5">
              <div className="flex items-center gap-2">
                <Compass className="h-4 w-4 shrink-0 text-primary" aria-hidden />
                <p className="text-sm font-medium text-foreground">
                  {i + 1}. {d.title}
                </p>
              </div>
              {/* The rationale quotes the person in « » - their own words back. */}
              <p className="text-sm text-foreground/90 leading-relaxed">{d.rationale}</p>
              {d.target_audience && (
                <p className="text-xs text-muted-foreground">
                  {t('careerCoach.playback.audience', { audience: d.target_audience })}
                </p>
              )}
            </CardContent>
          </Card>
        ))}
        <Button variant="outline" size="sm" onClick={onOpenFull} className="text-xs">
          {t('careerCoach.playback.openFull')}
        </Button>
      </div>
    </div>
  )
}
