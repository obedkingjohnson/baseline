import { useCallback, useEffect, useState } from 'react'
import { Loader2, X } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import { Button } from '@/components/ui/button'


interface ConsentItem { purpose: string; title: string; basis: string; granted: boolean; updated_at: string | null }
interface HistoryItem { purpose: string; granted: boolean; source: string; time: string }
type Target = { id: string; email: string; full_name?: string | null }

/** Admin view of one user's privacy choices. An admin can record a
 *  withdrawal the person sent by email, phone or letter. Admins cannot give
 *  consent on someone's behalf, so there is no "grant" button here, and the
 *  server refuses it as well. */
export default function UserConsentsModal({ user, onClose, onSaved, onError }: {
    user: Target | null; onClose: () => void; onSaved: (m: string) => void; onError: (m: string) => void
}) {
    const [items, setItems] = useState<ConsentItem[]>([])
    const [history, setHistory] = useState<HistoryItem[]>([])
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState<string | null>(null)

    const load = useCallback(async () => {
        if (!user) return
        setLoading(true)
        try {
            const d = await apiFetch(`/api/v1/users/${user.id}/consents`)
            setItems(d.items || []); setHistory(d.history || [])
        } catch (e: any) { onError(e?.message || 'Could not load privacy choices.') } finally { setLoading(false) }
    }, [user, onError])
    useEffect(() => { load() }, [load])

    if (!user) return null
    const name = user.full_name || user.email

    const withdraw = async (item: ConsentItem) => {
        if (!window.confirm(`Record that ${name} has withdrawn consent for "${item.title}"? Use this only when they asked outside the app.`)) return
        setSaving(item.purpose)
        try {
            await apiFetch(`/api/v1/users/${user.id}/consents`, {
                method: 'POST', body: JSON.stringify({ purpose: item.purpose, granted: false }),
            })
            onSaved(`Withdrawal recorded for ${name}: ${item.title}`)
            await load()
        } catch (e: any) { onError(e?.message || 'Could not record the withdrawal.') } finally { setSaving(null) }
    }

    return (
        <div className="fixed inset-0 z-[500] flex items-center justify-center bg-black/40" role="dialog" aria-label="Privacy choices">
            <div className="bg-white rounded-lg shadow-xl w-full max-w-[600px] p-6 space-y-4">
                <div className="flex items-center justify-between">
                    <h3 className="text-lg font-semibold text-[#1E293B]">Privacy choices for {name}</h3>
                    <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9]"><X size={18} /></button>
                </div>
                <p className="text-xs text-[#64748B]">Record a withdrawal the person sent you outside the app. Only the person can give consent, from their own Settings page.</p>
                {loading ? <Loader2 size={18} className="animate-spin text-[#64748B]" /> : (
                    <ul className="divide-y divide-[#F1F5F9]">
                        {items.map((it) => (
                            <li key={it.purpose} className="flex items-center justify-between py-2">
                                <div>
                                    <div className="text-sm font-medium text-[#1E293B]">{it.title}</div>
                                    <div className="text-xs text-[#64748B]">{it.granted ? 'Given' : 'Not given or withdrawn'}</div>
                                </div>
                                {it.granted && (
                                    <Button onClick={() => withdraw(it)} disabled={saving === it.purpose}
                                            className="text-xs disabled:opacity-50" variant="outline">Record withdrawal</Button>
                                )}
                            </li>
                        ))}
                    </ul>
                )}
                {history.length > 0 && (
                    <div>
                        <h4 className="text-xs font-semibold text-[#64748B] uppercase mb-1">History</h4>
                        <ul className="text-xs text-[#475569] space-y-0.5 max-h-40 overflow-auto">
                            {history.map((h, i) => (
                                <li key={i}>{new Date(h.time).toLocaleString()}: {h.purpose} {h.granted ? 'given' : 'withdrawn'} ({h.source})</li>
                            ))}
                        </ul>
                    </div>
                )}
            </div>
        </div>
    )
}
