import { useEffect, useState } from 'react'

type Health = { status: string; db: string }

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fetch('/api/health')
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`)
        return r.json() as Promise<Health>
      })
      .then(setHealth)
      .catch((e: Error) => setError(e.message))
  }, [])

  return (
    <div className="min-h-full flex items-center justify-center p-8">
      <div className="max-w-md w-full bg-white rounded-lg shadow-sm border border-neutral-200 p-6">
        <h1 className="text-2xl font-semibold mb-2">Job Applier</h1>
        <p className="text-neutral-500 text-sm mb-4">Milestone 0 — scaffold</p>
        <div className="text-sm">
          {error && <span className="text-red-600">API error: {error}</span>}
          {!error && !health && <span className="text-neutral-500">Checking API…</span>}
          {health && (
            <span className="text-green-700">
              API status: {health.status} · DB: {health.db}
            </span>
          )}
        </div>
      </div>
    </div>
  )
}
