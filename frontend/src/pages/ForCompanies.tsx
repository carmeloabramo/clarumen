import { useTranslation } from 'react-i18next'
import { SegmentPage } from '@/components/marketing/SegmentPage'

type ValueItem = { title: string; body: string }
type HowStep = { num: string; title: string; body: string }

function arr<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

export default function ForCompanies() {
  const { t } = useTranslation()
  return (
    <SegmentPage
      segment="company"
      sourcePage="for-companies"
      meta={{ title: t('forCompanies.meta.title'), description: t('forCompanies.meta.description') }}
      hero={{
        eyebrow: t('forCompanies.hero.eyebrow'),
        title: t('forCompanies.hero.title'),
        sub: t('forCompanies.hero.sub'),
        cta: t('forCompanies.hero.cta'),
        secondaryCta: t('forCompanies.hero.secondaryCta'),
      }}
      value={{
        eyebrow: t('forCompanies.value.eyebrow'),
        title: t('forCompanies.value.title'),
        items: arr<ValueItem>(t('forCompanies.value.items', { returnObjects: true })),
      }}
      how={{
        eyebrow: t('forCompanies.how.eyebrow'),
        title: t('forCompanies.how.title'),
        steps: arr<HowStep>(t('forCompanies.how.steps', { returnObjects: true })),
      }}
      form={{
        eyebrow: t('forCompanies.form.eyebrow'),
        title: t('forCompanies.form.title'),
        sub: t('forCompanies.form.sub'),
      }}
    />
  )
}
