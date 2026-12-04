import { apiFetch, getToken } from '@/utils/api'
import { downloadCsv, downloadFile } from '@/lib/download'
import ExportMenu, { type ExportFormat } from '@/components/ExportMenu'
import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { AIX_HEALTH_CATEGORIES, INVENTORY_METRICS, catalogueLow, normalizeCategoryKey } from '@/config/healthCatalog'
import { motion, AnimatePresence } from 'framer-motion'
import {
  ArrowLeft, ChevronRight, Monitor, Server, Cpu, MemoryStick,
  HardDrive, Wifi, Trash2, Activity, 
  AlertTriangle, FileText,
  BarChart3, Loader2, FolderOpen, ChevronDown, 
  RefreshCw, Eye, Download, Zap, X, SlidersHorizontal, RotateCcw, Save, Check,
} from 'lucide-react'
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine,
} from 'recharts'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import AppSelect from '@/components/AppSelect'
import SiteInputsCard from '@/components/assets/SiteInputsCard'
import StatusBadge from '@/components/StatusBadge'
import { healthScoreExplanation } from '@/components/HealthRing'
import { useAuth } from '@/contexts/AuthContext'
import { displayedHealthScore, healthGrade, healthGradeLabelFrom, healthSeverityLabel, matchingHealthScore, normalizeHealthSeverity, scoreWithExclusions } from '@/utils/healthSeverity'
import { collectPerformanceChecks, performanceStatusLabel, resolvePerformanceSeverity, scoreableMetricKeys } from '@/utils/performanceMetrics'
import { resolvePlatformLabel } from '@/utils/platformLabel'
import { analysisHasRawCapture, categoryInclusion, groupInclusion, type InclusionState } from '@/utils/scoreExclusions'
import { formatCaptureStamp, plausibleCaptureDate } from '@/utils/captureTime'
import { presentUploadPreview } from '@/utils/uploadPreview'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '')

function formatRelativeTime(timestamp: string): string {
  const diffMs = Date.now() - new Date(timestamp).getTime()
  const diffMins = Math.floor(diffMs / 60000)
  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins}m ago`
  const diffHours = Math.floor(diffMins / 60)
  if (diffHours < 24) return `${diffHours}h ago`
  return `${Math.floor(diffHours / 24)}d ago`
}

function formatFileSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${bytes} B`
}

// The output file's own GENERATED timestamp (from analysis/by-asset's `generated_at`,
// derived server-side from parsed_metrics.date), NOT upload time, NOT analysis-run time.
function outputGeneratedTime(analysis: any): number {
  const date = plausibleCaptureDate(analysis?.generated_at) || plausibleCaptureDate(analysis?.created_at)
  return date ? date.getTime() : 0
}

function formatGenerated(value?: string | null, fallback?: string | null): string {
  const stamp = formatCaptureStamp(value, fallback)
  return stamp ? `Generated ${stamp}` : 'Generated time not recorded'
}

// Same system-type mapping used in ClientDetail.tsx. The `system_type` column
// on the asset is a coarse bucket (linux/windows/macos/network/other), it
// does NOT distinguish AIX from RHEL from Ubuntu. The real, specific system
// type must be derived from os_version instead.
const SYSTEM_TYPE_MAP: Record<string, string[]> = {
  'AIX': ['AIX 7.1', 'AIX 7.2', 'AIX 7.3'],
  'RHEL': ['RHEL 7', 'RHEL 8', 'RHEL 9'],
  'Ubuntu': ['Ubuntu 20.04', 'Ubuntu 22.04', 'Ubuntu 24.04'],
  'CentOS': ['CentOS 7', 'CentOS 8'],
  'Debian': ['Debian 10', 'Debian 11', 'Debian 12'],
  'SUSE': ['SUSE 12', 'SUSE 15'],
  'SAN_EMC': ['EMC PowerStore', 'EMC Unity', 'EMC VMAX'],
  'SAN_NetApp': ['NetApp ONTAP 9.x', 'NetApp FAS'],
  'SAN_IBM': ['IBM FlashSystem', 'IBM DS8000'],
  'SAN_HPE': ['HPE 3PAR', 'HPE Nimble', 'HPE Primera'],
  'Network': ['Cisco IOS', 'Cisco NX-OS', 'Juniper JunOS', 'Fortinet FortiOS', 'Palo Alto PAN-OS'],
}

function getSpecificSystemType(osVersion?: string): string {
  if (!osVersion) return '-'
  const match = Object.keys(SYSTEM_TYPE_MAP).find((k) =>
      SYSTEM_TYPE_MAP[k].some((v) => osVersion.includes(v.split(' ')[0]))
  )
  return match || '-'
}

function ScoreSparkline({ points }: { points: { score: number; severity?: string; at?: string }[] }) {
  if (points.length < 2) {
    return <p className="mt-3 text-[13px] text-[#44403C]">{points.length === 0 ? 'No health history yet.' : 'One capture so far. History starts with the next one.'}</p>
  }
  const w = 520
  const h = 72
  const min = Math.min(...points.map((point) => point.score))
  const max = Math.max(...points.map((point) => point.score))
  const pad = Math.max(4, Math.round((max - min) * 0.35) || 4)
  const low = Math.max(0, min - pad)
  const high = Math.min(100, max + pad)
  const span = (high - low) || 1
  const coords = points.map((point, index) => {
    const x = (index / (points.length - 1)) * w
    const y = h - ((point.score - low) / span) * (h - 10) - 5
    return [x, y] as const
  })
  const line = coords.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const area = `${line} L${w.toFixed(1)},${h} L0,${h} Z`
  const last = coords[coords.length - 1]
  const firstAt = points[0]?.at
  const lastAt = points[points.length - 1]?.at
  const stamp = (value?: string) => {
    if (!value) return ''
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return ''
    return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  }
  return (
    <div>
      <svg viewBox={`0 0 ${w} ${h}`} className="h-[72px] w-full" role="img" aria-label="30-day health score">
        <path d={area} fill="#E7E0D6" />
        <path d={line} fill="none" stroke="#1C1917" strokeWidth="1.6" />
        <circle cx={last[0]} cy={last[1]} r="3" fill="#9C4221" />
      </svg>
      <div className="mt-1 flex justify-between text-[12px] text-[#44403C]">
        <span>{stamp(firstAt) || '30 days ago'}</span>
        <span>{points.length} days</span>
        <span>{stamp(lastAt) || 'Latest'}</span>
      </div>
    </div>
  )
}

// ─── Types ───────────────────────────────────────────────────────

interface AssetDetailData {
  id: string
  hostname: string
  machine_id?: string
  mac_address?: string
  os_version?: string
  system_type?: string
  cpu_cores?: number
  memory_gb?: number
  disk_gb?: number
  health_score?: number
  last_check?: string
  status: string
  system_group_id?: string
  tenant_id?: string
  vios_partner_id?: string | null
  assessment_inputs?: Record<string, unknown> | null
  created_at?: string
  updated_at?: string
  score_history?: { score: number; day?: string; timestamp?: string }[]
}

// Full upload record (every file, analysed or not), same shape as Upload.tsx's history rows
interface AssetUploadRow {
  upload_id: string
  original_name: string
  file_size: number
  status: string // upload record status: pending / processing / completed / failed
  created_at: string
  processed_at?: string
  uploaded_by?: string | null
  uploaded_by_email?: string | null
  // Analysis enrichment (only present if an analysis exists for this upload)
  has_analysis: boolean
  analysis_score?: number | null
  analysis_status?: string | null
  generated_at?: string | null
}

interface FileAnalysis {
  analysis_id: string
  os_type: string
  parser_used: string
  status: string
  overall_health_score: number
  overall_status: string
  health_checks: HealthCheckItem[]
  parsed_metrics: ParsedMetrics
  raw_sections: Record<string, string>
  error_message: string
}

interface HealthCheckItem {
  check_name: string
  status: string
  score: number
  message: string
}

interface ParsedMetrics {
  os_type: string
  hostname: string
  machine_id: string
  date: string | null
  os_version: string
  os_level: string
  parser_used: string
  groups: MetricGroup[]
  categories?: Record<string, any>
  health_checks: HealthCheckItem[]
  overall_health_score: number
  overall_status: string
  raw_sections: Record<string, string>
  parse_duration_ms: number
  assessment?: { input_kind?: string; host_grade?: string; score_model?: string }
  archive_contents?: string
}

interface MetricGroup {
  group_name: string
  icon: string
  severity: string
  summary: string
  metrics: MetricValue[]
  raw_data?: Record<string, any>
}

interface MetricValue {
  name: string
  value: number | string
  unit: string
  severity: string
  threshold_warning?: number
  threshold_critical?: number
  raw?: string
}

function severityLabel(value?: string | null): string {
  return healthSeverityLabel(value)
}


function getUploadStatusBadgeClass(s: string): string {
  const map: Record<string, string> = {
    completed: 'bg-[#ECFDF5] text-[#047857]',
    processing: 'bg-[#EFF6FF] text-[#1D4ED8]',
    pending: 'bg-[#FEF3C7] text-[#92400E]',
    failed: 'bg-[#FEF2F2] text-[#B91C1C]',
  }
  return map[s] || 'bg-[#EFEBE4] text-[#57534E]'
}

const containerVariants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { staggerChildren: 0.06 } },
}
const itemVariants = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { duration: 0.25, ease: [0.4, 0, 0.2, 1] as [number, number, number, number] } },
}

// ─── Main Component ──────────────────────────────────────────────

const ViosPairField: FC<{ asset: AssetDetailData; canEdit: boolean; onSaved: (partner: string | null) => void }> = ({ asset, canEdit, onSaved }) => {
  const [options, setOptions] = useState<{ value: string; label: string }[]>([{ value: '', label: 'No pair' }])
  const [value, setValue] = useState(asset.vios_partner_id || '')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    if (!asset.tenant_id) return
    apiFetch(`/api/v1/assets/?client_id=${asset.tenant_id}&page_size=200`)
      .then((data) => {
        const items = (data.items || []).filter((row: { id: string }) => row.id !== asset.id)
        setOptions([{ value: '', label: 'No pair' }, ...items.map((row: { id: string; hostname: string }) => ({ value: row.id, label: row.hostname }))])
      })
      .catch(() => undefined)
  }, [asset.id, asset.tenant_id])
  const save = async (next: string) => {
    setValue(next)
    if (!canEdit) return
    setSaving(true)
    try {
      await apiFetch(`/api/v1/assets/${asset.id}`, { method: 'PUT', body: JSON.stringify({ vios_partner_id: next || null }) })
      onSaved(next || null)
    } finally { setSaving(false) }
  }
  return (
    <div className="flex min-w-0 flex-col">
      <span className="text-caption text-[#57534E]">VIOS redundant pair</span>
      {canEdit ? (
        <div className="mt-1 w-[240px] max-w-full">
          <AppSelect aria-label="VIOS redundant pair" className="w-full" triggerClassName="!w-full" align="start" value={value} onValueChange={save} options={options} disabled={saving} />
        </div>
      ) : (
        <span className="text-body-sm font-medium text-[#1C1917]">{options.find((o) => o.value === value)?.label || 'No pair'}</span>
      )}
    </div>
  )
}

const AssetDetail: FC = () => {
  const { user } = useAuth()
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState(() => new URLSearchParams(window.location.search).get('tab') || 'overview')

  const [asset, setAsset] = useState<AssetDetailData | null>(null)
  const [clientName, setClientName] = useState('')
  const [systemGroupName, setSystemGroupName] = useState('')
  const [businessUnitName, setBusinessUnitName] = useState('')
  const [assetLoading, setAssetLoading] = useState(true)
  const [assetError, setAssetError] = useState('')

  const [uploads, setUploads] = useState<AssetUploadRow[]>([])
  const [uploadsLoading, setUploadsLoading] = useState(true)

  const [fileAnalysis, setFileAnalysis] = useState<Record<string, FileAnalysis>>({})
  const [analyzingIds, setAnalyzingIds] = useState<Set<string>>(new Set())
  const [viewContent, setViewContent] = useState<{ name: string; content: string } | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<AssetUploadRow | null>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)
  const [deleteNameInput, setDeleteNameInput] = useState('')
  const [deleteConfirmInput, setDeleteConfirmInput] = useState('')

  const [alerts, setAlerts] = useState<any[]>([])
  // Metric categories chosen on the Performance tab; null means all of them.
  // Lives here so the header's Export performance uses the same selection.
  const [perfExportError, setPerfExportError] = useState('')
  const [reassessing, setReassessing] = useState(false)
  const [toast, setToast] = useState<{ message: string; type: 'success' | 'error' } | null>(null)

  const loadAsset = useCallback(async (silent = false) => {
    if (!id) return
    if (!silent) {
      setAssetLoading(true)
      setUploadsLoading(true)
    }
    setAssetError('')
    try {
      const [assetData, uploadListData, analysisListData, alertsData] = await Promise.all([
        apiFetch(`/api/v1/assets/${id}`),
        apiFetch(`/api/v1/upload/?asset_id=${id}&page_size=100`),
        apiFetch(`/api/v1/analysis/by-asset/${id}`).catch(() => ({ items: [] })),
        apiFetch(`/api/v1/alerts/?asset_id=${id}`).catch(() => ({ items: [] })),
      ])
      setAsset(assetData)
      setAlerts(alertsData.items || [])

      // Resolve client / system group / business unit NAMES from IDs
      if (assetData.tenant_id) {
        try {
          const client = await apiFetch(`/api/v1/clients/${assetData.tenant_id}`)
          setClientName(client.name || '')
          if (assetData.system_group_id) {
            const sgs = await apiFetch(`/api/v1/clients/${assetData.tenant_id}/system-groups`)
            const sg = (sgs || []).find((s: any) => s.id === assetData.system_group_id)
            if (sg) {
              setSystemGroupName(sg.name || '')
              const bus = await apiFetch(`/api/v1/clients/${assetData.tenant_id}/business-units`)
              const bu = (bus || []).find((b: any) => b.id === sg.business_unit_id)
              setBusinessUnitName(bu?.name || '')
            }
          }
        } catch { /* non-critical enrichment */ }
      }

      // Merge upload records with analysis data (by upload_id)
      const uploadItems = uploadListData.items || []
      const analysisItems = analysisListData.items || analysisListData || []
      const analysisByUploadId = new Map(analysisItems.map((a: any) => [a.upload_id, a]))

      const mergedUploads: AssetUploadRow[] = uploadItems.map((u: any) => {
        const a: any = analysisByUploadId.get(u.upload_id)
        return {
          upload_id: u.upload_id,
          original_name: u.original_name,
          file_size: u.file_size,
          status: u.status,
          created_at: u.created_at,
          processed_at: u.processed_at,
          uploaded_by: u.uploaded_by ?? null,
          uploaded_by_email: u.uploaded_by_email ?? null,
          has_analysis: !!a && a.status === 'completed',
          analysis_score: a?.overall_health_score ?? null,
          analysis_status: a?.overall_status ?? null,
          generated_at: a?.generated_at ?? null,
        }
      })
      mergedUploads.sort((a, b) => {
        const generatedDelta = outputGeneratedTime(b) - outputGeneratedTime(a)
        if (generatedDelta !== 0) return generatedDelta
        return new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      })
      setUploads(mergedUploads)
      setUploadsLoading(false)

      // Eagerly load full analysis detail for every completed analysis, so
      // Health Checks / Performance tabs show real data without requiring
      // the user to manually expand each row first.
      const completedUploadIds = mergedUploads.filter((u) => u.has_analysis).map((u) => u.upload_id)
      const details = await Promise.all(
          completedUploadIds.map((uploadId) =>
              apiFetch(`/api/v1/analysis/upload/${uploadId}/analysis`).catch(() => null)
          )
      )
      const cache: Record<string, FileAnalysis> = {}
      completedUploadIds.forEach((uploadId, i) => { if (details[i]) cache[uploadId] = details[i] })
      setFileAnalysis(cache)
    } catch (e: any) {
      setAssetError(e.message || 'Failed to load asset')
      setUploadsLoading(false)
    } finally {
      setAssetLoading(false)
    }
  }, [id])

  useEffect(() => { loadAsset() }, [loadAsset])

  // ─── Actions on upload rows ───────────────────────────────────

  const handleRunCheck = async (uploadId: string, isRerun: boolean) => {
    setAnalyzingIds((prev) => new Set(prev).add(uploadId))
    try {
      const endpoint = isRerun ? 'reanalyze' : 'analyze'
      const result = await apiFetch(`/api/v1/analysis/upload/${uploadId}/${endpoint}`, { method: 'POST' })
      if (result.status === 'completed') {
        const analysis = await apiFetch(`/api/v1/upload/${uploadId}/analysis`).catch(() =>
            apiFetch(`/api/v1/analysis/upload/${uploadId}/analysis`)
        )
        setFileAnalysis((prev) => ({ ...prev, [uploadId]: analysis }))
      }
      // Refresh everything so the row's status/ring reflect the new result
      await loadAsset()
    } catch (e: any) {
      alert(`Analysis failed: ${e.message}`)
    } finally {
      setAnalyzingIds((prev) => {
        const next = new Set(prev)
        next.delete(uploadId)
        return next
      })
    }
  }

  const handleView = async (uploadId: string, filename: string) => {
    try {
      const token = getToken()
      // Archive JSON is pretty-printed. Raw captures (aix-snapit, Appendix A,
      // .txt/.log/.out, extensionless) come back as text and are shown as-is.
      const res = await fetch(`${API_BASE}/api/v1/upload/${uploadId}/preview`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || `Failed to load file: ${res.status}`)
      }
      const payload = await res.json()
      setViewContent({ name: filename, content: presentUploadPreview(payload) })
    } catch (e: any) { alert(`View failed: ${e.message}`) }
  }

  const handleDownload = async (uploadId: string, filename: string) => {
    try {
      const token = getToken()
      const res = await fetch(`${API_BASE}/api/v1/upload/${uploadId}/content`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!res.ok) throw new Error(`Download failed: ${res.status}`)
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename || 'output-file'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e: any) { alert(`Download failed: ${e.message}`) }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleteLoading(true)
    try {
      const token = getToken()
      await fetch(`${API_BASE}/api/v1/upload/${deleteTarget.upload_id}`, {
        method: 'DELETE',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('')
      await loadAsset()
    } catch (e: any) { alert(e.message) }
    finally { setDeleteLoading(false) }
  }

  // ─── Derived data ─────────────────────────────────────────────

  // Latest-by-generated-date completed analysis, used for Hardware Specs and the header ring
  const latestAnalysis = useMemo(() => {
    const completed = uploads.filter((u) => u.has_analysis)
    if (!completed.length) return null
    const sorted = [...completed].sort((a, b) => outputGeneratedTime(b) - outputGeneratedTime(a))
    const top = sorted[0]
    return fileAnalysis[top.upload_id] || null
  }, [uploads, fileAnalysis])

  const sparklineData = useMemo(() => {
    const history = Array.isArray(asset?.score_history) ? asset.score_history : []
    if (history.length >= 2) {
      return history.slice(-30).map((point) => ({
        score: Number(point.score) || 0,
        severity: '',
        at: point.timestamp || point.day,
      }))
    }
    const inputs = (asset?.assessment_inputs || {}) as { excluded_categories?: unknown; excluded_checks?: unknown }
    const categories = Array.isArray(inputs.excluded_categories) ? inputs.excluded_categories.map(String) : []
    const checks = Array.isArray(inputs.excluded_checks) ? inputs.excluded_checks.map(String) : []
    const completed = uploads.filter((u) => u.has_analysis)
    const sorted = [...completed].sort((a, b) => outputGeneratedTime(a) - outputGeneratedTime(b))
    return sorted.map((u) => {
      const detail = fileAnalysis[u.upload_id]
      const parsed = withHealthChecks(detail?.parsed_metrics, detail?.health_checks)
      const adjusted = scoreWithExclusions(parsed, categories, checks)
      const headline = adjusted ?? matchingHealthScore(u.analysis_score, u.analysis_status, parsed)
      const fromFile = typeof u.analysis_score === 'number' ? u.analysis_score : null
      return {
        score: fromFile ?? headline.score ?? 0,
        severity: headline.severity,
        at: u.generated_at || u.created_at,
      }
    })
  }, [uploads, fileAnalysis, asset])

  const previousAnalysis = useMemo(() => {
    const completed = uploads.filter((upload) => upload.has_analysis && fileAnalysis[upload.upload_id])
    const sorted = [...completed].sort((a, b) => outputGeneratedTime(a) - outputGeneratedTime(b))
    if (sorted.length < 2) return null
    return fileAnalysis[sorted[sorted.length - 2].upload_id]
  }, [uploads, fileAnalysis])

  const perf = useMemo(() => performanceSource(uploads, fileAnalysis), [uploads, fileAnalysis])
  const perfVisible = perf.presentCategories

  // Export of the Performance tab: the selected categories of the latest
  // analysed file. PDF is rendered by report-service with the branded report
  // header; CSV holds the same metric rows. Every role that can open the
  // asset may export it (BRD: Read-Only exports data).
  const exportPerformance = async (format: ExportFormat) => {
    setPerfExportError('')
    const latestUpload = perf.latestUpload
    if (!latestUpload || perfVisible.length === 0) return
    const stamp = new Date().toISOString().slice(0, 10)
    const base = `Baseline-Pro_${(asset?.hostname || '').trim().split(/\s+/).join('-') || 'asset'}_performance_${stamp}`
    if (format === 'pdf') {
      const qs = new URLSearchParams({ categories: perfVisible.map((c) => c.key).join(','), upload_id: latestUpload.upload_id })
      await downloadFile(`/api/v1/reports/performance/${id}/pdf?${qs}`, `${base}.pdf`)
      return
    }
    const headers = ['Asset', 'Output File Generated', 'Category', 'Metric', 'Value', 'Unit', 'Status', 'Score', 'Warning Threshold', 'Critical Threshold']
    const rows: unknown[][] = []
    const perfEvidence = collectPerformanceChecks(
      perf.latest,
      perf.latestUpload ? fileAnalysis[perf.latestUpload.upload_id]?.health_checks : undefined,
      perf.categories,
    )
    perfVisible.forEach((c) => {
      const cat = perf.categories[c.key] || {}
      const metrics = Object.entries(cat.metrics || {})
      if (metrics.length === 0) {
        rows.push([asset?.hostname || '', latestUpload.generated_at || '', c.label, 'No data collected', '', '', healthGradeLabelFrom(cat.status, cat.rulebook_grade, 'Not assessed'), '', '', ''])
        return
      }
      metrics.forEach(([key, raw]: [string, any]) => {
        const m = typeof raw === 'object' && raw !== null ? raw : { value: raw }
        const assessment = resolvePerformanceSeverity(m, perfEvidence, c.key, key)
        rows.push([
          asset?.hostname || '', latestUpload.generated_at || '', c.label,
          key.replaceAll('_', ' ').replace(/\b\w/g, (ch: string) => ch.toUpperCase()),
          m.value ?? '', m.unit || '', performanceStatusLabel(assessment.severity),
          m.score ?? '', m.threshold_warning ?? '', m.threshold_critical ?? '',
        ])
      })
    })
    downloadCsv(headers, rows, `${base}.csv`)
  }

  // ─── Loading / Error states ──────────────────────────────────

  if (assetLoading) {
    return (
        <div className="flex items-center justify-center h-64">
          <Loader2 size={32} className="animate-spin text-accent" />
        </div>
    )
  }

  if (assetError || !asset) {
    return (
        <div className="sh-card py-16 text-center">
          <AlertTriangle size={48} className="mx-auto text-[#CBD5E1] mb-4" />
          <h3 className="text-h3 text-[#1C1917] mb-2">{assetError || 'Asset not found'}</h3>
          <Button onClick={() => navigate('/assets')} className="mt-4" variant="default">Back to Assets</Button>
        </div>
    )
  }

  const savedExclusionCategories = Array.isArray(asset.assessment_inputs?.excluded_categories) ? asset.assessment_inputs.excluded_categories.map(String) : []
  const savedExclusionMetrics = Array.isArray(asset.assessment_inputs?.excluded_checks) ? asset.assessment_inputs.excluded_checks.map(String) : []
  const latestScored = [...uploads].filter((row) => row.has_analysis).sort((a, b) => outputGeneratedTime(b) - outputGeneratedTime(a))[0]
  const latestDetail = latestScored ? fileAnalysis[latestScored.upload_id] : latestAnalysis
  const latestParsed = withHealthChecks(latestDetail?.parsed_metrics, latestDetail?.health_checks)
  const assetHeadline = scoreWithExclusions(latestParsed, savedExclusionCategories, savedExclusionMetrics)
  const headerHeadline = assetHeadline
    ?? (latestScored
      ? matchingHealthScore(latestScored.analysis_score, latestScored.analysis_status, latestParsed)
      : latestAnalysis
        ? matchingHealthScore(latestAnalysis.overall_health_score, latestAnalysis.overall_status, latestParsed)
        : { score: asset.health_score ?? null, severity: normalizeHealthSeverity(asset.status) })
  const headerSeverity = headerHeadline.severity
  const headerScore = displayedHealthScore(headerHeadline.score, headerSeverity)
  const lastChecked = (plausibleCaptureDate(uploads.find((row) => row.has_analysis)?.generated_at)
    || plausibleCaptureDate(uploads.find((row) => row.has_analysis)?.created_at)
    || plausibleCaptureDate(asset.last_check))?.toISOString()
  const canEditSite = user?.role === 'PLATFORM_ADMIN'
  const hasRawCapture = uploads.some((row) => analysisHasRawCapture(fileAnalysis[row.upload_id], row.original_name))
  const reassess = async () => {
    if (!canEditSite || !hasRawCapture || reassessing) return
    setReassessing(true)
    try {
      const result = await apiFetch(`/api/v1/assets/${id}/reassess`, { method: 'POST' })
      await loadAsset(true)
      const score = result?.score
      setToast({ message: score == null ? 'Reassessed the stored captures.' : `Reassessed. Health score is ${score}.`, type: 'success' })
    } catch (e: unknown) {
      setToast({ message: e instanceof Error ? e.message : 'Could not reassess this asset', type: 'error' })
    } finally {
      setReassessing(false)
    }
  }

  const tabs = [
    { value: 'overview', label: 'Overview', icon: Monitor },
    { value: 'uploaded-files', label: `Captures${uploads.length > 0 ? ` (${uploads.length})` : ''}`, icon: FolderOpen },
    { value: 'performance', label: 'Performance', icon: BarChart3 },
    { value: 'alerts', label: `Alerts${alerts.filter((alert) => alert.status !== 'resolved' && alert.status !== 'superseded').length > 0 ? ` (${alerts.filter((alert) => alert.status !== 'resolved' && alert.status !== 'superseded').length})` : ''}`, icon: AlertTriangle },
    { value: 'thresholds', label: 'Configuration', icon: SlidersHorizontal },
    { value: 'activity', label: 'History', icon: Activity },
  ]

  return (
      <div className="space-y-6">
        {toast && (
          <div role="status" className={`fixed top-4 right-4 z-[8000] px-4 py-3 rounded-lg border flex items-center gap-2 ${toast.type === 'success' ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]' : 'bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C]'}`}>
            {toast.type === 'success' ? <Check size={16} /> : <AlertTriangle size={16} />}
            <span className="text-sm font-medium">{toast.message}</span>
            <button type="button" onClick={() => setToast(null)} className="ml-2" aria-label="Dismiss"><X size={14} /></button>
          </div>
        )}
        <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <Button onClick={() => navigate('/assets')} className="text-[#57534E] text-sm flex items-center gap-1 mb-3 px-2 -ml-2" variant="ghost">
              <ArrowLeft size={14} /> Assets
            </Button>
            <h1 className="text-h1 text-[#1C1917] text-balance">{asset.hostname}</h1>
            <p className="mt-2 text-[14px] text-[#44403C]">{clientName || 'Unassigned client'}, {asset.os_version || 'OS not recorded'}</p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {perfExportError && <span role="alert" className="text-xs text-[#DC2626]">{perfExportError}</span>}
            <Button onClick={() => { void loadAsset() }} className="flex items-center gap-2" variant="outline">
              <RefreshCw size={16} />
              Refresh
            </Button>
            {canEditSite && (
              <span className="relative inline-flex group">
                <Button type="button" onClick={() => { void reassess() }} disabled={!hasRawCapture || reassessing}
                        aria-describedby={hasRawCapture ? undefined : 'reassess-disabled'}
                        className="flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed" variant="outline">
                  <RotateCcw size={16} className={reassessing ? 'animate-spin' : ''} />
                  Reassess
                </Button>
                {!hasRawCapture && (
                  <span id="reassess-disabled" role="tooltip" className="pointer-events-none absolute right-0 top-full z-20 mt-2 hidden w-64 rounded-md border border-[#E7E3DC] bg-white px-3 py-2 text-left text-xs leading-5 text-[#44403C] group-hover:block group-focus-within:block">
                    This asset only has a JSON archive, so there is no raw capture to reassess.
                  </span>
                )}
              </span>
            )}
            <ExportMenu label="Export performance" variant="primary" onExport={exportPerformance} onError={setPerfExportError}
                        disabled={!perf.latestUpload || perfVisible.length === 0}
                        title={!perf.latestUpload ? 'No analysed output file to export yet' : perfVisible.length === 0 ? 'No collected categories to export yet' : undefined} />
          </div>
        </div>

        <div className="mt-8 grid items-end gap-8 border-b border-[#E6E1D6] pb-8 lg:grid-cols-[auto_minmax(0,1fr)]">
          <div className="flex items-end gap-4">
            <span aria-label={headerScore === null ? undefined : healthScoreExplanation(headerScore, headerSeverity)} className="font-serif text-[72px] leading-none text-[#1C1917] tabular-nums">{headerScore === null ? '-' : headerScore}</span>
            <StatusBadge severity={headerSeverity} size="lg" />
          </div>
          <div className="min-w-0">
            <div className="mb-1 flex items-baseline justify-between gap-3">
              <p className="text-[13px] text-[#44403C]">30-day score</p>
              <p className="text-[13px] text-[#44403C]">{lastChecked ? `Last checked ${formatRelativeTime(lastChecked)}` : 'Never checked'}</p>
            </div>
            <ScoreSparkline points={sparklineData.map((point, index) => index === sparklineData.length - 1 && headerScore !== null ? { ...point, score: headerScore } : point)} />
            {sparklineData.length === 1 && <p className="mt-2 text-[13px] text-[#44403C]">Score from the latest upload</p>}
          </div>
        </div>

        {/* Tabs */}
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: 0.1 }}>
          <Tabs value={activeTab} onValueChange={setActiveTab}>
            <TabsList className="bg-transparent border-b border-[#E7E3DC] rounded-none w-full h-auto p-0 gap-0 flex-wrap">
              {tabs.map((tab) => (
                  <TabsTrigger key={tab.value} value={tab.value}
                               className="rounded-none border-b-2 border-transparent data-[state=active]:border-b-accent data-[state=active]:text-accent data-[state=active]:shadow-none px-4 py-3 text-[#57534E] text-sm font-medium gap-1.5">
                    <tab.icon size={15} />
                    {tab.label}
                  </TabsTrigger>
              ))}
            </TabsList>

            <TabsContent value="overview" className="mt-6">
              <OverviewTab asset={asset} latestAnalysis={latestAnalysis} previousAnalysis={previousAnalysis} />
            </TabsContent>

            <TabsContent value="uploaded-files" className="mt-6">
              <UploadedFilesTab
                  uploads={uploads}
                  fileAnalysis={fileAnalysis}
                  loading={uploadsLoading}
                  analyzingIds={analyzingIds}
                  onRunCheck={handleRunCheck}
                  onView={handleView}
                  onDownload={handleDownload}
                  onDelete={(u) => setDeleteTarget(u)}
                  onViewReport={(uploadId) => navigate(`/upload/${uploadId}/results`)}
              />
            </TabsContent>

            <TabsContent value="performance" className="mt-6">
              <PerformanceTab uploads={uploads} fileAnalysis={fileAnalysis} asset={asset} canEditScore={user?.role === 'PLATFORM_ADMIN'} onScoresSaved={() => loadAsset(true)} />
            </TabsContent>

            <TabsContent value="alerts" className="mt-6">
              <AlertsTab alerts={alerts} uploads={uploads} />
            </TabsContent>

            <TabsContent value="thresholds" className="mt-6 space-y-8">
              {user?.role === 'PLATFORM_ADMIN' && (
                <SiteInputsCard assetId={asset.id} inputs={asset.assessment_inputs || null} onSaved={loadAsset} />
              )}
              <div className="max-w-xl">
                <p className="text-[13px] text-[#44403C]">VIOS pair</p>
                <ViosPairField asset={asset} canEdit={user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'} onSaved={(partner) => setAsset({ ...asset, vios_partner_id: partner })} />
              </div>
              <AssetThresholdsTab asset={asset} latestAnalysis={latestAnalysis} systemGroupName={systemGroupName} onSaved={() => loadAsset(true)} />
            </TabsContent>

            <TabsContent value="activity" className="mt-6">
              <AnalysisHistoryTab uploads={uploads} alerts={alerts} fileAnalysis={fileAnalysis} />
            </TabsContent>
          </Tabs>
        </motion.div>

        {/* File View Modal */}
        <AnimatePresence>
          {viewContent && (
              <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
                <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={() => setViewContent(null)} />
                <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                            className="relative bg-white rounded-card shadow-modal w-full max-w-[800px] max-h-[80vh] overflow-hidden z-10">
                  <div className="flex items-center justify-between px-6 py-4 border-b border-[#EFEBE4]">
                    <h2 className="text-h2 text-[#1C1917] truncate">{viewContent.name}</h2>
                    <button onClick={() => setViewContent(null)} className="p-1.5 rounded-md text-[#6B6560] hover:bg-[#EFEBE4]"><X size={18} /></button>
                  </div>
                  <div className="overflow-auto max-h-[calc(80vh-70px)] p-6">
                    <pre data-testid="upload-file-preview" className="max-w-full font-mono text-xs text-[#1C1917] whitespace-pre-wrap break-words leading-relaxed">{viewContent.content}</pre>
                  </div>
                </motion.div>
              </div>
          )}
        </AnimatePresence>

        {/* Delete Confirm Modal */}
        <AnimatePresence>
          {deleteTarget && (
              <div className="fixed z-[520] flex items-center justify-center p-4" style={{ top: 0, left: 0, right: 0, bottom: 0 }}>
                <div className="fixed bg-black/50 " style={{ top: 0, left: 0, right: 0, bottom: 0 }} onClick={() => { setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('') }} />
                <motion.div initial={{ scale: 0.95, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                            className="relative bg-white rounded-card shadow-modal w-full max-w-[480px] z-10 p-6">
                  <div className="flex items-center gap-3 mb-4">
                    <div className="w-10 h-10 rounded-full bg-[#FEF2F2] flex items-center justify-center flex-shrink-0">
                      <Trash2 size={18} className="text-[#EF4444]" />
                    </div>
                    <h2 className="text-h2 text-[#1C1917]">Delete Upload</h2>
                  </div>
                  <p className="text-body text-[#57534E] mb-5">This will permanently delete the output file, its stored analysis, and every alert generated from that file. The asset health summary will be recalculated from the remaining evidence. This action cannot be undone.</p>
                  <div className="space-y-3 p-4 bg-[#FEF2F2] border border-[#FECACA] rounded-lg mb-5">
                    <div>
                      <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type the file name <strong>{deleteTarget.original_name}</strong> to confirm</label>
                      <Input type="text" className="w-full" placeholder={deleteTarget.original_name}
                             value={deleteNameInput} onChange={(e) => setDeleteNameInput(e.target.value)} />
                    </div>
                    <div>
                      <label className="text-xs font-medium text-[#B91C1C] mb-1 block">Type <strong>delete</strong> to confirm</label>
                      <Input type="text" className="w-full" placeholder="delete"
                             value={deleteConfirmInput} onChange={(e) => setDeleteConfirmInput(e.target.value)} />
                    </div>
                  </div>
                  <div className="flex items-center justify-end gap-3">
                    <Button onClick={() => { setDeleteTarget(null); setDeleteNameInput(''); setDeleteConfirmInput('') }} variant="ghost">Cancel</Button>
                    <button onClick={handleDelete}
                            disabled={deleteNameInput !== deleteTarget.original_name || deleteConfirmInput !== 'delete' || deleteLoading}
                            className="flex items-center gap-2 px-4 py-2 rounded-button text-sm font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                      {deleteLoading ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                      Delete Upload
                    </button>
                  </div>
                </motion.div>
              </div>
          )}
        </AnimatePresence>
      </div>
  )
}

// ─── Uploaded Files Tab, shows ALL uploads, analysed or not ─────

function UploadedFilesTab({
                            uploads, fileAnalysis, loading, analyzingIds,
                            onRunCheck, onView, onDownload, onDelete, onViewReport,
                          }: {
  uploads: AssetUploadRow[]
  fileAnalysis: Record<string, FileAnalysis>
  loading: boolean
  analyzingIds: Set<string>
  onRunCheck: (uploadId: string, isRerun: boolean) => void
  onView: (uploadId: string, filename: string) => void
  onDownload: (uploadId: string, filename: string) => void
  onDelete: (u: AssetUploadRow) => void
  onViewReport: (uploadId: string) => void
}) {
  const { user } = useAuth()
  // Viewer can't download or delete uploaded files at all. Delete is
  // otherwise admin-only (covers Auditor's "can't delete server output
  // files" rule automatically, same as everywhere else in the app).
  const canDownload = user?.role !== 'READ_ONLY'
  const canDelete = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN'

  if (loading) {
    return <div className="flex items-center justify-center h-32"><Loader2 size={24} className="animate-spin text-accent" /></div>
  }

  if (uploads.length === 0) {
    return (
        <div className="sh-card py-16 text-center">
          <FolderOpen size={48} className="mx-auto text-[#CBD5E1] mb-4" />
          <h3 className="text-h3 text-[#1C1917] mb-2">No uploaded files</h3>
          <p className="text-body text-[#57534E] mb-4">Upload diagnostic output files for this asset from the Upload page.</p>
        </div>
    )
  }

  return (
      <div className="space-y-4">
        <p className="text-body-sm text-[#57534E]">
          {uploads.length} diagnostic output file{uploads.length !== 1 ? 's' : ''} for this asset.
        </p>

        {uploads.map((file) => {
          const isAnalyzing = analyzingIds.has(file.upload_id)
          const detail = fileAnalysis[file.upload_id]
          const headline = matchingHealthScore(file.analysis_score, file.analysis_status, withHealthChecks(detail?.parsed_metrics, detail?.health_checks))
          const fileGrade = detail?.parsed_metrics?.assessment?.host_grade as string | undefined

          return (
              <motion.div key={file.upload_id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                          className="sh-card flex items-center gap-4 px-5 py-4">
                <div className="w-10 h-10 rounded-full bg-[#E0F2FE] flex items-center justify-center flex-shrink-0">
                  <FileText size={18} className="text-[#0284C7]" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm text-[#1C1917] font-medium truncate">{file.original_name}</span>
                    <span className="text-caption text-[#6B6560]">{formatFileSize(file.file_size)}</span>
                  </div>
                  <div className="flex items-center gap-3 mt-0.5">
                    <span className={`inline-block px-2 py-0.5 text-caption rounded-md font-medium ${getUploadStatusBadgeClass(file.status)}`}>
                      {file.status.charAt(0).toUpperCase() + file.status.slice(1)}
                    </span>
                    <span className="text-caption text-[#6B6560]">{formatGenerated(file.generated_at, file.created_at)}</span>
                    <span className="text-caption text-[#6B6560]">Uploaded {formatRelativeTime(file.created_at)}</span>
                  </div>
                </div>

                <div className="flex items-baseline gap-2 flex-shrink-0">
                  <span
                    aria-label={file.has_analysis && displayedHealthScore(headline.score, headline.severity) !== null ? healthScoreExplanation(displayedHealthScore(headline.score, headline.severity) as number, fileGrade || headline.severity) : undefined}
                    className="font-serif text-[22px] leading-none tabular-nums text-[#1C1917]">
                    {file.has_analysis && displayedHealthScore(headline.score, headline.severity) !== null ? displayedHealthScore(headline.score, headline.severity) : '-'}
                  </span>
                  <span className="text-[13px] text-[#44403C]">{file.has_analysis ? healthGradeLabelFrom(headline.severity, fileGrade) : 'Not scored'}</span>
                </div>

                {/* Actions */}
                <div className="flex items-center gap-1 flex-shrink-0">
                  <button onClick={() => onView(file.upload_id, file.original_name)} title="View file"
                          className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4]"><Eye size={14} /></button>
                  {canDownload && (
                    <button onClick={() => onDownload(file.upload_id, file.original_name)} title="Download file"
                            className="p-1.5 rounded-md text-[#57534E] hover:bg-[#EFEBE4]"><Download size={14} /></button>
                  )}

                  {(file.status === 'pending' || file.status === 'processing') && (
                      <button onClick={() => onRunCheck(file.upload_id, false)} disabled={isAnalyzing}
                              className="flex items-center gap-1.5 px-3 py-1.5 rounded-button text-xs font-medium text-white bg-[#9C4221] hover:bg-[#7C341A] disabled:opacity-50 transition-colors">
                        {isAnalyzing ? <Loader2 size={12} className="animate-spin" /> : <Zap size={12} />}
                        {isAnalyzing ? 'Running...' : 'Run Check'}
                      </button>
                  )}
                  {file.status === 'failed' && (
                      <button onClick={() => onRunCheck(file.upload_id, true)} disabled={isAnalyzing}
                              className="flex items-center gap-1.5 px-3 py-1.5 rounded-button text-xs font-medium text-white bg-[#EF4444] hover:bg-[#DC2626] disabled:opacity-50 transition-colors">
                        {isAnalyzing ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
                        {isAnalyzing ? 'Running...' : 'Rerun'}
                      </button>
                  )}
                  {file.status === 'completed' && (
                      <button onClick={() => onViewReport(file.upload_id)}
                              className="flex items-center gap-1 px-2 py-1.5 rounded-md text-xs font-medium text-[#9C4221] bg-[#ECFDF5] hover:bg-[#D1FAE5] transition-colors">
                        <FileText size={12} /> Report
                      </button>
                  )}
                  {canDelete && (
                    <button onClick={() => onDelete(file)} title="Delete"
                            className="p-1.5 rounded-md text-[#57534E] hover:bg-[#FEF2F2] hover:text-[#EF4444]"><Trash2 size={14} /></button>
                  )}
                </div>
              </motion.div>
          )
        })}
      </div>
  )
}

// ─── Overview Tab, Hardware Specs sourced from latest output file + asset MAC ──

function OverviewTab({ asset, latestAnalysis, previousAnalysis }: { asset: AssetDetailData; latestAnalysis: FileAnalysis | null; previousAnalysis: FileAnalysis | null }) {
  const parsed: any = latestAnalysis?.parsed_metrics || {}
  const categories: Record<string, any> = parsed.categories || {}

  const metric = (category: string, names: string[]) => {
    const metrics = categories?.[category]?.metrics || {}
    for (const name of names) if (metrics?.[name] !== undefined) return metrics[name]
    // legacy compatibility
    const group = parsed.groups?.find((g: any) => normalizeCategoryKey(g.group_name) === category)
    for (const name of names) {
      const row = group?.metrics?.find((m: any) => m.metric_name === name || m.name === name)
      if (row) return row
    }
    return undefined
  }
  const valueOf = (m: any) => m && typeof m === 'object' && 'value' in m ? m.value : m
  const withUnit = (m: any) => {
    if (!m) return 'No data'
    const v = valueOf(m); const unit = m?.unit || ''
    return `${v}${unit ? ` ${unit}` : ''}`
  }

  const cpu = metric('cpu_processor', ['logical_cpu_count', 'cpu_count'])
  const memory = metric('memory', ['configured_memory_mb', 'total_memory_mb', 'total_memory'])
  const memoryValue = valueOf(memory)
  const memoryText = typeof memoryValue === 'number' && String(memory?.unit || '').toLowerCase() === 'mb'
      ? `${(memoryValue / 1024).toFixed(memoryValue >= 10240 ? 0 : 1)} GB`
      : withUnit(memory)
  const storageCapacity = metric('disk_storage_performance', ['total_storage_gb', 'total_size_gb', 'storage_capacity_gb', 'total_disk_gb'])
  const driveCount = metric('disk_storage_performance', ['drive_count'])
  const networkCategory = categories.network || {}
  const networkInventory = networkCategory?.inventory || {}
  const interfaces = Array.isArray(networkInventory?.interfaces)
      ? networkInventory.interfaces
      : Array.isArray(networkInventory?.adapters) ? networkInventory.adapters : []
  const networkText = interfaces.length
      ? interfaces.map((i: any) => i?.name || i?.interface || i?.device).filter(Boolean).slice(0, 3).join(', ') || `${interfaces.length} interface${interfaces.length !== 1 ? 's' : ''}`
      : (metric('network', ['interface_count']) ? withUnit(metric('network', ['interface_count'])) : 'No data')
  const discoveredMacs = interfaces.flatMap((i: any) => [i?.mac_address, i?.mac, i?.address]).filter((v: any) => typeof v === 'string' && /^([0-9a-f]{2}[:-]){5}[0-9a-f]{2}$/i.test(v))
  const machine = parsed.system || {}
  const machineMacs = [machine.mac_address, machine.mac, ...(Array.isArray(machine.mac_addresses) ? machine.mac_addresses : [])].filter(Boolean)
  const macText = discoveredMacs[0] || machineMacs[0] || asset.mac_address || 'No data'
  // Never present drive_count as storage capacity. If capacity was not
  // collected, show the device count explicitly rather than a misleading GB value.
  const storageText = storageCapacity
      ? withUnit(storageCapacity)
      : driveCount ? `${valueOf(driveCount)} storage device${Number(valueOf(driveCount)) !== 1 ? 's' : ''} (capacity not collected)` : 'No data'

  const specs = [
    cpu || asset.cpu_cores ? { label: 'CPU', value: cpu ? `${valueOf(cpu)} logical CPUs` : `${asset.cpu_cores} cores` } : null,
    memory || asset.memory_gb ? { label: 'Memory', value: memory ? memoryText : `${asset.memory_gb} GB` } : null,
    storageText !== 'No data' || asset.disk_gb ? { label: 'Storage', value: storageText !== 'No data' ? storageText : `${asset.disk_gb} GB` } : null,
    networkText !== 'No data' ? { label: 'Network', value: networkText } : null,
    macText !== 'No data' ? { label: 'MAC', value: macText } : null,
  ].filter((item): item is { label: string; value: string } => item !== null && item.label !== 'OS')

  return (
      <div className="space-y-10">
        {specs.length > 0 && (
          <div>
            <h3 className="text-[15px] font-medium text-[#1C1917]">Hardware</h3>
            <dl className="mt-3 grid grid-cols-2 gap-x-8 gap-y-4 lg:grid-cols-4">
              {specs.map((spec) => (
                <div key={spec.label}>
                  <dt className="text-[13px] text-[#44403C]">{spec.label}</dt>
                  <dd className="mt-1 text-[15px] text-[#1C1917]">{spec.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
        <FindingsBoard parsed={parsed} previous={previousAnalysis?.parsed_metrics} previousWhen={previousAnalysis?.parsed_metrics?.date || null} checks={latestAnalysis?.health_checks || []} />
      </div>
  )
}

function whyLine(name: string): string {
  const lines: Record<string, string> = {
    paging_space_used_percent: 'Paging space this full can stall the LPAR on the next spike.',
    capacity_percent: 'A filesystem this full fails the next write that needs the space.',
    utilization_percent: 'CPU this busy leaves no headroom for a batch window or a failover.',
    memory_used_percent: 'Memory this full starts paging and slows every workload on the LPAR.',
    read_latency_ms: 'Reads this slow show up as application timeouts.',
    failed_paths: 'A failed path leaves the disk one fault away from going offline.',
    error_percent: 'Interface errors at this rate drop sessions.',
  }
  return lines[name] || 'The recorded value is past the threshold for this grade.'
}

const CHECK_LABELS: Record<string, string> = {
  paging_space_used_percent: 'Paging space used',
  capacity_percent: 'Filesystem capacity used',
  utilization_percent: 'CPU utilisation',
  memory_used_percent: 'Memory used',
  read_latency_ms: 'Read latency',
  write_latency_ms: 'Write latency',
  failed_paths: 'Failed paths',
  error_percent: 'Network error rate',
  logical_cpu_count: 'Logical CPUs',
  configured_memory_mb: 'Configured memory',
  total_storage_gb: 'Storage',
}

function checkLabel(name: string): string {
  if (CHECK_LABELS[name]) return CHECK_LABELS[name]
  return name.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function metricNumber(metric: any): number | null {
  const value = metric?.value
  return typeof value === 'number' ? value : null
}

function FindingsBoard({ parsed, previous, previousWhen, checks }: { parsed: any; previous: any; previousWhen: string | null; checks: HealthCheckItem[] }) {
  const rows: { grade: string; key: string; check: string; value: string; threshold: string; why: string; numeric: number | null }[] = []
  const rank: Record<string, number> = { critical: 0, moderate: 1, low: 2, pass: 3 }
  const previousValues = new Map<string, number>()
  Object.values(previous?.categories || {}).forEach((raw: any) => {
    Object.entries(raw?.metrics || {}).forEach(([name, metric]) => {
      const value = metricNumber(metric)
      if (value !== null) previousValues.set(name, value)
    })
  })
  Object.values(parsed?.categories || {}).forEach((raw: any) => {
    Object.entries(raw?.metrics || {}).forEach(([name, metric]) => {
      if (!metric || typeof metric !== 'object' || !('severity' in (metric as object) || 'grade' in (metric as object))) return
      const grade = String((metric as any).severity || (metric as any).grade || '').toLowerCase()
      if (!(grade in rank) && grade !== 'warning' && grade !== 'healthy') return
      const mapped = grade === 'warning' ? 'moderate' : grade === 'healthy' ? 'pass' : grade
      if (!(mapped in rank)) return
      const value = (metric as any).value
      const unit = (metric as any).unit ? ` ${(metric as any).unit}` : ''
      const threshold = mapped === 'critical' ? (metric as any).threshold_critical : (metric as any).threshold_warning
      rows.push({
        grade: mapped,
        key: name,
        check: checkLabel(name),
        value: value === undefined || value === null ? '-' : `${value}${unit}`,
        threshold: threshold === undefined || threshold === null ? '-' : String(threshold),
        why: String((metric as any).message || checks.find((item) => item.check_name === name)?.message || whyLine(name)),
        numeric: metricNumber(metric),
      })
    })
  })
  rows.sort((a, b) => rank[a.grade] - rank[b.grade] || a.check.localeCompare(b.check))
  const when = previousWhen ? new Date(previousWhen).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : 'the previous capture'
  const drift = rows.flatMap((row) => {
    if (row.numeric === null || !previousValues.has(row.key)) return []
    const before = previousValues.get(row.key) as number
    const delta = Math.round((row.numeric - before) * 10) / 10
    if (delta === 0) return []
    const direction = delta > 0 ? 'up' : 'down'
    const noun = row.value.includes('%') ? 'points' : (String(row.value).match(/[a-zA-Z%]+/)?.[0] || 'points')
    return [{ key: row.key, line: `${row.check} ${direction} ${Math.abs(delta)} ${noun} since ${when}` }]
  })
  const groups = ['critical', 'moderate', 'low', 'pass'].filter((grade) => rows.some((row) => row.grade === grade))
  return (
    <div className="space-y-8">
      <div>
        <h3 className="text-[15px] font-medium text-[#1C1917]">Drift since the previous capture</h3>
        <p className="mt-1 text-[13px] text-[#44403C]">How the reading moved. The table below is the current value, threshold and why.</p>
        {drift.length === 0 ? (
          <p className="mt-2 text-[14px] text-[#44403C]">{previous ? 'No measured value moved since the previous capture.' : 'No earlier capture to compare.'}</p>
        ) : (
          <ul className="mt-3 flex flex-wrap gap-2">
            {drift.map((item) => <li key={item.key} className="rounded-[6px] bg-[#F6F4EF] px-3 py-1.5 text-[14px] text-[#1C1917]">{item.line}</li>)}
          </ul>
        )}
      </div>
      {groups.length > 0 && (
        <table className="sh-table table-fixed">
          <colgroup>
            <col className="w-[22%]" /><col className="w-[26%]" /><col className="w-[16%]" /><col className="w-[16%]" /><col className="w-[20%]" />
          </colgroup>
          <thead>
            <tr><th>Grade</th><th>Check</th><th>Recorded value</th><th>Threshold</th><th>Why it matters</th></tr>
          </thead>
          <tbody>
            {groups.flatMap((grade) => rows.filter((row) => row.grade === grade).map((row) => (
              <tr key={`${grade}-${row.key}`}>
                <td><span className={`inline-flex rounded px-1.5 py-0.5 text-[12px] capitalize ${grade === 'critical' ? 'bg-[#F3E4E1] text-[#7A534E]' : grade === 'moderate' ? 'bg-[#F4EBD7] text-[#7A6848]' : grade === 'low' ? 'bg-[#E4EAF1] text-[#3D5278]' : 'bg-[#E3F0E6] text-[#1F6B45]'}`}>{grade}</span></td>
                <td>{row.check}</td>
                <td className="tabular-nums">{row.value}</td>
                <td className="tabular-nums">{row.threshold}</td>
                <td>{row.why}</td>
              </tr>
            )))}
          </tbody>
        </table>
      )}
    </div>
  )
}

/** The analysed files of an asset in generated order, and the latest one's categories. */
function performanceSource(uploads: AssetUploadRow[], fileAnalysis: Record<string, FileAnalysis>) {
  const analyses = uploads.filter(u => fileAnalysis[u.upload_id]).sort((a,b) => outputGeneratedTime(a)-outputGeneratedTime(b))
  const latestUpload: AssetUploadRow | undefined = analyses[analyses.length - 1]
  const latest: any = latestUpload ? fileAnalysis[latestUpload.upload_id]?.parsed_metrics : null
  const categories: Record<string, any> = {}
  Object.entries(latest?.categories || {}).forEach(([key, value]) => {
    const canon = normalizeCategoryKey(key)
    const current = categories[canon]
    if (!current) categories[canon] = value
    else categories[canon] = { ...current, ...(value as any), metrics: { ...(current.metrics || {}), ...((value as any)?.metrics || {}) } }
  })
  const presentCategories = AIX_HEALTH_CATEGORIES.filter(c => categories[c.key])
  const availableCategories = AIX_HEALTH_CATEGORIES.length ? AIX_HEALTH_CATEGORIES : presentCategories
  return { analyses, latestUpload, latest, categories, availableCategories, presentCategories }
}

const RULEBOOK_CATEGORY_KEY: Record<string, string> = {
  'OS Base': 'os_system_boot',
  CPU: 'cpu_processor',
  Memory: 'memory',
  'Network I/O': 'network',
  'Disk I/O': 'disk_storage_performance',
  Security: 'licensing_security',
  VIOS: 'virtualization_vios_lpar',
}

function asStringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : []
}

function withHealthChecks(parsed: any, checks: unknown) {
  if (!parsed || typeof parsed !== 'object') return parsed
  if (!Array.isArray(checks) || parsed.health_checks) return parsed
  return { ...parsed, health_checks: checks }
}

function InclusionBox({ state, disabled, onChange, label, strong }: {
  state: InclusionState
  disabled: boolean
  onChange: () => void
  label: string
  strong?: boolean
}) {
  return (
    <label className={`flex items-center gap-2 ${strong ? 'text-sm font-semibold text-[#1C1917]' : 'text-xs text-[#44403C]'}`}>
      <input
        type="checkbox"
        data-state={state === 'on' ? 'checked' : state === 'some' ? 'mixed' : 'unchecked'}
        aria-checked={state === 'some' ? 'mixed' : state === 'on'}
        checked={state === 'on'}
        ref={(el) => { if (el) el.indeterminate = state === 'some' }}
        disabled={disabled}
        onChange={() => { if (!disabled) onChange() }}
      />
      {label}
    </label>
  )
}

function rulebookRollup(latest: any, excludedCategories: string[], excludedChecks: string[], savedCategoryList: string[] = [], savedCheckList: string[] = []) {
  const checks = latest?.assessment?.checks as Array<{ check_id: string; category: string; grade: string; collected?: boolean; info_only?: boolean; enabled?: boolean }> | undefined
  if (!checks) return null
  const savedCategories = new Set(savedCategoryList)
  const savedChecks = new Set(savedCheckList)
  const pendingCategories = new Set(excludedCategories)
  const pendingChecks = new Set(excludedChecks)
  const counted = checks.filter((check) => {
    const key = RULEBOOK_CATEGORY_KEY[check.category] || check.category
    if (pendingCategories.has(key) || pendingChecks.has(check.check_id)) return false
    const disabledByAsset = savedCategories.has(key) || savedChecks.has(check.check_id)
    if (check.enabled === false && !disabledByAsset) return false
    if (!check.collected || check.info_only) return false
    if (check.grade === 'Info' || check.grade === 'Not collected') return false
    return true
  })
  if (!counted.length) return { score: null as number | null, grade: 'Not collected', passed: 0, critical: 0, moderate: 0 }
  const critical = counted.filter((check) => check.grade === 'Critical').length
  const moderate = counted.filter((check) => check.grade === 'Moderate').length
  const passed = counted.length - critical - moderate
  const rank: Record<string, number> = { Critical: 4, Moderate: 3, Low: 2, Pass: 1 }
  const grade = counted.reduce((worst, check) => (rank[check.grade] || 0) > (rank[worst] || 0) ? check.grade : worst, 'Pass')
  return { score: Math.round(100 * passed / counted.length), grade, passed, critical, moderate }
}

function PerformanceTab({ uploads, fileAnalysis, asset, canEditScore, onScoresSaved }: { uploads: AssetUploadRow[]; fileAnalysis: Record<string, FileAnalysis>; asset: AssetDetailData; canEditScore: boolean; onScoresSaved: () => Promise<void> }) {
  const { analyses, latestUpload, latest, categories, availableCategories } = useMemo(() => performanceSource(uploads, fileAnalysis), [uploads, fileAnalysis])
  const savedCategories = asStringList(asset.assessment_inputs?.excluded_categories)
  const savedChecks = asStringList(asset.assessment_inputs?.excluded_checks)
  const [pendingCategories, setPendingCategories] = useState<string[] | null>(null)
  const [pendingChecks, setPendingChecks] = useState<string[] | null>(null)
  const [savingScore, setSavingScore] = useState(false)
  const excludedCategories = pendingCategories ?? savedCategories
  const excludedChecks = pendingChecks ?? savedChecks
  const excludedCategorySet = new Set(excludedCategories)
  const live = rulebookRollup(latest, excludedCategories, excludedChecks, savedCategories, savedChecks)
  const scoredLatest = withHealthChecks(latest, latestUpload ? fileAnalysis[latestUpload.upload_id]?.health_checks : undefined)
  const evidence = collectPerformanceChecks(
    latest,
    latestUpload ? fileAnalysis[latestUpload.upload_id]?.health_checks : undefined,
    categories,
  )
  const legacy = scoreWithExclusions(scoredLatest, excludedCategories, excludedChecks)
  const headline = matchingHealthScore(latestUpload?.analysis_score, latestUpload?.analysis_status, scoredLatest)
  const shown = live
    ? { score: live.score as number | null, severity: live.grade }
    : legacy ?? headline
  const shownScore = shown.score
  const shownGrade = shown.severity || (latest?.assessment?.host_grade as string | undefined)
  const rulebook = Boolean(latest?.assessment?.score_model)

  const trendScores = analyses.flatMap((upload) => {
    const detail = fileAnalysis[upload.upload_id]
    const parsed = withHealthChecks(detail?.parsed_metrics, detail?.health_checks)
    const adjusted = scoreWithExclusions(parsed, excludedCategories, excludedChecks)
    const score = adjusted ? adjusted.score : matchingHealthScore(upload.analysis_score, upload.analysis_status, parsed).score
    return score === null || score === undefined ? [] : [Number(score)]
  })
  const trendLow = trendScores.length ? Math.max(0, Math.floor((Math.min(...trendScores) - 8) / 5) * 5) : 0
  const trendHigh = trendScores.length ? Math.min(100, Math.ceil((Math.max(...trendScores) + 8) / 5) * 5) : 100
  const trendDomain: [number, number] = [trendLow, Math.max(trendHigh, trendLow + 20)]
  const scoreTrend = analyses.flatMap(u => {
    const detail = fileAnalysis[u.upload_id]
    const parsed = withHealthChecks(detail?.parsed_metrics, detail?.health_checks)
    const adjusted = scoreWithExclusions(parsed, excludedCategories, excludedChecks)
    const score = adjusted ? adjusted.score : matchingHealthScore(u.analysis_score, u.analysis_status, parsed).score
    if (score === null || score === undefined) return []
    return [{ file: formatCaptureStamp(u.generated_at, u.created_at) || 'Time unavailable', score: Number(score) }]
  })
  if (!latest) return <div className="sh-card py-16 text-center"><BarChart3 size={48} className="mx-auto text-[#CBD5E1] mb-4"/><h3 className="text-h3 text-[#1C1917] mb-2">No performance data yet</h3><p className="text-body text-[#57534E]">Run an analysis to populate metric values and trends.</p></div>

  const persistExclusions = async (categories: string[], checks: string[]) => {
    if (!canEditScore) return
    setPendingCategories(categories)
    setPendingChecks(checks)
    setSavingScore(true)
    try {
      await apiFetch(`/api/v1/assets/${asset.id}`, {
        method: 'PUT',
        body: JSON.stringify({ assessment_inputs: { ...(asset.assessment_inputs || {}), excluded_categories: categories, excluded_checks: checks } }),
      })
      await onScoresSaved()
      setPendingCategories(null)
      setPendingChecks(null)
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : ''
      // The inputs are already stored. A JSON archive has no raw capture to
      // regrade, and that must not undo the recalculated score or raise a toast.
      if (message.includes('no raw capture to reassess')) {
        try { await onScoresSaved() } catch { /* the next refresh reads the stored score */ }
      }
      setPendingCategories(null)
      setPendingChecks(null)
    } finally { setSavingScore(false) }
  }
  const metricKeys = (key: string) => scoreableMetricKeys(categories[key]?.metrics, evidence, key)
  const categoryState = (key: string): InclusionState => categoryInclusion(
    metricKeys(key), excludedCategorySet.has(key), excludedChecks, key,
  )
  const toggle = (key: string) => {
    if (!canEditScore || savingScore) return
    const turningOff = categoryState(key) !== 'off'
    const nextCategories = turningOff ? [...new Set([...excludedCategories, key])] : excludedCategories.filter((item) => item !== key)
    const nextChecks = excludedChecks.filter((item) => !item.startsWith(`${key}:`))
    void persistExclusions(nextCategories, nextChecks)
  }
  const toggleMetric = (category: string, metric: string) => {
    if (!canEditScore || savingScore) return
    const id = `${category}:${metric}`
    const keys = metricKeys(category)
    const nextCategories = excludedCategories.filter((item) => item !== category)
    let nextChecks = excludedChecks.filter((item) => !item.startsWith(`${category}:`))
    if (excludedCategorySet.has(category)) {
      nextChecks = [...nextChecks, ...keys.filter((item) => item !== metric).map((item) => `${category}:${item}`)]
    } else if (excludedChecks.includes(id)) {
      nextChecks = excludedChecks.filter((item) => item !== id)
    } else {
      nextChecks = [...excludedChecks, id]
    }
    void persistExclusions(nextCategories, nextChecks)
  }
  const allState = groupInclusion(availableCategories.map((category) => categoryState(category.key)))
  const visible = availableCategories.filter((category) => {
    const data = categories[category.key]
    if (!data) return false
    return Boolean(data.metrics && Object.keys(data.metrics).length > 0)
  })
  const issues = visible.flatMap(c => Object.entries(categories[c.key]?.metrics || {}).map(([key, raw]: any) => {
    const metric = typeof raw === 'object' && raw ? raw : { value: raw }
    const assessment = resolvePerformanceSeverity(metric, evidence, c.key, key)
    return { category: c.label, key, ...metric, severity: assessment.severity, scored: assessment.scored }
  })).filter((m: any) => m.scored && (healthGrade(m.severity) === 'critical' || healthGrade(m.severity) === 'moderate'))

  return <div className="space-y-6">
    <div className="grid grid-cols-1 xl:grid-cols-[1.4fr_.6fr] gap-6">
      <div className="sh-card p-6"><div className="flex items-start justify-between gap-4 mb-5"><div><h3 className="text-h3 text-[#1C1917]">Health Score Trend</h3><p className="text-xs text-[#57534E] mt-1">One point per analysed output file, ordered by the file's generated time.</p></div><span className="text-xs text-[#6B6560]">{scoreTrend.length} analysis{scoreTrend.length!==1?'es':''}</span></div><div className="h-[230px]"><ResponsiveContainer width="100%" height="100%"><LineChart data={scoreTrend} margin={{ top: 16, right: 12, left: 0, bottom: 0 }}><CartesianGrid stroke="#E6E1D6" vertical={false}/><XAxis dataKey="file" padding={{ left: 36, right: 36 }} tick={{fontSize:11,fill:'#57534E'}} axisLine={false} tickLine={false}/><YAxis domain={trendDomain} width={32} tick={{fontSize:11,fill:'#57534E'}} axisLine={false} tickLine={false}/><Tooltip/><ReferenceLine y={40} stroke="#C4A8A4" strokeDasharray="3 3" /><ReferenceLine y={70} stroke="#D4C4A8" strokeDasharray="3 3" /><Line type="linear" dataKey="score" stroke="#9C4221" strokeWidth={1.75} dot={{ r: 3, fill: '#9C4221', stroke: '#fff', strokeWidth: 1 }} activeDot={{ r: 4 }} isAnimationActive={false} name="Health score"/></LineChart></ResponsiveContainer></div></div>
      <div className="sh-card p-6"><h3 className="text-h3 text-[#1C1917]">Latest Evaluation</h3><p className="text-xs text-[#57534E] mt-1 mb-5">{rulebook ? 'Health is the share of collected, enabled checks that pass. Low and Pass count as passing. Info and checks that were not collected are excluded. Severity is the worst enabled collected grade.' : 'The score is the worst included metric on the latest generated file. Pass, Low, Moderate and Critical compare that number with the health score gates, so changing a gate re-grades the same number.'}</p><div className="flex items-baseline gap-3"><span aria-label={shownScore === null ? undefined : healthScoreExplanation(shownScore, shownGrade || headline.severity)} className="font-serif text-[40px] leading-none tabular-nums text-[#1C1917]">{shownScore === null ? '-' : shownScore}</span><StatusBadge severity={shownGrade || headline.severity}/></div>{rulebook && live ? <div className="mt-5 rounded-lg bg-[#F7F5F2] border border-[#E7E3DC] p-3 text-xs text-[#57534E]"><div className="flex justify-between"><span>Checks passed</span><strong className="text-[#1C1917]">{live.passed}</strong></div><div className="flex justify-between mt-1"><span>Failing Critical</span><strong className="text-[#1C1917]">{live.critical}</strong></div><div className="flex justify-between mt-1"><span>Failing Moderate</span><strong className="text-[#1C1917]">{live.moderate}</strong></div></div> : latest?.overall_score_evaluation && <div className="mt-5 rounded-lg bg-[#F7F5F2] border border-[#E7E3DC] p-3 text-xs text-[#57534E]"><div className="flex justify-between"><span>Low below</span><strong className="text-[#1C1917]">{latest.overall_score_evaluation.low_below ?? 85}</strong></div><div className="flex justify-between mt-1"><span>Moderate below</span><strong className="text-[#1C1917]">{latest.overall_score_evaluation.warning_below}</strong></div><div className="flex justify-between mt-1"><span>Critical below</span><strong className="text-[#1C1917]">{latest.overall_score_evaluation.critical_below}</strong></div></div>}</div>
    </div>
    <div className="sh-card p-5"><p className="text-xs text-[#57534E] mb-3">Unticked categories are left out of this asset's score.</p><div className="flex flex-wrap items-center gap-3"><InclusionBox state={allState} disabled={!canEditScore || savingScore} strong label="All metrics" onChange={() => { if (allState === 'on') void persistExclusions(availableCategories.map((category) => category.key), []); else void persistExclusions([], []) }} />{availableCategories.map((category) => <InclusionBox key={category.key} state={categoryState(category.key)} disabled={!canEditScore || savingScore} label={category.label} onChange={() => toggle(category.key)} />)}</div></div>
    {visible.map(meta => {
      const selected = categories[meta.key] || {}
      const rows = Object.entries(selected.metrics || {}).map(([key, raw]: any) => ({ key, ...(typeof raw === 'object' ? raw : { value: raw }) }))
      return (
        <div key={meta.key} className="sh-card overflow-hidden">
          <div className="p-6 border-b border-[#E7E3DC]">
            <h3 className="text-h3 text-[#1C1917]">{meta.label}</h3>
            <p className="text-xs text-[#57534E] mt-1">{meta.description}</p>
          </div>
          {excludedCategorySet.has(meta.key) && <p className="px-6 pt-4 text-xs font-medium text-[#92400E]">Excluded from score</p>}
          {rows.length === 0 ? <div className="py-12 text-center text-sm text-[#6B6560]">No data collected for this category.</div> : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 p-6 bg-[#F7F5F2]/60">
              {rows.map((m: any) => {
                const assessment = resolvePerformanceSeverity(m, evidence, meta.key, m.key)
                const metricOff = assessment.scored && (excludedCategorySet.has(meta.key) || excludedChecks.includes(`${meta.key}:${m.key}`))
                return (
                  <div key={m.key} className={`bg-white rounded-xl border border-[#E7E3DC] p-4 ${metricOff ? 'opacity-70' : ''}`}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        {assessment.scored ? (
                          <label className="mb-2 flex items-center gap-2 text-xs text-[#44403C]">
                            <input type="checkbox" disabled={!canEditScore || savingScore} checked={!metricOff} onChange={() => toggleMetric(meta.key, m.key)} />
                            Include in score
                          </label>
                        ) : (
                          <p className="mb-2 text-xs text-[#6B6560]">Not scored</p>
                        )}
                        {metricOff && <p className="mb-2 text-xs font-medium text-[#92400E]">Excluded from score</p>}
                        <p className="text-xs text-[#57534E]">{m.key.replaceAll('_', ' ').replace(/\b\w/g, (c: string) => c.toUpperCase())}</p>
                        <p className="text-xl font-semibold text-[#1C1917] mt-1">{String(m.value)} <span className="text-xs font-normal text-[#6B6560]">{m.unit || ''}</span></p>
                      </div>
                      <StatusBadge severity={assessment.severity} />
                    </div>
                    {(m.score != null || m.threshold_warning != null || m.threshold_critical != null) && (
                      <div className="mt-4 grid grid-cols-2 gap-2 text-center sm:grid-cols-4">
                        <div className="rounded-lg bg-[#F6F4EF] p-2"><div className="text-[12px] text-[#6B6560]">Score</div><div className="text-sm font-semibold">{m.score ?? '-'}</div></div>
                        <div className="rounded-lg bg-[#E4EAF1] p-2"><div className="text-[12px] text-[#3D5278]">Low</div><div className="text-sm font-semibold text-[#3D5278]">{m.threshold_low ?? '-'}</div></div>
                        <div className="rounded-lg bg-[#F4EBD7] p-2"><div className="text-[12px] text-[#7A6848]">Moderate</div><div className="text-sm font-semibold text-[#7A6848]">{m.threshold_warning ?? '-'}</div></div>
                        <div className="rounded-lg bg-[#F3E4E1] p-2"><div className="text-[12px] text-[#7A534E]">Critical</div><div className="text-sm font-semibold text-[#7A534E]">{m.threshold_critical ?? '-'}</div></div>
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
    <div className="sh-card p-6"><h3 className="text-h3 text-[#1C1917]">Recommendations</h3>{issues.length?<div className="mt-3 space-y-2">{issues.map((m:any)=><div key={`${m.category}-${m.key}`} className="text-sm text-[#44403C]"><strong className="text-[#1C1917]">{m.category}:</strong> {m.recommendation || m.remediation || `${m.key.replaceAll('_',' ')} is ${m.value}${m.unit?` ${m.unit}`:''} (${m.severity}).`}</div>)}</div>:<p className="text-sm text-[#57534E] mt-2">No threshold-based performance issues are identified in the selected metrics.</p>}{visible.some(c => (categories[c.key]?.findings || []).length) && <div className="mt-4 space-y-2">{visible.flatMap(c => (categories[c.key]?.findings || []).map((f:any, i:number) => <div key={`${c.key}-${i}`} className="text-sm text-[#44403C]"><strong className="text-[#1C1917]">{c.label}:</strong> {f.message}</div>))}</div>}</div>
  </div>
}

function AlertsTab({ alerts, uploads }: { alerts: any[]; uploads: AssetUploadRow[] }) {
  const fileName = (alert: any) => alert.source_filename || uploads.find(u => u.upload_id === alert.source_upload_id)?.original_name || 'Legacy alert (no source recorded)'
  const current = alerts.filter((alert) => alert.status !== 'resolved' && alert.status !== 'superseded')
  const superseded = alerts.filter((alert) => alert.status === 'superseded')
  const table = (rows: any[]) => (
    <div className="sh-card overflow-hidden">
      <div className="overflow-x-auto">
      <table className="sh-table min-w-[760px]">
        <thead><tr>{['Alert','Metric evidence','Analysed file','Severity','Status','Created'].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((a: any) => <tr key={a.id}><td><p className="font-medium text-[#1C1917]">{a.title}</p><p className="mt-0.5 max-w-[240px] truncate text-[#57534E]">{a.description}</p></td><td><div>{a.metric_key ? checkLabel(a.metric_key) : '-'}</div>{a.metric_value !== null && a.metric_value !== undefined && <div className="mt-1 text-[#57534E]">Value {a.metric_value}{a.metric_unit ? ` ${a.metric_unit}` : ''}{a.metric_score !== null && a.metric_score !== undefined ? ` · score ${a.metric_score}` : ''}</div>}</td><td><div className="max-w-[220px] truncate text-[#44403C]" title={fileName(a)}>{fileName(a)}</div></td><td><StatusBadge severity={a.severity}/></td><td><StatusBadge severity={a.status}/></td><td className="whitespace-nowrap text-[#57534E]">{formatRelativeTime(a.created_at)}</td></tr>)}</tbody>
      </table>
      </div>
    </div>
  )
  if (current.length === 0 && superseded.length === 0) {
    return <div className="sh-card py-16 text-center"><AlertTriangle size={48} className="mx-auto text-[#CBD5E1] mb-4"/><h3 className="text-h3 text-[#1C1917] mb-2">No alerts</h3><p className="text-body text-[#57534E]">This asset has no open alerts from its latest generated output file.</p></div>
  }
  return (
    <div className="space-y-6">
      {current.length === 0 ? (
        <div className="sh-card py-12 text-center"><h3 className="text-h3 text-[#1C1917] mb-2">No open alerts</h3><p className="text-body text-[#57534E]">The latest generated output file did not report a breach. Earlier alerts are superseded.</p></div>
      ) : table(current)}
      {superseded.length > 0 && (
        <div className="space-y-3">
          <div>
            <h3 className="text-h3 text-[#1C1917]">Superseded</h3>
            <p className="text-xs text-[#57534E] mt-1">Kept from earlier generated files. These are removed only when that uploaded file is deleted.</p>
          </div>
          {table(superseded)}
        </div>
      )}
    </div>
  )
}

function AnalysisHistoryTab({ uploads, alerts, fileAnalysis }: { uploads: AssetUploadRow[]; alerts: any[]; fileAnalysis: Record<string, FileAnalysis> }) {
  const rows = [...uploads].sort((a,b) => outputGeneratedTime(b)-outputGeneratedTime(a))
  if (!rows.length) return <div className="sh-card py-16 text-center"><Activity size={48} className="mx-auto text-[#CBD5E1] mb-4"/><h3 className="text-h3 text-[#1C1917] mb-2">No analysis history</h3><p className="text-body text-[#57534E]">Uploaded output files and their health changes will appear here.</p></div>
  return <div className="sh-card p-6"><div className="mb-5"><h3 className="text-h3 text-[#1C1917]">Analysis History</h3><p className="text-xs text-[#57534E] mt-1">A chronological evidence trail of output files, scores and alerts generated from each analysis.</p></div><div className="space-y-0">{rows.map((u,i)=>{const fileAlerts=alerts.filter(a=>a.source_upload_id===u.upload_id); const openCount=fileAlerts.filter(a=>a.status!=='superseded'&&a.status!=='resolved').length; const supersededCount=fileAlerts.filter(a=>a.status==='superseded').length; const headline=matchingHealthScore(u.analysis_score,u.analysis_status,fileAnalysis[u.upload_id]?.parsed_metrics); return <div key={u.upload_id} className="relative flex gap-4 pb-6 last:pb-0"><div className="flex flex-col items-center"><div className={`w-9 h-9 rounded-full flex items-center justify-center border-4 border-white shadow-sm ${u.has_analysis ? (headline.severity==='critical'?'bg-red-100 text-red-600':headline.severity==='warning'?'bg-amber-100 text-amber-600':headline.severity==='healthy'?'bg-emerald-100 text-emerald-600':'bg-slate-100 text-slate-500'):'bg-slate-100 text-slate-500'}`}><FileText size={15}/></div>{i<rows.length-1&&<div className="w-px flex-1 bg-[#E7E3DC] mt-1"/>}</div><div className="flex-1 min-w-0 pt-1"><div className="flex flex-col md:flex-row md:items-start md:justify-between gap-2"><div><p className="text-sm font-medium text-[#1C1917] truncate">{u.original_name}</p><p className="text-xs text-[#57534E] mt-1">{formatGenerated(u.generated_at, u.created_at)} · uploaded {formatRelativeTime(u.created_at)}{u.uploaded_by_email ? ` by ${u.uploaded_by_email}` : u.uploaded_by ? ` by ${u.uploaded_by}` : ''}</p></div><div className="flex items-center gap-2">{u.has_analysis?<><span className="text-xs font-semibold text-[#1C1917]">Score {headline.score ?? '-'}</span><StatusBadge severity={headline.severity}/></>:<span className="text-xs text-[#6B6560]">Not analysed</span>}</div></div>{u.has_analysis&&<div className="mt-2 text-xs text-[#57534E]">{openCount} open alert{openCount!==1?'s':''}{supersededCount?` · ${supersededCount} superseded`:''}</div>}</div></div>})}</div></div>
}

// ─── Shared Helpers ──────────────────────────────────────────────

function InfoRow({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
      <div className="flex flex-col">
        <span className="text-caption text-[#57534E]">{label}</span>
        <span className={`text-body-sm text-[#1C1917] font-medium ${mono ? 'font-mono' : ''}`}>{value}</span>
      </div>
  )
}

function SpecCard({ icon, label, value, sub }: { icon: React.ReactNode; label: string; value: string; sub: string }) {
  return (
      <div className="bg-[#F7F5F2] rounded-lg p-4">
        <div className="flex items-center gap-2 text-[#57534E] mb-2">{icon}<span className="text-caption">{label}</span></div>
        <p className="text-body-sm font-semibold text-[#1C1917]">{value}</p>
        <p className="text-caption text-[#6B6560]">{sub}</p>
      </div>
  )
}


// ─── Thresholds Tab, per-asset overrides with system-type fallback ──────────
interface EditableThresholdMetric {
  metric_name: string
  label?: string
  warning_threshold: number | null
  critical_threshold: number | null
  low_threshold?: number | null
  unit?: string
  direction?: 'above' | 'below'
  origin?: string
  enabled: boolean
}
interface EditableThresholdCategory { category: string; metrics: EditableThresholdMetric[] }

function ThresholdMetricEditor({ metric, category, canEdit, updateMetric }: {
  metric: EditableThresholdMetric
  category: string
  canEdit: boolean
  updateMetric: (category: string, metricName: string, field: 'warning_threshold' | 'critical_threshold' | 'low_threshold' | 'enabled' | 'direction', value: number | boolean | string) => void
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex items-center gap-3">
        <label className="flex items-center gap-2 flex-1 min-w-0">
          <input type="checkbox" checked={metric.enabled} disabled={!canEdit} onChange={e => updateMetric(category, metric.metric_name, 'enabled', e.target.checked)} className="rounded" />
          <span className="text-sm font-medium text-slate-700 truncate">{metric.label || metric.metric_name}</span>
        </label>
        <span className="text-xs text-slate-400">{metric.unit || 'value'}</span>
      </div>
      <div className="grid grid-cols-2 gap-3 mt-3 lg:grid-cols-4">
        <label className="text-xs text-slate-500">Low
          <Input type="number" disabled={!canEdit || !metric.enabled} value={metric.low_threshold == null ? '' : metric.low_threshold} onChange={e => updateMetric(category, metric.metric_name, 'low_threshold', Number(e.target.value))} className="w-full mt-1 h-9" />
        </label>
        <label className="text-xs text-slate-500">Moderate
          <Input type="number" disabled={!canEdit || !metric.enabled} value={metric.warning_threshold == null ? '' : metric.warning_threshold} onChange={e => updateMetric(category, metric.metric_name, 'warning_threshold', Number(e.target.value))} className="w-full mt-1 h-9" />
        </label>
        <label className="text-xs text-slate-500">Critical
          <Input type="number" disabled={!canEdit || !metric.enabled} value={metric.critical_threshold == null ? '' : metric.critical_threshold} onChange={e => updateMetric(category, metric.metric_name, 'critical_threshold', Number(e.target.value))} className="w-full mt-1 h-9" />
        </label>
        <label className="text-xs text-slate-500">Direction
          <AppSelect className="mt-1 w-full" triggerClassName="w-full" aria-label="Direction" disabled={!canEdit || !metric.enabled} value={metric.direction || 'above'} onValueChange={(v) => updateMetric(category, metric.metric_name, 'direction', v)} options={[{ value: 'above', label: 'Higher is worse' }, { value: 'below', label: 'Lower is worse' }]} />
        </label>
      </div>
      {metric.origin && <p className="text-[11px] text-slate-400 mt-2">{thresholdOriginLabel(metric.origin)}</p>}
    </div>
  )
}

function thresholdOriginLabel(origin?: string) {
  const labels: Record<string, string> = {
    asset_override: 'In force: asset override',
    tenant_default: 'In force: client default',
    global_default: 'In force: global default',
    collector: 'In force: collector threshold',
    catalogue: 'In force: default rulebook catalogue default.',
    not_set: 'No threshold is applied yet.',
  }
  return origin ? (labels[origin] || origin) : ''
}

function AssetThresholdsTab({ asset, latestAnalysis, systemGroupName, onSaved }: { asset: AssetDetailData; latestAnalysis: FileAnalysis | null; systemGroupName?: string; onSaved?: () => Promise<void> }) {
  const { user } = useAuth()
  const canEdit = user?.role === 'PLATFORM_ADMIN' || user?.role === 'CLIENT_ADMIN' || user?.role === 'OPERATOR'
  const systemType = resolvePlatformLabel(asset.os_version, systemGroupName, latestAnalysis?.os_type, asset.system_type)
  const [categories, setCategories] = useState<EditableThresholdCategory[]>([])
  const [source, setSource] = useState('unset')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{type:'success'|'error'; text:string}|null>(null)
  const [openCategory, setOpenCategory] = useState<string>('cpu_processor')
  const [overallLowScore, setOverallLowScore] = useState(85)
  const [overallWarningScore, setOverallWarningScore] = useState(70)
  const [overallCriticalScore, setOverallCriticalScore] = useState(40)

  const discoveredMetrics = useMemo(() => {
    const found = new Map<string, Map<string, EditableThresholdMetric>>()
    const parsed: any = latestAnalysis?.parsed_metrics || {}
    const v2Categories = parsed.categories || {}
    if (v2Categories && typeof v2Categories === 'object') {
      Object.entries(v2Categories).forEach(([rawKey, raw]: [string, any]) => {
        const key = normalizeCategoryKey(rawKey)
        const metricMap = new Map<string, EditableThresholdMetric>()
        Object.entries(raw?.metrics || {}).forEach(([metricName, metric]: [string, any]) => {
          if (INVENTORY_METRICS.has(metricName) || typeof metric?.value !== 'number') return
          const hasThreshold = metric?.threshold_warning != null && metric?.threshold_critical != null
          metricMap.set(metricName, {
            metric_name: metricName,
            label: metricName.replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase()),
            warning_threshold: hasThreshold ? Number(metric.threshold_warning) : null,
            critical_threshold: hasThreshold ? Number(metric.threshold_critical) : null,
            direction: metric?.threshold_direction === 'below' ? 'below' : 'above',
            origin: hasThreshold ? 'collector' : 'not_set',
            unit: metric?.unit || '', enabled: hasThreshold,
          })
        })
        if (metricMap.size) found.set(key, metricMap)
      })
    }
    ;(parsed.groups || []).forEach((group: any) => {
      const key = normalizeCategoryKey(group.group_name)
      const map = found.get(key) || new Map<string, EditableThresholdMetric>()
      ;(group.metrics || []).forEach((metric: any) => {
        if (typeof metric.value !== 'number') return
        const metricName = metric.metric_name || metric.name?.toLowerCase().replace(/[^a-z0-9]+/g, '_') || 'metric'
        if (INVENTORY_METRICS.has(metricName)) return
        const hasThreshold = metric.threshold_warning != null && metric.threshold_critical != null
        map.set(metricName, {
          metric_name: metricName, label: metric.name || metricName.replaceAll('_',' '),
          warning_threshold: hasThreshold ? Number(metric.threshold_warning) : null,
          critical_threshold: hasThreshold ? Number(metric.threshold_critical) : null,
          direction: metric.threshold_direction === 'below' ? 'below' : 'above',
          origin: hasThreshold ? 'collector' : 'not_set',
          unit: metric.unit || '', enabled: hasThreshold,
        })
      })
      if (map.size) found.set(key, map)
    })
    return found
  }, [latestAnalysis])

  const seedCategories = useCallback((): EditableThresholdCategory[] => {
    if (systemType !== 'AIX') {
      return [...discoveredMetrics.entries()].map(([category, map]) => ({ category, metrics: [...map.values()] }))
    }
    return AIX_HEALTH_CATEGORIES.map(cat => {
      const discovered = discoveredMetrics.get(cat.key)
      // The catalogue defines which AIX values are health metrics. Raw values
      // such as configured_memory_mb are inventory/capacity evidence and must
      // never acquire generic 80/90 thresholds merely because they are numeric.
      const metrics = cat.defaultMetrics.map(m => {
        const observed = discovered?.get(m.key)
        const fromCollector = observed?.origin === 'collector'
        return {
          metric_name: m.key,
          label: m.label,
          warning_threshold: observed?.warning_threshold ?? m.warning,
          critical_threshold: observed?.critical_threshold ?? m.critical,
          low_threshold: observed?.low_threshold ?? catalogueLow(m.warning, m.critical, 'above'),
          direction: observed?.direction || 'above',
          origin: fromCollector ? 'collector' : 'catalogue',
          unit: observed?.unit || m.unit || '',
          enabled: observed?.enabled ?? true,
        }
      })
      const extras = [...(discovered || new Map()).values()].filter(m => !cat.defaultMetrics.some(d => d.key === m.metric_name))
      return { category: cat.key, metrics: [...metrics, ...extras] }
    })
  }, [discoveredMetrics, systemType])

  const load = useCallback(async () => {
    setLoading(true); setMessage(null)
    try {
      const data = await apiFetch(`/api/v1/settings/thresholds/assets/${asset.id}?system_type=${encodeURIComponent(systemType)}`)
      const inheritedOrOverrides: EditableThresholdCategory[] = data?.categories || []
      const base = seedCategories()
      const baseKeys = new Set(base.map(c => c.category))
      const merged = base.map(cat => {
        const saved = inheritedOrOverrides.find((c: any) => c.category === cat.category)
        if (!saved) return cat
        const savedByName = new Map(saved.metrics.map((m: any) => [m.metric_name, m]))
        const mergedMetrics = cat.metrics.map(m => {
          const savedMetric = savedByName.get(m.metric_name) as any
          if (!savedMetric) return m
          return {
            ...m,
            ...savedMetric,
            warning_threshold: savedMetric.warning_threshold ?? m.warning_threshold,
            critical_threshold: savedMetric.critical_threshold ?? m.critical_threshold,
            low_threshold: savedMetric.low_threshold ?? m.low_threshold,
            origin: savedMetric.origin && savedMetric.origin !== 'not_set' ? savedMetric.origin : m.origin,
          }
        })
        // For AIX, do not resurrect arbitrary numeric/inventory metrics saved by
        // older UI versions. Non-AIX catalogues may still append their own
        // explicitly configured metrics.
        const extras = saved.metrics.filter((m: any) => !cat.metrics.some(x => x.metric_name === m.metric_name) && !INVENTORY_METRICS.has(m.metric_name))
        return { ...cat, metrics: mergedMetrics.concat(extras) }
      }).concat(inheritedOrOverrides.filter(c => !baseKeys.has(c.category)))
      setCategories(merged); setSource(data?.source || 'unset')
      setOverallLowScore(Number(data?.overall_low_score ?? 85))
      setOverallWarningScore(Number(data?.overall_warning_score ?? 70))
      setOverallCriticalScore(Number(data?.overall_critical_score ?? 40))
    } catch {
      setCategories(seedCategories())
      setSource('system_default')
    } finally { setLoading(false) }
  }, [asset.id, systemType, seedCategories])

  useEffect(() => { load() }, [load])

  const updateMetric = (category: string, metricName: string, field: 'warning_threshold'|'critical_threshold'|'low_threshold'|'enabled'|'direction', value: number|boolean|string) => {
    setCategories(prev => prev.map(c => c.category !== category ? c : ({ ...c, metrics: c.metrics.map(m => m.metric_name !== metricName ? m : ({ ...m, [field]: value })) })))
  }

  const save = async () => {
    const invalid = categories.flatMap(c => c.metrics).find(m => m.enabled && m.warning_threshold != null && m.critical_threshold != null && ((m.direction || 'above') === 'below' ? m.critical_threshold > m.warning_threshold : m.warning_threshold > m.critical_threshold))
    if (invalid) { setMessage({type:'error', text:`${invalid.label || invalid.metric_name}: Moderate threshold cannot exceed Critical.`}); return }
    if (!(overallCriticalScore < overallWarningScore && overallWarningScore < overallLowScore)) { setMessage({type:'error', text:'Critical must be below Moderate, and Moderate must be below Low.'}); return }
    setSaving(true); setMessage(null)
    try {
      const payloadCategories = categories.map(c => ({ ...c, metrics: c.metrics.filter(m => m.warning_threshold != null && m.critical_threshold != null).map(m => ({ ...m, direction: m.direction || 'above' })) }))
      await apiFetch(`/api/v1/settings/thresholds/assets/${asset.id}?system_type=${encodeURIComponent(systemType)}`, { method:'PUT', body: JSON.stringify({ system_type: systemType, overall_low_score: overallLowScore, overall_warning_score: overallWarningScore, overall_critical_score: overallCriticalScore, categories: payloadCategories }) })
      await onSaved?.()
      setSource('asset_override'); setMessage({type:'success', text:'Thresholds saved. The health score was re-graded against the new gates.'})
    } catch (e:any) { setMessage({type:'error', text:e.message || 'Failed to save asset thresholds'}) }
    finally { setSaving(false) }
  }

  const reset = async () => {
    setSaving(true); setMessage(null)
    try {
      await apiFetch(`/api/v1/settings/thresholds/assets/${asset.id}`, { method:'DELETE' })
      await onSaved?.()
      await load(); setMessage({type:'success', text:`Overrides removed. ${asset.hostname} now uses the same ${systemType} lookup as scoring.`})
    } catch (e:any) { setMessage({type:'error', text:e.message || 'Failed to reset thresholds'}) }
    finally { setSaving(false) }
  }

  if (loading) return <div className="flex items-center justify-center py-16"><Loader2 size={24} className="animate-spin text-accent" /></div>

  const categoryDefinitions = systemType === 'AIX'
      ? AIX_HEALTH_CATEGORIES
      : categories.map(c => ({ key:c.category, label:c.category.replaceAll('_',' ').replace(/\b\w/g, x=>x.toUpperCase()), shortLabel:c.category, description:`${systemType} metrics discovered from the collector/parser.`, defaultMetrics:[] }))

  return <div className="space-y-5">
    <div className="sh-card p-5 flex flex-col lg:flex-row lg:items-center gap-4">
      <div className="w-11 h-11 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center"><SlidersHorizontal size={20}/></div>
      <div className="flex-1"><div className="flex items-center gap-2 flex-wrap"><h3 className="text-h3 text-[#1C1917]">Metric Thresholds</h3><span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${source==='asset_override'?'bg-indigo-50 text-indigo-700 border-indigo-200':'bg-emerald-50 text-emerald-700 border-emerald-200'}`}>{source==='asset_override'?'Asset override':source==='tenant_default'?'Client default':source==='global_default'?'Global default':'No saved default'}</span></div><p className="text-sm text-[#57534E] mt-1">{systemType} metrics are populated from this asset's latest analysis where available. Override only what this server needs; otherwise it inherits the {systemType} defaults configured in Settings.</p></div>
      {canEdit && <div className="flex gap-2"><Button onClick={reset} disabled={saving} className="flex items-center gap-2" variant="ghost"><RotateCcw size={14}/>Use Defaults</Button><Button onClick={save} disabled={saving} className="flex items-center gap-2" variant="default">{saving?<Loader2 size={14} className="animate-spin"/>:<Save size={14}/>}Save Overrides</Button></div>}
    </div>
    {message && <div className={`rounded-lg border px-4 py-3 text-sm ${message.type==='success'?'bg-emerald-50 border-emerald-200 text-emerald-700':'bg-red-50 border-red-200 text-red-700'}`}>{message.text}</div>}

    <div className="sh-card p-5">
      <div className="flex flex-col lg:flex-row lg:items-center gap-5"><div className="flex-1"><h4 className="font-semibold text-[#1C1917]">Overall health score gate</h4><p className="text-xs text-[#57534E] mt-1">The overall score uses the default rulebook grades. Below Low is Low, below Moderate is Moderate, and below Critical is Critical. Pass is at or above the Low gate.</p></div><div className="grid grid-cols-3 gap-4 min-w-0 w-full lg:w-[420px] lg:max-w-full"><label className="text-xs text-slate-500">Low below<Input type="number" disabled={!canEdit} value={overallLowScore} onChange={e=>setOverallLowScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Moderate below<Input type="number" disabled={!canEdit} value={overallWarningScore} onChange={e=>setOverallWarningScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label><label className="text-xs text-slate-500">Critical below<Input type="number" disabled={!canEdit} value={overallCriticalScore} onChange={e=>setOverallCriticalScore(Number(e.target.value))} className="w-full mt-1 h-9"/></label></div></div>
    </div>

    {systemType !== 'AIX' && categories.length === 0 ? <div className="sh-card py-14 px-6 text-center"><SlidersHorizontal size={38} className="mx-auto text-[#CBD5E1] mb-3"/><h3 className="text-h3 text-[#1C1917]">No {systemType} metric catalogue yet</h3><p className="text-sm text-[#57534E] mt-2 max-w-xl mx-auto">Baseline will not borrow AIX metrics for this system type. Thresholdable metrics will appear here only after a {systemType} collector/parser defines them or an analysis reports them.</p></div> : <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      {categoryDefinitions.map(meta => {
        const cat = categories.find(c => c.category === meta.key) || {category:meta.key,metrics:[]}
        const open = openCategory === meta.key
        return <div key={meta.key} className="sh-card overflow-hidden">
          <button className="w-full p-5 flex items-start gap-3 text-left hover:bg-slate-50" onClick={()=>setOpenCategory(open?'':meta.key)}>
            <div className="w-9 h-9 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center text-xs font-bold">{String(categoryDefinitions.findIndex(c=>c.key===meta.key)+1).padStart(2,'0')}</div>
            <div className="flex-1"><div className="font-semibold text-slate-800">{meta.label}</div><div className="text-xs text-slate-500 mt-1">{meta.description}</div><div className="text-[11px] text-slate-400 mt-2">{cat.metrics.length} configured metric{cat.metrics.length!==1?'s':''}</div></div>
            <ChevronDown size={16} className={`text-slate-400 transition-transform ${open?'rotate-180':''}`}/>
          </button>
          <AnimatePresence>{open && <motion.div initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}} className="overflow-hidden"><div className="border-t border-slate-100 p-4 space-y-3 bg-slate-50/60">{cat.metrics.length===0 && <div className="text-sm text-slate-400 py-3">No numeric thresholdable metrics have been discovered for this category yet.</div>}{cat.metrics.map(metric => <ThresholdMetricEditor key={metric.metric_name} metric={metric} category={cat.category} canEdit={canEdit} updateMetric={updateMetric} />)}</div></motion.div>}</AnimatePresence>
        </div>
      })}
    </div>}
  </div>
}

function OSBadge({ os }: { os: string }) {
  const o = os.toLowerCase()
  let bg = 'bg-[#EFEBE4] text-[#57534E]'
  if (o.includes('aix')) bg = 'bg-[#EFF6FF] text-[#1D4ED8]'
  else if (o.includes('rhel') || o.includes('red hat')) bg = 'bg-[#FEF2F2] text-[#B91C1C]'
  else if (o.includes('linux') || o.includes('ubuntu') || o.includes('centos') || o.includes('debian')) bg = 'bg-[#F3E8FF] text-[#7C3AED]'
  else if (o.includes('san') || o.includes('netapp') || o.includes('emc')) bg = 'bg-[#F3E4DA] text-[#7C341A]'

  return (
      <span className={`inline-block px-2 py-0.5 text-caption rounded-md ${bg}`}>
      {os || 'Unknown'}
    </span>
  )
}

export default AssetDetail
