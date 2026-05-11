import { Link } from 'react-router-dom'
import { FEATURES, FAQ } from '../content/marketing'

export default function Landing() {
  return (
    <div className="min-h-screen bg-white font-sans">
      {/* Nav */}
      <header className="border-b border-neutral-100">
        <div className="max-w-5xl mx-auto px-6 h-14 flex items-center justify-between">
          <span className="text-base font-semibold text-brand-800">Clarumen</span>
          <div className="flex items-center gap-4">
            <Link to="/login" className="text-sm text-neutral-600 hover:text-neutral-900">
              Sign in
            </Link>
            <Link
              to="/signup"
              className="text-sm bg-brand-700 text-white rounded px-4 py-1.5 hover:bg-brand-800 transition-colors"
            >
              Start free
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="bg-gradient-to-b from-brand-50 to-white py-28 px-6">
        <div className="max-w-3xl mx-auto text-center">
          <h1 className="text-5xl font-semibold text-neutral-900 leading-tight mb-6">
            Your career, with memory.
          </h1>
          <p className="text-lg text-neutral-600 mb-10 max-w-xl mx-auto leading-relaxed">
            A career advisor that holds your full history, learns your direction, and helps you move with
            precision — not just speed.
          </p>
          <div className="flex items-center justify-center gap-4">
            <Link
              to="/signup"
              className="bg-brand-700 text-white rounded px-6 py-3 text-sm font-medium hover:bg-brand-800 transition-colors"
            >
              Start free
            </Link>
            <Link to="/login" className="text-sm text-neutral-500 hover:text-neutral-800">
              Already have an account
            </Link>
          </div>
        </div>
      </section>

      {/* Problem framing */}
      <section className="py-20 px-6 border-t border-neutral-100">
        <div className="max-w-4xl mx-auto">
          <p className="text-xs font-medium uppercase tracking-wider text-neutral-400 text-center mb-12">
            Who is Clarumen for?
          </p>
          <div className="grid md:grid-cols-2 gap-6">
            <article className="border border-neutral-200 rounded-lg p-8">
              <p className="text-xs font-medium uppercase tracking-wide text-brand-600 mb-3">The Optimizer</p>
              <h3 className="text-lg font-semibold text-neutral-900 mb-3 leading-snug">
                You know what you want — you need leverage.
              </h3>
              <p className="text-sm text-neutral-600 leading-relaxed">
                You have a target role or company in mind. The problem is each application starts from
                scratch — a CV that doesn't quite fit, a cover letter written at midnight. Clarumen gives
                you a career library you build once and draw from every time.
              </p>
            </article>
            <article className="border border-neutral-200 rounded-lg p-8">
              <p className="text-xs font-medium uppercase tracking-wide text-brand-600 mb-3">The Searcher</p>
              <h3 className="text-lg font-semibold text-neutral-900 mb-3 leading-snug">
                You're at a crossroads. Clarity comes before CVs.
              </h3>
              <p className="text-sm text-neutral-600 leading-relaxed">
                You've outgrown your current role but aren't sure where to go next. Before you apply
                anywhere, you need to think. Clarumen starts with a coaching session, not a template —
                because the right CV comes from knowing your direction.
              </p>
            </article>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="py-20 px-6 bg-neutral-50">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl font-semibold text-neutral-900 text-center mb-14">How it works</h2>
          <div className="grid md:grid-cols-3 gap-10">
            <div>
              <p className="text-brand-600 font-semibold text-sm mb-3">01</p>
              <h3 className="font-semibold text-neutral-900 mb-2">Build your Career Base</h3>
              <p className="text-sm text-neutral-600 leading-relaxed">
                Import your CV or describe your history. Clarumen structures it into a knowledge base it
                draws from in every session and every application.
              </p>
            </div>
            <div>
              <p className="text-brand-600 font-semibold text-sm mb-3">02</p>
              <h3 className="font-semibold text-neutral-900 mb-2">Think with your Coach</h3>
              <p className="text-sm text-neutral-600 leading-relaxed">
                Work through direction, positioning, and strategy with an advisor that remembers every
                previous session — not a blank slate every time.
              </p>
            </div>
            <div>
              <p className="text-brand-600 font-semibold text-sm mb-3">03</p>
              <h3 className="font-semibold text-neutral-900 mb-2">Apply with precision</h3>
              <p className="text-sm text-neutral-600 leading-relaxed">
                Generate a tailored CV for each role, assess fit, prepare for interviews. Every output is
                grounded in your actual history and strategy.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* What's included */}
      <section className="py-20 px-6 border-t border-neutral-100">
        <div className="max-w-3xl mx-auto">
          <h2 className="text-2xl font-semibold text-neutral-900 text-center mb-12">What's included</h2>
          <ul className="grid md:grid-cols-2 gap-3">
            {FEATURES.map((f) => (
              <li key={f} className="flex items-start gap-2 text-sm text-neutral-700">
                <span className="text-brand-600 mt-0.5 shrink-0">✓</span>
                {f}
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* Pricing */}
      <section className="py-20 px-6 bg-brand-50">
        <div className="max-w-sm mx-auto">
          <h2 className="text-2xl font-semibold text-neutral-900 text-center mb-8">Simple pricing</h2>
          <div className="bg-white border border-neutral-200 rounded-lg p-8">
            <p className="text-xs uppercase tracking-wide text-neutral-500 mb-1">Clarumen Pro</p>
            <div className="text-4xl font-semibold text-neutral-900 mb-6">
              €29
              <span className="text-base font-normal text-neutral-500"> / month</span>
            </div>
            <ul className="space-y-2 mb-8">
              {FEATURES.map((f) => (
                <li key={f} className="flex items-start gap-2 text-sm text-neutral-700">
                  <span className="text-brand-600 mt-0.5 shrink-0">✓</span>
                  {f}
                </li>
              ))}
            </ul>
            <Link
              to="/signup"
              className="block bg-brand-700 text-white text-center text-sm rounded px-5 py-3 hover:bg-brand-800 transition-colors"
            >
              Get started
            </Link>
            <p className="text-xs text-neutral-400 text-center mt-3">
              No credit card required. Payment handled via email for now.
            </p>
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section className="py-20 px-6 border-t border-neutral-100">
        <div className="max-w-2xl mx-auto">
          <h2 className="text-2xl font-semibold text-neutral-900 text-center mb-12">FAQ</h2>
          <div className="space-y-6">
            {FAQ.map(({ q, a }) => (
              <div key={q}>
                <p className="font-medium text-neutral-800 mb-1">{q}</p>
                <p className="text-sm text-neutral-500 leading-relaxed">{a}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-neutral-100 py-10 px-6">
        <div className="max-w-5xl mx-auto flex items-center justify-between">
          <span className="text-sm font-semibold text-brand-800">Clarumen</span>
          <div className="flex items-center gap-6 text-sm text-neutral-400">
            <a href="mailto:noreply@example.com" className="hover:text-neutral-600 transition-colors">
              noreply@example.com
            </a>
            <span>© 2026</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
