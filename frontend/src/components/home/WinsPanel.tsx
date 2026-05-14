import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Send, Calendar, Trophy, MessageCircle } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'

type Win = { kind: string; label: string; ts: string; href: string | null }

const ICONS = {
  application: Send,
  interview: Calendar,
  achievement: Trophy,
  coach_session_closed: MessageCircle,
} as const

export default function WinsPanel({ wins }: { wins: Win[] }) {
  const { t } = useTranslation()
  return (
    <Card>
      <CardContent className="p-5">
        <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-3">
          {t('home.wins.title')}
        </h3>
        {wins.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('home.wins.empty')}</p>
        ) : (
          <ul className="space-y-2">
            {wins.map((w) => {
              const Icon = (ICONS as Record<string, typeof Send>)[w.kind] ?? Trophy
              const inner = (
                <div className="flex items-start gap-3 text-sm">
                  <Icon className="h-4 w-4 mt-0.5 shrink-0 text-muted-foreground" />
                  <span className="text-foreground">{w.label}</span>
                </div>
              )
              return (
                <li key={`${w.kind}-${w.ts}`}>
                  {w.href ? (
                    <Link to={w.href} className="block hover:opacity-80 transition-opacity">
                      {inner}
                    </Link>
                  ) : (
                    inner
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
