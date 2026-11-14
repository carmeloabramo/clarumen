import { useEffect, useState } from 'react'
import { FlaskConical, RotateCcw, UserRound } from 'lucide-react'
import { toast } from 'sonner'
import { ApiError, DemoPerson, demoApi } from '../../api'
import { demoLandingPath, isReauthRequired } from '@/lib/demo'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

const REAUTH_MESSAGE = 'For your security, sign in again, then retry.'

function errorMessage(e: unknown, fallback: string): string {
  if (isReauthRequired(e)) return REAUTH_MESSAGE
  if (e instanceof ApiError) {
    const code = (e.detail as { code?: string } | undefined)?.code
    if (code === 'already_in_demo') return 'You are already in a demo session. Exit it first.'
    if (code === 'not_a_demo_account') return 'That is not a sample account. Reset the demo data and retry.'
  }
  return e instanceof Error ? e.message : fallback
}

export default function AdminDemo() {
  const [people, setPeople] = useState<DemoPerson[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [entering, setEntering] = useState<string | null>(null)

  useEffect(() => {
    demoApi
      .list()
      .then((r) => setPeople(r.people))
      .catch(() => {
        setLoadFailed(true)
        setPeople([])
        toast.error('Failed to load demo accounts')
      })
  }, [])

  const reset = async () => {
    setResetting(true)
    try {
      const r = await demoApi.reset()
      setPeople(r.people)
      setLoadFailed(false)
      toast.success('Demo data reset')
    } catch (e) {
      toast.error(errorMessage(e, 'Failed to reset demo data'))
    } finally {
      setResetting(false)
      setConfirmOpen(false)
    }
  }

  const enter = async (p: DemoPerson) => {
    setEntering(p.account_id)
    try {
      await demoApi.enter(p.account_id)
      // Full navigation so every cached query and the account context reload
      // as the sample person.
      window.location.assign(demoLandingPath(p.key))
    } catch (e) {
      toast.error(errorMessage(e, 'Failed to open demo account'))
      setEntering(null)
    }
  }

  const resetButton = (label: string) => (
    <Button
      variant={people && people.length === 0 ? 'default' : 'outline'}
      onClick={() => setConfirmOpen(true)}
      disabled={resetting}
    >
      <RotateCcw className="mr-2 h-4 w-4" aria-hidden />
      {label}
    </Button>
  )

  return (
    <div className="max-w-2xl space-y-8">
      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-foreground">About demo mode</h2>
        <p className="text-sm text-muted-foreground">
          Demo mode lets you present Clarumen to career coaches and companies by signing in as a
          fictional sample person. A banner stays at the top of the app the whole time, with a
          switcher to jump between people and an Exit demo button that brings you back here.
        </p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>Sample accounts are fictional. They receive no email and generate no analytics.</li>
          <li>Each has a small daily AI budget.</li>
          <li>The AI features run for real, so you can show them live.</li>
          <li>Changes made during a demo persist until you reset the demo data.</li>
        </ul>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-foreground">Sample people</h2>
          {people && people.length > 0 && resetButton('Reset demo data')}
        </div>

        {people === null ? (
          <div className="space-y-2" aria-busy="true">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        ) : people.length === 0 ? (
          <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border bg-card px-6 py-10 text-center">
            <FlaskConical className="h-6 w-6 text-primary" aria-hidden />
            <p className="text-sm font-medium text-foreground">
              {loadFailed ? 'Could not load the sample people' : 'No sample accounts yet'}
            </p>
            <p className="max-w-sm text-sm text-muted-foreground">
              Resetting creates the full cast: a coach with three clients, and a job seeker with no
              coach.
            </p>
            {resetButton('Reset demo data')}
          </div>
        ) : (
          <ul className="divide-y divide-border rounded-lg border border-border bg-card">
            {people.map((p) => (
              <li
                key={p.account_id}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <UserRound className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="truncate text-sm text-foreground">{p.label}</span>
                </div>
                <Button
                  size="sm"
                  onClick={() => void enter(p)}
                  disabled={entering !== null || resetting}
                  aria-label={`Open as ${p.label}`}
                  className="shrink-0"
                >
                  {entering === p.account_id ? 'Opening…' : 'Open as'}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <AlertDialog open={confirmOpen} onOpenChange={(o) => !resetting && setConfirmOpen(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Reset demo data?</AlertDialogTitle>
            <AlertDialogDescription>
              This deletes every sample account and recreates it from scratch. Anything done during
              the last demo will be gone. It takes a couple of seconds.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={resetting}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={resetting}
              onClick={(e) => {
                // Keep the dialog open (and the button disabled) until the
                // request settles; reset() closes it.
                e.preventDefault()
                void reset()
              }}
            >
              {resetting ? 'Resetting…' : 'Reset demo data'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
