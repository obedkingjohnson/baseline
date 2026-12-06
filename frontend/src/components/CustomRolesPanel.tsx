import { useCallback, useEffect, useState } from 'react'
import type { FC } from 'react'
import { Plus, Pencil, Trash2, Loader2, AlertTriangle } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import EmptyState from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



export interface CustomRole { id: string; name: string; description?: string | null; permissions: string[]; client_id?: string | null }
interface Catalogue { resources: string[]; operations: string[] }

const blank = { id: '', name: '', description: '', permissions: [] as string[] }

/**
 * Custom roles narrow a built-in role to a chosen set of
 * resource:operation permissions. Client admins see and edit the roles
 * for their own client; platform admins see every role.
 */
const CustomRolesPanel: FC<{ clientName?: (id?: string | null) => string }> = ({ clientName }) => {
    const [roles, setRoles] = useState<CustomRole[]>([])
    const [cat, setCat] = useState<Catalogue>({ resources: [], operations: [] })
    const [form, setForm] = useState(blank)
    const [editing, setEditing] = useState(false)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState('')

    const load = useCallback(async () => {
        setLoading(true); setError('')
        try {
            const [r, c] = await Promise.all([apiFetch('/api/v1/users/custom-roles'), apiFetch('/api/v1/users/custom-roles/permissions')])
            setRoles(Array.isArray(r) ? r : []); if (c?.resources) setCat(c)
        } catch (e: any) { setError(e?.message || 'Could not load roles') } finally { setLoading(false) }
    }, [])
    useEffect(() => { load() }, [load])

    const toggle = (perm: string) => setForm((f) => ({
        ...f, permissions: f.permissions.includes(perm) ? f.permissions.filter((p) => p !== perm) : [...f.permissions, perm],
    }))

    const save = async () => {
        setError('')
        if (!form.name.trim()) { setError('Give the role a name.'); return }
        if (form.permissions.length === 0) { setError('Choose at least one permission.'); return }
        const body = JSON.stringify({ name: form.name.trim(), description: form.description || null, permissions: form.permissions })
        try {
            if (editing) await apiFetch(`/api/v1/users/custom-roles/${form.id}`, { method: 'PUT', body })
            else await apiFetch('/api/v1/users/custom-roles', { method: 'POST', body })
            setForm(blank); setEditing(false); load()
        } catch (e: any) { setError(e?.message || 'Could not save the role') }
    }

    const remove = async (r: CustomRole) => {
        if (!window.confirm(`Delete the role ${r.name}? Users with it go back to their built-in role.`)) return
        try { await apiFetch(`/api/v1/users/custom-roles/${r.id}`, { method: 'DELETE' }); load() }
        catch (e: any) { setError(e?.message || 'Could not delete the role') }
    }

    return (
        <div className="grid lg:grid-cols-5 gap-6">
            <div className="lg:col-span-3 sh-card p-5 space-y-3">
                <h2 className="text-h3 text-[#1C1917]">Custom roles</h2>
                <p className="text-xs text-[#57534E]">A custom role limits what a user can do to the permissions ticked here, on top of their built-in role. It never grants more than the built-in role allows.</p>
                {loading ? <p className="text-sm text-[#57534E] flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading</p>
                    : roles.length === 0 ? <EmptyState title="No custom roles yet." />
                        : roles.map((r) => (
                            <div key={r.id} className="border border-[#E7E3DC] rounded-lg p-3 flex items-start justify-between gap-3">
                                <div>
                                    <div className="font-medium text-sm text-[#1C1917]">{r.name}
                                        <span className="ml-2 text-xs font-normal text-[#6B6560]">{r.client_id ? (clientName?.(r.client_id) || 'Client role') : 'All clients'}</span></div>
                                    {r.description && <div className="text-xs text-[#57534E]">{r.description}</div>}
                                    <div className="flex flex-wrap gap-1 mt-1.5">{r.permissions.map((p) => <span key={p} className="text-[11px] px-1.5 py-0.5 rounded bg-[#EFEBE4] text-[#44403C]">{p}</span>)}</div>
                                </div>
                                <div className="flex gap-1">
                                    <button aria-label={`Edit ${r.name}`} onClick={() => { setForm({ id: r.id, name: r.name, description: r.description || '', permissions: [...r.permissions] }); setEditing(true) }} className="p-1.5 text-[#57534E] hover:text-[#1C1917]"><Pencil size={14} /></button>
                                    <button aria-label={`Delete ${r.name}`} onClick={() => remove(r)} className="p-1.5 text-[#6B6560] hover:text-[#DC2626]"><Trash2 size={14} /></button>
                                </div>
                            </div>
                        ))}
            </div>
            <div className="lg:col-span-2 sh-card p-5 space-y-3">
                <h2 className="text-h3 text-[#1C1917]">{editing ? 'Edit role' : 'New role'}</h2>
                <div><label htmlFor="cr-name" className="sh-label">Name</label><Input id="cr-name" className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
                <div><label htmlFor="cr-desc" className="sh-label">Description</label><Input id="cr-desc" className="w-full" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
                <div className="overflow-x-auto">
                <table className="sh-table">
                    <thead><tr><th>Area</th>{cat.operations.map((o) => <th key={o} className="text-center capitalize">{o}</th>)}</tr></thead>
                    <tbody>{cat.resources.map((res) => (
                        <tr key={res}>
                            <td className="capitalize">{res.replace('-', ' ')}</td>
                            {cat.operations.map((op) => {
                                const perm = `${res}:${op}`
                                return <td key={op} className="text-center"><input type="checkbox" aria-label={perm} checked={form.permissions.includes(perm)} onChange={() => toggle(perm)} /></td>
                            })}
                        </tr>))}</tbody>
                </table>
                </div>
                {error && <p role="alert" className="text-xs text-[#DC2626] flex items-center gap-1"><AlertTriangle size={12} /> {error}</p>}
                <div className="flex gap-2">
                    <Button onClick={save} className="flex items-center gap-2" variant="default"><Plus size={14} /> {editing ? 'Save role' : 'Create role'}</Button>
                    {editing && <Button onClick={() => { setForm(blank); setEditing(false) }} variant="ghost">Cancel</Button>}
                </div>
            </div>
        </div>
    )
}

export default CustomRolesPanel
