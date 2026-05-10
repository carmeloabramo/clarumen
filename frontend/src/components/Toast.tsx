import { createContext, useCallback, useContext, useState } from 'react'
import type { ReactNode } from 'react'

type Toast = { id: number; message: string }
type ToastCtx = { showToast: (msg: string) => void }

const Ctx = createContext<ToastCtx>({ showToast: () => {} })

export function useToast() {
  return useContext(Ctx)
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const showToast = useCallback((message: string) => {
    const id = Date.now()
    setToasts((prev) => [...prev, { id, message }])
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 2500)
  }, [])

  return (
    <Ctx.Provider value={{ showToast }}>
      {children}
      <div className="fixed top-4 right-4 z-50 flex flex-col gap-2 pointer-events-none">
        {toasts.map((t) => (
          <div
            key={t.id}
            className="bg-neutral-900 text-white text-sm px-4 py-2 rounded shadow-lg"
          >
            {t.message}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  )
}
