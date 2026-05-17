import { Link } from 'react-router-dom'
import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export default function Landing() {
  const { t } = useTranslation()
  // returnObjects bypasses i18next.d.ts shape validation — a non-English locale
  // shipping the key as a string instead of an array would crash .map() at
  // render. Guard with Array.isArray so a malformed locale degrades gracefully.
  const rawFeatures = t('landing.features', { returnObjects: true })
  const features: string[] = Array.isArray(rawFeatures) ? rawFeatures : []
  const rawFaq = t('landing.faq.items', { returnObjects: true })
  const faqItems: Array<{ q: string; a: string }> = Array.isArray(rawFaq) ? rawFaq : []

  return (
    <div className="min-h-[100dvh] bg-background text-foreground font-sans">
      {/* Nav */}
      <header className="border-b border-border">
        <div className="max-w-5xl mx-auto px-6 h-14 flex items-center justify-between">
          <span className="text-base font-semibold text-primary">Clarumen</span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" asChild>
              <Link to="/login">{t('landing.nav.signIn')}</Link>
            </Button>
            <Button size="sm" asChild>
              <Link to="/signup">{t('landing.nav.startFree')}</Link>
            </Button>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="bg-gradient-to-b from-primary/5 to-background py-28 px-6">
        <div className="max-w-3xl mx-auto text-center">
          <h1 className="text-5xl font-semibold text-foreground leading-tight mb-6 tracking-tight">
            {t('landing.hero.title')}
          </h1>
          <p className="text-lg text-muted-foreground mb-10 max-w-xl mx-auto leading-relaxed">
            {t('landing.hero.subtitle')}
          </p>
          <div className="flex items-center justify-center gap-4">
            <Button size="lg" asChild>
              <Link to="/signup">{t('landing.hero.startFree')}</Link>
            </Button>
            <Button variant="ghost" asChild>
              <Link to="/login">{t('landing.hero.alreadyAccount')}</Link>
            </Button>
          </div>
        </div>
      </section>

      {/* Problem framing */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-4xl mx-auto">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground text-center mb-12">
            {t('landing.problem.eyebrow')}
          </p>
          <div className="grid md:grid-cols-2 gap-6">
            <Card>
              <CardContent className="p-8">
                <Badge variant="secondary" className="mb-3 uppercase tracking-wide">
                  {t('landing.problem.optimizer.badge')}
                </Badge>
                <h3 className="text-lg font-semibold text-foreground mb-3 leading-snug">
                  {t('landing.problem.optimizer.title')}
                </h3>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  {t('landing.problem.optimizer.body')}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-8">
                <Badge variant="secondary" className="mb-3 uppercase tracking-wide">
                  {t('landing.problem.searcher.badge')}
                </Badge>
                <h3 className="text-lg font-semibold text-foreground mb-3 leading-snug">
                  {t('landing.problem.searcher.title')}
                </h3>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  {t('landing.problem.searcher.body')}
                </p>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="py-20 px-6 bg-muted/30">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-14 tracking-tight">
            {t('landing.howItWorks.title')}
          </h2>
          <div className="grid md:grid-cols-3 gap-10">
            <div>
              <p className="text-primary font-semibold text-sm mb-3">01</p>
              <h3 className="font-semibold text-foreground mb-2">
                {t('landing.howItWorks.step1.title')}
              </h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {t('landing.howItWorks.step1.body')}
              </p>
            </div>
            <div>
              <p className="text-primary font-semibold text-sm mb-3">02</p>
              <h3 className="font-semibold text-foreground mb-2">
                {t('landing.howItWorks.step2.title')}
              </h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {t('landing.howItWorks.step2.body')}
              </p>
            </div>
            <div>
              <p className="text-primary font-semibold text-sm mb-3">03</p>
              <h3 className="font-semibold text-foreground mb-2">
                {t('landing.howItWorks.step3.title')}
              </h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {t('landing.howItWorks.step3.body')}
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* What's included */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-3xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-12 tracking-tight">
            {t('landing.whatsIncluded.title')}
          </h2>
          <ul className="grid md:grid-cols-2 gap-3">
            {features.map((f) => (
              <li key={f} className="flex items-start gap-2 text-sm text-foreground">
                <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                {f}
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* Pricing */}
      <section className="py-20 px-6 bg-primary/5">
        <div className="max-w-sm mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-8 tracking-tight">
            {t('landing.pricing.title')}
          </h2>
          <Card>
            <CardContent className="p-8">
              <p className="text-xs uppercase tracking-wide text-muted-foreground mb-1">
                {t('landing.pricing.planName')}
              </p>
              <div className="text-4xl font-semibold text-foreground mb-6">
                {t('landing.pricing.price')}
                <span className="text-base font-normal text-muted-foreground">
                  {t('landing.pricing.perMonth')}
                </span>
              </div>
              <ul className="space-y-2 mb-8">
                {features.map((f) => (
                  <li key={f} className="flex items-start gap-2 text-sm text-foreground">
                    <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                    {f}
                  </li>
                ))}
              </ul>
              <Button className="w-full" asChild>
                <Link to="/signup">{t('landing.pricing.cta')}</Link>
              </Button>
              <p className="text-xs text-muted-foreground text-center mt-3">
                {t('landing.pricing.disclaimer')}
              </p>
            </CardContent>
          </Card>
        </div>
      </section>

      {/* Founder note */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-3xl mx-auto">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground mb-4">
            {t('landing.founder.eyebrow')}
          </p>
          <h2 className="text-2xl font-semibold text-foreground mb-6 leading-tight">
            {t('landing.founder.title')}
          </h2>
          <p className="text-base text-muted-foreground leading-relaxed mb-4">
            {t('landing.founder.body')}
          </p>
          <p className="text-sm text-foreground font-medium">
            {t('landing.founder.signature')}
          </p>
        </div>
      </section>

      {/* FAQ */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-2xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-12 tracking-tight">
            {t('landing.faq.title')}
          </h2>
          <Accordion type="single" collapsible className="w-full">
            {faqItems.map(({ q, a }, i) => (
              <AccordionItem key={q} value={`item-${i}`}>
                <AccordionTrigger className="text-left text-foreground">{q}</AccordionTrigger>
                <AccordionContent className="text-muted-foreground leading-relaxed">{a}</AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border py-10 px-6">
        <div className="max-w-5xl mx-auto flex items-center justify-between">
          <span className="text-sm font-semibold text-primary">Clarumen</span>
          <div className="flex items-center gap-6 text-sm text-muted-foreground">
            <a href="mailto:hello@clarumen.com" className="hover:text-foreground transition-colors">
              hello@clarumen.com
            </a>
            <span>{t('landing.footer.copyright')}</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
