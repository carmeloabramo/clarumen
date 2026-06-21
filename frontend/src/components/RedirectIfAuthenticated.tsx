import { useEffect, useState } from 'react'
import { Navigate, Outlet } from 'react-router-dom'
import { api } from '../api'

// Mirror of RequireAccount, for the PUBLIC entry routes (/, /login, /signup):
// if a valid session already exists, send the user into the app instead of
// showing them the marketing / login page.
//
// Added 2026-06-21. Disabling the site password gate (commit 13ed58c) made the
// landing public, but `/` had no redirect for authenticated users — so reopening
// the bare domain showed the marketing page with "Log in" CTAs, which read as
// "logged out" even though the session was still valid. This restores the
// expected "open the site → land in the app" behaviour.
//
// Non-blocking by design: render the public page (Outlet) while /auth/me is in
// flight. Anonymous visitors — the common case for a public landing — see the
// page with no delay; an authenticated user gets a brief flash then redirects.
// Blocking on the auth round-trip would slow the marketing page for everyone.
type State = 'pending' | 'authed' | 'anon'

export default function RedirectIfAuthenticated() {
  const [state, setState] = useState<State>('pending')

  useEffect(() => {
    let ignore = false
    api
      .get('/auth/me')
      .then(() => { if (!ignore) setState('authed') })
      // Any failure (401 = no session, or a transient network/server error)
      // falls through to the public page — never trap a visitor behind a guard.
      .catch(() => { if (!ignore) setState('anon') })
    return () => { ignore = true }
  }, [])

  if (state === 'authed') return <Navigate to="/home" replace />
  // 'pending' and 'anon' both render the public route.
  return <Outlet />
}
