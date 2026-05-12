import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api'
import DeleteProfileModal from '../components/DeleteProfileModal'
import { Profile } from '../types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'

export default function Settings() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [name, setName] = useState('')
  const [avatar, setAvatar] = useState('')
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)
  const [deleteModal, setDeleteModal] = useState(false)

  useEffect(() => {
    api.get<Profile>('/profiles/me').then((p) => {
      setProfile(p)
      setName(p.name)
      setAvatar(p.avatar)
      setLoading(false)
    })
  }, [])

  const save = async () => {
    if (!profile) return
    setError(null)
    try {
      await api.patch<Profile>(`/profiles/${profile.id}`, { name, avatar })
      setSaved(true)
      setTimeout(() => setSaved(false), 2500)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Save failed')
    }
  }

  const exportData = async () => {
    if (!profile) return
    setExporting(true)
    try {
      const res = await fetch(`/api/profiles/${profile.id}/export`, { credentials: 'same-origin' })
      if (!res.ok) throw new Error(`Export failed: HTTP ${res.status}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const cd = res.headers.get('content-disposition') ?? ''
      const match = cd.match(/filename="?([^"]+)"?/)
      a.download = match?.[1] ?? 'export.json'
      a.href = url
      a.click()
      URL.revokeObjectURL(url)
      toast.success('Downloaded')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setExporting(false)
    }
  }

  if (loading) {
    return (
      <div className="p-6 max-w-lg mx-auto space-y-5">
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    )
  }

  return (
    <div className="p-6 max-w-lg mx-auto">
      <h1 className="text-xl font-semibold mb-6 text-foreground">Profile settings</h1>

      <div className="space-y-5">
        <div className="space-y-1.5">
          <Label htmlFor="name" className="text-xs uppercase tracking-wide text-muted-foreground">
            Name
          </Label>
          <Input
            id="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="avatar" className="text-xs uppercase tracking-wide text-muted-foreground">
            Avatar
          </Label>
          <Input
            id="avatar"
            value={avatar}
            onChange={(e) => setAvatar(e.target.value)}
            maxLength={8}
            placeholder="emoji or initials"
            className="w-40"
          />
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <Button onClick={save}>
          {saved ? 'Saved' : 'Save changes'}
        </Button>
      </div>

      <Separator className="my-10" />

      <div className="space-y-6">
        <h2 className="text-sm font-medium text-muted-foreground uppercase tracking-wide">Danger zone</h2>

        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-foreground">Export your data</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              Download a full copy of your career base, CVs, jobs, and strategy as JSON.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={exportData} disabled={exporting} className="shrink-0">
            {exporting ? 'Downloading…' : 'Download a copy'}
          </Button>
        </div>

        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-foreground">Delete this profile</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              Permanently removes all career data, CVs, jobs, and generated files. Cannot be undone.
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setDeleteModal(true)}
            className="shrink-0 border-destructive/30 text-destructive hover:bg-destructive/10 hover:text-destructive"
          >
            Delete profile…
          </Button>
        </div>
      </div>

      {deleteModal && profile && (
        <DeleteProfileModal
          profile={profile}
          onClose={() => setDeleteModal(false)}
          onExport={exportData}
        />
      )}
    </div>
  )
}
