import { Link } from 'react-router-dom'
import { Check } from 'lucide-react'
import { FEATURES, FAQ } from '../content/marketing'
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
  return (
    <div className="min-h-screen bg-background text-foreground font-sans">
      {/* Nav */}
      <header className="border-b border-border">
        <div className="max-w-5xl mx-auto px-6 h-14 flex items-center justify-between">
          <span className="text-base font-semibold text-primary">Clarumen</span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" asChild>
              <Link to="/login">Sign in</Link>
            </Button>
            <Button size="sm" asChild>
              <Link to="/signup">Start free</Link>
            </Button>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="bg-gradient-to-b from-primary/5 to-background py-28 px-6">
        <div className="max-w-3xl mx-auto text-center">
          <h1 className="text-5xl font-semibold text-foreground leading-tight mb-6 tracking-tight">
            Your career, with memory.
          </h1>
          <p className="text-lg text-muted-foreground mb-10 max-w-xl mx-auto leading-relaxed">
            A career advisor that holds your full history, learns your direction, and helps you move with
            precision — not just speed.
          </p>
          <div className="flex items-center justify-center gap-4">
            <Button size="lg" asChild>
              <Link to="/signup">Start free</Link>
            </Button>
            <Button variant="ghost" asChild>
              <Link to="/login">Already have an account</Link>
            </Button>
          </div>
        </div>
      </section>

      {/* Problem framing */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-4xl mx-auto">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground text-center mb-12">
            Who is Clarumen for?
          </p>
          <div className="grid md:grid-cols-2 gap-6">
            <Card>
              <CardContent className="p-8">
                <Badge variant="secondary" className="mb-3 uppercase tracking-wide">The Optimizer</Badge>
                <h3 className="text-lg font-semibold text-foreground mb-3 leading-snug">
                  You know what you want — you need leverage.
                </h3>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  You have a target role or company in mind. The problem is each application starts from
                  scratch — a CV that doesn't quite fit, a cover letter written at midnight. Clarumen gives
                  you a career library you build once and draw from every time.
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="p-8">
                <Badge variant="secondary" className="mb-3 uppercase tracking-wide">The Searcher</Badge>
                <h3 className="text-lg font-semibold text-foreground mb-3 leading-snug">
                  You're at a crossroads. Clarity comes before CVs.
                </h3>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  You've outgrown your current role but aren't sure where to go next. Before you apply
                  anywhere, you need to think. Clarumen starts with a coaching session, not a template —
                  because the right CV comes from knowing your direction.
                </p>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="py-20 px-6 bg-muted/30">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-14 tracking-tight">How it works</h2>
          <div className="grid md:grid-cols-3 gap-10">
            <div>
              <p className="text-primary font-semibold text-sm mb-3">01</p>
              <h3 className="font-semibold text-foreground mb-2">Build your Career Base</h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Import your CV or describe your history. Clarumen structures it into a knowledge base it
                draws from in every session and every application.
              </p>
            </div>
            <div>
              <p className="text-primary font-semibold text-sm mb-3">02</p>
              <h3 className="font-semibold text-foreground mb-2">Think with your Coach</h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Work through direction, positioning, and strategy with an advisor that remembers every
                previous session — not a blank slate every time.
              </p>
            </div>
            <div>
              <p className="text-primary font-semibold text-sm mb-3">03</p>
              <h3 className="font-semibold text-foreground mb-2">Apply with precision</h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Generate a tailored CV for each role, assess fit, prepare for interviews. Every output is
                grounded in your actual history and strategy.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* What's included */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-3xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-12 tracking-tight">What's included</h2>
          <ul className="grid md:grid-cols-2 gap-3">
            {FEATURES.map((f) => (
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
          <h2 className="text-2xl font-semibold text-foreground text-center mb-8 tracking-tight">Simple pricing</h2>
          <Card>
            <CardContent className="p-8">
              <p className="text-xs uppercase tracking-wide text-muted-foreground mb-1">Clarumen Pro</p>
              <div className="text-4xl font-semibold text-foreground mb-6">
                €29
                <span className="text-base font-normal text-muted-foreground"> / month</span>
              </div>
              <ul className="space-y-2 mb-8">
                {FEATURES.map((f) => (
                  <li key={f} className="flex items-start gap-2 text-sm text-foreground">
                    <Check className="h-4 w-4 text-primary mt-0.5 shrink-0" />
                    {f}
                  </li>
                ))}
              </ul>
              <Button className="w-full" asChild>
                <Link to="/signup">Get started</Link>
              </Button>
              <p className="text-xs text-muted-foreground text-center mt-3">
                No credit card required. Payment handled via email for now.
              </p>
            </CardContent>
          </Card>
        </div>
      </section>

      {/* FAQ */}
      <section className="py-20 px-6 border-t border-border">
        <div className="max-w-2xl mx-auto">
          <h2 className="text-2xl font-semibold text-foreground text-center mb-12 tracking-tight">FAQ</h2>
          <Accordion type="single" collapsible className="w-full">
            {FAQ.map(({ q, a }, i) => (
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
            <a href="mailto:noreply@example.com" className="hover:text-foreground transition-colors">
              noreply@example.com
            </a>
            <span>© 2026</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
