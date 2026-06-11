import { useEffect, useState } from 'react'
import { Bug, HeartHandshake, Lightbulb, MessageCircleQuestion } from 'lucide-react'
import { toast } from 'sonner'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogDescription,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Kind = 'bug' | 'idea' | 'praise' | 'question'

const KIND_ICONS: Record<Kind, typeof Bug> = {
  bug: Bug,
  idea: Lightbulb,
  praise: HeartHandshake,
  question: MessageCircleQuestion,
}
const KIND_ORDER: Kind[] = ['bug', 'idea', 'praise', 'question']

const MAX_TEXT = 1000

type Props = {
  open: boolean
  onOpenChange: (open: boolean) => void
  defaultEmail?: string
  initialKind?: Kind
}

export default function FeedbackDialog({ open, onOpenChange, defaultEmail, initialKind }: Props) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<Kind>('idea')

  // Re-derive on every open, not just when a preset exists — otherwise a
  // cancelled banner-opened dialog leaves 'bug' selected for the next
  // header-opened one. Draft text intentionally survives; kind does not.
  useEffect(() => {
    if (open) setKind(initialKind ?? 'idea')
  }, [open, initialKind])
  const [text, setText] = useState('')
  const [email, setEmail] = useState(defaultEmail ?? '')
  const [submitting, setSubmitting] = useState(false)

  const reset = () => {
    setKind('idea')
    setText('')
    setEmail(defaultEmail ?? '')
  }

  const submit = async () => {
    if (!text.trim() || submitting) return
    setSubmitting(true)
    try {
      await api.post('/feedback', {
        kind,
        text: text.trim(),
        url: window.location.pathname + window.location.search,
        contact_email: email.trim() || null,
      })
      toast.success(t('feedback.success'))
      reset()
      onOpenChange(false)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('feedback.error'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <ResponsiveDialog open={open} onOpenChange={onOpenChange}>
      <ResponsiveDialogContent className="max-w-md">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{t('feedback.title')}</ResponsiveDialogTitle>
          <ResponsiveDialogDescription>
            {t('feedback.subtitle')}
          </ResponsiveDialogDescription>
        </ResponsiveDialogHeader>

        <div className="grid grid-cols-4 gap-2">
          {KIND_ORDER.map((k) => {
            const Icon = KIND_ICONS[k]
            return (
              <button
                key={k}
                type="button"
                onClick={() => setKind(k)}
                className={cn(
                  'flex flex-col items-center gap-1 rounded-md border p-2 text-xs transition-colors',
                  kind === k
                    ? 'border-primary bg-primary/10 text-foreground'
                    : 'border-border text-muted-foreground hover:border-foreground/40 hover:text-foreground'
                )}
              >
                <Icon className="h-4 w-4" />
                {t(`feedback.kinds.${k}` as 'feedback.kinds.bug')}
              </button>
            )
          })}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="feedback-text" className="text-xs uppercase tracking-wide text-muted-foreground">
            {t('feedback.textLabel')}
          </Label>
          <Textarea
            id="feedback-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={MAX_TEXT}
            rows={5}
            placeholder={t('feedback.textPlaceholder')}
            autoFocus
          />
          <div className={cn(
            'text-xs text-right tabular-nums',
            text.length > MAX_TEXT * 0.9 ? 'text-amber-600 dark:text-amber-400' : 'text-muted-foreground/60'
          )}>
            {text.length} / {MAX_TEXT}
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="feedback-email" className="text-xs uppercase tracking-wide text-muted-foreground">
            {t('feedback.emailLabel')} <span className="font-normal normal-case">{t('feedback.emailOptional')}</span>
          </Label>
          <Input
            id="feedback-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            maxLength={320}
          />
        </div>

        <ResponsiveDialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={submitting}>
            {t('common.cancel')}
          </Button>
          <Button onClick={submit} disabled={submitting || !text.trim()}>
            {submitting ? t('feedback.sending') : t('feedback.submit')}
          </Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
