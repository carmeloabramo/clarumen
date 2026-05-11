import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Profile } from '../types'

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
    return <div className="p-6 text-neutral-400 text-sm">Loading…</div>
  }

  const action = computeNextAction(profile, summary)
  const jobsTotal = summary.jobs_by_tier.a + summary.jobs_by_tier.b + summary.jobs_by_tier.c

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-8">
      {/* Greeting */}
      <div className="flex items-center justify-between">
        <p className="text-2xl font-semibold text-neutral-900">
          {greeting()}, {profile.name}.
        </p>
        {profile.intent_path && (
          <span className="text-xs font-medium px-2.5 py-1 rounded bg-brand-50 text-brand-700 capitalize">
            {profile.intent_path}
          </span>
        )}
      </div>

      {/* Next action hero card */}
      <Link
        to={action.href}
        className="block bg-brand-700 hover:bg-brand-800 transition-colors rounded-lg p-8 text-white"
      >
        <p className="text-xs text-brand-200 uppercase tracking-wide mb-2">Next step</p>
        <p className="text-xl font-semibold mb-1">{action.label}</p>
        <p className="text-sm text-brand-200">{action.sub}</p>
      </Link>

      {/* Status grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="border border-neutral-200 rounded-lg p-4">
          <p className="text-xs text-neutral-500 mb-1">Career Base</p>
          <p className="font-semibold text-neutral-900">{summary.career_base_filled ? 'Ready' : 'Empty'}</p>
        </div>
        <div className="border border-neutral-200 rounded-lg p-4">
          <p className="text-xs text-neutral-500 mb-1">Master CVs</p>
          <p className="font-semibold text-neutral-900">{summary.strategy_counts.cvs}</p>
        </div>
        <div className="border border-neutral-200 rounded-lg p-4">
          <p className="text-xs text-neutral-500 mb-1">Jobs tracked</p>
          <p className="font-semibold text-neutral-900">{jobsTotal}</p>
        </div>
        <div className="border border-neutral-200 rounded-lg p-4">
          <p className="text-xs text-neutral-500 mb-1">Tier A roles</p>
          <p className="font-semibold text-neutral-900">{summary.jobs_by_tier.a}</p>
        </div>
      </div>

      {/* Recent activity */}
      {summary.recent_activity.length > 0 && (
        <div>
          <h2 className="text-xs font-semibold text-neutral-400 uppercase tracking-wide mb-3">
            Recent activity
          </h2>
          <div className="divide-y divide-neutral-100">
            {summary.recent_activity.map((item, i) => (
              <Link
                key={i}
                to={item.href}
                className="flex items-center justify-between py-3 group"
              >
                <span className="text-sm text-neutral-700 group-hover:text-brand-700 transition-colors">
                  {item.label}
                </span>
                <span className="text-xs text-neutral-400">
                  {new Date(item.ts).toLocaleDateString()}
                </span>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
