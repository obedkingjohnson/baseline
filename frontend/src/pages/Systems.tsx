import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { motion } from 'framer-motion'
import {
    Plus, Search, Trash2, Edit2, X, Loader2, AlertCircle, Layers, Cpu, CheckCircle2,
} from 'lucide-react'
import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { apiFetch } from '@/utils/api'
import AppSelect from '@/components/AppSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
    Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog'

// ─── Types ───────────────────────────────────────────────────────

interface SystemVersion {
    id: string
    label: string
    sort_order: number
}

interface SystemType {
    id: string
    code: string
    label: string
    category: string
    is_active: boolean
    versions: SystemVersion[]
}

const CATEGORIES = [
    { value: 'linux', label: 'Linux / Unix' },
    { value: 'network', label: 'Network Device' },
    { value: 'other', label: 'Other / Storage' },
]

function getCategoryStyle(category: string) {
    if (category === 'linux') return { bg: 'bg-[#EFF6FF]', text: 'text-[#1D4ED8]', border: 'border-[#BFDBFE]' }
    if (category === 'network') return { bg: 'bg-[#EFEBE4]', text: 'text-[#44403C]', border: 'border-[#E7E3DC]' }
    return { bg: 'bg-[#F4F4F5]', text: 'text-[#292524]', border: 'border-[#E7CDB8]' }
}

const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]

// ─── Add/Edit System Type Modal (with version management) ─────────

const SystemTypeModal: FC<{
    open: boolean
    onClose: () => void
    editTarget: SystemType | null
    onSaved: () => void
}> = ({ open, onClose, editTarget, onSaved }) => {
    const [code, setCode] = useState('')
    const [label, setLabel] = useState('')
    const [category, setCategory] = useState('other')
    const [isActive, setIsActive] = useState(true)
    const [newVersion, setNewVersion] = useState('')
    const [versions, setVersions] = useState<SystemVersion[]>([])
    const [saving, setSaving] = useState(false)
    const [addingVersion, setAddingVersion] = useState(false)
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        if (open) {
            setCode(editTarget?.code || '')
            setLabel(editTarget?.label || '')
            setCategory(editTarget?.category || 'other')
            setIsActive(editTarget?.is_active ?? true)
            setVersions(editTarget?.versions || [])
            setNewVersion('')
            setError(null)
        }
    }, [open, editTarget])

    const handleSave = async () => {
        if (!code.trim() || !label.trim()) return
        setSaving(true)
        setError(null)
        try {
            if (editTarget) {
                await apiFetch(`/api/v1/system-types/${editTarget.id}`, {
                    method: 'PUT',
                    body: JSON.stringify({ code: code.trim(), label: label.trim(), category, is_active: isActive }),
                })
            } else {
                await apiFetch('/api/v1/system-types/', {
                    method: 'POST',
                    body: JSON.stringify({ code: code.trim(), label: label.trim(), category, is_active: isActive }),
                })
            }
            onSaved()
            onClose()
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to save system type')
        } finally {
            setSaving(false)
        }
    }

    const handleAddVersion = async () => {
        if (!editTarget || !newVersion.trim()) return
        setAddingVersion(true)
        setError(null)
        try {
            const updated: SystemType = await apiFetch(`/api/v1/system-types/${editTarget.id}/versions`, {
                method: 'POST',
                body: JSON.stringify({ label: newVersion.trim(), sort_order: versions.length }),
            })
            setVersions(updated.versions)
            setNewVersion('')
            onSaved()
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to add version')
        } finally {
            setAddingVersion(false)
        }
    }

    const handleDeleteVersion = async (versionId: string) => {
        if (!editTarget) return
        try {
            const updated: SystemType = await apiFetch(
                `/api/v1/system-types/${editTarget.id}/versions/${versionId}`,
                { method: 'DELETE' }
            )
            setVersions(updated.versions)
            onSaved()
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to remove version')
        }
    }

    return (
        <Dialog open={open} onOpenChange={o => !o && onClose()}>
            <DialogContent className="flex max-h-[85vh] max-w-[560px] flex-col overflow-hidden">
                <DialogHeader>
                    <DialogTitle className="text-h2 text-[#1C1917]">
                        {editTarget ? 'Edit System Type' : 'Add System Type'}
                    </DialogTitle>
                </DialogHeader>

                <div className="mt-2 min-h-0 flex-1 space-y-4 overflow-y-auto">
                    {error && (
                        <div className="flex items-center gap-2 text-body-sm text-[#B91C1C] bg-[#FEF2F2] border border-[#FECACA] rounded-lg px-3 py-2">
                            <AlertCircle size={14} />
                            {error}
                        </div>
                    )}

                    <div>
                        <label className="sh-label">Code</label>
                        <Input
                            type="text"
                            value={code}
                            onChange={e => setCode(e.target.value)}
                            placeholder="e.g. RHEL"
                            className="w-full"
                        />
                        <p className="text-caption text-[#6B6560] mt-1">
                            Stable identifier, stored on scripts and assets. Avoid changing once in use.
                        </p>
                    </div>

                    <div>
                        <label className="sh-label">Display Label</label>
                        <Input
                            type="text"
                            value={label}
                            onChange={e => setLabel(e.target.value)}
                            placeholder="e.g. Red Hat Enterprise Linux"
                            className="w-full"
                        />
                    </div>

                    <div>
                        <label className="sh-label">Category</label>
                        <AppSelect className="w-full" aria-label="Category" value={category} onValueChange={setCategory}
                            options={CATEGORIES.map(c => ({ value: c.value, label: c.label }))} />
                    </div>

                    <div className="flex items-center justify-between py-1">
                        <label className="text-body-sm font-medium text-[#1C1917]">Active</label>
                        <input
                            type="checkbox"
                            checked={isActive}
                            onChange={e => setIsActive(e.target.checked)}
                            className="rounded border-[#E7E3DC] w-4 h-4 accent-[#171717]"
                        />
                    </div>

                    {editTarget && (
                        <div>
                            <label className="sh-label">Versions</label>
                            <div className="space-y-1.5 mb-2">
                                {versions.length === 0 && (
                                    <p className="text-caption text-[#6B6560]">No versions yet, add one below.</p>
                                )}
                                {versions.map(v => (
                                    <div key={v.id} className="flex items-center justify-between bg-[#F7F5F2] rounded-lg px-3 py-2">
                                        <span className="text-body-sm text-[#1C1917]">{v.label}</span>
                                        <button onClick={() => handleDeleteVersion(v.id)} className="text-[#EF4444] hover:text-[#B91C1C]">
                                            <Trash2 size={14} />
                                        </button>
                                    </div>
                                ))}
                            </div>
                            <div className="flex gap-2">
                                <Input
                                    type="text"
                                    value={newVersion}
                                    onChange={e => setNewVersion(e.target.value)}
                                    onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), handleAddVersion())}
                                    placeholder="e.g. RHEL 10"
                                    className="flex-1"
                                />
                                <Button
                                    onClick={handleAddVersion}
                                    disabled={addingVersion || !newVersion.trim()}
                                    className="px-3 disabled:opacity-50"
                                 variant="outline">
                                    {addingVersion ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}
                                </Button>
                            </div>
                        </div>
                    )}
                    {!editTarget && (
                        <p className="text-caption text-[#6B6560]">
                            Save the system type first, then reopen it to add versions.
                        </p>
                    )}
                </div>

                <DialogFooter className="mt-6">
                    <Button onClick={onClose} variant="ghost">Cancel</Button>
                    <Button
                        onClick={handleSave}
                        disabled={saving || !code.trim() || !label.trim()}
                        className="flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                     variant="default">
                        {saving ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
                        {editTarget ? 'Save Changes' : 'Create System Type'}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    )
}

// ─── Delete Confirmation ────────────────────────────────────────

const DeleteModal: FC<{
    target: SystemType | null
    onConfirm: () => void
    onCancel: () => void
    loading: boolean
}> = ({ target, onConfirm, onCancel, loading }) => (
    <Dialog open={!!target} onOpenChange={o => !o && onCancel()}>
        <DialogContent className="max-w-[440px]">
            <DialogHeader>
                <DialogTitle className="text-h2 text-[#1C1917]">Delete System Type</DialogTitle>
            </DialogHeader>
            {target && (
                <p className="text-body-sm text-[#57534E] mt-2">
                    Delete <span className="font-medium text-[#1C1917]">{target.label}</span> and all
                    {' '}{target.versions.length} of its version{target.versions.length === 1 ? '' : 's'}?
                    Existing scripts or assets already tagged with this type will keep their stored value,
                    but it will no longer appear in dropdowns. This cannot be undone.
                </p>
            )}
            <DialogFooter className="mt-6">
                <Button onClick={onCancel} variant="ghost">Cancel</Button>
                <Button
                    onClick={onConfirm}
                    disabled={loading}
                    className="bg-[#EF4444] hover:bg-[#DC2626] flex items-center gap-2 disabled:opacity-50"
                 variant="default">
                    {loading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                    Delete
                </Button>
            </DialogFooter>
        </DialogContent>
    </Dialog>
)

// ─── Main Page ────────────────────────────────────────────────────

const Systems: FC = () => {
    const [systemTypes, setSystemTypes] = useState<SystemType[]>([])
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [searchQuery, setSearchQuery] = useState('')

    const [modalOpen, setModalOpen] = useState(false)
    const [editTarget, setEditTarget] = useState<SystemType | null>(null)
    const [deleteTarget, setDeleteTarget] = useState<SystemType | null>(null)
    const [deleteLoading, setDeleteLoading] = useState(false)

    const loadData = useCallback(async () => {
        setLoading(true)
        setError(null)
        try {
            const data = await apiFetch('/api/v1/system-types/')
            setSystemTypes(data.items || data || [])
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load system types')
        } finally {
            setLoading(false)
        }
    }, [])

    useEffect(() => { loadData() }, [loadData])

    const filtered = useMemo(() => {
        if (!searchQuery) return systemTypes
        const q = searchQuery.toLowerCase()
        return systemTypes.filter(t =>
            t.label.toLowerCase().includes(q) ||
            t.code.toLowerCase().includes(q) ||
            t.versions.some(v => v.label.toLowerCase().includes(q))
        )
    }, [systemTypes, searchQuery])

    const stats = useMemo(() => ({
        types: systemTypes.length,
        versions: systemTypes.reduce((sum, t) => sum + t.versions.length, 0),
        active: systemTypes.filter(t => t.is_active).length,
    }), [systemTypes])

    const handleDelete = async () => {
        if (!deleteTarget) return
        setDeleteLoading(true)
        try {
            await apiFetch(`/api/v1/system-types/${deleteTarget.id}`, { method: 'DELETE' })
            setDeleteTarget(null)
            await loadData()
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to delete system type')
        } finally {
            setDeleteLoading(false)
        }
    }

    const columns: Column<SystemType>[] = [
        {
            key: 'label', header: 'System Type', sortable: true,
            render: t => (
                <div>
                    <div className="text-body text-[#1C1917] font-medium">{t.label}</div>
                    <div className="text-caption text-[#6B6560]">{t.code}</div>
                </div>
            ),
        },
        {
            key: 'category', header: 'Category', width: '160px',
            render: t => {
                const s = getCategoryStyle(t.category)
                return (
                    <span className={`inline-flex items-center px-2 py-0.5 text-xs font-medium border rounded-md ${s.bg} ${s.text} ${s.border}`}>
          {CATEGORIES.find(c => c.value === t.category)?.label || t.category}
        </span>
                )
            },
        },
        {
            key: 'versions', header: 'Versions', width: '260px',
            render: t => (
                t.versions.length === 0
                    ? <span className="text-caption text-[#6B6560]">None</span>
                    : <div className="flex flex-wrap gap-1">
                        {t.versions.slice(0, 4).map(v => (
                            <span key={v.id} className="px-1.5 py-0.5 text-caption bg-[#EFEBE4] text-[#57534E] rounded">{v.label}</span>
                        ))}
                        {t.versions.length > 4 && (
                            <span className="px-1.5 py-0.5 text-caption text-[#6B6560]">+{t.versions.length - 4} more</span>
                        )}
                    </div>
            ),
        },
        {
            key: 'is_active', header: 'Status', width: '110px',
            render: t => (
                <span className={`inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium border rounded-md ${
                    t.is_active ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]' : 'bg-[#EFEBE4] text-[#57534E] border-[#E7E3DC]'
                }`}>
          {t.is_active ? 'Active' : 'Inactive'}
        </span>
            ),
        },
        {
            key: 'actions', header: 'Actions', width: '100px',
            render: t => (
                <div className="flex items-center justify-end gap-1">
                    <Button onClick={() => { setEditTarget(t); setModalOpen(true) }} className="p-1.5" title="Edit" variant="ghost">
                        <Edit2 size={14} />
                    </Button>
                    <Button onClick={() => setDeleteTarget(t)} className="p-1.5 text-[#EF4444]" title="Delete" variant="ghost">
                        <Trash2 size={14} />
                    </Button>
                </div>
            ),
        },
    ]

    const statCards = [
        { icon: Layers, label: 'System Types', value: stats.types, color: '#171717', bg: 'bg-[#F4F4F5]' },
        { icon: Cpu, label: 'Total Versions', value: stats.versions, color: '#3B82F6', bg: 'bg-[#EFF6FF]' },
        { icon: CheckCircle2, label: 'Active Types', value: stats.active, color: '#10B981', bg: 'bg-[#ECFDF5]' },
    ]

    return (
        <div className="space-y-6">
            <div className="flex items-center justify-between">
                <div>
                    <h1 className="text-h1 text-[#1C1917]">Systems</h1>
                    <p className="text-body-sm text-[#57534E] mt-1">
                        Manage system types and versions used across scripts and assets
                    </p>
                </div>
                <Button
                    onClick={() => { setEditTarget(null); setModalOpen(true) }}
                    className="flex items-center gap-2"
                 variant="default">
                    <Plus size={16} />
                    Add System Type
                </Button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {statCards.map((stat) => (
                    <motion.div
                        key={stat.label}
                        initial={{ y: 4 }}
                        animate={{ y: 0 }}
                        transition={{ duration: 0.15, ease: easeOutExpo }}
                        className="sh-card p-5 flex items-center gap-4"
                    >
                        <div className={`w-11 h-11 rounded-full ${stat.bg} flex items-center justify-center flex-shrink-0`}>
                            <stat.icon size={20} style={{ color: stat.color }} />
                        </div>
                        <div>
                            <div className="text-mono-lg text-[#1C1917]">{stat.value}</div>
                            <div className="text-body-sm text-[#57534E]">{stat.label}</div>
                        </div>
                    </motion.div>
                ))}
            </div>

            <div className="relative max-w-md">
                <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
                <Input
                    type="text"
                    placeholder="Search system types or versions..."
                    value={searchQuery}
                    onChange={e => setSearchQuery(e.target.value)}
                    className="w-full pl-9"
                />
                {searchQuery && (
                    <button onClick={() => setSearchQuery('')} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#6B6560] hover:text-[#1C1917]">
                        <X size={14} />
                    </button>
                )}
            </div>

            {error && (
                <div className="flex items-center gap-2 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm">
                    <AlertCircle size={16} />{error}
                    <button onClick={loadData} className="ml-auto underline">Retry</button>
                </div>
            )}

            {loading ? (
                <div className="flex items-center justify-center h-48">
                    <Loader2 size={32} className="animate-spin text-accent" />
                </div>
            ) : (
                <DataTable
                    columns={columns}
                    data={filtered}
                    keyExtractor={t => t.id}
                    emptyTitle="No system types yet"
                    emptyMessage={searchQuery ? 'Try adjusting your search' : 'Add your first system type to get started'}
                />
            )}

            <SystemTypeModal
                open={modalOpen}
                onClose={() => setModalOpen(false)}
                editTarget={editTarget}
                onSaved={loadData}
            />
            <DeleteModal
                target={deleteTarget}
                onConfirm={handleDelete}
                onCancel={() => setDeleteTarget(null)}
                loading={deleteLoading}
            />
        </div>
    )
}

export default Systems