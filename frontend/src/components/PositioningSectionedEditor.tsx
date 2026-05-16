import { useEffect, useRef, useState, type ChangeEvent, type KeyboardEventHandler } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Bold, List } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Props = {
  value: string
  onSave: (next: string) => Promise<void> | void
}

type ParsedPositioning =
  | { mode: 'sectioned'; coreNarrative: string; strengths: string; avoid: string }
  | { mode: 'fallback'; raw: string }

// The canonical sections coach synthesis produces (see
// backend/alembic/versions/0019_seed_coach_prompts.py and
// backend/app/services/seed.py::DEFAULT_POSITIONING). The seed default
// uses "## Avoid" while the synthesis prompt uses "## What to avoid" —
// both map to the same `avoid` bucket here. Canonical reassembly on
// save normalises to "## What to avoid".
function classifyHeading(text: string): 'coreNarrative' | 'strengths' | 'avoid' | 'unknown' {
  const t = text.trim().toLowerCase().replace(/[.:!?]+$/, '')
  if (/^core narrative$/.test(t)) return 'coreNarrative'
  if (/^strengths?$/.test(t)) return 'strengths'
  if (/^(what to )?avoid$/.test(t)) return 'avoid'
  return 'unknown'
}

type MarkdownToolbarTextareaProps = {
  id?: string
  value: string
  onChange: (next: string) => void
  onKeyDown?: KeyboardEventHandler<HTMLTextAreaElement>
  rows?: number
  className?: string
}

// Light markdown editor: bare Textarea + tiny toolbar (Bold, Bulleted list).
// Stored format stays raw markdown; the toolbar inserts syntax around the
// selection. Cursor restore runs in rAF so it lands after React's flush.
function MarkdownToolbarTextarea({
  id,
  value,
  onChange,
  onKeyDown,
  rows,
  className,
}: MarkdownToolbarTextareaProps) {
  const { t } = useTranslation()
  const ref = useRef<HTMLTextAreaElement>(null)

    const applyEdit = (nextValue: string, nextSelStart: number, nextSelEnd: number) => {
      onChange(nextValue)
      requestAnimationFrame(() => {
        const el = ref.current
        if (!el) return
        el.focus()
        el.setSelectionRange(nextSelStart, nextSelEnd)
      })
    }

    const applyBold = () => {
      const el = ref.current
      if (!el) return
      const start = el.selectionStart
      const end = el.selectionEnd
      if (start === end) {
        // No selection — insert `**bold**` and select the word "bold" so the
        // user can type a replacement immediately.
        const placeholder = 'bold'
        const inserted = `**${placeholder}**`
        const next = value.slice(0, start) + inserted + value.slice(end)
        const selStart = start + 2
        const selEnd = selStart + placeholder.length
        applyEdit(next, selStart, selEnd)
        return
      }
      const selected = value.slice(start, end)
      const next = value.slice(0, start) + `**${selected}**` + value.slice(end)
      applyEdit(next, start, end + 4)
    }

    const applyBullets = () => {
      const el = ref.current
      if (!el) return
      const start = el.selectionStart
      const end = el.selectionEnd
      // Skip the no-selection-on-empty-value case to avoid inserting a lone
      // "- " artifact when the user clicks Bullets on an empty Textarea.
      if (start === end && !value.trim()) return
      // Expand selection to whole-line boundaries.
      const lineStart = value.lastIndexOf('\n', start - 1) + 1
      const lineEndIdx = value.indexOf('\n', end)
      const lineEnd = lineEndIdx === -1 ? value.length : lineEndIdx
      const block = value.slice(lineStart, lineEnd)
      // Prefix each line with `- ` unless it already starts with `- ` or `* `.
      let added = 0
      const transformed = block
        .split('\n')
        .map((line) => {
          if (/^\s*[-*]\s/.test(line)) return line
          added += 2
          return `- ${line}`
        })
        .join('\n')
      const next = value.slice(0, lineStart) + transformed + value.slice(lineEnd)
      const newEnd = lineStart + transformed.length
      applyEdit(next, newEnd, newEnd)
    }

    return (
      <div className="space-y-1">
        <div className="flex items-center gap-0.5">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={applyBold}
            aria-label={t('strategyLibrary.positioning.boldAria')}
            className="h-8 w-8 p-0"
          >
            <Bold className="h-4 w-4" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={applyBullets}
            aria-label={t('strategyLibrary.positioning.bulletedListAria')}
            className="h-8 w-8 p-0"
          >
            <List className="h-4 w-4" />
          </Button>
        </div>
        <Textarea
          ref={ref}
          id={id}
          value={value}
          onChange={(e: ChangeEvent<HTMLTextAreaElement>) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && (e.key === 'b' || e.key === 'B')) {
              e.preventDefault()
              applyBold()
              return
            }
            onKeyDown?.(e)
          }}
          rows={rows}
          className={cn(className)}
        />
      </div>
    )
}

export function parsePositioning(md: string): ParsedPositioning {
  const raw = md ?? ''
  if (!raw.trim()) {
    return { mode: 'sectioned', coreNarrative: '', strengths: '', avoid: '' }
  }

  const lines = raw.split('\n')
  type Block = { kind: 'coreNarrative' | 'strengths' | 'avoid' | 'unknown' | 'preheader'; content: string[] }
  const blocks: Block[] = []
  let current: Block = { kind: 'preheader', content: [] }
  blocks.push(current)

  let hasH2 = false
  let hasUnknown = false

  for (const line of lines) {
    const h2 = /^##\s+(.+?)\s*$/.exec(line)
    if (h2) {
      hasH2 = true
      const kind = classifyHeading(h2[1])
      if (kind === 'unknown') hasUnknown = true
      current = { kind, content: [] }
      blocks.push(current)
    } else {
      current.content.push(line)
    }
  }

  // If any non-canonical H2 was found, fall back to raw editing — we
  // don't try to partial-parse content with structure we can't fully
  // round-trip.
  if (hasUnknown) {
    return { mode: 'fallback', raw }
  }

  // No H2 headings at all: dump everything into Core narrative. This
  // covers hand-typed paragraphs and very short docs.
  if (!hasH2) {
    return {
      mode: 'sectioned',
      coreNarrative: raw.trim(),
      strengths: '',
      avoid: '',
    }
  }

  // All canonical: collect content per bucket, dropping any preheader
  // garbage (a leading H1 or stray paragraph above the first H2 — both
  // safe to discard since we own canonical reassembly on save).
  const result = { coreNarrative: '', strengths: '', avoid: '' }
  for (const b of blocks) {
    if (b.kind === 'preheader' || b.kind === 'unknown') continue
    const text = b.content.join('\n').trim()
    if (b.kind === 'coreNarrative') result.coreNarrative = text
    else if (b.kind === 'strengths') result.strengths = text
    else if (b.kind === 'avoid') result.avoid = text
  }
  return { mode: 'sectioned', ...result }
}

export function reassemblePositioning(parts: {
  coreNarrative: string
  strengths: string
  avoid: string
}): string {
  const sections: string[] = []
  if (parts.coreNarrative.trim()) {
    sections.push(`## Core narrative\n\n${parts.coreNarrative.trim()}`)
  }
  if (parts.strengths.trim()) {
    sections.push(`## Strengths\n\n${parts.strengths.trim()}`)
  }
  if (parts.avoid.trim()) {
    sections.push(`## What to avoid\n\n${parts.avoid.trim()}`)
  }
  return sections.join('\n\n')
}

export default function PositioningSectionedEditor({ value, onSave }: Props) {
  const { t } = useTranslation()
  const [parsed, setParsed] = useState<ParsedPositioning>(() => parsePositioning(value))
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)

  // Reset whenever the upstream value changes (e.g. after save round-trip
  // or external mutation from the draft-from-coach modal).
  useEffect(() => {
    setParsed(parsePositioning(value))
    setDirty(false)
  }, [value])

  const updateSection = (key: 'coreNarrative' | 'strengths' | 'avoid', next: string) => {
    setParsed(prev => {
      if (prev.mode !== 'sectioned') return prev
      return { ...prev, [key]: next }
    })
    setDirty(true)
  }

  const updateRaw = (next: string) => {
    setParsed(prev => {
      if (prev.mode !== 'fallback') return prev
      return { ...prev, raw: next }
    })
    setDirty(true)
  }

  const save = async () => {
    if (!dirty) return
    setSaving(true)
    try {
      const next =
        parsed.mode === 'sectioned'
          ? reassemblePositioning(parsed)
          : parsed.raw
      await onSave(next)
      setDirty(false)
      toast.success(t('common.saved'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      {parsed.mode === 'sectioned' ? (
        <>
          <div className="space-y-1.5">
            <Label htmlFor="pos-core">
              {t('strategyLibrary.positioning.sections.coreNarrative.label')}
            </Label>
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.coreNarrative.help')}
            </p>
            <MarkdownToolbarTextarea
              id="pos-core"
              value={parsed.coreNarrative}
              onChange={(next) => updateSection('coreNarrative', next)}
              rows={5}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="pos-strengths">
              {t('strategyLibrary.positioning.sections.strengths.label')}
            </Label>
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.strengths.help')}
            </p>
            <MarkdownToolbarTextarea
              id="pos-strengths"
              value={parsed.strengths}
              onChange={(next) => updateSection('strengths', next)}
              rows={4}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="pos-avoid">
              {t('strategyLibrary.positioning.sections.avoid.label')}
            </Label>
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.avoid.help')}
            </p>
            <MarkdownToolbarTextarea
              id="pos-avoid"
              value={parsed.avoid}
              onChange={(next) => updateSection('avoid', next)}
              rows={3}
            />
          </div>
        </>
      ) : (
        <>
          <p className="text-xs text-muted-foreground italic">
            {t('strategyLibrary.positioning.sections.fallbackNotice')}
          </p>
          <MarkdownToolbarTextarea
            value={parsed.raw}
            onChange={updateRaw}
            rows={14}
            className="font-mono text-sm"
          />
        </>
      )}

      <div className="flex justify-end gap-2 items-center">
        {dirty && (
          <span className="text-xs text-amber-600 dark:text-amber-400">
            {t('components.markdownField.unsavedChanges')}
          </span>
        )}
        <Button size="sm" onClick={save} disabled={!dirty || saving}>
          {saving ? t('components.markdownField.saving') : t('components.markdownField.save')}
        </Button>
      </div>
    </div>
  )
}
