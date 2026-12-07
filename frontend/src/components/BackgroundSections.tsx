import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import {
  Award,
  BookText,
  GraduationCap,
  HeartHandshake,
  Lightbulb,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { api } from '../api'
import type {
  Credential,
  CredentialKind,
  Education,
  Interest,
  Patent,
  PatentStatus,
  Publication,
  Volunteering,
} from '../types'
import { fmtMonth, isoToMonth, monthToIso } from '@/lib/dates'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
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

// Empty string → null so optional fields clear cleanly on the API.
const nn = (s: string): string | null => (s.trim() ? s.trim() : null)

function fmtRange(start: string | null, end: string | null): string {
  if (!start && !end) return ''
  return `${fmtMonth(start) || '—'} – ${fmtMonth(end) || '…'}`
}

// ── Education modal ──────────────────────────────────────────────────────────
function EducationModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: Education | null
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [institution, setInstitution] = useState(initial?.institution ?? '')
  const [degree, setDegree] = useState(initial?.degree ?? '')
  const [field, setField] = useState(initial?.field_of_study ?? '')
  const [startDate, setStartDate] = useState(isoToMonth(initial?.start_date ?? null))
  const [endDate, setEndDate] = useState(isoToMonth(initial?.end_date ?? null))
  const [location, setLocation] = useState(initial?.location ?? '')
  const [grade, setGrade] = useState(initial?.grade ?? '')
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!institution.trim()) {
      setError(t('careerBase.background.institutionRequired'))
      return
    }
    setBusy(true)
    setError(null)
    const payload = {
      institution: institution.trim(),
      degree: nn(degree),
      field_of_study: nn(field),
      start_date: monthToIso(startDate),
      end_date: monthToIso(endDate),
      location: nn(location),
      grade: nn(grade),
      notes: nn(notes),
    }
    try {
      if (initial) await api.put(`/background/education/${initial.id}`, payload)
      else await api.post('/background/education', payload)
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editEducation')
              : t('careerBase.background.addEducation')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="space-y-1.5">
            <Label htmlFor="edu-institution">{t('careerBase.background.institution')}</Label>
            <Input id="edu-institution" value={institution} maxLength={200}
              onChange={(e) => setInstitution(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="edu-degree">{t('careerBase.background.degree')}</Label>
              <Input id="edu-degree" value={degree} maxLength={200}
                onChange={(e) => setDegree(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edu-field">{t('careerBase.background.fieldOfStudy')}</Label>
              <Input id="edu-field" value={field} maxLength={200}
                onChange={(e) => setField(e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="edu-start">{t('careerBase.background.startDate')}</Label>
              <Input id="edu-start" type="month" value={startDate}
                onChange={(e) => setStartDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edu-end">{t('careerBase.background.endDate')}</Label>
              <Input id="edu-end" type="month" value={endDate}
                onChange={(e) => setEndDate(e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="edu-location">{t('careerBase.background.location')}</Label>
              <Input id="edu-location" value={location} maxLength={200}
                onChange={(e) => setLocation(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edu-grade">{t('careerBase.background.grade')}</Label>
              <Input id="edu-grade" value={grade} maxLength={60}
                placeholder={t('careerBase.background.gradePlaceholder')}
                onChange={(e) => setGrade(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="edu-notes">{t('careerBase.background.notes')}</Label>
            <Textarea id="edu-notes" value={notes} rows={3} maxLength={4000}
              onChange={(e) => setNotes(e.target.value)} />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}

// ── Credential modal (certification | course) ───────────────────────────────
function CredentialModal({
  initial,
  defaultKind,
  onClose,
  onSaved,
}: {
  initial: Credential | null
  defaultKind: CredentialKind
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<CredentialKind>(initial?.kind ?? defaultKind)
  const [name, setName] = useState(initial?.name ?? '')
  const [issuer, setIssuer] = useState(initial?.issuer ?? '')
  const [issueDate, setIssueDate] = useState(isoToMonth(initial?.issue_date ?? null))
  const [expiryDate, setExpiryDate] = useState(isoToMonth(initial?.expiry_date ?? null))
  const [credentialId, setCredentialId] = useState(initial?.credential_id ?? '')
  const [url, setUrl] = useState(initial?.url ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!name.trim()) {
      setError(t('careerBase.background.nameRequired'))
      return
    }
    setBusy(true)
    setError(null)
    const payload = {
      kind,
      name: name.trim(),
      issuer: nn(issuer),
      issue_date: monthToIso(issueDate),
      expiry_date: monthToIso(expiryDate),
      credential_id: nn(credentialId),
      url: nn(url),
    }
    try {
      if (initial) await api.put(`/background/credentials/${initial.id}`, payload)
      else await api.post('/background/credentials', payload)
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editCredential')
              : t('careerBase.background.addCredential')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="cred-kind">{t('careerBase.background.kind')}</Label>
              <Select value={kind} onValueChange={(v) => setKind(v as CredentialKind)}>
                <SelectTrigger id="cred-kind"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="certification">
                    {t('careerBase.background.certification')}
                  </SelectItem>
                  <SelectItem value="course">{t('careerBase.background.course')}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cred-issuer">{t('careerBase.background.issuer')}</Label>
              <Input id="cred-issuer" value={issuer} maxLength={200}
                onChange={(e) => setIssuer(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cred-name">{t('careerBase.background.credentialName')}</Label>
            <Input id="cred-name" value={name} maxLength={200}
              onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="cred-issued">{t('careerBase.background.issueDate')}</Label>
              <Input id="cred-issued" type="month" value={issueDate}
                onChange={(e) => setIssueDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cred-expiry">{t('careerBase.background.expiryDate')}</Label>
              <Input id="cred-expiry" type="month" value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="cred-id">{t('careerBase.background.credentialId')}</Label>
              <Input id="cred-id" value={credentialId} maxLength={200}
                onChange={(e) => setCredentialId(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cred-url">{t('careerBase.background.url')}</Label>
              <Input id="cred-url" value={url} maxLength={300}
                onChange={(e) => setUrl(e.target.value)} />
            </div>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}

// ── Main sections ────────────────────────────────────────────────────────────
function VolunteeringModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: Volunteering | null
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [organization, setOrganization] = useState(initial?.organization ?? '')
  const [role, setRole] = useState(initial?.role ?? '')
  const [startDate, setStartDate] = useState(isoToMonth(initial?.start_date ?? null))
  const [endDate, setEndDate] = useState(isoToMonth(initial?.end_date ?? null))
  const [location, setLocation] = useState(initial?.location ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!organization.trim()) {
      setError(t('careerBase.background.organizationRequired'))
      return
    }
    setBusy(true)
    setError(null)
    const payload = {
      organization: organization.trim(),
      role: nn(role),
      start_date: monthToIso(startDate),
      end_date: monthToIso(endDate),
      location: nn(location),
      description: nn(description),
    }
    try {
      if (initial) await api.put(`/background/volunteering/${initial.id}`, payload)
      else await api.post('/background/volunteering', payload)
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editVolunteering')
              : t('careerBase.background.addVolunteering')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="space-y-1.5">
            <Label htmlFor="vol-org">{t('careerBase.background.organization')}</Label>
            <Input id="vol-org" value={organization} maxLength={200}
              onChange={(e) => setOrganization(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="vol-role">{t('careerBase.background.volRole')}</Label>
            <Input id="vol-role" value={role} maxLength={200}
              onChange={(e) => setRole(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="vol-start">{t('careerBase.background.startDate')}</Label>
              <Input id="vol-start" type="month" value={startDate}
                onChange={(e) => setStartDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="vol-end">{t('careerBase.background.endDate')}</Label>
              <Input id="vol-end" type="month" value={endDate}
                onChange={(e) => setEndDate(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="vol-location">{t('careerBase.background.location')}</Label>
            <Input id="vol-location" value={location} maxLength={200}
              onChange={(e) => setLocation(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="vol-desc">{t('careerBase.background.description')}</Label>
            <Textarea id="vol-desc" value={description} rows={3} maxLength={4000}
              onChange={(e) => setDescription(e.target.value)} />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t('common.cancel')}
          </Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}


function PublicationModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: Publication | null
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [title, setTitle] = useState(initial?.title ?? '')
  const [authors, setAuthors] = useState(initial?.authors ?? '')
  const [venue, setVenue] = useState(initial?.venue ?? '')
  const [year, setYear] = useState(initial?.year ? String(initial.year) : '')
  const [url, setUrl] = useState(initial?.url ?? '')
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!title.trim()) {
      setError(t('careerBase.background.titleRequired'))
      return
    }
    setBusy(true)
    setError(null)
    const payload = {
      title: title.trim(),
      authors: nn(authors),
      venue: nn(venue),
      year: year.trim() ? Number(year.trim()) : null,
      url: nn(url),
      notes: nn(notes),
    }
    try {
      if (initial) await api.put(`/background/publications/${initial.id}`, payload)
      else await api.post('/background/publications', payload)
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editPublication')
              : t('careerBase.background.addPublication')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="space-y-1.5">
            <Label htmlFor="pub-title">{t('careerBase.background.pubTitle')}</Label>
            <Input id="pub-title" value={title} maxLength={300}
              onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pub-authors">{t('careerBase.background.authors')}</Label>
            <Input id="pub-authors" value={authors} maxLength={500}
              onChange={(e) => setAuthors(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="pub-venue">{t('careerBase.background.venue')}</Label>
              <Input id="pub-venue" value={venue} maxLength={300}
                onChange={(e) => setVenue(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pub-year">{t('careerBase.background.year')}</Label>
              <Input id="pub-year" type="number" value={year}
                onChange={(e) => setYear(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pub-url">{t('careerBase.background.url')}</Label>
            <Input id="pub-url" value={url} maxLength={300}
              onChange={(e) => setUrl(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pub-notes">{t('careerBase.background.notes')}</Label>
            <Textarea id="pub-notes" value={notes} rows={2} maxLength={4000}
              onChange={(e) => setNotes(e.target.value)} />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>{t('common.cancel')}</Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}


function PatentModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: Patent | null
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [title, setTitle] = useState(initial?.title ?? '')
  const [inventors, setInventors] = useState(initial?.inventors ?? '')
  const [patentNumber, setPatentNumber] = useState(initial?.patent_number ?? '')
  const [status, setStatus] = useState<PatentStatus>(initial?.status ?? 'pending')
  const [filingDate, setFilingDate] = useState(isoToMonth(initial?.filing_date ?? null))
  const [grantDate, setGrantDate] = useState(isoToMonth(initial?.grant_date ?? null))
  const [url, setUrl] = useState(initial?.url ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!title.trim()) {
      setError(t('careerBase.background.titleRequired'))
      return
    }
    setBusy(true)
    setError(null)
    const payload = {
      title: title.trim(),
      inventors: nn(inventors),
      patent_number: nn(patentNumber),
      status,
      filing_date: monthToIso(filingDate),
      grant_date: monthToIso(grantDate),
      url: nn(url),
    }
    try {
      if (initial) await api.put(`/background/patents/${initial.id}`, payload)
      else await api.post('/background/patents', payload)
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editPatent')
              : t('careerBase.background.addPatent')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="space-y-1.5">
            <Label htmlFor="pat-title">{t('careerBase.background.patTitle')}</Label>
            <Input id="pat-title" value={title} maxLength={300}
              onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="pat-number">{t('careerBase.background.patentNumber')}</Label>
              <Input id="pat-number" value={patentNumber} maxLength={100}
                onChange={(e) => setPatentNumber(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pat-status">{t('careerBase.background.status')}</Label>
              <Select value={status} onValueChange={(v) => setStatus(v as PatentStatus)}>
                <SelectTrigger id="pat-status"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="pending">{t('careerBase.background.statusPending')}</SelectItem>
                  <SelectItem value="granted">{t('careerBase.background.statusGranted')}</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pat-inventors">{t('careerBase.background.inventors')}</Label>
            <Input id="pat-inventors" value={inventors} maxLength={500}
              onChange={(e) => setInventors(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="pat-filing">{t('careerBase.background.filingDate')}</Label>
              <Input id="pat-filing" type="month" value={filingDate}
                onChange={(e) => setFilingDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pat-grant">{t('careerBase.background.grantDate')}</Label>
              <Input id="pat-grant" type="month" value={grantDate}
                onChange={(e) => setGrantDate(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="pat-url">{t('careerBase.background.url')}</Label>
            <Input id="pat-url" value={url} maxLength={300}
              onChange={(e) => setUrl(e.target.value)} />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>{t('common.cancel')}</Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}


// ── Interest modal ───────────────────────────────────────────────────────────
// One free-text row per interest. Sentence-length entries are fine — the LLM
// picks a comma-line vs bullet-list layout per migration 0132/0133.
function InterestModal({
  initial,
  onClose,
  onSaved,
}: {
  initial: Interest | null
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [text, setText] = useState(initial?.text ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const save = async () => {
    if (!text.trim()) {
      setError(t('careerBase.background.interestTextRequired'))
      return
    }
    setBusy(true)
    setError(null)
    try {
      if (initial) await api.put(`/background/interests/${initial.id}`, { text: text.trim() })
      else await api.post('/background/interests', { text: text.trim() })
      toast.success(t('careerBase.background.saved'))
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : t('common.error'))
      // Reset busy on failure only — on success onClose() above has
      // already unmounted this modal, so a finally-set would fire after
      // unmount (Batch 6 audit P2).
      setBusy(false)
    }
  }

  return (
    <ResponsiveDialog open onOpenChange={(o) => !o && onClose()}>
      <ResponsiveDialogContent className="sm:max-w-lg">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {initial
              ? t('careerBase.background.editInterest')
              : t('careerBase.background.addInterest')}
          </ResponsiveDialogTitle>
        </ResponsiveDialogHeader>
        <div className="space-y-4 px-1">
          <div className="space-y-1.5">
            <Label htmlFor="int-text">{t('careerBase.background.interestText')}</Label>
            <Textarea
              id="int-text"
              value={text}
              maxLength={500}
              rows={3}
              placeholder={t('careerBase.background.interestTextPlaceholder')}
              onChange={(e) => setText(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">{text.length} / 500</p>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <ResponsiveDialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>{t('common.cancel')}</Button>
          <Button onClick={save} disabled={busy}>{t('common.save')}</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}


export default function BackgroundSections() {
  const { t } = useTranslation()
  const [education, setEducation] = useState<Education[] | null>(null)
  const [credentials, setCredentials] = useState<Credential[] | null>(null)
  const [volunteering, setVolunteering] = useState<Volunteering[] | null>(null)
  const [publications, setPublications] = useState<Publication[] | null>(null)
  const [patents, setPatents] = useState<Patent[] | null>(null)
  const [interests, setInterests] = useState<Interest[] | null>(null)
  const [eduModal, setEduModal] = useState<Education | 'new' | null>(null)
  const [credModal, setCredModal] = useState<Credential | 'new' | null>(null)
  const [volModal, setVolModal] = useState<Volunteering | 'new' | null>(null)
  const [pubModal, setPubModal] = useState<Publication | 'new' | null>(null)
  const [patModal, setPatModal] = useState<Patent | 'new' | null>(null)
  const [intModal, setIntModal] = useState<Interest | 'new' | null>(null)
  const [pendingDelete, setPendingDelete] = useState<
    {
      type: 'education' | 'credentials' | 'volunteering' | 'publications' | 'patents' | 'interests'
      id: string
    } | null
  >(null)
  const [extracting, setExtracting] = useState(false)

  const loadEducation = () =>
    api.get<Education[]>('/background/education').then(setEducation).catch(() => setEducation([]))
  const loadCredentials = () =>
    api
      .get<Credential[]>('/background/credentials')
      .then(setCredentials)
      .catch(() => setCredentials([]))
  const loadVolunteering = () =>
    api
      .get<Volunteering[]>('/background/volunteering')
      .then(setVolunteering)
      .catch(() => setVolunteering([]))
  const loadPublications = () =>
    api
      .get<Publication[]>('/background/publications')
      .then(setPublications)
      .catch(() => setPublications([]))
  const loadPatents = () =>
    api.get<Patent[]>('/background/patents').then(setPatents).catch(() => setPatents([]))
  const loadInterests = () =>
    api.get<Interest[]>('/background/interests').then(setInterests).catch(() => setInterests([]))

  useEffect(() => {
    loadEducation()
    loadCredentials()
    loadVolunteering()
    loadPublications()
    loadPatents()
    loadInterests()
  }, [])

  const extractFromCareerBase = async () => {
    setExtracting(true)
    try {
      const res = await api.post<{
        education_created: number
        credentials_created: number
        contact_updated: number
      }>('/background/extract-from-career-base', {})
      if (res.education_created + res.credentials_created + res.contact_updated > 0) {
        toast.success(
          t('careerBase.background.extractDone', {
            education: res.education_created,
            credentials: res.credentials_created,
          }),
        )
        loadEducation()
        loadCredentials()
      } else {
        toast.info(t('careerBase.background.extractNone'))
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setExtracting(false)
    }
  }

  const confirmDelete = async () => {
    if (!pendingDelete) return
    try {
      await api.delete(`/background/${pendingDelete.type}/${pendingDelete.id}`)
      toast.success(t('careerBase.background.deleted'))
      if (pendingDelete.type === 'education') loadEducation()
      else if (pendingDelete.type === 'volunteering') loadVolunteering()
      else if (pendingDelete.type === 'publications') loadPublications()
      else if (pendingDelete.type === 'patents') loadPatents()
      else if (pendingDelete.type === 'interests') loadInterests()
      else loadCredentials()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setPendingDelete(null)
    }
  }

  return (
    <div className="mt-8 space-y-6">
      {education?.length === 0 && credentials?.length === 0 && (
        <div className="flex items-center justify-between gap-3 rounded-md border border-dashed border-hairline px-3 py-2.5">
          <p className="text-xs text-muted-foreground">
            {t('careerBase.background.extractHint')}
          </p>
          <Button
            variant="outline"
            size="sm"
            className="shrink-0"
            onClick={extractFromCareerBase}
            disabled={extracting}
          >
            <Sparkles className="h-4 w-4 text-primary" />
            {t('careerBase.background.extractFromCv')}
          </Button>
        </div>
      )}

      {/* Education */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <GraduationCap className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.educationTitle')}
            {!!education?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{education.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setEduModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addEducation')}
          </Button>
        </div>
        {education === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : education.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">{t('careerBase.background.educationEmpty')}</p>
        ) : (
          <ul className="divide-y divide-hairline">
            {education.map((e) => (
              <li
                key={e.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">
                    {[e.degree, e.field_of_study].filter(Boolean).join(', ') || e.institution}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {e.degree || e.field_of_study ? `${e.institution} · ` : ''}
                    {fmtRange(e.start_date, e.end_date)}
                    {e.location ? ` · ${e.location}` : ''}
                    {e.grade ? ` · ${e.grade}` : ''}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setEduModal(e)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'education', id: e.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Certifications & Courses */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <Award className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.credentialsTitle')}
            {!!credentials?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{credentials.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setCredModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addCredential')}
          </Button>
        </div>
        {credentials === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : credentials.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">
            {t('careerBase.background.credentialsEmpty')}
          </p>
        ) : (
          <ul className="divide-y divide-hairline">
            {credentials.map((c) => (
              <li
                key={c.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">
                    {c.name}
                    <Badge variant="secondary" className="ml-2 align-middle px-1.5 py-0 text-[11px] font-normal">
                      {c.kind === 'course'
                        ? t('careerBase.background.course')
                        : t('careerBase.background.certification')}
                    </Badge>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {[
                      c.issuer,
                      fmtMonth(c.issue_date),
                      c.expiry_date &&
                        t('careerBase.background.expiresOn', { date: fmtMonth(c.expiry_date) }),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setCredModal(c)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'credentials', id: c.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Volunteering */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <HeartHandshake className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.volunteeringTitle')}
            {!!volunteering?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{volunteering.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setVolModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addVolunteering')}
          </Button>
        </div>
        {volunteering === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : volunteering.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">
            {t('careerBase.background.volunteeringEmpty')}
          </p>
        ) : (
          <ul className="divide-y divide-hairline">
            {volunteering.map((v) => (
              <li
                key={v.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">
                    {[v.role, v.organization].filter(Boolean).join(', ') || v.organization}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {v.role ? `${v.organization} · ` : ''}
                    {fmtRange(v.start_date, v.end_date)}
                    {v.location ? ` · ${v.location}` : ''}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setVolModal(v)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'volunteering', id: v.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Publications */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <BookText className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.publicationsTitle')}
            {!!publications?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{publications.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setPubModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addPublication')}
          </Button>
        </div>
        {publications === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : publications.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">
            {t('careerBase.background.publicationsEmpty')}
          </p>
        ) : (
          <ul className="divide-y divide-hairline">
            {publications.map((p) => (
              <li key={p.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">{p.title}</p>
                  <p className="text-xs text-muted-foreground">
                    {[p.venue, p.year].filter(Boolean).join(' · ')}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setPubModal(p)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'publications', id: p.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Patents */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <Lightbulb className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.patentsTitle')}
            {!!patents?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{patents.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setPatModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addPatent')}
          </Button>
        </div>
        {patents === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : patents.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">
            {t('careerBase.background.patentsEmpty')}
          </p>
        ) : (
          <ul className="divide-y divide-hairline">
            {patents.map((p) => (
              <li key={p.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">
                    {p.title}
                    <Badge variant="secondary" className="ml-2 align-middle px-1.5 py-0 text-[11px] font-normal">
                      {p.status === 'granted'
                        ? t('careerBase.background.statusGranted')
                        : t('careerBase.background.statusPending')}
                    </Badge>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {[
                      p.patent_number,
                      p.grant_date
                        ? t('careerBase.background.grantedOn', { date: fmtMonth(p.grant_date) })
                        : p.filing_date
                          ? t('careerBase.background.filedOn', { date: fmtMonth(p.filing_date) })
                          : '',
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setPatModal(p)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'patents', id: p.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Interests & activities (one row per item, sentences welcome) */}
      <section className="overflow-hidden rounded-lg border bg-card shadow-xs">
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
            <Sparkles className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.interestsTitle')}
            {!!interests?.length && (
              <span className="text-sm font-normal tabular-nums text-muted-foreground">{interests.length}</span>
            )}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setIntModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addInterest')}
          </Button>
        </div>
        <p className="border-b border-hairline px-4 py-2.5 text-xs text-muted-foreground">
          {t('careerBase.background.interestsHint')}
        </p>
        {interests === null ? (
          <Skeleton className="mx-4 my-3 h-12" />
        ) : interests.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">{t('careerBase.background.interestsEmpty')}</p>
        ) : (
          <ul className="divide-y divide-hairline">
            {interests.map((i) => (
              <li
                key={i.id}
                className="group flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-muted/40"
              >
                <p className="text-sm text-foreground min-w-0 break-words">{i.text}</p>
                <div className="flex shrink-0 gap-1 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-foreground"
                    onClick={() => setIntModal(i)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={() => setPendingDelete({ type: 'interests', id: i.id })}
                    aria-label={t('common.delete')}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {eduModal && (
        <EducationModal
          initial={eduModal === 'new' ? null : eduModal}
          onClose={() => setEduModal(null)}
          onSaved={loadEducation}
        />
      )}
      {volModal && (
        <VolunteeringModal
          initial={volModal === 'new' ? null : volModal}
          onClose={() => setVolModal(null)}
          onSaved={loadVolunteering}
        />
      )}
      {pubModal && (
        <PublicationModal
          initial={pubModal === 'new' ? null : pubModal}
          onClose={() => setPubModal(null)}
          onSaved={loadPublications}
        />
      )}
      {patModal && (
        <PatentModal
          initial={patModal === 'new' ? null : patModal}
          onClose={() => setPatModal(null)}
          onSaved={loadPatents}
        />
      )}
      {credModal && (
        <CredentialModal
          initial={credModal === 'new' ? null : credModal}
          defaultKind="certification"
          onClose={() => setCredModal(null)}
          onSaved={loadCredentials}
        />
      )}
      {intModal && (
        <InterestModal
          initial={intModal === 'new' ? null : intModal}
          onClose={() => setIntModal(null)}
          onSaved={loadInterests}
        />
      )}

      <AlertDialog open={pendingDelete !== null} onOpenChange={(o) => !o && setPendingDelete(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('careerBase.background.deleteTitle')}</AlertDialogTitle>
            <AlertDialogDescription>
              {t('careerBase.background.deleteBody')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={confirmDelete}>{t('common.delete')}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
