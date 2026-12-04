import { useCallback, useEffect, useRef, useState } from 'react'
import type { FC } from 'react'
import { CheckCircle2, XCircle, RefreshCw, Loader2 } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import { Button } from '@/components/ui/button'


interface Integration { id: string; name: string; purpose: string; configured: boolean; detail?: string; env: string[] }
interface CrmStatus {
    configured: boolean; interval_minutes: number; module: string; linked_clients: number
    last_run?: { time: string; ok: boolean; trigger: string; error?: string | null; stats?: Record<string, any> } | null
}

/** Which integrations are configured on the server (never their secrets),
 *  plus Zoho CRM sync status with a button to run it now. */
const IntegrationsTab: FC<{ onSave: (m: string) => void; onError: (m: string) => void }> = ({ onSave, onError }) => {
    const errRef = useRef(onError)
    errRef.current = onError
    const [items, setItems] = useState<Integration[]>([])
    const [note, setNote] = useState('')
    const [crm, setCrm] = useState<CrmStatus | null>(null)
    const [loading, setLoading] = useState(true)
    const [syncing, setSyncing] = useState(false)

    const load = useCallback(async () => {
        setLoading(true)
        const [i, c] = await Promise.all([
            apiFetch('/api/v1/settings/integrations').catch((e) => { errRef.current(e?.message || 'Could not load integrations'); return null }),
            apiFetch('/api/v1/clients/crm-sync/status').catch(() => null),
        ])
        setItems(i?.items || []); setNote(i?.note || ''); setCrm(c); setLoading(false)
    }, [])
    useEffect(() => { load() }, [load])

    const sync = async () => {
        setSyncing(true)
        try {
            const s = await apiFetch('/api/v1/clients/crm-sync', { method: 'POST' })
            onSave(`CRM sync finished: ${s.fetched} records read, ${s.matched} matched, ${s.updated} updated`)
        } catch (e: any) { onError(e?.message || 'CRM sync failed') } finally { setSyncing(false); load() }
    }

    if (loading) return <p className="text-sm text-[#57534E] flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading</p>
    const run = crm?.last_run
    return (
        <div className="space-y-6">
            <div>
                <h3 className="text-h3 text-[#1C1917]">Integrations</h3>
                {note && <p className="text-xs text-[#57534E] mt-1">{note}</p>}
            </div>
            <div className="grid md:grid-cols-2 gap-3">
                {items.map((it) => (
                    <div key={it.id} className="border border-[#E7E3DC] rounded-lg p-4">
                        <div className="flex items-center justify-between">
                            <span className="font-medium text-sm text-[#1C1917]">{it.name}</span>
                            {it.configured
                                ? <span className="text-xs text-[#047857] flex items-center gap-1"><CheckCircle2 size={13} /> Configured</span>
                                : <span className="text-xs text-[#6B6560] flex items-center gap-1"><XCircle size={13} /> Not configured</span>}
                        </div>
                        <p className="text-xs text-[#57534E] mt-1">{it.purpose}{it.detail ? ` (${it.detail})` : ''}</p>
                        {!it.configured && <p className="text-[11px] text-[#6B6560] mt-1">{it.env.join(', ')}</p>}
                    </div>
                ))}
            </div>

            <div className="border border-[#E7E3DC] rounded-lg p-4 space-y-2">
                <div className="flex items-center justify-between">
                    <h4 className="font-medium text-sm text-[#1C1917]">Zoho CRM sync</h4>
                    <Button onClick={sync} disabled={syncing || !crm?.configured} className="text-xs flex items-center gap-1.5 disabled:opacity-50" variant="outline">
                        {syncing ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Sync now
                    </Button>
                </div>
                {!crm ? <p className="text-xs text-[#57534E]">Status unavailable.</p> : (
                    <div className="text-xs text-[#57534E] space-y-1">
                        <p>{crm.configured ? (crm.interval_minutes > 0 ? `Runs every ${crm.interval_minutes} minutes from the ${crm.module} module.` : `Manual only. Automatic sync is off, use Sync now to pull from the ${crm.module} module.`) : 'Not configured. Set the Zoho CRM variables in the server .env file.'}</p>
                        <p>{crm.linked_clients} clients linked to a CRM account.</p>
                        {run ? (
                            <p className={run.ok ? 'text-[#047857]' : 'text-[#B91C1C]'}>
                                Last run {new Date(run.time).toLocaleString()} ({run.trigger}): {run.ok
                                    ? `${run.stats?.fetched ?? 0} read, ${run.stats?.matched ?? 0} matched, ${run.stats?.updated ?? 0} updated`
                                    : `failed, ${run.error || 'unknown error'}`}
                            </p>
                        ) : <p>No sync has run yet.</p>}
                    </div>
                )}
            </div>
        </div>
    )
}

export default IntegrationsTab
