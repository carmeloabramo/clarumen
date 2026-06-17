import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowRight,
  ChevronDown,
  Home as HomeIcon,
  LayoutDashboard,
  ListChecks,
  Layers,
  MessageCircle,
  Sun,
} from 'lucide-react'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import CrescentA from '@/components/CrescentA'
import { PlanCard } from '@/components/marketing/PlanCard'
import { SHOW_PRICES } from '@/lib/pricing'
import { cn } from '@/lib/utils'

type FlowStep = { label: string; sub: string }
type AntiPair = { not: string; is: string }
type FocusAlt = { title: string; sub: string }
type StateItem = { label: string; value: string; unit?: string; foot: string }
type PathListItem = string
type ProcessStep = { num: string; title: string; body: string }
type CompoundItem = { title: string; body: string }
type FaqItem = { q: string; a: string }
type FooterLink = { label: string; href: string }

function arr<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

export default function Landing() {
  const { t } = useTranslation()
  const [scrolled, setScrolled] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  const flowSteps = arr<FlowStep>(t('landing.flow.steps', { returnObjects: true }))
  const antiPairs = arr<AntiPair>(t('landing.antiPitch.items', { returnObjects: true }))
  const previewAlts = arr<FocusAlt>(t('landing.preview.alts', { returnObjects: true }))
  const previewState = arr<StateItem>(t('landing.preview.state', { returnObjects: true }))
  const searcherList = arr<PathListItem>(t('landing.paths.searcher.list', { returnObjects: true }))
  const optimizerList = arr<PathListItem>(t('landing.paths.optimizer.list', { returnObjects: true }))
  const processSteps = arr<ProcessStep>(t('landing.process.steps', { returnObjects: true }))
  const compoundItems = arr<CompoundItem>(t('landing.compounding.items', { returnObjects: true }))
  const faqItems = arr<FaqItem>(t('landing.faq.items', { returnObjects: true }))
  const footerProduct = arr<FooterLink>(t('landing.footer.productLinks', { returnObjects: true }))
  const footerCompany = arr<FooterLink>(t('landing.footer.companyLinks', { returnObjects: true }))
  const footerLegal = arr<FooterLink>(t('landing.footer.legalLinks', { returnObjects: true }))

  return (
    <div className="min-h-[100dvh] bg-background text-foreground antialiased">
      {/* ── Nav ────────────────────────────────────────────── */}
      <nav
        className={cn(
          'fixed top-0 inset-x-0 z-40 backdrop-blur-md transition-[background,border] duration-200',
          scrolled
            ? 'bg-background/82 border-b border-hairline'
            : 'bg-background/40 border-b border-transparent',
        )}
      >
        <div className="mx-auto max-w-[1200px] px-6 md:px-10 h-16 flex items-center justify-between gap-6">
          <Link to="/" className="inline-flex items-center gap-2 font-medium tracking-tight text-foreground">
            <CrescentA size={20} />
            <span className="text-[15px]">Clarumen</span>
          </Link>
          <div className="hidden md:flex items-center gap-7 text-[13.5px] text-muted-foreground">
            <a href="#how" className="hover:text-foreground transition-colors">{t('landing.nav.howItWorks')}</a>
            <a href="#paths" className="hover:text-foreground transition-colors">{t('landing.nav.whoFor')}</a>
            <a href="#pricing" className="hover:text-foreground transition-colors">{t('landing.nav.pricing')}</a>
            <a href="#faq" className="hover:text-foreground transition-colors">{t('landing.nav.faq')}</a>
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex items-center gap-1 hover:text-foreground transition-colors outline-none data-[state=open]:text-foreground">
                {t('landing.nav.forTeams')}
                <ChevronDown className="h-3.5 w-3.5" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="border-hairline shadow-md">
                <DropdownMenuItem asChild>
                  <Link to="/for-coaches">{t('landing.nav.forCoaches')}</Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/for-companies">{t('landing.nav.forCompanies')}</Link>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          <div className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm" className="h-9 text-[13.5px]">
              <Link to="/login">{t('landing.nav.signIn')}</Link>
            </Button>
            <Button asChild size="sm" className="h-9 text-[13.5px]">
              <Link to="/signup">
                {t('landing.nav.start')}
                <ArrowRight className="ml-1 h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        </div>
      </nav>

      {/* ── Hero ───────────────────────────────────────────── */}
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
            <span>
              {t('landing.hero.tagPre')}
              <strong className="font-medium text-foreground">{t('landing.hero.tagStrong')}</strong>
            </span>
          </span>

          <h1 className="mt-6 text-[44px] md:text-[64px] leading-[1.05] tracking-display font-medium text-foreground max-w-[18ch]">
            {t('landing.hero.titleLine1')}
            <br />
            <span className="text-primary">{t('landing.hero.titleLine2')}</span>
          </h1>

          <p className="mt-6 max-w-[58ch] text-[16px] md:text-[17px] leading-relaxed text-foreground/85">
            {t('landing.hero.sub')}
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button asChild size="lg" className="h-12 px-6 text-[15px]">
              <Link to="/signup">
                {t('landing.hero.primaryCta')}
                <ArrowRight className="ml-2 h-4 w-4" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="secondary" className="h-12 px-6 text-[15px]">
              <a href="#how">{t('landing.hero.secondaryCta')}</a>
            </Button>
          </div>

          {/* Price reassurance line — hidden during private beta (@/lib/pricing). */}
          {SHOW_PRICES && (
            <p className="mt-4 text-[13px] text-muted-foreground">
              <strong className="font-medium text-foreground">{t('landing.hero.microcopyStrong')}</strong>{' '}
              {t('landing.hero.microcopyRest')}
            </p>
          )}

          {/* Process flow infographic */}
          <div
            aria-label={t('landing.flow.aria')}
            className="mt-12 md:mt-16 grid grid-cols-1 md:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr] gap-3 md:gap-4 items-stretch rounded-2xl border border-hairline bg-card/60 backdrop-blur-sm p-4 md:p-6 shadow-xs"
          >
            {flowSteps.map((step, idx) => (
              <FlowStep key={idx} num={String(idx + 1).padStart(2, '0')} {...step} isLast={idx === flowSteps.length - 1} />
            ))}
          </div>

          {/* Anti-pitch row */}
          <div className="mt-12 md:mt-16 grid grid-cols-1 md:grid-cols-3 gap-6 md:gap-10">
            {antiPairs.map((pair, idx) => (
              <div key={idx} className="border-t border-hairline pt-4">
                <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
                  {t('landing.antiPitch.isnt')}
                </p>
                <p className="mt-2 text-[15px] text-muted-foreground line-through decoration-muted-foreground/40">
                  {pair.not}
                </p>
                <p className="mt-2 text-[15px] font-medium text-foreground">{pair.is}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Product preview ────────────────────────────────── */}
      <section className="py-20 md:py-28 bg-surface-1">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <div
            aria-label={t('landing.preview.aria')}
            className="rounded-2xl border border-hairline bg-card shadow-md overflow-hidden"
          >
            <div className="grid grid-cols-1 md:grid-cols-[240px_1fr]">
              {/* Sidebar */}
              <aside className="bg-accent/40 border-b md:border-b-0 md:border-r border-hairline p-5">
                <div className="flex items-center gap-2 font-medium text-[14.5px] text-foreground pb-5 border-b border-hairline">
                  <CrescentA size={18} />
                  <span>Clarumen</span>
                </div>
                <nav className="mt-4 flex flex-col gap-0.5 text-[13.5px]">
                  <NavLinkMock active label={t('landing.preview.navLabels.home')} icon={<HomeIcon className="h-3.5 w-3.5 opacity-70" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.board')} icon={<LayoutDashboard className="h-3.5 w-3.5 opacity-70" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.careerBase')} icon={<ListChecks className="h-3.5 w-3.5 opacity-70" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.strategy')} icon={<Layers className="h-3.5 w-3.5 opacity-70" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.coach')} icon={<MessageCircle className="h-3.5 w-3.5 opacity-70" />} />
                  <NavLinkMock label={t('landing.preview.navLabels.personality')} icon={<Sun className="h-3.5 w-3.5 opacity-70" />} />
                </nav>
              </aside>

              {/* Main pane */}
              <div className="p-6 md:p-8 space-y-7">
                <div>
                  <p className="flex items-center gap-2 text-[12px] text-muted-foreground">
                    <span>{t('landing.preview.metaDate')}</span>
                    <span className="h-[3px] w-[3px] rounded-full bg-muted-foreground/50" />
                    <span>{t('landing.preview.metaStatus')}</span>
                  </p>
                  <h3 className="mt-1 text-[22px] md:text-[24px] font-medium tracking-tight text-foreground">
                    {t('landing.preview.greetingTitle')}
                  </h3>
                  <p className="mt-2 text-[14px] text-foreground/80 max-w-[58ch]">
                    {t('landing.preview.greetingContext')}
                  </p>
                </div>

                <div>
                  <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-mono mb-2.5">
                    {t('landing.preview.sectionOneThing')}
                  </p>
                  <div className="grid grid-cols-1 md:grid-cols-[1.4fr_1fr] gap-3">
                    <div className="rounded-xl border border-hairline bg-surface-1 p-4">
                      <span className="inline-flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-primary font-mono">
                        <span className="h-[5px] w-[5px] rounded-full bg-primary" />
                        {t('landing.preview.focusTag')}
                      </span>
                      <p className="mt-2 text-[16px] font-medium tracking-tight text-foreground">
                        {t('landing.preview.focusLabel')}
                      </p>
                      <p className="mt-1.5 text-[13px] text-muted-foreground">
                        {t('landing.preview.focusSub')}
                      </p>
                    </div>
                    <div className="flex flex-col gap-1.5">
                      {previewAlts.map((alt, i) => (
                        <div
                          key={i}
                          className="rounded-lg border border-hairline bg-card px-3 py-2 flex items-center justify-between gap-2"
                        >
                          <div>
                            <p className="text-[13px] text-foreground">{alt.title}</p>
                            <p className="text-[11px] text-muted-foreground mt-px">{alt.sub}</p>
                          </div>
                          <ArrowRight className="h-3 w-3 text-muted-foreground/60 flex-shrink-0" />
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                <div>
                  <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-mono mb-2.5">
                    {t('landing.preview.sectionYourSearch')}
                  </p>
                  <div className="grid grid-cols-2 md:grid-cols-4 rounded-xl border border-hairline bg-surface-1 overflow-hidden">
                    {previewState.map((item, i) => (
                      <div
                        key={i}
                        className={cn(
                          'p-4 flex flex-col gap-1',
                          i < previewState.length - 1 && 'md:border-r border-hairline',
                          i < previewState.length - 2 && 'border-b md:border-b-0 border-hairline',
                        )}
                      >
                        <span className="text-[10.5px] uppercase tracking-wider text-muted-foreground font-mono">
                          {item.label}
                        </span>
                        <span className="text-[18px] font-medium tracking-tight text-foreground">
                          {item.value}
                          {item.unit && (
                            <span className="ml-1 text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
                              {item.unit}
                            </span>
                          )}
                        </span>
                        <span className="text-[11px] text-muted-foreground">{item.foot}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── Two paths ──────────────────────────────────────── */}
      <section id="paths" className="py-20 md:py-28">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <SectionHead
            eyebrow={t('landing.paths.eyebrow')}
            title={t('landing.paths.title')}
            sub={t('landing.paths.sub')}
          />
          <div className="mt-12 grid grid-cols-1 md:grid-cols-2 gap-6">
            <PathCard
              name={t('landing.paths.searcher.name')}
              mark={t('landing.paths.searcher.mark')}
              tagline={t('landing.paths.searcher.tagline')}
              body={t('landing.paths.searcher.body')}
              list={searcherList}
              cta={t('landing.paths.searcher.cta')}
            />
            <PathCard
              name={t('landing.paths.optimizer.name')}
              mark={t('landing.paths.optimizer.mark')}
              tagline={t('landing.paths.optimizer.tagline')}
              body={t('landing.paths.optimizer.body')}
              list={optimizerList}
              cta={t('landing.paths.optimizer.cta')}
            />
          </div>
        </div>
      </section>

      {/* ── Process / How it works ─────────────────────────── */}
      <section id="how" className="py-20 md:py-28 bg-surface-1">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <SectionHead
            eyebrow={t('landing.process.eyebrow')}
            title={t('landing.process.title')}
            sub={t('landing.process.sub')}
          />
          <div className="mt-12 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {processSteps.map((step, i) => (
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

      {/* ── Compounding ────────────────────────────────────── */}
      <section className="py-20 md:py-28">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <SectionHead
            eyebrow={t('landing.compounding.eyebrow')}
            title={t('landing.compounding.title')}
            sub={t('landing.compounding.sub')}
          />
          <div className="mt-12 grid grid-cols-1 md:grid-cols-3 gap-6">
            {compoundItems.map((item, i) => (
              <article key={i} className="border-t border-hairline pt-5">
                <h3 className="text-[17px] font-medium tracking-tight text-foreground">
                  {item.title}
                </h3>
                <p className="mt-3 text-[14.5px] leading-relaxed text-foreground/80">{item.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* ── Quote ──────────────────────────────────────────── */}
      <section className="py-20 md:py-28 bg-accent/30 border-y border-hairline">
        <div className="mx-auto max-w-[820px] px-6 md:px-10 text-center">
          <p aria-hidden className="text-[64px] leading-none text-primary/30">&ldquo;</p>
          <p className="mt-2 text-[20px] md:text-[24px] leading-relaxed font-medium tracking-tight text-foreground max-w-[44ch] mx-auto">
            {t('landing.quote.text')}
          </p>
          <p className="mt-6 text-[13px] text-muted-foreground">
            {t('landing.quote.attr')}
          </p>
        </div>
      </section>

      {/* ── Pricing ────────────────────────────────────────── */}
      <section id="pricing" className="py-20 md:py-28">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10">
          <SectionHead
            eyebrow={t('landing.pricing.eyebrow')}
            title={t('landing.pricing.title')}
            sub={t('landing.pricing.sub')}
          />
          <p className="mt-6 text-center text-[14.5px] leading-relaxed text-foreground/80 max-w-[64ch] mx-auto">
            {t('landing.pricing.subEyebrow')}
          </p>
          <div className="mt-12 grid gap-6 md:grid-cols-3">
            <PlanCard tier="free" />
            <PlanCard tier="proMonthly" />
            <PlanCard tier="proAnnual" featured />
          </div>
          <p className="mt-6 text-center text-[12px] text-muted-foreground">
            {t('landing.pricing.noCard')}
          </p>
        </div>
      </section>

      {/* ── Founder section (Bucket A A8 — restored from ADR 2026-05-17) ─── */}
      <section id="founder" className="py-20 md:py-28 border-t border-hairline">
        <div className="mx-auto max-w-[820px] px-6 md:px-10">
          <p className="text-[11px] uppercase tracking-[0.14em] text-muted-foreground font-medium">
            {t('landingFounder.eyebrow')}
          </p>
          <h2 className="mt-3 text-[28px] md:text-[36px] font-medium tracking-display leading-[1.15] text-foreground">
            {t('landingFounder.title')}
          </h2>
          <p className="mt-6 text-[15.5px] leading-relaxed text-foreground/85 max-w-[64ch]">
            {t('landingFounder.body')}
          </p>
          <p className="mt-6 text-[13.5px] text-muted-foreground italic">
            {t('landingFounder.signature')}
          </p>
        </div>
      </section>

      {/* ── Trust (Bucket B B16 — EU residency + data-policy stance) ─── */}
      <section id="trust" className="py-20 md:py-28 border-t border-hairline">
        <div className="mx-auto max-w-[820px] px-6 md:px-10">
          <p className="text-[11px] uppercase tracking-[0.14em] text-muted-foreground font-medium">
            {t('landingTrust.eyebrow')}
          </p>
          <h2 className="mt-3 text-[28px] md:text-[36px] font-medium tracking-display leading-[1.15] text-foreground">
            {t('landingTrust.title')}
          </h2>
          <p className="mt-6 text-[15.5px] leading-relaxed text-foreground/85 max-w-[64ch]">
            {t('landingTrust.body1')}
          </p>
          <p className="mt-4 text-[15.5px] leading-relaxed text-foreground/85 max-w-[64ch]">
            {t('landingTrust.body2')}
          </p>
          <p className="mt-4 text-[15.5px] leading-relaxed text-foreground/85 max-w-[64ch]">
            {t('landingTrust.body3')}
          </p>
          <p className="mt-6 text-[13.5px]">
            <a
              href="https://www.anthropic.com/legal/commercial-terms"
              target="_blank"
              rel="noopener noreferrer"
              className="text-muted-foreground hover:text-foreground transition-colors underline-offset-4 hover:underline"
            >
              {t('landingTrust.anthropicLink')}
            </a>
          </p>
        </div>
      </section>

      {/* ── FAQ ────────────────────────────────────────────── */}
      <section id="faq" className="py-20 md:py-28 bg-surface-1">
        <div className="mx-auto max-w-[820px] px-6 md:px-10">
          <SectionHead
            eyebrow={t('landing.faq.eyebrow')}
            title={t('landing.faq.title')}
          />
          <Accordion
            type="single"
            collapsible
            defaultValue="faq-0"
            className="mt-12 divide-y divide-hairline border-y border-hairline"
          >
            {faqItems.map((item, i) => (
              <AccordionItem key={i} value={`faq-${i}`} className="border-none py-1">
                <AccordionTrigger className="text-[15.5px] md:text-[16.5px] font-medium tracking-tight text-foreground hover:no-underline py-4">
                  {item.q}
                </AccordionTrigger>
                <AccordionContent className="text-[14.5px] leading-relaxed text-foreground/80 max-w-[64ch] pb-5">
                  {item.a}
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </div>
      </section>

      {/* ── Final CTA ──────────────────────────────────────── */}
      <section className="py-20 md:py-28">
        <div className="mx-auto max-w-[820px] px-6 md:px-10 text-center">
          <h2 className="text-[36px] md:text-[44px] font-medium tracking-display leading-[1.1] text-foreground max-w-[18ch] mx-auto">
            {t('landing.finalCta.title')}
          </h2>
          <p className="mt-4 text-[16px] text-foreground/80 max-w-[52ch] mx-auto">
            {t('landing.finalCta.sub')}
          </p>
          <Button asChild size="lg" className="mt-8 h-12 px-6 text-[15px]">
            <Link to="/signup">
              {t('landing.finalCta.cta')}
              <ArrowRight className="ml-2 h-4 w-4" />
            </Link>
          </Button>
          <p className="mt-4 text-[12.5px] text-muted-foreground">
            {t(SHOW_PRICES ? 'landing.finalCta.microcopy' : 'landing.finalCta.microcopyBeta')}
          </p>
        </div>
      </section>

      {/* ── Footer ─────────────────────────────────────────── */}
      <footer className="border-t border-hairline bg-surface-1">
        <div className="mx-auto max-w-[1200px] px-6 md:px-10 py-12 md:py-16">
          <div className="grid grid-cols-1 md:grid-cols-[2fr_1fr_1fr_1fr] gap-10">
            <div>
              <Link to="/" className="inline-flex items-center gap-2 font-medium text-foreground">
                <CrescentA size={20} />
                <span className="text-[15px]">Clarumen</span>
              </Link>
              <p className="mt-4 text-[13.5px] leading-relaxed text-foreground/75 max-w-[40ch]">
                {t('landing.footer.pitch')}
              </p>
            </div>
            <FooterCol heading={t('landing.footer.productH')} links={footerProduct} />
            <FooterCol heading={t('landing.footer.companyH')} links={footerCompany} />
            <FooterCol heading={t('landing.footer.legalH')} links={footerLegal} />
          </div>
          <div className="mt-10 pt-6 border-t border-hairline flex flex-col md:flex-row md:items-center md:justify-between gap-2 text-[12px] text-muted-foreground">
            <span>{t('landing.footer.copyright')}</span>
            <span>{t('landing.footer.tagline')}</span>
          </div>
        </div>
      </footer>
    </div>
  )
}

function FlowStep({
  num,
  label,
  sub,
  isLast,
}: {
  num: string
  label: string
  sub: string
  isLast: boolean
}) {
  return (
    <>
      <div className="flex flex-col gap-1.5">
        <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
          {num}
        </span>
        <span className="text-[14px] font-medium tracking-tight text-foreground">{label}</span>
        <span className="text-[12.5px] text-muted-foreground leading-snug">{sub}</span>
      </div>
      {!isLast && (
        <span aria-hidden className="hidden md:flex items-center justify-center text-muted-foreground/50">
          <ArrowRight className="h-3.5 w-3.5" />
        </span>
      )}
    </>
  )
}

function SectionHead({
  eyebrow,
  title,
  sub,
}: {
  eyebrow: string
  title: string
  sub?: string
}) {
  return (
    <header className="max-w-[680px]">
      <p className="text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
        {eyebrow}
      </p>
      <h2 className="mt-3 text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
        {title}
      </h2>
      {sub && (
        <p className="mt-4 text-[15.5px] leading-relaxed text-foreground/80 max-w-[58ch]">{sub}</p>
      )}
    </header>
  )
}

function PathCard({
  name,
  mark,
  tagline,
  body,
  list,
  cta,
}: {
  name: string
  mark: string
  tagline: string
  body: string
  list: string[]
  cta: string
}) {
  return (
    <article className="rounded-2xl border border-hairline bg-card p-7 md:p-8 shadow-xs flex flex-col">
      <header className="flex items-center justify-between gap-4 pb-5 border-b border-hairline">
        <h3 className="text-[20px] font-medium tracking-tight text-foreground">{name}</h3>
        <span
          aria-hidden
          className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-hairline text-[12px] font-mono text-muted-foreground"
        >
          {mark}
        </span>
      </header>
      <p className="mt-5 text-[15px] italic text-primary">{tagline}</p>
      <p className="mt-3 text-[14.5px] leading-relaxed text-foreground/80">{body}</p>
      <ul className="mt-5 space-y-2.5 text-[14px] text-foreground/85">
        {list.map((item, i) => (
          <li key={i} className="flex items-start gap-2">
            <span aria-hidden className="text-primary mt-1.5 h-1 w-1 rounded-full bg-primary flex-shrink-0" />
            <span>{item}</span>
          </li>
        ))}
      </ul>
      <Button asChild size="sm" variant="secondary" className="mt-7 h-10 self-start">
        <Link to="/signup">
          {cta}
          <ArrowRight className="ml-2 h-3.5 w-3.5" />
        </Link>
      </Button>
    </article>
  )
}

function NavLinkMock({
  label,
  icon,
  active,
}: {
  label: string
  icon: React.ReactNode
  active?: boolean
}) {
  return (
    <span
      className={cn(
        'flex items-center gap-2 px-2.5 py-1.5 rounded-md text-foreground/80',
        active && 'bg-accent/60 text-foreground font-medium',
      )}
    >
      {icon}
      <span>{label}</span>
    </span>
  )
}

function FooterCol({ heading, links }: { heading: string; links: FooterLink[] }) {
  return (
    <div>
      <h4 className="text-[12px] uppercase tracking-wider text-muted-foreground font-mono mb-3">
        {heading}
      </h4>
      <ul className="space-y-2">
        {links.map((link, i) => (
          <li key={i}>
            <a
              href={link.href}
              className="text-[13.5px] text-foreground/80 hover:text-foreground transition-colors"
            >
              {link.label}
            </a>
          </li>
        ))}
      </ul>
    </div>
  )
}
