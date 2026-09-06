import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight, Check } from 'lucide-react'
import { ApiError, leadApi } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'

/**
 * Email-only waitlist capture for the homepage. Sibling of
 * `RequestAccessForm` (same honeypot + submitting/success/error shape) but
 * deliberately lighter — segment='waitlist' is the one segment the backend
 * accepts without a `name` (backend/app/api/leads.py's model validator),
 * matching the low-friction expectation for a hero/nav CTA.
 */
export function WaitlistForm({ sourcePage, tone = 'light' }: { sourcePage: string; tone?: 'light' | 'dark' }) {
  const dark = tone === 'dark'
  const { t } = useTranslation()
  const [email, setEmail] = useState('')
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
        email: email.trim(),
        segment: 'waitlist',
        source_page: sourcePage,
        company_website: website,
      })
      setDone(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('landing.waitlist.error'))
    } finally {
      setSubmitting(false)
    }
  }

  if (done) {
    return (
      <div
        className={cn(
          'rounded-2xl p-7 md:p-8 text-center',
          dark ? 'border border-marketing-cream/20 bg-marketing-cream/5' : 'border border-hairline bg-card shadow-xs',
        )}
      >
        <span className={cn('mx-auto inline-flex h-10 w-10 items-center justify-center rounded-full', dark ? 'bg-marketing-mint/20 text-marketing-mint' : 'bg-primary/10 text-primary')}>
          <Check className="h-5 w-5" />
        </span>
        <p className={cn('mt-4 text-[17px] font-medium tracking-tight', dark ? 'text-marketing-cream' : 'text-foreground')}>
          {t('landing.waitlist.successTitle')}
        </p>
        <p className={cn('mt-2 text-[14px] leading-relaxed max-w-[44ch] mx-auto', dark ? 'text-marketing-cream/70' : 'text-foreground/80')}>
          {t('landing.waitlist.successBody')}
        </p>
      </div>
    )
  }

  return (
    <form
      onSubmit={submit}
      className={cn(!dark && 'rounded-2xl border border-hairline bg-card p-7 md:p-8 shadow-xs')}
    >
      <div className="flex flex-col sm:flex-row gap-3 sm:items-start">
        <div className="flex-1 space-y-1.5">
          <Label htmlFor="waitlist-email" className="sr-only">
            {t('landing.waitlist.emailLabel')}
          </Label>
          <Input
            id="waitlist-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder={t('landing.waitlist.emailPlaceholder')}
            className={cn(
              'h-11',
              dark && 'h-12 rounded-full border-marketing-cream/25 bg-marketing-cream/10 px-5 text-marketing-cream placeholder:text-marketing-cream/50 focus-visible:ring-marketing-mint',
            )}
          />
        </div>
        <Button
          type="submit"
          disabled={submitting}
          className={cn(
            'h-11 px-6 sm:w-auto w-full',
            dark && 'h-12 rounded-full bg-marketing-cream text-marketing-dark font-bold hover:bg-marketing-cream/90',
          )}
        >
          {submitting ? t('landing.waitlist.sending') : t('landing.waitlist.submit')}
          {!submitting && <ArrowRight className="ml-2 h-4 w-4" />}
        </Button>
      </div>

      {/* Honeypot: off-screen, not tabbable, hidden from assistive tech. */}
      <div aria-hidden className="absolute left-[-9999px] top-[-9999px] h-0 w-0 overflow-hidden">
        <label htmlFor="waitlist-company-website">Company website</label>
        <input
          id="waitlist-company-website"
          type="text"
          tabIndex={-1}
          autoComplete="off"
          value={website}
          onChange={(e) => setWebsite(e.target.value)}
        />
      </div>

      {error && (
        <p className={cn('mt-3 text-sm', dark ? 'text-marketing-mint' : 'text-destructive')} role="alert">
          {error}
        </p>
      )}
    </form>
  )
}
