import { useTranslation } from 'react-i18next'
import type { SharedAchievement, SharedProfile } from '@/types'
import { groupAchievementsByRole } from '@/lib/practice'
import { fmtDate, fmtMonth } from '@/lib/dates'
import MarkdownView from '@/components/MarkdownView'
import { SectionCard } from '@/components/app/SectionCard'
import { MutedLine } from './ClientSectionState'

function Achievement({ a }: { a: SharedAchievement }) {
  const { t } = useTranslation()
  return (
    <li className="min-w-0 space-y-1 rounded-md border border-hairline p-3">
      <p className="break-words text-sm font-medium text-foreground">{a.title}</p>
      {a.metric ? (
        <p className="break-words text-sm font-semibold text-primary">{a.metric}</p>
      ) : (
        <p className="text-xs text-muted-foreground">{t('practice.client.profile.noMetric')}</p>
      )}
      {a.context && <p className="break-words text-xs text-muted-foreground">{a.context}</p>}
      {a.skills.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 pt-1" aria-label={a.title}>
          {a.skills.map((s) => (
            <li key={s} className="rounded-full bg-secondary px-2 py-0.5 text-xs text-secondary-foreground">
              {s}
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

export function ClientProfileView({ data }: { data: SharedProfile }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language
  const { groups, unassigned } = groupAchievementsByRole(data.roles, data.achievements)

  return (
    <div className="space-y-8 py-4">
      <section aria-labelledby="cp-base" className="space-y-3">
        <div className="flex flex-wrap items-baseline gap-x-3">
          <h2 id="cp-base" className="t-section text-foreground">{t('practice.client.profile.careerBase')}</h2>
          {data.career_base_updated_at && (
            <span className="text-xs text-faint">
              {t('practice.client.profile.updatedOn', { date: fmtDate(data.career_base_updated_at, lang) })}
            </span>
          )}
        </div>
        {data.career_base_md.trim() ? (
          <SectionCard padding="sm" className="md:p-5">
            <MarkdownView value={data.career_base_md} />
          </SectionCard>
        ) : (
          <MutedLine>{t('practice.client.profile.noCareerBase')}</MutedLine>
        )}
      </section>

      <section aria-labelledby="cp-roles" className="space-y-3">
        <h2 id="cp-roles" className="t-section text-foreground">{t('practice.client.profile.roles')}</h2>
        {groups.length === 0 ? (
          <MutedLine>{t('practice.client.profile.noRoles')}</MutedLine>
        ) : (
          <ul className="space-y-4">
            {groups.map(({ role, achievements }) => (
              <li key={role.id}>
                <SectionCard padding="sm" className="min-w-0 space-y-3 md:p-5">
                  <div className="space-y-0.5">
                    <h3 className="break-words text-sm font-semibold text-foreground">{role.title}</h3>
                    <p className="break-words text-sm text-muted-foreground">
                      {role.company}
                      {role.location ? ` · ${role.location}` : ''}
                    </p>
                    <p className="text-xs text-faint">
                      {fmtMonth(role.start_date, lang)} – {role.end_date ? fmtMonth(role.end_date, lang) : t('practice.client.profile.present')}
                    </p>
                  </div>
                  {role.summary && <p className="break-words text-sm text-foreground">{role.summary}</p>}
                  {role.summary_bullets.length > 0 && (
                    <ul className="list-disc space-y-1 pl-5 text-sm text-foreground">
                      {role.summary_bullets.map((b, i) => (
                        <li key={`${i}-${b}`} className="break-words">{b}</li>
                      ))}
                    </ul>
                  )}
                  <div className="space-y-2">
                    <h4 className="text-xs font-medium text-muted-foreground">{t('practice.client.profile.achievements')}</h4>
                    {achievements.length === 0 ? (
                      <MutedLine>{t('practice.client.profile.noAchievements')}</MutedLine>
                    ) : (
                      <ul className="space-y-2">
                        {achievements.map((a) => <Achievement key={a.id} a={a} />)}
                      </ul>
                    )}
                  </div>
                </SectionCard>
              </li>
            ))}
          </ul>
        )}
      </section>

      {unassigned.length > 0 && (
        <section aria-labelledby="cp-other" className="space-y-3">
          <h2 id="cp-other" className="t-section text-foreground">{t('practice.client.profile.otherAchievements')}</h2>
          <ul className="space-y-2">
            {unassigned.map((a) => <Achievement key={a.id} a={a} />)}
          </ul>
        </section>
      )}
    </div>
  )
}
