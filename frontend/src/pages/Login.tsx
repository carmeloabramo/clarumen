import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Mail } from 'lucide-react'
import { api, ApiError } from '../api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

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
    <div className="min-h-full flex items-center justify-center p-8 bg-background">
      <div className="max-w-sm w-full">
        <div className="text-center mb-8">
          <Link to="/" className="text-2xl font-semibold text-primary hover:opacity-80">
            Clarumen
          </Link>
        </div>

        <h1 className="text-xl font-semibold mb-2 text-center text-foreground">
          {isSignup ? 'Create your account' : 'Welcome back'}
        </h1>
        <p className="text-muted-foreground text-sm text-center mb-8">
          {isSignup
            ? 'No password needed. We email you a sign-in link.'
            : 'Enter your email to receive a one-time sign-in link.'}
        </p>

        {stage === 'sent' ? (
          <Card>
            <CardContent className="p-6 text-center space-y-3">
              <Mail className="h-10 w-10 mx-auto text-primary" />
              <p className="text-foreground font-medium">Check your inbox</p>
              <p className="text-muted-foreground text-sm">
                We sent a sign-in link to <span className="font-medium text-foreground">{email}</span>. It expires in 15 minutes.
              </p>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => { setStage('form'); setEmail('') }}
              >
                Use a different email
              </Button>
            </CardContent>
          </Card>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="email">Email address</Label>
              <Input
                id="email"
                type="email"
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>

            {stage === 'error' && <p className="text-destructive text-sm">{errorMsg}</p>}

            <Button type="submit" className="w-full">
              Send sign-in link
            </Button>

            <p className="text-xs text-muted-foreground text-center pt-1">
              {isSignup ? (
                <>Already have an account?{' '}
                  <Link to="/login" className="text-primary hover:underline">Sign in</Link>
                </>
              ) : (
                <>Don't have an account?{' '}
                  <Link to="/signup" className="text-primary hover:underline">Start free</Link>
                </>
              )}
            </p>
          </form>
        )}
      </div>
    </div>
  )
}
