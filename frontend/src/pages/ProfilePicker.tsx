import { useEffect, useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Profile } from '../types'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

type AccountCtx = { account: { id: string; email: string } }

export default function ProfilePicker() {
  const { t } = useTranslation()
  const { account } = useOutletContext<AccountCtx>()
  const [profiles, setProfiles] = useState<Profile[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  useEffect(() => {
    api.get<Profile[]>('/profiles')
      .then((list) => {
        if (list.length === 0) {
          nav('/profiles/new', { replace: true })
          return
        }
        setProfiles(list)
      })
      .catch((e) => setError(e.message))
  }, [nav])

  const select = async (id: string) => {
    try {
      await api.post('/profiles/select', { profile_id: id })
      nav('/home')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const logout = async () => {
    await api.post('/auth/logout')
    nav('/', { replace: true })
  }

  if (profiles === null) {
    return (
      <div className="min-h-full flex items-center justify-center p-8 bg-background">
        <div className="max-w-2xl w-full space-y-4">
          <Skeleton className="h-8 w-32 mx-auto" />
          <Skeleton className="h-4 w-64 mx-auto" />
          <div className="grid grid-cols-2 gap-4 pt-4">
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-full flex items-center justify-center p-8 bg-background">
      <div className="max-w-2xl w-full">
        <div className="text-center mb-10">
          <Link to="/" className="text-2xl font-semibold text-primary hover:opacity-80">
            Clarumen
          </Link>
        </div>

        <h1 className="text-xl font-semibold text-center mb-2 text-foreground">{t('auth.profilePicker.welcome')}</h1>
        <p className="text-sm text-muted-foreground text-center mb-8">
          {t('auth.profilePicker.signedInAs', { email: account.email })}{' '}
          <button onClick={logout} className="underline hover:text-foreground">
            {t('auth.profilePicker.signOut')}
          </button>
        </p>

        {error && <p className="text-destructive text-sm text-center mb-4">{error}</p>}

        <div className="grid grid-cols-2 gap-4">
          {profiles.map((p) => (
            <button key={p.id} onClick={() => select(p.id)} className="text-left group">
              <Card className="hover:border-primary/50 hover:shadow-sm transition-all group-focus-visible:ring-2 group-focus-visible:ring-ring">
                <CardContent className="p-6">
                  <Avatar className="h-12 w-12 mb-2">
                    <AvatarFallback className="text-xl">{p.avatar || '👤'}</AvatarFallback>
                  </Avatar>
                  <div className="font-medium text-foreground">{p.name}</div>
                </CardContent>
              </Card>
            </button>
          ))}
          <Link to="/profiles/new" className="group">
            <Card className="border-2 border-dashed h-full flex items-center justify-center text-muted-foreground hover:border-primary/50 hover:text-primary transition">
              <CardContent className="p-6 flex items-center gap-2">
                <Plus className="h-4 w-4" />
                {t('auth.profilePicker.createNew')}
              </CardContent>
            </Card>
          </Link>
        </div>
      </div>
    </div>
  )
}
