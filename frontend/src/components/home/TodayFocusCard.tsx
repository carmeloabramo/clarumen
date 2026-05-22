import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'

export type FocusTile = { label: string; sub: string; href: string }

export default function TodayFocusCard({ tiles }: { tiles: FocusTile[] }) {
  const { t } = useTranslation()
  if (tiles.length === 0) return null
  return (
    <Card className="border-hairline shadow-xs">
      <CardContent className="p-5 space-y-4">
        <p className="text-sm font-medium text-foreground">{t('home.todayFocus.prompt')}</p>
        <div className="grid gap-2 sm:grid-cols-2 md:grid-cols-3">
          {tiles.map((tile) => (
            <Link
              key={tile.href + tile.label}
              to={tile.href}
              className="group rounded-md border border-hairline p-3 hover:border-primary hover:bg-accent/40 transition-colors"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-medium text-foreground">{tile.label}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{tile.sub}</p>
                </div>
                <ArrowRight className="h-4 w-4 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0" />
              </div>
            </Link>
          ))}
        </div>
      </CardContent>
    </Card>
  )
}
