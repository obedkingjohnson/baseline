import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FC, FormEvent } from 'react'
import { CalendarClock, PhoneCall, Layers, Plus, Trash2, Loader2, AlertTriangle, Pencil, Save } from 'lucide-react'
import { apiFetch, apiFetchAll } from '@/utils/api'
import AppSelect from '@/components/AppSelect'
import ConfirmModal from '@/components/ConfirmModal'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DateTimePicker } from '@/components/DateTimePicker'



type Tab = 'maintenance' | 'oncall' | 'groups'

interface Client { id: string; name: string }
interface Asset { id: string; hostname: string; client_id?: string }
interface Window { id: string; client_id: string; asset_id?: string | null; name: string; reason?: string | null; starts_at: string; ends_at: string; active: boolean }
interface Member { name: string; email?: string | null; phone?: string | null }
interface Schedule { id: string; client_id: string; name: string; members: Member[]; rotation_hours: number; starts_at: string; is_active: boolean; current?: { primary: Member | null; backup: Member | null; shift_ends_at: string | null } }
interface Group { client_id: string; asset_id: string; category_key: string; count: number; severity: string; first_seen: string; last_seen: string }

const fmt = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : '')
/** datetime-local value (no zone) to an ISO string with the browser's offset. */
export const localToIso = (v: string) => new Date(v).toISOString()
/** ISO string to a datetime-local value in the browser's zone, for editing. */
export const isoToLocal = (iso: string) => {
    const d = new Date(iso)
    const p = (n: number) => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

const Section: FC<{ title: string; children: React.ReactNode; action?: React.ReactNode; flush?: boolean }> = ({ title, children, action, flush = false }) => (
    <div className={flush ? 'sh-card overflow-hidden' : 'sh-card p-5 space-y-4'}>
        <div className={flush ? 'sh-table-toolbar' : 'flex items-center justify-between'}><h2 className="text-h3 text-[#1C1917]">{title}</h2>{action}</div>
        {children}
    </div>
)

const Operations: FC = () => {
    const { user } = useAuth()
    const canManage = ['PLATFORM_ADMIN', 'CLIENT_ADMIN', 'OPERATOR'].includes(user?.role || '')
    const [tab, setTab] = useState<Tab>('maintenance')
    const [clients, setClients] = useState<Client[]>([])
    const [assets, setAssets] = useState<Asset[]>([])
    const [windows, setWindows] = useState<Window[]>([])
    const [schedules, setSchedules] = useState<Schedule[]>([])
    const [groups, setGroups] = useState<Group[]>([])
    const [includePast, setIncludePast] = useState(false)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState('')

    const clientName = useCallback((id: string) => clients.find((c) => c.id === id)?.name || 'Client', [clients])
    const assetName = useCallback((id?: string | null) => (id ? assets.find((a) => a.id === id)?.hostname || 'Asset' : 'All assets'), [assets])

    const load = useCallback(async () => {
        setLoading(true); setError('')
        try {
            const [c, a, w, s, g] = await Promise.all([
                apiFetchAll('/api/v1/clients/').catch(() => []),
                apiFetchAll('/api/v1/assets/').catch(() => []),
                apiFetch(`/api/v1/alerts/maintenance-windows?include_past=${includePast}`),
                apiFetch('/api/v1/alerts/oncall'),
                apiFetch('/api/v1/alerts/groups'),
            ])
            setClients(c); setAssets(a); setWindows(Array.isArray(w) ? w : []); setSchedules(Array.isArray(s) ? s : []); setGroups(g?.items || [])
        } catch (e: any) {
            setError(e?.message || 'Could not load operations data')
        } finally { setLoading(false) }
    }, [includePast])

    useEffect(() => { load() }, [load])

    const defaultClient = user?.clientId || clients[0]?.id || ''

    // ── maintenance form
    const emptyWindowForm = { client_id: '', asset_id: '', name: '', reason: '', starts_at: '', ends_at: '' }
    const [wf, setWf] = useState(emptyWindowForm)
    const [formError, setFormError] = useState('')
    // The window being edited in the form on the right; null when adding a new one.
    const [editingWindowId, setEditingWindowId] = useState<string | null>(null)
    const [savingWindow, setSavingWindow] = useState(false)
    const startEditWindow = (w: Window) => {
        setEditingWindowId(w.id); setFormError('')
        setWf({ client_id: w.client_id, asset_id: w.asset_id || '', name: w.name, reason: w.reason || '',
            starts_at: isoToLocal(w.starts_at), ends_at: isoToLocal(w.ends_at) })
    }
    const cancelEditWindow = () => { setEditingWindowId(null); setWf(emptyWindowForm); setFormError('') }
    const submitWindow = async (e: FormEvent) => {
        e.preventDefault(); setFormError('')
        const client_id = wf.client_id || defaultClient
        if (!client_id || !wf.name || !wf.starts_at || !wf.ends_at) { setFormError('Client, name, start and end are required.'); return }
        if (new Date(wf.ends_at) <= new Date(wf.starts_at)) { setFormError('The end must be after the start.'); return }
        setSavingWindow(true)
        try {
            const path = editingWindowId ? `/api/v1/alerts/maintenance-windows/${editingWindowId}` : '/api/v1/alerts/maintenance-windows'
            await apiFetch(path, { method: editingWindowId ? 'PUT' : 'POST', body: JSON.stringify({
                client_id, asset_id: wf.asset_id || null, name: wf.name, reason: wf.reason || null,
                starts_at: localToIso(wf.starts_at), ends_at: localToIso(wf.ends_at),
            }) })
            setWf(emptyWindowForm); setEditingWindowId(null)
            load()
        } catch (err: any) { setFormError(err?.message || 'Could not save the window') }
        finally { setSavingWindow(false) }
    }

    // ── delete a window, after the confirmation modal
    const [deleteWindowTarget, setDeleteWindowTarget] = useState<Window | null>(null)
    const [deletingWindow, setDeletingWindow] = useState(false)
    const confirmDeleteWindow = async () => {
        if (!deleteWindowTarget) return
        setDeletingWindow(true)
        try {
            await apiFetch(`/api/v1/alerts/maintenance-windows/${deleteWindowTarget.id}`, { method: 'DELETE' })
            if (editingWindowId === deleteWindowTarget.id) cancelEditWindow()
        } catch (err: any) { setError(err?.message || 'Delete failed') }
        finally { setDeletingWindow(false); setDeleteWindowTarget(null) }
        load()
    }

    // ── on-call form
    const [sf, setSf] = useState({ client_id: '', name: '', rotation_hours: 168, starts_at: '', members: '' })
    const parseMembers = (text: string): Member[] => text.split('\n').map((l) => l.trim()).filter(Boolean).map((line) => {
        const [name, email, phone] = line.split(',').map((x) => x.trim())
        return { name, email: email || null, phone: phone || null }
    })
    const submitSchedule = async (e: FormEvent) => {
        e.preventDefault(); setFormError('')
        const client_id = sf.client_id || defaultClient
        const members = parseMembers(sf.members)
        if (!client_id || !sf.name || !sf.starts_at || members.length === 0) { setFormError('Client, name, start and at least one person are required.'); return }
        try {
            await apiFetch('/api/v1/alerts/oncall', { method: 'POST', body: JSON.stringify({
                client_id, name: sf.name, rotation_hours: Number(sf.rotation_hours), starts_at: localToIso(sf.starts_at), members, is_active: true,
            }) })
            setSf({ client_id: '', name: '', rotation_hours: 168, starts_at: '', members: '' })
            load()
        } catch (err: any) { setFormError(err?.message || 'Could not save the rotation') }
    }

    const toggleSchedule = async (s: Schedule) => {
        await apiFetch(`/api/v1/alerts/oncall/${s.id}`, { method: 'PUT', body: JSON.stringify({
            client_id: s.client_id, name: s.name, members: s.members, rotation_hours: s.rotation_hours, starts_at: s.starts_at, is_active: !s.is_active,
        }) }).catch((err) => setError(err?.message || 'Update failed'))
        load()
    }

    const remove = async (path: string, label: string) => {
        if (!window.confirm(`Delete ${label}?`)) return
        await apiFetch(path, { method: 'DELETE' }).catch((err) => setError(err?.message || 'Delete failed'))
        load()
    }

    const clientAssets = useMemo(() => assets.filter((a) => !a.client_id || a.client_id === (wf.client_id || defaultClient)), [assets, wf.client_id, defaultClient])
    const clientSelect = (value: string, onChange: (v: string) => void, id: string) => (
        user?.clientId ? null : (
            <div>
                <label htmlFor={id} className="sh-label">Client</label>
                <AppSelect id={id} className="w-full" aria-label="Client" value={value || defaultClient}
                    onValueChange={onChange}
                    options={clients.map((c) => ({ value: c.id, label: c.name }))} />
            </div>
        )
    )

    const tabs: { key: Tab; label: string; icon: typeof CalendarClock }[] = [
        { key: 'maintenance', label: 'Maintenance windows', icon: CalendarClock },
        { key: 'oncall', label: 'On-call rotations', icon: PhoneCall },
        { key: 'groups', label: 'Alert groups', icon: Layers },
    ]

    return (
        <div className="space-y-6">
            <div>
                <h1 className="text-h1 text-[#1C1917]">Operations</h1>
                <p className="text-sm text-[#57534E] mt-1">Pause alerts during planned work, choose who gets paged, and see related alerts grouped together.</p>
            </div>
            <div className="flex gap-2 border-b border-[#E7E3DC]" role="tablist">
                {tabs.map(({ key, label, icon: Icon }) => (
                    <button key={key} role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setFormError('') }}
                            className={`flex items-center gap-2 px-4 py-2 text-sm border-b-2 -mb-px ${tab === key ? 'border-[#171717] text-[#171717] font-medium' : 'border-transparent text-[#57534E]'}`}>
                        <Icon size={15} /> {label}
                    </button>
                ))}
            </div>
            {error && <p role="alert" className="text-sm text-[#DC2626] flex items-center gap-1.5"><AlertTriangle size={14} /> {error}</p>}
            {loading && <p className="text-sm text-[#57534E] flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading</p>}

            {!loading && tab === 'maintenance' && (
                <div className="grid lg:grid-cols-3 gap-6">
                    <div className="lg:col-span-2">
                        <Section flush title="Windows" action={
                            <label className="text-xs text-[#57534E] flex items-center gap-1.5">
                                <input type="checkbox" checked={includePast} onChange={(e) => setIncludePast(e.target.checked)} /> Show past windows
                            </label>}>
                            {windows.length === 0 ? <p className="px-4 py-8 text-sm text-[#57534E]">No maintenance windows.</p> : (
                                <div className="overflow-x-auto"><table className="sh-table min-w-[640px]"><thead><tr>
                                    <th>Name</th><th>Scope</th><th>From</th><th>To</th><th>Status</th><th /></tr></thead>
                                    <tbody>{windows.map((w) => (
                                        <tr key={w.id}>
                                            <td><div className="font-medium text-[#1C1917]">{w.name}</div>{w.reason && <div className="text-[#57534E]">{w.reason}</div>}</td>
                                            <td>{clientName(w.client_id)} / {assetName(w.asset_id)}</td>
                                            <td className="whitespace-nowrap">{fmt(w.starts_at)}</td><td className="whitespace-nowrap">{fmt(w.ends_at)}</td>
                                            <td>{w.active ? <span className="font-medium text-[#171717]">Active</span> : new Date(w.ends_at) < new Date() ? 'Ended' : 'Scheduled'}</td>
                                            <td className="whitespace-nowrap text-right">{canManage && <>
                                                <button aria-label={`Edit ${w.name}`} title="Edit" onClick={() => startEditWindow(w)} className="p-1.5 text-[#6B6560] hover:text-[#171717]"><Pencil size={14} /></button>
                                                <button aria-label={`Delete ${w.name}`} title="Delete" onClick={() => setDeleteWindowTarget(w)} className="p-1.5 text-[#6B6560] hover:text-[#DC2626]"><Trash2 size={14} /></button>
                                            </>}</td>
                                        </tr>))}</tbody></table></div>
                            )}
                        </Section>
                    </div>
                    {canManage && (
                        <Section title={editingWindowId ? 'Edit window' : 'New window'}>
                            <form onSubmit={submitWindow} className="space-y-3">
                                {clientSelect(wf.client_id, (v) => setWf({ ...wf, client_id: v, asset_id: '' }), 'mw-client')}
                                <div><label htmlFor="mw-asset" className="sh-label">Asset</label>
                                    <AppSelect id="mw-asset" className="w-full" aria-label="Asset" value={wf.asset_id}
                                        onValueChange={(v) => setWf({ ...wf, asset_id: v })}
                                        placeholder="All assets for the client"
                                        options={[{ value: '', label: 'All assets for the client' }, ...clientAssets.map((a) => ({ value: a.id, label: a.hostname }))]} /></div>
                                <div><label htmlFor="mw-name" className="sh-label">Name</label><Input id="mw-name" className="w-full" value={wf.name} onChange={(e) => setWf({ ...wf, name: e.target.value })} /></div>
                                <div><label htmlFor="mw-reason" className="sh-label">Reason</label><Input id="mw-reason" className="w-full" value={wf.reason} onChange={(e) => setWf({ ...wf, reason: e.target.value })} /></div>
                                <div><label htmlFor="mw-start" className="sh-label">Starts</label><DateTimePicker id="mw-start" mode="datetime" className="w-full" value={wf.starts_at} onChange={(starts_at) => setWf({ ...wf, starts_at })} /></div>
                                <div><label htmlFor="mw-end" className="sh-label">Ends</label><DateTimePicker id="mw-end" mode="datetime" className="w-full" value={wf.ends_at} onChange={(ends_at) => setWf({ ...wf, ends_at })} /></div>
                                {formError && <p role="alert" className="text-xs text-[#DC2626]">{formError}</p>}
                                {editingWindowId ? (
                                    <div className="flex items-center gap-2">
                                        <Button type="submit" disabled={savingWindow} className="flex items-center gap-2 disabled:opacity-50" variant="default">{savingWindow ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save changes</Button>
                                        <Button type="button" onClick={cancelEditWindow} variant="ghost">Cancel</Button>
                                    </div>
                                ) : (
                                    <Button type="submit" disabled={savingWindow} className="flex items-center gap-2 disabled:opacity-50" variant="default"><Plus size={14} /> Add window</Button>
                                )}
                            </form>
                        </Section>
                    )}
                </div>
            )}

            <ConfirmModal open={!!deleteWindowTarget} title="Delete maintenance window"
                          message={`This will permanently delete the maintenance window "${deleteWindowTarget?.name || ''}". Alerts in its scope will notify and escalate as normal again.`}
                          confirmLabel="Delete window" confirmClass="bg-[#EF4444] hover:bg-[#DC2626]"
                          icon={<div className="w-10 h-10 rounded-lg bg-[#FEF2F2] flex items-center justify-center flex-shrink-0"><Trash2 size={18} className="text-[#EF4444]" /></div>}
                          onConfirm={confirmDeleteWindow} onCancel={() => setDeleteWindowTarget(null)} loading={deletingWindow} />

            {!loading && tab === 'oncall' && (
                <div className="grid lg:grid-cols-3 gap-6">
                    <div className="lg:col-span-2">
                        <Section title="Rotations">
                            {schedules.length === 0 ? <p className="text-sm text-[#57534E]">No on-call rotations.</p> : schedules.map((s) => (
                                <div key={s.id} className="border border-[#E7E3DC] rounded-lg p-4 space-y-2">
                                    <div className="flex items-center justify-between">
                                        <div><div className="font-medium text-[#1C1917]">{s.name}</div>
                                            <div className="text-xs text-[#57534E]">{clientName(s.client_id)}, shifts of {s.rotation_hours} hours, {s.members.length} people</div></div>
                                        {canManage && <div className="flex gap-2">
                                            <Button onClick={() => toggleSchedule(s)} className="text-xs" variant="ghost">{s.is_active ? 'Pause' : 'Resume'}</Button>
                                            <button aria-label={`Delete ${s.name}`} onClick={() => remove(`/api/v1/alerts/oncall/${s.id}`, s.name)} className="p-1.5 text-[#6B6560] hover:text-[#DC2626]"><Trash2 size={14} /></button>
                                        </div>}
                                    </div>
                                    {s.is_active ? (
                                        <div className="text-sm">
                                            <span className="text-[#57534E]">On call now: </span><span className="font-medium">{s.current?.primary?.name || 'Nobody'}</span>
                                            {s.current?.backup && <span className="text-[#57534E]">, backup {s.current.backup.name}</span>}
                                            {s.current?.shift_ends_at && <span className="text-xs text-[#6B6560]"> (until {fmt(s.current.shift_ends_at)})</span>}
                                        </div>
                                    ) : <div className="text-sm text-[#B45309]">Paused</div>}
                                </div>
                            ))}
                        </Section>
                    </div>
                    {canManage && (
                        <Section title="New rotation">
                            <form onSubmit={submitSchedule} className="space-y-3">
                                {clientSelect(sf.client_id, (v) => setSf({ ...sf, client_id: v }), 'oc-client')}
                                <div><label htmlFor="oc-name" className="sh-label">Name</label><Input id="oc-name" className="w-full" value={sf.name} onChange={(e) => setSf({ ...sf, name: e.target.value })} /></div>
                                <div><label htmlFor="oc-hours" className="sh-label">Shift length (hours)</label><Input id="oc-hours" type="number" min={1} max={744} className="w-full" value={sf.rotation_hours} onChange={(e) => setSf({ ...sf, rotation_hours: Number(e.target.value) })} /></div>
                                <div><label htmlFor="oc-start" className="sh-label">First shift starts</label><DateTimePicker id="oc-start" mode="datetime" className="w-full" value={sf.starts_at} onChange={(starts_at) => setSf({ ...sf, starts_at })} /></div>
                                <div><label htmlFor="oc-members" className="sh-label">People, in order</label>
                                    <textarea id="oc-members" rows={4} className="sh-input w-full resize-y text-xs" placeholder={'One per line: name, email, phone (+447700900123)'} value={sf.members} onChange={(e) => setSf({ ...sf, members: e.target.value })} /></div>
                                {formError && <p role="alert" className="text-xs text-[#DC2626]">{formError}</p>}
                                <Button type="submit" className="flex items-center gap-2" variant="default"><Plus size={14} /> Add rotation</Button>
                            </form>
                        </Section>
                    )}
                </div>
            )}

            {!loading && tab === 'groups' && (
                <Section flush title="Open alerts grouped by asset and category">
                    {groups.length === 0 ? <p className="px-4 py-8 text-sm text-[#57534E]">No open alert groups.</p> : (
                        <div className="overflow-x-auto"><table className="sh-table min-w-[720px]"><thead><tr>
                            <th>Client</th><th>Asset</th><th>Category</th><th>Alerts</th><th>Worst severity</th><th>First seen</th><th>Last seen</th></tr></thead>
                            <tbody>{groups.map((g) => (
                                <tr key={`${g.asset_id}-${g.category_key}`}>
                                    <td>{clientName(g.client_id)}</td>
                                    <td><a className="text-[#171717] hover:underline" href={`/alerts?asset=${encodeURIComponent(g.asset_id)}&category=${encodeURIComponent(g.category_key || '')}`}>{assetName(g.asset_id)}</a></td>
                                    <td><a className="hover:underline" href={`/alerts?asset=${encodeURIComponent(g.asset_id)}&category=${encodeURIComponent(g.category_key || '')}`}>{g.category_key}</a></td>
                                    <td>{g.count}</td><td className="capitalize">{g.severity}</td>
                                    <td className="whitespace-nowrap">{fmt(g.first_seen)}</td><td className="whitespace-nowrap">{fmt(g.last_seen)}</td>
                                </tr>))}</tbody></table></div>
                    )}
                </Section>
            )}
        </div>
    )
}

export default Operations
