import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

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
            <Textarea
              id="pos-core"
              value={parsed.coreNarrative}
              onChange={e => updateSection('coreNarrative', e.target.value)}
              rows={5}
              placeholder={t('strategyLibrary.positioning.sections.coreNarrative.help')}
            />
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.coreNarrative.help')}
            </p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="pos-strengths">
              {t('strategyLibrary.positioning.sections.strengths.label')}
            </Label>
            <Textarea
              id="pos-strengths"
              value={parsed.strengths}
              onChange={e => updateSection('strengths', e.target.value)}
              rows={4}
              placeholder={t('strategyLibrary.positioning.sections.strengths.help')}
            />
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.strengths.help')}
            </p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="pos-avoid">
              {t('strategyLibrary.positioning.sections.avoid.label')}
            </Label>
            <Textarea
              id="pos-avoid"
              value={parsed.avoid}
              onChange={e => updateSection('avoid', e.target.value)}
              rows={3}
              placeholder={t('strategyLibrary.positioning.sections.avoid.help')}
            />
            <p className="text-xs text-muted-foreground">
              {t('strategyLibrary.positioning.sections.avoid.help')}
            </p>
          </div>
        </>
      ) : (
        <>
          <p className="text-xs text-muted-foreground italic">
            {t('strategyLibrary.positioning.sections.fallbackNotice')}
          </p>
          <Textarea
            value={parsed.raw}
            onChange={e => updateRaw(e.target.value)}
            rows={14}
            className="font-mono text-sm"
          />
        </>
      )}

      <div className="flex justify-end gap-2 text-xs">
        {dirty && (
          <span className="text-amber-600 dark:text-amber-400 self-center">
            {t('components.markdownField.unsavedChanges')}
          </span>
        )}
        <button
          onClick={save}
          disabled={!dirty || saving}
          className="bg-primary text-primary-foreground rounded px-3 py-1 disabled:opacity-50 hover:bg-primary/90 transition-colors"
        >
          {saving ? t('components.markdownField.saving') : t('components.markdownField.save')}
        </button>
      </div>
    </div>
  )
}
