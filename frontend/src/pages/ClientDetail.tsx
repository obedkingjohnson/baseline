import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useEffect, useCallback, useMemo } from 'react'
import AppSelect from '@/components/AppSelect'
import AssetCard from '@/components/assets/AssetCard'
import ClientActivityFeed from '@/components/clients/ClientActivityFeed'
import type { FC, ReactNode } from 'react'
import { Link, useParams, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  ArrowLeft, Mail, Phone, MapPin, Monitor, Activity,
  ChevronRight, FolderTree, Layers,
  Pencil, Plus, Loader2, AlertCircle, Trash2, RotateCcw, Power,
} from 'lucide-react'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import EmptyState from '@/components/EmptyState'
import HealthRing from '@/components/HealthRing'
import StatusBadge from '@/components/StatusBadge'
import { useAuth } from '@/contexts/AuthContext'
import { buildClientActivity } from '@/utils/clientActivity'
import { displayedHealthScore, healthGradeFrom, healthGradeLabelFrom, worstHealthGrade } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DEFAULT_RETENTION_DAYS, daysUntilPurge, formatPurgeDate, purgeCountdownLabel, purgeDateFromNow,
} from '@/utils/clientRetention'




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
  // Client data retention: set while the client is deactivated.
  deactivated_at?: string | null; deactivated_by?: string | null; purge_after?: string | null
  retention_days?: number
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

// The output file's own GENERATED timestamp, as returned by the backend's
// `generated_at` field (derived from parsed_metrics.date server-side).
function outputGeneratedTime(analysis: any): number {
  return analysis?.generated_at ? new Date(analysis.generated_at).getTime() : 0
}


// Nil-state ring, same footprint as HealthRing, shown when the asset has no completed analysis yet
const NilHealthRing: FC<{ size?: number; strokeWidth?: number }> = ({ size = 72, strokeWidth = 6 }) => (
    <div
        className="rounded-full border-4 border-[#EFEBE4] flex items-center justify-center flex-shrink-0 mx-auto"
        style={{ width: size, height: size, borderWidth: strokeWidth }}
    >
      <span className="text-h2 text-[#6B6560]">-</span>
    </div>
)
// ─── Danger Confirm Modal ─────────────────────────────────────────

const DangerConfirmModal: FC<{
  isOpen: boolean; title: string; description: string; confirmLabel: string
  nameToType: string; onConfirm: () => void; onCancel: () => void; loading?: boolean
  // Optional extra copy under the description, and an error from the server.
  children?: ReactNode; error?: string
  // Keep the confirm button enabled and highlight each field that does not
  // match when it is pressed, instead of disabling the button.
  highlightOnSubmit?: boolean
}> = ({ isOpen, title, description, confirmLabel, nameToType, onConfirm, onCancel, loading, children, error, highlightOnSubmit }) => {
  const [nameInput, setNameInput] = useState('')
  const [confirmInput, setConfirmInput] = useState('')
  const [attempted, setAttempted] = useState(false)
  const nameOk = nameInput === nameToType
  const wordOk = confirmInput === 'delete'
  const canConfirm = nameOk && wordOk
  const nameInvalid = !!highlightOnSubmit && attempted && !nameOk
  const wordInvalid = !!highlightOnSubmit && attempted && !wordOk
  const invalidCls = 'border-[#EF4444] ring-1 ring-[#EF4444]'
  useEffect(() => { if (!isOpen) { setNameInput(''); setConfirmInput(''); setAttempted(false) } }, [isOpen])
  const handleConfirm = () => {
    setAttempted(true)
    if (canConfirm) onConfirm()
  }
  if (!isOpen) return null
  return (
      <div className="fixed inset-0 z-[520] flex items-center justify-center p-4">
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onCancel} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 rounded-lg bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
              <Trash2 size={18} className="text-[#EF4444]" />
            </div>
            <h2 className="text-h2 text-[#1C1917]">{title}</h2>
          </div>
          <p className={`text-body text-[#57534E] ${children ? 'mb-3' : 'mb-5'}`}>{description}</p>
          {children && <div className="mb-5">{children}</div>}
          <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type the name <strong>{nameToType}</strong> to confirm</label>
              <Input type="text" className={`w-full ${nameInvalid ? invalidCls : ''}`} placeholder={nameToType} value={nameInput}
                     aria-label={`Type ${nameToType} to confirm`} aria-invalid={nameInvalid || undefined}
                     onChange={(e) => setNameInput(e.target.value)} />
              {nameInvalid && <p className="mt-1 text-xs text-[#B91C1C]">Type the name exactly as shown.</p>}
            </div>
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type <strong>delete</strong> to confirm</label>
              <Input type="text" className={`w-full ${wordInvalid ? invalidCls : ''}`} placeholder="delete" value={confirmInput}
                     aria-label="Type delete to confirm" aria-invalid={wordInvalid || undefined}
                     onChange={(e) => setConfirmInput(e.target.value)} />
              {wordInvalid && <p className="mt-1 text-xs text-[#B91C1C]">Type delete in lower case.</p>}
            </div>
          </div>
          {error && (
              <div className="mb-4 flex items-center gap-2 rounded-lg bg-[#FEF2F2] p-3 text-sm text-[#B91C1C]">
                <AlertCircle size={16} className="flex-shrink-0" />{error}
              </div>
          )}
          <div className="flex items-center justify-end gap-3">
            <Button onClick={onCancel} variant="ghost">Cancel</Button>
            <button onClick={highlightOnSubmit ? handleConfirm : onConfirm} disabled={highlightOnSubmit ? !!loading : (!canConfirm || loading)}
                    className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
              {confirmLabel}
            </button>
          </div>
        </motion.div>
      </div>
  )
}

const Field: FC<{ label: string; required?: boolean; error?: string; children: ReactNode }> = ({ label, required, error, children }) => (
  <div>
    <label className="sh-label">
      {label}
      {required && <span className="text-[#EF4444]"> *</span>}
    </label>
    {children}
    {error && <p className="mt-1 text-xs text-[#B91C1C]">{error}</p>}
  </div>
)

const FormSheet: FC<{
  open: boolean
  title: string
  description: string
  submitLabel: string
  saving?: boolean
  onClose: () => void
  onSubmit: () => void
  children: ReactNode
}> = ({ open, title, description, submitLabel, saving, onClose, onSubmit, children }) => (
  <Sheet open={open} onOpenChange={(next) => { if (!next) onClose() }}>
    <SheetContent side="right" className="w-full gap-0 overflow-y-auto sm:max-w-lg">
      <SheetHeader>
        <SheetTitle className="text-[16px] font-medium text-[#1C1917]">{title}</SheetTitle>
        <SheetDescription className="text-[13px] text-[#57534E]">{description}</SheetDescription>
      </SheetHeader>
      <form
        className="flex min-h-0 flex-1 flex-col"
        onSubmit={(event) => { event.preventDefault(); onSubmit() }}
      >
        <div className="flex-1 space-y-4 px-6 pb-4">{children}</div>
        <SheetFooter className="flex-row justify-end gap-2 border-t border-[#E7E3DC]">
          <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="default" disabled={saving}>
            {saving && <Loader2 size={14} className="animate-spin" />}
            {submitLabel}
          </Button>
        </SheetFooter>
      </form>
    </SheetContent>
  </Sheet>
)

const inputClass = (invalid: boolean) => `sh-input w-full ${invalid ? 'border-[#B91C1C]' : ''}`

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
  const [auditLogs, setAuditLogs] = useState<any[]>([])
  const { user: currentUser } = useAuth()
  // Deactivate and restore are Platform Admin only (matches the API).
  const canRetain = currentUser?.role === 'PLATFORM_ADMIN'
  const [showDeactivate, setShowDeactivate] = useState(false)
  const [retentionBusy, setRetentionBusy] = useState(false)
  const [retentionError, setRetentionError] = useState('')

  const deactivateClient = async () => {
    if (!id) return
    setRetentionBusy(true)
    setRetentionError('')
    try {
      const updated = await apiFetch(`/api/v1/clients/${id}/deactivate`, { method: 'POST' })
      setClient((prev) => (prev ? { ...prev, ...updated } : updated))
      setShowDeactivate(false)
    } catch (e: any) {
      setRetentionError(e?.message || 'Could not deactivate the client.')
    } finally {
      setRetentionBusy(false)
    }
  }

  const restoreClient = async () => {
    if (!id) return
    setRetentionBusy(true)
    setRetentionError('')
    try {
      const updated = await apiFetch(`/api/v1/clients/${id}/restore`, { method: 'POST' })
      setClient((prev) => (prev ? { ...prev, ...updated } : updated))
    } catch (e: any) {
      setRetentionError(e?.message || 'Could not restore the client.')
    } finally {
      setRetentionBusy(false)
    }
  }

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
              const gradeLabel = healthGradeLabelFrom(analysis.overall_status, analysis.rulebook_grade, 'Not assessed')
              const score = Number(analysis.overall_health_score)
              activityRows.push({
                id: `analysis-${analysis.id || analysis.upload_id || a.id}-${index}`,
                assetId: a.id,
                hostname: a.hostname,
                detail: Number.isFinite(score) ? `${gradeLabel}, ${Math.round(score)}` : gradeLabel,
                timestamp: analysis.completed_at || analysis.generated_at || analysis.created_at,
                actor: 'System',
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

  useEffect(() => {
    if (!id) return
    apiFetch('/api/v1/audit/?page_size=100')
      .then((data) => setAuditLogs(data?.items || []))
      .catch(() => setAuditLogs([]))
  }, [id])

  const activityEvents = useMemo(() => buildClientActivity({
    clientId: id || '',
    clientName: client?.name || '',
    createdAt: client?.created_at,
    businessUnits,
    systemGroups,
    assets,
    analysis: analysisActivity,
    auditLogs,
  }), [id, client, businessUnits, systemGroups, assets, analysisActivity, auditLogs])

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 size={32} className="animate-spin text-accent" /></div>
  if (error || !client) return (
      <div className="sh-card py-16 text-center">
        <AlertCircle size={48} className="mx-auto text-[#CBD5E1] mb-4" />
        <h3 className="text-h3 text-[#1C1917] mb-2">Client not found</h3>
        <p className="text-body text-[#57534E] mb-4">The client you are looking for does not exist.</p>
        <Button onClick={() => navigate('/clients')} variant="default">Back to Clients</Button>
      </div>
  )

  const address = client.address
  const deactivated = !client.is_active
  const retentionDays = client.retention_days ?? DEFAULT_RETENTION_DAYS
  const purgeDate = formatPurgeDate(client.purge_after)
  const purgeDays = daysUntilPurge(client.purge_after)
  const restoreUntil = formatPurgeDate(purgeDateFromNow(retentionDays))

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
        <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}>
          <Button onClick={() => navigate('/clients')} className="text-[#57534E] text-sm flex items-center gap-1 mb-3 px-2 -ml-2" variant="ghost">
            <ArrowLeft size={14} /> Clients
          </Button>
          <div className="flex items-center gap-2 text-caption text-[#57534E] mb-2">
            <span className="cursor-pointer hover:text-[#171717]" onClick={() => navigate('/clients')}>Client Management</span>
            <ChevronRight size={12} />
            <span className="text-[#1C1917] font-medium">{client.name}</span>
          </div>
        </motion.div>

        {/* Deactivated notice: soft fill, no border */}
        {deactivated && (
            <div role="status" className="flex flex-col gap-3 rounded-lg bg-[#F3E4E1] p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <AlertCircle size={18} className="mt-0.5 flex-shrink-0 text-[#7A534E]" />
                <div className="text-[13px] leading-5 text-[#7A534E]">
                  <p className="font-medium text-[#5C3B36]">
                    {purgeDate
                        ? `This client is deactivated. All of its data will be permanently deleted on ${purgeDate}${purgeDays !== null ? ` (${purgeDays === 0 ? 'today' : `in ${purgeDays} ${purgeDays === 1 ? 'day' : 'days'}`})` : ''}.`
                        : 'This client is deactivated. It has no deletion date because it was deactivated before data retention was introduced.'}
                  </p>
                  <p className="mt-0.5">
                    Sign-in, collection, alerts, scheduled reports and uploads are stopped, and this page is read-only.
                    {purgeDate ? ` You can restore the client until ${purgeDate}. Collection tokens must be created again after a restore.` : ''}
                  </p>
                  {retentionError && <p className="mt-1 font-medium text-[#B91C1C]">{retentionError}</p>}
                </div>
              </div>
              {canRetain && (
                  <Button onClick={restoreClient} disabled={retentionBusy} className="flex-shrink-0 self-start sm:self-center">
                    {retentionBusy ? <Loader2 size={14} className="animate-spin" /> : <RotateCcw size={14} />}
                    Restore client
                  </Button>
              )}
            </div>
        )}

        {/* Overview */}
        <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }} className="sh-card p-6">
          <div className="flex flex-col lg:flex-row gap-6">
            <div className="flex-1">
              <div className="flex items-center gap-3 mb-2">
                <h1 className="text-h1 text-[#1C1917]">{client.name}</h1>
                {deactivated ? (
                    <span className="inline-flex items-center rounded-full bg-[#F3E4E1] px-2 py-0.5 text-xs font-medium text-[#7A534E]">
                      {purgeCountdownLabel(client.purge_after)}
                    </span>
                ) : (
                    <StatusBadge severity="active" />
                )}
              </div>
              {client.industry && <span className="inline-block px-2 py-0.5 text-caption bg-[#EFEBE4] text-[#57534E] rounded-md mb-4">{client.industry}</span>}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-4">
                {(client.contact_name || client.contact_email || client.contact_phone) && (
                    <div className="flex items-start gap-3">
                      <div className="w-8 h-8 rounded-lg bg-teal-50 flex items-center justify-center flex-shrink-0">
                        <Monitor size={14} className="text-teal-600" />
                      </div>
                      <div>
                        <p className="text-caption text-[#57534E]">Contact</p>
                        {client.contact_name && <p className="text-body-sm text-[#1C1917] font-medium">{client.contact_name}</p>}
                        {client.contact_email && <div className="flex items-center gap-1 mt-1"><Mail size={11} className="text-[#6B6560]" /><span className="text-caption text-[#171717]">{client.contact_email}</span></div>}
                        {client.contact_phone && <div className="flex items-center gap-1 mt-0.5"><Phone size={11} className="text-[#6B6560]" /><span className="text-caption text-[#57534E]">{client.contact_phone}</span></div>}
                      </div>
                    </div>
                )}
                {address && (address.street || address.city) && (
                    <div className="flex items-start gap-3">
                      <div className="w-8 h-8 rounded-lg bg-blue-50 flex items-center justify-center flex-shrink-0">
                        <MapPin size={14} className="text-blue-600" />
                      </div>
                      <div>
                        <p className="text-caption text-[#57534E]">Address</p>
                        {address.street && <p className="text-body-sm text-[#1C1917]">{address.street}</p>}
                        {(address.city || address.state) && <p className="text-caption text-[#57534E]">{[address.city, address.state].filter(Boolean).join(', ')}</p>}
                        {address.country && <p className="text-caption text-[#57534E]">{address.country}</p>}
                      </div>
                    </div>
                )}
              </div>
            </div>
            <div className="lg:w-[300px] flex-shrink-0 grid grid-cols-2 gap-4">
              <div className="bg-[#F7F5F2] rounded-lg p-4 text-center">
                {overallHealth === null ? (
                    <NilHealthRing size={72} strokeWidth={6} />
                ) : (
                    <HealthRing score={overallHealth} severity={overallSeverity} size={72} strokeWidth={6} />
                )}
                <p className="text-caption text-[#57534E] mt-2">Worst system score</p>
              </div>
              <div className="bg-[#F7F5F2] rounded-lg p-4 text-center flex flex-col justify-center">
                <div className="text-mono-lg text-[#1C1917]">{assets.length}</div>
                <p className="text-caption text-[#57534E] mt-1">Assets</p>
              </div>
              <div className="bg-[#F7F5F2] rounded-lg p-4 text-center">
                <div className="text-mono-lg text-[#1C1917]">{businessUnits.length}</div>
                <p className="text-caption text-[#57534E] mt-1">Business Units</p>
              </div>
              <div className="bg-[#F7F5F2] rounded-lg p-4 text-center">
                <div className="text-mono-lg text-[#1C1917]">{systemGroups.length}</div>
                <p className="text-caption text-[#57534E] mt-1">System Groups</p>
              </div>
            </div>
          </div>
        </motion.div>

        {/* Tabs */}
        <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}>
          <Tabs value={activeTab} onValueChange={setActiveTab}>
            <TabsList className="h-auto w-fit justify-start gap-6 bg-transparent p-0">
              {[
                { value: 'business-units', label: 'Business units', count: businessUnits.length, icon: FolderTree },
                { value: 'system-groups', label: 'System groups', count: systemGroups.length, icon: Layers },
                { value: 'assets', label: 'Assets', count: assets.length, icon: Monitor },
                { value: 'activity', label: 'Activity', count: activityEvents.length, icon: Activity },
              ].map((tab) => (
                  <TabsTrigger key={tab.value} value={tab.value}
                               className="h-auto flex-none gap-1.5 rounded-none border-x-0 border-t-0 border-b border-transparent bg-transparent px-0 py-2 text-[13px] font-medium text-[#57534E] shadow-none data-[state=active]:border-b-[#1C1917] data-[state=active]:bg-transparent data-[state=active]:text-[#1C1917] data-[state=active]:shadow-none">
                    <tab.icon size={14} />
                    {tab.label}
                    <span className="font-normal tabular-nums text-[#57534E]">{tab.count}</span>
                  </TabsTrigger>
              ))}
            </TabsList>
            <TabsContent value="business-units" className="mt-6">
              <BusinessUnitsTab readOnly={deactivated} clientId={id!} businessUnits={businessUnits} systemGroups={systemGroups} assets={assets} onRefresh={loadAll} />
            </TabsContent>
            <TabsContent value="system-groups" className="mt-6">
              <SystemGroupsTab readOnly={deactivated} clientId={id!} systemGroups={systemGroups} businessUnits={businessUnits} onRefresh={loadAll} />
            </TabsContent>
            <TabsContent value="assets" className="mt-6">
              <AssetsTab readOnly={deactivated} clientId={id!} assets={assets} businessUnits={businessUnits} systemGroups={systemGroups} onRefresh={loadAll} systemTypeMap={systemTypeMap} />
            </TabsContent>
            <TabsContent value="activity" className="mt-6">
              <ClientActivityFeed events={activityEvents} />
            </TabsContent>
          </Tabs>
        </motion.div>

        {/* Danger zone: Platform Admin, active clients only */}
        {canRetain && !deactivated && (
            <section aria-labelledby="client-danger-heading" className="sh-card p-6">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h2 id="client-danger-heading" className="text-h3 text-[#1C1917]">Deactivate client</h2>
                  <p className="mt-1 max-w-2xl text-[13px] text-[#57534E]">
                    Stops sign-in, collection, alerts, scheduled reports and uploads straight away. The client can be restored
                    for {retentionDays} days. After that, all of its data is permanently deleted.
                  </p>
                </div>
                <Button variant="destructive" className="flex-shrink-0 self-start sm:self-center"
                        onClick={() => { setRetentionError(''); setShowDeactivate(true) }}>
                  <Power size={14} /> Deactivate client
                </Button>
              </div>
            </section>
        )}

        <DangerConfirmModal
            isOpen={showDeactivate}
            title="Deactivate client"
            description={`Deactivating ${client.name} starts a ${retentionDays} day retention period.`}
            confirmLabel="Deactivate client"
            nameToType={client.name}
            onConfirm={deactivateClient}
            onCancel={() => { if (!retentionBusy) setShowDeactivate(false) }}
            loading={retentionBusy}
            error={retentionError}
            highlightOnSubmit
        >
          <div className="space-y-3 text-[13px] leading-5 text-[#57534E]">
            <div>
              <p className="font-medium text-[#1C1917]">What stops immediately</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                <li>Everyone in this client is signed out and cannot sign in or use API keys.</li>
                <li>Collection tokens and agent credentials are revoked.</li>
                <li>Alerts, notifications, scheduled reports and uploads stop.</li>
                <li>The client is hidden from dashboards and lists. Platform admins can still open it read-only.</li>
              </ul>
            </div>
            <p>
              You can restore it until <strong className="text-[#1C1917]">{restoreUntil}</strong>. Collection tokens must be created again after a restore.
            </p>
            <p>
              After that date, all of its data is permanently deleted: business units, system groups, assets, uploads and files,
              analyses, alerts, reports, schedules and users. The audit log is kept.
            </p>
          </div>
        </DangerConfirmModal>
      </div>
  )
}

// ─── Business Units Tab ───────────────────────────────────────────

const BusinessUnitsTab: FC<{
  clientId: string
  businessUnits: BusinessUnit[]
  systemGroups: SystemGroup[]
  assets: Asset[]
  onRefresh: () => void
  readOnly?: boolean
}> = ({ clientId, businessUnits, systemGroups, assets, onRefresh, readOnly }) => {
  const { user } = useAuth()
  const canManage = !readOnly && (user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN')
  const [openUnits, setOpenUnits] = useState<Record<string, boolean>>(() => (
    businessUnits[0] ? { [businessUnits[0].id]: true } : {}
  ))
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    const first = businessUnits[0]?.id
    if (!first) return {}
    return Object.fromEntries(systemGroups.filter((group) => group.business_unit_id === first).map((group) => [group.id, true]))
  })
  const [sheet, setSheet] = useState<null | { id?: string }>(null)
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [formError, setFormError] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<BusinessUnit | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const openAdd = () => {
    setSheet({})
    setName('')
    setDesc('')
    setSubmitted(false)
    setFormError('')
  }
  const openEdit = (unit: BusinessUnit) => {
    setSheet({ id: unit.id })
    setName(unit.name)
    setDesc(unit.description || '')
    setSubmitted(false)
    setFormError('')
  }
  const closeSheet = () => { setSheet(null); setSubmitted(false); setFormError('') }

  const handleSave = async () => {
    setSubmitted(true)
    if (!name.trim()) return
    setSaving(true)
    setFormError('')
    try {
      const body = JSON.stringify({ name: name.trim(), description: desc.trim() || undefined })
      if (sheet?.id) {
        await apiFetch(`/api/v1/clients/${clientId}/business-units/${sheet.id}`, { method: 'PUT', body })
      } else {
        await apiFetch(`/api/v1/clients/${clientId}/business-units`, { method: 'POST', body })
      }
      closeSheet()
      onRefresh()
    } catch (e: any) {
      setFormError(e.message || 'Could not save the business unit')
    } finally { setSaving(false) }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/business-units/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null)
      onRefresh()
    } catch (e: any) { setFormError(e.message || 'Could not delete the business unit') } finally { setDeleteLoading(false) }
  }

  const nameInvalid = submitted && !name.trim()

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        {canManage && (
          <Button onClick={openAdd} className="shrink-0 text-sm flex items-center gap-2" variant="default">
            <Plus size={14} /> Add Business Unit
          </Button>
        )}
      </div>
      {businessUnits.length === 0 ? (
        <EmptyState title="No business units" message="Add business units to organise this client's systems." />
      ) : (
        <div>
          {businessUnits.map((unit) => {
            const groups = systemGroups.filter((group) => group.business_unit_id === unit.id)
            const unitAssets = groups.reduce((count, group) => count + assets.filter((asset) => asset.system_group_id === group.id).length, 0)
            const open = !!openUnits[unit.id]
            return (
              <div key={unit.id} className="border-b border-[#E7E3DC]">
                <div className="flex items-center gap-2 py-3">
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenUnits((prev) => ({ ...prev, [unit.id]: !prev[unit.id] }))}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  >
                    <ChevronRight size={14} className={`shrink-0 text-[#57534E] transition-transform ${open ? 'rotate-90' : ''}`} />
                    <span className="truncate text-[14px] font-medium text-[#1C1917]">{unit.name}</span>
                    <span className="shrink-0 text-[13px] text-[#57534E]">
                      {groups.length} {groups.length === 1 ? 'group' : 'groups'}, {unitAssets} {unitAssets === 1 ? 'asset' : 'assets'}
                    </span>
                  </button>
                  {canManage && (
                    <div className="flex items-center">
                      <button type="button" aria-label={`Edit ${unit.name}`} onClick={() => openEdit(unit)} className="p-1.5 text-[#57534E] hover:text-[#171717]"><Pencil size={14} /></button>
                      <button type="button" aria-label={`Delete ${unit.name}`} onClick={() => setDeleteTarget(unit)} className="p-1.5 text-[#57534E] hover:text-[#B91C1C]"><Trash2 size={14} /></button>
                    </div>
                  )}
                </div>
                {open && (
                  <div className="pb-3 pl-6">
                    {unit.description && <p className="pb-2 text-[13px] text-[#44403C]">{unit.description}</p>}
                    {groups.length === 0 ? (
                      <p className="py-1 text-[13px] text-[#57534E]">No system groups in this business unit.</p>
                    ) : groups.map((group) => {
                      const groupAssets = assets.filter((asset) => asset.system_group_id === group.id)
                      const groupOpen = !!openGroups[group.id]
                      return (
                        <div key={group.id} className="py-1">
                          <button
                            type="button"
                            aria-expanded={groupOpen}
                            onClick={() => setOpenGroups((prev) => ({ ...prev, [group.id]: !prev[group.id] }))}
                            className="flex items-center gap-2 py-1 text-left"
                          >
                            <ChevronRight size={14} className={`shrink-0 text-[#57534E] transition-transform ${groupOpen ? 'rotate-90' : ''}`} />
                            <Layers size={14} className="shrink-0 text-[#6B6560]" />
                            <span className="text-[13px] text-[#1C1917]">{group.name}</span>
                            <span className="text-[13px] text-[#57534E]">{groupAssets.length} {groupAssets.length === 1 ? 'asset' : 'assets'}</span>
                          </button>
                          {groupOpen && (
                            <div className="pb-1 pl-6">
                              {groupAssets.length === 0 ? (
                                <p className="py-1 text-[13px] text-[#57534E]">No assets in this system group.</p>
                              ) : groupAssets.map((asset) => (
                                <div key={asset.id} className="flex items-center gap-2 py-1">
                                  <Monitor size={14} className="shrink-0 text-[#6B6560]" />
                                  <Link to={`/assets/${asset.id}`} className="text-[13px] font-medium text-[#1C1917] hover:underline">{asset.hostname}</Link>
                                  {asset.os_version && <span className="text-[13px] text-[#57534E]">{asset.os_version}</span>}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
      <FormSheet
        open={!!sheet}
        title={sheet?.id ? 'Edit business unit' : 'Add business unit'}
        description="Name the business unit and add a short note if it helps."
        submitLabel={sheet?.id ? 'Save changes' : 'Save'}
        saving={saving}
        onClose={closeSheet}
        onSubmit={handleSave}
      >
        <Field label="Name" required error={nameInvalid ? 'Name is required' : ''}>
          <input className={inputClass(nameInvalid)} value={name} onChange={(event) => setName(event.target.value)} autoFocus />
        </Field>
        <Field label="Description">
          <Input value={desc} onChange={(event) => setDesc(event.target.value)} placeholder="Optional description" />
        </Field>
        {formError && <p className="text-xs text-[#B91C1C]">{formError}</p>}
      </FormSheet>
      <DangerConfirmModal
        isOpen={!!deleteTarget}
        title="Delete Business Unit"
        description={`Deleting "${deleteTarget?.name}" will also delete all system groups and assets under it. This action cannot be undone.`}
        confirmLabel="Delete Business Unit"
        nameToType={deleteTarget?.name || ''}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
        loading={deleteLoading}
      />
    </div>
  )
}

// ─── System Groups Tab ────────────────────────────────────────────

const SystemGroupsTab: FC<{
  clientId: string
  systemGroups: SystemGroup[]
  businessUnits: BusinessUnit[]
  onRefresh: () => void
  readOnly?: boolean
}> = ({ clientId, systemGroups, businessUnits, onRefresh, readOnly }) => {
  const { user } = useAuth()
  const canManage = !readOnly && (user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN')
  const [sheet, setSheet] = useState<null | { id?: string }>(null)
  const [buId, setBuId] = useState('')
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [formError, setFormError] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<SystemGroup | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const openAdd = () => {
    setSheet({})
    setBuId(businessUnits[0]?.id || '')
    setName('')
    setDesc('')
    setSubmitted(false)
    setFormError('')
  }
  const openEdit = (group: SystemGroup) => {
    setSheet({ id: group.id })
    setBuId(group.business_unit_id)
    setName(group.name)
    setDesc(group.description || '')
    setSubmitted(false)
    setFormError('')
  }
  const closeSheet = () => { setSheet(null); setSubmitted(false); setFormError('') }

  const buInvalid = submitted && !sheet?.id && !buId
  const nameInvalid = submitted && !name.trim()

  const handleSave = async () => {
    setSubmitted(true)
    if ((!sheet?.id && !buId) || !name.trim()) return
    setSaving(true)
    setFormError('')
    try {
      if (sheet?.id) {
        await apiFetch(`/api/v1/clients/${clientId}/system-groups/${sheet.id}`, {
          method: 'PUT',
          body: JSON.stringify({ name: name.trim(), description: desc.trim() || undefined }),
        })
      } else {
        await apiFetch(`/api/v1/clients/${clientId}/system-groups`, {
          method: 'POST',
          body: JSON.stringify({ name: name.trim(), description: desc.trim() || undefined, business_unit_id: buId }),
        })
      }
      closeSheet()
      onRefresh()
    } catch (e: any) {
      setFormError(e.message || 'Could not save the system group')
    } finally { setSaving(false) }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/clients/${clientId}/system-groups/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null)
      onRefresh()
    } catch (e: any) { setFormError(e.message || 'Could not delete the system group') } finally { setDeleteLoading(false) }
  }

  const unitName = (unitId: string) => businessUnits.find((unit) => unit.id === unitId)?.name || 'Unknown unit'

  if (businessUnits.length === 0) {
    return <EmptyState title="No business units yet" message="Add at least one business unit before creating system groups." />
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        {canManage && (
          <Button onClick={openAdd} className="text-sm flex items-center gap-2" variant="default">
            <Plus size={14} /> Add System Group
          </Button>
        )}
      </div>
      {systemGroups.length === 0 ? (
        <EmptyState title="No system groups" message="Create system groups under your business units." />
      ) : (
        <div className="overflow-x-auto">
          <table className="sh-table min-w-[640px]">
            <thead>
              <tr>
                {['Group name', 'Business unit', 'Description', ...(canManage ? ['Actions'] : [])].map((heading) => (
                  <th key={heading}>{heading}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {systemGroups.map((group) => (
                <tr key={group.id}>
                  <td className="font-medium">{group.name}</td>
                  <td className="text-[#44403C]">{unitName(group.business_unit_id)}</td>
                  <td className="text-[#44403C]">{group.description || 'None'}</td>
                  {canManage && (
                    <td>
                      <div className="flex items-center">
                        <button type="button" aria-label={`Edit ${group.name}`} onClick={() => openEdit(group)} className="p-1.5 text-[#57534E] hover:text-[#171717]"><Pencil size={14} /></button>
                        <button type="button" aria-label={`Delete ${group.name}`} onClick={() => setDeleteTarget(group)} className="p-1.5 text-[#57534E] hover:text-[#B91C1C]"><Trash2 size={14} /></button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <FormSheet
        open={!!sheet}
        title={sheet?.id ? 'Edit system group' : 'Add system group'}
        description="A system group sits under one business unit."
        submitLabel={sheet?.id ? 'Save changes' : 'Save'}
        saving={saving}
        onClose={closeSheet}
        onSubmit={handleSave}
      >
        {sheet?.id ? (
          <Field label="Business unit">
            <p className="text-[13px] text-[#1C1917]">{unitName(buId)}</p>
          </Field>
        ) : (
          <Field label="Business unit" required error={buInvalid ? 'Business unit is required' : ''}>
            <AppSelect
              className={`w-full ${buInvalid ? 'border-[#B91C1C]' : ''}`}
              aria-label="Business unit"
              value={buId}
              onValueChange={setBuId}
              placeholder="Select business unit"
              options={businessUnits.map((unit) => ({ value: unit.id, label: unit.name }))}
            />
          </Field>
        )}
        <Field label="Group name" required error={nameInvalid ? 'Group name is required' : ''}>
          <input className={inputClass(nameInvalid)} value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Database cluster" />
        </Field>
        <Field label="Description">
          <Input value={desc} onChange={(event) => setDesc(event.target.value)} placeholder="Optional description" />
        </Field>
        {formError && <p className="text-xs text-[#B91C1C]">{formError}</p>}
      </FormSheet>
      <DangerConfirmModal
        isOpen={!!deleteTarget}
        title="Delete System Group"
        description={`Deleting "${deleteTarget?.name}" will also delete all assets under it. This action cannot be undone.`}
        confirmLabel="Delete System Group"
        nameToType={deleteTarget?.name || ''}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
        loading={deleteLoading}
      />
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
  clientId: string
  assets: Asset[]
  businessUnits: BusinessUnit[]
  systemGroups: SystemGroup[]
  onRefresh: () => void
  systemTypeMap: Record<string, { enum: string; versions: string[] }>
  readOnly?: boolean
}> = ({ clientId, assets, businessUnits, systemGroups, onRefresh, systemTypeMap, readOnly }) => {
  const navigate = useNavigate()
  const { user } = useAuth()
  const canAddAsset = !readOnly && (user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN' || user?.role === 'OPERATOR')
  const canDelete = !readOnly && (user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN')
  const [sheet, setSheet] = useState<null | { id?: string }>(null)
  const [form, setForm] = useState<AssetFormData>(EMPTY_ASSET)
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [formError, setFormError] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<Asset | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const filteredGroups = systemGroups.filter((group) => group.business_unit_id === form.business_unit_id)
  const availableVersions = form.system_category ? (systemTypeMap[form.system_category]?.versions || []) : []
  const hostnameInvalid = submitted && !form.hostname.trim()
  const machineIdInvalid = submitted && !form.machine_id.trim()
  const buInvalid = submitted && !form.business_unit_id
  const sgInvalid = submitted && !form.system_group_id
  const osInvalid = submitted && !form.os_version
  const systemCatInvalid = submitted && !form.system_category

  const closeSheet = () => { setSheet(null); setForm(EMPTY_ASSET); setSubmitted(false); setFormError('') }

  const openAdd = () => {
    setSheet({})
    setForm(EMPTY_ASSET)
    setSubmitted(false)
    setFormError('')
  }

  const openEdit = (asset: Asset) => {
    const group = systemGroups.find((item) => item.id === asset.system_group_id)
    setForm({
      hostname: asset.hostname || '',
      machine_id: asset.machine_id || '',
      os_version: asset.os_version || '',
      system_category: matchSystemCategory(asset.os_version, systemTypeMap),
      business_unit_id: group?.business_unit_id || '',
      system_group_id: asset.system_group_id || '',
    })
    setSheet({ id: asset.id })
    setSubmitted(false)
    setFormError('')
  }

  const handleSave = async () => {
    setSubmitted(true)
    if (!form.hostname.trim() || !form.machine_id.trim() || !form.business_unit_id
      || !form.system_group_id || !form.os_version || !form.system_category) return
    setSaving(true)
    setFormError('')
    try {
      const payload = {
        hostname: form.hostname.trim(),
        machine_id: form.machine_id.trim(),
        os_version: form.os_version,
        system_type: systemTypeMap[form.system_category]?.enum || 'other',
        system_group_id: form.system_group_id,
        tenant_id: clientId,
      }
      if (sheet?.id) {
        await apiFetch(`/api/v1/assets/${sheet.id}`, { method: 'PUT', body: JSON.stringify(payload) })
      } else {
        await apiFetch('/api/v1/assets/', { method: 'POST', body: JSON.stringify(payload) })
      }
      closeSheet()
      onRefresh()
    } catch (e: any) {
      setFormError(typeof e.message === 'string' ? e.message : 'Could not save the asset')
    } finally { setSaving(false) }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/assets/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null)
      onRefresh()
    } catch (e: any) { setFormError(e.message || 'Could not delete the asset') } finally { setDeleteLoading(false) }
  }

  const groupName = (id?: string) => systemGroups.find((group) => group.id === id)?.name || ''
  const unitName = (groupId?: string) => {
    const group = systemGroups.find((item) => item.id === groupId)
    return businessUnits.find((unit) => unit.id === group?.business_unit_id)?.name || ''
  }

  if (businessUnits.length === 0) {
    return <EmptyState title="No business units yet" message="Add at least one business unit and system group before registering assets." />
  }
  if (systemGroups.length === 0) {
    return <EmptyState title="No system groups yet" message="Add at least one system group before registering assets." />
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        {canAddAsset && (
          <Button onClick={openAdd} className="text-sm flex items-center gap-2" variant="default">
            <Plus size={14} /> Register Asset
          </Button>
        )}
      </div>
      {assets.length === 0 ? (
        <EmptyState title="No assets registered" message="Register assets under system groups." />
      ) : (
        <div className="grid grid-cols-1 items-stretch gap-4 md:grid-cols-2 xl:grid-cols-3">
          {assets.map((asset) => {
            const score = asset.has_analysis ? displayedHealthScore(asset.analysis_score, asset.analysis_status) : null
            const systemType = getSystemTypeLabel(asset.os_version, systemTypeMap)
            return (
              <AssetCard
                key={asset.id}
                hostname={asset.hostname}
                href={`/assets/${asset.id}`}
                status={asset.status}
                score={score}
                grade={asset.has_analysis ? getAnalysisStatusLabel(asset.analysis_status, asset.analysis_grade) : 'No data'}
                lastSample={asset.analysis_last_run ? formatRelativeTime(asset.analysis_last_run) : 'Never'}
                machineId={asset.machine_id}
                osVersion={asset.os_version}
                systemType={systemType === '-' ? undefined : systemType}
                businessUnit={unitName(asset.system_group_id)}
                systemGroup={groupName(asset.system_group_id)}
                onView={() => navigate(`/assets/${asset.id}`)}
                onEdit={canAddAsset ? () => openEdit(asset) : undefined}
                onDelete={canDelete ? () => setDeleteTarget(asset) : undefined}
              />
            )
          })}
        </div>
      )}
      <FormSheet
        open={!!sheet}
        title={sheet?.id ? 'Edit asset' : 'Register asset'}
        description="Place the asset in a system group and record how it identifies itself."
        submitLabel={sheet?.id ? 'Save changes' : 'Register asset'}
        saving={saving}
        onClose={closeSheet}
        onSubmit={handleSave}
      >
        <Field label="Business unit" required error={buInvalid ? 'Business unit is required' : ''}>
          <AppSelect
            className={`w-full ${buInvalid ? 'border-[#B91C1C]' : ''}`}
            aria-label="Business unit"
            value={form.business_unit_id}
            onValueChange={(value) => setForm((prev) => ({ ...prev, business_unit_id: value, system_group_id: '' }))}
            placeholder="Select business unit"
            options={businessUnits.map((unit) => ({ value: unit.id, label: unit.name }))}
          />
        </Field>
        <Field label="System group" required error={sgInvalid ? 'System group is required' : ''}>
          <AppSelect
            className={`w-full ${sgInvalid ? 'border-[#B91C1C]' : ''}`}
            aria-label="System group"
            value={form.system_group_id}
            onValueChange={(value) => setForm((prev) => ({ ...prev, system_group_id: value }))}
            disabled={!form.business_unit_id}
            placeholder={form.business_unit_id ? 'Select system group' : 'Select business unit first'}
            options={filteredGroups.map((group) => ({ value: group.id, label: group.name }))}
          />
        </Field>
        <Field label="Hostname" required error={hostnameInvalid ? 'Hostname is required' : ''}>
          <input className={inputClass(hostnameInvalid)} value={form.hostname} placeholder="e.g. aix-prod-01" onChange={(event) => setForm((prev) => ({ ...prev, hostname: event.target.value }))} />
        </Field>
        <Field label="Machine ID" required error={machineIdInvalid ? 'Machine ID is required' : ''}>
          <input className={inputClass(machineIdInvalid)} value={form.machine_id} placeholder="e.g. 00AABBCCDDEE" onChange={(event) => setForm((prev) => ({ ...prev, machine_id: event.target.value }))} />
        </Field>
        <Field label="System type" required error={systemCatInvalid ? 'System type is required' : ''}>
          <AppSelect
            className={`w-full ${systemCatInvalid ? 'border-[#B91C1C]' : ''}`}
            aria-label="System type"
            value={form.system_category}
            onValueChange={(value) => setForm((prev) => ({ ...prev, system_category: value, os_version: '' }))}
            placeholder="Select system type"
            options={Object.keys(systemTypeMap).map((type) => ({ value: type, label: type }))}
          />
        </Field>
        <Field label="OS version" required error={osInvalid ? 'OS version is required' : ''}>
          <AppSelect
            className={`w-full ${osInvalid ? 'border-[#B91C1C]' : ''}`}
            aria-label="OS version"
            value={form.os_version}
            onValueChange={(value) => setForm((prev) => ({ ...prev, os_version: value }))}
            disabled={!form.system_category}
            placeholder={form.system_category ? 'Select OS version' : 'Select system type first'}
            options={availableVersions.map((version) => ({ value: version, label: version }))}
          />
        </Field>
        {formError && <p className="text-xs text-[#B91C1C]">{formError}</p>}
      </FormSheet>
      <DangerConfirmModal
        isOpen={!!deleteTarget}
        title="Delete Asset"
        description={`Are you sure you want to delete asset "${deleteTarget?.hostname}"? This permanently removes the asset and all diagnostic output files, analyses, metrics and alerts linked to it. This action cannot be undone.`}
        confirmLabel="Delete Asset"
        nameToType={deleteTarget?.hostname || ''}
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
        loading={deleteLoading}
      />
    </div>
  )
}

export default ClientDetail
