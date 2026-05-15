import { useTranslation } from 'react-i18next'
import MDEditor from '@uiw/react-md-editor'
import { useTheme } from 'next-themes'
import { Sparkle, Target, Users, Zap, Calendar } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

export type DevelopmentPlan = {
  kind: 'promotion'
  target_role: string
  capability_gaps: Array<{
    capability: string
    current_evidence: string
    gap_evidence: string
    priority: 'high' | 'medium' | 'low'
  }>
  stakeholder_map: Array<{
    role: 'manager' | 'skip' | 'peer' | 'cross_functional'
    name_or_label: string
    relationship_state: string
    next_move: string
  }>
  stretch_projects: Array<{
    title: string
    targets_capability: string
    scope: string
    visibility: 'high' | 'medium' | 'low'
  }>
  checkpoints_90d: Array<{ week: number; milestone: string }>
  development_plan_md: string
}

type Props = {
  plan: DevelopmentPlan
}

export default function DevelopmentPlanView({ plan }: Props) {
  const { t } = useTranslation()
  const { resolvedTheme } = useTheme()

  // Sort capability gaps by priority desc (high first).
  const priorityOrder: Record<string, number> = { high: 3, medium: 2, low: 1 }
  const sortedGaps = [...plan.capability_gaps].sort(
    (a, b) => (priorityOrder[b.priority] ?? 0) - (priorityOrder[a.priority] ?? 0),
  )

  // Group stakeholders by role for visual scan.
  const stakeholdersByRole: Record<string, typeof plan.stakeholder_map> = {}
  for (const s of plan.stakeholder_map) {
    ;(stakeholdersByRole[s.role] ??= []).push(s)
  }
  const stakeholderRoleOrder = ['manager', 'skip', 'peer', 'cross_functional'] as const

  return (
    <div className="space-y-4">
      {/* Target role */}
      <Card className="border-primary/40 bg-primary/5">
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Target className="h-4 w-4 text-primary" />
            {t('promotion.targetRoleLabel')}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-foreground">{plan.target_role}</p>
        </CardContent>
      </Card>

      {/* Capability gaps */}
      {sortedGaps.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkle className="h-4 w-4" />
              {t('promotion.capabilityGapsTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {sortedGaps.map((g, i) => (
              <div key={i} className="border border-border rounded-md p-3">
                <div className="flex items-start justify-between gap-2 mb-2">
                  <p className="text-sm font-medium text-foreground">{g.capability}</p>
                  <Badge variant="outline" className={cn(
                    'text-xs',
                    g.priority === 'high' && 'border-destructive text-destructive',
                    g.priority === 'medium' && 'border-amber-500 text-amber-600 dark:text-amber-400',
                    g.priority === 'low' && 'text-muted-foreground',
                  )}>
                    {t(`promotion.priority.${g.priority}` as const)}
                  </Badge>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                  <div>
                    <p className="text-muted-foreground font-medium">
                      {t('promotion.currentEvidence')}
                    </p>
                    <p className="text-foreground mt-0.5">{g.current_evidence}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground font-medium">
                      {t('promotion.gapEvidence')}
                    </p>
                    <p className="text-foreground mt-0.5">{g.gap_evidence}</p>
                  </div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Stakeholder map */}
      {plan.stakeholder_map.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Users className="h-4 w-4" />
              {t('promotion.stakeholderMapTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {stakeholderRoleOrder.map(role => {
              const group = stakeholdersByRole[role]
              if (!group || group.length === 0) return null
              return (
                <div key={role}>
                  <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium mb-1.5">
                    {t(`promotion.stakeholderRole.${role}` as const)}
                  </p>
                  <div className="space-y-2">
                    {group.map((s, i) => (
                      <div key={i} className="border border-border rounded-md p-2.5">
                        <p className="text-sm font-medium text-foreground">{s.name_or_label}</p>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {s.relationship_state}
                        </p>
                        <p className="text-xs text-foreground mt-1.5">
                          <span className="text-muted-foreground font-medium">
                            {t('promotion.nextMove')}:
                          </span>{' '}
                          {s.next_move}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )
            })}
          </CardContent>
        </Card>
      )}

      {/* Stretch projects */}
      {plan.stretch_projects.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Zap className="h-4 w-4" />
              {t('promotion.stretchProjectsTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {plan.stretch_projects.map((p, i) => (
              <div key={i} className="border border-border rounded-md p-3">
                <div className="flex items-start justify-between gap-2 mb-1">
                  <p className="text-sm font-medium text-foreground">{p.title}</p>
                  <Badge variant="outline" className="text-xs">
                    {t(`promotion.visibility.${p.visibility}` as const)}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground mb-1">
                  {t('promotion.targets')}: {p.targets_capability}
                </p>
                <p className="text-sm text-foreground">{p.scope}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* 90-day checkpoints */}
      {plan.checkpoints_90d.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Calendar className="h-4 w-4" />
              {t('promotion.checkpoints90dTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="space-y-2 border-l-2 border-border pl-4">
              {plan.checkpoints_90d.map((c, i) => (
                <li key={i} className="text-sm">
                  <p className="text-xs text-muted-foreground font-medium">
                    {t('promotion.weekN', { week: c.week })}
                  </p>
                  <p className="text-foreground">{c.milestone}</p>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      )}

      {/* Full plan markdown — copy-friendly */}
      {plan.development_plan_md && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">
              {t('promotion.planMarkdownTitle')}
            </CardTitle>
          </CardHeader>
          <CardContent
            className="text-sm"
            data-color-mode={resolvedTheme === 'dark' ? 'dark' : 'light'}
          >
            <MDEditor.Markdown
              source={plan.development_plan_md}
              style={{ background: 'transparent' }}
            />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
