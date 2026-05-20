import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { FadeIn, Reveal, motion, useScroll, useSpring } from '@/components/motion'
import { SquigglyUnderline } from '@/components/marketing/SquigglyUnderline'
import { DropCap } from '@/components/marketing/DropCap'
import { MarginalTimeline } from '@/components/marketing/MarginalTimeline'

const TIMELINE_MARKS = [
  { numeral: 'I', label: '', at: 0.04 },
  { numeral: 'II', label: '', at: 0.18 },
  { numeral: 'III', label: '', at: 0.36 },
  { numeral: 'IV', label: '', at: 0.52 },
  { numeral: 'V', label: '', at: 0.66 },
  { numeral: 'VI', label: '', at: 0.80 },
  { numeral: 'VII', label: '', at: 0.93 },
]

export default function Landing() {
  const { t } = useTranslation()
  const rawFeatures = t('landing.features', { returnObjects: true })
  const features: string[] = Array.isArray(rawFeatures) ? rawFeatures : []
  const rawFaq = t('landing.faq.items', { returnObjects: true })
  const faqItems: Array<{ q: string; a: string }> = Array.isArray(rawFaq) ? rawFaq : []

  const { scrollYProgress } = useScroll()
  const progress = useSpring(scrollYProgress, { stiffness: 100, damping: 30 })

  return (
    <div className="paper paper-grain min-h-[100dvh] text-foreground selection:bg-primary/15">
      <MarginalTimeline marks={TIMELINE_MARKS} />

      {/* Top scroll-progress hairline */}
      <motion.div
        aria-hidden
        className="fixed top-0 left-0 right-0 z-50 h-px origin-left bg-primary/70"
        style={{ scaleX: progress }}
      />

      {/* Quiet top bar */}
      <header className="relative z-30">
        <div className="mx-auto max-w-[860px] px-6 md:px-10 pt-6 md:pt-8 flex items-baseline justify-between">
          <Link
            to="/"
            className="font-editorial text-[15px] tracking-tight text-foreground"
            style={{ fontVariationSettings: "'opsz' 36, 'SOFT' 80, 'wght' 520" }}
          >
            Clarumen
          </Link>
          <nav className="flex items-baseline gap-5 text-[13px]">
            <Link
              to="/login"
              className="text-muted-foreground hover:text-foreground transition-colors"
            >
              {t('landing.nav.signIn')}
            </Link>
            <Link
              to="/signup"
              className="font-editorial italic text-primary hover:text-foreground transition-colors"
              style={{ fontVariationSettings: "'opsz' 14, 'SOFT' 100, 'wght' 460" }}
            >
              {t('landing.nav.startFree')} &nbsp;&rarr;
            </Link>
          </nav>
        </div>
      </header>

      {/* I. Hero */}
      <section
        id="sec-i"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 pt-20 md:pt-32 pb-20 md:pb-28"
      >
        <FadeIn delay={0.05}>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-10">I.</p>
        </FadeIn>
        <FadeIn delay={0.15}>
          <h1 className="editorial-headline text-[44px] md:text-[68px] lg:text-[78px] text-foreground max-w-[18ch]">
            {t('landing.hero.title')}
          </h1>
        </FadeIn>

        <FadeIn delay={0.35}>
          <div className="mt-10 md:mt-14 grid md:grid-cols-12 gap-8 items-start">
            <p className="md:col-span-7 editorial-body text-[17px] md:text-[19px] text-foreground/85 max-w-[42ch]">
              {t('landing.hero.subtitle')}
            </p>
            <div className="md:col-span-5 md:pt-2">
              <Link
                to="/signup"
                className="group inline-flex items-baseline gap-2 font-editorial italic text-[19px] text-primary"
                style={{ fontVariationSettings: "'opsz' 24, 'SOFT' 100, 'wght' 460" }}
              >
                <SquigglyUnderline delay={1.0}>{t('landing.hero.startFree')}</SquigglyUnderline>
                <span className="text-foreground/60 transition-transform group-hover:translate-x-1">
                  &rarr;
                </span>
              </Link>
              <p className="mt-3 text-[12px] text-muted-foreground">
                {t('landing.hero.alreadyAccount')}{' '}
                <Link
                  to="/login"
                  className="text-foreground underline underline-offset-4 decoration-muted-foreground/40 hover:decoration-foreground"
                >
                  {t('landing.nav.signIn')}
                </Link>
              </p>
            </div>
          </div>
        </FadeIn>

        <div className="mt-24 md:mt-32 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* II. Optimizer / Searcher */}
      <section
        id="sec-ii"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-28"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">
            II. &nbsp;&nbsp;{t('landing.problem.eyebrow')}
          </p>
        </Reveal>

        <div className="mt-10 md:mt-14 space-y-16 md:space-y-20">
          <Reveal delay={0.1}>
            <article className="grid md:grid-cols-12 gap-6 md:gap-10">
              <div className="md:col-span-3">
                <h3
                  className="font-editorial italic text-[18px] text-primary"
                  style={{ fontVariationSettings: "'opsz' 24, 'SOFT' 100, 'wght' 440" }}
                >
                  {t('landing.problem.optimizer.badge')}
                </h3>
              </div>
              <div className="md:col-span-9">
                <h4 className="editorial-display text-[26px] md:text-[32px] text-foreground max-w-[26ch]">
                  {t('landing.problem.optimizer.title')}
                </h4>
                <p className="mt-4 editorial-body text-[16px] md:text-[17px] text-foreground/80 max-w-[58ch]">
                  {t('landing.problem.optimizer.body')}
                </p>
              </div>
            </article>
          </Reveal>

          <Reveal delay={0.15}>
            <article className="grid md:grid-cols-12 gap-6 md:gap-10">
              <div className="md:col-span-3">
                <h3
                  className="font-editorial italic text-[18px] text-primary"
                  style={{ fontVariationSettings: "'opsz' 24, 'SOFT' 100, 'wght' 440" }}
                >
                  {t('landing.problem.searcher.badge')}
                </h3>
              </div>
              <div className="md:col-span-9">
                <h4 className="editorial-display text-[26px] md:text-[32px] text-foreground max-w-[26ch]">
                  {t('landing.problem.searcher.title')}
                </h4>
                <p className="mt-4 editorial-body text-[16px] md:text-[17px] text-foreground/80 max-w-[58ch]">
                  {t('landing.problem.searcher.body')}
                </p>
              </div>
            </article>
          </Reveal>
        </div>

        <div className="mt-24 md:mt-28 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* III. How it works */}
      <section
        id="sec-iii"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-28"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">III.</p>
          <h2 className="editorial-display text-[36px] md:text-[48px] text-foreground max-w-[18ch]">
            {t('landing.howItWorks.title')}
          </h2>
        </Reveal>

        <ol className="mt-14 md:mt-16 space-y-12">
          <Reveal delay={0.05}>
            <Step numeral="i" title={t('landing.howItWorks.step1.title')} body={t('landing.howItWorks.step1.body')} />
          </Reveal>
          <Reveal delay={0.10}>
            <Step numeral="ii" title={t('landing.howItWorks.step2.title')} body={t('landing.howItWorks.step2.body')} />
          </Reveal>
          <Reveal delay={0.15}>
            <Step numeral="iii" title={t('landing.howItWorks.step3.title')} body={t('landing.howItWorks.step3.body')} />
          </Reveal>
        </ol>

        <div className="mt-24 md:mt-28 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* IV. What's included */}
      <section
        id="sec-iv"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-28"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">IV.</p>
          <h2 className="editorial-display text-[36px] md:text-[48px] text-foreground max-w-[18ch]">
            {t('landing.whatsIncluded.title')}
          </h2>
        </Reveal>

        <Reveal delay={0.1}>
          <ul className="mt-12 md:mt-14 grid sm:grid-cols-2 gap-x-12 gap-y-5">
            {features.map((f, i) => {
              const parts = f.split(' — ')
              const head = parts[0]
              const tail = parts.slice(1).join(' — ')
              return (
                <li
                  key={f}
                  className="grid grid-cols-[1.5em_1fr] gap-3 border-b border-hairline pb-4"
                >
                  <span className="roman-numeral text-[10px] text-muted-foreground pt-1">
                    {String(i + 1).padStart(2, '0')}
                  </span>
                  <div>
                    <p
                      className="font-editorial text-[16px] md:text-[17px] text-foreground"
                      style={{
                        fontVariationSettings:
                          "'opsz' 24, 'SOFT' 80, 'wght' 520",
                      }}
                    >
                      {head}
                    </p>
                    {tail && (
                      <p className="mt-0.5 editorial-body text-[14px] md:text-[15px] text-foreground/70">
                        {tail}
                      </p>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </Reveal>

        <div className="mt-24 md:mt-28 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* V. Pricing as inline footnote */}
      <section
        id="sec-v"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-24"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">
            V. &nbsp;&nbsp;{t('landing.pricing.title')}
          </p>
          <div className="grid md:grid-cols-12 gap-8 items-baseline">
            <div className="md:col-span-7">
              <p className="editorial-body text-[18px] md:text-[20px] text-foreground/90 max-w-[44ch]">
                <strong
                  className="font-editorial"
                  style={{
                    fontVariationSettings:
                      "'opsz' 36, 'SOFT' 80, 'wght' 560",
                  }}
                >
                  {t('landing.pricing.planName')}
                </strong>
                {' — '}
                <span
                  className="font-editorial italic text-primary"
                  style={{
                    fontVariationSettings:
                      "'opsz' 36, 'SOFT' 100, 'wght' 440",
                  }}
                >
                  {t('landing.pricing.price')}
                  {t('landing.pricing.perMonth')}
                </span>
                . {t('landing.pricing.disclaimer')}
              </p>
            </div>
            <div className="md:col-span-5 md:pl-6 md:border-l md:border-hairline">
              <Link
                to="/signup"
                className="group inline-flex items-baseline gap-2 font-editorial italic text-[20px] text-primary"
                style={{
                  fontVariationSettings:
                    "'opsz' 36, 'SOFT' 100, 'wght' 460",
                }}
              >
                <SquigglyUnderline delay={0.2}>
                  {t('landing.pricing.cta')}
                </SquigglyUnderline>
                <span className="text-foreground/60 transition-transform group-hover:translate-x-1">
                  &rarr;
                </span>
              </Link>
            </div>
          </div>
        </Reveal>

        <div className="mt-24 md:mt-28 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* VI. From the founder — the spine */}
      <section
        id="sec-vi"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-24 md:py-32"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">
            VI. &nbsp;&nbsp;{t('landing.founder.eyebrow')}
          </p>
          <h2 className="editorial-display text-[36px] md:text-[52px] text-foreground max-w-[20ch]">
            {t('landing.founder.title')}
          </h2>
        </Reveal>

        <Reveal delay={0.1}>
          <div className="mt-10 md:mt-14 max-w-[58ch]">
            <DropCap letter={t('landing.founder.body').charAt(0)}>
              {t('landing.founder.body').slice(1)}
            </DropCap>
          </div>
        </Reveal>

        <Reveal delay={0.2}>
          <div className="mt-10 md:mt-12 flex items-baseline gap-4">
            <span className="h-px w-10 bg-foreground/30" />
            <p className="editorial-italic text-[15px] text-foreground/80">
              {t('landing.founder.signature').replace(/^—\s*/, '')}
            </p>
          </div>
        </Reveal>

        <div className="mt-24 md:mt-28 flex items-center justify-center gap-4">
          <div className="h-px w-12 bg-hairline" />
          <span className="ornament text-sm">&sect;</span>
          <div className="h-px w-12 bg-hairline" />
        </div>
      </section>

      {/* VII. FAQ */}
      <section
        id="sec-vii"
        className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-28"
      >
        <Reveal>
          <p className="roman-numeral text-[11px] text-muted-foreground mb-6">
            VII. &nbsp;&nbsp;{t('landing.faq.title')}
          </p>
        </Reveal>

        <div className="mt-12 md:mt-16 space-y-12">
          {faqItems.map(({ q, a }, i) => (
            <Reveal key={q} delay={0.05 + i * 0.04}>
              <div className="grid md:grid-cols-12 gap-4 md:gap-8 pb-10 border-b border-hairline last:border-b-0">
                <div className="md:col-span-3">
                  <span className="roman-numeral text-[10px] text-muted-foreground">
                    {String(i + 1).padStart(2, '0')}
                  </span>
                </div>
                <div className="md:col-span-9">
                  <h3
                    className="font-editorial text-[19px] md:text-[22px] text-foreground"
                    style={{
                      fontVariationSettings:
                        "'opsz' 36, 'SOFT' 80, 'wght' 520",
                    }}
                  >
                    {q}
                  </h3>
                  <p className="mt-3 editorial-body text-[16px] md:text-[17px] text-foreground/80 max-w-[58ch]">
                    {a}
                  </p>
                </div>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      {/* Closing ornament + CTA echo (reuses existing key) */}
      <section className="relative mx-auto max-w-[860px] px-6 md:px-10 py-20 md:py-28 text-center">
        <Reveal>
          <span className="ornament text-2xl block mb-8">&sect;</span>
          <Link
            to="/signup"
            className="group inline-flex items-baseline gap-2 font-editorial italic text-[22px] md:text-[26px] text-primary"
            style={{
              fontVariationSettings: "'opsz' 36, 'SOFT' 100, 'wght' 460",
            }}
          >
            <SquigglyUnderline delay={0.2}>
              {t('landing.hero.startFree')}
            </SquigglyUnderline>
            <span className="text-foreground/60 transition-transform group-hover:translate-x-1">
              &rarr;
            </span>
          </Link>
        </Reveal>
      </section>

      {/* Colophon footer */}
      <footer className="relative border-t border-hairline mt-12">
        <div className="mx-auto max-w-[860px] px-6 md:px-10 py-12 md:py-16">
          <div className="grid md:grid-cols-12 gap-6 items-baseline">
            <div className="md:col-span-6">
              <p
                className="font-editorial text-[18px] text-foreground"
                style={{
                  fontVariationSettings:
                    "'opsz' 36, 'SOFT' 80, 'wght' 520",
                }}
              >
                Clarumen
              </p>
              <p className="mt-1 roman-numeral text-[10px] text-muted-foreground">
                {t('landing.footer.copyright')}
              </p>
            </div>
            <div className="md:col-span-6 md:text-right">
              <a
                href="mailto:hello@clarumen.com"
                className="editorial-body text-[14px] text-foreground hover:text-primary transition-colors"
              >
                hello@clarumen.com
              </a>
            </div>
          </div>
        </div>
      </footer>
    </div>
  )
}

function Step({ numeral, title, body }: { numeral: string; title: string; body: string }) {
  return (
    <li className="grid md:grid-cols-12 gap-6">
      <div className="md:col-span-2 flex md:block items-baseline gap-3">
        <span
          className="font-editorial italic text-primary"
          style={{
            fontVariationSettings: "'opsz' 144, 'SOFT' 100, 'wght' 380",
            fontSize: '56px',
            lineHeight: '1',
          }}
        >
          {numeral}
        </span>
      </div>
      <div className="md:col-span-10">
        <h3 className="editorial-display text-[22px] md:text-[26px] text-foreground">{title}</h3>
        <p className="mt-2 editorial-body text-[16px] md:text-[17px] text-foreground/80 max-w-[58ch]">
          {body}
        </p>
      </div>
    </li>
  )
}
