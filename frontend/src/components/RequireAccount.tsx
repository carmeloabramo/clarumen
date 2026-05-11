import { useEffect, useState } from 'react'
import { Navigate, Outlet } from 'react-router-dom'
import { api } from '../api'
import { ApiError } from '../api'

type Account = { id: string; email: string }

export default function RequireAccount() {
  const [account, setAccount] = useState<Account | null | undefined>(undefined)

  useEffect(() => {
    api.get<Account>('/auth/me')
      .then(setAccount)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setAccount(null)
        } else {
          setAccount(null)
        }
      })
  }, [])

  if (account === undefined) return <div className="p-6 text-neutral-400 text-sm">Loading…</div>
  if (account === null) return <Navigate to="/login" replace />
  return <Outlet context={{ account }} />
}
