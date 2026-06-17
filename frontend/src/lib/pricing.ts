// Hide €/month figures until Stripe billing goes live. We're in invite-only
// private beta — nothing is charged yet, and showing concrete prices risks
// premature anchoring and "am I being charged?" confusion.
//
// Flip to `true` to reveal prices everywhere in one place: the homepage pricing
// cards, the billing page, and the hero/final-CTA microcopy. The real price
// strings stay in i18n (landing.pricing.tiers.*.price), so this is a pure
// show/hide toggle, not a copy change — turning it back on restores the exact
// numbers. See the 2026-06-17 ADR in docs/13-decisions.md.
export const SHOW_PRICES = false
