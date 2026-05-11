import { useEffect, useState } from 'react'
import { api } from '../api'
import { Profile } from '../types'

const FEATURES = [
  'Career Base — full career history, structured and searchable',
  'AI Career Coach — guided strategy sessions that compound over time',
  'Strategy Library — master CVs, achievement bank, positioning statement',
  'Job assessment and tailored CV generation',
  'Personality insights integrated into coaching',
  'LinkedIn profile generation from your strategy library',
  'PDF export for every tailored CV',
  'All your data is yours — full JSON export anytime',
]

const FAQ = [
  {
    q: 'Can I cancel anytime?',
    a: 'Yes. Send us an email and we will cancel immediately. No lock-in, no questions asked.',
  },
  {
    q: 'What happens to my data if I cancel?',
    a: 'Your profile and all data remain accessible for 30 days. You can export a full copy at any time from Settings → Export your data.',
  },
  {
    q: 'Is there a refund policy?',
    a: 'If you are not satisfied within the first 14 days, email us for a full refund.',
  },
  {
    q: 'How is this different from a CV builder?',
    a: 'Clarumen works upstream of the CV. It helps you understand what you want, where to go, and how to communicate your value — the CV is one output of that process, not the starting point.',
  },
]

export default function Billing() {
  const [profile, setProfile] = useState<Profile | null>(null)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then(setProfile).catch(() => null)
  }, [])

  const status = profile?.subscription_status ?? null

  return (
    <div className="p-6 max-w-2xl mx-auto space-y-10">
      <div>
        <h1 className="text-2xl font-semibold mb-1">Subscription</h1>
        {status && (
          <span
            className={`inline-flex items-center px-2.5 py-0.5 rounded text-xs font-medium ${
              status === 'active'
                ? 'bg-brand-50 text-brand-800'
                : 'bg-amber-50 text-amber-800'
            }`}
          >
            {status === 'active' ? 'Active' : 'Inactive'}
          </span>
        )}
      </div>

      {/* Pricing card */}
      <div className="border border-neutral-200 rounded-lg p-6">
        <div className="flex items-start justify-between mb-4">
          <div>
            <p className="text-xs uppercase tracking-wide text-neutral-500 mb-1">Clarumen Pro</p>
            <div className="text-3xl font-semibold text-neutral-900">
              €29
              <span className="text-base font-normal text-neutral-500"> / month</span>
            </div>
          </div>
          {status === 'active' && (
            <span className="text-xs bg-brand-50 text-brand-700 px-2 py-1 rounded font-medium">
              Current plan
            </span>
          )}
        </div>

        <ul className="space-y-2 mb-6">
          {FEATURES.map((f) => (
            <li key={f} className="flex items-start gap-2 text-sm text-neutral-700">
              <span className="text-brand-600 mt-0.5 shrink-0">✓</span>
              {f}
            </li>
          ))}
        </ul>

        <a
          href="mailto:hello@clarumen.com?subject=Manage%20Clarumen%20subscription"
          className="inline-block bg-brand-700 text-white text-sm rounded px-5 py-2.5 hover:bg-brand-800 transition-colors"
        >
          {status === 'active' ? 'Manage subscription' : 'Get started'}
        </a>
        <p className="text-xs text-neutral-400 mt-3">
          Payment handled via email for now. Stripe self-service coming soon.
        </p>
      </div>

      {/* FAQ */}
      <div>
        <h2 className="text-sm font-semibold text-neutral-700 uppercase tracking-wide mb-4">
          FAQ
        </h2>
        <div className="space-y-5">
          {FAQ.map(({ q, a }) => (
            <div key={q}>
              <p className="text-sm font-medium text-neutral-800 mb-1">{q}</p>
              <p className="text-sm text-neutral-500">{a}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
