import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight, MessageSquare } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import FeedbackDialog from '../components/FeedbackDialog'

type SectionKey =
  | 'careerBase'
  | 'strategy'
  | 'coach'
  | 'personality'
  | 'board'
  | 'home'
  | 'settings'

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
  body:
    | 'help.sections.careerBase.body'
    | 'help.sections.strategy.body'
    | 'help.sections.coach.body'
    | 'help.sections.personality.body'
    | 'help.sections.board.body'
    | 'help.sections.home.body'
    | 'help.sections.settings.body'
  cta:
    | 'help.sections.careerBase.cta'
    | 'help.sections.strategy.cta'
    | 'help.sections.coach.cta'
    | 'help.sections.personality.cta'
    | 'help.sections.board.cta'
    | 'help.sections.home.cta'
    | 'help.sections.settings.cta'
}

const SECTIONS: ReadonlyArray<{ key: SectionKey; href: string; i18n: SectionStrings }> = [
  {
    key: 'careerBase',
    href: '/career-base',
    i18n: {
      title: 'help.sections.careerBase.title',
      body: 'help.sections.careerBase.body',
      cta: 'help.sections.careerBase.cta',
    },
  },
  {
    key: 'strategy',
    href: '/strategy',
    i18n: {
      title: 'help.sections.strategy.title',
      body: 'help.sections.strategy.body',
      cta: 'help.sections.strategy.cta',
    },
  },
  {
    key: 'coach',
    href: '/coach',
    i18n: {
      title: 'help.sections.coach.title',
      body: 'help.sections.coach.body',
      cta: 'help.sections.coach.cta',
    },
  },
  {
    key: 'personality',
    href: '/personality',
    i18n: {
      title: 'help.sections.personality.title',
      body: 'help.sections.personality.body',
      cta: 'help.sections.personality.cta',
    },
  },
  {
    key: 'board',
    href: '/board',
    i18n: {
      title: 'help.sections.board.title',
      body: 'help.sections.board.body',
      cta: 'help.sections.board.cta',
    },
  },
  {
    key: 'home',
    href: '/home',
    i18n: {
      title: 'help.sections.home.title',
      body: 'help.sections.home.body',
      cta: 'help.sections.home.cta',
    },
  },
  {
    key: 'settings',
    href: '/settings',
    i18n: {
      title: 'help.sections.settings.title',
      body: 'help.sections.settings.body',
      cta: 'help.sections.settings.cta',
    },
  },
]

export default function Help() {
  const { t } = useTranslation()
  const [feedbackOpen, setFeedbackOpen] = useState(false)

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-foreground">{t('help.title')}</h1>
        <p className="text-sm text-muted-foreground mt-1">{t('help.subtitle')}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t('help.intro.title')}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-foreground whitespace-pre-line">{t('help.intro.body')}</p>
        </CardContent>
      </Card>

      <div className="space-y-4">
        {SECTIONS.map(({ key, href, i18n }) => (
          <Card key={key}>
            <CardHeader>
              <CardTitle>{t(i18n.title)}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-foreground whitespace-pre-line">{t(i18n.body)}</p>
              <Button asChild variant="outline" size="sm">
                <Link to={href}>
                  {t(i18n.cta)}
                  <ArrowRight className="ml-2 h-4 w-4" />
                </Link>
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardContent className="p-5 flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-foreground">{t('help.footer.stillStuck')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('help.footer.body')}</p>
          </div>
          <Button variant="outline" size="sm" onClick={() => setFeedbackOpen(true)} className="shrink-0">
            <MessageSquare className="mr-2 h-4 w-4" />
            {t('help.footer.sendFeedback')}
          </Button>
        </CardContent>
      </Card>

      <FeedbackDialog open={feedbackOpen} onOpenChange={setFeedbackOpen} />
    </div>
  )
}
