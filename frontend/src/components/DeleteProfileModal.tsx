import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { Profile } from '../types'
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

type Props = {
  profile: Profile
  onClose: () => void
  onExport: () => void
}

export default function DeleteProfileModal({ profile, onClose, onExport }: Props) {
  const [confirmInput, setConfirmInput] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const nav = useNavigate()

  const matches = confirmInput === profile.name

  const handleDelete = async () => {
    if (!matches || deleting) return
    setDeleting(true)
    setError(null)
    try {
      const res = await fetch(`/api/profiles/${profile.id}`, {
        method: 'DELETE',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm_name: confirmInput }),
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body?.detail ?? `HTTP ${res.status}`)
      }
      toast.success('Profile deleted')
      nav('/', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Delete failed')
      setDeleting(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !deleting && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Delete this profile?</DialogTitle>
          <DialogDescription className="pt-2">
            This permanently removes everything associated with <strong className="text-foreground">{profile.name}</strong>:
          </DialogDescription>
        </DialogHeader>

        <ul className="text-sm text-muted-foreground list-disc list-inside space-y-0.5">
          <li>Career Base and full career history</li>
          <li>Master CVs and tailored CV drafts</li>
          <li>Jobs, assessments, and interview prep</li>
          <li>Achievements, positioning, and LinkedIn doc</li>
          <li>Personality results and custom prompts</li>
          <li>All generated PDFs</li>
        </ul>

        <p className="text-sm text-muted-foreground">
          This cannot be undone.{' '}
          <button onClick={onExport} className="underline text-foreground hover:opacity-80">
            Download a copy first
          </button>
          {' '}if you want to keep your data.
        </p>

        <div className="space-y-1.5">
          <Label htmlFor="confirm-name" className="text-sm text-muted-foreground">
            To confirm, type your profile name: <strong className="text-foreground">{profile.name}</strong>
          </Label>
          <Input
            id="confirm-name"
            value={confirmInput}
            onChange={(e) => setConfirmInput(e.target.value)}
            placeholder={profile.name}
            autoFocus
          />
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={deleting}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={handleDelete}
            disabled={!matches || deleting}
          >
            {deleting ? 'Deleting…' : 'Delete profile'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
