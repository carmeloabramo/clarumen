import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowRight,
  MessageSquare,
  Home,
  KanbanSquare,
  Briefcase,
  MessageCircle,
  Brain,
  Settings,
  Scale,
  Sprout,
  Handshake,
  Compass,
  UserRound,
  Users,
  Plug,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import FeedbackDialog from '../components/FeedbackDialog'
import { useSurfaceView } from '../hooks/useSurfaceView'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { SectionCard } from '@/components/app/SectionCard'
import { AppCredit } from '@/components/AppCredit'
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
  | 'board'
  | 'home'
  | 'profile'
  | 'personality'
  | 'settings'
  | 'myCoach'
  | 'decideOffer'
  | 'growHere'
  | 'negotiate'
  | 'roleFit'
  | 'connectApps'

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
    | 'help.sections.profile.title'
    | 'help.sections.settings.title'
    | 'help.sections.myCoach.title'
    | 'help.sections.decideOffer.title'
    | 'help.sections.growHere.title'
    | 'help.sections.negotiate.title'
    | 'help.sections.roleFit.title'
    | 'help.sections.connectApps.title'
  body:
    | 'help.sections.careerBase.body'
    | 'help.sections.strategy.body'
    | 'help.sections.coach.body'
    | 'help.sections.personality.body'
    | 'help.sections.board.body'
    | 'help.sections.home.body'
    | 'help.sections.profile.body'
    | 'help.sections.settings.body'
    | 'help.sections.myCoach.body'
    | 'help.sections.decideOffer.body'
    | 'help.sections.growHere.body'
    | 'help.sections.negotiate.body'
    | 'help.sections.roleFit.body'
    | 'help.sections.connectApps.body'
}

type Entry = { key: SectionKey; href: string; Icon: LucideIcon; i18n: SectionStrings }

const strings = (key: SectionKey): SectionStrings =>
  ({
    title: `help.sections.${key}.title`,
    body: `help.sections.${key}.body`,
  }) as SectionStrings

/** The four rooms, in the rail's order (2026-09-06 restructure). These lead
 * the page as a 2×2 grid because they are where the work happens; the coach
 * is the companion to all four. */
const ROOMS: ReadonlyArray<Entry> = [
  { key: 'careerBase', href: '/career-base', Icon: Briefcase, i18n: strings('careerBase') },
  { key: 'strategy', href: '/strategy', Icon: Compass, i18n: strings('strategy') },
  { key: 'coach', href: '/coach', Icon: MessageCircle, i18n: strings('coach') },
  { key: 'board', href: '/board', Icon: KanbanSquare, i18n: strings('board') },
]

/** Everything else that has a page. Kept — the rail carries them, but Help is
 * the index, and dropping a destination from the index is how it stops being
 * findable. Assessments now point at the Career Base tab. */
const ELSEWHERE: ReadonlyArray<Entry> = [
  { key: 'home', href: '/home', Icon: Home, i18n: strings('home') },
  { key: 'profile', href: '/profile', Icon: UserRound, i18n: strings('profile') },
  { key: 'personality', href: '/career-base?tab=how', Icon: Brain, i18n: strings('personality') },
  { key: 'settings', href: '/settings', Icon: Settings, i18n: strings('settings') },
  { key: 'myCoach', href: '/settings#my-coach', Icon: Users, i18n: strings('myCoach') },
  { key: 'connectApps', href: '/settings#connected', Icon: Plug, i18n: strings('connectApps') },
]

/** The four situational programs. Surfaced contextually (offer banner,
 * promotion nudge, Negotiate button, "Talk it through" on a fit report) and
 * as cards on the Coach page; this is their standing index. */
const PROGRAMS: ReadonlyArray<Entry> = [
  { key: 'decideOffer', href: '/decide-offer', Icon: Scale, i18n: strings('decideOffer') },
  { key: 'growHere', href: '/grow-here', Icon: Sprout, i18n: strings('growHere') },
  { key: 'negotiate', href: '/negotiate-salary', Icon: Handshake, i18n: strings('negotiate') },
  { key: 'roleFit', href: '/role-fit', Icon: Compass, i18n: strings('roleFit') },
]

export default function Help() {
  const { t } = useTranslation()
  useSurfaceView('help')
  const [feedbackOpen, setFeedbackOpen] = useState(false)
  const reduce = useReducedMotion()

  // `animate`, not `whileInView`: this page has two stagger containers and the
  // lower one sits below the fold, where a viewport-triggered variant leaves
  // its children at opacity 0 until the user scrolls — which read as an empty
  // section in the first screenshot of it.
  const stagger = reduce
    ? {}
    : {
        initial: 'hidden' as const,
        animate: 'show' as const,
        variants: STAGGER_CONTAINER,
      }

  return (
    <PageContainer size="md" className="space-y-8">
      <PageHeader title={t('help.title')} description={t('help.subtitle')} divider={false} />

      <SectionCard title={t('help.intro.title')}>
        <p className="text-sm leading-relaxed text-foreground whitespace-pre-line">{t('help.intro.body')}</p>
      </SectionCard>

      {/* The four rooms — a 2×2 grid of cards, per the 2026-09-06 canvas. */}
      <motion.div className="grid gap-4 md:grid-cols-2" {...stagger}>
        {ROOMS.map(({ key, href, Icon, i18n }) => (
          <motion.div key={key} variants={reduce ? undefined : STAGGER_ITEM}>
            <Link
              to={href}
              className="group flex h-full flex-col gap-2 rounded-lg border border-hairline bg-card p-5 shadow-xs transition-colors hover:border-primary/40"
            >
              <div className="flex items-start justify-between gap-3">
                <span className="flex items-center gap-2.5 text-[15px] font-medium text-foreground">
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/8 text-primary">
                    <Icon className="h-4 w-4" />
                  </span>
                  {t(i18n.title)}
                </span>
                <span className="flex shrink-0 items-center gap-1 pt-1.5 text-xs font-medium text-muted-foreground transition-colors group-hover:text-primary">
                  {t('help.open')}
                  <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                </span>
              </div>
              <p className="text-[13.5px] leading-relaxed text-muted-foreground">{t(i18n.body)}</p>
            </Link>
          </motion.div>
        ))}
      </motion.div>

      <SectionCard title={t('help.fitScore.title')}>
        <p className="text-sm leading-relaxed text-foreground whitespace-pre-line">{t('help.fitScore.body')}</p>
      </SectionCard>

      {/* Situational programs — four across, matching the Coach page's cards. */}
      <section>
        <p className="eyebrow mb-3 px-1">{t('help.situationalLabel')}</p>
        <motion.div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" {...stagger}>
          {PROGRAMS.map(({ key, href, Icon, i18n }) => (
            <motion.div key={key} variants={reduce ? undefined : STAGGER_ITEM}>
              <Link
                to={href}
                className="group flex h-full flex-col gap-1.5 rounded-lg border border-hairline bg-card p-4 shadow-xs transition-colors hover:border-primary/40"
              >
                <Icon className="h-4 w-4 text-primary" aria-hidden />
                <span className="text-sm font-medium text-foreground">{t(i18n.title)}</span>
                <span className="text-xs leading-relaxed text-muted-foreground">{t(i18n.body)}</span>
              </Link>
            </motion.div>
          ))}
        </motion.div>
      </section>

      {/* Everything else with a page of its own. */}
      <section>
        <p className="eyebrow mb-3 px-1">{t('help.elsewhereLabel')}</p>
        <div className="divide-y divide-hairline overflow-hidden rounded-lg border border-hairline bg-card shadow-xs">
          {ELSEWHERE.map(({ key, href, Icon, i18n }) => (
            <Link
              key={key}
              to={href}
              className="group flex items-center gap-3 px-4 py-3 transition-colors hover:bg-accent/30"
            >
              <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-foreground">{t(i18n.title)}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">{t(i18n.body)}</p>
              </div>
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden />
            </Link>
          ))}
        </div>
      </section>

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

      <AppCredit className="text-center text-muted-foreground" />

      <FeedbackDialog open={feedbackOpen} onOpenChange={setFeedbackOpen} />
    </PageContainer>
  )
}
