# Business model: how pricing and unit economics were worked out

Clarumen was designed as a paid product with a free tier. The detailed
analysis, with costs, prices, margins and measured spend, stays private.
This page describes the approach instead: the questions asked, how the answers
were modelled, and what was decided. The billing code is still in the repo,
switched off, so you can see how the decisions were implemented.

## The questions

1. Who would pay, for which job, and what do they pay for it today?
2. What does one user cost to serve, per action and over the life of an
   account?
3. How generous can a free tier be before it stops paying for itself?
4. What should a paid plan include, and how should it be shaped?
5. How do you stop one account, or one bug, from running up an unbounded LLM
   bill?

## 1. Segments and price anchors

I split the market by the job to be done, not by demographics. Seven segments
came out of it, from people with no clear direction, through CV customisers,
career changers and people growing in their current role, to career coaches
and companies.

For each segment I mapped the competitors and what people already pay them.
That price is the anchor a new product gets compared against. Two findings
shaped the product:

- **CV tailoring is a commodity.** Many tools do it cheaply, so it can't
  carry the price on its own.
- **One segment had lost its anchor.** People growing in their current role
  were poorly served, and that is where the coach and the shared profile
  stand out.

## 2. Cost per user

The model is bottom-up: tokens per action × model price × how often each
action happens.

- **Per action.** Each of the 31 prompts has a known model pin and typical
  input and output sizes, so each user-facing action (a job assessment, a
  tailored CV, a coach message, a mock interview) has an estimated cost.
- **Per account.** Combine actions into usage profiles (a light, a typical
  and a heavy user) for a monthly cost, and into a worst case for a free
  account that uses every allowance.
- **Reconciled against reality.** Every model call is logged with its real
  token counts and cost. Comparing the estimates with measured spend showed
  the first model was a floor, not an average: retries, longer contexts and
  background passes added a steady multiplier. The estimates were corrected,
  and every pricing decision since uses measured numbers.
- **Re-run when models change.** Moving providers and model versions changes
  every figure, so the model was rebuilt from the usage log after each
  switch, not patched by hand.

Prompt caching of the shared profile context and the pin-the-smallest-model
rule (see the [decision log](13-decisions.md)) were the two biggest cost
levers.

## 3. The free tier

- **Lifetime allowances, not monthly.** A free account gets a fixed number of
  each costly action over its life. That gives an exact cost ceiling per free
  user, and it's easier to understand than a credit meter.
- **What costs nothing stays free.** Features with no LLM call, such as
  editing your career record, the applications board for jobs already added,
  all four personality tests and the read-only library views, are never
  gated. Neither is the safety check on the coach.
- **The coach stays in the free tier.** It's the biggest cost item, but it's
  the product's difference, so the allowance is sized to reach the session
  summary, the natural moment to upgrade.
- **Cost per paying customer.** Free cost divided by the conversion rate gives
  what each paying customer costs to acquire through the free tier. That
  number sets how generous the free tier can be.

## 4. The paid plan

- **One paid plan, two ways in:** a rolling monthly plan, and a shorter
  introductory pass that rolls into it. An annual plan was sold at first,
  then retired: a job search rarely lasts a year.
- **A monthly allowance, not "unlimited".** Paid usage has a generous ceiling
  sized from the heavy-user profile, with one-off top-ups planned for people
  who hit it in a busy month.
- **Compliance shaped the checkout.** Selling a subscription to EU consumers
  brings pre-contract information, withdrawal rights and the express request
  to start the service at once. Those were built before the first payment.
- **Willingness to pay was asked, not assumed.** A short "would you pay?"
  survey appears when a free user hits a limit, to test the price before
  turning payments on.

## 5. Cost controls

- **Per-account daily caps**, separate for free and paid accounts. A free
  account can't reach its cap with real use, so hitting it points to a
  script.
- **A global daily cap** as a circuit breaker, plus a monthly spend line with
  a month-end projection in the admin pages.
- **A spend limit on the provider key**, as a backstop outside the app.
- **Alerts were removed, not redesigned.** Once every account is bounded by
  a cap, a ratio-based alert can't save money the caps haven't already saved,
  and in practice it mostly flagged normal job-search bursts.

## What I'd keep

- Model costs from the usage log, not from list prices.
- Size the free tier from cost per paying customer, not from what feels
  generous.
- Put a hard ceiling on every account before opening sign-ups.
