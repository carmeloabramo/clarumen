import { useEffect, useState } from 'react'
import { Pencil, Plus, Sparkles, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, ApiError } from '../api'
import { Achievements, CV_SLOTS, CVSlot, LinkedIn, MasterCV, Positioning } from '../types'
import AchievementEditModal, { type Achievement, type RoleOption } from '../components/AchievementEditModal'
import MarkdownField from '../components/MarkdownField'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'

type Tab = 'cvs' | 'achievements' | 'positioning' | 'linkedin'

export default function StrategyLibrary() {
  const { t } = useTranslation()
  const [tab, setTab] = useState<Tab>('cvs')

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <h1 className="text-2xl font-semibold mb-4 text-foreground">{t('strategyLibrary.title')}</h1>

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full">
        <TabsList>
          <TabsTrigger value="cvs">{t('strategyLibrary.tabs.cvs')}</TabsTrigger>
          <TabsTrigger value="achievements">{t('strategyLibrary.tabs.achievements')}</TabsTrigger>
          <TabsTrigger value="positioning">{t('strategyLibrary.tabs.positioning')}</TabsTrigger>
          <TabsTrigger value="linkedin">{t('strategyLibrary.tabs.linkedin')}</TabsTrigger>
        </TabsList>

        <TabsContent value="cvs" className="mt-6">
          <MasterCVs />
        </TabsContent>
        <TabsContent value="achievements" className="mt-6">
          <AchievementsTab />
        </TabsContent>
        <TabsContent value="positioning" className="mt-6">
          <PositioningTab />
        </TabsContent>
        <TabsContent value="linkedin" className="mt-6">
          <LinkedInTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}

function MasterCVs() {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [active, setActive] = useState<CVSlot>('slot_1')
  const [titleDraft, setTitleDraft] = useState<string>('')

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
  }, [])

  const cv = cvs.find((c) => c.variant === active)

  useEffect(() => {
    setTitleDraft(cv?.title ?? '')
  }, [cv?.id, cv?.title])

  const saveContent = async (md: string) => {
    if (!cv) return
    const next = await api.put<MasterCV>(`/strategy/master-cvs/${cv.variant}`, { content_md: md })
    setCvs((prev) => prev.map((c) => (c.variant === next.variant ? next : c)))
  }

  const saveTitle = async () => {
    if (!cv || titleDraft === cv.title) return
    const next = await api.put<MasterCV>(`/strategy/master-cvs/${cv.variant}`, { title: titleDraft })
    setCvs((prev) => prev.map((c) => (c.variant === next.variant ? next : c)))
  }

  return (
    <div>
      <div className="flex gap-2 mb-4 flex-wrap">
        {CV_SLOTS.map((slot) => {
          const slotCv = cvs.find((c) => c.variant === slot)
          const label = slotCv?.title?.trim() || slot.replace('_', ' ')
          const empty = !slotCv?.content_md?.trim()
          return (
            <Button
              key={slot}
              variant={active === slot ? 'default' : 'secondary'}
              size="sm"
              onClick={() => setActive(slot)}
              title={empty ? t('strategyLibrary.masterCvs.emptySlotTooltip') : undefined}
              className={empty ? 'italic opacity-70' : ''}
            >
              {label}
              {empty && ' ·'}
            </Button>
          )
        })}
      </div>
      {cv ? (
        <>
          <div className="mb-3 space-y-1.5">
            <Label htmlFor="slot-title" className="text-xs uppercase tracking-wide text-muted-foreground">
              {t('strategyLibrary.masterCvs.slotTitleLabel')}
            </Label>
            <Input
              id="slot-title"
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={saveTitle}
              maxLength={200}
              placeholder={t('strategyLibrary.masterCvs.slotTitlePlaceholder')}
            />
          </div>
          {!cv.content_md?.trim() && (
            <p className="text-sm text-muted-foreground mb-3">
              {t('strategyLibrary.masterCvs.emptyPrefix')}
              <a href="/coach" className="underline">{t('strategyLibrary.masterCvs.coachLink')}</a>
              {t('strategyLibrary.masterCvs.emptySuffix')}
            </p>
          )}
          <MarkdownField value={cv.content_md} onSave={saveContent} height={500} />
        </>
      ) : (
        <Skeleton className="h-96 w-full" />
      )}
    </div>
  )
}

function AchievementsTab() {
  const { t } = useTranslation()
  const [items, setItems] = useState<Achievement[] | null>(null)
  const [legacyDoc, setLegacyDoc] = useState<Achievements | null>(null)
  const [roles, setRoles] = useState<RoleOption[]>([])
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [editing, setEditing] = useState<Achievement | null | undefined>(undefined)

  useEffect(() => {
    api.get<Achievement[]>('/strategy/achievements/items').then(setItems).catch(() => setItems([]))
    api.get<Achievements>('/strategy/achievements').then(setLegacyDoc).catch(e => {
      // Surface unexpected failures so a transient 502 doesn't silently hide
      // the migration banner for a user who actually has legacy content.
      if (e instanceof ApiError && e.status !== 404) {
        toast.error('Could not check for legacy achievements: ' + e.message)
      }
    })
    // Roles are fetched once per tab mount and passed into the modal as a
    // prop — opening the modal N times must not trigger N identical fetches.
    api
      .get<RoleOption[]>('/career-base/roles')
      .then(setRoles)
      .catch(() => setRoles([]))
  }, [])

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ created: number; skipped: number }>(
        '/strategy/achievements/items/extract-from-markdown',
      )
      const fresh = await api.get<Achievement[]>('/strategy/achievements/items')
      setItems(fresh)
      setHasBeenExtracted(true)
      const suffix = res.skipped > 0 ? ` (${res.skipped} couldn't be parsed)` : ''
      toast.success(
        `Reformatted ${res.created} achievement${res.created === 1 ? '' : 's'}${suffix}`,
      )
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Reformatting failed')
    } finally {
      setExtracting(false)
    }
  }

  const handleSaved = (saved: Achievement) => {
    setItems(prev => {
      if (!prev) return [saved]
      const idx = prev.findIndex(i => i.id === saved.id)
      if (idx === -1) return [saved, ...prev]
      const next = [...prev]
      next[idx] = saved
      return next
    })
    setEditing(undefined)
    toast.success('Achievement saved')
  }

  const handleDelete = async (item: Achievement) => {
    if (!window.confirm(`Delete "${item.title}"?`)) return
    try {
      await api.delete(`/strategy/achievements/items/${item.id}`)
      setItems(prev => (prev ? prev.filter(i => i.id !== item.id) : prev))
      toast.success('Achievement deleted')
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Delete failed')
    }
  }

  if (items === null) {
    return (
      <div className="space-y-3">
        {[1, 2, 3].map(i => <Skeleton key={i} className="h-24 w-full" />)}
      </div>
    )
  }

  const hasLegacyContent = !!legacyDoc?.content_md?.trim()
  const showMigration = items.length === 0 && hasLegacyContent && !hasBeenExtracted

  return (
    <div className="space-y-4">
      {showMigration && (
        <Alert className="bg-primary/5 border-primary/30">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>
              We've improved Achievements. Reformat your existing notes into structured items
              you can edit, link to roles, and reuse across CVs.
            </span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting ? 'Reformatting…' : 'Reformat my achievements'}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          {items.length === 0
            ? 'No achievements yet — add your first.'
            : `${items.length} achievement${items.length === 1 ? '' : 's'}`}
        </p>
        <Button size="sm" onClick={() => setEditing(null)}>
          <Plus className="h-4 w-4" /> Add achievement
        </Button>
      </div>

      {items.length === 0 && !showMigration && (
        <div className="border border-dashed border-border rounded-lg p-10 text-center text-sm text-muted-foreground">
          {t('strategyLibrary.achievements.emptyPrefix')}
          <a href="/coach" className="underline text-primary">
            {t('strategyLibrary.achievements.coachLink')}
          </a>
          {t('strategyLibrary.achievements.emptySuffix')}
        </div>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {items.map(item => (
          <AchievementCard
            key={item.id}
            item={item}
            onEdit={() => setEditing(item)}
            onDelete={() => handleDelete(item)}
          />
        ))}
      </div>

      {editing !== undefined && (
        <AchievementEditModal
          initial={editing ?? undefined}
          roles={roles}
          onClose={() => setEditing(undefined)}
          onSaved={handleSaved}
        />
      )}
    </div>
  )
}

function AchievementCard({
  item,
  onEdit,
  onDelete,
}: {
  item: Achievement
  onEdit: () => void
  onDelete: () => void
}) {
  return (
    <div className="group border border-border rounded-lg p-4 hover:border-primary/40 transition-colors">
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold text-foreground text-sm">{item.title}</h3>
        <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
          <Button variant="ghost" size="icon" onClick={onEdit} aria-label="Edit achievement">
            <Pencil className="h-3.5 w-3.5" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            onClick={onDelete}
            aria-label="Delete achievement"
            className="text-muted-foreground hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30"
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      {item.metric && (
        <p className="text-xs text-foreground mt-1 italic">{item.metric}</p>
      )}
      {item.context && (
        <p className="text-xs text-muted-foreground mt-2 line-clamp-3">{item.context}</p>
      )}
      {item.skills.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2">
          {item.skills.map(s => (
            <Badge key={s} variant="secondary" className="text-[10px] py-0">
              {s}
            </Badge>
          ))}
        </div>
      )}
    </div>
  )
}

function PositioningTab() {
  const { t } = useTranslation()
  const [doc, setDoc] = useState<Positioning | null>(null)
  useEffect(() => { api.get<Positioning>('/strategy/positioning').then(setDoc) }, [])
  const save = async (md: string) => {
    const next = await api.put<Positioning>('/strategy/positioning', { content_md: md })
    setDoc(next)
  }
  if (!doc) return <Skeleton className="h-80 w-full" />
  return (
    <>
      {!doc.content_md?.trim() && (
        <p className="text-sm text-muted-foreground mb-3">
          {t('strategyLibrary.positioning.emptyPrefix')}
          <a href="/coach" className="underline">{t('strategyLibrary.positioning.coachLink')}</a>
          {t('strategyLibrary.positioning.emptySuffix')}
        </p>
      )}
      <MarkdownField value={doc.content_md} onSave={save} height={400} />
    </>
  )
}

type LinkedInProfileData = {
  headline: string
  about: string | null
  top_skills: string[]
  featured_md: string | null
}

function LinkedInTab() {
  const { t } = useTranslation()
  const [profile, setProfile] = useState<LinkedInProfileData | null>(null)
  const [legacyDoc, setLegacyDoc] = useState<LinkedIn | null>(null)
  const [headline, setHeadline] = useState('')
  const [about, setAbout] = useState('')
  const [skillsInput, setSkillsInput] = useState('')
  const [featured, setFeatured] = useState('')
  const [generating, setGenerating] = useState(false)
  const [extracting, setExtracting] = useState(false)
  const [hasBeenExtracted, setHasBeenExtracted] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api
      .get<LinkedInProfileData>('/strategy/linkedin/profile')
      .then(p => {
        setProfile(p)
        setHeadline(p.headline)
        setAbout(p.about ?? '')
        setSkillsInput(p.top_skills.join(', '))
        setFeatured(p.featured_md ?? '')
      })
      .catch(e => {
        // Surface real failures so the user isn't stuck on a permanent
        // skeleton with no signal. 401/502 here means the form will never
        // load — the toast tells them to refresh / log back in.
        toast.error(
          'Could not load LinkedIn profile: ' +
            (e instanceof ApiError ? e.message : 'unknown error'),
        )
      })
    api.get<LinkedIn>('/strategy/linkedin').then(setLegacyDoc).catch(e => {
      if (e instanceof ApiError && e.status !== 404) {
        toast.error('Could not check for legacy LinkedIn content: ' + e.message)
      }
    })
  }, [])

  const applyResult = (p: LinkedInProfileData) => {
    setProfile(p)
    setHeadline(p.headline)
    setAbout(p.about ?? '')
    setSkillsInput(p.top_skills.join(', '))
    setFeatured(p.featured_md ?? '')
  }

  const save = async () => {
    setSaving(true)
    try {
      const next = await api.put<LinkedInProfileData>('/strategy/linkedin/profile', {
        headline,
        about: about.trim() || null,
        top_skills: skillsInput
          .split(',')
          .map(s => s.trim())
          .filter(Boolean)
          .slice(0, 20),
        featured_md: featured.trim() || null,
      })
      applyResult(next)
      toast.success('LinkedIn profile saved')
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const generate = async () => {
    setGenerating(true)
    try {
      const next = await api.post<LinkedInProfileData>('/strategy/linkedin/profile/generate')
      applyResult(next)
      toast.success('Generated from your strategy library')
    } catch (e) {
      toast.error(
        e instanceof ApiError
          ? e.message
          : t('strategyLibrary.linkedin.generationFailed'),
      )
    } finally {
      setGenerating(false)
    }
  }

  const runExtraction = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{ extracted: boolean }>(
        '/strategy/linkedin/profile/extract-from-markdown',
      )
      const fresh = await api.get<LinkedInProfileData>('/strategy/linkedin/profile')
      applyResult(fresh)
      setHasBeenExtracted(true)
      toast.success(res.extracted ? 'Reformatted into fields' : 'Nothing to reformat')
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : 'Reformatting failed')
    } finally {
      setExtracting(false)
    }
  }

  if (!profile) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-10 w-32 ml-auto" />
      </div>
    )
  }

  const hasLegacy = !!legacyDoc?.content_md?.trim()
  const profileEmpty =
    !profile.headline && !profile.about && profile.top_skills.length === 0 && !profile.featured_md
  const showMigration = profileEmpty && hasLegacy && !hasBeenExtracted

  return (
    <div className="space-y-5">
      {showMigration && (
        <Alert className="bg-primary/5 border-primary/30">
          <Sparkles className="h-4 w-4" />
          <AlertDescription className="flex items-center justify-between gap-4">
            <span>
              We've improved LinkedIn. Reformat your existing draft into structured fields you
              can edit directly.
            </span>
            <Button onClick={runExtraction} disabled={extracting} size="sm">
              {extracting ? 'Reformatting…' : 'Reformat my draft'}
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-muted-foreground">{t('strategyLibrary.linkedin.intro')}</p>
        <Button onClick={generate} disabled={generating} variant="outline" className="shrink-0">
          {generating
            ? t('common.generating')
            : profile.headline
            ? t('common.regenerate')
            : t('common.generate')}
        </Button>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-headline">
          Headline <span className="text-xs text-muted-foreground">({headline.length} / 220)</span>
        </Label>
        <Input
          id="li-headline"
          value={headline}
          onChange={e => setHeadline(e.target.value)}
          maxLength={220}
          placeholder="Senior Engineer turning legacy systems into platforms"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-about">
          About <span className="text-xs text-muted-foreground">({about.length} / 2600)</span>
        </Label>
        <Textarea
          id="li-about"
          value={about}
          onChange={e => setAbout(e.target.value)}
          rows={10}
          maxLength={2600}
          placeholder="First-person bio. Hook in the first line."
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-skills">Top skills (comma-separated, first 3 are most prominent on LinkedIn)</Label>
        <Input
          id="li-skills"
          value={skillsInput}
          onChange={e => setSkillsInput(e.target.value)}
          placeholder="systems design, leadership, platform engineering"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="li-featured">Featured (optional markdown — links, accolades, talks)</Label>
        <Textarea
          id="li-featured"
          value={featured}
          onChange={e => setFeatured(e.target.value)}
          rows={5}
          maxLength={8000}
          placeholder="- [Conference talk 2024](https://example.com/talk)"
          className="font-mono text-sm"
        />
      </div>

      <div className="border border-border rounded-lg p-4 bg-muted/30">
        <p className="text-xs text-muted-foreground mb-2">
          Experience on LinkedIn renders from your CareerBase roles automatically.{' '}
          <a href="/career-base" className="underline text-primary">Edit roles →</a>
        </p>
      </div>

      <div className="flex justify-end">
        <Button onClick={save} disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </Button>
      </div>
    </div>
  )
}
