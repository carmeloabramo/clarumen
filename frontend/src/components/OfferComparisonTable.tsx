import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ExternalLink } from 'lucide-react'
import { Job } from '../types'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'

type Props = {
  offers: Job[]
}

/** Read-only side-by-side comparison of the user's current job offers.
 * The user's source of truth for "what am I comparing" — sits above the
 * coach chat panel on /decide-offer. Click on a card to open the full
 * job detail in a new tab.
 */
export default function OfferComparisonTable({ offers }: Props) {
  const { t } = useTranslation()

  if (offers.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">{t('offerDecision.noOffersYet')}</p>
    )
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
      {offers.map((j) => {
        const compRange =
          j.comp_min !== null || j.comp_max !== null
            ? `${j.comp_min ?? '?'}–${j.comp_max ?? '?'} ${j.currency ?? ''}`.trim()
            : '—'
        return (
          <Card key={j.id} className="border-hairline shadow-xs">
            <CardContent className="p-4 space-y-2">
              <div>
                <h3 className="font-medium tracking-tight text-foreground">
                  {j.title || t('jobs.detail.untitled')}
                </h3>
                <p className="text-sm text-muted-foreground">
                  {j.company}
                  {j.location ? ` · ${j.location}` : ''}
                </p>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                {j.fit_score !== null && (
                  <Badge variant="secondary">
                    {t('jobs.board.fitBadge', { score: j.fit_score })}
                  </Badge>
                )}
                {j.tier && (
                  <Badge variant="outline">
                    {t('jobs.board.tierBadge', { tier: j.tier })}
                  </Badge>
                )}
                {j.energy_rating !== null && (
                  <Badge variant="outline">
                    {t('offerDecision.interestBadge', { value: j.energy_rating })}
                  </Badge>
                )}
              </div>
              <div className="text-xs text-muted-foreground">
                <div>
                  <span className="font-medium">{t('jobs.detail.overview.comp')}:</span> {compRange}
                </div>
                {j.notes && (
                  <div className="mt-1 line-clamp-3">
                    <span className="font-medium">{t('jobs.detail.overview.notes')}:</span>{' '}
                    {j.notes}
                  </div>
                )}
              </div>
              <Link
                to={`/jobs/${j.id}`}
                className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
              >
                <ExternalLink className="h-3 w-3" />
                {t('offerDecision.openJobDetail')}
              </Link>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}
