import { useState } from 'react'
import { api } from '../api'
import { JobDetail } from '../types'

type Props = { job: JobDetail; onChange: () => void }

export default function AssessmentView({ job, onChange }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<'matches' | 'gaps'>('matches')

  const run = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/jobs/${job.id}/assess`)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const a = job.assessment_json

  if (!a) {
    return (
      <div className="bg-white border border-neutral-200 rounded p-6 text-center">
        <p className="text-neutral-600 mb-4">No assessment yet. The model will use all 3 master CVs, the achievement library, and your positioning doc to score this role.</p>
        <button onClick={run} disabled={busy} className="bg-brand-700 text-white rounded px-4 py-2 text-sm disabled:opacity-50 hover:bg-brand-800 transition-colors">
          {busy ? 'Assessing… (~30s)' : 'Run assessment'}
        </button>
        {error && <div className="text-red-600 text-sm mt-3">{error}</div>}
      </div>
    )
  }

  const copyTalkingPoints = () => {
    const lines: string[] = ['# Talking points (strong matches)']
    a.matches
      .filter((m) => m.strength === 'strong')
      .forEach((m) => {
        lines.push(`\n## ${m.requirement}`)
        m.evidence.forEach((e) => {
          lines.push(`- ${e.talking_point}`)
          if (e.quote) lines.push(`  > "${e.quote}" *(${e.source})*`)
        })
      })
    navigator.clipboard.writeText(lines.join('\n'))
  }

  return (
    <div className="space-y-4">
      <div className="bg-white border border-neutral-200 rounded p-4 flex items-start justify-between">
        <div>
          <div className="text-3xl font-semibold">{a.overall.fit_score} / 10</div>
          <div className="text-sm">Tier {a.overall.tier} · {a.overall.apply_recommendation.toUpperCase()} · CV: {a.overall.recommended_cv_slot}</div>
          <div className="text-sm text-neutral-700 mt-2 max-w-xl">{a.overall.rationale}</div>
          {a.hidden_signals.length > 0 && (
            <div className="text-xs text-neutral-500 mt-2">
              Hidden signals: {a.hidden_signals.join(' · ')}
            </div>
          )}
        </div>
        <div className="flex gap-2">
          <button onClick={copyTalkingPoints} className="text-sm bg-neutral-100 rounded px-3 py-1">Copy talking points</button>
          <button onClick={run} disabled={busy} className="text-sm bg-brand-700 text-white rounded px-3 py-1 disabled:opacity-50 hover:bg-brand-800 transition-colors">
            {busy ? 'Re-running…' : 'Re-assess'}
          </button>
        </div>
      </div>

      <div className="flex gap-1 border-b border-neutral-200">
        <button
          onClick={() => setView('matches')}
          className={`px-3 py-2 text-sm border-b-2 -mb-px ${view === 'matches' ? 'border-green-600 text-green-700' : 'border-transparent text-neutral-500'}`}
        >
          Matches ({a.matches.length})
        </button>
        <button
          onClick={() => setView('gaps')}
          className={`px-3 py-2 text-sm border-b-2 -mb-px ${view === 'gaps' ? 'border-amber-600 text-amber-700' : 'border-transparent text-neutral-500'}`}
        >
          Gaps ({a.gaps.length})
        </button>
      </div>

      {view === 'matches' && (
        <div className="space-y-2">
          {(['strong', 'moderate', 'weak'] as const).flatMap((s) =>
            a.matches.filter((m) => m.strength === s).map((m, i) => (
              <details key={`${s}-${i}`} className="bg-white border border-neutral-200 rounded p-3">
                <summary className="cursor-pointer flex items-center justify-between">
                  <span className="text-sm font-medium">{m.requirement}</span>
                  <span className={`text-xs rounded px-2 py-0.5 ${
                    s === 'strong' ? 'bg-green-100 text-green-800' :
                    s === 'moderate' ? 'bg-blue-100 text-blue-800' :
                    'bg-neutral-100 text-neutral-700'
                  }`}>{s}</span>
                </summary>
                <div className="mt-3 space-y-2 text-sm">
                  {m.evidence.map((e, j) => (
                    <div key={j} className="border-l-2 border-neutral-200 pl-3">
                      <div className="text-neutral-700">{e.talking_point}</div>
                      {e.quote && <div className="text-xs text-neutral-500 mt-1 italic">"{e.quote}"</div>}
                      <div className="text-xs text-neutral-400">— {e.source}</div>
                    </div>
                  ))}
                </div>
              </details>
            ))
          )}
        </div>
      )}

      {view === 'gaps' && (
        <div className="space-y-2">
          {(['blocker', 'soft', 'nice_to_have'] as const).flatMap((s) =>
            a.gaps.filter((g) => g.severity === s).map((g, i) => (
              <div key={`${s}-${i}`} className="bg-white border border-neutral-200 rounded p-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">{g.requirement}</span>
                  <span className={`text-xs rounded px-2 py-0.5 ${
                    s === 'blocker' ? 'bg-red-100 text-red-800' :
                    s === 'soft' ? 'bg-amber-100 text-amber-800' :
                    'bg-neutral-100 text-neutral-700'
                  }`}>{s.replace('_', ' ')}</span>
                </div>
                <div className="text-sm text-neutral-700 mt-2"><b>Missing:</b> {g.what_is_missing}</div>
                <div className="text-sm text-neutral-700 mt-1"><b>Mitigation:</b> {g.mitigation}</div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  )
}
