import { useState } from 'react'
import { api, ApiError } from '../api'

type Stage = 'form' | 'sent' | 'error'

export default function Login() {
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

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-sm w-full">
        <div className="text-center mb-8">
          <span className="text-2xl font-semibold text-brand-800">Clarumen</span>
        </div>

        <h1 className="text-xl font-semibold mb-2 text-center">Sign in</h1>
        <p className="text-neutral-500 text-sm text-center mb-8">
          Enter your email to receive a one-time sign-in link.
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
              Send sign-in link
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
