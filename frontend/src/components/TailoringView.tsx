import { useEffect, useRef, useState } from 'react'
import SourcesPanel, { confidentUnsourced } from './jobs/SourcesPanel'
import type { CvProvenance } from '../types'
import { getLocalFlag, setLocalFlag } from '../lib/localFlags'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import UpgradePrompt from './UpgradePrompt'
import { parseQuotaError, type QuotaError } from '../lib/quotaErrors'
import { Link } from 'react-router-dom'
import { ChevronDown, ChevronRight, Download, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { api, BASE, jobsApi } from '../api'
import { CareerRole, CV_SLOTS, CVSlot, JobDetail, MasterCV, RolePlacementValue } from '../types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import TipTapField from './TipTapField'
import LanguageConfirmDialog from './LanguageConfirmDialog'
import { useAccount } from '../hooks/useAccount'
import { useAutoRender } from '../hooks/useAutoRender'

type Template = 'executive_bold' | 'plex_ledger' | 'slate_accent'
type OlderRoles = 'fold' | 'drop'
// 'all' maps to role_cutoff_years: null (backend default ~12y but user explicitly chose All)
type RoleCutoffOption = '8' | '10' | '12' | '15' | 'all'

// 'auto' is UI-only; Auto entries are stripped before sending to the backend.
type PlacementState = RolePlacementValue | 'auto'

type TailorBody = {
  variant: CVSlot
  template_key: Template
  role_cutoff_years: number | null
  older_roles: OlderRoles
  instructions: string | null
  target_language?: string
  role_placements?: Record<string, RolePlacementValue>
}

type TailorResponse = { markdown: string; pages: number | null }

type Props = { job: JobDetail; onChange: () => void }

/** Max automatic condense passes after a tailor or manual condense. */
const MAX_AUTO_PASSES = 2

/** Highest `attempt` the condense endpoint accepts (`Field(ge=1, le=3)`). */
const MAX_CONDENSE_ATTEMPT = 3

function cutoffToNumber(opt: RoleCutoffOption): number | null {
  if (opt === 'all') return null
  return parseInt(opt, 10)
}

/** Extract the year portion from an ISO date string, returning null if absent. */
function isoToYear(iso: string | null): number | null {
  if (!iso) return null
  const y = parseInt(iso.slice(0, 4), 10)
  return isNaN(y) ? null : y
}

export default function TailoringView({ job, onChange }: Props) {
  const { t } = useTranslation()
  const [cvs, setCvs] = useState<MasterCV[]>([])
  const [roles, setRoles] = useState<CareerRole[]>([])
  const [variant, setVariant] = useState<CVSlot>(
    (job.cv_variant_used as CVSlot) ||
      (job.assessment_json?.overall.recommended_cv_slot ?? 'slot_1')
  )
  // executive_bold is the product default everywhere (UI preselect, backend
  // body default, cover-letter template fallback). This component always
  // sends its selection, so the backend defaults are belt-and-braces.
  const [template, setTemplate] = useState<Template>('executive_bold')
  const [roleCutoff, setRoleCutoff] = useState<RoleCutoffOption>('12')
  const [olderRoles, setOlderRoles] = useState<OlderRoles>('fold')
  const [instructions, setInstructions] = useState('')

  // Role placement overrides panel state.
  // Initialize from job.role_placements: stored values seed the map, absent
  // roles stay 'auto'. hadStoredPlacements captures the initial condition so
  // we always send the map when the job already had placements (clearing
  // works by sending {} when all are reset to Auto).
  const hadStoredPlacements = useRef<boolean>(
    job.role_placements !== null && Object.keys(job.role_placements ?? {}).length > 0
  )
  const [placements, setPlacements] = useState<Record<string, PlacementState>>(() => {
    const stored = job.role_placements ?? {}
    const map: Record<string, PlacementState> = {}
    for (const [id, val] of Object.entries(stored)) {
      map[id] = val
    }
    return map
  })
  const [placementsDirty, setPlacementsDirty] = useState(false)
  const [placementsOpen, setPlacementsOpen] = useState(false)

  useEffect(() => {
    api.get<MasterCV[]>('/strategy/master-cvs').then(setCvs)
    api.get<CareerRole[]>('/career-base/roles').then(setRoles)
  }, [])

  const availableSlots = CV_SLOTS.filter((s) => cvs.find((c) => c.variant === s)?.content_md?.trim())
  const [md, setMd] = useState(job.tailored_cv_md)
  const [pdfUrl, setPdfUrl] = useState<string | null>(
    job.tailored_cv_pdf_path ? `${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}` : null
  )
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [quota, setQuota] = useState<QuotaError | null>(null)
  const [langDialogOpen, setLangDialogOpen] = useState(false)
  const [pages, setPages] = useState<number | null>(job.tailored_cv_pages ?? null)
  const [docxReady, setDocxReady] = useState<boolean>(!!job.tailored_cv_docx_path)
  // Persistent warning shown after exhausting auto-condense passes and still > 2 pages.
  const [stillTooLong, setStillTooLong] = useState(false)
  const { account } = useAccount()

  // Claim provenance (plan Step 3): the verifier's read, fired after tailor
  // and condense return (never inside them — tailoring latency stays put),
  // marked stale on any local edit, re-runnable from the panel. The export
  // interstitial fires once per CV version (sha) for overreach + confident
  // unsourced lines, and is remembered in localStorage.
  const mdRef = useRef<string>(job.tailored_cv_md)
  const [provenance, setProvenance] = useState<CvProvenance | null>(job.cv_provenance ?? null)
  const [provenanceStale, setProvenanceStale] = useState<boolean>(job.cv_provenance_stale)
  const [provBusy, setProvBusy] = useState(false)
  const [sourcesOpen, setSourcesOpen] = useState(false)
  const [gate, setGate] = useState<'pdf' | 'docx' | null>(null)
  const ackKey = (sha: string) => `clarumen_provenance_ack_${job.id}_${sha}`
  // The markdown the current read was computed on. Staleness compares TEXT,
  // not raw markdown: TipTap normalises formatting on mount and on every
  // keystroke, and a formatting-only change must not invalidate the read.
  const checkedMdRef = useRef<string>(job.tailored_cv_md)
  const textOf = (v: string) => v.replace(/[^\p{L}\p{N}]+/gu, ' ').trim()

  const runProvenance = async (trigger: 'tailor' | 'condense' | 'manual') => {
    const mdAtCall = mdRef.current
    setProvBusy(true)
    try {
      const p = await jobsApi.checkProvenance(job.id, trigger)
      checkedMdRef.current = mdAtCall
      setProvenance(p)
      setProvenanceStale(false)
      if (confidentUnsourced(p) > 0 && trigger === 'manual') setSourcesOpen(true)
    } catch {
      // Supplemental: keep the last read; the panel's button allows a retry.
    } finally {
      setProvBusy(false)
    }
  }

  const exportNeedsGate = (): boolean =>
    provenance !== null &&
    !provenanceStale &&
    confidentUnsourced(provenance) > 0 &&
    getLocalFlag(ackKey(provenance.source_md_sha256)) === null

  const guardExport = (e: React.MouseEvent, kind: 'pdf' | 'docx') => {
    if (!exportNeedsGate()) return
    e.preventDefault()
    setGate(kind)
  }

  const exportAnyway = () => {
    if (provenance) setLocalFlag(ackKey(provenance.source_md_sha256))
    const kind = gate
    setGate(null)
    if (kind === 'pdf') window.location.assign(`${BASE}/jobs/${job.id}/cv.pdf?download=1&t=${Date.now()}`)
    if (kind === 'docx') window.location.assign(`${BASE}/jobs/${job.id}/cv.docx?t=${Date.now()}`)
  }

  // Ref so the auto-condense loop can read current control values without
  // closuring over stale state. The loop is called immediately after tailor
  // resolves so these are always in sync with the controlled inputs.
  // How many condense passes have already run against the document now in `md`.
  // The manual Condense button reads it to escalate `attempt`; before 2026-08-25
  // it sent no `attempt` at all, so every click drew the weakest steer — measured
  // at 5.7% success versus 25.9% for the escalated one, and 0 for 13 on the
  // button itself (2026-08-24 ADR). Reset whenever `md` stops being the document
  // those passes were applied to.
  const condensePasses = useRef(0)

  useEffect(() => { mdRef.current = md }, [md])
  const controlsRef = useRef({ template, roleCutoff, olderRoles, instructions, placements, placementsDirty })
  useEffect(() => {
    controlsRef.current = { template, roleCutoff, olderRoles, instructions, placements, placementsDirty }
  })

  /**
   * Build the role_placements map to send to the backend. Returns undefined
   * when neither the user has touched the panel nor the job had stored
   * placements — in that case the key is omitted entirely from the body, and
   * the server uses its own stored value (which may also be null/empty).
   *
   * When we do send it: Auto entries are removed from the map so only explicit
   * overrides reach the backend. Sending {} clears all stored placements.
   */
  const buildPlacementsPayload = (
    pm: Record<string, PlacementState>,
    dirty: boolean,
  ): Record<string, RolePlacementValue> | undefined => {
    if (!dirty && !hadStoredPlacements.current) return undefined
    const result: Record<string, RolePlacementValue> = {}
    for (const [id, val] of Object.entries(pm)) {
      if (val !== 'auto') result[id] = val
    }
    return result
  }

  /** Build the shared body for both tailor and condense. */
  const buildControls = () => {
    const c = controlsRef.current
    const rp = buildPlacementsPayload(c.placements, c.placementsDirty)
    return {
      template_key: c.template,
      role_cutoff_years: cutoffToNumber(c.roleCutoff),
      older_roles: c.olderRoles,
      instructions: c.instructions.trim() || null,
      ...(rp !== undefined ? { role_placements: rp } : {}),
    }
  }

  /**
   * Run a single condense pass. Returns the updated page count, or null if
   * the render failed inside condense. Does NOT update component state —
   * callers do that so the auto-loop stays easy to reason about.
   */
  const runCondensePass = async (attempt = 1): Promise<{ markdown: string; pages: number | null }> => {
    // attempt >= 2 tells the backend a previous pass changed nothing — the
    // condense steer escalates to a doubled cut.
    const res = await api.post<TailorResponse>(`/jobs/${job.id}/cv/condense`, {
      ...buildControls(),
      attempt,
    })
    return res
  }

  /**
   * Auto-condense loop: called after tailor (or after the first manual condense)
   * when pages > 2. Runs up to MAX_AUTO_PASSES times, toasting before each pass.
   * Updates md, pages, pdfUrl, and stillTooLong from the final result.
   */
  const autoCondense = async (initialPages: number, initialMd: string) => {
    let currentMd = initialMd
    let currentPages: number | null = initialPages

    for (let pass = 1; pass <= MAX_AUTO_PASSES; pass++) {
      if (currentPages === null || currentPages <= 2) break
      toast(t('jobs.tailoring.autoCondensingToast', { count: currentPages }))
      try {
        const res = await runCondensePass(pass)
        condensePasses.current = pass
        currentMd = res.markdown
        currentPages = res.pages
      } catch {
        // If a condense pass errors, abort the loop and leave the current state
        break
      }
    }

    // ONE preview refresh per flow, from the final state — intermediate
    // refreshes reloaded the iframe per pass (3 loads per tailor).
    setPdfUrl(
      currentPages !== null ? `${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}` : null
    )
    // Condense ran its own verification render server-side, so the preview
    // already matches this markdown — tell the debounce, or it fires a
    // redundant PUT + WeasyPrint render ~1.2s after the flow ends. Skipped
    // when the render failed (pages null): there we DO want auto-render to
    // produce the PDF that is missing.
    if (currentPages !== null) markRendered(currentMd)
    setMd(currentMd)
    setPages(currentPages)
    setDocxReady(false)

    if (currentPages !== null && currentPages > 2) {
      setStillTooLong(true)
    } else {
      setStillTooLong(false)
    }
  }

  const fireTailor = async (targetLanguage?: string) => {
    setBusy('tailor')
    setError(null)
    setStillTooLong(false)
    condensePasses.current = 0
    try {
      const body: TailorBody = {
        variant,
        ...buildControls(),
      }
      if (targetLanguage) body.target_language = targetLanguage

      const res = await api.post<TailorResponse>(`/jobs/${job.id}/tailor`, body)

      setMd(res.markdown)
      setDocxReady(false)
      onChange()

      if (res.pages === null) {
        // Render failed server-side; markdown is valid but PDF is not ready.
        // Clear the stale PDF URL so the preview falls back to the empty state.
        setPdfUrl(null)
        setPages(null)
        return
      }

      setPages(res.pages)

      if (res.pages > 2) {
        // Auto-condense supersedes this render within seconds — defer the
        // single preview refresh to the end of the loop (still inside the
        // 'tailor' busy state so the button stays disabled throughout).
        await autoCondense(res.pages, res.markdown)
      } else {
        // Tailor stored the PDF server-side — refresh the preview directly.
        setPdfUrl(`${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
        markRendered(res.markdown)
        setStillTooLong(false)
      }
      void runProvenance('tailor')
    } catch (e) {
      const q = parseQuotaError(e)
      if (q) setQuota(q)
      else setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const tailor = async () => {
    const detected = job.detected_language
    const defaultLang = account?.cv_language ?? 'en'
    if (detected && detected !== defaultLang) {
      setLangDialogOpen(true)
      return
    }
    void fireTailor()
  }

  const saveMd = async () => {
    setBusy('save')
    setError(null)
    try {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: md })
      // Manual edits invalidate any previously rendered PDF/DOCX.
      setPdfUrl(null)
      setDocxReady(false)
      setPages(null)
      setStillTooLong(false)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const renderDoc = async (format: 'pdf' | 'docx') => {
    setBusy(format)
    setError(null)
    try {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: md })
      const res = await api.post<{ pages: number | null }>(
        `/jobs/${job.id}/cv/render`, { format, template_key: template }
      )
      if (format === 'pdf') {
        setPdfUrl(`${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
        setPages(res.pages ?? null)
        // This handler PUT `md` and rendered exactly it — without marking,
        // the debounce renders the same markdown again a second later.
        markRendered(md)
      } else {
        setDocxReady(true)
      }
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  /**
   * Manual condense button handler (visible when pages > 2). Sends current
   * control values, updates pages directly from the response. Does NOT trigger
   * the auto-loop — one intentional pass per click.
   *
   * The button is normally reached only after auto-condense has already spent
   * MAX_AUTO_PASSES and failed, so `attempt` continues that count rather than
   * restarting at 1 — which is precisely the state `attempt >= 2` describes to
   * the model ("a previous pass changed nothing").
   */
  const condense = async () => {
    setBusy('condense')
    setError(null)
    setStillTooLong(false)
    const attempt = Math.min(condensePasses.current + 1, MAX_CONDENSE_ATTEMPT)
    try {
      const res = await runCondensePass(attempt)
      condensePasses.current = attempt
      setMd(res.markdown)
      setDocxReady(false)
      if (res.pages !== null) {
        setPdfUrl(`${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
        markRendered(res.markdown)
        setPages(res.pages)
        if (res.pages > 2) {
          setStillTooLong(true)
        }
      } else {
        // Render failed — markdown is updated but PDF preview stale; let the
        // user click Render PDF manually.
        setPages(null)
      }
      onChange()
      void runProvenance('condense')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  // Editing the markdown clears the measured page count and any warnings.
  const onMarkdownChange = (v: string) => {
    setMd(v)
    setPages(null)
    setStillTooLong(false)
    condensePasses.current = 0
    if (provenance) setProvenanceStale(textOf(v) !== textOf(checkedMdRef.current))
  }

  // Debounced auto-render: after the user stops typing, save + re-render the
  // PDF preview so they never have to remember to press "Prepare PDF". Render
  // is free + local (WeasyPrint, no LLM), and `auto: true` keeps it out of the
  // activity log. Paused while a manual op is in flight.
  const { state: autoState, markRendered } = useAutoRender(md, {
    initial: job.tailored_cv_md,
    ready: busy === null && !!md.trim(),
    render: async (snapshot) => {
      await api.put(`/jobs/${job.id}/tailored-cv`, { markdown: snapshot })
      return api.post<{ pages: number | null }>(
        `/jobs/${job.id}/cv/render`,
        { format: 'pdf', template_key: template, auto: true },
      )
    },
    apply: (res) => {
      setPdfUrl(`${BASE}/jobs/${job.id}/cv.pdf?t=${Date.now()}`)
      setPages(res.pages ?? null)
      onChange()
    },
  })

  return (
    <div>
      {/* ── Toolbar row 1: slot + template + action buttons ── */}
      <div className="rounded-md border border-hairline bg-card px-3 py-2 mb-3 flex flex-wrap items-center gap-2">
        <Select value={variant} onValueChange={(v) => setVariant(v as CVSlot)}>
          <SelectTrigger className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {(availableSlots.length ? availableSlots : CV_SLOTS).map((s) => {
              const cv = cvs.find((c) => c.variant === s)
              const label = cv?.title?.trim() || s.replace('_', ' ')
              return <SelectItem key={s} value={s}>{label}</SelectItem>
            })}
          </SelectContent>
        </Select>
        <TooltipProvider>
          <Tooltip>
            <TooltipTrigger asChild>
              <Info className="h-4 w-4 text-muted-foreground cursor-default shrink-0" />
            </TooltipTrigger>
            <TooltipContent className="max-w-xs">
              <p>{t('jobs.tailoring.masterCvTooltip')}</p>
            </TooltipContent>
          </Tooltip>
        </TooltipProvider>

        <Select value={template} onValueChange={(v) => setTemplate(v as Template)}>
          <SelectTrigger className="w-52">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="executive_bold">{t('jobs.tailoring.templates.executiveBold')}</SelectItem>
            <SelectItem value="plex_ledger">{t('jobs.tailoring.templates.plexLedger')}</SelectItem>
            <SelectItem value="slate_accent">{t('jobs.tailoring.templates.slateAccent')}</SelectItem>
          </SelectContent>
        </Select>

        <Button onClick={tailor} disabled={busy !== null} size="sm">
          {busy === 'tailor' ? t('jobs.tailoring.tailoring') : md ? t('jobs.tailoring.retailor') : t('jobs.tailoring.tailor')}
        </Button>
        <Button onClick={saveMd} disabled={busy !== null} variant="outline" size="sm">
          {t('jobs.tailoring.saveMarkdown')}
        </Button>
        <Button onClick={() => renderDoc('pdf')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'pdf' ? t('common.rendering') : t('jobs.downloads.preparePdf')}
        </Button>
        <Button onClick={() => renderDoc('docx')} disabled={busy !== null || !md} variant="outline" size="sm">
          {busy === 'docx' ? t('common.rendering') : t('jobs.downloads.prepareDocx')}
        </Button>
      </div>

      {/* ── Toolbar row 2: role-depth controls ── */}
      <div className="rounded-md border border-hairline bg-card px-3 py-2 mb-3 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2">
          <Label className="text-sm text-muted-foreground whitespace-nowrap">
            {t('jobs.tailoring.roleCutoffLabel')}
          </Label>
          <Select value={roleCutoff} onValueChange={(v) => setRoleCutoff(v as RoleCutoffOption)}>
            <SelectTrigger className="w-36">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="8">{t('jobs.tailoring.roleCutoffYears', { count: 8 })}</SelectItem>
              <SelectItem value="10">{t('jobs.tailoring.roleCutoffYears', { count: 10 })}</SelectItem>
              <SelectItem value="12">{t('jobs.tailoring.roleCutoffYears', { count: 12 })}</SelectItem>
              <SelectItem value="15">{t('jobs.tailoring.roleCutoffYears', { count: 15 })}</SelectItem>
              <SelectItem value="all">{t('jobs.tailoring.roleCutoffAll')}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex items-center gap-2">
          <Label className="text-sm text-muted-foreground whitespace-nowrap">
            {t('jobs.tailoring.olderRolesLabel')}
          </Label>
          <Select value={olderRoles} onValueChange={(v) => setOlderRoles(v as OlderRoles)}>
            <SelectTrigger className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="fold">{t('jobs.tailoring.olderRolesFold')}</SelectItem>
              <SelectItem value="drop">{t('jobs.tailoring.olderRolesDrop')}</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {/* ── Role placement overrides panel ── */}
      {roles.length > 0 && (() => {
        const overrideCount = Object.values(placements).filter((v) => v !== 'auto').length
        return (
          <div className="rounded-md border border-hairline bg-card mb-3">
            <button
              type="button"
              onClick={() => setPlacementsOpen((o) => !o)}
              className="w-full flex items-center gap-2 px-3 py-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
            >
              {placementsOpen ? (
                <ChevronDown className="h-4 w-4 shrink-0" />
              ) : (
                <ChevronRight className="h-4 w-4 shrink-0" />
              )}
              <span>{t('jobs.tailoring.rolePlacementsLabel')}</span>
              {overrideCount > 0 && (
                <Badge variant="secondary" className="ml-auto text-xs">
                  {t('jobs.tailoring.rolePlacementsOverride', { count: overrideCount })}
                </Badge>
              )}
            </button>

            {placementsOpen && (
              <div className="border-t border-hairline divide-y divide-hairline">
                {roles.map((role) => {
                  const startYear = isoToYear(role.start_date)
                  const endYear = isoToYear(role.end_date)
                  const dateRange = startYear
                    ? endYear
                      ? `${startYear}–${endYear}`
                      : `${startYear}–now`
                    : null
                  const current = placements[role.id] ?? 'auto'

                  return (
                    <div key={role.id} className="flex items-center gap-3 px-3 py-2">
                      <span className="flex-1 min-w-0 text-sm truncate">
                        <span className="font-medium text-foreground">{role.company}</span>
                        <span className="text-muted-foreground"> — {role.title}</span>
                        {dateRange && (
                          <span className="text-muted-foreground"> · {dateRange}</span>
                        )}
                      </span>
                      <Select
                        value={current}
                        onValueChange={(v) => {
                          const val = v as PlacementState
                          setPlacements((prev) => ({ ...prev, [role.id]: val }))
                          setPlacementsDirty(true)
                        }}
                      >
                        <SelectTrigger className="w-40 shrink-0 text-xs h-8">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="auto">{t('jobs.tailoring.rolePlacementAuto')}</SelectItem>
                          <SelectItem value="main">{t('jobs.tailoring.rolePlacementMain')}</SelectItem>
                          <SelectItem value="other">{t('jobs.tailoring.rolePlacementOther')}</SelectItem>
                          <SelectItem value="exclude">{t('jobs.tailoring.rolePlacementExclude')}</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )
      })()}

      {/* ── Sources panel (claim provenance) ── */}
      <SourcesPanel
        provenance={provenance}
        stale={provenanceStale}
        md={md}
        busy={provBusy}
        hasCv={!!md.trim()}
        open={sourcesOpen}
        onOpenChange={setSourcesOpen}
        onCheck={() => void runProvenance('manual')}
      />

      {/* ── Instructions textarea ── */}
      <div className="mb-3">
        <Label className="text-sm text-muted-foreground mb-1 block">
          {t('jobs.tailoring.instructionsLabel')}
        </Label>
        <Textarea
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder={t('jobs.tailoring.instructionsPlaceholder')}
          maxLength={500}
          rows={2}
          className="resize-none text-sm"
        />
        {instructions.length > 400 && (
          <p className="text-xs text-muted-foreground mt-1 text-right">
            {instructions.length}/500
          </p>
        )}
      </div>

      {/* ── Downloads row ── */}
      {(pdfUrl || docxReady) && (
        <div className="mb-3 flex flex-wrap items-center gap-2 justify-end">
          <p className="w-full text-right text-xs text-muted-foreground">
            {t('jobs.downloads.tailoredNote')}
          </p>
          {pdfUrl && (
            <Button asChild variant="ghost" size="sm">
              {/* download=1 → attachment disposition; the iframe preview uses
                  the inline default so reloads never trigger downloads. */}
              <a href={`${BASE}/jobs/${job.id}/cv.pdf?download=1&t=${Date.now()}`} onClick={(e) => guardExport(e, 'pdf')}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadPdf')}
              </a>
            </Button>
          )}
          {docxReady && (
            <Button asChild variant="ghost" size="sm">
              <a href={`${BASE}/jobs/${job.id}/cv.docx?t=${Date.now()}`} onClick={(e) => guardExport(e, 'docx')}>
                <Download className="h-4 w-4" />
                {t('jobs.downloads.downloadDocx')}
              </a>
            </Button>
          )}
        </div>
      )}

      {quota && <UpgradePrompt error={quota} className="mb-2" />}
      {error && <p className="text-destructive text-sm mb-2">{error}</p>}

      {/* ── Page count badge / condense banner ── */}
      {pages != null && (pages > 2 ? (
        <div className="mb-3 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 flex flex-wrap items-center gap-2">
          <p className="text-destructive text-sm flex-1 min-w-[12rem]">
            {t('jobs.tailoring.tooLong', { count: pages })}
          </p>
          <Button onClick={condense} disabled={busy !== null} size="sm">
            {busy === 'condense' ? t('jobs.tailoring.condensing') : t('jobs.tailoring.condense')}
          </Button>
        </div>
      ) : (
        <p className="mb-3 text-sm text-muted-foreground">
          {t('jobs.tailoring.pageCount', { count: pages })}
        </p>
      ))}

      {/* ── Persistent warning: auto-condense exhausted and still > 2 pages ── */}
      {stillTooLong && (
        <div className="mb-3 rounded-md border border-attention/40 bg-attention/10 px-3 py-2">
          <p className="text-sm text-foreground/85">
            {t('jobs.tailoring.stillTooLong', { count: pages ?? 0 })}
          </p>
        </div>
      )}

      {/* Quiet workflow pointer: tabs are islands, so after a tailored CV
          exists, name the next step in the application ritual instead of
          assuming the user knows the order. */}
      {md && (
        <p className="mb-3 text-[13px] text-muted-foreground">
          {t('jobs.tailoring.nextStep')}{' '}
          <Link
            to="?tab=cover"
            className="underline underline-offset-2 text-foreground/80 hover:text-primary"
          >
            {t('jobs.detail.tabs.cover')}
          </Link>
          {' →'}
        </p>
      )}

      {/* ── Editor + PDF preview ── */}
      <div className="flex items-center justify-end h-4 mb-1">
        {autoState === 'rendering' && (
          <span className="text-xs text-muted-foreground animate-pulse">{t('jobs.autoRender.updating')}</span>
        )}
        {autoState === 'done' && (
          <span className="text-xs text-faint">{t('jobs.autoRender.updated')}</span>
        )}
        {autoState === 'error' && (
          <span className="text-xs text-amber-600 dark:text-amber-400">{t('jobs.autoRender.error')}</span>
        )}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <TipTapField
          value={md}
          onChange={onMarkdownChange}
          placeholder={t('jobs.tailorEmpty')}
          minHeight="65vh"
        />
        <Card className="border-hairline shadow-xs">
          <CardContent className="p-0 overflow-hidden">
            {pdfUrl ? (
              <iframe src={pdfUrl} title="cv-pdf" className="w-full bg-white" style={{ height: '70vh' }} />
            ) : (
              <p className="p-6 text-sm text-muted-foreground">{t('jobs.pdfEmpty')}</p>
            )}
          </CardContent>
        </Card>
      </div>

      <AlertDialog open={gate !== null} onOpenChange={(o) => { if (!o) setGate(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {t('jobs.tailoring.sources.gateTitle', { count: confidentUnsourced(provenance) })}
            </AlertDialogTitle>
            <AlertDialogDescription>{t('jobs.tailoring.sources.gateBody')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel onClick={() => { setGate(null); setSourcesOpen(true) }}>
              {t('jobs.tailoring.sources.gateReview')}
            </AlertDialogCancel>
            <AlertDialogAction onClick={exportAnyway}>{t('jobs.tailoring.sources.gateExport')}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {job.detected_language && account && (
        <LanguageConfirmDialog
          open={langDialogOpen}
          onOpenChange={setLangDialogOpen}
          detectedLanguage={job.detected_language}
          defaultLanguage={account.cv_language}
          onPick={(lang) => void fireTailor(lang)}
        />
      )}
    </div>
  )
}
