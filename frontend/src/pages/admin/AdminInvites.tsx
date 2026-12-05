import { useEffect, useRef, useState } from 'react'
import { Check, Copy, Link as LinkIcon, Ticket } from 'lucide-react'
import { toast } from 'sonner'
import { ApiError, InviteCodeOut, InviteListResponse, inviteApi } from '../../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Checkbox } from '@/components/ui/checkbox'
import { formatDate } from '@/lib/formatDate'

// Derive display status from the invite code fields.
type InviteStatus = 'Active' | 'Revoked' | 'Expired' | 'Exhausted'

function deriveStatus(c: InviteCodeOut): InviteStatus {
  if (c.revoked_at) return 'Revoked'
  if (c.expires_at && new Date(c.expires_at) < new Date()) return 'Expired'
  if (c.uses >= c.max_uses) return 'Exhausted'
  return 'Active'
}

const STATUS_COLOUR: Record<InviteStatus, string> = {
  Active: 'text-primary',
  Revoked: 'text-muted-foreground line-through',
  Expired: 'text-muted-foreground',
  Exhausted: 'text-muted-foreground',
}

type MintResult = {
  code: string
  signup_url: string
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(text)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 2000)
  }
  return (
    <button
      type="button"
      onClick={copy}
      className="inline-flex items-center gap-1 text-xs text-primary hover:underline underline-offset-2"
      aria-label="Copy to clipboard"
    >
      {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
      {copied ? 'Copied' : 'Copy'}
    </button>
  )
}

export default function AdminInvites() {
  // Gate toggle state
  const [invitesRequired, setInvitesRequired] = useState(false)
  const [codes, setCodes] = useState<InviteCodeOut[]>([])
  const [loading, setLoading] = useState(true)
  const [togglingGate, setTogglingGate] = useState(false)

  // Signup cap (0 = no cap) and how many accounts count against it
  const [signupCap, setSignupCap] = useState(0)
  const [signedUp, setSignedUp] = useState(0)
  const [capDraft, setCapDraft] = useState('0')
  const [savingCap, setSavingCap] = useState(false)

  // Mint form state
  const [mintLabel, setMintLabel] = useState('')
  const [mintMaxUses, setMintMaxUses] = useState('1')
  const [mintExpiresAt, setMintExpiresAt] = useState('')
  // Off by default: beta testers get the free-tier allowance; full access is
  // for complimentary accounts only.
  const [mintFullAccess, setMintFullAccess] = useState(false)
  const [minting, setMinting] = useState(false)
  const [mintResult, setMintResult] = useState<MintResult | null>(null)

  // Revoke confirm state: id of the code being confirmed
  const [revokeConfirm, setRevokeConfirm] = useState<string | null>(null)
  const [revoking, setRevoking] = useState<string | null>(null)

  const mintLabelRef = useRef<HTMLInputElement>(null)

  const applyList = (data: InviteListResponse) => {
    setInvitesRequired(data.invites_required)
    setSignupCap(data.signup_cap)
    setCapDraft(String(data.signup_cap))
    setSignedUp(data.signed_up)
    setCodes(data.codes)
  }

  const load = async () => {
    try {
      const data = await inviteApi.list()
      applyList(data)
    } catch {
      toast.error('Failed to load invite settings')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [])

  const toggleGate = async (checked: boolean) => {
    setTogglingGate(true)
    try {
      const data = await inviteApi.updateSettings(checked)
      applyList(data)
      toast.success(checked ? 'Invite gate enabled' : 'Invite gate disabled')
    } catch (e) {
      if (e instanceof ApiError && e.status === 403 && e.message === 'reauth_required') {
        toast.error('For your security, sign in again, then retry.')
      } else {
        toast.error(e instanceof Error ? e.message : 'Failed to update setting')
      }
    } finally {
      setTogglingGate(false)
    }
  }

  const saveCap = async (ev: React.FormEvent) => {
    ev.preventDefault()
    const parsed = parseInt(capDraft, 10)
    const cap = isNaN(parsed) || parsed < 0 ? 0 : parsed
    setSavingCap(true)
    try {
      const data = await inviteApi.updateSettings(invitesRequired, cap)
      applyList(data)
      toast.success(cap === 0 ? 'Signup cap removed' : `Signups capped at ${cap}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Failed to update the cap')
    } finally {
      setSavingCap(false)
    }
  }

  const mint = async (ev: React.FormEvent) => {
    ev.preventDefault()
    setMinting(true)
    setMintResult(null)
    try {
      const maxUses = parseInt(mintMaxUses, 10)
      const res = await inviteApi.mint({
        label: mintLabel.trim(),
        max_uses: isNaN(maxUses) || maxUses < 1 ? 1 : maxUses,
        expires_at: mintExpiresAt ? mintExpiresAt : null,
        grants_full_access: mintFullAccess,
      })
      setMintResult({ code: res.code, signup_url: res.signup_url })
      setCodes((prev) => [res.invite, ...prev])
      // Reset form
      setMintLabel('')
      setMintMaxUses('1')
      setMintExpiresAt('')
      setMintFullAccess(false)
      toast.success('Invite code created')
    } catch (e) {
      if (e instanceof ApiError && e.status === 403 && e.message === 'reauth_required') {
        toast.error('For your security, sign in again, then retry.')
      } else {
        toast.error(e instanceof Error ? e.message : 'Failed to create invite code')
      }
    } finally {
      setMinting(false)
    }
  }

  const revoke = async (id: string) => {
    setRevoking(id)
    try {
      await inviteApi.revoke(id)
      setCodes((prev) =>
        prev.map((c) => (c.id === id ? { ...c, revoked_at: new Date().toISOString() } : c))
      )
      toast.success('Invite code revoked')
    } catch (e) {
      if (e instanceof ApiError && e.status === 403 && e.message === 'reauth_required') {
        toast.error('For your security, sign in again, then retry.')
      } else {
        toast.error(e instanceof Error ? e.message : 'Failed to revoke')
      }
    } finally {
      setRevoking(null)
      setRevokeConfirm(null)
    }
  }

  if (loading) {
    return (
      <div className="max-w-2xl space-y-4">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-48 w-full" />
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-32 w-full" />
      </div>
    )
  }

  return (
    <div className="max-w-2xl space-y-8">
      {/* Section 1: Gate toggle */}
      <div>
        <h2 className="text-sm font-semibold text-foreground mb-4">Signup gate</h2>
        <div className="flex items-center gap-3">
          <Switch
            id="invite-gate"
            checked={invitesRequired}
            onCheckedChange={toggleGate}
            disabled={togglingGate}
          />
          <Label htmlFor="invite-gate" className="text-sm cursor-pointer">
            Require an invite code for new accounts
          </Label>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          When on, new signups are blocked unless they supply a valid, unused invite code. Existing accounts and logins are never affected.
        </p>

        <form onSubmit={saveCap} className="mt-6 space-y-1.5">
          <Label htmlFor="signup-cap" className="text-xs text-muted-foreground">
            Maximum accounts (0 = no cap)
          </Label>
          <div className="flex items-center gap-3">
            <Input
              id="signup-cap"
              type="number"
              min="0"
              step="1"
              value={capDraft}
              onChange={(e) => setCapDraft(e.target.value)}
              className="w-28"
            />
            <Button type="submit" variant="outline" size="sm" disabled={savingCap}>
              {savingCap ? 'Saving…' : 'Save'}
            </Button>
            <span className="text-sm tabular-nums text-foreground">
              {signupCap > 0 ? `${signedUp} of ${signupCap} used` : `${signedUp} accounts, no cap`}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Once this many accounts have signed in, new signups are refused even with a valid invite code, and their code is not spent. Existing accounts keep signing in. Demo accounts don&apos;t count.
          </p>
        </form>
      </div>

      <Separator />

      {/* Section 2: Mint form */}
      <div>
        <h2 className="text-sm font-semibold text-foreground mb-4">Mint invite code</h2>
        <form onSubmit={mint} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="mint-label" className="text-xs text-muted-foreground">
              Label (internal — not shown to recipient)
            </Label>
            <Input
              ref={mintLabelRef}
              id="mint-label"
              required
              value={mintLabel}
              onChange={(e) => setMintLabel(e.target.value)}
              placeholder="e.g. beta-tester-alice"
              className="max-w-xs"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="mint-max-uses" className="text-xs text-muted-foreground">
              Max uses
            </Label>
            <Input
              id="mint-max-uses"
              type="number"
              min="1"
              step="1"
              value={mintMaxUses}
              onChange={(e) => setMintMaxUses(e.target.value)}
              className="w-24"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="mint-expires-at" className="text-xs text-muted-foreground">
              Expires (optional)
            </Label>
            <Input
              id="mint-expires-at"
              type="date"
              value={mintExpiresAt}
              onChange={(e) => setMintExpiresAt(e.target.value)}
              className="w-44"
            />
          </div>

          <div className="flex items-start gap-2">
            <Checkbox
              id="mint-full-access"
              checked={mintFullAccess}
              onCheckedChange={(v) => setMintFullAccess(v === true)}
              className="mt-0.5"
            />
            <div>
              <Label htmlFor="mint-full-access" className="text-sm cursor-pointer">
                Full access (complimentary)
              </Label>
              <p className="text-xs text-muted-foreground">
                Accounts that sign up with this code get every feature and are never billed. Daily spend limits in Settings still apply. Full-access codes are single-use and expire within 30 days (14 if left blank), and minting one needs a recent sign-in.
              </p>
            </div>
          </div>

          <Button type="submit" disabled={minting}>
            <Ticket className="h-4 w-4 mr-2" />
            {minting ? 'Minting…' : 'Mint code'}
          </Button>
        </form>

        {/* One-time reveal panel */}
        {mintResult && (
          <div className="mt-6 rounded-lg border border-border bg-accent/40 p-4 space-y-3">
            <p className="text-xs font-semibold text-foreground uppercase tracking-wide flex items-center gap-1.5">
              <LinkIcon className="h-3.5 w-3.5" />
              Copy now — this is shown once
            </p>
            <p className="text-xs text-muted-foreground">
              Once you navigate away these values are gone. Copy both to a safe place.
            </p>
            <div className="space-y-2">
              <div>
                <p className="text-xs text-muted-foreground mb-0.5">Code</p>
                <div className="flex items-center gap-2">
                  <code className="text-sm font-mono bg-background px-2 py-1 rounded border border-border select-all">
                    {mintResult.code}
                  </code>
                  <CopyButton text={mintResult.code} />
                </div>
              </div>
              <div>
                <p className="text-xs text-muted-foreground mb-0.5">Signup URL</p>
                <div className="flex items-center gap-2 flex-wrap">
                  <code className="text-xs font-mono bg-background px-2 py-1 rounded border border-border break-all select-all max-w-md">
                    {mintResult.signup_url}
                  </code>
                  <CopyButton text={mintResult.signup_url} />
                </div>
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              className="text-xs text-muted-foreground"
              onClick={() => setMintResult(null)}
            >
              Dismiss
            </Button>
          </div>
        )}
      </div>

      <Separator />

      {/* Section 3: Code list */}
      <div>
        <h2 className="text-sm font-semibold text-foreground mb-4">Invite codes</h2>
        {codes.length === 0 ? (
          <p className="text-sm text-muted-foreground">No invite codes yet.</p>
        ) : (
          <div className="rounded-md border border-border overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/40">
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Label</th>
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Uses</th>
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Access</th>
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Status</th>
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Created</th>
                  <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Expires</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {codes.map((c) => {
                  const status = deriveStatus(c)
                  const isActive = status === 'Active'
                  return (
                    <tr key={c.id} className="border-b border-border last:border-0">
                      <td className="px-3 py-2 font-mono text-xs text-foreground">
                        {c.label}
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground tabular-nums">
                        {c.uses} / {c.max_uses}
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">
                        {c.grants_full_access ? 'Full' : 'Free tier'}
                      </td>
                      <td className="px-3 py-2 text-xs">
                        <span className={STATUS_COLOUR[status]}>{status}</span>
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground tabular-nums">
                        {formatDate(c.created_at)}
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground tabular-nums">
                        {c.expires_at ? formatDate(c.expires_at) : '—'}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {isActive && (
                          revokeConfirm === c.id ? (
                            <span className="inline-flex items-center gap-2">
                              <span className="text-xs text-muted-foreground">Revoke?</span>
                              <Button
                                size="sm"
                                variant="destructive"
                                className="h-6 text-xs px-2"
                                disabled={revoking === c.id}
                                onClick={() => void revoke(c.id)}
                              >
                                {revoking === c.id ? 'Revoking…' : 'Yes'}
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                className="h-6 text-xs px-2"
                                onClick={() => setRevokeConfirm(null)}
                              >
                                Cancel
                              </Button>
                            </span>
                          ) : (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-6 text-xs px-2 text-muted-foreground hover:text-destructive"
                              onClick={() => setRevokeConfirm(c.id)}
                            >
                              Revoke
                            </Button>
                          )
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
