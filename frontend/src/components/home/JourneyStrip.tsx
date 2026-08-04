import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ChevronRight } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * The product's own 7-stage map — "Person → Self-understanding →
 * Direction → Positioning → Narrative → CV → Job" — rendered as a slim
 * chip chain, each stage linking to its closest surface (P2). Before
 * this existed, the clearest articulation of "what do I use, when" in
 * the whole product lived as prose on /help.
 *
 * Deliberately restrained placement: Home shows it only during
 * first-run (while the getting-started checklist is visible);
 * /programs shows it always as orientation.
 */

/** Typed-t literal tuples — codebase pattern (cf. Help.tsx SectionStrings).
 * Positioning / Narrative / CV all land on Strategy Library tabs: the
 * model has seven stages but six surfaces, and that mapping is honest —
 * three stages of the work produce Strategy Library assets. */
const STAGES = [
  { key: 'journey.stages.person', href: '/career-base' },
  { key: 'journey.stages.selfUnderstanding', href: '/personality' },
  { key: 'journey.stages.direction', href: '/coach' },
  { key: 'journey.stages.positioning', href: '/strategy?tab=positioning' },
  { key: 'journey.stages.narrative', href: '/strategy?tab=brief' },
  { key: 'journey.stages.cv', href: '/strategy?tab=cvs' },
  { key: 'journey.stages.job', href: '/board' },
] as const

export default function JourneyStrip({ className }: { className?: string }) {
  const { t } = useTranslation()
  return (
    <nav className={cn('min-w-0', className)} aria-label={t('journey.title')}>
      <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
        {t('journey.title')}
      </p>
      <ol className="flex flex-wrap items-center gap-y-1.5">
        {STAGES.map((stage, i) => (
          <li key={stage.key} className="flex items-center">
            {i > 0 && (
              <ChevronRight
                className="mx-0.5 h-3 w-3 shrink-0 text-muted-foreground/50"
                aria-hidden
              />
            )}
            <Link
              to={stage.href}
              className="rounded-full border border-hairline bg-card px-2.5 py-1 text-xs text-foreground/80 hover:border-primary/40 hover:text-primary transition-colors"
            >
              {t(stage.key)}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  )
}
