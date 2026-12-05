import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Pencil } from 'lucide-react'
import { Role } from './RoleEditModal'
import { Card, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { formatDate } from '@/lib/formatDate'

type Props = {
  role: Role
}

/** Read-only summary strip of the user's current role — sits at the top
 * of /grow-here so the user knows which role the development conversation
 * is about. Lighter-weight version of the RoleCard from CareerBase.
 */
export default function CurrentRoleSummary({ role }: Props) {
  const { t } = useTranslation()
  const startedDate = role.start_date
    ? formatDate(role.start_date, { month: 'short', year: 'numeric' })
    : null

  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex-1 min-w-0">
            <h3 className="font-medium tracking-tight text-foreground">{role.title}</h3>
            <p className="text-sm text-muted-foreground">
              {role.company}
              {role.location ? ` · ${role.location}` : ''}
            </p>
            {startedDate && (
              <p className="text-xs text-muted-foreground mt-0.5">
                {t('promotion.startedAt', { date: startedDate })}
              </p>
            )}
            {role.summary_bullets.length > 0 && (
              <ul className="list-disc pl-5 text-sm text-muted-foreground mt-2 space-y-0.5">
                {role.summary_bullets.slice(0, 4).map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            )}
          </div>
          <Button asChild variant="ghost" size="sm" className="shrink-0">
            <Link to="/career-base">
              <Pencil className="h-4 w-4" />
              {t('promotion.editRole')}
            </Link>
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
