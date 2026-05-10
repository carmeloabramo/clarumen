import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../api'

export default function VerifyMagicLink() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const token = params.get('token')
    if (!token) {
      setError('No token found in URL.')
      return
    }

    api.get<{ ok: boolean }>(`/auth/verify?token=${encodeURIComponent(token)}`)
      .then(() => nav('/select-profile', { replace: true }))
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : 'Verification failed. The link may have expired.')
      })
  }, [])

  if (error) {
    return (
      <div className="min-h-full flex items-center justify-center p-8">
        <div className="max-w-sm w-full text-center space-y-4">
          <p className="text-red-600 font-medium">Sign-in failed</p>
          <p className="text-neutral-500 text-sm">{error}</p>
          <a href="/" className="text-sm text-neutral-700 underline hover:text-neutral-900">
            Back to sign in
          </a>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <p className="text-neutral-500 text-sm">Signing you in…</p>
    </div>
  )
}
