import { useEffect, useState } from 'react'
import { Check } from 'lucide-react'
import { api } from '../api'
import { Profile } from '../types'
import { FEATURES, FAQ } from '../content/marketing'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export default function Billing() {
  const [profile, setProfile] = useState<Profile | null>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
  }, [])

  const status = profile?.subscription_status ?? null

  return (
    <div className="p-6 max-w-2xl mx-auto space-y-10">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold text-foreground">Subscription</h1>
        {status && (
          <Badge variant={status === 'active' ? 'default' : 'secondary'}>
            {status === 'active' ? 'Active' : 'Inactive'}
          </Badge>
        )}
      </div>

      <Card>
        <CardContent className="p-6">
          <div className="flex items-start justify-between mb-4 gap-4">
            <div>
              <p className="text-xs uppercase tracking-wide text-muted-foreground mb-1">Clarumen Pro</p>
              <div className="text-3xl font-semibold text-foreground">
                €29
                <span className="text-base font-normal text-muted-foreground"> / month</span>
              </div>
            </div>
            {status === 'active' && <Badge>Current plan</Badge>}
          </div>

          <ul className="space-y-2 mb-6">
            {FEATURES.map((f) => (
              <li key={f} className="flex items-start gap-2 text-sm text-foreground">
                <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                {f}
              </li>
            ))}
          </ul>

          <Button asChild>
            <a href="mailto:noreply@example.com?subject=Manage%20Clarumen%20subscription">
              {status === 'active' ? 'Manage subscription' : 'Get started'}
            </a>
          </Button>
          <p className="text-xs text-muted-foreground mt-3">
            Payment handled via email for now. Stripe self-service coming soon.
          </p>
        </CardContent>
      </Card>

      <div>
        <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide mb-4">
          FAQ
        </h2>
        <div className="space-y-5">
          {FAQ.map(({ q, a }) => (
            <div key={q}>
              <p className="text-sm font-medium text-foreground mb-1">{q}</p>
              <p className="text-sm text-muted-foreground">{a}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
