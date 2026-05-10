import { useEffect, useState } from 'react'
import { api } from '../../api'
import { useToast } from '../../components/Toast'

type AdminProfile = {
  id: string
  name: string
  avatar: string
  is_admin: boolean
  subscription_status: string
  created_at: string
}

export default function AdminProfiles() {
  const [profiles, setProfiles] = useState<AdminProfile[]>([])
  const [loading, setLoading] = useState(true)
  const { showToast } = useToast()

  useEffect(() => {
    api.get<AdminProfile[]>('/admin/profiles').then(setProfiles).finally(() => setLoading(false))
  }, [])

  const patch = async (id: string, body: Partial<{ is_admin: boolean; subscription_status: string }>) => {
    try {
      const updated = await api.patch<AdminProfile>(`/admin/profiles/${id}`, body)
      setProfiles((prev) => prev.map((p) => (p.id === id ? updated : p)))
      showToast('Updated')
    } catch (e) {
      showToast(e instanceof Error ? e.message : 'Update failed')
    }
  }

  if (loading) return <div className="text-neutral-500 text-sm">Loading…</div>

  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-xs text-neutral-500 border-b border-neutral-200">
          <th className="pb-2 font-medium">Profile</th>
          <th className="pb-2 font-medium">Created</th>
          <th className="pb-2 font-medium">Subscription</th>
          <th className="pb-2 font-medium">Admin</th>
        </tr>
      </thead>
      <tbody>
        {profiles.map((p) => (
          <tr key={p.id} className="border-b border-neutral-100">
            <td className="py-2">
              <span className="mr-2">{p.avatar || '👤'}</span>
              <span className="font-medium">{p.name}</span>
            </td>
            <td className="py-2 text-neutral-500">{new Date(p.created_at).toLocaleDateString()}</td>
            <td className="py-2">
              <select
                value={p.subscription_status}
                onChange={(e) => patch(p.id, { subscription_status: e.target.value })}
                className="border border-neutral-300 rounded px-2 py-0.5 text-xs bg-white"
              >
                <option value="active">active</option>
                <option value="inactive">inactive</option>
              </select>
            </td>
            <td className="py-2">
              <input
                type="checkbox"
                checked={p.is_admin}
                onChange={(e) => patch(p.id, { is_admin: e.target.checked })}
                className="cursor-pointer"
              />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
