import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Sparkles, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { isFlagSet, setLocalFlag } from '@/lib/localFlags'

const STORAGE_KEY = 'clarumen_welcome_dismissed_at'

export default function WelcomeBanner() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(() => !isFlagSet(STORAGE_KEY))

  if (!open) return null

  const dismiss = () => {
    setLocalFlag(STORAGE_KEY)
    setOpen(false)
  }

  return (
    <Card className="border-hairline bg-accent/40 shadow-xs">
      <CardContent className="p-5 flex items-start gap-4">
        <Sparkles className="h-5 w-5 text-primary shrink-0 mt-0.5" aria-hidden="true" />
        <div className="flex-1 space-y-2">
          <p className="text-sm font-medium text-foreground">{t('home.welcome.headline')}</p>
          <p className="text-xs text-muted-foreground">{t('home.welcome.body')}</p>
          <div className="flex items-center gap-2 pt-1">
            <Button asChild size="sm">
              <Link to="/help">{t('home.welcome.cta')}</Link>
            </Button>
            <Button variant="ghost" size="sm" onClick={dismiss}>
              {t('home.welcome.dismiss')}
            </Button>
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={dismiss}
          aria-label={t('home.welcome.dismiss')}
          className="shrink-0 -mt-1 -mr-1 h-7 w-7"
        >
          <X className="h-4 w-4" />
        </Button>
      </CardContent>
    </Card>
  )
}
