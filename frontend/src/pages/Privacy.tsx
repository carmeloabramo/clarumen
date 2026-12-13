import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'

// Working draft (not legally-reviewed). Describes the product's CURRENT
// private-beta data practices for GDPR Art. 13/14: controller, data categories,
// legal basis (Art. 6), sub-processors, transfers, retention, rights, cookies.
// The amber banner + footer flag that a qualified legal review is still required
// before public launch. Tables are intentionally avoided — MarkdownView renders
// plain react-markdown (no remark-gfm), so GFM pipe tables would not render.
const DRAFT_PRIVACY_BODY = `
## Who we are

Clarumen is operated by **Carmelo Abramo** ("we", "us"), based in Amsterdam, the Netherlands — an individual, not a company — who is the **data controller** for the personal data you provide while using Clarumen. For any privacy question, or to exercise your rights, reach us through [our contact form](/contact).

Clarumen is in invite-only **private beta**. This policy describes our current practices and will be reviewed by a lawyer before public launch.

## What data we hold

- **Account data** — your email address, account name, language preferences, signup date, last sign-in time, and session metadata (session id, timestamps, plus the IP address and browser user-agent recorded for each sign-in).
- **Career data** — everything you write into the product: Career Base (roles, achievements, positioning), Strategy Library (master CVs, LinkedIn variants), coach conversations and syntheses, the job tracker (job ads you paste, your notes, applications), personality-test answers, mood check-ins, and weekly reflections.
- **Usage data** — pseudonymous product-analytics events (for example signup, login, job-added, and which screens or tabs you view), per-LLM-call cost and token counts, and error logs.

Some of what you choose to enter — for example mood check-ins, weekly reflections, or details in your career history — may reveal sensitive information such as health or wellbeing. You decide what to share; we process it only to provide the features you use, and you can delete it at any time.

**Mood check-ins are treated as special-category data** (GDPR Art. 9). They are switched off unless you give explicit consent, which we record with a timestamp, and you can withdraw that consent in Settings at any time — withdrawing is as easy as giving it, and both are logged so the history survives. No mood entry is recorded before you consent.

**The coach also runs an automated safety check** on messages you send it, to spot signs of distress and respond with crisis resources rather than ordinary coaching. It looks at your most recent messages only, it decides one thing — whether to answer with crisis resources instead of coaching — and **its result is never stored**. This runs on every coach message and cannot be switched off separately today, because a coach that cannot recognise a crisis is not safe to operate. **We treat what that check infers as special-category data** (GDPR Art. 9), on the same footing as mood check-ins. We rely on performance of our contract with you (Art. 6(1)(b)) to run the coach at all, and we are taking legal advice on the Art. 9 condition specifically; we will state the answer here rather than leave it unstated.

**The coach conversation itself is stored**, so anything you write to the coach is kept until you delete it or your account, or until the retention limit below removes it. The coach also keeps short notes of what it has learned about you (its memory), so later conversations can build on earlier ones. You can see, edit, pin or forget each note in the app. Some of this happens overnight: the coach turns conversations you have left open into notes, and once a week it reviews its notes and removes or corrects ones that have gone out of date or contradict each other. It never adds notes this way and never changes notes you have pinned.

**Learning across the app.** So the coach gets better the more you use Clarumen, other parts of the app keep short records for it: how a job you tracked ended and why, the main gaps a job-fit assessment found, how a mock interview went, the changes you make to a tailored CV or cover letter, and coach suggestions you dismissed. Mood check-ins and weekly reflections are never used this way. Nothing reaches your profile unless you confirm it. Preferences you confirm, such as not wanting to relocate or wanting British spelling, are then used everywhere in Clarumen: tailored CVs, cover letters, job-fit assessments, interview preparation, LinkedIn suggestions and the coach. This learning is on by default while coaching is on, and you can turn it off in Settings → Privacy, which also deletes any records not yet learned from.

We do not use device fingerprinting, cross-site tracking, or third-party advertising cookies.

## Why we process it, and our legal basis

- **To provide the service** — your career data is sent to our LLM provider to generate coaching, tailored CVs, assessments, and similar; account data signs you in. Legal basis: performance of a contract (Art. 6(1)(b)).
- **To keep the service secure** — authentication audit logs, rate-limiting, and abuse / prompt-injection detection. Legal basis: our legitimate interests (Art. 6(1)(f)).
- **To understand and improve the service** — aggregated, pseudonymous usage analytics. Legal basis: our legitimate interests (Art. 6(1)(f)).
- **To send service email** — magic-link sign-in and account notices. Legal basis: performance of a contract (Art. 6(1)(b)).

We do **not** sell your data. We do **not** use your career content to train our own models. It is sent to our LLM provider, OpenRouter, only to generate your results. OpenRouter does not use your inputs or outputs to train models, and we have set our account to route requests **only to model endpoints with a zero-data-retention policy**: endpoints that do not store your prompts or the responses after processing, and that do not train on them.

## Sub-processors

To run the service we share data with:

- **OpenRouter** (OpenRouter, Inc., United States) — LLM inference, running Anthropic's Claude models. This is what generates coaching, CVs, and assessments. We use only OpenRouter's **EU service**: your prompts and the responses are processed in **Europe** (the EU/EEA, the UK or Switzerland), and a request that cannot be served there fails instead of leaving the region. OpenRouter passes each request to a model provider's European endpoint — currently **Amazon Web Services (Amazon Bedrock)** and **Google Cloud (Vertex AI)** — which act as its sub-processors. We allow only endpoints with a zero-data-retention policy. OpenRouter does not store text prompts or responses (its optional prompt logging is off for our account), and we use the models for text only, so its temporary storage of generated images, audio and video does not apply; we have also asked OpenRouter to disable that storage for our account. OpenRouter keeps request metadata (time, model, token counts, cost) and its account, billing and security records, which may be stored in the **United States**; the metadata we send identifies our service, not you. Like other providers, OpenRouter may keep content its systems flag as potential child sexual abuse material for human review.
- **Amazon Web Services** — Amazon SES sends your sign-in links and account notices, from the **Frankfurt (EU)** region. We do not enable message archiving or click tracking, so the body of a sign-in email — which contains a working link to your account — is not stored after it is sent, and the link in it is never rewritten to pass through a tracking service.
- **Render** — hosting for the application and the primary database. **Frankfurt (EU)** region.
- **Cloudflare** — DNS, TLS, and edge protection; hosting for the web app; and storage for the documents we generate for you (**EU** jurisdiction).
- **Stripe** — payment processing and subscription management. When billing is active, Stripe receives your email address, an internal account identifier, and any billing address you enter at checkout; card details are entered on Stripe's own payment page and never reach our systems. Billing is currently switched off and no account has been charged.
- **Sentry** — error diagnostics, hosted in the **European Union**. Sensitive query parameters (including magic-link tokens) are redacted before an event is sent, and personally identifying request data is not attached.

We aim to have a data-processing agreement (GDPR Art. 28) in place with each sub-processor; DPA status for our current beta sub-processors is being confirmed before public launch.

## Sharing with a career coach

If you work with a human career coach who uses Clarumen, they can invite you to share parts of your workspace with them. **Nothing is shared unless you accept, and you choose what.** There are three things you can switch on or off, separately and at any time, in Settings:

- **Career profile** — your Career Base, roles and achievements.
- **Strategy** — your Career Brief, positioning and master CVs.
- **Job search** — your list of applications with their status and outcome, and the tailored CVs and cover letters you prepared. Not the fit assessment or its score, your interview preparation, or your private notes.

**Never shared with a coach, whatever you switch on:** your conversations with the AI coach and what it remembers, mood check-ins, weekly reflections, and your personality test answers.

Your coach can only read what you share; they cannot change anything in your workspace. They can set next steps for you, which appear on your Home page; your AI coach is told about the open ones so it can help you with them. If you answer a next step with a note, your coach sees that note.

You can stop sharing at any time — your coach loses access immediately. We record when you grant, change or stop sharing, so there is a history of your choices. Legal basis: your consent (Art. 6(1)(a)), which you can withdraw in Settings. Your coach is not our sub-processor: they are someone you chose to share with, and what they do with what they read is between you and them.

## Apps you connect (Claude, ChatGPT and others)

If connected apps are switched on for your account, you can connect an AI assistant you already use, such as Claude or ChatGPT, or your own agents. **Nothing is connected unless you allow it** on our connect screen or create a token yourself, and you see what each app may do before you allow it.

Depending on what you allow, an app can read your profile, career history, achievements, CVs, career brief, notes, outside test results and coach next steps, and your jobs with their assessments and the documents written for them. It can also save notes, achievements, roles, certifications and outside test results to your profile, suggest preferences that take effect only once you confirm them, add jobs for assessment (a daily limit applies, and they count towards your job allowance), and move your jobs between stages and record how they ended. **It can never read** your conversations with the AI coach or what it remembers, your mood check-ins or reflections, or your personality test answers, and it cannot change your settings, email or consents or delete anything.

**What an app reads leaves Clarumen.** The company behind the app (for example Anthropic for Claude, or OpenAI for ChatGPT) is not our sub-processor: you choose to send your data to it, and it handles it under its own terms and privacy policy. It may process your data outside the EU, and our EU-only, zero-data-retention setup does not cover it.

What you save from an app is stored in Clarumen like anything you add yourself, and if "Learn from everything you do" is on, our nightly profile pass learns from it. For each connection we keep only a fingerprint of its key, never the key itself, and a log of which tool it used and when (not what it read or wrote), deleted after 90 days. You can disconnect any app at any time in Settings, Connected apps. Legal basis: performance of our contract with you (Art. 6(1)(b)), because you ask for it.

## International transfers

Your career data is processed in the **European Union / EEA**. LLM inference runs through OpenRouter's EU service, on model endpoints in Europe (the EU/EEA, the UK or Switzerland); OpenRouter's request metadata and account records may be stored in the United States. The application and database run in Render's Frankfurt region, and the documents we generate are stored in Cloudflare's EU jurisdiction. Earlier in the private beta, inference ran against a US endpoint, and from August to 7 December 2026 on Amazon Bedrock in the EU; both have been replaced. Apps you connect yourself are covered under "Apps you connect" above.

Several of these providers are US-incorporated companies operating European regions. Where a transfer outside the EU nonetheless occurs — provider support access, for example — it relies on the European Commission's Standard Contractual Clauses (for OpenRouter, those in its data-processing agreement) and, where applicable, the EU–US Data Privacy Framework.

## How long we keep it

- **Account and career data** — until you delete it, except where a limit below applies. You can delete individual items in the app, or your whole account (Settings → Delete account).
- **Coach conversations** — a closed conversation is deleted about 12 months after its last message.
- **Coach memory** — a note the coach keeps is deleted about 12 months after the conversations it came from have been deleted, so roughly two years after it was learned. Notes you pin are kept until you unpin or delete them, or delete your account.
- **Preferences** — the ones you confirm stay until you remove them. Suggestions you don't answer, and ones you dismiss, are deleted after about 90 days.
- **Learning records from other tabs** — about 90 days, then deleted whether or not they have been learned from.
- **Magic-link sign-in tokens** — 15 minutes, then they expire whether used or not.
- **Authentication audit log** — the link to your account is removed about 90 days after each event. The row that remains still contains the IP address and browser user-agent, so we describe it as **pseudonymised, not anonymous**, and we keep it for security analysis.
- **Pseudonymous usage analytics** — both the link to your account and the device identifier are removed about 90 days after each event, and immediately when you delete your account. The rows that remain carry no direct identifier and are used for aggregate product-usage counts.

## Your rights

Under the GDPR you can:

- **Access** (Art. 15) — download a full copy of your data as JSON at any time (Settings → Data export).
- **Rectify** (Art. 16) — edit any field directly in the app.
- **Erase** (Art. 17) — delete your account (Settings → Delete account). This removes your personal data; we keep only the security and usage records described above, unlinked from your account in the way that section sets out.
- **Restrict or object** (Art. 18 and 21) — ask us to pause or stop a particular processing.
- **Portability** (Art. 20) — your JSON export is machine-readable and portable.
- **Complain** — you can lodge a complaint with your national data-protection supervisory authority (in the Netherlands, the Autoriteit Persoonsgegevens).

To exercise any right that is not self-served in the app, contact us through [our contact form](/contact). We aim to respond within one month (GDPR Art. 12).

## Automated processing

Clarumen uses automated processing to generate your results — for example job-fit assessments and match scores, CV and cover-letter tailoring, and personality and coaching insights drawn from your inputs. These outputs are **advisory only**: they support your decisions, they do not make decisions about you, and you review everything before acting on it. We do not carry out automated decision-making that produces legal or similarly significant effects within the meaning of GDPR Art. 22.

## Cookies

We set a single first-party, signed session cookie to keep you signed in. No analytics cookies, no advertising cookies, no third-party trackers.

## Changes

We may update this policy as the product and our infrastructure change. Material changes will be shown here with a new date.

## Contact

Questions or requests about your personal data: [our contact form](/contact).

---

_Last updated: 2026-12-11. **This is a working draft, not legally-reviewed copy.** It describes Clarumen's current private-beta data practices and must be reviewed by a qualified lawyer before public launch._
`.trim()


export default function Privacy() {
  const { t } = useTranslation()
  return (
    <div className="min-h-[100dvh] bg-background">
      <header className="border-b border-hairline bg-surface-1">
        <div className="mx-auto max-w-[820px] px-6 md:px-10 py-6">
          <Link
            to="/"
            className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            {t('privacy.backHome')}
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-[820px] px-6 md:px-10 py-12 md:py-16">
        <h1 className="text-[32px] md:text-[40px] font-medium tracking-display leading-[1.1] text-foreground">
          {t('privacy.title')}
        </h1>
        <div className="mt-10">
          <MarkdownView value={DRAFT_PRIVACY_BODY} />
        </div>
      </main>
    </div>
  )
}
