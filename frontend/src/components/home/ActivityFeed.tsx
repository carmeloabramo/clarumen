import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'

type ActivityItem = { kind: string; label: string; ts: string; href: string | null }

type Props = {
  items: ActivityItem[]
  sinceLabel?: string | null
}

const KIND_BADGE_KEYS = {
  application: 'home.activity.kinds.application',
  interview: 'home.activity.kinds.interview',
  achievement: 'home.activity.kinds.achievement',
  coach_session_closed: 'home.activity.kinds.coachClosed',
} as const

const KIND_BADGE_TONE: Record<string, string> = {
  application: 'bg-accent text-foreground',
  interview: 'bg-primary/15 text-primary',
  achievement: 'bg-accent text-foreground',
  coach_session_closed: 'bg-muted text-muted-foreground',
}

function formatWhen(ts: string, lang: string): string {
  const d = new Date(ts)
  if (isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat(lang, { weekday: 'short', day: 'numeric', month: 'short' }).format(d)
}

export default function ActivityFeed({ items, sinceLabel }: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language || 'en'
  return (
    <section className="rounded-lg border border-hairline bg-card shadow-xs">
      <header className="flex items-baseline justify-between gap-3 px-5 pt-5 pb-3">
        <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          {sinceLabel ?? t('home.activity.title')}
        </h2>
        <Link
          to="/board"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-primary transition-colors"
        >
          {t('home.activity.seeAll')}
          <ArrowRight className="h-3 w-3" />
        </Link>
      </header>
      {items.length === 0 ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">{t('home.activity.empty')}</p>
      ) : (
        <ul className="divide-y divide-hairline">
          {items.map((it) => {
            const badgeKey = (KIND_BADGE_KEYS as Record<string, string>)[it.kind]
            const badge = badgeKey ? t(badgeKey as 'home.activity.kinds.application') : it.kind
            const tone = KIND_BADGE_TONE[it.kind] ?? 'bg-muted text-muted-foreground'
            const when = formatWhen(it.ts, lang)
            const inner = (
              <div className="grid grid-cols-[88px_1fr_auto] items-center gap-3 px-5 py-3">
                <span className="text-xs text-muted-foreground tabular-nums">{when}</span>
                <p className="text-sm text-foreground leading-snug">{it.label}</p>
                <span className={`inline-flex shrink-0 rounded px-2 py-0.5 text-[11px] font-medium ${tone}`}>
                  {badge}
                </span>
              </div>
            )
            return (
              <li key={`${it.kind}-${it.ts}`}>
                {it.href ? (
                  <Link to={it.href} className="block hover:bg-accent/30 transition-colors">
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
    </section>
  )
}
