import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useEffect, useCallback } from 'react'
import AppSelect from '@/components/AppSelect'
import type { FC } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  ArrowLeft, Mail, Phone, MapPin, Monitor, Activity,
  ChevronRight, FolderTree, Layers, CheckCircle, XCircle,
  Pencil, Plus, Loader2, AlertCircle, Trash2, X, Save, Eye,
} from 'lucide-react'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import HealthRing from '@/components/HealthRing'
import StatusBadge from '@/components/StatusBadge'
import { useAuth } from '@/contexts/AuthContext'
import { displayedHealthScore, healthGradeBadgeClass, healthGradeFrom, healthGradeLabelFrom, worstHealthGrade } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'




function formatDate(d: string) {
  return new Date(d).toLocaleDateString('en-NG', { month: 'short', day: 'numeric', year: 'numeric' })
}

function formatRelativeTime(timestamp: string): string {
  const diffMs = Date.now() - new Date(timestamp).getTime()
  const diffMins = Math.floor(diffMs / 60000)
  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins}m ago`
  const diffHours = Math.floor(diffMins / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  return `${Math.floor(diffHours / 24)}d ago`
}

// ─── Types ───────────────────────────────────────────────────────

interface ClientData {
  id: string; name: string; industry?: string; contact_name?: string
  contact_email?: string; contact_phone?: string
  address?: { street?: string; city?: string; state?: string; zip?: string; country?: string }
  is_active: boolean; health_score?: number; asset_count?: number
  business_unit_count?: number; system_group_count?: number
  created_at: string; updated_at: string
}
interface BusinessUnit { id: string; name: string; description?: string; created_at: string; updated_at?: string }
interface SystemGroup { id: string; name: string; system_type?: string; description?: string; business_unit_id: string; created_at?: string; updated_at?: string }
interface Asset {
  id: string; hostname: string; machine_id?: string; os_version?: string
  system_type?: string; status: string; health_score?: number; last_check?: string
  system_group_id?: string
  created_at?: string; updated_at?: string
  // Analysis enrichment (most recent output file by GENERATED date, per asset)
  analysis_score?: number | null
  analysis_status?: string | null
  analysis_grade?: string | null
  analysis_last_run?: string | null
  has_analysis?: boolean
}

// System types + versions are now fetched from GET /api/v1/system-types/
// (see loadAll below) instead of being hardcoded here. `systemTypeMap`
// state is shaped identically to the old constant: { [code]: { enum, versions } }.

// ─── Shared helpers ────────────────────────────────────────────────

function matchSystemCategory(osVersion: string | undefined, typeMap: Record<string, { enum: string; versions: string[] }>): string {
  if (!osVersion) return ''
  return Object.keys(typeMap).find((k) =>
      typeMap[k].versions.some((v) => osVersion.includes(v.split(' ')[0]))
  ) || ''
}

function getSystemTypeLabel(osVersion: string | undefined, typeMap: Record<string, { enum: string; versions: string[] }>): string {
  return matchSystemCategory(osVersion, typeMap) || '-'
}

function getAnalysisStatusLabel(status?: string | null, grade?: string | null): string {
  return healthGradeLabelFrom(status, grade, 'No data')
}

function getAnalysisStatusClass(status?: string | null, grade?: string | null): string {
  return healthGradeBadgeClass(status, grade)
}

// The output file's own GENERATED timestamp, as returned by the backend's
// `generated_at` field (derived from parsed_metrics.date server-side).
function outputGeneratedTime(analysis: any): number {
  return analysis?.generated_at ? new Date(analysis.generated_at).getTime() : 0
}


// Nil-state ring, same footprint as HealthRing, shown when the asset has no completed analysis yet
const NilHealthRing: FC<{ size?: number; strokeWidth?: number }> = ({ size = 72, strokeWidth = 6 }) => (
    <div
        className="rounded-full border-4 border-[#F1F5F9] flex items-center justify-center flex-shrink-0 mx-auto"
        style={{ width: size, height: size, borderWidth: strokeWidth }}
    >
      <span className="text-h2 text-[#94A3B8]">-</span>
    </div>
)
// ─── Danger Confirm Modal ─────────────────────────────────────────

const DangerConfirmModal: FC<{
  isOpen: boolean; title: string; description: string; confirmLabel: string
  nameToType: string; onConfirm: () => void; onCancel: () => void; loading?: boolean
}> = ({ isOpen, title, description, confirmLabel, nameToType, onConfirm, onCancel, loading }) => {
  const [nameInput, setNameInput] = useState('')
  const [confirmInput, setConfirmInput] = useState('')
  const canConfirm = nameInput === nameToType && confirmInput === 'delete'
  useEffect(() => { if (!isOpen) { setNameInput(''); setConfirmInput('') } }, [isOpen])
  if (!isOpen) return null
  return (
      <div className="fixed inset-0 z-[520] flex items-center justify-center p-4">
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onCancel} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 rounded-full bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
              <Trash2 size={18} className="text-[#EF4444]" />
            </div>
            <h2 className="text-h2 text-[#1E293B]">{title}</h2>
          </div>
          <p className="text-body text-[#64748B] mb-5">{description}</p>
          <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type the name <strong>{nameToType}</strong> to confirm</label>
              <Input type="text" className="w-full" placeholder={nameToType} value={nameInput} onChange={(e) => setNameInput(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type <strong>delete</strong> to confirm</label>
              <Input type="text" className="w-full" placeholder="delete" value={confirmInput} onChange={(e) => setConfirmInput(e.target.value)} />
            </div>
          </div>
          <div className="flex items-center justify-end gap-3">
            <Button onClick={onCancel} variant="ghost">Cancel</Button>
            <button onClick={onConfirm} disabled={!canConfirm || loading}
                    className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
              {confirmLabel}
            </button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Inline Edit ──────────────────────────────────────────────────

const InlineEdit: FC<{ value: string; onSave: (v: string) => Promise<void>; onCancel: () => void }> = ({ value, onSave, onCancel }) => {
  const [val, setVal] = useState(value)
  const [saving, setSaving] = useState(false)
  const handleSave = async () => {
    if (!val.trim()) return
    setSaving(true)
    await onSave(val.trim())
    setSaving(false)
  }
  return (
      <div className="flex items-center gap-2">
        <Input type="text" className="flex-1 py-1" value={val} onChange={(e) => setVal(e.target.value)}
               onKeyDown={(e) => { if (e.key === 'Enter') handleSave(); if (e.key === 'Escape') onCancel() }} autoFocus />
        <button onClick={handleSave} disabled={saving || !val.trim()} className="p-1.5 rounded-md text-[#047857] hover:bg-[#ECFDF5]">
          {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
        </button>
        <button onClick={onCancel} className="p-1.5 rounded-md text-[#94A3B8] hover:bg-[#F1F5F9]"><X size={14} /></button>
      </div>
  )
}

// ─── Main Page ────────────────────────────────────────────────────

const ClientDetail: FC = () => {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState('business-units')
  const [client, setClient] = useState<ClientData | null>(null)
  const [businessUnits, setBusinessUnits] = useState<BusinessUnit[]>([])
  const [systemGroups, setSystemGroups] = useState<SystemGroup[]>([])
  const [assets, setAssets] = useState<Asset[]>([])
  const [systemTypeMap, setSystemTypeMap] = useState<Record<string, { enum: string; versions: string[] }>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [analysisActivity, setAnalysisActivity] = useState<any[]>([])

  const loadAll = useCallback(async () => {
    if (!id) return
    setLoading(true)
    setError('')
    try {
      const [clientRes, buRes, sgRes, assetRes, stRes] = await Promise.allSettled([
        apiFetch(`/api/v1/clients/${id}`),
        apiFetch(`/api/v1/clients/${id}/business-units`),
        apiFetch(`/api/v1/clients/${id}/system-groups`),
        apiFetchAll(`/api/v1/assets/?client_id=${id}`),
        apiFetch(`/api/v1/system-types/`),
      ])
      if (clientRes.status === 'fulfilled') setClient(clientRes.value)
      else { setError('Client not found'); setLoading(false); return }
      if (buRes.status === 'fulfilled') setBusinessUnits(buRes.value || [])
      if (sgRes.status === 'fulfilled') setSystemGroups(sgRes.value || [])
      if (stRes.status === 'fulfilled') {
        const types = stRes.value?.items || stRes.value || []
        const map: Record<string, { enum: string; versions: string[] }> = {}
        for (const t of types) {
          map[t.label] = { enum: t.category, versions: (t.versions || []).map((v: { label: string }) => v.label) }
        }
        setSystemTypeMap(map)
      }

      if (assetRes.status === 'fulfilled') {
        const rawAssets: Asset[] = assetRes.value || []

        // Enrich each asset with its own most-recently-GENERATED output file's analysis.
        const activityRows: any[] = []
        const enriched = await Promise.all(rawAssets.map(async (a) => {
          try {
            const analyses = await apiFetch(`/api/v1/analysis/by-asset/${a.id}`)
            const items = analyses?.items || analyses || []
            items.forEach((analysis: any, index: number) => {
              const grade = healthGradeFrom(analysis.overall_status, analysis.rulebook_grade)
              const gradeLabel = healthGradeLabelFrom(analysis.overall_status, analysis.rulebook_grade, 'Not assessed')
              activityRows.push({
                id: `analysis-${analysis.id || analysis.upload_id || a.id}-${index}`,
                type: grade === 'critical' ? 'CRITICAL' : grade === 'moderate' ? 'MODERATE' : grade === 'low' ? 'LOW' : grade === 'pass' ? 'PASS' : 'NOT_ASSESSED',
                description: `${a.hostname} analysis completed with ${gradeLabel} health${Number.isFinite(Number(analysis.overall_health_score)) ? ` (${Math.round(Number(analysis.overall_health_score))}/100)` : ''}`,
                user: 'Analysis engine',
                timestamp: analysis.completed_at || analysis.generated_at || analysis.created_at,
              })
            })
            const stored = displayedHealthScore(a.health_score, a.status)
            if (!items.length) {
              return { ...a, has_analysis: stored !== null, analysis_score: stored, analysis_status: stored === null ? null : a.status, analysis_grade: null, analysis_last_run: a.last_check || null }
            }
            const sorted = [...items].sort((x: any, y: any) => outputGeneratedTime(y) - outputGeneratedTime(x))
            const latest = sorted[0] as any
            const fromAnalysis = displayedHealthScore(latest.overall_health_score, latest.overall_status)
            return {
              ...a,
              has_analysis: true,
              analysis_score: fromAnalysis ?? stored,
              analysis_status: fromAnalysis === null ? a.status : latest.overall_status ?? null,
              analysis_grade: latest.rulebook_grade ?? null,
              analysis_last_run: latest.completed_at || latest.generated_at || a.last_check || null,
            }
          } catch {
            return { ...a, has_analysis: false, analysis_score: null, analysis_status: null, analysis_grade: null, analysis_last_run: null }
          }
        }))
        setAssets(enriched)
        setAnalysisActivity(activityRows.filter((row) => row.timestamp))
      }
    } catch (e: any) { setError(e.message) }
    finally { setLoading(false) }
  }, [id])

  useEffect(() => { loadAll() }, [loadAll])

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 size={32} className="animate-spin text-accent" /></div>
  if (error || !client) return (
      <div className="sh-card py-16 text-center">
        <AlertCircle size={48} className="mx-auto text-[#CBD5E1] mb-4" />
        <h3 className="text-h3 text-[#1E293B] mb-2">Client not found</h3>
        <p className="text-body text-[#64748B] mb-4">The client you are looking for does not exist.</p>
        <Button onClick={() => navigate('/clients')} variant="default">Back to Clients</Button>
      </div>
  )

  const address = client.address

  // Overall health = AVERAGE of each asset's score, where each asset's score
  // is its own most-recently-GENERATED output file's score (via generated_at).
  const assetsWithAnalysis = assets.filter((a) => a.has_analysis && typeof a.analysis_score === 'number')
  const overallHealth = assetsWithAnalysis.length
      ? Math.min(...assetsWithAnalysis.map((a) => a.analysis_score || 0))
      : null
  const overallSeverity = assetsWithAnalysis.length
      ? worstHealthGrade(assetsWithAnalysis.map((a) => healthGradeFrom(a.analysis_status, a.analysis_grade)))
      : 'not_assessed'

  return (
      <div className="space-y-6">
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <Button onClick={() => navigate('/clients')} className="text-[#64748B] text-sm flex items-center gap-1 mb-3 px-2 -ml-2" variant="ghost">
            <ArrowLeft size={14} /> Clients
          </Button>
          <div className="flex items-center gap-2 text-caption text-[#64748B] mb-2">
            <span className="cursor-pointer hover:text-[#0D9488]" onClick={() => navigate('/clients')}>Client Management</span>
            <ChevronRight size={12} />
            <span className="text-[#1E293B] font-medium">{client.name}</span>
          </div>
        </motion.div>

        {/* Overview */}
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="sh-card p-6">
          <div className="flex flex-col lg:flex-row gap-6">
            <div className="flex-1">
              <div className="flex items-center gap-3 mb-2">
                <h1 className="text-h1 text-[#1E293B]">{client.name}</h1>
                <StatusBadge severity={client.is_active ? 'active' : 'offline'} />
              </div>
              {client.industry && <span className="inline-block px-2 py-0.5 text-caption bg-[#F1F5F9] text-[#64748B] rounded-md mb-4">{client.industry}</span>}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-4">
                {(client.contact_name || client.contact_email || client.contact_phone) && (
                    <div className="flex items-start gap-3">
                      <div className="w-8 h-8 rounded-full bg-teal-50 flex items-center justify-center flex-shrink-0">
                        <Monitor size={14} className="text-teal-600" />
                      </div>
                      <div>
                        <p className="text-caption text-[#64748B]">Contact</p>
                        {client.contact_name && <p className="text-body-sm text-[#1E293B] font-medium">{client.contact_name}</p>}
                        {client.contact_email && <div className="flex items-center gap-1 mt-1"><Mail size={11} className="text-[#94A3B8]" /><span className="text-caption text-[#0D9488]">{client.contact_email}</span></div>}
                        {client.contact_phone && <div className="flex items-center gap-1 mt-0.5"><Phone size={11} className="text-[#94A3B8]" /><span className="text-caption text-[#64748B]">{client.contact_phone}</span></div>}
                      </div>
                    </div>
                )}
                {address && (address.street || address.city) && (
                    <div className="flex items-start gap-3">
                      <div className="w-8 h-8 rounded-full bg-blue-50 flex items-center justify-center flex-shrink-0">
                        <MapPin size={14} className="text-blue-600" />
                      </div>
                      <div>
                        <p className="text-caption text-[#64748B]">Address</p>
                        {address.street && <p className="text-body-sm text-[#1E293B]">{address.street}</p>}
                        {(address.city || address.state) && <p className="text-caption text-[#64748B]">{[address.city, address.state].filter(Boolean).join(', ')}</p>}
                        {address.country && <p className="text-caption text-[#64748B]">{address.country}</p>}
                      </div>
                    </div>
                )}
              </div>
            </div>
            <div className="lg:w-[300px] flex-shrink-0 grid grid-cols-2 gap-4">
              <div className="bg-[#F8FAFC] rounded-lg p-4 text-center">
                {overallHealth === null ? (
                    <NilHealthRing size={72} strokeWidth={6} />
                ) : (
                    <HealthRing score={overallHealth} severity={overallSeverity} size={72} strokeWidth={6} />
                )}
                <p className="text-caption text-[#64748B] mt-2">Worst system score</p>
              </div>
              <div className="bg-[#F8FAFC] rounded-lg p-4 text-center flex flex-col justify-center">
                <div className="text-mono-lg text-[#1E293B]">{assets.length}</div>
                <p className="text-caption text-[#64748B] mt-1">Assets</p>
              </div>
              <div className="bg-[#F8FAFC] rounded-lg p-4 text-center">
                <div className="text-mono-lg text-[#1E293B]">{businessUnits.length}</div>
                <p className="text-caption text-[#64748B] mt-1">Business Units</p>
              </div>
              <div className="bg-[#F8FAFC] rounded-lg p-4 text-center">
                <div className="text-mono-lg text-[#1E293B]">{systemGroups.length}</div>
                <p className="text-caption text-[#64748B] mt-1">System Groups</p>
              </div>
            </div>
          </div>
        </motion.div>

        {/* Tabs */}
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
          <Tabs value={activeTab} onValueChange={setActiveTab}>
            <TabsList className="bg-transparent border-b border-[#E2E8F0] rounded-none w-full h-auto p-0 gap-0">
              {[
                { value: 'business-units', label: 'Business Units', icon: FolderTree },
                { value: 'system-groups', label: 'System Groups', icon: Layers },
                { value: 'assets', label: 'Assets', icon: Monitor },
                { value: 'activity', label: 'Activity', icon: Activity },
              ].map((tab) => (
                  <TabsTrigger key={tab.value} value={tab.value}
                               className="rounded-none border-b-2 border-transparent data-[state=active]:border-b-accent data-[state=active]:text-accent data-[state=active]:shadow-none px-5 py-3 text-[#64748B] text-sm font-medium gap-2">
                    <tab.icon size={16} />{tab.label}
                  </TabsTrigger>
              ))}
            </TabsList>
            <TabsContent value="business-units" className="mt-6">
              <BusinessUnitsTab clientId={id!} businessUnits={businessUnits} onRefresh={loadAll} />
            </TabsContent>
            <TabsContent value="system-groups" className="mt-6">
              <SystemGroupsTab clientId={id!} systemGroups={systemGroups} businessUnits={businessUnits} onRefresh={loadAll} />
            </TabsContent>
            <TabsContent value="assets" className="mt-6">
              <AssetsTab clientId={id!} assets={assets} businessUnits={businessUnits} systemGroups={systemGroups} onRefresh={loadAll} systemTypeMap={systemTypeMap} />
            </TabsContent>
            <TabsContent value="activity" className="mt-6">
              <ActivityTab clientName={client.name} createdAt={client.created_at} clientId={id!} analysisActivity={analysisActivity} businessUnits={businessUnits} systemGroups={systemGroups} assets={assets} />
            </TabsContent>
          </Tabs>
        </motion.div>
      </div>
  )
}

// ─── Business Units Tab ───────────────────────────────────────────

const BusinessUnitsTab: FC<{ clientId: string; businessUnits: BusinessUnit[]; onRefresh: () => void }> = ({ clientId, businessUnits, onRefresh }) => {
  const { user } = useAuth()
  // Matches core-service clients.py's write_access exactly: business
  // units are admin-only to create/edit/delete, even for Operator.
  const canManage = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'
  const [adding, setAdding] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [editId, setEditId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<BusinessUnit | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const handleAdd = async () => {
    setSubmitted(true)
    if (!newName.trim()) return
    setSaving(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/business-units`, {
        method: 'POST',
        body: JSON.stringify({ name: newName.trim(), description: newDesc.trim() || undefined }),
      })
      setNewName(''); setNewDesc(''); setAdding(false); setSubmitted(false)
      onRefresh()
    } catch (e: any) { alert(e.message) } finally { setSaving(false) }
  }

  const handleEdit = async (bu: BusinessUnit, newName: string) => {
    await apiFetch(`/api/v1/clients/${clientId}/business-units/${bu.id}`, {
      method: 'PUT', body: JSON.stringify({ name: newName }),
    })
    setEditId(null); onRefresh()
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/business-units/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null); onRefresh()
    } catch (e: any) { alert(e.message) } finally { setDeleteLoading(false) }
  }

  const nameInvalid = submitted && !newName.trim()

  return (
      <div className="space-y-4">
        <div className="flex justify-end overflow-visible px-1 pb-1">
          {canManage && (
            <Button onClick={() => setAdding(true)} className="shrink-0 text-sm flex items-center gap-2" variant="default">
              <Plus size={14} /> Add Business Unit
            </Button>
          )}
        </div>
        {adding && (
            <div className="sh-card p-4 space-y-3 border-l-4 border-l-accent">
              <div>
                <label className="sh-label">Name <span className="text-[#EF4444]">*</span></label>
                <input type="text" className={`sh-input w-full ${nameInvalid ? 'border-[#EF4444] ring-1 ring-[#EF4444]' : ''}`}
                       placeholder="e.g. IT Operations" value={newName} onChange={(e) => setNewName(e.target.value)} autoFocus />
                {nameInvalid && <p className="text-xs text-[#EF4444] mt-1">Name is required</p>}
              </div>
              <div>
                <label className="sh-label">Description</label>
                <Input type="text" className="w-full" placeholder="Optional description"
                       value={newDesc} onChange={(e) => setNewDesc(e.target.value)} />
              </div>
              <div className="flex items-center gap-2">
                <Button onClick={handleAdd} disabled={saving} className="text-sm flex items-center gap-2" variant="default">
                  {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save
                </Button>
                <Button onClick={() => { setAdding(false); setNewName(''); setNewDesc(''); setSubmitted(false) }} className="text-sm" variant="ghost">Cancel</Button>
              </div>
            </div>
        )}
        {businessUnits.length === 0 && !adding ? (
            <div className="sh-card py-12 text-center">
              <FolderTree size={40} className="mx-auto text-[#CBD5E1] mb-3" />
              <p className="text-h3 text-[#1E293B] mb-1">No business units</p>
              <p className="text-body text-[#64748B]">Add business units to organise this client's systems.</p>
            </div>
        ) : (
            <div className="sh-card overflow-hidden">
              <table className="sh-table">
                <thead>
                <tr>
                  {['Name', 'Description', 'Created', ...(canManage ? ['Actions'] : [])].map((h) => (
                      <th key={h}>{h}</th>
                  ))}
                </tr>
                </thead>
                <tbody>
                {businessUnits.map((bu) => (
                    <tr key={bu.id}>
                      <td>
                        {editId === bu.id ? (
                            <InlineEdit value={bu.name} onSave={(v) => handleEdit(bu, v)} onCancel={() => setEditId(null)} />
                        ) : (
                            <p className="text-body-sm font-medium text-[#1E293B]">{bu.name}</p>
                        )}
                      </td>
                      <td className="text-[#64748B]">{bu.description || '-'}</td>
                      <td className="text-[#64748B]">{formatDate(bu.created_at)}</td>
                      {canManage && (
                        <td>
                          <div className="flex items-center gap-1">
                            <button onClick={() => setEditId(bu.id)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488]"><Pencil size={14} /></button>
                            <button onClick={() => setDeleteTarget(bu)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#EF4444]"><Trash2 size={14} /></button>
                          </div>
                        </td>
                      )}
                    </tr>
                ))}
                </tbody>
              </table>
            </div>
        )}
        <DangerConfirmModal isOpen={!!deleteTarget} title="Delete Business Unit"
                            description={`Deleting "${deleteTarget?.name}" will also delete all system groups and assets under it. This action cannot be undone.`}
                            confirmLabel="Delete Business Unit" nameToType={deleteTarget?.name || ''}
                            onConfirm={handleDelete} onCancel={() => setDeleteTarget(null)} loading={deleteLoading} />
      </div>
  )
}

// ─── System Groups Tab ────────────────────────────────────────────

const SystemGroupsTab: FC<{
  clientId: string; systemGroups: SystemGroup[]; businessUnits: BusinessUnit[]; onRefresh: () => void
}> = ({ clientId, systemGroups, businessUnits, onRefresh }) => {
  const { user } = useAuth()
  const canManage = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'
  const [showForm, setShowForm] = useState(false)
  const [buId, setBuId] = useState('')
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [editId, setEditId] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<SystemGroup | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const buInvalid = submitted && !buId
  const nameInvalid = submitted && !name.trim()

  const handleAdd = async () => {
    setSubmitted(true)
    if (!buId || !name.trim()) return
    setSaving(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/system-groups`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), description: desc.trim() || undefined, business_unit_id: buId }),
      })
      setShowForm(false); setBuId(''); setName(''); setDesc(''); setSubmitted(false)
      onRefresh()
    } catch (e: any) { alert(e.message) } finally { setSaving(false) }
  }

  const handleEdit = async (sg: SystemGroup, newName: string) => {
    await apiFetch(`/api/v1/clients/${clientId}/system-groups/${sg.id}`, {
      method: 'PUT', body: JSON.stringify({ name: newName }),
    })
    setEditId(null); onRefresh()
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/system-groups/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null); onRefresh()
    } catch (e: any) { alert(e.message) } finally { setDeleteLoading(false) }
  }

  const getBuName = (id: string) => businessUnits.find((b) => b.id === id)?.name || id

  if (businessUnits.length === 0) return (
      <div className="sh-card py-12 text-center">
        <Layers size={40} className="mx-auto text-[#CBD5E1] mb-3" />
        <p className="text-h3 text-[#1E293B] mb-1">No business units yet</p>
        <p className="text-body text-[#64748B]">Add at least one business unit before creating system groups.</p>
      </div>
  )

  return (
      <div className="space-y-4">
        <div className="flex justify-end">
          {canManage && (
            <Button onClick={() => setShowForm(true)} className="text-sm flex items-center gap-2" variant="default">
              <Plus size={14} /> Add System Group
            </Button>
          )}
        </div>
        {showForm && (
            <div className="sh-card p-4 space-y-3 border-l-4 border-l-accent">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="sh-label">Business Unit <span className="text-[#EF4444]">*</span></label>
                  <AppSelect className={`w-full ${buInvalid ? 'border-[#EF4444]' : ''}`} aria-label="Business unit"
                    value={buId} onValueChange={setBuId} placeholder="Select business unit..."
                    options={businessUnits.map((bu) => ({ value: bu.id, label: bu.name }))} />
                  {buInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                </div>
                <div>
                  <label className="sh-label">Group Name <span className="text-[#EF4444]">*</span></label>
                  <input type="text" className={`sh-input w-full ${nameInvalid ? 'border-[#EF4444] ring-1 ring-[#EF4444]' : ''}`}
                         placeholder="e.g. Database Cluster" value={name} onChange={(e) => setName(e.target.value)} />
                  {nameInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                </div>
              </div>
              <div>
                <label className="sh-label">Description</label>
                <Input type="text" className="w-full" placeholder="Optional description"
                       value={desc} onChange={(e) => setDesc(e.target.value)} />
              </div>
              <div className="flex items-center gap-2">
                <Button onClick={handleAdd} disabled={saving} className="text-sm flex items-center gap-2" variant="default">
                  {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save
                </Button>
                <Button onClick={() => { setShowForm(false); setBuId(''); setName(''); setDesc(''); setSubmitted(false) }} className="text-sm" variant="ghost">Cancel</Button>
              </div>
            </div>
        )}
        {systemGroups.length === 0 && !showForm ? (
            <div className="sh-card py-12 text-center">
              <Layers size={40} className="mx-auto text-[#CBD5E1] mb-3" />
              <p className="text-h3 text-[#1E293B] mb-1">No system groups</p>
              <p className="text-body text-[#64748B]">Create system groups under your business units.</p>
            </div>
        ) : (
            <div className="sh-card overflow-hidden">
              <table className="sh-table">
                <thead>
                <tr>
                  {['Group Name', 'Business Unit', 'Description', ...(canManage ? ['Actions'] : [])].map((h) => (
                      <th key={h}>{h}</th>
                  ))}
                </tr>
                </thead>
                <tbody>
                {systemGroups.map((sg) => (
                    <tr key={sg.id}>
                      <td>
                        {editId === sg.id ? (
                            <InlineEdit value={sg.name} onSave={(v) => handleEdit(sg, v)} onCancel={() => setEditId(null)} />
                        ) : (
                            <p className="text-body-sm font-medium text-[#1E293B]">{sg.name}</p>
                        )}
                      </td>
                      <td>
                        <span className="text-caption px-2 py-0.5 bg-[#F1F5F9] text-[#64748B] rounded-md">{getBuName(sg.business_unit_id)}</span>
                      </td>
                      <td className="text-[#64748B]">{sg.description || '-'}</td>
                      {canManage && (
                        <td>
                          <div className="flex items-center gap-1">
                            <button onClick={() => setEditId(sg.id)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488]"><Pencil size={14} /></button>
                            <button onClick={() => setDeleteTarget(sg)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#EF4444]"><Trash2 size={14} /></button>
                          </div>
                        </td>
                      )}
                    </tr>
                ))}
                </tbody>
              </table>
            </div>
        )}
        <DangerConfirmModal isOpen={!!deleteTarget} title="Delete System Group"
                            description={`Deleting "${deleteTarget?.name}" will also delete all assets under it. This action cannot be undone.`}
                            confirmLabel="Delete System Group" nameToType={deleteTarget?.name || ''}
                            onConfirm={handleDelete} onCancel={() => setDeleteTarget(null)} loading={deleteLoading} />
      </div>
  )
}

// ─── Assets Tab ───────────────────────────────────────────────────

interface AssetFormData {
  hostname: string
  machine_id: string
  os_version: string
  system_category: string
  business_unit_id: string
  system_group_id: string
}

const EMPTY_ASSET: AssetFormData = {
  hostname: '', machine_id: '', os_version: '', system_category: '',
  business_unit_id: '', system_group_id: '',
}

const AssetsTab: FC<{
  clientId: string; assets: Asset[]
  businessUnits: BusinessUnit[]; systemGroups: SystemGroup[]; onRefresh: () => void
  systemTypeMap: Record<string, { enum: string; versions: string[] }>
}> = ({ clientId, assets, businessUnits, systemGroups, onRefresh, systemTypeMap }) => {
  const navigate = useNavigate()
  const { user } = useAuth()
  // Matches assets.py's write_access: Operator can register assets like
  // an admin (just not create the client itself). Delete stays
  // admin-only everywhere, per the universal delete rule.
  const canAddAsset = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN' || user?.role === 'OPERATOR'
  const canDelete = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState<AssetFormData>(EMPTY_ASSET)
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [editTarget, setEditTarget] = useState<Asset | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<Asset | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const set = (f: keyof AssetFormData) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setForm((prev) => {
      const updated = { ...prev, [f]: e.target.value }
      if (f === 'business_unit_id') updated.system_group_id = ''
      return updated
    })
  }

  const filteredSGs = systemGroups.filter((sg) => sg.business_unit_id === form.business_unit_id)
  const availableVersions = form.system_category ? (systemTypeMap[form.system_category]?.versions || []) : []

  const hostnameInvalid = submitted && !form.hostname.trim()
  const machineIdInvalid = submitted && !form.machine_id.trim()
  const buInvalid = submitted && !form.business_unit_id
  const sgInvalid = submitted && !form.system_group_id
  const osInvalid = submitted && !form.os_version
  const systemCatInvalid = submitted && !form.system_category

  const handleSave = async () => {
    setSubmitted(true)
    if (!form.hostname.trim() || !form.machine_id.trim() || !form.business_unit_id ||
        !form.system_group_id || !form.os_version || !form.system_category) return
    setSaving(true)
    try {
      const systemTypeEnum = systemTypeMap[form.system_category]?.enum || 'other'
      const payload = {
        hostname: form.hostname.trim(),
        machine_id: form.machine_id.trim(),
        os_version: form.os_version,
        system_type: systemTypeEnum,
        system_group_id: form.system_group_id,
        tenant_id: clientId,
      }
      if (editTarget) {
        await apiFetch(`/api/v1/assets/${editTarget.id}`, { method: 'PUT', body: JSON.stringify(payload) })
        setEditTarget(null)
      } else {
        await apiFetch(`/api/v1/assets/`, { method: 'POST', body: JSON.stringify(payload) })
      }
      setShowForm(false); setForm(EMPTY_ASSET); setSubmitted(false)
      onRefresh()
    } catch (e: any) {
      alert(typeof e.message === 'string' ? e.message : 'Failed to save asset')
    } finally { setSaving(false) }
  }

  const openEdit = (asset: Asset) => {
    const sg = systemGroups.find((s) => s.id === asset.system_group_id)
    const cat = matchSystemCategory(asset.os_version, systemTypeMap)
    setForm({
      hostname: asset.hostname || '',
      machine_id: asset.machine_id || '',
      os_version: asset.os_version || '',
      system_category: cat,
      business_unit_id: sg?.business_unit_id || '',
      system_group_id: asset.system_group_id || '',
    })
    setEditTarget(asset)
    setShowForm(true)
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/assets/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null); onRefresh()
    } catch (e: any) { alert(e.message) } finally { setDeleteLoading(false) }
  }

  const getSGName = (id?: string) => systemGroups.find((s) => s.id === id)?.name || '-'
  const getBUName = (sgId?: string) => {
    const sg = systemGroups.find((s) => s.id === sgId)
    return businessUnits.find((b) => b.id === sg?.business_unit_id)?.name || '-'
  }

  const inp = (invalid: boolean) => `sh-input w-full ${invalid ? 'border-[#EF4444] ring-1 ring-[#EF4444]' : ''}`

  if (businessUnits.length === 0) return (
      <div className="sh-card py-12 text-center">
        <Monitor size={40} className="mx-auto text-[#CBD5E1] mb-3" />
        <p className="text-h3 text-[#1E293B] mb-1">No business units yet</p>
        <p className="text-body text-[#64748B]">Add at least one business unit and system group before registering assets.</p>
      </div>
  )

  if (systemGroups.length === 0) return (
      <div className="sh-card py-12 text-center">
        <Monitor size={40} className="mx-auto text-[#CBD5E1] mb-3" />
        <p className="text-h3 text-[#1E293B] mb-1">No system groups yet</p>
        <p className="text-body text-[#64748B]">Add at least one system group before registering assets.</p>
      </div>
  )

  return (
      <div className="space-y-4">
        <div className="flex justify-end">
          {canAddAsset && (
            <Button onClick={() => { setEditTarget(null); setForm(EMPTY_ASSET); setShowForm(true) }}
                    className="text-sm flex items-center gap-2" variant="default">
              <Plus size={14} /> Register Asset
            </Button>
          )}
        </div>

        {showForm && (
            <div className="sh-card p-5 space-y-4 border-l-4 border-l-accent">
              <h3 className="text-h3 text-[#1E293B]">{editTarget ? 'Edit Asset' : 'Register New Asset'}</h3>

              <div>
                <p className="text-xs font-semibold text-[#64748B]  mb-3">Location</p>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="sh-label">Business Unit <span className="text-[#EF4444]">*</span></label>
                    <AppSelect className={`w-full ${buInvalid ? 'border-[#EF4444]' : ''}`} aria-label="Business unit"
                      value={form.business_unit_id}
                      onValueChange={(v) => setForm((prev) => ({ ...prev, business_unit_id: v, system_group_id: '' }))}
                      placeholder="Select business unit..."
                      options={businessUnits.map((bu) => ({ value: bu.id, label: bu.name }))} />
                    {buInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                  <div>
                    <label className="sh-label">System Group <span className="text-[#EF4444]">*</span></label>
                    <AppSelect className={`w-full ${sgInvalid ? 'border-[#EF4444]' : ''}`} aria-label="System group"
                      value={form.system_group_id}
                      onValueChange={(v) => setForm((prev) => ({ ...prev, system_group_id: v }))}
                      disabled={!form.business_unit_id}
                      placeholder={form.business_unit_id ? 'Select system group...' : 'Select business unit first'}
                      options={filteredSGs.map((sg) => ({ value: sg.id, label: sg.name }))} />
                    {sgInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-[#64748B] mb-3">System information</p>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="sh-label">Hostname <span className="text-[#EF4444]">*</span></label>
                    <input type="text" className={inp(hostnameInvalid)} placeholder="e.g. aix-prod-01"
                           value={form.hostname} onChange={set('hostname')} />
                    {hostnameInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                  <div>
                    <label className="sh-label">Machine ID <span className="text-[#EF4444]">*</span></label>
                    <input type="text" className={inp(machineIdInvalid)} placeholder="e.g. 00AABBCCDDEE"
                           value={form.machine_id} onChange={set('machine_id')} />
                    {machineIdInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                  <div>
                    <label className="sh-label">System Type <span className="text-[#EF4444]">*</span></label>
                    <AppSelect className={`w-full ${systemCatInvalid ? 'border-[#EF4444]' : ''}`} aria-label="System type"
                      value={form.system_category}
                      onValueChange={(v) => setForm((prev) => ({ ...prev, system_category: v, os_version: '' }))}
                      placeholder="Select system type..."
                      options={Object.keys(systemTypeMap).map((t) => ({ value: t, label: t }))} />
                    {systemCatInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                  <div>
                    <label className="sh-label">OS Version <span className="text-[#EF4444]">*</span></label>
                    <AppSelect className={`w-full ${osInvalid ? 'border-[#EF4444]' : ''}`} aria-label="OS version"
                      value={form.os_version}
                      onValueChange={(v) => setForm((prev) => ({ ...prev, os_version: v }))}
                      disabled={!form.system_category}
                      placeholder={form.system_category ? 'Select OS version...' : 'Select system type first'}
                      options={availableVersions.map((v) => ({ value: v, label: v }))} />
                    {osInvalid && <p className="text-xs text-[#EF4444] mt-1">Required</p>}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2 pt-2">
                <Button onClick={handleSave} disabled={saving} className="text-sm flex items-center gap-2" variant="default">
                  {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
                  {editTarget ? 'Save Changes' : 'Register Asset'}
                </Button>
                <Button onClick={() => { setShowForm(false); setEditTarget(null); setForm(EMPTY_ASSET); setSubmitted(false) }}
                        className="text-sm" variant="ghost">Cancel</Button>
              </div>
            </div>
        )}

        {assets.length === 0 && !showForm ? (
            <div className="sh-card py-12 text-center">
              <Monitor size={40} className="mx-auto text-[#CBD5E1] mb-3" />
              <p className="text-h3 text-[#1E293B] mb-1">No assets registered</p>
              <p className="text-body text-[#64748B]">Register assets under system groups.</p>
            </div>
        ) : assets.length > 0 && (
            <div className="sh-card overflow-hidden">
              <div className="overflow-x-auto">
              <table className="sh-table min-w-[760px]">
                <thead>
                <tr>
                  {['Hostname', 'Machine ID', 'System Type', 'OS Version', 'Business Unit', 'System Group', 'Status', 'Actions'].map((h) => (
                      <th key={h}>{h}</th>
                  ))}
                </tr>
                </thead>
                <tbody>
                {assets.map((asset) => (
                    <tr key={asset.id}>
                      <td>{asset.hostname}</td>
                      <td className="text-[#64748B]">{asset.machine_id || '-'}</td>
                      <td className="text-[#64748B]">{getSystemTypeLabel(asset.os_version, systemTypeMap)}</td>
                      <td className="text-[#64748B]">{asset.os_version || '-'}</td>
                      <td className="text-[#64748B]">{getBUName(asset.system_group_id)}</td>
                      <td className="text-[#64748B]">{getSGName(asset.system_group_id)}</td>
                      <td>
                        {!asset.has_analysis ? (
                            <span className="inline-block px-2 py-0.5 text-caption rounded-md font-medium bg-[#F1F5F9] text-[#64748B]">No data</span>
                        ) : (
                            <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${getAnalysisStatusClass(asset.analysis_status, asset.analysis_grade)}`}>
                          {getAnalysisStatusLabel(asset.analysis_status, asset.analysis_grade)}
                        </span>
                        )}
                      </td>
                      <td>
                        <div className="flex items-center gap-1">
                          <button onClick={() => navigate(`/assets/${asset.id}`)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488]" title="View"><Eye size={14} /></button>
                          {canAddAsset && (
                            <button onClick={() => openEdit(asset)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488]" title="Edit"><Pencil size={14} /></button>
                          )}
                          {canDelete && (
                            <button onClick={() => setDeleteTarget(asset)} className="p-1.5 rounded-md text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#EF4444]" title="Delete"><Trash2 size={14} /></button>
                          )}
                        </div>
                      </td>
                    </tr>
                ))}
                </tbody>
              </table>
              </div>
            </div>
        )}

        <DangerConfirmModal isOpen={!!deleteTarget} title="Delete Asset"
                            description={`Are you sure you want to delete asset "${deleteTarget?.hostname}"? This permanently removes the asset and all diagnostic output files, analyses, metrics and alerts linked to it. This action cannot be undone.`}
                            confirmLabel="Delete Asset" nameToType={deleteTarget?.hostname || ''}
                            onConfirm={handleDelete} onCancel={() => setDeleteTarget(null)} loading={deleteLoading} />
      </div>
  )
}

// ─── Activity Tab ─────────────────────────────────────────────────

const ActivityTab: FC<{
  clientName: string
  createdAt: string
  clientId: string
  analysisActivity: any[]
  businessUnits: BusinessUnit[]
  systemGroups: SystemGroup[]
  assets: Asset[]
}> = ({ clientName, createdAt, clientId, analysisActivity, businessUnits, systemGroups, assets }) => {
  const [logs, setLogs] = useState<any[]>([])

  useEffect(() => {
    // Audit router is /api/v1/audit/. The previous /audit/logs URL silently
    // failed, which is why activity appeared empty during UAT.
    apiFetch('/api/v1/audit/?page_size=100')
      .then((data) => setLogs(data.items || []))
      .catch(() => setLogs([]))
  }, [])

  const CLIENT_ACTIVITY_RESOURCES = new Set(['client', 'business_unit', 'system_group', 'asset', 'diagnostic_upload', 'asset_analysis'])
  const clientLogs = logs.filter((l) => {
    const resourceType = String(l.resource_type || '').toLowerCase()
    if (!CLIENT_ACTIVITY_RESOURCES.has(resourceType)) return false
    const action = String(l.action || '').toLowerCase()
    if (!['create', 'update', 'delete'].includes(action)) return false
    const details = typeof l.details === 'string' ? l.details : JSON.stringify(l.details || {})
    const haystack = `${l.tenant_id || ''} ${l.resource_id || ''} ${resourceType} ${details}`.toLowerCase()
    return haystack.includes(clientId.toLowerCase()) || haystack.includes(clientName.toLowerCase())
  })

  const domainEvents: any[] = [
    ...businessUnits.flatMap((bu) => {
      const rows: any[] = []
      if (bu.created_at) rows.push({ id: `bu-created-${bu.id}`, type: 'CREATE', description: `Business unit "${bu.name}" was created`, user: 'Client administration', timestamp: bu.created_at })
      if (bu.updated_at && bu.created_at && new Date(bu.updated_at).getTime() - new Date(bu.created_at).getTime() > 1000) rows.push({ id: `bu-updated-${bu.id}`, type: 'UPDATE', description: `Business unit "${bu.name}" was updated`, user: 'Client administration', timestamp: bu.updated_at })
      return rows
    }),
    ...systemGroups.flatMap((sg) => {
      const rows: any[] = []
      if (sg.created_at) rows.push({ id: `sg-created-${sg.id}`, type: 'CREATE', description: `System group "${sg.name}" was created`, user: 'Client administration', timestamp: sg.created_at })
      if (sg.updated_at && sg.created_at && new Date(sg.updated_at).getTime() - new Date(sg.created_at).getTime() > 1000) rows.push({ id: `sg-updated-${sg.id}`, type: 'UPDATE', description: `System group "${sg.name}" was updated`, user: 'Client administration', timestamp: sg.updated_at })
      return rows
    }),
    ...assets.flatMap((asset) => {
      const rows: any[] = []
      if (asset.created_at) rows.push({ id: `asset-created-${asset.id}`, type: 'CREATE', description: `Asset "${asset.hostname}" was registered`, user: 'Asset management', timestamp: asset.created_at })
      if (asset.updated_at && asset.created_at && new Date(asset.updated_at).getTime() - new Date(asset.created_at).getTime() > 1000) rows.push({ id: `asset-updated-${asset.id}`, type: 'UPDATE', description: `Asset "${asset.hostname}" was updated`, user: 'Asset management', timestamp: asset.updated_at })
      return rows
    }),
  ]

  const auditedResourceIds = new Set(clientLogs.map((l) => String(l.resource_id || '')))
  const fallbackDomainEvents = domainEvents.filter((event) => {
    const id = String(event.id || '')
    const resourceId = id.replace(/^(bu|sg|asset)-(created|updated)-/, '')
    return !auditedResourceIds.has(resourceId)
  })

  const events = [
    { id: 'created', type: 'CREATE', description: `Client "${clientName}" was created`, user: 'System', timestamp: createdAt },
    ...fallbackDomainEvents,
    ...analysisActivity,
    ...clientLogs.map((l) => ({
      id: `audit-${l.id}`,
      type: String(l.action || 'ACTION').toUpperCase(),
      description: (() => {
        const d = typeof l.details === 'object' && l.details ? l.details : {}
        const action = String(l.action || 'updated').toLowerCase()
        const label = String(l.resource_type || 'activity').replaceAll('_', ' ')
        const name = d.client_name || d.name || d.hostname || d.filename
        const changedFields = d.changes && typeof d.changes === 'object' ? Object.keys(d.changes).filter((key) => d.changes[key] !== undefined) : []
        const changeText = action === 'update' && changedFields.length ? ` (${changedFields.map((key) => key.replaceAll('_', ' ')).join(', ')})` : ''
        return `${label.charAt(0).toUpperCase() + label.slice(1)}${name ? ` "${name}"` : ''} was ${action === 'create' ? 'created' : action === 'delete' ? 'deleted' : 'updated'}${changeText}`
      })(),
      user: l.user_email || 'System',
      timestamp: l.created_at || l.timestamp,
    })),
  ].filter((e) => e.timestamp)
    .filter((e, index, all) => all.findIndex(x => x.id === e.id) === index)
    .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())

  const getColor = (type: string) => ({ CREATE: 'bg-emerald-500', PASS: 'bg-emerald-500', HEALTHY: 'bg-emerald-500', LOW: 'bg-blue-500', MODERATE: 'bg-amber-500', WARNING: 'bg-amber-500', UPDATE: 'bg-amber-500', CRITICAL: 'bg-red-500', DELETE: 'bg-red-500', LOGIN: 'bg-blue-500' }[type] || 'bg-[#64748B]')
  const getIcon = (type: string) => type === 'CREATE' ? <CheckCircle size={12} /> : type === 'DELETE' ? <XCircle size={12} /> : <Activity size={12} />

  return (
      <div className="sh-card p-6">
        {events.length === 0 ? (
            <div className="text-center py-12">
              <Activity size={48} className="mx-auto text-[#CBD5E1] mb-4" />
              <p className="text-h3 text-[#1E293B] mb-2">No activity yet</p>
            </div>
        ) : (
            <div className="relative space-y-0 before:absolute before:left-[13px] before:top-3 before:bottom-3 before:w-[2px] before:bg-[#E2E8F0]">
              {events.map((event) => (
                  <div key={event.id} className="relative flex items-start gap-4 py-3">
                    <div className={`relative z-10 w-7 h-7 rounded-full ${getColor(event.type)} flex items-center justify-center text-white flex-shrink-0`}>
                      {getIcon(event.type)}
                    </div>
                    <div className="flex-1">
                      <p className="text-body-sm text-[#1E293B]">{event.description}</p>
                      <div className="flex items-center gap-2 mt-1">
                        <span className="text-caption text-[#64748B]">{event.user}</span>
                        <span className="text-caption text-[#94A3B8]">·</span>
                        <span className="text-caption text-[#94A3B8]">{formatRelativeTime(event.timestamp)}</span>
                      </div>
                    </div>
                  </div>
              ))}
            </div>
        )}
      </div>
  )
}

export default ClientDetail