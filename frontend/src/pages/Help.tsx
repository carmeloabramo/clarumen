import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowRight,
  MessageSquare,
  Home,
  KanbanSquare,
  Briefcase,
  Library,
  MessageCircle,
  Brain,
  Settings,
  Scale,
  Sprout,
  Handshake,
  Compass,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import FeedbackDialog from '../components/FeedbackDialog'
import { useSurfaceView } from '../hooks/useSurfaceView'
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
  | 'roleFit'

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
    | 'help.sections.roleFit.title'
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
    | 'help.sections.roleFit.body'
}

// The four situational programs are surfaced contextually (offer banner,
// promotion nudge, Negotiate button, "Discuss with coach" on a fit report)
// — this is their only standing index, for users who dismissed the nudge or
// want to prepare ahead. They render under a "situational" label, after the
// seven core sections.
const SITUATIONAL_HEAD: SectionKey = 'decideOffer'

const SECTIONS: ReadonlyArray<{ key: SectionKey; href: string; Icon: LucideIcon; i18n: SectionStrings }> = [
  { key: 'home', href: '/home', Icon: Home, i18n: { title: 'help.sections.home.title', body: 'help.sections.home.body' } },
  { key: 'board', href: '/board', Icon: KanbanSquare, i18n: { title: 'help.sections.board.title', body: 'help.sections.board.body' } },
  { key: 'careerBase', href: '/career-base', Icon: Briefcase, i18n: { title: 'help.sections.careerBase.title', body: 'help.sections.careerBase.body' } },
  { key: 'strategy', href: '/strategy', Icon: Library, i18n: { title: 'help.sections.strategy.title', body: 'help.sections.strategy.body' } },
  { key: 'coach', href: '/coach', Icon: MessageCircle, i18n: { title: 'help.sections.coach.title', body: 'help.sections.coach.body' } },
  { key: 'personality', href: '/personality', Icon: Brain, i18n: { title: 'help.sections.personality.title', body: 'help.sections.personality.body' } },
  { key: 'settings', href: '/settings', Icon: Settings, i18n: { title: 'help.sections.settings.title', body: 'help.sections.settings.body' } },
  { key: 'decideOffer', href: '/decide-offer', Icon: Scale, i18n: { title: 'help.sections.decideOffer.title', body: 'help.sections.decideOffer.body' } },
  { key: 'growHere', href: '/grow-here', Icon: Sprout, i18n: { title: 'help.sections.growHere.title', body: 'help.sections.growHere.body' } },
  { key: 'negotiate', href: '/negotiate-salary', Icon: Handshake, i18n: { title: 'help.sections.negotiate.title', body: 'help.sections.negotiate.body' } },
  { key: 'roleFit', href: '/role-fit', Icon: Compass, i18n: { title: 'help.sections.roleFit.title', body: 'help.sections.roleFit.body' } },
]

export default function Help() {
  const { t } = useTranslation()
  useSurfaceView('help')
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const reduce = useReducedMotion()

  return (
    <PageContainer size="sm" className="space-y-8">
      <PageHeader title={t('help.title')} description={t('help.subtitle')} divider={false} />

      <SectionCard title={t('help.intro.title')}>
        <p className="text-sm leading-relaxed text-foreground whitespace-pre-line">{t('help.intro.body')}</p>
      </SectionCard>

      <SectionCard title={t('help.fitScore.title')}>
        <p className="text-sm leading-relaxed text-foreground whitespace-pre-line">{t('help.fitScore.body')}</p>
      </SectionCard>

      <motion.div
        className="space-y-3"
        {...(reduce ? {} : {
          initial: 'hidden',
          whileInView: 'show',
          viewport: { once: true, margin: '-80px' },
          variants: STAGGER_CONTAINER,
        })}
      >
        {SECTIONS.map(({ key, href, Icon, i18n }) => (
          <Fragment key={key}>
            {key === SITUATIONAL_HEAD && (
              <motion.p
                variants={reduce ? undefined : STAGGER_ITEM}
                className="px-1 pt-3 text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground"
              >
                {t('help.situationalLabel')}
              </motion.p>
            )}
            <motion.div variants={reduce ? undefined : STAGGER_ITEM}>
              <Link
                to={href}
                className="group flex items-center gap-4 rounded-lg border border-hairline bg-card px-4 py-3.5 shadow-xs transition-colors hover:border-primary/40 hover:bg-accent/30"
              >
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/8 text-primary">
                  <Icon className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-foreground">{t(i18n.title)}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{t(i18n.body)}</p>
                </div>
                <span className="flex shrink-0 items-center gap-1 text-xs font-medium text-muted-foreground transition-colors group-hover:text-primary">
                  {t('help.open')}
                  <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                </span>
              </Link>
            </motion.div>
          </Fragment>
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
