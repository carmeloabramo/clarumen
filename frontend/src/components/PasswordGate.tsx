import { useState, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

const SITE_PASSWORD = import.meta.env.VITE_SITE_PASSWORD as string | undefined
const STORAGE_KEY = 'clarumen_unlocked'

function isUnlocked(): boolean {
  if (!SITE_PASSWORD) return true
  return localStorage.getItem(STORAGE_KEY) === SITE_PASSWORD
}

export default function PasswordGate({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation()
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
    <div className="min-h-[100dvh] bg-background flex items-center justify-center p-8">
      <div className="max-w-xs w-full">
        <p className="text-lg font-semibold text-primary mb-6 text-center">Clarumen</p>
        <Card>
          <CardContent className="p-6">
            <form onSubmit={submit} className="space-y-4">
              <Input
                type="password"
                autoFocus
                value={input}
                onChange={(e) => { setInput(e.target.value); setError(false) }}
                placeholder={t('components.passwordGate.placeholder')}
                className="text-center"
              />
              {error && <p className="text-destructive text-xs text-center">{t('components.passwordGate.incorrect')}</p>}
              <Button type="submit" className="w-full">
                {t('components.passwordGate.enter')}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
