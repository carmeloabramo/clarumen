import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Award, GraduationCap, HeartHandshake, Pencil, Plus, Sparkles, Trash2 } from 'lucide-react'
import { api } from '../api'
import type { Account, Credential, CredentialKind, Education, Volunteering } from '../types'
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
  return `${start ?? '—'} – ${end ?? '…'}`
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
  const [startDate, setStartDate] = useState(initial?.start_date ?? '')
  const [endDate, setEndDate] = useState(initial?.end_date ?? '')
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
      start_date: nn(startDate),
      end_date: nn(endDate),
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
    } finally {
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
              <Input id="edu-start" type="date" value={startDate}
                onChange={(e) => setStartDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edu-end">{t('careerBase.background.endDate')}</Label>
              <Input id="edu-end" type="date" value={endDate}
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
  const [issueDate, setIssueDate] = useState(initial?.issue_date ?? '')
  const [expiryDate, setExpiryDate] = useState(initial?.expiry_date ?? '')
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
      issue_date: nn(issueDate),
      expiry_date: nn(expiryDate),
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
    } finally {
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
              <Input id="cred-issued" type="date" value={issueDate}
                onChange={(e) => setIssueDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cred-expiry">{t('careerBase.background.expiryDate')}</Label>
              <Input id="cred-expiry" type="date" value={expiryDate}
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
  const [startDate, setStartDate] = useState(initial?.start_date ?? '')
  const [endDate, setEndDate] = useState(initial?.end_date ?? '')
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
      start_date: nn(startDate),
      end_date: nn(endDate),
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
    } finally {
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
              <Input id="vol-start" type="date" value={startDate}
                onChange={(e) => setStartDate(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="vol-end">{t('careerBase.background.endDate')}</Label>
              <Input id="vol-end" type="date" value={endDate}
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


export default function BackgroundSections() {
  const { t } = useTranslation()
  const [education, setEducation] = useState<Education[] | null>(null)
  const [credentials, setCredentials] = useState<Credential[] | null>(null)
  const [volunteering, setVolunteering] = useState<Volunteering[] | null>(null)
  const [eduModal, setEduModal] = useState<Education | 'new' | null>(null)
  const [credModal, setCredModal] = useState<Credential | 'new' | null>(null)
  const [volModal, setVolModal] = useState<Volunteering | 'new' | null>(null)
  const [pendingDelete, setPendingDelete] = useState<
    { type: 'education' | 'credentials' | 'volunteering'; id: string } | null
  >(null)
  const [extracting, setExtracting] = useState(false)
  // Interests live on the account (array); edited here as a comma-separated line.
  const [interests, setInterests] = useState('')
  const [interestsSaved, setInterestsSaved] = useState('')
  const [savingInterests, setSavingInterests] = useState(false)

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

  useEffect(() => {
    loadEducation()
    loadCredentials()
    loadVolunteering()
    api
      .get<Account>('/accounts/me')
      .then((a) => {
        const joined = (a.interests ?? []).join(', ')
        setInterests(joined)
        setInterestsSaved(joined)
      })
      .catch(() => null)
  }, [])

  const saveInterests = async () => {
    setSavingInterests(true)
    try {
      const tags = interests.split(',').map((s) => s.trim()).filter(Boolean)
      const updated = await api.patch<Account>('/accounts/me', { interests: tags })
      const joined = (updated.interests ?? []).join(', ')
      setInterests(joined)
      setInterestsSaved(joined)
      toast.success(t('careerBase.background.interestsSaved'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setSavingInterests(false)
    }
  }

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
      else loadCredentials()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setPendingDelete(null)
    }
  }

  return (
    <div className="mt-10 space-y-10">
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
      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <GraduationCap className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.educationTitle')}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setEduModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addEducation')}
          </Button>
        </div>
        {education === null ? (
          <Skeleton className="h-16 w-full" />
        ) : education.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('careerBase.background.educationEmpty')}</p>
        ) : (
          <ul className="space-y-2">
            {education.map((e) => (
              <li
                key={e.id}
                className="flex items-start justify-between gap-3 rounded-md border border-hairline px-3 py-2.5"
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
                <div className="flex shrink-0 gap-1">
                  <Button variant="ghost" size="icon" className="h-7 w-7"
                    onClick={() => setEduModal(e)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive"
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
      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Award className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.credentialsTitle')}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setCredModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addCredential')}
          </Button>
        </div>
        {credentials === null ? (
          <Skeleton className="h-16 w-full" />
        ) : credentials.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {t('careerBase.background.credentialsEmpty')}
          </p>
        ) : (
          <ul className="space-y-2">
            {credentials.map((c) => (
              <li
                key={c.id}
                className="flex items-start justify-between gap-3 rounded-md border border-hairline px-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-foreground">
                    {c.name}
                    <span className="ml-2 text-[10px] uppercase tracking-wide text-muted-foreground">
                      {c.kind === 'course'
                        ? t('careerBase.background.course')
                        : t('careerBase.background.certification')}
                    </span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {[c.issuer, c.issue_date].filter(Boolean).join(' · ')}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1">
                  <Button variant="ghost" size="icon" className="h-7 w-7"
                    onClick={() => setCredModal(c)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive"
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
      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <HeartHandshake className="h-4 w-4 text-muted-foreground" />
            {t('careerBase.background.volunteeringTitle')}
          </h3>
          <Button variant="outline" size="sm" onClick={() => setVolModal('new')}>
            <Plus className="h-4 w-4" />
            {t('careerBase.background.addVolunteering')}
          </Button>
        </div>
        {volunteering === null ? (
          <Skeleton className="h-16 w-full" />
        ) : volunteering.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {t('careerBase.background.volunteeringEmpty')}
          </p>
        ) : (
          <ul className="space-y-2">
            {volunteering.map((v) => (
              <li
                key={v.id}
                className="flex items-start justify-between gap-3 rounded-md border border-hairline px-3 py-2.5"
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
                <div className="flex shrink-0 gap-1">
                  <Button variant="ghost" size="icon" className="h-7 w-7"
                    onClick={() => setVolModal(v)} aria-label={t('common.edit')}>
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive"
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

      {/* Interests & activities (stored on the account) */}
      <section>
        <h3 className="mb-2 text-sm font-medium text-foreground">
          {t('careerBase.background.interestsTitle')}
        </h3>
        <p className="mb-2 text-xs text-muted-foreground">
          {t('careerBase.background.interestsHint')}
        </p>
        <div className="flex items-center gap-2">
          <Input
            value={interests}
            maxLength={600}
            placeholder={t('careerBase.background.interestsPlaceholder')}
            onChange={(e) => setInterests(e.target.value)}
          />
          <Button size="sm" onClick={saveInterests}
            disabled={savingInterests || interests === interestsSaved}>
            {t('common.save')}
          </Button>
        </div>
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
      {credModal && (
        <CredentialModal
          initial={credModal === 'new' ? null : credModal}
          defaultKind="certification"
          onClose={() => setCredModal(null)}
          onSaved={loadCredentials}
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
