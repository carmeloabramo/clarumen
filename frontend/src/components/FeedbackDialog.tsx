import { useState } from 'react'
import { Bug, HeartHandshake, Lightbulb, MessageCircleQuestion } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../api'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

type Kind = 'bug' | 'idea' | 'praise' | 'question'

const KINDS: { kind: Kind; label: string; icon: typeof Bug }[] = [
  { kind: 'bug', label: 'Bug', icon: Bug },
  { kind: 'idea', label: 'Idea', icon: Lightbulb },
  { kind: 'praise', label: 'Praise', icon: HeartHandshake },
  { kind: 'question', label: 'Question', icon: MessageCircleQuestion },
]

const MAX_TEXT = 1000

type Props = {
  open: boolean
  onOpenChange: (open: boolean) => void
  defaultEmail?: string
}

export default function FeedbackDialog({ open, onOpenChange, defaultEmail }: Props) {
  const [kind, setKind] = useState<Kind>('idea')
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
      toast.success('Thanks — feedback received.')
      reset()
      onOpenChange(false)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Could not send feedback')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Send feedback</DialogTitle>
          <DialogDescription>
            Bugs, ideas, praise, or questions — all go to the same inbox. We read every one.
          </DialogDescription>
        </DialogHeader>

        <div className="grid grid-cols-4 gap-2">
          {KINDS.map(({ kind: k, label, icon: Icon }) => (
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
              {label}
            </button>
          ))}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="feedback-text" className="text-xs uppercase tracking-wide text-muted-foreground">
            Your message
          </Label>
          <Textarea
            id="feedback-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={MAX_TEXT}
            rows={5}
            placeholder="What happened, what you expected, what would help…"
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
            Reply-to email <span className="font-normal normal-case">(optional, auto-filled)</span>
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

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={submitting}>
            Cancel
          </Button>
          <Button onClick={submit} disabled={submitting || !text.trim()}>
            {submitting ? 'Sending…' : 'Send feedback'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
