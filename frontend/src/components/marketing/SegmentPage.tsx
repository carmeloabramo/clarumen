import { ArrowRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { LeadSegment } from '@/api'
import { useDocumentMeta } from '@/hooks/useDocumentMeta'
import { MarketingHeader } from './MarketingHeader'
import { MarketingFooter } from './MarketingFooter'
import { RequestAccessForm } from './RequestAccessForm'
import { CONTAINER, DISPLAY, EYEBROW, PILL_CREAM, PILL_OUTLINE } from './bold'

type ValueItem = { title: string; body: string }
type HowStep = { num: string; title: string; body: string }

export type SegmentPageProps = {
  segment: LeadSegment
  sourcePage: string
  meta: { title: string; description: string }
  hero: { eyebrow: string; title: string; sub: string; cta: string; secondaryCta: string }
  value: { eyebrow: string; title: string; items: ValueItem[] }
  how: { eyebrow: string; title: string; steps: HowStep[] }
  form: { eyebrow: string; title: string; sub: string }
}

/**
 * Presentational layout shared by /for-coaches and /for-companies, "Bold
 * signature" (2026-09-06): dark hero, value cards on the canvas (two columns
 * when there are four), how-it-works on dark with large numerals, the
 * request form on the quiet surface. Takes already-resolved copy as props so
 * this stays a dumb renderer and the typed-i18n keys stay literal.
 */
export function SegmentPage({ segment, sourcePage, meta, hero, value, how, form }: SegmentPageProps) {
  useDocumentMeta({ title: meta.title, description: meta.description })
  const fourUp = value.items.length === 4

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      <MarketingHeader activeTeams />
      <main>
        {/* Hero (dark) */}
        <section className="bg-marketing-dark pt-[124px] pb-20 text-marketing-cream md:pt-44 md:pb-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-marketing-mint')}>{hero.eyebrow}</p>
            <h1 className="mt-4 max-w-[16ch] text-[44px] md:text-[72px] leading-[1.02] md:leading-none font-extrabold tracking-[-0.04em]">
              {hero.title}
            </h1>
            <p className="mt-6 max-w-[54ch] text-[18px] md:mt-7 md:text-[20px] leading-[1.5] text-marketing-cream/70">{hero.sub}</p>
            <div className="mt-8 flex flex-wrap gap-2.5">
              <Button asChild size="lg" className={PILL_CREAM}>
                <a href="#request">
                  {hero.cta}
                  <ArrowRight className="ml-2 h-4 w-4" />
                </a>
              </Button>
              <Button asChild size="lg" variant="outline" className={PILL_OUTLINE}>
                <a href="#how">{hero.secondaryCta}</a>
              </Button>
            </div>
          </div>
        </section>

        {/* Value props */}
        <section className="py-20 md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-primary')}>{value.eyebrow}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[22ch]')}>{value.title}</h2>
            <div className={cn('mt-10 grid gap-6', fourUp ? 'md:grid-cols-2' : 'md:grid-cols-3')}>
              {value.items.map((item, i) => (
                <article key={i} className="flex flex-col gap-2 rounded-2xl bg-card p-7 shadow-sm">
                  <h3 className="text-[20px] font-bold tracking-[-0.02em] text-foreground">{item.title}</h3>
                  <p className="text-sm leading-relaxed text-muted-foreground">{item.body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* How it works (dark) */}
        <section id="how" className="scroll-mt-20 bg-marketing-dark py-20 text-marketing-cream md:py-24">
          <div className={CONTAINER}>
            <p className={cn(EYEBROW, 'text-marketing-mint')}>{how.eyebrow}</p>
            <h2 className={cn(DISPLAY, 'mt-2.5 max-w-[20ch]')}>{how.title}</h2>
            <ol className="mt-12 grid gap-6 md:grid-cols-3">
              {how.steps.map((step, i) => (
                <li key={i} className="flex flex-col gap-2.5 rounded-2xl bg-marketing-dark-2 p-6">
                  <span className="text-[44px] leading-none font-extrabold tracking-[-0.04em] text-marketing-mint">{step.num}</span>
                  <h3 className="text-[20px] font-bold tracking-[-0.02em]">{step.title}</h3>
                  <p className="text-sm leading-relaxed text-marketing-cream/70">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Request access */}
        <section id="request" className="scroll-mt-20 bg-surface-1 py-20 md:py-24">
          <div className="mx-auto max-w-[640px] px-6 md:px-10">
            <header className="mx-auto max-w-[44ch] text-center">
              <p className={cn(EYEBROW, 'text-primary')}>{form.eyebrow}</p>
              <h2 className="mt-2.5 text-[32px] md:text-[40px] leading-[1.06] font-extrabold tracking-[-0.035em] text-foreground">{form.title}</h2>
              <p className="mt-4 text-[15px] leading-relaxed text-muted-foreground">{form.sub}</p>
            </header>
            <div className="mt-8">
              <RequestAccessForm segment={segment} sourcePage={sourcePage} />
            </div>
          </div>
        </section>
      </main>
      <MarketingFooter />
    </div>
  )
}
