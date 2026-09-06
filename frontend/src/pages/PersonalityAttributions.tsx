import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import MarkdownView from '../components/MarkdownView'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'

/**
 * Instrument attributions and the description of our modifications.
 *
 * Exists because the O*NET Tools Developer License requires more than a notice:
 * it requires "a description of the nature of the modifications in a form
 * readily accessible to the intended end-user", reachable via a link labelled
 * "modifications and disclaimers". A notice alone does not discharge it.
 *
 * Kept as prose rather than a table because MarkdownView renders plain
 * react-markdown with no remark-gfm — GFM pipe tables would not render. Same
 * constraint the Privacy and Terms pages work around.
 *
 * ⚠ If an instrument is added, changed, retranslated or re-narrated, update the
 * corresponding paragraph here. The licence obligation is to describe the
 * modifications accurately, so a stale description is worse than none.
 */
const BODY = `
## Where these instruments come from

Clarumen's personality and work-preference assessments are built on published,
publicly available instruments. None of them is our own invention, and we say so
here because the licences require it and because you should know what you are
answering.

## O*NET Career Exploration Tools

This application includes information from the O*NET Career Exploration Tools by
the U.S. Department of Labor, Employment and Training Administration (USDOL/ETA).
Used under the O*NET Tools Developer License. O*NET® is a trademark of USDOL/ETA.
Clarumen has modified all or some of this information. USDOL/ETA has not approved,
endorsed, or tested these modifications.

**What we changed.** We translated the items into Dutch, Italian, Spanish and
French; the English items are unchanged. We present the items in our own
interface and pacing rather than the original booklet or desktop formats. Scores
are banded into high / mid / low ranges of our own choosing, and the interpretive
text you read alongside each score is written by Clarumen for a career-planning
context — it is not O*NET text and USDOL/ETA has not reviewed it.

## Big Five (IPIP)

The Big Five items derive from the International Personality Item Pool (IPIP),
which is in the public domain. As above, the banding and the interpretive
narratives are ours.

## What these results are, and are not

These are self-report instruments used for career exploration and planning. They
are **not** clinical or diagnostic tools, they are **not** psychological or medical
advice, and they are **not** a substitute for support from a qualified
professional. Scores move between sittings — read them as a snapshot of how you
tend to show up at work, not a verdict about who you are.

If you are struggling and want support, please speak to your doctor or a local
support service. Clarumen is a career tool and cannot help with that.
`.trim()

export default function PersonalityAttributions() {
  const { t } = useTranslation()
  return (
    <PageContainer size="md">
      <PageHeader title={t('personalityTests.attributionsTitle')} divider={false} />
      <Link
        to="/career-base?tab=how"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" />
        {t('personalityTests.attributionsBack')}
      </Link>
      <div className="mt-6">
        <MarkdownView value={BODY} />
      </div>
    </PageContainer>
  )
}
