import { useCallback, useEffect, useState } from 'react'
import type { FC } from 'react'
import { apiFetch } from '@/utils/api'

interface ConsentItem {
  purpose: string
  title: string
  basis: 'consent' | 'legitimate_interest'
  description: string
  granted: boolean
  explicit: boolean
  updated_at: string | null
}
interface HistoryItem { purpose: string; granted: boolean; source: string; time: string; policy_version: string }

const BASIS: Record<string, string> = {
  consent: 'Only with your consent',
  legitimate_interest: 'Needed to run the service; you can object',
}

/** Privacy choices (GDPR Art. 7): every change is recorded and can be withdrawn at any time. */
const PrivacyConsents: FC<{ onError?: (m: string) => void }> = ({ onError }) => {
  const [items, setItems] = useState<ConsentItem[]>([])
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const d = await apiFetch('/api/v1/users/me/consents')
      setItems(d.items || []); setHistory(d.history || [])
    } catch (e: any) {
      onError?.(e.message || 'Could not load your privacy choices.')
    } finally {
      setLoading(false)
    }
  }, [onError])
  useEffect(() => { load() }, [load])

  const toggle = async (item: ConsentItem) => {
    setSaving(item.purpose)
    try {
      if (item.granted) {
        await apiFetch(`/api/v1/users/me/consents/${encodeURIComponent(item.purpose)}`, { method: 'DELETE' })
      } else {
        await apiFetch('/api/v1/users/me/consents', { method: 'POST', body: JSON.stringify({ purpose: item.purpose, granted: true }) })
      }
      await load()
    } catch (e: any) {
      onError?.(e.message || 'Could not save your choice.')
    } finally {
      setSaving(null)
    }
  }

  if (loading) return <p className="text-sm text-[#64748B]" role="status">Loading privacy choices...</p>

  const title = (p: string) => items.find((i) => i.purpose === p)?.title || p
  return (
    <section aria-label="Privacy choices" className="space-y-4">
      <ul className="divide-y divide-[#F1F5F9]">
        {items.map((it) => (
          <li key={it.purpose} className="py-3 flex items-start justify-between gap-4">
            <div>
              <p className="font-medium text-[#1E293B]">{it.title}</p>
              <p className="text-sm text-[#64748B]">{it.description}</p>
              <p className="text-xs text-[#94A3B8] mt-1">{BASIS[it.basis]}{it.updated_at ? `. Last changed ${new Date(it.updated_at).toLocaleString()}` : ''}</p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={it.granted}
              aria-label={it.title}
              disabled={saving === it.purpose}
              onClick={() => toggle(it)}
              className={`shrink-0 w-11 h-6 rounded-full relative transition-colors ${it.granted ? 'bg-[#0D9488]' : 'bg-[#CBD5E1]'}`}
            >
              <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-all ${it.granted ? 'left-5' : 'left-0.5'}`} />
            </button>
          </li>
        ))}
      </ul>
      {history.length > 0 && (
        <details>
          <summary className="text-sm text-[#0F766E] cursor-pointer">History of your choices ({history.length})</summary>
          <ul className="mt-2 text-xs text-[#475569] space-y-1">
            {history.map((h, i) => (
              <li key={i}>{new Date(h.time).toLocaleString()}: {title(h.purpose)} {h.granted ? 'allowed' : 'withdrawn'}{h.source === 'admin' ? ' (recorded by an administrator)' : ''}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

export default PrivacyConsents
