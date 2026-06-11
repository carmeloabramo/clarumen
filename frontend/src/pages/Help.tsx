import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight, MessageSquare } from 'lucide-react'
import { Button } from '@/components/ui/button'
import FeedbackDialog from '../components/FeedbackDialog'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { SectionCard } from '@/components/app/SectionCard'
import { motion, useReducedMotion, type Variants } from 'framer-motion'

const STAGGER_EASE = [0.16, 1, 0.3, 1] as const
const STAGGER_CONTAINER: Variants = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06 } },
}
const STAGGER_ITEM: Variants = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: STAGGER_EASE } },
}

type SectionKey =
  | 'careerBase'
  | 'strategy'
  | 'coach'
  | 'personality'
  | 'board'
  | 'home'
  | 'settings'
  | 'decideOffer'
  | 'growHere'
  | 'negotiate'

// Explicit translation-key map instead of template-literal lookups so the
// project's i18next.d.ts augmentation can validate every leaf at build
// time. Pattern established in the KanbanBoard postmortem.
type SectionStrings = {
  title:
    | 'help.sections.careerBase.title'
    | 'help.sections.strategy.title'
    | 'help.sections.coach.title'
    | 'help.sections.personality.title'
    | 'help.sections.board.title'
    | 'help.sections.home.title'
    | 'help.sections.settings.title'
    | 'help.sections.decideOffer.title'
    | 'help.sections.growHere.title'
    | 'help.sections.negotiate.title'
  body:
    | 'help.sections.careerBase.body'
    | 'help.sections.strategy.body'
    | 'help.sections.coach.body'
    | 'help.sections.personality.body'
    | 'help.sections.board.body'
    | 'help.sections.home.body'
    | 'help.sections.settings.body'
    | 'help.sections.decideOffer.body'
    | 'help.sections.growHere.body'
    | 'help.sections.negotiate.body'
  cta:
    | 'help.sections.careerBase.cta'
    | 'help.sections.strategy.cta'
    | 'help.sections.coach.cta'
    | 'help.sections.personality.cta'
    | 'help.sections.board.cta'
    | 'help.sections.home.cta'
    | 'help.sections.settings.cta'
    | 'help.sections.decideOffer.cta'
    | 'help.sections.growHere.cta'
    | 'help.sections.negotiate.cta'
}

const SECTIONS: ReadonlyArray<{ key: SectionKey; href: string; i18n: SectionStrings }> = [
  { key: 'home', href: '/home', i18n: { title: 'help.sections.home.title', body: 'help.sections.home.body', cta: 'help.sections.home.cta' } },
  { key: 'board', href: '/board', i18n: { title: 'help.sections.board.title', body: 'help.sections.board.body', cta: 'help.sections.board.cta' } },
  { key: 'careerBase', href: '/career-base', i18n: { title: 'help.sections.careerBase.title', body: 'help.sections.careerBase.body', cta: 'help.sections.careerBase.cta' } },
  { key: 'strategy', href: '/strategy', i18n: { title: 'help.sections.strategy.title', body: 'help.sections.strategy.body', cta: 'help.sections.strategy.cta' } },
  { key: 'coach', href: '/coach', i18n: { title: 'help.sections.coach.title', body: 'help.sections.coach.body', cta: 'help.sections.coach.cta' } },
  { key: 'personality', href: '/personality', i18n: { title: 'help.sections.personality.title', body: 'help.sections.personality.body', cta: 'help.sections.personality.cta' } },
  { key: 'settings', href: '/settings', i18n: { title: 'help.sections.settings.title', body: 'help.sections.settings.body', cta: 'help.sections.settings.cta' } },
  // The three situational programs are surfaced contextually (offer banner,
  // promotion nudge, Negotiate button) — this is their only standing index,
  // for users who dismissed the nudge or want to prepare ahead.
  { key: 'decideOffer', href: '/decide-offer', i18n: { title: 'help.sections.decideOffer.title', body: 'help.sections.decideOffer.body', cta: 'help.sections.decideOffer.cta' } },
  { key: 'growHere', href: '/grow-here', i18n: { title: 'help.sections.growHere.title', body: 'help.sections.growHere.body', cta: 'help.sections.growHere.cta' } },
  { key: 'negotiate', href: '/negotiate-salary', i18n: { title: 'help.sections.negotiate.title', body: 'help.sections.negotiate.body', cta: 'help.sections.negotiate.cta' } },
]

export default function Help() {
  const { t } = useTranslation()
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const reduce = useReducedMotion()

  return (
    <PageContainer size="sm" className="space-y-8">
      <PageHeader title={t('help.title')} description={t('help.subtitle')} divider={false} />

      <SectionCard title={t('help.intro.title')}>
        <p className="text-sm leading-relaxed text-foreground whitespace-pre-line">{t('help.intro.body')}</p>
      </SectionCard>

      <motion.div
        className="space-y-4"
        {...(reduce ? {} : {
          initial: 'hidden',
          whileInView: 'show',
          viewport: { once: true, margin: '-80px' },
          variants: STAGGER_CONTAINER,
        })}
      >
        {SECTIONS.map(({ key, href, i18n }) => (
          <motion.div key={key} variants={reduce ? undefined : STAGGER_ITEM}>
            <SectionCard title={t(i18n.title)}>
              <p className="text-sm leading-relaxed text-foreground whitespace-pre-line mb-4 max-w-prose">{t(i18n.body)}</p>
              <Button asChild variant="outline" size="sm">
                <Link to={href}>
                  {t(i18n.cta)}
                  <ArrowRight className="ml-2 h-4 w-4" />
                </Link>
              </Button>
            </SectionCard>
          </motion.div>
        ))}
      </motion.div>

      <SectionCard padding="md" className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-foreground">{t('help.footer.stillStuck')}</p>
          <p className="text-xs text-muted-foreground mt-1 max-w-prose">{t('help.footer.body')}</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => setFeedbackOpen(true)} className="shrink-0">
          <MessageSquare className="mr-2 h-4 w-4" />
          {t('help.footer.sendFeedback')}
        </Button>
      </SectionCard>

      <FeedbackDialog open={feedbackOpen} onOpenChange={setFeedbackOpen} />
    </PageContainer>
  )
}
