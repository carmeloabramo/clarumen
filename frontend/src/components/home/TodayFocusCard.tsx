import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'

export type FocusTile = { label: string; sub: string; href: string }

// Tiles arrive pre-ranked from buildFocusTiles (career base → coach →
// achievement → pipeline). Render the ranking instead of discarding it:
// one primary recommendation with its "why" line, the rest as quiet
// secondary links — an opinion, not a menu.
export default function TodayFocusCard({ tiles }: { tiles: FocusTile[] }) {
  const { t } = useTranslation()
  if (tiles.length === 0) return null
  const [primary, ...rest] = tiles
  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-4">
        <h2 className="text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
          {t('home.todayFocus.title')}
        </h2>
        <Link
          to={primary.href}
          className="group block rounded-md border border-primary/30 bg-primary/5 p-4 hover:border-primary hover:bg-primary/10 transition-colors"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-[15px] font-medium text-foreground">{primary.label}</p>
              <p className="text-[13px] text-muted-foreground mt-0.5">{primary.sub}</p>
            </div>
            <ArrowRight className="h-4 w-4 mt-1 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0" />
          </div>
        </Link>
        {rest.length > 0 && (
          <p className="text-[13px] leading-relaxed">
            <span className="text-muted-foreground">{t('home.todayFocus.also')}</span>{' '}
            {rest.map((tile, i) => (
              <span key={tile.href + tile.label}>
                <Link
                  to={tile.href}
                  className="text-foreground/80 underline underline-offset-2 decoration-muted-foreground/40 hover:text-primary hover:decoration-primary transition-colors"
                >
                  {tile.label}
                </Link>
                {i < rest.length - 1 && <span className="text-muted-foreground"> · </span>}
              </span>
            ))}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
