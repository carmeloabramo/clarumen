import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, Upload } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import TipTapEditor from '../components/TipTapEditor'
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
  const [editorKey, setEditorKey] = useState(0)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get<CareerBaseType>('/career-base').then((d) => {
      setDoc(d)
      setLoading(false)
    })
  }, [])

  const handleSave = async (md: string) => {
    const next = await api.put<CareerBaseType>('/career-base', { content_md: md })
    setDoc(next)
  }

  const loadIntoEditor = (md: string) => {
    setDoc((prev) => ({ content_md: md, ...(prev ?? {}) }))
    setEditorKey((k) => k + 1)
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

      {isEmpty && tab === 'edit' && (
        <Alert className="mb-4 bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900 text-amber-900 dark:text-amber-200">
          <AlertTriangle className="h-4 w-4" />
          <AlertDescription>
            {t('careerBase.emptyAlertPrefix')}
            <button onClick={() => setTab('import')} className="underline font-medium">
              {t('careerBase.emptyAlertLink')}
            </button>
            {t('careerBase.emptyAlertSuffix')}
          </AlertDescription>
        </Alert>
      )}

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full">
        <TabsList>
          <TabsTrigger value="edit">{t('careerBase.tabs.edit')}</TabsTrigger>
          <TabsTrigger value="import">{t('careerBase.tabs.import')}</TabsTrigger>
          <TabsTrigger value="enrich">{t('careerBase.tabs.enrich')}</TabsTrigger>
        </TabsList>

        <TabsContent value="edit" className="mt-5">
          <TipTapEditor
            key={editorKey}
            initialValue={doc?.content_md ?? ''}
            onSave={handleSave}
            resetKey={editorKey}
          />
        </TabsContent>

        <TabsContent value="import" className="mt-5">
          <ImportPanel onLoad={loadIntoEditor} />
        </TabsContent>

        <TabsContent value="enrich" className="mt-5">
          <EnrichPanel
            careerBaseMd={doc?.content_md ?? ''}
            onLoad={loadIntoEditor}
            isEmpty={isEmpty}
            onSwitchToImport={() => setTab('import')}
          />
        </TabsContent>
      </Tabs>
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
