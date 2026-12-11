import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Pencil, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api, profileApi } from '../api'
import CoachMemoryCard from '../components/CoachMemoryCard'
import NotesCard from '../components/NotesCard'
import type { Account, ProfilePreference, ProfilePreferenceEvidence } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { SectionCard } from '@/components/app/SectionCard'
import { formatDate } from '@/lib/formatDate'

const MAX_CHARS = 200

/**
 * "What Clarumen knows about you" (cross-tab loop, PR 4 of 4).
 *
 * One place for the three things every AI feature learns from: suggestions
 * the nightly pass made (confirm, edit or dismiss each, never in bulk), the
 * preferences the user confirmed (read by CVs, cover letters, job fit,
 * interview prep, LinkedIn and the coach), and the coach's own memory
 * (CoachMemoryCard, unchanged). Evidence chips link back to the job a
 * suggestion came from.
 */
export default function ProfileKnowledge() {
  const { t } = useTranslation()
  const [prefs, setPrefs] = useState<ProfilePreference[] | null>(null)
  const [account, setAccount] = useState<Account | null>(null)
  const [newText, setNewText] = useState('')
  const [adding, setAdding] = useState(false)

  const load = useCallback(async () => {
    try {
      setPrefs(await profileApi.listPreferences())
    } catch (e) {
      setPrefs([])
      toast.error(e instanceof Error ? e.message : t('common.error'))
    }
  }, [t])

  useEffect(() => {
    void load()
    api.get<Account>('/accounts/me').then(setAccount).catch(() => setAccount(null))
  }, [load])

  const replace = (row: ProfilePreference) =>
    setPrefs((prev) => {
      if (!prev) return prev
      const rest = prev.filter((p) => p.id !== row.id)
      return row.status === 'dismissed' ? rest : [...rest, row].sort(order)
    })

  const add = async () => {
    const text = newText.trim()
    if (!text) return
    setAdding(true)
    try {
      replace(await profileApi.addPreference(text))
      setNewText('')
      toast.success(t('profileKnowledge.added'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setAdding(false)
    }
  }

  const suggestions = (prefs ?? []).filter((p) => p.status === 'suggested')
  const confirmed = (prefs ?? []).filter((p) => p.status === 'confirmed')
  const learningOff = account !== null && (!account.profile_learning || !account.coach_consent)

  return (
    <PageContainer>
      <PageHeader
        title={t('profileKnowledge.title')}
        description={t('profileKnowledge.description')}
      />
      <div className="space-y-6">
        {learningOff && (
          <p className="rounded-lg border border-hairline bg-muted/40 px-4 py-3 text-xs text-muted-foreground">
            {t('profileKnowledge.learningOff')}{' '}
            <Link to="/settings#privacy" className="text-primary underline-offset-2 hover:underline">
              {t('profileKnowledge.openSettings')}
            </Link>
          </p>
        )}

        {prefs === null ? (
          <Skeleton className="h-32 w-full rounded-lg" />
        ) : (
          <>
            {suggestions.length > 0 && (
              <SectionCard
                title={t('profileKnowledge.suggestionsTitle', { count: suggestions.length })}
                description={t('profileKnowledge.suggestionsHint')}
              >
                <ul className="space-y-3">
                  {suggestions.map((p) => (
                    <PreferenceRow key={p.id} pref={p} onChange={replace} onRemoved={load} />
                  ))}
                </ul>
              </SectionCard>
            )}

            <SectionCard
              title={t('profileKnowledge.preferencesTitle')}
              description={t('profileKnowledge.preferencesHint')}
            >
              {confirmed.length === 0 ? (
                <p className="text-xs text-muted-foreground">{t('profileKnowledge.preferencesEmpty')}</p>
              ) : (
                <ul className="space-y-2">
                  {confirmed.map((p) => (
                    <PreferenceRow key={p.id} pref={p} onChange={replace} onRemoved={load} />
                  ))}
                </ul>
              )}
              <form
                className="mt-4 flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault()
                  void add()
                }}
              >
                <Input
                  value={newText}
                  maxLength={MAX_CHARS}
                  onChange={(e) => setNewText(e.target.value)}
                  placeholder={t('profileKnowledge.addPlaceholder')}
                  aria-label={t('profileKnowledge.addPlaceholder')}
                />
                <Button type="submit" size="sm" disabled={adding || !newText.trim()} className="shrink-0">
                  <Plus className="mr-1 h-4 w-4" />
                  {t('profileKnowledge.add')}
                </Button>
              </form>
            </SectionCard>
          </>
        )}

        <NotesCard />

        <div className="space-y-2">
          <h2 className="text-sm font-medium tracking-tight text-foreground">
            {t('profileKnowledge.memoryTitle')}
          </h2>
          <p className="text-xs text-muted-foreground">{t('profileKnowledge.memoryHint')}</p>
          <CoachMemoryCard context="_core" secondaryContext="coach" defaultOpen />
        </div>
      </div>
    </PageContainer>
  )
}

function order(a: ProfilePreference, b: ProfilePreference) {
  return a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id.localeCompare(b.id)
}

function evidenceHref(e: ProfilePreferenceEvidence): string | null {
  if (!e.id) return null
  if (e.kind === 'job_outcome' || e.kind === 'assessment_gaps' || e.kind.endsWith('_edited')) {
    return `/jobs/${e.id}`
  }
  return null
}

function PreferenceRow({
  pref,
  onChange,
  onRemoved,
}: {
  pref: ProfilePreference
  onChange: (row: ProfilePreference) => void
  onRemoved: () => void
}) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(pref.text)
  const [busy, setBusy] = useState(false)
  const suggested = pref.status === 'suggested'

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    try {
      await fn()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    run(async () => {
      onChange(await profileApi.editPreference(pref.id, draft.trim()))
      setEditing(false)
    })

  return (
    <li className="rounded-lg border border-hairline px-3 py-2.5">
      {editing ? (
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (draft.trim()) void save()
          }}
        >
          <Input
            value={draft}
            maxLength={MAX_CHARS}
            onChange={(e) => setDraft(e.target.value)}
            autoFocus
            aria-label={t('profileKnowledge.edit')}
          />
          <Button type="submit" size="sm" disabled={busy || !draft.trim()}>
            {t('common.save')}
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
            {t('common.cancel')}
          </Button>
        </form>
      ) : (
        <div className="flex items-start gap-3">
          {suggested && <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden />}
          <div className="min-w-0 flex-1 space-y-1">
            <p className="text-sm text-foreground">{pref.text}</p>
            {suggested && pref.rationale && (
              <p className="text-xs text-muted-foreground">{pref.rationale}</p>
            )}
            {pref.evidence.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {pref.evidence.map((e, i) => {
                  const href = evidenceHref(e)
                  const label = e.date ? `${e.label} · ${formatDate(new Date(e.date))}` : e.label
                  const cls =
                    'inline-flex items-center rounded-full bg-secondary px-2 py-0.5 text-[11px] text-muted-foreground'
                  return href ? (
                    <Link key={i} to={href} className={`${cls} hover:text-foreground`}>
                      {label}
                    </Link>
                  ) : (
                    <span key={i} className={cls}>
                      {label}
                    </span>
                  )
                })}
              </div>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {suggested ? (
              <>
                <Button
                  size="sm"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      onChange(await profileApi.confirmPreference(pref.id))
                      toast.success(t('profileKnowledge.confirmed'))
                    })
                  }
                >
                  <Check className="mr-1 h-4 w-4" />
                  {t('profileKnowledge.confirm')}
                </Button>
                <Button size="icon" variant="ghost" disabled={busy} onClick={() => setEditing(true)} aria-label={t('profileKnowledge.edit')}>
                  <Pencil className="h-4 w-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  disabled={busy}
                  aria-label={t('profileKnowledge.dismiss')}
                  onClick={() => run(async () => onChange(await profileApi.dismissPreference(pref.id)))}
                >
                  <X className="h-4 w-4" />
                </Button>
              </>
            ) : (
              <>
                <Button size="icon" variant="ghost" disabled={busy} onClick={() => setEditing(true)} aria-label={t('profileKnowledge.edit')}>
                  <Pencil className="h-4 w-4" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  disabled={busy}
                  aria-label={t('profileKnowledge.remove')}
                  onClick={() =>
                    run(async () => {
                      await profileApi.deletePreference(pref.id)
                      onRemoved()
                    })
                  }
                >
                  <Trash2 className="h-4 w-4" />
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </li>
  )
}
