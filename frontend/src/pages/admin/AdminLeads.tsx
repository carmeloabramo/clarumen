import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { AccessRequestOut, LeadSegment, leadApi } from '../../api'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { formatDate } from '@/lib/formatDate'

// Admin pages are internal + English-only (same convention as AdminInvites).
type Filter = 'all' | LeadSegment

const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'coach', label: 'Coaches' },
  { key: 'company', label: 'Companies' },
  { key: 'contact', label: 'Contact' },
  { key: 'waitlist', label: 'Waitlist' },
]

const SEGMENT_LABEL: Record<LeadSegment, string> = {
  coach: 'Coach',
  company: 'Company',
  contact: 'Contact',
  waitlist: 'Waitlist',
}

export default function AdminLeads() {
  const [leads, setLeads] = useState<AccessRequestOut[]>([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<Filter>('all')

  const load = async (f: Filter) => {
    setLoading(true)
    try {
      const data = await leadApi.list(f === 'all' ? undefined : f)
      setLeads(data)
    } catch {
      toast.error('Failed to load access requests')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load(filter)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter])

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h2 className="text-sm font-semibold text-foreground">Access requests</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          Inbound leads from the <code>/for-coaches</code> and <code>/for-companies</code> pages,
          the <code>/contact</code> form, and the homepage waitlist. Follow up by email (the
          submitter's address is shown).
        </p>
      </div>

      <div className="flex items-center gap-2">
        {FILTERS.map((f) => (
          <Button
            key={f.key}
            size="sm"
            variant={filter === f.key ? 'secondary' : 'ghost'}
            className="h-8 text-xs"
            onClick={() => setFilter(f.key)}
          >
            {f.label}
          </Button>
        ))}
      </div>

      {loading ? (
        <div className="space-y-2">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : leads.length === 0 ? (
        <p className="text-sm text-muted-foreground">No access requests yet.</p>
      ) : (
        <div className="rounded-md border border-border overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-muted/40">
                <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Name</th>
                <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Email</th>
                <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Segment</th>
                <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">Message</th>
                <th className="px-3 py-2 text-left text-xs text-muted-foreground font-medium">When</th>
              </tr>
            </thead>
            <tbody>
              {leads.map((l) => (
                <tr key={l.id} className="border-b border-border last:border-0 align-top">
                  <td className="px-3 py-2 text-xs text-foreground">{l.name || '—'}</td>
                  <td className="px-3 py-2 text-xs">
                    <a href={`mailto:${l.email}`} className="text-primary hover:underline">
                      {l.email}
                    </a>
                  </td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">
                    {SEGMENT_LABEL[l.segment]}
                  </td>
                  <td className="px-3 py-2 text-xs text-foreground/80 max-w-[24ch]">
                    {l.message || '—'}
                  </td>
                  <td className="px-3 py-2 text-xs text-muted-foreground tabular-nums whitespace-nowrap">
                    {formatDate(l.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
