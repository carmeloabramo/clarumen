import { useEffect } from 'react'
import { ArrowRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { LeadSegment } from '@/api'
import { MarketingHeader } from './MarketingHeader'
import { MarketingFooter } from './MarketingFooter'
import { RequestAccessForm } from './RequestAccessForm'

type ValueItem = { title: string; body: string }
type HowStep = { num: string; title: string; body: string }

export type SegmentPageProps = {
  segment: LeadSegment
  sourcePage: string
  docTitle: string
  hero: { eyebrow: string; title: string; sub: string; cta: string }
  value: { eyebrow: string; title: string; items: ValueItem[] }
  how: { eyebrow: string; title: string; steps: HowStep[] }
  form: { eyebrow: string; title: string; sub: string }
}

const EYEBROW = 'text-[11px] uppercase tracking-wider text-muted-foreground font-mono'

/**
 * Presentational layout shared by /for-coaches and /for-companies. Takes
 * already-resolved copy as props (each page resolves its own literal i18n keys
 * — see ForCoaches.tsx) so this stays a dumb renderer and the typed-i18n keys
 * stay literal. Matches Landing's visual language (max-w-[1200px], hairline
 * borders, surface-1 alternating sections).
 */
export function SegmentPage({
  segment,
  sourcePage,
  docTitle,
  hero,
  value,
  how,
  form,
}: SegmentPageProps) {
  useEffect(() => {
    const prev = document.title
    document.title = `${docTitle} — Clarumen`
    return () => {
      document.title = prev
    }
  }, [docTitle])

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      <MarketingHeader />

      {/* Hero */}
      <section
        className="relative pt-32 md:pt-40 pb-16 md:pb-24 overflow-hidden"
        style={{
          background:
            'radial-gradient(ellipse 60% 50% at 80% 0%, hsl(var(--accent) / 0.55), transparent 60%), radial-gradient(ellipse 50% 40% at 15% 30%, hsl(var(--accent) / 0.35), transparent 55%)',
        }}
      >
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <span className="inline-flex items-center gap-2 rounded-full border border-hairline bg-card/60 backdrop-blur-sm px-3 py-1 text-[12px] text-muted-foreground">
            <span className="h-1.5 w-1.5 rounded-full bg-primary" />
            <span>{hero.eyebrow}</span>
          </span>

          <h1 className="mt-6 text-[40px] md:text-[58px] leading-[1.06] tracking-display font-medium text-foreground max-w-[20ch]">
            {hero.title}
          </h1>

          <p className="mt-6 max-w-[60ch] text-[16px] md:text-[17px] leading-relaxed text-foreground/85">
            {hero.sub}
          </p>

          <div className="mt-8">
            <Button asChild size="lg" className="h-12 px-6 text-[15px]">
              <a href="#request">
                {hero.cta}
                <ArrowRight className="ml-2 h-4 w-4" />
              </a>
            </Button>
          </div>
        </div>
      </section>

      {/* Value props */}
      <section className="py-20 md:py-28 bg-surface-1">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <header className="max-w-[680px]">
            <p className={EYEBROW}>{value.eyebrow}</p>
            <h2 className="mt-3 text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
              {value.title}
            </h2>
          </header>
          <div className="mt-12 grid grid-cols-1 md:grid-cols-3 gap-6">
            {value.items.map((item, i) => (
              <article
                key={i}
                className="rounded-xl border border-hairline bg-card p-6 md:p-7 shadow-xs"
              >
                <h3 className="text-[17px] font-medium tracking-tight text-foreground">
                  {item.title}
                </h3>
                <p className="mt-2.5 text-[14.5px] leading-relaxed text-foreground/80">
                  {item.body}
                </p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="py-20 md:py-28">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <header className="max-w-[680px]">
            <p className={EYEBROW}>{how.eyebrow}</p>
            <h2 className="mt-3 text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
              {how.title}
            </h2>
          </header>
          <div className="mt-12 grid grid-cols-1 sm:grid-cols-3 gap-4">
            {how.steps.map((step, i) => (
              <article
                key={i}
                className={cn(
                  'rounded-xl border border-hairline bg-card p-5 shadow-xs',
                  i === 0 && 'ring-1 ring-primary/30 border-primary/40',
                )}
              >
                <p className="text-[10.5px] uppercase tracking-wider text-muted-foreground font-mono">
                  {step.num}
                </p>
                <h3 className="mt-2 text-[17px] font-medium tracking-tight text-foreground">
                  {step.title}
                </h3>
                <p className="mt-2 text-[14px] leading-relaxed text-foreground/80">{step.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* Request access */}
      <section id="request" className="py-20 md:py-28 bg-surface-1 scroll-mt-16">
        <div className="mx-auto max-w-[640px] px-6 md:px-10">
          <header className="text-center max-w-[44ch] mx-auto">
            <p className={EYEBROW}>{form.eyebrow}</p>
            <h2 className="mt-3 text-[28px] md:text-[36px] font-medium tracking-display leading-[1.15] text-foreground">
              {form.title}
            </h2>
            <p className="mt-4 text-[15px] leading-relaxed text-foreground/80">{form.sub}</p>
          </header>
          <div className="mt-10">
            <RequestAccessForm segment={segment} sourcePage={sourcePage} />
          </div>
        </div>
      </section>

      <MarketingFooter />
    </div>
  )
}
