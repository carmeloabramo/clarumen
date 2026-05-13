import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Achievements, CV_SLOTS, CVSlot, LinkedIn, MasterCV, Positioning } from '../types'
import MarkdownField from '../components/MarkdownField'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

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
  const [doc, setDoc] = useState<Achievements | null>(null)
  useEffect(() => { api.get<Achievements>('/strategy/achievements').then(setDoc) }, [])
  const save = async (md: string) => {
    const next = await api.put<Achievements>('/strategy/achievements', { content_md: md })
    setDoc(next)
  }
  if (!doc) return <Skeleton className="h-96 w-full" />
  return (
    <>
      {!doc.content_md?.trim() && (
        <p className="text-sm text-muted-foreground mb-3">
          {t('strategyLibrary.achievements.emptyPrefix')}
          <a href="/coach" className="underline">{t('strategyLibrary.achievements.coachLink')}</a>
          {t('strategyLibrary.achievements.emptySuffix')}
        </p>
      )}
      <MarkdownField value={doc.content_md} onSave={save} height={500} />
    </>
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

function LinkedInTab() {
  const { t } = useTranslation()
  const [doc, setDoc] = useState<LinkedIn | null>(null)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => { api.get<LinkedIn>('/strategy/linkedin').then(setDoc) }, [])

  const save = async (md: string) => {
    const next = await api.put<LinkedIn>('/strategy/linkedin', { content_md: md })
    setDoc(next)
  }

  const generate = async () => {
    setGenerating(true)
    setError(null)
    try {
      const next = await api.post<LinkedIn>('/strategy/linkedin/generate')
      setDoc(next)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t('strategyLibrary.linkedin.generationFailed'))
    } finally {
      setGenerating(false)
    }
  }

  if (!doc) return <Skeleton className="h-96 w-full" />

  return (
    <div>
      <div className="flex items-center justify-between mb-4 gap-4">
        <p className="text-sm text-muted-foreground">
          {t('strategyLibrary.linkedin.intro')}
        </p>
        <Button onClick={generate} disabled={generating} className="shrink-0">
          {generating ? t('common.generating') : doc.content_md ? t('common.regenerate') : t('common.generate')}
        </Button>
      </div>
      {error && <p className="text-sm text-destructive mb-3">{error}</p>}
      <MarkdownField value={doc.content_md} onSave={save} height={600} />
    </div>
  )
}
