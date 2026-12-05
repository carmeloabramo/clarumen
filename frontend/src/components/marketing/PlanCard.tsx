import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { ArrowRight, Check } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { SHOW_PRICES } from '@/lib/pricing'

// pro_annual is retired (not sold) but stays in the union: anyone still
// holding it must render correctly. See docs/21-market-and-tiers.md.
export type PlanTier = 'free' | 'pro_monthly' | 'pro_quarterly' | 'pro_annual'
type TierKey = 'free' | 'proMonthly' | 'proQuarterly'

const TIER_TO_BACKEND: Record<TierKey, PlanTier> = {
  free: 'free',
  proMonthly: 'pro_monthly',
  proQuarterly: 'pro_quarterly',
}

type Props = {
  tier: TierKey
  featured?: boolean
  currentTier?: PlanTier | null
  ctaTarget?: string
  // Fires synchronously before the Link navigates. Billing.tsx uses this to
  // POST /funnel/upgrade-click for the B18 funnel; Landing's PlanCards leave
  // it undefined because the cold-traffic visitor has no account_id yet.
  onCtaClick?: (backendTier: PlanTier) => void
  // When supplied, the CTA becomes a button that runs this instead of
  // navigating. Billing.tsx passes it to start Stripe Checkout; Landing leaves
  // it undefined so cold traffic still gets a plain <Link> to /signup.
  onCheckout?: (backendTier: PlanTier) => void
  // Disables the checkout CTA until the buyer has made the Art. 8(8) express
  // request. Only meaningful alongside `onCheckout`.
  consentPending?: boolean
  pending?: boolean
  // Landing (Bold, waitlist mode): the featured card is a dark sheet and
  // every card's CTA reads the same and lands on the waitlist section.
  tone?: 'light' | 'dark'
  ctaLabel?: string
  // Billing during free beta: no "Most popular" ribbon on a free product.
  hideBadge?: boolean
}

function arr<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

export function PlanCard({
  tier,
  featured = false,
  currentTier = null,
  ctaTarget = '/signup',
  onCtaClick,
  onCheckout,
  consentPending = false,
  pending = false,
  tone = 'light',
  ctaLabel,
  hideBadge = false,
}: Props) {
  const { t } = useTranslation()
  const dark = tone === 'dark'

  // Tier-specific translation keys. Cast widens to the free-tier literal so
  // the type-checker stops on each lookup; runtime resolves via the actual
  // template-built path. Single-component scope, no backend-driven drift.
  const k = (suffix: string) =>
    `landing.pricing.tiers.${tier}.${suffix}` as 'landing.pricing.tiers.free.name'

  // The 2nd quarterly bullet is the "~21% off the monthly price" claim;
  // meaningless while prices are hidden.
  const includes = arr<string>(t(k('includes'), { returnObjects: true })).filter(
    (_, i) => SHOW_PRICES || tier !== 'proQuarterly' || i !== 1,
  )
  const isCurrent = currentTier === TIER_TO_BACKEND[tier]
  const showTermNote = tier === 'proQuarterly'

  // Checkout is BUILT but switched off, and `SHOW_PRICES` is the single flag
  // that says so. Before this existed the price was gated and the button was
  // not, so /billing offered a live Stripe Checkout while the card read "Free
  // in private beta" and the Terms said nothing was chargeable. Landing is
  // unaffected: it passes no `onCheckout`, so cold traffic still reaches
  // /signup normally.
  const checkoutBlocked = !!onCheckout && !SHOW_PRICES

  // Second, separate gate: the Art. 8(8) express request. Billing.tsx owns the
  // checkbox and this only reflects it. Deliberately NOT folded into
  // `checkoutBlocked` — that one hides an unlaunched product and relabels the
  // CTA "Free during beta", whereas this keeps the real CTA visible and simply
  // refuses to start until the request has been made. Collapsing them would
  // tell a paying customer the product is in beta.
  const consentBlocked = !!onCheckout && !checkoutBlocked && !!consentPending

  return (
    <div
      className={cn(
        'relative rounded-2xl border p-6 md:p-8 shadow-xs flex flex-col',
        dark
          ? 'border-marketing-dark bg-marketing-dark text-marketing-cream'
          : featured
            ? 'border-primary/40 ring-2 ring-primary/40 bg-card'
            : 'border-hairline bg-card',
      )}
    >
      {/* When the user is on the featured plan, the "Your plan" badge wins —
          ownership is the more useful signal than recommendation. */}
      {featured && !isCurrent && !hideBadge && (
        <span className={cn('absolute -top-3 left-6 inline-flex items-center rounded-full px-3 py-1 text-[11px] font-medium tracking-tight', dark ? 'bg-marketing-mint text-marketing-dark' : 'bg-primary text-primary-foreground')}>
          {t('landing.pricing.featuredBadge')}
        </span>
      )}
      {isCurrent && (
        <span className="absolute -top-3 right-6 inline-flex items-center rounded-full bg-accent px-3 py-1 text-[11px] font-medium text-accent-foreground tracking-tight">
          {t('landing.pricing.currentBadge')}
        </span>
      )}

      <p className={cn('text-[11px] uppercase tracking-wider font-mono', dark ? 'text-marketing-cream/70' : 'text-muted-foreground')}>
        {t(k('name'))}
      </p>

      {/* Prices are hidden during private beta — see @/lib/pricing. The tier
          structure + feature list stay so the value tiers remain legible. */}
      {SHOW_PRICES ? (
        <>
          <p className={cn('mt-3 flex items-baseline gap-1', dark ? 'text-marketing-cream' : 'text-foreground')}>
            <span className="text-[18px] font-medium">{t('landing.pricing.currencySymbol')}</span>
            <span className="text-[40px] md:text-[48px] font-medium tracking-tight leading-none">
              {t(k('price'))}
            </span>
            <span className="text-[13px] text-muted-foreground ml-1">{t(k('per'))}</span>
          </p>
          {showTermNote && (
            <p className="mt-1 text-[12px] text-muted-foreground">
              {t('landing.pricing.tiers.proQuarterly.quarterNote')}
            </p>
          )}
        </>
      ) : (
        <p className={cn('mt-3 text-[22px] md:text-[24px] font-medium tracking-tight leading-none', dark ? 'text-marketing-mint' : 'text-foreground')}>
          {t('landing.pricing.betaPriceLabel')}
        </p>
      )}

      <p className={cn('mt-4 text-[14px] leading-relaxed', dark ? 'text-marketing-cream/70' : 'text-foreground/80')}>{t(k('tagline'))}</p>

      {tier === 'free' && (
        /* The lifetime model is the substantive change and is easy to miss from
           a bullet list — a user who reads "3 job adds" will assume monthly,
           because every competitor's free tier renews. Say it explicitly. */
        <p className={cn('mt-2 text-[12px] leading-relaxed', dark ? 'text-marketing-cream/60' : 'text-muted-foreground')}>
          {t('landing.pricing.tiers.free.note')}
        </p>
      )}

      <ul className="mt-5 space-y-2 flex-1">
        {includes.map((line, i) => (
          <li key={i} className={cn('flex items-start gap-2 text-[14px]', dark ? 'text-marketing-cream/85' : 'text-foreground/85')}>
            <Check className={cn('h-4 w-4 flex-shrink-0 mt-0.5', dark ? 'text-marketing-mint' : 'text-primary')} />
            <span>{line}</span>
          </li>
        ))}
      </ul>

      <Button
        asChild={!isCurrent && !onCheckout}
        disabled={isCurrent || pending || checkoutBlocked || consentBlocked}
        title={
          checkoutBlocked
            ? t('billing.betaCtaTooltip')
            : consentBlocked
              ? t('billing.withdrawal.ctaBlocked')
              : undefined
        }
        size="lg"
        variant={featured ? 'default' : 'outline'}
        className={cn(
          'mt-6 h-12 w-full text-[15px]',
          ctaLabel && 'rounded-full font-bold',
          dark && 'bg-marketing-cream text-marketing-dark hover:bg-marketing-cream/90 border-0',
        )}
        onClick={
          onCheckout && !isCurrent && !checkoutBlocked && !consentBlocked
            ? () => {
                onCtaClick?.(TIER_TO_BACKEND[tier])
                onCheckout(TIER_TO_BACKEND[tier])
              }
            : undefined
        }
      >
        {isCurrent ? (
          <span>{t('landing.pricing.currentCta')}</span>
        ) : checkoutBlocked ? (
          <span>{t('billing.betaCta')}</span>
        ) : onCheckout ? (
          <>
            {t(k('cta'))}
            <ArrowRight className="ml-2 h-4 w-4" />
          </>
        ) : (
          ctaTarget.startsWith('#') ? (
            <a href={ctaTarget} onClick={() => onCtaClick?.(TIER_TO_BACKEND[tier])}>
              {ctaLabel ?? t(k('cta'))}
              <ArrowRight className="ml-2 h-4 w-4" />
            </a>
          ) : (
            <Link to={ctaTarget} onClick={() => onCtaClick?.(TIER_TO_BACKEND[tier])}>
              {ctaLabel ?? t(k('cta'))}
              <ArrowRight className="ml-2 h-4 w-4" />
            </Link>
          )
        )}
      </Button>
    </div>
  )
}
