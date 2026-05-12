import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { api } from '../api'
import { Profile } from '../types'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

type HomeSummary = {
  career_base_filled: boolean
  strategy_counts: { cvs: number; achievements: number; positioning: number }
  open_coach_session_id: string | null
  jobs_by_tier: { a: number; b: number; c: number }
  recent_activity: Array<{ kind: string; label: string; ts: string; href: string }>
}

type NextAction = { label: string; sub: string; href: string }

function greeting(): string {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  return 'Good evening'
}

function computeNextAction(profile: Profile, summary: HomeSummary): NextAction {
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c
  if (!summary.career_base_filled) {
    return { label: 'Build your Career Base', sub: 'Start by documenting your career history', href: '/career-base' }
  }
  if (summary.open_coach_session_id) {
    return { label: 'Resume your coaching session', sub: 'Continue where you left off', href: '/coach' }
  }
  if (profile.intent_path === 'searcher') {
    return { label: 'Start a coaching session', sub: 'Think through your direction with your advisor', href: '/coach' }
  }
  if (jobsTotal === 0) {
    return { label: 'Add your first job', sub: 'Start tracking roles you are considering', href: '/board' }
  }
  return {
    label: 'Review your pipeline',
    sub: `${jobsTotal} role${jobsTotal === 1 ? '' : 's'} in progress`,
    href: '/board',
  }
}

export default function Home() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [summary, setSummary] = useState<HomeSummary | null>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
    api.get<HomeSummary>('/profiles/me/home-summary').then(setSummary).catch(() => null)
  }, [])

  if (!profile || !summary) {
    return (
      <div className="p-6 max-w-3xl mx-auto space-y-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map(i => <Skeleton key={i} className="h-20" />)}
        </div>
      </div>
    )
  }

  const action = computeNextAction(profile, summary)
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c

  const stats: Array<{ label: string; value: string | number }> = [
    { label: 'Career Base', value: summary.career_base_filled ? 'Ready' : 'Empty' },
    { label: 'Master CVs', value: summary.strategy_counts.cvs },
    { label: 'Jobs tracked', value: jobsTotal },
    { label: 'Tier A roles', value: summary.jobs_by_tier.a },
  ]

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-8">
      <div className="flex items-center justify-between">
        <p className="text-2xl font-semibold text-foreground">
          {greeting()}, {profile.name}.
        </p>
        {profile.intent_path && (
          <Badge variant="secondary" className="capitalize">
            {profile.intent_path}
          </Badge>
        )}
      </div>

      <Link
        to={action.href}
        className="group block rounded-lg p-8 text-primary-foreground bg-primary hover:bg-primary/90 transition-colors"
      >
        <p className="text-xs uppercase tracking-wide mb-2 opacity-80">Next step</p>
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xl font-semibold mb-1">{action.label}</p>
            <p className="text-sm opacity-80">{action.sub}</p>
          </div>
          <ArrowRight className="h-5 w-5 opacity-70 group-hover:translate-x-1 transition-transform" />
        </div>
      </Link>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {stats.map(stat => (
          <Card key={stat.label}>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground mb-1">{stat.label}</p>
              <p className="font-semibold text-foreground">{stat.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {summary.recent_activity.length > 0 && (
        <div>
          <h2 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-3">
            Recent activity
          </h2>
          <Card>
            <CardContent className="p-0 divide-y divide-border">
              {summary.recent_activity.map((item, i) => (
                <Link
                  key={i}
                  to={item.href}
                  className="flex items-center justify-between px-4 py-3 group hover:bg-accent transition-colors"
                >
                  <span className="text-sm text-foreground group-hover:text-primary transition-colors">
                    {item.label}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {new Date(item.ts).toLocaleDateString()}
                  </span>
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
