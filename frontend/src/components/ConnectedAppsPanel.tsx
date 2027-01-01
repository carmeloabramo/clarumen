import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, Copy } from 'lucide-react'
import { toast } from 'sonner'
import { api, BASE } from '../api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { formatDate } from '@/lib/formatDate'

/** Settings -> Connected apps (MCP, Phase 0). Personal access tokens that let
 * Claude, ChatGPT or the user's own agents read and add to their Clarumen
 * data. Shown only to accounts an admin gave MCP access, or that still hold
 * tokens from when they had it. */

export type ConnectedToken = {
  id: string
  name: string
  token_prefix: string
  scopes: string[]
  created_at: string
  last_used_at: string | null
}

/** An app connected through the consent screen (OAuth). */
export type OAuthApp = {
  id: string
  app_name: string
  verified: boolean
  scopes: string[]
  created_at: string
  last_used_at: string | null
}

export type ConnectedApps = {
  available: boolean
  scopes: string[]
  tokens: ConnectedToken[]
  oauth_apps: OAuthApp[]
  mcp_endpoint?: string | null
}

type Created = ConnectedToken & { token: string }

/** The MCP endpoint. An install whose connector has its own public address
 * (API_BASE_URL) sends it; otherwise it sits at the API origin, beside /api,
 * and BASE may be relative, so resolve it against the page origin. */
export function mcpEndpoint(configured?: string | null): string {
  if (configured) return configured
  const apiRoot = BASE.replace(/\/api\/?$/, '')
  return new URL(`${apiRoot}/mcp`, window.location.origin).toString()
}

export function useConnectedApps() {
  const [data, setData] = useState<ConnectedApps | null>(null)
  const reload = useCallback(async () => {
    try {
      setData(await api.get<ConnectedApps>('/connected-apps'))
    } catch {
      setData(null)
    }
  }, [])
  useEffect(() => {
    void reload()
  }, [reload])
  return { data, reload }
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const { t } = useTranslation()
  const [done, setDone] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setDone(true)
      setTimeout(() => setDone(false), 1500)
    } catch {
      toast.error(t('common.error'))
    }
  }
  return (
    <Button type="button" variant="outline" size="sm" onClick={copy} aria-label={label} className="shrink-0">
      {done ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
    </Button>
  )
}

export default function ConnectedAppsPanel({
  data,
  reload,
}: {
  data: ConnectedApps
  reload: () => Promise<void>
}) {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [created, setCreated] = useState<Created | null>(null)
  const endpoint = mcpEndpoint(data.mcp_endpoint)

  const create = async () => {
    if (!name.trim()) return
    setBusy(true)
    try {
      const row = await api.post<Created>('/connected-apps/tokens', { name: name.trim() })
      setCreated(row)
      setName('')
      await reload()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const revoke = async (id: string) => {
    setBusy(true)
    try {
      await api.delete(`/connected-apps/tokens/${id}`)
      if (created?.id === id) setCreated(null)
      await reload()
      toast.success(t('settingsConnectedApps.revoked'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const disconnect = async (id: string) => {
    setBusy(true)
    try {
      await api.delete(`/oauth/apps/${id}`)
      await reload()
      toast.success(t('settingsConnectedApps.disconnected'))
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('common.error'))
    } finally {
      setBusy(false)
    }
  }

  const cliCommand = created
    ? `claude mcp add --transport http clarumen ${endpoint} --header "Authorization: Bearer ${created.token}"`
    : ''

  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground leading-relaxed">{t('settingsConnectedApps.intro')}</p>

      {!data.available && (
        <p className="text-sm text-muted-foreground rounded-md border border-hairline bg-muted/40 px-4 py-3">
          {t('settingsConnectedApps.switchedOff')}
        </p>
      )}

      <div className="space-y-1.5">
        <Label className="text-xs uppercase tracking-wide text-muted-foreground">
          {t('settingsConnectedApps.serverAddress')}
        </Label>
        <div className="flex items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded-md border border-hairline bg-card px-3 py-2 text-sm">
            {endpoint}
          </code>
          <CopyButton value={endpoint} label={t('settingsConnectedApps.copyAddress')} />
        </div>
      </div>

      {created && (
        <div className="space-y-3 rounded-md border border-primary/40 bg-primary/5 p-4" role="status">
          <p className="text-sm font-medium text-foreground">{t('settingsConnectedApps.createdTitle')}</p>
          <p className="text-sm text-muted-foreground">{t('settingsConnectedApps.createdBody')}</p>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-md border border-hairline bg-card px-3 py-2 text-sm">
              {created.token}
            </code>
            <CopyButton value={created.token} label={t('settingsConnectedApps.copyToken')} />
          </div>
          <p className="text-xs text-muted-foreground">{t('settingsConnectedApps.claudeCodeHint')}</p>
          <div className="flex items-start gap-2">
            <code className="min-w-0 flex-1 break-all rounded-md border border-hairline bg-card px-3 py-2 text-xs">
              {cliCommand}
            </code>
            <CopyButton value={cliCommand} label={t('settingsConnectedApps.copyCommand')} />
          </div>
          <Button variant="ghost" size="sm" onClick={() => setCreated(null)}>
            {t('settingsConnectedApps.done')}
          </Button>
        </div>
      )}

      {data.oauth_apps.length > 0 && (
        <div className="space-y-2">
          {data.oauth_apps.map((a) => (
            <div
              key={a.id}
              className="flex items-start justify-between gap-4 rounded-md border border-hairline bg-card px-4 py-3"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium text-foreground truncate">{a.app_name}</p>
                  {!a.verified && (
                    <Badge variant="outline">{t('settingsConnectedApps.unverified')}</Badge>
                  )}
                  {a.scopes.includes('jobs:write') && (
                    <Badge variant="secondary">{t('settingsConnectedApps.canAddJobs')}</Badge>
                  )}
                  {a.scopes.includes('profile:write') && (
                    <Badge variant="secondary">{t('settingsConnectedApps.canSaveNotes')}</Badge>
                  )}
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  {t('settingsConnectedApps.connectedOn', { date: formatDate(a.created_at) })}
                  {' · '}
                  {a.last_used_at
                    ? t('settingsConnectedApps.lastUsed', { date: formatDate(a.last_used_at) })
                    : t('settingsConnectedApps.neverUsed')}
                </p>
              </div>
              <Button variant="outline" size="sm" disabled={busy} onClick={() => disconnect(a.id)} className="shrink-0">
                {t('settingsConnectedApps.disconnect')}
              </Button>
            </div>
          ))}
        </div>
      )}

      {data.tokens.length > 0 && (
        <div className="space-y-2">
          {data.tokens.map((tok) => (
            <div
              key={tok.id}
              className="flex items-start justify-between gap-4 rounded-md border border-hairline bg-card px-4 py-3"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium text-foreground truncate">{tok.name}</p>
                  <span className="font-mono text-xs text-muted-foreground">{tok.token_prefix}…</span>
                  {tok.scopes.includes('jobs:write') && (
                    <Badge variant="secondary">{t('settingsConnectedApps.canAddJobs')}</Badge>
                  )}
                  {tok.scopes.includes('profile:write') && (
                    <Badge variant="secondary">{t('settingsConnectedApps.canSaveNotes')}</Badge>
                  )}
                </div>
                <p className="text-xs text-muted-foreground mt-1">
                  {t('settingsConnectedApps.createdOn', { date: formatDate(tok.created_at) })}
                  {' · '}
                  {tok.last_used_at
                    ? t('settingsConnectedApps.lastUsed', { date: formatDate(tok.last_used_at) })
                    : t('settingsConnectedApps.neverUsed')}
                </p>
              </div>
              <Button variant="outline" size="sm" disabled={busy} onClick={() => revoke(tok.id)} className="shrink-0">
                {t('settingsConnectedApps.revoke')}
              </Button>
            </div>
          ))}
        </div>
      )}

      {data.available && (
        <div className="space-y-1.5">
          <Label htmlFor="mcp-token-name">{t('settingsConnectedApps.newTokenLabel')}</Label>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input
              id="mcp-token-name"
              value={name}
              maxLength={80}
              placeholder={t('settingsConnectedApps.newTokenPlaceholder')}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void create()
              }}
            />
            <Button onClick={create} disabled={busy || !name.trim()} className="shrink-0">
              {t('settingsConnectedApps.create')}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">{t('settingsConnectedApps.allowanceNote')}</p>
        </div>
      )}
    </div>
  )
}
