import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'

/**
 * Article 50 EU AI Act transparency footer — the single shared
 * implementation (consolidates the former CareerCoach CoachPageFooter and
 * CoachChat inline copies).
 *
 * Three surface-accurate variants, because disclosures must be TRUE on
 * the surface that renders them:
 * - `coachChat.aiDisclosure` — interactive coach surfaces. Both sentences
 *   hold there: it's an AI chat AND the distress classifier runs on
 *   coach turns.
 * - `jobsMockInterview.aiDisclosure` — the mock interview. The
 *   automated-check sentence would be FALSE here (safety.py runs on
 *   coach contexts only), so this variant discloses the AI interviewer
 *   without it.
 * - `coachChat.aiGeneratedNote` — output states (syntheses, session
 *   history): no live interaction, but the content on screen is
 *   AI-generated.
 *
 * The helpline line is unconditional in every variant — the
 * classifier-independent-helpline decision (docs/13-decisions.md) applies
 * to all of these surfaces, including ones no classifier watches.
 *
 * Prominence: the disclosure sentence renders at 11px full
 * muted-foreground (partial Art. 50(5) mitigation — whether this is
 * "clear and distinguishable" enough remains a counsel item in docs/17).
 */

type DisclosureKey =
  | 'coachChat.aiDisclosure'
  | 'coachChat.aiGeneratedNote'
  | 'jobsMockInterview.aiDisclosure'

export default function AiDisclosureFooter({
  disclosureKey = 'coachChat.aiDisclosure',
  className,
}: {
  disclosureKey?: DisclosureKey
  className?: string
}) {
  const { t } = useTranslation()
  return (
    <div className={cn('text-center', className)}>
      <p className="text-[11px] text-muted-foreground">{t(disclosureKey)}</p>
      <p className="text-[10px] text-muted-foreground/70">
        {t('coachChat.helplineFooterPrefix')}{' '}
        <a
          href="https://findahelpline.com"
          target="_blank"
          rel="noreferrer noopener"
          className="underline hover:text-foreground"
        >
          findahelpline.com
        </a>
      </p>
    </div>
  )
}
