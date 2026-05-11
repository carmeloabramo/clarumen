import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../api'

type Stage = 'form' | 'sent' | 'error'

type Props = {
  mode?: 'login' | 'signup'
}

export default function Login({ mode = 'login' }: Props) {
  const [email, setEmail] = useState('')
  const [stage, setStage] = useState<Stage>('form')
  const [errorMsg, setErrorMsg] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setStage('form')
    setErrorMsg('')
    try {
      await api.post('/auth/request', { email: email.trim().toLowerCase() })
      setStage('sent')
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Something went wrong')
      setStage('error')
    }
  }

  const isSignup = mode === 'signup'

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-sm w-full">
        <div className="text-center mb-8">
          <Link to="/" className="text-2xl font-semibold text-brand-800 hover:text-brand-900">
            Clarumen
          </Link>
        </div>

        <h1 className="text-xl font-semibold mb-2 text-center">
          {isSignup ? 'Create your account' : 'Welcome back'}
        </h1>
        <p className="text-neutral-500 text-sm text-center mb-8">
          {isSignup
            ? 'No password needed. We email you a sign-in link.'
            : 'Enter your email to receive a one-time sign-in link.'}
        </p>

        {stage === 'sent' ? (
          <div className="text-center space-y-3">
            <p className="text-neutral-800 font-medium">Check your inbox</p>
            <p className="text-neutral-500 text-sm">
              We sent a sign-in link to <span className="font-medium">{email}</span>. It expires in 15 minutes.
            </p>
            <button
              onClick={() => { setStage('form'); setEmail('') }}
              className="text-sm text-brand-700 hover:text-brand-900 underline"
            >
              Use a different email
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm text-neutral-700 mb-1">
                Email address
              </label>
              <input
                id="email"
                type="email"
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full border border-neutral-300 rounded px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent"
              />
            </div>

            {stage === 'error' && (
              <p className="text-red-600 text-sm">{errorMsg}</p>
            )}

            <button
              type="submit"
              className="w-full bg-brand-700 text-white text-sm rounded px-4 py-2 hover:bg-brand-800 transition-colors"
            >
              {isSignup ? 'Send sign-in link' : 'Send sign-in link'}
            </button>

            <p className="text-xs text-neutral-400 text-center pt-1">
              {isSignup ? (
                <>Already have an account?{' '}
                  <Link to="/login" className="text-brand-700 hover:text-brand-900">Sign in</Link>
                </>
              ) : (
                <>Don't have an account?{' '}
                  <Link to="/signup" className="text-brand-700 hover:text-brand-900">Start free</Link>
                </>
              )}
            </p>
          </form>
        )}
      </div>
    </div>
  )
}
