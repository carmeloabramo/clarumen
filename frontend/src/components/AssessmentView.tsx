import { useState } from 'react'
import { Copy } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../api'
import { JobDetail } from '../types'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

type Props = { job: JobDetail; onChange: () => void }

export default function AssessmentView({ job, onChange }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
      <Card>
        <CardContent className="p-6 text-center">
          <p className="text-muted-foreground mb-4">
            No assessment yet. The model will use all 3 master CVs, the achievement library, and your positioning doc to score this role.
          </p>
          <Button onClick={run} disabled={busy}>
            {busy ? 'Assessing… (~30s)' : 'Run assessment'}
          </Button>
          {error && <p className="text-destructive text-sm mt-3">{error}</p>}
        </CardContent>
      </Card>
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
    toast.success('Talking points copied')
  }

  const strengthBadge = (s: 'strong' | 'moderate' | 'weak') => {
    const styles = {
      strong: 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/50 dark:text-emerald-300',
      moderate: 'bg-blue-100 text-blue-900 dark:bg-blue-950/50 dark:text-blue-300',
      weak: 'bg-muted text-muted-foreground',
    }
    return <span className={cn('text-xs rounded px-2 py-0.5 font-medium', styles[s])}>{s}</span>
  }

  const severityBadge = (s: 'blocker' | 'soft' | 'nice_to_have') => {
    const styles = {
      blocker: 'bg-red-100 text-red-900 dark:bg-red-950/50 dark:text-red-300',
      soft: 'bg-amber-100 text-amber-900 dark:bg-amber-950/50 dark:text-amber-300',
      nice_to_have: 'bg-muted text-muted-foreground',
    }
    return <span className={cn('text-xs rounded px-2 py-0.5 font-medium', styles[s])}>{s.replace('_', ' ')}</span>
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 flex flex-col md:flex-row md:items-start md:justify-between gap-4">
          <div>
            <div className="text-3xl font-semibold text-foreground">{a.overall.fit_score} / 10</div>
            <div className="text-sm text-foreground mt-1">
              Tier {a.overall.tier} · {a.overall.apply_recommendation.toUpperCase()} · CV: {a.overall.recommended_cv_slot}
            </div>
            <p className="text-sm text-muted-foreground mt-2 max-w-xl">{a.overall.rationale}</p>
            {a.hidden_signals.length > 0 && (
              <p className="text-xs text-muted-foreground/70 mt-2">
                Hidden signals: {a.hidden_signals.join(' · ')}
              </p>
            )}
          </div>
          <div className="flex gap-2 shrink-0">
            <Button variant="outline" size="sm" onClick={copyTalkingPoints}>
              <Copy className="h-3.5 w-3.5" />
              Copy talking points
            </Button>
            <Button size="sm" onClick={run} disabled={busy}>
              {busy ? 'Re-running…' : 'Re-assess'}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="matches">
        <TabsList>
          <TabsTrigger value="matches">Matches ({a.matches.length})</TabsTrigger>
          <TabsTrigger value="gaps">Gaps ({a.gaps.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="matches" className="mt-4 space-y-2">
          {(['strong', 'moderate', 'weak'] as const).flatMap((s) =>
            a.matches.filter((m) => m.strength === s).map((m, i) => (
              <Card key={`${s}-${i}`}>
                <CardContent className="p-3">
                  <details>
                    <summary className="cursor-pointer flex items-center justify-between">
                      <span className="text-sm font-medium text-foreground">{m.requirement}</span>
                      {strengthBadge(s)}
                    </summary>
                    <div className="mt-3 space-y-2 text-sm">
                      {m.evidence.map((e, j) => (
                        <div key={j} className="border-l-2 border-border pl-3">
                          <div className="text-foreground">{e.talking_point}</div>
                          {e.quote && <div className="text-xs text-muted-foreground mt-1 italic">"{e.quote}"</div>}
                          <div className="text-xs text-muted-foreground/70">— {e.source}</div>
                        </div>
                      ))}
                    </div>
                  </details>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="gaps" className="mt-4 space-y-2">
          {(['blocker', 'soft', 'nice_to_have'] as const).flatMap((s) =>
            a.gaps.filter((g) => g.severity === s).map((g, i) => (
              <Card key={`${s}-${i}`}>
                <CardContent className="p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-foreground">{g.requirement}</span>
                    {severityBadge(s)}
                  </div>
                  <div className="text-sm text-foreground mt-2">
                    <strong>Missing:</strong> <span className="text-muted-foreground">{g.what_is_missing}</span>
                  </div>
                  <div className="text-sm text-foreground mt-1">
                    <strong>Mitigation:</strong> <span className="text-muted-foreground">{g.mitigation}</span>
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>
      </Tabs>

    </div>
  )
}
