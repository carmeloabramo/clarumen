import { MessageCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { strongestSignals, type Signal } from '@/lib/testNextSteps'
import type { TestKind } from '../types'

const PARTS = ['lookFor', 'ask', 'think'] as const

/** "What to do with this" under a test result: fixed, reviewed texts for the
 * one or two strongest results, and a way into the coach. The coach button
 * goes to /coach, not the Your Career drawer, whose coach is told to stay on
 * roles and achievements. */
export default function TestNextSteps({ testKind, scores }: {
  testKind: TestKind
  scores: Record<string, number>
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const signals = strongestSignals(testKind, scores)

  const dimName = (s: Signal) =>
    t(`personalityTests.tests.${testKind}.dims.${s.dim}` as 'personalityTests.tests.big5.dims.O')
  const label = (s: Signal) =>
    s.band === 'low' ? t('personalityTests.nextSteps.low', { dim: dimName(s) }) : dimName(s)
  // Low self-efficacy gets a small step to take, not a kind of job to look for.
  const partLabel = (s: Signal, part: (typeof PARTS)[number]) =>
    part === 'lookFor' && testKind === 'work_agency' && s.band === 'low'
      ? t('personalityTests.nextSteps.tryIt')
      : t(`personalityTests.nextSteps.${part}`)

  const talk = () => {
    const test = t(`personalityTests.tests.${testKind}.name` as 'personalityTests.tests.big5.name')
    const focusSeed = signals.length
      ? t('personalityTests.nextSteps.msg', { test, dims: signals.map(label).join(', ') })
      : t('personalityTests.nextSteps.msgNone', { test })
    navigate('/coach', { state: { focusSeed } })
  }

  return (
    <div className="mt-5 rounded-lg border border-hairline bg-muted/40 p-4">
      <h3 className="text-sm font-semibold text-foreground">{t('personalityTests.nextSteps.heading')}</h3>
      {signals.length === 0 && (
        <p className="mt-2 text-sm text-muted-foreground">{t('personalityTests.nextSteps.none')}</p>
      )}
      {signals.map((s) => (
        <div key={s.dim} className="mt-3">
          <p className="text-sm font-medium text-foreground">{label(s)}</p>
          <dl className="mt-1 space-y-1 text-sm">
            {PARTS.map((part) => (
              <div key={part} className="sm:flex sm:gap-3">
                <dt className="shrink-0 text-muted-foreground sm:w-44">{partLabel(s, part)}</dt>
                <dd className="text-foreground">
                  {t(`personalityTests.tests.${testKind}.nextSteps.${s.dim}.${s.band}.${part}` as 'personalityTests.tests.big5.nextSteps.O.high.ask')}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
      <Button size="sm" variant="outline" className="mt-4" onClick={talk}>
        <MessageCircle className="h-4 w-4" />
        {t('personalityTests.nextSteps.cta')}
      </Button>
      <p className="mt-3 text-xs text-muted-foreground">{t('personalityTests.nextSteps.usedIn')}</p>
    </div>
  )
}
