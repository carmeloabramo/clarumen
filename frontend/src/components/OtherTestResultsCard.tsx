import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Plus, Trash2 } from 'lucide-react'
import { api } from '../api'
import { SectionCard } from '@/components/app/SectionCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { formatDate } from '@/lib/formatDate'

// Mirror of OtherResultOut (backend app/api/capture.py): a test taken outside
// Clarumen, added here or from the user's own AI over MCP.
type OtherResult = {
  id: string
  test_name: string
  provider: string | null
  taken_on: string | null
  summary: string
  scores: Record<string, number | string> | null
  source: 'app' | 'mcp' | 'coach'
  client_name: string | null
  created_at: string
}

export default function OtherTestResultsCard({ className }: { className?: string }) {
  const { t } = useTranslation()
  const [rows, setRows] = useState<OtherResult[] | null>(null)
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [provider, setProvider] = useState('')
  const [takenOn, setTakenOn] = useState('')
  const [summary, setSummary] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get<OtherResult[]>('/test-results').then(setRows).catch(() => setRows([]))
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      const row = await api.post<OtherResult>('/test-results', {
        test_name: name.trim(),
        provider: provider.trim() || null,
        taken_on: takenOn || null,
        summary: summary.trim(),
      })
      setRows((prev) => [row, ...(prev ?? [])])
      setName('')
      setProvider('')
      setTakenOn('')
      setSummary('')
      setAdding(false)
      toast.success(t('otherTests.saved'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async (id: string) => {
    try {
      await api.delete(`/test-results/${id}`)
      setRows((prev) => (prev ?? []).filter((r) => r.id !== id))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    }
  }

  return (
    <SectionCard
      className={className}
      title={t('otherTests.title')}
      description={t('otherTests.hint')}
      actions={
        !adding && (
          <Button size="sm" variant="outline" onClick={() => setAdding(true)}>
            <Plus className="mr-1 h-4 w-4" />
            {t('otherTests.add')}
          </Button>
        )
      }
    >
      {adding && (
        <form
          className="mb-5 space-y-3 rounded-md border border-hairline p-4"
          onSubmit={(e) => {
            e.preventDefault()
            void save()
          }}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1.5 sm:col-span-1">
              <Label htmlFor="other-test-name">{t('otherTests.name')}</Label>
              <Input
                id="other-test-name"
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
                placeholder="CliftonStrengths"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="other-test-provider">{t('otherTests.provider')}</Label>
              <Input
                id="other-test-provider"
                value={provider}
                maxLength={120}
                onChange={(e) => setProvider(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="other-test-date">{t('otherTests.takenOn')}</Label>
              <Input
                id="other-test-date"
                type="date"
                value={takenOn}
                onChange={(e) => setTakenOn(e.target.value)}
              />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="other-test-summary">{t('otherTests.summary')}</Label>
            <Textarea
              id="other-test-summary"
              value={summary}
              maxLength={4000}
              rows={4}
              onChange={(e) => setSummary(e.target.value)}
              placeholder={t('otherTests.summaryPlaceholder')}
            />
          </div>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={saving || !name.trim() || !summary.trim()}>
              {t('common.save')}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setAdding(false)}>
              {t('common.cancel')}
            </Button>
          </div>
        </form>
      )}
      {rows === null ? (
        <Skeleton className="h-16 w-full rounded-md" />
      ) : rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">{t('otherTests.empty')}</p>
      ) : (
        <ul className="space-y-3">
          {rows.map((r) => (
            <li key={r.id} className="rounded-md border border-hairline p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium text-foreground">{r.test_name}</span>
                {r.provider && <span className="text-xs text-muted-foreground">{r.provider}</span>}
                {r.taken_on && (
                  <span className="text-xs text-muted-foreground">{formatDate(r.taken_on)}</span>
                )}
                {r.source === 'mcp' && (
                  <Badge variant="secondary">
                    {t('notesCard.fromApp', { name: r.client_name || t('notesCard.yourAi') })}
                  </Badge>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="ml-auto h-7 px-2"
                  onClick={() => void remove(r.id)}
                  aria-label={t('otherTests.delete')}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
              <p className="mt-1 whitespace-pre-wrap text-sm text-foreground">{r.summary}</p>
              {r.scores && Object.keys(r.scores).length > 0 && (
                <p className="mt-1 text-xs text-muted-foreground">
                  {Object.entries(r.scores)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(' · ')}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  )
}
