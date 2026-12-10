import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useMemo, useEffect, useCallback } from 'react'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import type { FC } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  Plus, Search,
  ChevronDown, ChevronUp,
  Pencil, Eye, Settings, X, Loader2, AlertCircle, Save,
} from 'lucide-react'
import EmptyState from '@/components/EmptyState'
import HealthRing from '@/components/HealthRing'
import StatusBadge from '@/components/StatusBadge'
import { purgeCountdownLabel } from '@/utils/clientRetention'
import { useAuth } from '@/contexts/AuthContext'
import { displayedHealthScore, healthGradeBadgeClass, healthGradeFrom, healthGradeLabel, worstHealthGrade } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'
import { OverlayCloseButton } from '@/components/OverlayCloseButton'
import { Input } from '@/components/ui/input'




// ─── Types ───────────────────────────────────────────────────────

interface ClientRecord {
  id: string
  name: string
  industry?: string
  contact_name?: string
  contact_email?: string
  contact_phone?: string
  address?: {
    street?: string
    city?: string
    state?: string
    zip?: string
    country?: string
  }
  status: 'active' | 'inactive'
  health_score?: number | null
  health_average?: number | null
  health_severity?: string | null
  asset_count?: number
  business_units?: number
  system_groups?: number
  last_check?: string | null
  created_at: string
  is_active?: boolean
  purge_after?: string | null
}

interface AssetSummary {
  id: string
  tenant_id?: string
  status?: string | null
  health_score?: number | null
  health_severity?: string | null
  last_check?: string | null
}

// Same as ClientDetail.tsx's outputGeneratedTime, the output file's own
// GENERATED timestamp (not upload/analysis-run time), used to pick each
// asset's most-recent analysis.
function outputGeneratedTime(analysis: any): number {
  return analysis?.generated_at ? new Date(analysis.generated_at).getTime() : 0
}

interface ClientFormData {
  name: string
  industry: string
  contact_name: string
  contact_email: string
  contact_phone: string
  street: string
  city: string
  state: string
  zip: string
  country: string
}

const EMPTY_FORM: ClientFormData = {
  name: '', industry: '', contact_name: '', contact_email: '',
  contact_phone: '', street: '', city: '', state: '', zip: '', country: '',
}

const INDUSTRIES = [
  'Banking & Finance', 'Government', 'Technology', 'Healthcare',
  'Telecommunications', 'Energy & Utilities', 'Manufacturing',
  'Logistics', 'Consulting', 'Other',
]

const containerVariants = {
  hidden: {},
  show: { transition: { duration: 0.15 } },
}

const itemVariants = {
  hidden: { y: 4 },
  show: { y: 0, transition: { duration: 0.15, ease: [0.4, 0, 0.2, 1] as [number, number, number, number] } },
}

// ─── Field with validation ────────────────────────────────────────

const Field: FC<{
  label: string; required?: boolean; error?: boolean; errorMsg?: string
  children: React.ReactNode
}> = ({ label, required, error, errorMsg, children }) => (
    <div>
      <label className="sh-label">{label}{required && <span className="text-[#EF4444] ml-0.5">*</span>}</label>
      {children}
      {error && errorMsg && <p className="text-xs text-[#EF4444] mt-1">{errorMsg}</p>}
    </div>
)

const inp = (invalid: boolean) =>
    `sh-input w-full ${invalid ? 'border-[#EF4444] ring-1 ring-[#EF4444]' : ''}`

// ─── Nil-state ring placeholder ───────────────────────────────────
// Mirrors HealthRing's circular footprint and "Health" label so a client
// with no analysed assets yet renders a consistent-looking card instead
// of an empty gap where the ring used to be.

const NilHealthRing: FC<{ size?: number }> = ({ size = 64 }) => (
    <div
        className="rounded-full border-4 border-[#EFEBE4] flex items-center justify-center flex-shrink-0"
        style={{ width: size, height: size }}
    >
      <span className="text-h3 text-[#6B6560]">-</span>
    </div>
)

// ─── Add / Edit Client Modal ──────────────────────────────────────

interface ClientModalProps {
  isOpen: boolean
  onClose: () => void
  onSuccess: () => void
  editClient?: ClientRecord | null
}

const ClientModal: FC<ClientModalProps> = ({ isOpen, onClose, onSuccess, editClient }) => {
  const isEdit = !!editClient
  const [form, setForm] = useState<ClientFormData>(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isOpen) return
    if (editClient) {
      setForm({
        name: editClient.name || '',
        industry: editClient.industry || '',
        contact_name: editClient.contact_name || '',
        contact_email: editClient.contact_email || '',
        contact_phone: editClient.contact_phone || '',
        street: editClient.address?.street || '',
        city: editClient.address?.city || '',
        state: editClient.address?.state || '',
        zip: editClient.address?.zip || '',
        country: editClient.address?.country || '',
      })
    } else {
      setForm(EMPTY_FORM)
    }
    setSubmitted(false)
    setError('')
  }, [isOpen, editClient])

  const set = (field: keyof ClientFormData) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm((prev) => ({ ...prev, [field]: e.target.value }))

  const nameInvalid = submitted && !form.name.trim()
  const industryInvalid = submitted && !form.industry
  const contactNameInvalid = submitted && !form.contact_name.trim()
  const emailInvalid = submitted && (!form.contact_email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.contact_email))
  const phoneInvalid = submitted && !form.contact_phone.trim()
  const streetInvalid = submitted && !form.street.trim()
  const cityInvalid = submitted && !form.city.trim()
  const stateInvalid = submitted && !form.state.trim()
  const countryInvalid = submitted && !form.country.trim()

  const handleSubmit = async () => {
    setSubmitted(true)
    if (!form.name.trim() || !form.industry || !form.contact_name.trim() ||
        !form.contact_email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.contact_email) ||
        !form.contact_phone.trim() || !form.street.trim() || !form.city.trim() ||
        !form.state.trim() || !form.country.trim()) return

    setSaving(true)
    setError('')
    try {
      const payload = {
        name: form.name.trim(),
        industry: form.industry,
        contact_name: form.contact_name || undefined,
        contact_email: form.contact_email || undefined,
        contact_phone: form.contact_phone || undefined,
        address: (form.street || form.city || form.state || form.zip) ? {
          street: form.street || undefined,
          city: form.city || undefined,
          state: form.state || undefined,
          zip: form.zip || undefined,
          country: form.country || '',
        } : undefined,
      }
      if (isEdit) {
        await apiFetch(`/api/v1/clients/${editClient!.id}`, {
          method: 'PUT',
          body: JSON.stringify(payload),
        })
      } else {
        await apiFetch('/api/v1/clients/', {
          method: 'POST',
          body: JSON.stringify(payload),
        })
      }
      onSuccess()
      onClose()
    } catch (e: any) {
      setError(e.message || 'Failed to save client')
    } finally {
      setSaving(false)
    }
  }

  if (!isOpen) return null

  return (
      <div className="fixed inset-0 z-[500] flex items-center justify-center" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed inset-0 bg-black/50 " onClick={onClose} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    transition={{ duration: 0.2, ease: 'easeOut' }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[640px] max-h-[85vh] overflow-hidden z-10 mx-4">

          <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
            <h2 className="text-h2 text-[#1C1917]">{isEdit ? 'Edit Client' : 'Add New Client'}</h2>
            <OverlayCloseButton onClick={onClose} />
          </div>

          <div className="overflow-y-auto max-h-[calc(85vh-130px)] p-6 space-y-5">
            {error && (
                <div className="flex items-center gap-2 bg-[#FEF2F2] text-[#B91C1C] rounded-lg p-3 text-sm">
                  <AlertCircle size={16} />{error}
                </div>
            )}

            {/* Organization */}
            <div>
              <p className="text-xs font-semibold text-[#57534E]  mb-3">Organization</p>
              <div className="grid grid-cols-2 gap-4">
                <div className="col-span-2">
                  <Field label="Organization Name" required error={nameInvalid} errorMsg="Organization name is required">
                    <input type="text" className={inp(nameInvalid)} placeholder="e.g. Zenith Bank Plc"
                           value={form.name} onChange={set('name')} />
                  </Field>
                </div>
                <div className="col-span-2">
                  <Field label="Industry" required error={industryInvalid} errorMsg="Industry is required">
                    <AppSelect className={`w-full ${industryInvalid ? 'border-[#EF4444]' : ''}`} aria-label="Industry"
                      value={form.industry}
                      onValueChange={(v) => setForm((prev) => ({ ...prev, industry: v }))}
                      placeholder="Select industry..."
                      options={INDUSTRIES.map((i) => ({ value: i, label: i }))} />
                  </Field>
                </div>
              </div>
            </div>

            {/* Contact */}
            <div>
              <p className="text-xs font-semibold text-[#57534E]  mb-3">Contact Information</p>
              <div className="grid grid-cols-2 gap-4">
                <div className="col-span-2">
                  <Field label="Contact Name" required error={contactNameInvalid} errorMsg="Contact name is required">
                    <input type="text" className={inp(contactNameInvalid)} placeholder="Full name"
                           value={form.contact_name} onChange={set('contact_name')} />
                  </Field>
                </div>
                <Field label="Contact Email" required error={emailInvalid} errorMsg="Valid email is required">
                  <input type="email" className={inp(emailInvalid)} placeholder="contact@company.com"
                         value={form.contact_email} onChange={set('contact_email')} />
                </Field>
                <Field label="Contact Phone" required error={phoneInvalid} errorMsg="Phone number is required">
                  <input type="tel" className={inp(phoneInvalid)} placeholder="+1 202 555 0142"
                         value={form.contact_phone} onChange={set('contact_phone')} />
                </Field>
              </div>
            </div>

            {/* Address */}
            <div>
              <p className="text-xs font-semibold text-[#57534E]  mb-3">Address</p>
              <div className="grid grid-cols-2 gap-4">
                <div className="col-span-2">
                  <Field label="Street Address" required error={streetInvalid} errorMsg="Street address is required">
                    <input type="text" className={inp(streetInvalid)} placeholder="123 Victoria Island"
                           value={form.street} onChange={set('street')} />
                  </Field>
                </div>
                <Field label="City" required error={cityInvalid} errorMsg="City is required">
                  <input type="text" className={inp(cityInvalid)} placeholder="City"
                         value={form.city} onChange={set('city')} />
                </Field>
                <Field label="State" required error={stateInvalid} errorMsg="State is required">
                  <input type="text" className={inp(stateInvalid)} placeholder="Region"
                         value={form.state} onChange={set('state')} />
                </Field>
                <Field label="ZIP Code">
                  <Input type="text" className="w-full" placeholder="101001"
                         value={form.zip} onChange={set('zip')} />
                </Field>
                <Field label="Country" required error={countryInvalid} errorMsg="Country is required">
                  <input type="text" className={inp(countryInvalid)}
                         value={form.country} onChange={set('country')} />
                </Field>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#EFEBE4]">
            <Button onClick={onClose} variant="ghost">Cancel</Button>
            <Button onClick={handleSubmit} disabled={saving} className="flex items-center gap-2" variant="default">
              {saving ? <><Loader2 size={14} className="animate-spin" /> Saving...</> : <><Save size={14} />{isEdit ? 'Save Changes' : 'Add Client'}</>}
            </Button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Manage Client Modal (view details + quick actions) ───────────

const ManageModal: FC<{ client: ClientRecord | null; isOpen: boolean; onClose: () => void; onEdit: (c: ClientRecord) => void; canEdit: boolean }> =
    ({ client, isOpen, onClose, onEdit, canEdit }) => {
      if (!client || !isOpen) return null
      return (
          <div className="fixed inset-0 z-[500] flex items-center justify-center" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
            <div className="fixed inset-0 bg-black/50 " onClick={onClose} />
            <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                        transition={{ duration: 0.2, ease: 'easeOut' }}
                        className="relative bg-white rounded-card shadow-modal w-full max-w-[520px] z-10">
              <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
                <div>
                  <h2 className="text-h2 text-[#1C1917]">{client.name}</h2>
                  {client.industry && <p className="text-body-sm text-[#57534E] mt-0.5">{client.industry}</p>}
                </div>
                <OverlayCloseButton onClick={onClose} />
              </div>
              <div className="p-6 space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <p className="text-caption text-[#6B6560]">Contact</p>
                    <p className="text-sm text-[#1C1917] mt-0.5">{client.contact_name || '-'}</p>
                  </div>
                  <div>
                    <p className="text-caption text-[#6B6560]">Email</p>
                    <p className="text-sm text-[#171717] mt-0.5 truncate">{client.contact_email || '-'}</p>
                  </div>
                  <div>
                    <p className="text-caption text-[#6B6560]">Phone</p>
                    <p className="text-sm text-[#1C1917] mt-0.5">{client.contact_phone || '-'}</p>
                  </div>
                  <div>
                    <p className="text-caption text-[#6B6560]">Status</p>
                    <div className="mt-0.5"><StatusBadge severity={client.status === 'active' ? 'active' : 'offline'} /></div>
                  </div>
                  {client.address && (
                      <div className="col-span-2">
                        <p className="text-caption text-[#6B6560]">Address</p>
                        <p className="text-sm text-[#1C1917] mt-0.5">
                          {[client.address.street, client.address.city, client.address.state, client.address.country].filter(Boolean).join(', ')}
                        </p>
                      </div>
                  )}
                  <div>
                    <p className="text-caption text-[#6B6560]">Total Assets</p>
                    <p className="text-sm font-semibold text-[#1C1917] mt-0.5">{client.asset_count ?? 0}</p>
                  </div>
                  <div>
                    <p className="text-caption text-[#6B6560]">Health Score</p>
                    <p className="text-sm font-semibold text-[#1C1917] mt-0.5">
                      {client.health_score === null || client.health_score === undefined ? (
                          <NilHealthRing size={64} />
                      ) : (
                          <HealthRing score={client.health_score} severity={client.health_severity} size={64} strokeWidth={5} />
                      )}</p>
                  </div>
                </div>
              </div>
              <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-[#EFEBE4]">
                <Button onClick={onClose} variant="ghost">Close</Button>
                {canEdit && (
                    <Button onClick={() => { onClose(); onEdit(client) }} className="flex items-center gap-2" variant="default">
                      <Pencil size={14} /> Edit Client
                    </Button>
                )}
              </div>
            </motion.div>
          </div>
      )
    }

// ─── Client directory row pieces ──────────────────────────────────

// Wide layouts: client, contact, assets, health, last check, actions. Below xl each row stacks.
const ROW_GRID = 'xl:grid xl:grid-cols-[minmax(0,2fr)_minmax(0,1.8fr)_72px_120px_96px_96px] xl:items-center xl:gap-x-6'

function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`
}

const RowAction: FC<{ label: string; title: string; onClick: () => void; children: React.ReactNode }> =
    ({ label, title, onClick, children }) => (
        <button
            type="button"
            aria-label={label}
            title={title}
            onClick={(e) => { e.stopPropagation(); onClick() }}
            className="rounded-md p-1.5 text-[#57534E] transition-colors hover:bg-[#EFEBE4] hover:text-[#171717]"
        >
          {children}
        </button>
    )

// Score as a number with its grade in a soft pill, the way the Assets list
// shows health. With no analysed data yet, a quiet "No score" instead of a ring.
const ClientHealth: FC<{ score?: number | null; severity?: string | null }> = ({ score, severity }) => {
  if (score === null || score === undefined) {
    return <span className="text-[13px] text-[#6B6560]">No score</span>
  }
  const grade = healthGradeLabel(severity, 'Not assessed')
  return (
      <span className="inline-flex items-center gap-2">
        <span className="text-[14px] font-medium leading-none tabular-nums text-[#1C1917]">{score}</span>
        {grade !== 'Not assessed' && (
            <span className={`inline-block rounded-md px-2 py-0.5 text-[12px] font-medium ${healthGradeBadgeClass(severity)}`}>
              {grade}
            </span>
        )}
      </span>
  )
}

// ─── Main Page ────────────────────────────────────────────────────

const Clients: FC = () => {
  const navigate = useNavigate()
  const { user } = useAuth()
  // Matches backend's clients.py write_access exactly: only these two
  // roles can add/edit clients. Operator can view + add assets but not
  // touch the client record itself; Viewer/Auditor are view-only here.
  const canManageClients = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'
  const canCreateClients = user?.role === 'PLATFORM_ADMIN'
  const [clients, setClients] = useState<ClientRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [pageError, setPageError] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [filterStatus, setFilterStatus] = useState<'all' | 'active' | 'inactive' | 'deactivated'>('all')
  // Deactivated clients are left out of the default list and only load
  // under the Deactivated filter (client data retention).
  const [deactivatedClients, setDeactivatedClients] = useState<ClientRecord[] | null>(null)
  const [sortBy, setSortBy] = useState<'name' | 'health_score' | 'asset_count'>('name')
  const [expandedUnits, setExpandedUnits] = useState<Record<string, boolean>>({})
  const [showAddModal, setShowAddModal] = useState(false)
  const [editTarget, setEditTarget] = useState<ClientRecord | null>(null)
  const [manageTarget, setManageTarget] = useState<ClientRecord | null>(null)

  const loadClients = useCallback(async () => {
    setLoading(true)
    setPageError('')
    try {
      const clientList = await apiFetchAll('/api/v1/clients/')
      const allAssets: AssetSummary[] = await apiFetchAll('/api/v1/assets/').catch(() => [])

      // Same approach as ClientDetail.tsx: pull each asset's own
      // most-recently-GENERATED analysis directly, rather than trusting
      // asset.health_score/last_check, those are cached columns on the
      // assets table (written by the backend's sync step after each
      // analysis), which can lag behind the real analysis records. This
      // is the same live-data fetch ClientDetail already uses, so both
      // pages agree.
      const analysisByAsset = new Map<string, { score: number | null; severity: string | null; generatedAt: string | null }>()
      await Promise.all(
          allAssets.map(async (a) => {
            try {
              const analyses = await apiFetch(`/api/v1/analysis/by-asset/${a.id}`)
              const items = analyses?.items || analyses || []
              const stored = displayedHealthScore(a.health_score, a.status)
              if (!items.length) {
                analysisByAsset.set(a.id, { score: stored, severity: stored === null ? null : healthGradeFrom(a.status), generatedAt: a.last_check ?? null })
                return
              }
              const sorted = [...items].sort((x: any, y: any) => outputGeneratedTime(y) - outputGeneratedTime(x))
              const latest = sorted[0] as any
              const fromAnalysis = displayedHealthScore(latest.overall_health_score, latest.overall_status)
              analysisByAsset.set(a.id, {
                score: fromAnalysis ?? stored,
                severity: fromAnalysis === null ? (stored === null ? null : healthGradeFrom(a.status)) : healthGradeFrom(latest.overall_status, latest.rulebook_grade),
                generatedAt: latest.generated_at ?? a.last_check ?? null,
              })
            } catch {
              analysisByAsset.set(a.id, { score: null, severity: null, generatedAt: null })
            }
          })
      )

      const enriched = clientList.map((c: ClientRecord) => {
        const clientAssets = allAssets.filter((a) => a.tenant_id === c.id)
        const assetsWithAnalysis = clientAssets
            .map((a) => analysisByAsset.get(a.id))
            .filter((a): a is { score: number; severity: string | null; generatedAt: string | null } => !!a && typeof a.score === 'number')

        const health_average = assetsWithAnalysis.length
            ? Math.round(assetsWithAnalysis.reduce((sum, a) => sum + a.score, 0) / assetsWithAnalysis.length)
            : null
        const health_score = assetsWithAnalysis.length
            ? Math.min(...assetsWithAnalysis.map((a) => a.score))
            : null

        const health_severity = assetsWithAnalysis.length
            ? worstHealthGrade(assetsWithAnalysis.map(a => a.severity))
            : null

        const last_check = assetsWithAnalysis.length
            ? assetsWithAnalysis.reduce((latest: string | null, a) =>
                    a.generatedAt && (!latest || new Date(a.generatedAt).getTime() > new Date(latest).getTime()) ? a.generatedAt : latest,
                null as string | null)
            : null

        return {
          ...c,
          asset_count: clientAssets.length,
          health_score,
          health_average,
          health_severity,
          last_check,
        }
      })
      setClients(enriched)
    } catch (e: any) {
      setPageError(e.message || 'Failed to load clients')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadClients() }, [loadClients])

  useEffect(() => {
    if (filterStatus !== 'deactivated') return
    let cancelled = false
    setDeactivatedClients(null)
    ;(async () => {
      try {
        const list: ClientRecord[] = await apiFetchAll('/api/v1/clients/?status=deactivated')
        const withCounts = await Promise.all(list.map(async (c) => {
          const clientAssets = await apiFetchAll(`/api/v1/assets/?client_id=${c.id}`).catch(() => [])
          return { ...c, asset_count: clientAssets.length, health_score: null, health_severity: null, last_check: null }
        }))
        if (!cancelled) setDeactivatedClients(withCounts)
      } catch (e: any) {
        if (!cancelled) { setDeactivatedClients([]); setPageError(e.message || 'Failed to load deactivated clients') }
      }
    })()
    return () => { cancelled = true }
  }, [filterStatus])

  const showingDeactivated = filterStatus === 'deactivated'
  const listLoading = loading || (showingDeactivated && deactivatedClients === null)
  const filteredClients = useMemo(() => {
    let result = filterStatus === 'deactivated' ? [...(deactivatedClients ?? [])] : [...clients]
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase()
      result = result.filter((c) =>
          c.name.toLowerCase().includes(q) ||
          (c.industry || '').toLowerCase().includes(q) ||
          (c.contact_name || '').toLowerCase().includes(q)
      )
    }
    if (filterStatus === 'active' || filterStatus === 'inactive') {
      const isActive = (c: ClientRecord) => (c.asset_count ?? 0) > 0
      result = result.filter((c) => filterStatus === 'active' ? isActive(c) : !isActive(c))
    }
    result.sort((a, b) => {
      if (sortBy === 'name') return a.name.localeCompare(b.name)
      if (sortBy === 'health_score') return (b.health_score ?? -1) - (a.health_score ?? -1)
      if (sortBy === 'asset_count') return (b.asset_count ?? 0) - (a.asset_count ?? 0)
      return 0
    })
    return result
  }, [clients, deactivatedClients, searchQuery, filterStatus, sortBy])

  const toggleUnits = (id: string) => setExpandedUnits((prev) => ({ ...prev, [id]: !prev[id] }))

  const clientsWithHealth = clients.filter((c) => typeof c.health_average === 'number')
  const avgHealthLabel = clientsWithHealth.length
      ? `${Math.round(clientsWithHealth.reduce((s, c) => s + (c.health_average ?? 0), 0) / clientsWithHealth.length)}%`
      : '-'

  const statCards = [
    { label: 'Total Clients', value: String(clients.length) },
    { label: 'Active Clients', value: String(clients.filter((c) => (c.asset_count ?? 0) > 0).length) },
    { label: 'Total Assets', value: String(clients.reduce((s, c) => s + (c.asset_count ?? 0), 0)) },
    { label: 'Avg Health', value: avgHealthLabel },
  ]

  return (
      <div className="space-y-6">
        {/* Header */}
        <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}
                    className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h1 className="text-h1 text-[#1C1917]">Client Management</h1>
            <p className="text-body text-[#57534E] mt-1">Manage client organizations and their assets</p>
          </div>
          {canCreateClients && (
              <Button onClick={() => { setEditTarget(null); setShowAddModal(true) }} className="flex items-center gap-2" variant="default">
                <Plus size={16} /> Add Client
              </Button>
          )}
        </motion.div>

        {/* Stats */}
        <motion.div variants={containerVariants} initial="hidden" animate="show"
                    className="grid grid-cols-2 xl:grid-cols-4 gap-x-6 gap-y-5">
          {statCards.map((stat) => (
              <motion.div key={stat.label} variants={itemVariants} className="sh-card flex h-full flex-col">
                <div className="text-[13px] text-[#57534E]">{stat.label}</div>
                <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1C1917]">{stat.value}</div>
              </motion.div>
          ))}
        </motion.div>

        {/* Search & Filter */}
        <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }} className="flex flex-wrap items-center gap-2">
          <div className="relative w-full max-w-full shrink-0 sm:w-72">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
            <Input type="text" placeholder="Search clients..." value={searchQuery}
                   onChange={(e) => setSearchQuery(e.target.value)} className="h-8 w-full rounded-lg pl-9" />
            {searchQuery && (
                <button type="button" onClick={() => setSearchQuery('')} className="absolute right-3 top-1/2 -translate-y-1/2 border-0 bg-transparent p-0 text-[#6B6560] hover:text-[#1C1917]">
                  <X size={14} />
                </button>
            )}
          </div>
          <AppSelect aria-label="Filter by status" value={filterStatus}
            onValueChange={(v) => setFilterStatus(v as any)}
            options={[
              { value: 'all', label: 'All Status' }, { value: 'active', label: 'Active' },
              { value: 'inactive', label: 'Inactive' },
              { value: 'deactivated', label: 'Deactivated' },
            ]} />
          <AppSelect aria-label="Sort by" value={sortBy}
            onValueChange={(v) => setSortBy(v as any)}
            options={[
              { value: 'name', label: 'Sort by Name' },
              { value: 'health_score', label: 'Sort by Health' },
              { value: 'asset_count', label: 'Sort by Assets' },
            ]} />
          {(filterStatus !== 'all' || searchQuery.length > 0) && (
            <ClearFiltersLink onClick={() => { setFilterStatus('all'); setSearchQuery('') }} />
          )}
        </motion.div>

        {pageError && (
            <div className="flex items-center gap-2 bg-[#FEF2F2] text-[#B91C1C] rounded-lg p-3 text-sm">
              <AlertCircle size={16} />{pageError}
            </div>
        )}

        {/* Loading */}
        {listLoading && (
            <div className="border-y border-[#E7E3DC]">
              {[...Array(5)].map((_, i) => (
                  <div key={i} className="flex animate-pulse items-center gap-6 border-b border-[#E7E3DC] py-4 last:border-b-0">
                    <div className="h-4 w-48 rounded bg-[#E7E3DC]" />
                    <div className="hidden h-3 w-40 rounded bg-[#EFEBE4] xl:block" />
                    <div className="hidden h-3 w-16 rounded bg-[#EFEBE4] xl:block" />
                  </div>
              ))}
            </div>
        )}

        {/* Client directory: one hairline-divided list, not a card grid. */}
        {!listLoading && filteredClients.length > 0 && (
            <motion.div variants={containerVariants} initial="hidden" animate="show">
              {/* Column labels, wide layouts only */}
              <div aria-hidden className={`${ROW_GRID} hidden border-b border-[#E7E3DC] pb-2 text-[12px] font-medium text-[#57534E] xl:grid`}>
                <span>Client</span>
                <span>Contact</span>
                <span className="text-right">Assets</span>
                <span>Health</span>
                <span>Last check</span>
                <span />
              </div>
              <ul className="border-t border-[#E7E3DC] xl:border-t-0">
                {filteredClients.map((client) => (
                    <motion.li key={client.id} variants={itemVariants}
                               className="group cursor-pointer border-b border-[#E7E3DC] transition-colors hover:bg-[#FAF9F6]"
                               onClick={() => navigate(`/clients/${client.id}`)}>
                      <div className={`${ROW_GRID} py-4 xl:py-3`}>
                        {/* Client */}
                        <div className="flex min-w-0 items-start justify-between gap-3 xl:block">
                          <div className="min-w-0">
                            <h3 className="truncate text-[14px] font-medium text-[#1C1917]">
                              <Link to={`/clients/${client.id}`} onClick={(e) => e.stopPropagation()} className="hover:underline" title={client.name}>
                                {client.name}
                              </Link>
                            </h3>
                            {client.is_active === false && (
                                <span className="mt-1 mr-1 inline-block rounded-full bg-[#F3E4E1] px-2 py-0.5 text-[12px] font-medium text-[#7A534E]">
                                  {purgeCountdownLabel(client.purge_after)}
                                </span>
                            )}
                            {client.industry && (
                                <span className="mt-1 inline-block rounded-md bg-[#EFEBE4] px-2 py-0.5 text-[12px] text-[#57534E]">
                                  {client.industry}
                                </span>
                            )}
                            {(client.business_units ?? 0) > 0 && (
                                <button onClick={(e) => { e.stopPropagation(); toggleUnits(client.id) }}
                                        className="mt-1 flex items-center gap-1 text-[12px] text-[#57534E] transition-colors hover:text-[#1C1917]">
                                  {pluralize(client.business_units ?? 0, 'business unit')}
                                  {expandedUnits[client.id] ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                                </button>
                            )}
                          </div>
                          {/* Health sits by the name on phones */}
                          <div className="shrink-0 xl:hidden">
                            <ClientHealth score={client.health_score} severity={client.health_severity} />
                          </div>
                        </div>

                        {/* Contact */}
                        <div className="mt-2 min-w-0 text-[13px] leading-5 xl:mt-0">
                          {client.contact_name && <p className="truncate text-[#1C1917]">{client.contact_name}</p>}
                          {client.contact_email && <p className="truncate text-[#57534E]">{client.contact_email}</p>}
                          {client.contact_phone && <p className="truncate text-[#57534E]">{client.contact_phone}</p>}
                        </div>

                        {/* Assets and last check share one line on phones */}
                        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] xl:contents">
                          <div className="tabular-nums text-[#1C1917] xl:text-right">
                            {pluralize(client.asset_count ?? 0, 'asset')}
                          </div>
                          <span aria-hidden className="text-[#A8A29E] xl:hidden">·</span>
                          <div className="hidden xl:block">
                            <ClientHealth score={client.health_score} severity={client.health_severity} />
                          </div>
                          <div className="text-[#57534E]">
                            <span className="mr-1 xl:hidden">Last check:</span>
                            {client.last_check ? formatRelativeTime(client.last_check) : 'Never'}
                          </div>
                        </div>

                        {/* Row actions: quiet standalone icons */}
                        <div className="mt-2 flex items-center gap-0.5 xl:mt-0 xl:justify-end">
                          <RowAction label={`View ${client.name}`} title="View details"
                                     onClick={() => navigate(`/clients/${client.id}`)}>
                            <Eye size={15} />
                          </RowAction>
                          <RowAction label={`Manage ${client.name}`} title="Manage"
                                     onClick={() => setManageTarget(client)}>
                            <Settings size={15} />
                          </RowAction>
                          {canManageClients && client.is_active !== false && (
                              <RowAction label={`Edit ${client.name}`} title="Edit client"
                                         onClick={() => { setEditTarget(client); setShowAddModal(true) }}>
                                <Pencil size={15} />
                              </RowAction>
                          )}
                        </div>
                      </div>
                    </motion.li>
                ))}
              </ul>
            </motion.div>
        )}

        {/* Empty State */}
        {!listLoading && filteredClients.length === 0 && !pageError && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <EmptyState
                title={showingDeactivated && !searchQuery ? 'No deactivated clients' : 'No clients found'}
                message={searchQuery ? 'Try adjusting your search or filter criteria' : showingDeactivated ? 'Deactivated clients appear here until their data is deleted' : 'Add your first client to get started'}
                action={!searchQuery && !showingDeactivated && canCreateClients ? { label: 'Add Client', onClick: () => setShowAddModal(true), icon: <Plus size={16} /> } : undefined}
              />
            </motion.div>
        )}

        {/* Add / Edit Modal */}
        <ClientModal
            isOpen={showAddModal}
            onClose={() => { setShowAddModal(false); setEditTarget(null) }}
            onSuccess={loadClients}
            editClient={editTarget}
        />

        {/* Manage Modal */}
        <ManageModal
            client={manageTarget}
            isOpen={!!manageTarget}
            onClose={() => setManageTarget(null)}
            onEdit={(c) => { setManageTarget(null); setEditTarget(c); setShowAddModal(true) }}
            canEdit={canManageClients}
        />
      </div>
  )
}

function formatRelativeTime(timestamp: string): string {
  const now = new Date()
  const then = new Date(timestamp)
  const diffMs = now.getTime() - then.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins}m ago`
  const diffHours = Math.floor(diffMins / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  return `${Math.floor(diffHours / 24)}d ago`
}

export default Clients