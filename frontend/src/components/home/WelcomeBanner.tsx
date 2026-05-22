import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Sparkles, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

const STORAGE_KEY = 'clarumen_welcome_dismissed_at'

export default function WelcomeBanner() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === null
    } catch {
      return true
    }
  })

  if (!open) return null

  const dismiss = () => {
    try {
      localStorage.setItem(STORAGE_KEY, new Date().toISOString())
    } catch {
      // localStorage unavailable (private mode, etc.) — fall through to hide anyway.
    }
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
