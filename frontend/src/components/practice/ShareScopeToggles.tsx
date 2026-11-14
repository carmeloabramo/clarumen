import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { Switch } from '@/components/ui/switch'
import { Label } from '@/components/ui/label'
import { SHARE_SCOPES } from '@/lib/practice'
import type { ShareFlags, ShareScope } from '@/types'

/** Explicit map (not template keys) so a new scope without copy fails tsc. */
const SCOPE_COPY = {
  share_profile: { label: 'myCoach.scopes.profile.label', hint: 'myCoach.scopes.profile.hint' },
  share_strategy: { label: 'myCoach.scopes.strategy.label', hint: 'myCoach.scopes.strategy.hint' },
  share_search: { label: 'myCoach.scopes.search.label', hint: 'myCoach.scopes.search.hint' },
} as const satisfies Record<ShareScope, { label: string; hint: string }>

/** The three client-controlled share switches plus the plain "never shared"
 * statement. Controlled; the parent decides when a change is persisted. */
export function ShareScopeToggles({
  value,
  onChange,
  disabled = false,
}: {
  value: ShareFlags
  onChange: (scope: ShareScope, next: boolean) => void
  disabled?: boolean
}) {
  const { t } = useTranslation()
  const uid = useId()
  return (
    <div>
      <ul className="divide-y divide-hairline">
        {SHARE_SCOPES.map((scope) => {
          const id = `${uid}-${scope}`
          return (
            <li key={scope} className="flex items-start justify-between gap-4 py-3">
              <div className="min-w-0">
                <Label htmlFor={id} className="text-sm font-medium text-foreground">
                  {t(SCOPE_COPY[scope].label)}
                </Label>
                <p id={`${id}-hint`} className="mt-0.5 text-xs text-muted-foreground">
                  {t(SCOPE_COPY[scope].hint)}
                </p>
              </div>
              <Switch
                id={id}
                checked={value[scope]}
                onCheckedChange={(next) => onChange(scope, next)}
                disabled={disabled}
                aria-describedby={`${id}-hint`}
                className="mt-0.5"
              />
            </li>
          )
        })}
      </ul>
      <p className="mt-3 rounded-md bg-secondary px-3 py-2 text-xs text-muted-foreground">
        {t('myCoach.neverShared')}
      </p>
    </div>
  )
}
