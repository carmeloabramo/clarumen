import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { MapPin, Pencil, Plus, Sparkles, Trash2, Upload } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import FloatingCoach from '../components/FloatingCoach'
import RoleEditModal, {
  type LinkedAchievement,
  type Role,
} from '../components/RoleEditModal'
import type { CareerBase as CareerBaseType } from '../types'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Tab = 'edit' | 'import' | 'enrich'
type Message = { role: 'user' | 'assistant'; content: string }

export default function CareerBase() {
  const { t } = useTranslation()
  const [searchParams] = useSearchParams()
  const initialTab = searchParams.get('tab') === 'import' ? 'import' : 'edit'
  const [tab, setTab] = useState<Tab>(initialTab)
  const [doc, setDoc] = useState<CareerBaseType | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get<CareerBaseType>('/career-base').then((d) => {
      setDoc(d)
      setLoading(false)
    })
  }, [])

  // Import / Enrich both produce a refreshed content_md on the server. Push
  // the new value into local state so RolesPanel's `hasLegacyContent` prop
  // flips truthy and the "Reformat my career base" migration banner appears
  // — the user one-click extracts that markdown into structured roles.
  const handleNewContent = (md: string) => {
    setDoc({ content_md: md })
    setTab('edit')
    window.scrollTo(0, 0)
  }

  if (loading) {
    return (
      <div className="p-6 max-w-5xl mx-auto space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-4 w-96" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  const isEmpty = !doc?.content_md?.trim()

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="mb-4">
        <h1 className="text-2xl font-semibold mb-1 text-foreground">{t('careerBase.title')}</h1>
        <p className="text-sm text-muted-foreground">{t('careerBase.subtitle')}</p>
      </div>

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full">
        <TabsList>
          <TabsTrigger value="edit">{t('careerBase.tabs.edit')}</TabsTrigger>
          <TabsTrigger value="import">{t('careerBase.tabs.import')}</TabsTrigger>
          <TabsTrigger value="enrich">{t('careerBase.tabs.enrich')}</TabsTrigger>
        </TabsList>

        <TabsContent value="edit" className="mt-5">
          <RolesPanel
            hasLegacyContent={!isEmpty}
            onImportClick={() => setTab('import')}
          />
        </TabsContent>

        <TabsContent value="import" className="mt-5">
          <ImportPanel onLoad={handleNewContent} />
        </TabsContent>

        <TabsContent value="enrich" className="mt-5">
          <EnrichPanel
            careerBaseMd={doc?.content_md ?? ''}
            onLoad={handleNewContent}
            isEmpty={isEmpty}
            onSwitchToImport={() => setTab('import')}
          />
        </TabsContent>
      </Tabs>

      <FloatingCoach
        context="career_base"
        openingHint={t('floatingCoach.openingHintCareerBase')}
        placeholder={t('floatingCoach.placeholderCareerBase')}
      />
    </div>
  )
}

// ---------------------------------------------------------------------------
// Roles panel — structured timeline
// ---------------------------------------------------------------------------

function formatDateRange(start: string, end: string | null, locale: string, presentLabel: string): string {
  const fmt = (iso: string) => {
    const d = new Date(iso)
    return d.toLocaleDateString(locale, { month: 'short', year: 'numeric' })
  }
  return `${fmt(start)} – ${end ? fmt(end) : presentLabel}`
}

function RolesPanel({
  hasLegacyContent,
  onImportClick,
}: {
  hasLegacyContent: boolean
  onImportClick: () => void
}) {
  const { t } = useTranslation()
  const [roles, setRoles] = useState<Role[] | null>(null)
  const [achievementsByRole, setAchievementsByRole] = useState<Record<string, LinkedAchievement[]>>({})
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [editing, setEditing] = useState<Role | null | undefined>(undefined)

  useEffect(() => {
    api.get<Role[]>('/career-base/roles').then(setRoles).catch(() => setRoles([]))
    // Phase E slice 5: fetch the achievements library once at the parent
    // level so opening RoleEditModal N times doesn't trigger N fetches
    // (Phase C postmortem lesson — parent owns related-row fetches).
    api
      .get<Array<LinkedAchievement & { role_id: string | null }>>('/strategy/achievements/items')
      .then(rows => {
        const byRole: Record<string, LinkedAchievement[]> = {}
        for (const a of rows) {
          if (a.role_id) {
            ;(byRole[a.role_id] ??= []).push({ id: a.id, title: a.title, metric: a.metric })
          }
        }
        setAchievementsByRole(byRole)
      })
      .catch(() => setAchievementsByRole({}))
  }, [])

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ created: number; skipped: number }>(
        '/career-base/roles/extract-from-markdown',
      )
      const fresh = await api.get<Role[]>('/career-base/roles')
      setRoles(fresh)
      // One-shot per session regardless of {created, skipped} — even an empty
      // result means we've tried and the banner shouldn't reappear without a
      // fresh page load. Survives the stale-parent-doc edge case where
      // `hasLegacyContent` would otherwise stay truthy after a no-op extract.
      setHasBeenExtracted(true)
      const base = t('careerBase.timeline.reformatSuccess', { count: res.created })
      const suffix =
        res.skipped > 0 ? t('careerBase.timeline.reformatSkippedSuffix', { count: res.skipped }) : ''
      toast.success(base + suffix)
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('careerBase.timeline.reformatFailed'))
    } finally {
      setExtracting(false)
    }
  }

  const handleSaved = (saved: Role) => {
    setRoles(prev => {
      if (!prev) return [saved]
      const idx = prev.findIndex(r => r.id === saved.id)
      if (idx === -1) return [saved, ...prev].sort(byStartDateDesc)
      const next = [...prev]
      next[idx] = saved
      return next.sort(byStartDateDesc)
    })
    setEditing(undefined)
    toast.success(t('careerBase.timeline.roleSaved'))
  }

  const handleDelete = async (role: Role) => {
    if (
      !window.confirm(
        t('careerBase.timeline.deleteConfirm', { title: role.title, company: role.company }),
      )
    )
      return
    try {
      await api.delete(`/career-base/roles/${role.id}`)
      setRoles(prev => (prev ? prev.filter(r => r.id !== role.id) : prev))
      toast.success(t('careerBase.timeline.roleDeleted'))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('careerBase.timeline.deleteFailed'))
    }
  }

  if (roles === null) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map(i => (
          <Skeleton key={i} className="h-24 w-full" />
        ))}
      </div>
    )
  }

  const showMigration = roles.length === 0 && hasLegacyContent && !hasBeenExtracted

  return (
    <div className="space-y-4">
      {showMigration && (
        <Alert className="bg-primary/5 border-primary/30">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>{t('careerBase.timeline.migrationBanner')}</span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting
                ? t('careerBase.timeline.reformatting')
                : t('careerBase.timeline.reformatButton')}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          {roles.length === 0
            ? t('careerBase.timeline.noRolesYet')
            : t('careerBase.timeline.rolesCount', { count: roles.length })}
        </p>
        <Button size="sm" onClick={() => setEditing(null)}>
          <Plus className="h-4 w-4" /> {t('careerBase.timeline.addRole')}
        </Button>
      </div>

      {roles.length === 0 && !showMigration && (
        <div className="border border-dashed border-border rounded-lg p-10 text-center text-sm text-muted-foreground">
          {t('careerBase.timeline.emptyStatePrefix')}
          <button onClick={onImportClick} className="underline text-primary">
            {t('careerBase.timeline.emptyStateLink')}
          </button>
          {t('careerBase.timeline.emptyStateSuffix')}
        </div>
      )}

      <div className="space-y-3">
        {roles.map(role => (
          <RoleCard
            key={role.id}
            role={role}
            linkedAchievementCount={(achievementsByRole[role.id] ?? []).length}
            onEdit={() => setEditing(role)}
            onDelete={() => handleDelete(role)}
          />
        ))}
      </div>

      {editing !== undefined && (
        <RoleEditModal
          initial={editing ?? undefined}
          linkedAchievements={editing ? (achievementsByRole[editing.id] ?? []) : []}
          onClose={() => setEditing(undefined)}
          onSaved={handleSaved}
        />
      )}
    </div>
  )
}

function byStartDateDesc(a: Role, b: Role): number {
  if (a.start_date !== b.start_date) return a.start_date < b.start_date ? 1 : -1
  if (a.end_date === null && b.end_date !== null) return -1
  if (b.end_date === null && a.end_date !== null) return 1
  return (b.end_date ?? '').localeCompare(a.end_date ?? '')
}

function RoleCard({
  role,
  linkedAchievementCount,
  onEdit,
  onDelete,
}: {
  role: Role
  linkedAchievementCount: number
  onEdit: () => void
  onDelete: () => void
}) {
  const { i18n, t } = useTranslation()
  return (
    <div className="group border border-border rounded-lg p-4 hover:border-primary/40 transition-colors">
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-foreground">{role.title}</h3>
          <p className="text-sm text-foreground">{role.company}</p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground mt-1">
            <span>{formatDateRange(role.start_date, role.end_date, i18n.language, t('careerBase.timeline.present'))}</span>
            {role.location && (
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3 w-3" /> {role.location}
              </span>
            )}
            {role.employment_type && (
              <span className="capitalize">{role.employment_type}</span>
            )}
          </div>
          {role.summary_bullets.length > 0 ? (
            <ul className="list-disc pl-5 text-sm text-muted-foreground mt-2 space-y-0.5">
              {role.summary_bullets.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          ) : role.summary ? (
            <p className="text-sm text-muted-foreground mt-2 line-clamp-2">{role.summary}</p>
          ) : null}
          {linkedAchievementCount > 0 && (
            <p className="text-xs text-muted-foreground mt-2">
              {linkedAchievementCount} achievement
              {linkedAchievementCount === 1 ? '' : 's'}
            </p>
          )}
        </div>
        <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
          <Button
            variant="ghost"
            size="icon"
            onClick={onEdit}
            aria-label={t('careerBase.timeline.editRoleAria')}
          >
            <Pencil className="h-4 w-4" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={onDelete}
            aria-label={t('careerBase.timeline.deleteRoleAria')}
            className="text-muted-foreground hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30"
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Import panel
// ---------------------------------------------------------------------------

function ImportPanel({ onLoad }: { onLoad: (md: string) => void }) {
  const { t } = useTranslation()
  const [mode, setMode] = useState<'file' | 'paste'>('file')
  const [pasteText, setPasteText] = useState('')
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const processFile = async (file: File) => {
    setProcessing(true)
    setError(null)
    try {
      const form = new FormData()
      form.append('file', file)
      const res = await fetch('/api/career-base/import/file', {
        method: 'POST',
        credentials: 'same-origin',
        body: form,
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body?.detail ?? `HTTP ${res.status}`)
      }
      const data = await res.json()
      onLoad(data.content_md)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('careerBase.importPanel.processingFailed'))
    } finally {
      setProcessing(false)
    }
  }

  const processPaste = async () => {
    if (!pasteText.trim()) return
    setProcessing(true)
    setError(null)
    try {
      const data = await api.post<{ content_md: string }>('/career-base/import/text', { raw_text: pasteText })
      onLoad(data.content_md)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('careerBase.importPanel.processingFailed'))
    } finally {
      setProcessing(false)
    }
  }

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    const file = e.dataTransfer.files[0]
    if (file) processFile(file)
  }

  return (
    <div className="max-w-2xl">
      <p className="text-sm text-muted-foreground mb-5">
        {t('careerBase.importPanel.description')}
      </p>

      <div className="flex gap-2 mb-5">
        <Button
          variant={mode === 'file' ? 'default' : 'outline'}
          size="sm"
          onClick={() => setMode('file')}
        >
          {t('careerBase.importPanel.uploadFile')}
        </Button>
        <Button
          variant={mode === 'paste' ? 'default' : 'outline'}
          size="sm"
          onClick={() => setMode('paste')}
        >
          {t('careerBase.importPanel.pasteText')}
        </Button>
      </div>

      {mode === 'file' && (
        <div
          onDrop={onDrop}
          onDragOver={(e) => e.preventDefault()}
          className={cn(
            'border-2 border-dashed border-border rounded-lg p-10 text-center',
            'hover:border-primary/40 hover:bg-accent/30 transition-colors cursor-pointer'
          )}
          onClick={() => fileRef.current?.click()}
        >
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) processFile(f) }}
          />
          <Upload className="h-8 w-8 mx-auto mb-3 text-muted-foreground" />
          <p className="text-sm text-foreground mb-1">
            {processing ? t('careerBase.importPanel.processing') : t('careerBase.importPanel.dropPrompt')}
          </p>
          <p className="text-xs text-muted-foreground">{t('careerBase.importPanel.fileTypes')}</p>
        </div>
      )}

      {mode === 'paste' && (
        <div>
          <Textarea
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            rows={14}
            placeholder={t('careerBase.importPanel.pastePlaceholder')}
            className="font-mono resize-y mb-3"
          />
          <Button onClick={processPaste} disabled={!pasteText.trim() || processing}>
            {processing ? t('careerBase.importPanel.processing') : t('careerBase.importPanel.cleanReview')}
          </Button>
        </div>
      )}

      {error && <p className="text-sm text-destructive mt-3">{error}</p>}

      <p className="text-xs text-muted-foreground mt-4">
        {t('careerBase.importPanel.disclaimer')}
      </p>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Enrich panel
// ---------------------------------------------------------------------------

function EnrichPanel({
  careerBaseMd,
  onLoad,
  isEmpty,
  onSwitchToImport,
}: {
  careerBaseMd: string
  onLoad: (md: string) => void
  isEmpty: boolean
  onSwitchToImport: () => void
}) {
  const { t } = useTranslation()
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [applying, setApplying] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  if (isEmpty) {
    return (
      <div className="max-w-2xl text-sm text-muted-foreground">
        {t('careerBase.enrichPanel.emptyPrefix')}
        <button onClick={onSwitchToImport} className="underline">
          {t('careerBase.enrichPanel.emptyLink')}
        </button>
        {t('careerBase.enrichPanel.emptySuffix')}
        <Link to="/career-base" className="underline">{t('careerBase.enrichPanel.emptyGoToImport')}</Link>
      </div>
    )
  }

  const send = async (text: string) => {
    setError(null)
    const next: Message[] = [...messages, { role: 'user', content: text }]
    setMessages(next)
    setInput('')
    setLoading(true)
    try {
      const res = await api.post<{ content: string }>('/career-base/enrich/turn', {
        career_base_md: careerBaseMd,
        messages: next,
      })
      setMessages([...next, { role: 'assistant', content: res.content }])
    } catch (e) {
      setError(e instanceof Error ? e.message : t('careerBase.enrichPanel.errorFallback'))
    } finally {
      setLoading(false)
    }
  }

  const applyToCareerBase = async () => {
    setApplying(true)
    setError(null)
    try {
      const res = await api.post<{ content_md: string }>('/career-base/enrich/apply', {
        career_base_md: careerBaseMd,
        messages,
      })
      onLoad(res.content_md)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('careerBase.enrichPanel.applyFailed'))
    } finally {
      setApplying(false)
    }
  }

  const started = messages.length > 0

  return (
    <div className="flex flex-col" style={{ height: 'calc(100vh - 240px)', minHeight: '500px' }}>
      {!started && (
        <div className="mb-4 text-sm text-muted-foreground max-w-2xl">
          {t('careerBase.enrichPanel.intro')}
        </div>
      )}

      <div className="flex-1 overflow-y-auto space-y-4 mb-4">
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={cn(
                'max-w-[75%] rounded-lg px-4 py-3 text-sm whitespace-pre-wrap',
                m.role === 'user'
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-card border border-border text-card-foreground'
              )}
            >
              {m.content}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="bg-card border border-border rounded-lg px-4 py-3">
              <span className="flex gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:0ms]" />
                <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:150ms]" />
                <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground animate-bounce [animation-delay:300ms]" />
              </span>
            </div>
          </div>
        )}
        {error && <p className="text-sm text-destructive text-center">{error}</p>}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-border pt-3">
        {!started && (
          <Button
            onClick={() => send(t('careerBase.enrichPanel.startUserMessage'))}
            disabled={loading}
            className="w-full mb-3"
            size="lg"
          >
            {t('careerBase.enrichPanel.start')}
          </Button>
        )}

        {started && (
          <div className="flex gap-2">
            <Textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !loading) {
                  e.preventDefault()
                  if (input.trim()) send(input.trim())
                }
              }}
              rows={2}
              placeholder={t('careerBase.enrichPanel.inputPlaceholder')}
              disabled={loading}
              className="flex-1 resize-none"
            />
            <div className="flex flex-col gap-2">
              <Button
                size="sm"
                onClick={() => input.trim() && send(input.trim())}
                disabled={loading || !input.trim()}
              >
                {t('careerBase.enrichPanel.send')}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={applyToCareerBase}
                disabled={applying || loading || messages.length < 4}
                title={t('careerBase.enrichPanel.applyTitle')}
                className="text-xs"
              >
                {applying ? t('careerBase.enrichPanel.applying') : t('careerBase.enrichPanel.apply')}
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
