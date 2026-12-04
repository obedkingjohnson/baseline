import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Plus, Search, Server, Wifi, WifiOff, AlertTriangle, Wrench,
  LayoutGrid, List, Monitor, X, Trash2, ChevronDown,
  Eye, Loader2, AlertCircle, CheckCircle2, XCircle,
} from 'lucide-react'
import HealthRing from '@/components/HealthRing'

import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import { useAuth } from '@/contexts/AuthContext'

import { apiFetch, apiFetchAll } from '@/utils/api'
import AppSelect from '@/components/AppSelect'
import { displayedHealthScore, healthGradeBadgeClass, healthGradeFrom, healthGradeLabelFrom, scoreWithExclusions } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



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

interface Asset {
  id: string
  hostname: string
  machine_id?: string
  os_version?: string
  system_type?: string
  status: string
  health_score?: number
  last_check?: string
  tenant_id?: string
  assessment_inputs?: { excluded_categories?: string[]; excluded_checks?: string[] } | null
  system_group_id?: string
  created_at?: string
  client_name?: string // enriched client-side
  // Analysis enrichment
  analysis_score?: number | null
  analysis_status?: string | null
  analysis_grade?: string | null
  analysis_last_run?: string | null
  has_analysis?: boolean
}

interface Client { id: string; name: string }

// Same shape ClientDetail.tsx already builds from GET /api/v1/system-types/
type SystemTypeMap = Record<string, { enum: string; versions: string[] }>

const containerVariants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { staggerChildren: 0.04 } },
}
const itemVariants = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0, transition: { duration: 0.25, ease: [0.4, 0, 0.2, 1] as [number, number, number, number] } },
}

function getStatusDotColor(status: string): string {
  switch (status) {
    case 'online': return 'bg-emerald-500'
    case 'warning': return 'bg-amber-500'
    case 'critical': return 'bg-red-500'
    case 'offline': return 'bg-[#6B7280]'
    case 'maintenance': return 'bg-blue-500'
    default: return 'bg-[#CBD5E1]'
  }
}

function getOSBadgeClass(os?: string): string {
  if (!os) return 'bg-[#F1F5F9] text-[#64748B]'
  const o = os.toLowerCase()
  if (o.includes('aix')) return 'bg-[#EFF6FF] text-[#1D4ED8]'
  if (o.includes('rhel')) return 'bg-[#FEF2F2] text-[#B91C1C]'
  if (o.includes('ubuntu') || o.includes('centos') || o.includes('debian') || o.includes('suse')) return 'bg-[#F3E8FF] text-[#7C3AED]'
  if (o.includes('san') || o.includes('netapp') || o.includes('emc') || o.includes('hpe') || o.includes('ibm')) return 'bg-[#CCFBF1] text-[#0F766E]'
  if (o.includes('cisco') || o.includes('juniper') || o.includes('fortinet') || o.includes('palo')) return 'bg-[#F1F5F9] text-[#475569]'
  return 'bg-[#F1F5F9] text-[#64748B]'
}

function getAnalysisStatusLabel(status?: string | null, grade?: string | null): string {
  return healthGradeLabelFrom(status, grade, 'Not assessed')
}

function getAnalysisStatusBadgeClass(status?: string | null, grade?: string | null): string {
  return healthGradeBadgeClass(status, grade)
}

// Same matching approach ClientDetail.tsx already uses: which system-type
// category (from GET /api/v1/system-types/) does this asset's os_version
// belong to, by checking whether it contains one of that category's
// known version labels.
function matchSystemCategory(osVersion: string | undefined, typeMap: SystemTypeMap): string {
  if (!osVersion) return ''
  return Object.keys(typeMap).find((k) =>
      typeMap[k].versions.some((v) => osVersion.includes(v.split(' ')[0]))
  ) || ''
}

// Nil-state ring, same footprint as HealthRing, shown when the asset has no completed analysis yet
const NilHealthRing: FC<{ size?: number; strokeWidth?: number }> = ({ size = 64, strokeWidth = 6 }) => (
    <div
        className="rounded-full border-4 border-[#F1F5F9] flex items-center justify-center flex-shrink-0"
        style={{ width: size, height: size, borderWidth: strokeWidth }}
    >
      <span className="text-h3 text-[#94A3B8]">-</span>
    </div>
)

// The output file's own GENERATED timestamp, as returned by the backend's
// `generated_at` field (derived from parsed_metrics.date server-side).
// This is NOT created_at (upload time) or completed_at (analysis-run time).
function outputGeneratedTime(analysis: any): number {
  return analysis?.generated_at ? new Date(analysis.generated_at).getTime() : 0
}

// ─── Delete Confirm Modal ─────────────────────────────────────────

const DeleteModal: FC<{
  asset: Asset | null
  onConfirm: () => void
  onCancel: () => void
  loading: boolean
}> = ({ asset, onConfirm, onCancel, loading }) => {
  const [nameInput, setNameInput] = useState('')
  const [confirmInput, setConfirmInput] = useState('')

  useEffect(() => {
    if (!asset) { setNameInput(''); setConfirmInput('') }
  }, [asset])

  if (!asset) return null
  const canConfirm = nameInput === asset.hostname && confirmInput === 'delete'

  return (
      <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
        <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={onCancel} />
        <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                    className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-10 h-10 rounded-full bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
              <Trash2 size={18} className="text-[#EF4444]" />
            </div>
            <h2 className="text-h2 text-[#1E293B]">Delete Asset</h2>
          </div>
          <p className="text-body text-[#64748B] mb-5">
            This will permanently delete asset <strong>{asset.hostname}</strong> and all associated data. This action cannot be undone.
          </p>
          <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">
                Type the hostname <strong>{asset.hostname}</strong> to confirm
              </label>
              <Input type="text" className="w-full" placeholder={asset.hostname}
                     value={nameInput} onChange={(e) => setNameInput(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium text-[#B91C1C] mb-1 block">
                Type <strong>delete</strong> to confirm
              </label>
              <Input type="text" className="w-full" placeholder="delete"
                     value={confirmInput} onChange={(e) => setConfirmInput(e.target.value)} />
            </div>
          </div>
          <div className="flex items-center justify-end gap-3">
            <Button onClick={onCancel} variant="ghost">Cancel</Button>
            <button onClick={onConfirm} disabled={!canConfirm || loading}
                    className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
              Delete Asset
            </button>
          </div>
        </motion.div>
      </div>
  )
}

// ─── Main Page ────────────────────────────────────────────────────

const Assets: FC = () => {
  const navigate = useNavigate()
  const { user } = useAuth()
  const canAddAsset = user?.role !== 'READ_ONLY' && user?.role !== 'AUDITOR'
  const canDelete = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'
  const [assets, setAssets] = useState<Asset[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [systemTypeMap, setSystemTypeMap] = useState<SystemTypeMap>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedStatus, setSelectedStatus] = useState('all')
  const [selectedOS, setSelectedOS] = useState('all')
  const [selectedClient, setSelectedClient] = useState('all')
  const [selectedSystemType, setSelectedSystemType] = useState('all')
  const [showFilters, setShowFilters] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Asset | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [rawAssets, clientList, systemTypesData] = await Promise.all([
        apiFetchAll('/api/v1/assets/'),
        apiFetchAll('/api/v1/clients/').catch(() => []),
        apiFetch('/api/v1/system-types/').catch(() => ({ items: [] })),
      ])
      setClients(clientList)

      // Same shape as ClientDetail.tsx: { [code]: { enum: category, versions: [labels] } }
      const types = systemTypesData?.items || systemTypesData || []
      const typeMap: SystemTypeMap = {}
      for (const t of types) {
        typeMap[t.label] = { enum: t.category, versions: (t.versions || []).map((v: { label: string }) => v.label) }
      }
      setSystemTypeMap(typeMap)

      const clientMap = Object.fromEntries(clientList.map((c) => [c.id, c.name]))
      // Enrich with client name and most recent analysis (by output file's
      // own GENERATED date, via the backend's `generated_at` field)
      const enriched = await Promise.all(rawAssets.map(async (a) => {
        const base = { ...a, client_name: a.tenant_id ? clientMap[a.tenant_id] : undefined }
        try {
          const analyses = await apiFetch(`/api/v1/analysis/by-asset/${a.id}`)
          const items = analyses?.items || analyses || []
          if (!items.length) return { ...base, has_analysis: false, analysis_score: null, analysis_status: null, analysis_grade: null, analysis_last_run: null }
          const sorted = [...items].sort((x: any, y: any) => outputGeneratedTime(y) - outputGeneratedTime(x))
          const latest = sorted[0] as any
          const inputs = base.assessment_inputs || {}
          const adjusted = scoreWithExclusions(
            latest.scoring,
            Array.isArray(inputs.excluded_categories) ? inputs.excluded_categories.map(String) : [],
            Array.isArray(inputs.excluded_checks) ? inputs.excluded_checks.map(String) : [],
          )
          const headline = adjusted && adjusted.score !== null
            ? adjusted
            : adjusted && latest.scoring?.categories
              ? adjusted
              : null
          return {
            ...base,
            has_analysis: true,
            analysis_score: headline ? headline.score : (latest.overall_health_score ?? null),
            analysis_status: headline ? headline.severity : (latest.overall_status ?? null),
            analysis_grade: latest.rulebook_grade ?? null,
            analysis_last_run: latest.completed_at ?? null,
          }
        } catch {
          return { ...base, has_analysis: false, analysis_score: null, analysis_status: null, analysis_grade: null, analysis_last_run: null }
        }
      }))
      setAssets(enriched)
    } catch (e: any) {
      setError(e.message || 'Failed to load assets')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const filteredAssets = useMemo(() => {
    let result = [...assets]
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase()
      result = result.filter((a) =>
          a.hostname.toLowerCase().includes(q) ||
          (a.machine_id || '').toLowerCase().includes(q) ||
          (a.os_version || '').toLowerCase().includes(q) ||
          (a.client_name || '').toLowerCase().includes(q)
      )
    }
    if (selectedStatus !== 'all') {
      result = result.filter((a) => {
        if (selectedStatus === 'online') return a.has_analysis
        if (selectedStatus === 'offline') return !a.has_analysis
        if (selectedStatus === 'maintenance') return a.status === 'maintenance'
        return a.has_analysis && healthGradeFrom(a.analysis_status, a.analysis_grade) === selectedStatus
      })
    }
    if (selectedOS !== 'all') {
      result = result.filter((a) => matchSystemCategory(a.os_version, systemTypeMap) === selectedOS)
    }
    if (selectedClient !== 'all') {
      result = result.filter((a) => (a.tenant_id || '') === selectedClient)
    }
    if (selectedSystemType !== 'all') {
      result = result.filter((a) => (a.system_type || '').toUpperCase() === selectedSystemType.toUpperCase())
    }
    return result
  }, [assets, searchQuery, selectedStatus, selectedOS, selectedClient, selectedSystemType, systemTypeMap])

  // Online/Offline: derived from whether the asset has any linked analysis
  // result at all, not the stored asset.status field (which can go stale).
  // Pass, Low, Moderate and Critical are further gated on has_analysis, so an
  // asset with no data never counts as Pass just because analysis_status is
  // empty. Maintenance is a distinct, manually-set operational state.
  // Because these come from two different sources, the cards won't
  // necessarily sum to the total, that's expected, not a bug.
  const stats = useMemo(() => {
    const online = assets.filter((a) => a.has_analysis)
    const offline = assets.filter((a) => !a.has_analysis)
    const gradeOf = (a: Asset) => healthGradeFrom(a.analysis_status, a.analysis_grade)
    const maintenance = assets.filter((a) => a.status === 'maintenance')
    return {
      total: assets.length,
      online: online.length,
      offline: offline.length,
      maintenance: maintenance.length,
      pass: online.filter((a) => gradeOf(a) === 'pass').length,
      low: online.filter((a) => gradeOf(a) === 'low').length,
      moderate: online.filter((a) => gradeOf(a) === 'moderate').length,
      critical: online.filter((a) => gradeOf(a) === 'critical').length,
    }
  }, [assets])

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      await apiFetch(`/api/v1/assets/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null)
      await loadData()
    } catch (e: any) { alert(e.message) }
    finally { setDeleteLoading(false) }
  }

  const statCards = [
    { label: 'Total Assets', value: stats.total, sub: `across ${clients.length} clients`, icon: Server, color: 'text-teal-600', bg: 'bg-teal-50' },
    { label: 'Online', value: stats.online, sub: 'has analysis data', icon: Wifi, color: 'text-emerald-600', bg: 'bg-emerald-50' },
    { label: 'Offline', value: stats.offline, sub: 'no analysis yet', icon: WifiOff, color: 'text-[#64748B]', bg: 'bg-[#F1F5F9]' },
    { label: 'Acknowledged', value: stats.maintenance, sub: 'manually acknowledged', icon: Wrench, color: 'text-blue-600', bg: 'bg-blue-50' },
    { label: 'Pass', value: stats.pass, sub: 'within range', icon: CheckCircle2, color: 'text-emerald-600', bg: 'bg-emerald-50' },
    { label: 'Low', value: stats.low, sub: 'passing, low grade', icon: AlertTriangle, color: 'text-blue-600', bg: 'bg-blue-50' },
    { label: 'Moderate', value: stats.moderate, sub: 'needs review', icon: AlertTriangle, color: 'text-amber-600', bg: 'bg-amber-50' },
    { label: 'Critical', value: stats.critical, sub: 'needs attention', icon: XCircle, color: 'text-red-600', bg: 'bg-red-50' },
  ]

  const listColumns: Column<Asset>[] = [
    {
      key: 'hostname', header: 'Hostname', sortable: true,
      render: (row) => <span className="font-medium text-[#1E293B]">{row.hostname}</span>,
    },
    {
      key: 'machine_id', header: 'Machine ID', sortable: true,
      render: (row) => <span className="text-xs tabular-nums text-[#64748B]">{row.machine_id || '-'}</span>,
    },
    {
      key: 'client_name', header: 'Client', sortable: true,
      render: (row) => <span className="text-body-sm text-[#1E293B]">{row.client_name || '-'}</span>,
    },
    {
      key: 'os_version', header: 'OS Version', sortable: true,
      render: (row) => (
          <span className={`inline-block px-2 py-0.5 text-caption rounded-md ${getOSBadgeClass(row.os_version)}`}>
          {row.os_version || '-'}
        </span>
      ),
    },
    {
      key: 'health_score', header: 'Health', sortable: true,
      render: (row) => {
        const score = row.analysis_score
        if (score === null || score === undefined) return <span className="text-body-sm text-[#94A3B8]">-</span>
        return (
            <div className="flex items-center gap-2">
              <div className="w-16 h-1.5 rounded-full bg-[#F1F5F9] overflow-hidden">
                <div className={`h-full rounded-full ${healthGradeFrom(row.analysis_status, row.analysis_grade) === 'critical' ? 'bg-red-500' : healthGradeFrom(row.analysis_status, row.analysis_grade) === 'moderate' ? 'bg-amber-500' : healthGradeFrom(row.analysis_status, row.analysis_grade) === 'low' ? 'bg-blue-500' : healthGradeFrom(row.analysis_status, row.analysis_grade) === 'pass' ? 'bg-emerald-500' : 'bg-slate-300'}`}
                     style={{ width: `${score}%` }} />
              </div>
              <span className="text-body-sm font-medium text-[#1E293B] w-8">{score}</span>
            </div>
        )
      },
    },
    {
      key: 'status', header: 'Status', sortable: true,
      render: (row) => {
        if (!row.has_analysis) return <span className="text-caption text-[#94A3B8]">No data</span>
        return <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${getAnalysisStatusBadgeClass(row.analysis_status, row.analysis_grade)}`}>{getAnalysisStatusLabel(row.analysis_status, row.analysis_grade)}</span>
      },
    },
    {
      key: 'last_check', header: 'Last Check', sortable: true,
      render: (row) => <span className="text-caption text-[#64748B]">{row.analysis_last_run ? formatRelativeTime(row.analysis_last_run) : 'Never'}</span>,
    },
    {
      key: 'actions', header: '', sortable: false, width: '80px',
      render: (row) => (
          <div className="flex items-center gap-1">
            <button onClick={(e) => { e.stopPropagation(); navigate(`/assets/${row.id}`) }}
                    className="p-1.5 rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0D9488]"><Eye size={14} /></button>
            {canDelete && (
                <button onClick={(e) => { e.stopPropagation(); setDeleteTarget(row) }}
                        className="p-1.5 rounded-md text-[#64748B] hover:bg-[#FEF2F2] hover:text-[#EF4444]"><Trash2 size={14} /></button>
            )}
          </div>
      ),
    },
  ]

  return (
      <div className="space-y-6">
        {/* Header */}
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                    className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h1 className="text-h1 text-[#1E293B]">Asset Inventory</h1>
            <p className="text-body text-[#64748B] mt-1">All monitored systems across clients</p>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex items-center border border-[#E2E8F0] rounded-md overflow-hidden">
              <button onClick={() => setViewMode('grid')}
                      className={`p-2 transition-colors ${viewMode === 'grid' ? 'bg-[#0F172A] text-white' : 'bg-white text-[#64748B] hover:bg-[#F1F5F9]'}`}>
                <LayoutGrid size={16} />
              </button>
              <button onClick={() => setViewMode('list')}
                      className={`p-2 transition-colors ${viewMode === 'list' ? 'bg-[#0F172A] text-white' : 'bg-white text-[#64748B] hover:bg-[#F1F5F9]'}`}>
                <List size={16} />
              </button>
            </div>
            {canAddAsset && (
                <Button onClick={() => navigate('/clients')} className="flex items-center gap-2" variant="default">
                  <Plus size={16} /> Add Asset
                </Button>
            )}
          </div>
        </motion.div>

        {/* Stats, row 1: total/online/offline/maintenance, row 2: pass/low/moderate/critical. */}
        <motion.div variants={containerVariants} initial="hidden" animate="show"
                    className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-6">
          {statCards.map((stat) => (
              <motion.div key={stat.label} variants={itemVariants} className="sh-card flex h-full flex-col p-4">
                <div className="text-[13px] text-[#64748B]">{stat.label}</div>
                <div className={`mt-1 text-[22px] font-semibold tabular-nums ${stat.color}`}>{stat.value}</div>
                <div className="text-[12px] text-[#94A3B8]">{stat.sub}</div>
              </motion.div>
          ))}
        </motion.div>

        {/* Search & Filters */}
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.25, delay: 0.15 }} className="space-y-3">
          <div className="flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1 max-w-md">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
              <Input type="text" placeholder="Search hostname, machine ID, client..." value={searchQuery}
                     onChange={(e) => setSearchQuery(e.target.value)} className="w-full pl-9" />
              {searchQuery && (
                  <button onClick={() => setSearchQuery('')} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#1E293B]">
                    <X size={14} />
                  </button>
              )}
            </div>
            <Button onClick={() => setShowFilters(!showFilters)}
                    className={`text-sm flex items-center gap-1 ${showFilters ? 'border-accent text-accent' : ''}`} variant="outline">
              Filters <ChevronDown size={14} className={`transition-transform ${showFilters ? 'rotate-180' : ''}`} />
            </Button>
          </div>

          <AnimatePresence>
            {showFilters && (
                <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
                            exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.2 }} className="overflow-hidden">
                  <div className="sh-card p-4 flex flex-wrap gap-4">
                    <AppSelect aria-label="Filter by status" value={selectedStatus} onValueChange={setSelectedStatus}
                      options={[
                        { value: 'all', label: 'All Status' }, { value: 'online', label: 'Online' },
                        { value: 'pass', label: 'Pass' }, { value: 'low', label: 'Low' },
                        { value: 'moderate', label: 'Moderate' }, { value: 'critical', label: 'Critical' },
                        { value: 'offline', label: 'Offline' }, { value: 'maintenance', label: 'Acknowledged' },
                      ]} />
                    {/* Loaded dynamically from GET /api/v1/system-types/, same
                        source ClientDetail.tsx already uses , was previously a hardcoded list of 5 fixed options. */}
                    <AppSelect aria-label="Filter by OS type" value={selectedOS} onValueChange={setSelectedOS}
                      options={[
                        { value: 'all', label: 'All OS Types' },
                        ...Object.keys(systemTypeMap).map((code) => ({ value: code, label: code })),
                      ]} />
                    <AppSelect aria-label="Filter by client" value={selectedClient} onValueChange={setSelectedClient}
                      options={[{ value: 'all', label: 'All clients' }, ...clients.map((c) => ({ value: c.id, label: c.name }))]} />
                    <AppSelect aria-label="Filter by system type" value={selectedSystemType} onValueChange={setSelectedSystemType}
                      options={[{ value: 'all', label: 'All system types' }, ...[...new Set(assets.map((a) => a.system_type).filter(Boolean))].map((t) => ({ value: String(t), label: String(t) }))]} />
                    <Button onClick={() => { setSelectedStatus('all'); setSelectedOS('all'); setSelectedClient('all'); setSelectedSystemType('all'); setSearchQuery('') }}
                            className="text-sm" variant="ghost">Reset</Button>
                  </div>
                </motion.div>
            )}
          </AnimatePresence>
        </motion.div>

        {error && (
            <div className="flex items-center gap-2 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm">
              <AlertCircle size={16} />{error}
            </div>
        )}

        {loading ? (
            <div className="flex items-center justify-center h-48">
              <Loader2 size={32} className="animate-spin text-accent" />
            </div>
        ) : (
            <AnimatePresence mode="wait">
              {viewMode === 'grid' ? (
                  <motion.div key="grid" variants={containerVariants} initial="hidden" animate="show" exit={{ opacity: 0 }}
                              className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
                    {filteredAssets.map((asset) => (
                        <motion.div key={asset.id} variants={itemVariants}
                                    className="sh-card sh-card-hover p-5 cursor-pointer relative group"
                                    onClick={() => navigate(`/assets/${asset.id}`)}>
                          <div className={`absolute top-4 right-4 w-3 h-3 rounded-full ${getStatusDotColor(asset.status)}`} />
                          <div className="w-12 h-12 rounded-full bg-[#F1F5F9] flex items-center justify-center mb-3">
                            <Monitor size={20} className="text-[#64748B]" />
                          </div>
                          <h3 className="text-body text-[#1E293B] font-semibold truncate" title={asset.hostname}>{asset.hostname}</h3>
                          <p className="text-caption tabular-nums text-[#64748B] mt-0.5">{asset.machine_id || '-'}</p>
                          {asset.client_name && (
                              <p className="text-caption text-[#0D9488] mt-0.5">{asset.client_name}</p>
                          )}
                          {asset.os_version && (
                              <span className={`inline-block mt-2 px-2 py-0.5 text-caption rounded-md ${getOSBadgeClass(asset.os_version)}`}>
                      {asset.os_version}
                    </span>
                          )}
                          <div className="flex justify-center my-4">
                            {asset.has_analysis && displayedHealthScore(asset.analysis_score, asset.analysis_status) !== null ? (
                                <HealthRing score={displayedHealthScore(asset.analysis_score, asset.analysis_status) as number} severity={healthGradeFrom(asset.analysis_status, asset.analysis_grade)} size={64} strokeWidth={6} />
                            ) : (
                                <NilHealthRing size={64} strokeWidth={6} />
                            )}
                          </div>
                          <div className="flex items-center justify-between mt-2">
                            {!asset.has_analysis ? (
                                <span className="text-caption text-[#94A3B8]">No data</span>
                            ) : (
                                <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${getAnalysisStatusBadgeClass(asset.analysis_status, asset.analysis_grade)}`}>
                                  {getAnalysisStatusLabel(asset.analysis_status, asset.analysis_grade)}
                                </span>
                            )}
                            <span className="text-caption text-[#94A3B8]">
                              {asset.analysis_last_run ? formatRelativeTime(asset.analysis_last_run) : 'Never'}
                            </span>
                          </div>
                          <div className="flex items-center gap-1 mt-4 pt-3 border-t border-[#F1F5F9]">
                            <Button onClick={(e) => { e.stopPropagation(); navigate(`/assets/${asset.id}`) }}
                                    className="text-xs p-1.5" title="View" variant="ghost"><Eye size={14} /></Button>
                            {canDelete && (
                                <Button onClick={(e) => { e.stopPropagation(); setDeleteTarget(asset) }}
                                        className="text-xs p-1.5 text-[#64748B] hover:text-[#EF4444]" title="Delete" variant="ghost"><Trash2 size={14} /></Button>
                            )}
                          </div>
                        </motion.div>
                    ))}

                    {filteredAssets.length === 0 && (
                        <div className="col-span-full sh-card py-16 text-center">
                          <Search size={48} className="mx-auto text-[#CBD5E1] mb-4" />
                          <h3 className="text-h3 text-[#1E293B] mb-2">No assets found</h3>
                          <p className="text-body text-[#64748B]">
                            {searchQuery ? 'Try adjusting your search or filters' : 'Assets are registered from the Client detail page'}
                          </p>
                          {!searchQuery && (
                              <Button onClick={() => navigate('/clients')} className="mt-4 inline-flex items-center gap-2" variant="default">
                                <Plus size={16} /> Go to Clients
                              </Button>
                          )}
                        </div>
                    )}
                  </motion.div>
              ) : (
                  <motion.div key="list" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                    <DataTable columns={listColumns} data={filteredAssets} keyExtractor={(row) => row.id}
                               emptyTitle="No assets found"
                               emptyMessage={searchQuery ? 'Try adjusting your search or filters' : 'Assets are registered from the Client detail page'}
                               onRowClick={(row) => navigate(`/assets/${row.id}`)} />
                  </motion.div>
              )}
            </AnimatePresence>
        )}

        <DeleteModal
            asset={deleteTarget}
            onConfirm={handleDelete}
            onCancel={() => setDeleteTarget(null)}
            loading={deleteLoading}
        />
      </div>
  )
}

export default Assets