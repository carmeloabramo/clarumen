import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import TipTapEditor from '../components/TipTapEditor'
import type { CareerBase as CareerBaseType } from '../types'

type Tab = 'edit' | 'import' | 'enrich'
type Message = { role: 'user' | 'assistant'; content: string }

export default function CareerBase() {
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

  // Called by Import and Enrich tabs when they produce new content to load into the editor
  const loadIntoEditor = (md: string) => {
    setDoc((prev) => ({ content_md: md, ...(prev ?? {}) }))
    setEditorKey((k) => k + 1)
    setTab('edit')
    window.scrollTo(0, 0)
  }

  if (loading) return <div className="p-6 text-sm text-neutral-500">Loading…</div>

  const isEmpty = !doc?.content_md?.trim()

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="flex items-start justify-between mb-4">
        <div>
          <h1 className="text-2xl font-semibold mb-1">Career Base</h1>
          <p className="text-sm text-neutral-500">
            Your complete career history — the source of truth for all coaching, CVs, and strategy.
          </p>
        </div>
      </div>

      {isEmpty && tab === 'edit' && (
        <div className="mb-4 rounded border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Career Base is empty. Use <button onClick={() => setTab('import')} className="underline">Import</button> to upload your CV or paste your career history, then edit and refine here.
        </div>
      )}

      {/* Tab bar */}
      <div className="flex gap-1 mb-5 border-b border-neutral-200">
        {(['edit', 'import', 'enrich'] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-3 py-2 text-sm border-b-2 -mb-px capitalize ${
              tab === t ? 'border-brand-700 text-brand-800' : 'border-transparent text-neutral-500'
            }`}
          >
            {t === 'edit' ? 'Edit' : t === 'import' ? 'Import' : 'Enrich'}
          </button>
        ))}
      </div>

      {tab === 'edit' && (
        <TipTapEditor
          key={editorKey}
          initialValue={doc?.content_md ?? ''}
          onSave={handleSave}
          resetKey={editorKey}
        />
      )}

      {tab === 'import' && (
        <ImportPanel onLoad={loadIntoEditor} />
      )}

      {tab === 'enrich' && (
        <EnrichPanel
          careerBaseMd={doc?.content_md ?? ''}
          onLoad={loadIntoEditor}
          isEmpty={isEmpty}
          onSwitchToImport={() => setTab('import')}
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Import panel
// ---------------------------------------------------------------------------

function ImportPanel({ onLoad }: { onLoad: (md: string) => void }) {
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
      setError(e instanceof Error ? e.message : 'Processing failed')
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
      setError(e instanceof Error ? e.message : 'Processing failed')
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
      <p className="text-sm text-neutral-500 mb-5">
        Upload your existing CV or paste raw career text. The AI will restructure and clean it — without adding any information. You'll review the result in the editor before saving.
      </p>

      <div className="flex gap-3 mb-5">
        {(['file', 'paste'] as const).map((m) => (
          <button
            key={m}
            onClick={() => setMode(m)}
            className={`px-3 py-1.5 text-sm rounded border ${
              mode === m ? 'bg-brand-700 text-white border-brand-700' : 'border-neutral-300 text-neutral-600'
            }`}
          >
            {m === 'file' ? 'Upload file' : 'Paste text'}
          </button>
        ))}
      </div>

      {mode === 'file' && (
        <div
          onDrop={onDrop}
          onDragOver={(e) => e.preventDefault()}
          className="border-2 border-dashed border-neutral-300 rounded-lg p-10 text-center hover:border-neutral-400 transition-colors cursor-pointer"
          onClick={() => fileRef.current?.click()}
        >
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) processFile(f) }}
          />
          <p className="text-sm text-neutral-600 mb-1">
            {processing ? 'Processing…' : 'Drop your CV here or click to browse'}
          </p>
          <p className="text-xs text-neutral-400">PDF or DOCX</p>
        </div>
      )}

      {mode === 'paste' && (
        <div>
          <textarea
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            rows={14}
            placeholder="Paste your CV or career history here…"
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm font-mono resize-y mb-3"
          />
          <button
            onClick={processPaste}
            disabled={!pasteText.trim() || processing}
            className="bg-brand-700 text-white rounded px-4 py-2 text-sm disabled:opacity-40 hover:bg-brand-800 transition-colors"
          >
            {processing ? 'Processing…' : 'Clean and review'}
          </button>
        </div>
      )}

      {error && <p className="text-sm text-red-600 mt-3">{error}</p>}

      <p className="text-xs text-neutral-400 mt-4">
        The AI restructures and reformats only — it never adds facts or embellishes. Ambiguous sections are flagged with [?] for you to fill in.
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
      <div className="max-w-2xl text-sm text-neutral-500">
        Your Career Base is empty. <button onClick={onSwitchToImport} className="underline">Add your career history first</button> — the Enrich session works by asking targeted questions about specific roles and projects in your Career Base.
        {' '}<Link to="/career-base" className="underline" onClick={() => document.querySelector<HTMLButtonElement>('[data-tab="import"]')?.click()}>Go to Import.</Link>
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
      setError(e instanceof Error ? e.message : 'Something went wrong')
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
      setError(e instanceof Error ? e.message : 'Apply failed')
    } finally {
      setApplying(false)
    }
  }

  const started = messages.length > 0

  return (
    <div className="flex flex-col" style={{ height: 'calc(100vh - 200px)', minHeight: '500px' }}>
      {!started && (
        <div className="mb-4 text-sm text-neutral-500 max-w-2xl">
          The AI will read your Career Base and ask targeted questions to draw out richer detail — specific numbers, business context, your personal contribution. Answers stay in the conversation until you click "Apply to Career Base".
        </div>
      )}

      <div className="flex-1 overflow-y-auto space-y-4 mb-4">
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`max-w-[75%] rounded-lg px-4 py-3 text-sm whitespace-pre-wrap ${
                m.role === 'user'
                  ? 'bg-brand-700 text-white'
                  : 'bg-white border border-neutral-200 text-neutral-900'
              }`}
            >
              {m.content}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="bg-white border border-neutral-200 rounded-lg px-4 py-3 text-sm text-neutral-400">
              Thinking…
            </div>
          </div>
        )}
        {error && <p className="text-sm text-red-600 text-center">{error}</p>}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-neutral-200 pt-3">
        {!started && (
          <button
            onClick={() => send('Let\'s start — review my Career Base and ask me your first question.')}
            disabled={loading}
            className="w-full mb-3 bg-brand-700 text-white rounded px-4 py-2.5 text-sm disabled:opacity-40 hover:bg-brand-800 transition-colors"
          >
            Start enrichment session
          </button>
        )}

        {started && (
          <div className="flex gap-2">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !loading) {
                  e.preventDefault()
                  if (input.trim()) send(input.trim())
                }
              }}
              rows={2}
              placeholder="Reply… (Enter to send, Shift+Enter for new line)"
              disabled={loading}
              className="flex-1 border border-neutral-300 rounded px-3 py-2 text-sm resize-none disabled:opacity-50"
            />
            <div className="flex flex-col gap-2">
              <button
                onClick={() => input.trim() && send(input.trim())}
                disabled={loading || !input.trim()}
                className="bg-brand-700 text-white rounded px-3 py-2 text-sm disabled:opacity-40 whitespace-nowrap hover:bg-brand-800 transition-colors"
              >
                Send
              </button>
              <button
                onClick={applyToCareerBase}
                disabled={applying || loading || messages.length < 4}
                className="border border-neutral-300 rounded px-3 py-2 text-xs text-neutral-600 disabled:opacity-40 whitespace-nowrap"
                title="Generate updated Career Base from this conversation"
              >
                {applying ? 'Applying…' : 'Apply to Career Base'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
