import { useEffect, useState } from 'react'
import { Navigate, Outlet } from 'react-router-dom'
import { api } from '../api'
import { ApiError } from '../api'
import { Skeleton } from '@/components/ui/skeleton'
import { Button } from '@/components/ui/button'

type Account = { id: string; email: string }

// Three states:
//   undefined  — fetch in flight (show skeleton)
//   null       — 401: not authenticated (redirect to /login)
//   'error'    — non-401 network/server error (show retry)
//   Account    — authenticated (render children)
type State = Account | null | undefined | 'error'

export default function RequireAccount() {
  const [state, setState] = useState<State>(undefined)

  const fetchMe = () => {
    setState(undefined)
    api.get<Account>('/auth/me')
      .then((account) => setState(account))
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setState(null)
        } else {
          setState('error')
        }
      })
  }

  useEffect(() => { fetchMe() }, [])

  if (state === undefined) {
    return (
      <div className="p-6 space-y-3">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-96" />
      </div>
    )
  }
  if (state === 'error') {
    return (
      <div className="p-6 flex flex-col items-start gap-3">
        <p className="text-sm text-muted-foreground">Unable to connect — try again.</p>
        <Button variant="outline" size="sm" onClick={fetchMe}>Retry</Button>
      </div>
    )
  }
  if (state === null) return <Navigate to="/login" replace />
  return <Outlet context={{ account: state }} />
}
