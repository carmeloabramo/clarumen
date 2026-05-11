import { useState, useEffect } from 'react'

const SITE_PASSWORD = import.meta.env.VITE_SITE_PASSWORD as string | undefined
const STORAGE_KEY = 'clarumen_unlocked'

function isUnlocked(): boolean {
  if (!SITE_PASSWORD) return true
  return localStorage.getItem(STORAGE_KEY) === SITE_PASSWORD
}

export default function PasswordGate({ children }: { children: React.ReactNode }) {
  const [unlocked, setUnlocked] = useState(isUnlocked)
  const [input, setInput] = useState('')
  const [error, setError] = useState(false)

  useEffect(() => {
    if (!SITE_PASSWORD) setUnlocked(true)
  }, [])

  if (unlocked) return <>{children}</>

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (input === SITE_PASSWORD) {
      localStorage.setItem(STORAGE_KEY, SITE_PASSWORD)
      setUnlocked(true)
    } else {
      setError(true)
      setInput('')
    }
  }

  return (
    <div className="min-h-screen bg-white flex items-center justify-center p-8">
      <div className="max-w-xs w-full text-center">
        <p className="text-lg font-semibold text-brand-800 mb-8">Clarumen</p>
        <form onSubmit={submit} className="space-y-4">
          <input
            type="password"
            autoFocus
            value={input}
            onChange={(e) => { setInput(e.target.value); setError(false) }}
            placeholder="Access password"
            className="w-full border border-neutral-300 rounded px-3 py-2 text-sm text-center focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent"
          />
          {error && <p className="text-red-600 text-xs">Incorrect password</p>}
          <button
            type="submit"
            className="w-full bg-brand-700 text-white text-sm rounded px-4 py-2 hover:bg-brand-800 transition-colors"
          >
            Enter
          </button>
        </form>
      </div>
    </div>
  )
}
