import { useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { takeOAuthReturn } from '@/lib/oauthReturn'

/** Landing page after Google sign-in: the API has set the session cookie. */
export default function SsoDone() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  useEffect(() => {
    const isNew = params.get('new') === '1'
    const back = isNew ? null : takeOAuthReturn()
    nav(back ?? (isNew ? '/onboarding' : '/home'), { replace: true })
  }, [nav, params])
  return null
}
