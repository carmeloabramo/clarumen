import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight, Check } from 'lucide-react'
import { ApiError, leadApi, type LeadSegment } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

/**
 * Shared "request access" form for the segment pages. The CTA is deliberately
 * a lead form, NOT self-serve signup — the product can't provision coaches /
 * companies yet, so this measures demand. Mirrors Login.tsx's submit/error
 * handling. `company_website` is a honeypot: hidden from real users, a filled
 * value is dropped server-side.
 */
export function RequestAccessForm({
  segment,
  sourcePage,
  submitLabel,
  sendingLabel,
  successTitle,
  successBody,
}: {
  segment: LeadSegment
  sourcePage: string
  // Already-resolved action/success copy — overridable so the same form serves
  // the segment "request access" pages and the general "/contact" form. Callers
  // pass literal-keyed strings (typed-i18n convention; see SegmentPage). Field
  // labels stay on requestAccess.* (name/email/message are identical for both).
  submitLabel?: string
  sendingLabel?: string
  successTitle?: string
  successBody?: string
}) {
  const { t, i18n } = useTranslation()
  const cta = submitLabel ?? t('requestAccess.submit')
  const sendingCopy = sendingLabel ?? t('requestAccess.sending')
  const successTitleCopy = successTitle ?? t('requestAccess.successTitle')
  const successBodyCopy = successBody ?? t('requestAccess.successBody')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const [website, setWebsite] = useState('') // honeypot
  const [submitting, setSubmitting] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return
    setSubmitting(true)
    setError('')
    try {
      await leadApi.requestAccess({
        name: name.trim(),
        email: email.trim(),
        segment,
        message: message.trim() || undefined,
        source_page: sourcePage,
        company_website: website,
        // Drives the acknowledgement email's language. That email is not a
        // courtesy: CRD Annex I(A) instruction 3 requires acknowledging receipt
        // of a withdrawal submitted through our own site, and this form is the
        // route the Terms name.
        language: i18n.language,
      })
      setDone(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('requestAccess.error'))
    } finally {
      setSubmitting(false)
    }
  }

  if (done) {
    return (
      <div className="rounded-2xl border border-hairline bg-card p-7 md:p-8 shadow-xs text-center">
        <span className="mx-auto inline-flex h-10 w-10 items-center justify-center rounded-full bg-primary/10 text-primary">
          <Check className="h-5 w-5" />
        </span>
        <p className="mt-4 text-[17px] font-medium tracking-tight text-foreground">
          {successTitleCopy}
        </p>
        <p className="mt-2 text-[14px] leading-relaxed text-foreground/80 max-w-[44ch] mx-auto">
          {successBodyCopy}
        </p>
      </div>
    )
  }

  return (
    <form
      onSubmit={submit}
      className="rounded-2xl border border-hairline bg-card p-7 md:p-8 shadow-xs space-y-4"
    >
      <div className="space-y-1.5">
        <Label htmlFor="ra-name">{t('requestAccess.nameLabel')}</Label>
        <Input
          id="ra-name"
          required
          maxLength={200}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={t('requestAccess.namePlaceholder')}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="ra-email">{t('requestAccess.emailLabel')}</Label>
        <Input
          id="ra-email"
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder={t('requestAccess.emailPlaceholder')}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="ra-message">
          {t('requestAccess.messageLabel')}
          <span className="ml-1 text-muted-foreground font-normal text-xs">
            {t('requestAccess.messageOptional')}
          </span>
        </Label>
        <Textarea
          id="ra-message"
          rows={4}
          maxLength={2000}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder={t('requestAccess.messagePlaceholder')}
        />
      </div>

      {/* Honeypot: off-screen, not tabbable, hidden from assistive tech. */}
      <div aria-hidden className="absolute left-[-9999px] top-[-9999px] h-0 w-0 overflow-hidden">
        <label htmlFor="ra-company-website">Company website</label>
        <input
          id="ra-company-website"
          type="text"
          tabIndex={-1}
          autoComplete="off"
          value={website}
          onChange={(e) => setWebsite(e.target.value)}
        />
      </div>

      {error && (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      )}

      <Button type="submit" className="w-full" disabled={submitting}>
        {submitting ? sendingCopy : cta}
        {!submitting && <ArrowRight className="ml-2 h-4 w-4" />}
      </Button>
    </form>
  )
}
