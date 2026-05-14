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

const SECTIONS: ReadonlyArray<{ key: SectionKey; href: string }> = [
  { key: 'careerBase', href: '/career-base' },
  { key: 'strategy', href: '/strategy' },
  { key: 'coach', href: '/coach' },
  { key: 'personality', href: '/personality' },
  { key: 'board', href: '/board' },
  { key: 'home', href: '/home' },
  { key: 'settings', href: '/settings' },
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
        {SECTIONS.map(({ key, href }) => (
          <Card key={key}>
            <CardHeader>
              <CardTitle>{t(`help.sections.${key}.title`)}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-foreground whitespace-pre-line">
                {t(`help.sections.${key}.body`)}
              </p>
              <Button asChild variant="outline" size="sm">
                <Link to={href}>
                  {t(`help.sections.${key}.cta`)}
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
