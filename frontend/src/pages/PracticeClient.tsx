import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { ArrowLeft, Lock, UserX } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { ApiError, practiceApi } from '@/api'
import type { ClientOverview, ShareScope } from '@/types'
import { firstName, isNotShared, sharedScopes, sharesNothing, type ClientTab } from '@/lib/practice'
import { useScopeResource } from '@/hooks/useScopeResource'
import { PageContainer } from '@/components/app/PageContainer'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState } from '@/components/app/EmptyState'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ClientActions } from '@/components/practice/ClientActions'
import { ClientBrief } from '@/components/practice/ClientBrief'
import { ClientProfileView } from '@/components/practice/ClientProfileView'
import { ClientStrategyView } from '@/components/practice/ClientStrategyView'
import { ClientSearchView } from '@/components/practice/ClientSearchView'
import { NotSharedPanel, SectionError, SectionSkeleton } from '@/components/practice/ClientSectionState'

const SCOPE_KEY = {
  share_profile: 'practice.scopes.profile',
  share_strategy: 'practice.scopes.strategy',
  share_search: 'practice.scopes.search',
} as const satisfies Record<ShareScope, string>

const TABS: readonly { id: ClientTab; scope: ShareScope }[] = [
  { id: 'profile', scope: 'share_profile' },
  { id: 'strategy', scope: 'share_strategy' },
  { id: 'search', scope: 'share_search' },
]

type Load =
  | { status: 'loading' }
  | { status: 'ok'; overview: ClientOverview }
  | { status: 'gone' }
  | { status: 'error' }

/** Coach's read-only view of one client: a "before the session" brief on top,
 * the three shared scopes in tabs below. Nothing here can edit anything. */
export default function PracticeClient() {
  const { id } = useParams<{ id: string }>()
  if (!id) return <Navigate to="/practice" replace />
  // Keyed so switching client never shows the previous client's data.
  return <ClientView key={id} id={id} />
}

function ClientView({ id }: { id: string }) {
  const { t } = useTranslation()
  const [load, setLoad] = useState<Load>({ status: 'loading' })
  const [denied, setDenied] = useState(false)
  const [reviewing, setReviewing] = useState(false)
  const [tab, setTab] = useState<ClientTab>('profile')
  const [opened, setOpened] = useState<ReadonlySet<ClientTab>>(() => new Set<ClientTab>(['profile']))

  // Silent refetch: keeps the current view on screen (used after "reviewed"
  // and after a detail 404), only the first load shows skeletons.
  const refresh = useCallback(() => {
    return practiceApi
      .overview(id)
      .then((overview) => setLoad({ status: 'ok', overview }))
      .catch((e) => {
        if (e instanceof ApiError && e.status === 403) setDenied(true)
        else if (isNotShared(e)) setLoad({ status: 'gone' })
        else setLoad((prev) => (prev.status === 'ok' ? prev : { status: 'error' }))
      })
  }, [id])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const loadProfile = useCallback(() => practiceApi.profile(id), [id])
  const loadStrategy = useCallback(() => practiceApi.strategy(id), [id])
  const loadSearch = useCallback(() => practiceApi.search(id), [id])
  const onGone = useCallback(() => { void refresh() }, [refresh])

  const link = load.status === 'ok' ? load.overview.client : null
  const wants = (tabId: ClientTab) => opened.has(tabId)
  const profile = useScopeResource(wants('profile') && !!link?.share_profile, loadProfile, onGone)
  const strategy = useScopeResource(wants('strategy') && !!link?.share_strategy, loadStrategy, onGone)
  const search = useScopeResource(wants('search') && !!link?.share_search, loadSearch, onGone)

  if (denied) return <Navigate to="/home" replace />

  const back = (
    <Link
      to="/practice"
      className="inline-flex items-center gap-1 rounded-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
      {t('practice.client.back')}
    </Link>
  )

  if (load.status === 'gone') {
    return (
      <PageContainer size="md">
        <EmptyState
          icon={<UserX className="h-5 w-5" aria-hidden />}
          title={t('practice.client.gone.title')}
          description={t('practice.client.gone.body')}
          action={
            <Button asChild>
              <Link to="/practice">{t('practice.client.gone.cta')}</Link>
            </Button>
          }
        />
      </PageContainer>
    )
  }

  if (load.status === 'error') {
    return (
      <PageContainer size="md">
        <div className="mb-6 text-xs">{back}</div>
        <div className="space-y-3">
          <p className="text-sm text-destructive" role="alert">{t('practice.client.loadFailed')}</p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => { setLoad({ status: 'loading' }); void refresh() }}
          >
            {t('common.tryAgain')}
          </Button>
        </div>
      </PageContainer>
    )
  }

  if (load.status === 'loading') {
    return (
      <PageContainer size="md">
        <div className="mb-6 text-xs">{back}</div>
        <div className="space-y-4" aria-hidden>
          <Skeleton className="h-9 w-1/2" />
          <Skeleton className="h-5 w-1/3" />
          <div className="grid gap-3 pt-4 md:grid-cols-3">
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        </div>
      </PageContainer>
    )
  }

  const { client, brief } = load.overview
  const name = client.client_name?.trim() || client.client_email
  const short = firstName(client.client_name) ?? t('practice.client.yourClient')
  const shared = sharedScopes(client)

  const review = async () => {
    setReviewing(true)
    try {
      await practiceApi.markReviewed(id)
      toast.success(t('practice.client.brief.reviewed'))
      await refresh()
    } catch (e) {
      if (isNotShared(e)) setLoad({ status: 'gone' })
      else toast.error(t('practice.client.brief.reviewFailed'))
    } finally {
      setReviewing(false)
    }
  }

  const onTabChange = (v: string) => {
    const next = v as ClientTab
    setTab(next)
    setOpened((prev) => (prev.has(next) ? prev : new Set(prev).add(next)))
  }

  return (
    <PageContainer size="md">
      <PageHeader
        breadcrumb={back}
        title={<span className="break-words">{name}</span>}
        description={
          <>
            {client.client_name && <span className="block break-all text-sm">{client.client_email}</span>}
            <span className="mt-1 block text-xs">{t('practice.client.readOnly', { name: short })}</span>
          </>
        }
        actions={
          <div className="flex flex-wrap items-center gap-1.5" aria-label={t('practice.sharing')}>
            {sharesNothing(client) ? (
              <span className="text-xs text-muted-foreground">{t('practice.sharingNothing')}</span>
            ) : (
              shared.map((s) => (
                <span
                  key={s}
                  className="inline-flex items-center rounded-full bg-ok-tint px-2.5 py-0.5 text-xs font-medium text-ok"
                >
                  {t(SCOPE_KEY[s])}
                </span>
              ))
            )}
          </div>
        }
      />

      <ClientBrief brief={brief} name={short} reviewing={reviewing} onReview={() => void review()} />

      <ClientActions clientId={id} name={short} onChanged={onGone} onGone={onGone} />

      <Tabs value={tab} onValueChange={onTabChange}>
        <div className="max-w-full overflow-x-auto">
          <TabsList aria-label={t('practice.client.tabs.label')}>
            {TABS.map(({ id: tabId, scope }) => (
              <TabsTrigger key={tabId} value={tabId} className="px-2.5 sm:px-3">
                {!client[scope] && <Lock className="mr-1.5 h-3 w-3" aria-hidden />}
                {t(SCOPE_KEY[scope])}
                {!client[scope] && <span className="sr-only"> ({t('practice.client.tabs.notShared')})</span>}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>

        <TabsContent value="profile">
          {!client.share_profile || profile.state.status === 'gone' ? (
            <NotSharedPanel name={short} />
          ) : profile.state.status === 'error' ? (
            <SectionError onRetry={profile.retry} />
          ) : profile.state.status === 'ok' ? (
            <ClientProfileView data={profile.state.data} />
          ) : (
            <SectionSkeleton />
          )}
        </TabsContent>
        <TabsContent value="strategy">
          {!client.share_strategy || strategy.state.status === 'gone' ? (
            <NotSharedPanel name={short} />
          ) : strategy.state.status === 'error' ? (
            <SectionError onRetry={strategy.retry} />
          ) : strategy.state.status === 'ok' ? (
            <ClientStrategyView data={strategy.state.data} />
          ) : (
            <SectionSkeleton />
          )}
        </TabsContent>
        <TabsContent value="search">
          {!client.share_search || search.state.status === 'gone' ? (
            <NotSharedPanel name={short} />
          ) : search.state.status === 'error' ? (
            <SectionError onRetry={search.retry} />
          ) : search.state.status === 'ok' ? (
            <ClientSearchView clientId={id} jobs={search.state.data} onGone={onGone} />
          ) : (
            <SectionSkeleton />
          )}
        </TabsContent>
      </Tabs>
    </PageContainer>
  )
}
