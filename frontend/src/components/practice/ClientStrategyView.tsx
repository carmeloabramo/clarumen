import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { SharedStrategy } from '@/types'
import { fmtDate } from '@/lib/dates'
import MarkdownView from '@/components/MarkdownView'
import CvPreview from '@/components/CvPreview'
import { SectionCard } from '@/components/app/SectionCard'
import { Button } from '@/components/ui/button'
import { MutedLine } from './ClientSectionState'

function Doc({ id, title, meta, md }: { id: string; title: string; meta: string; md: string }) {
  const { t } = useTranslation()
  return (
    <section aria-labelledby={id} className="space-y-3">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h2 id={id} className="t-section text-foreground">{title}</h2>
        {meta && <span className="text-xs text-faint">{meta}</span>}
      </div>
      {md.trim() ? (
        <SectionCard padding="sm" className="md:p-5">
          <MarkdownView value={md} />
        </SectionCard>
      ) : (
        <MutedLine>{t('practice.client.strategy.notWritten')}</MutedLine>
      )}
    </section>
  )
}

export function ClientStrategyView({ data }: { data: SharedStrategy }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const [picked, setPicked] = useState(0)
  const cvs = data.master_cvs
  const cv = cvs[Math.min(picked, Math.max(cvs.length - 1, 0))]

  return (
    <div className="space-y-8 py-4">
      <Doc
        id="cs-pos"
        title={t('practice.client.strategy.positioning')}
        meta={data.positioning_updated_at ? t('practice.client.strategy.updatedOn', { date: fmtDate(data.positioning_updated_at, lang) }) : ''}
        md={data.positioning_md}
      />
      <Doc
        id="cs-brief"
        title={t('practice.client.strategy.careerBrief')}
        meta={data.career_brief_composed_at ? t('practice.client.strategy.composedOn', { date: fmtDate(data.career_brief_composed_at, lang) }) : ''}
        md={data.career_brief_md}
      />

      <section aria-labelledby="cs-cvs" className="space-y-3">
        <h2 id="cs-cvs" className="t-section text-foreground">{t('practice.client.strategy.masterCvs')}</h2>
        {!cv ? (
          <MutedLine>{t('practice.client.strategy.noCvs')}</MutedLine>
        ) : (
          <>
            {cvs.length > 1 && (
              <div role="group" aria-label={t('practice.client.strategy.chooseCv')} className="flex flex-wrap gap-2">
                {cvs.map((c, i) => (
                  <Button
                    key={c.variant}
                    type="button"
                    size="sm"
                    variant={cvs[Math.min(picked, cvs.length - 1)] === c ? 'default' : 'outline'}
                    aria-pressed={cvs[Math.min(picked, cvs.length - 1)] === c}
                    onClick={() => setPicked(i)}
                    className="max-w-full"
                  >
                    <span className="truncate">{c.title || c.variant}</span>
                  </Button>
                ))}
              </div>
            )}
            {cv.updated_at && (
              <p className="text-xs text-faint">{t('practice.client.strategy.updatedOn', { date: fmtDate(cv.updated_at, lang) })}</p>
            )}
            {cv.content_md.trim() ? (
              <CvPreview value={cv.content_md} className="px-5 py-6 sm:px-10 sm:py-10" />
            ) : (
              <MutedLine>{t('practice.client.strategy.cvEmpty')}</MutedLine>
            )}
          </>
        )}
      </section>
    </div>
  )
}
