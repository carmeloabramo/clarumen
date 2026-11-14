import { useEffect, useState } from 'react'
import { FlaskConical } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { DemoPerson, demoApi } from '../api'
import { demoExitPath, demoLandingPath } from '@/lib/demo'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'

/** Persistent strip shown for the whole of a sample-account session. Uses the
 * solid `attention` token (not the pale tint the subscription bar uses) so it
 * can never be mistaken for real app chrome. Fixed 2.5rem tall — Layout reads
 * that height through `--demo-h`. */
export default function DemoBanner() {
  const { t } = useTranslation()
  const [people, setPeople] = useState<DemoPerson[] | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    demoApi
      .people()
      .then((r) => setPeople(r.people))
      .catch(() => {
        setPeople([])
        toast.error(t('demo.loadFailed'))
      })
  }, [t])

  const current = people?.find((p) => p.current)

  const switchTo = async (accountId: string) => {
    const target = people?.find((p) => p.account_id === accountId)
    if (!target || target.current || busy) return
    setBusy(true)
    try {
      await demoApi.switchTo(accountId)
      window.location.assign(demoLandingPath(target.key))
    } catch {
      toast.error(t('demo.switchFailed'))
      setBusy(false)
    }
  }

  const exit = async () => {
    setBusy(true)
    try {
      const r = await demoApi.exit()
      window.location.assign(demoExitPath(r.restored))
    } catch {
      toast.error(t('demo.exitFailed'))
      setBusy(false)
    }
  }

  return (
    <div
      role="region"
      aria-label={t('demo.description')}
      className="sticky top-0 z-40 h-10 border-b border-attention-foreground/20 bg-attention text-attention-foreground"
    >
      <div className="mx-auto flex h-full max-w-6xl items-center gap-2 px-3 md:px-6">
        <FlaskConical className="h-4 w-4 shrink-0" aria-hidden />
        <span className="shrink-0 text-xs font-semibold md:text-sm">
          <span className="sm:hidden">{t('demo.badgeShort')}</span>
          <span className="hidden sm:inline">{t('demo.badge')}</span>
        </span>
        <div className="ml-auto flex min-w-0 items-center gap-2">
          {people === null ? (
            <Skeleton className="h-7 w-32 sm:w-44" />
          ) : people.length > 0 ? (
            <Select value={current?.account_id ?? ''} onValueChange={(v) => void switchTo(v)} disabled={busy}>
              <SelectTrigger
                aria-label={t('demo.switchLabel')}
                className="h-7 w-36 min-w-0 bg-background px-2 text-xs text-foreground sm:w-52"
              >
                <SelectValue placeholder={t('demo.switchPlaceholder')} />
              </SelectTrigger>
              <SelectContent>
                {people.map((p) => (
                  <SelectItem key={p.account_id} value={p.account_id} className="text-xs">
                    {p.label}
                    {p.current ? ` (${t('demo.current')})` : ''}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            onClick={() => void exit()}
            disabled={busy}
            className="h-7 shrink-0 bg-background px-2.5 text-xs text-foreground"
          >
            {t('demo.exit')}
          </Button>
        </div>
      </div>
    </div>
  )
}
