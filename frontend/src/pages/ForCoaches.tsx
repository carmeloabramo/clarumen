import { useTranslation } from 'react-i18next'
import { SegmentPage } from '@/components/marketing/SegmentPage'

type ValueItem = { title: string; body: string }
type HowStep = { num: string; title: string; body: string }

function arr<T>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : []
}

export default function ForCoaches() {
  const { t } = useTranslation()
  return (
    <SegmentPage
      segment="coach"
      sourcePage="for-coaches"
      meta={{ title: t('forCoaches.meta.title'), description: t('forCoaches.meta.description') }}
      hero={{
        eyebrow: t('forCoaches.hero.eyebrow'),
        title: t('forCoaches.hero.title'),
        sub: t('forCoaches.hero.sub'),
        cta: t('forCoaches.hero.cta'),
        secondaryCta: t('forCoaches.hero.secondaryCta'),
      }}
      value={{
        eyebrow: t('forCoaches.value.eyebrow'),
        title: t('forCoaches.value.title'),
        items: arr<ValueItem>(t('forCoaches.value.items', { returnObjects: true })),
      }}
      how={{
        eyebrow: t('forCoaches.how.eyebrow'),
        title: t('forCoaches.how.title'),
        steps: arr<HowStep>(t('forCoaches.how.steps', { returnObjects: true })),
      }}
      form={{
        eyebrow: t('forCoaches.form.eyebrow'),
        title: t('forCoaches.form.title'),
        sub: t('forCoaches.form.sub'),
      }}
    />
  )
}
